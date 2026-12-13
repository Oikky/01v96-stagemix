# RTA: captura o áudio de uma entrada do Windows (a Teyun Q12, que recebe o AUX 6 da mesa) pela winmm.dll
# e calcula o espectro em 61 bandas de 1/6 de oitava (20 Hz a 20 kHz, as mesmas da página / TF StageMix).
# Sem numpy: FFT em Python puro (8192 pontos reais via FFT complexa de 4096, ~7 ms por quadro).
import ctypes, threading, time, math, cmath, array, random
from ctypes import wintypes as wt

winmm = ctypes.WinDLL("winmm")
kernel32 = ctypes.WinDLL("kernel32")


class WAVEINCAPSW(ctypes.Structure):
    _fields_ = [("wMid", wt.WORD), ("wPid", wt.WORD), ("vDriverVersion", wt.UINT), ("szPname", wt.WCHAR * 32),
                ("dwFormats", wt.DWORD), ("wChannels", wt.WORD), ("wReserved1", wt.WORD)]


class WAVEFORMATEX(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("wFormatTag", wt.WORD), ("nChannels", wt.WORD), ("nSamplesPerSec", wt.DWORD), ("nAvgBytesPerSec", wt.DWORD),
                ("nBlockAlign", wt.WORD), ("wBitsPerSample", wt.WORD), ("cbSize", wt.WORD)]


class WAVEHDR(ctypes.Structure):
    _fields_ = [("lpData", ctypes.c_void_p), ("dwBufferLength", wt.DWORD), ("dwBytesRecorded", wt.DWORD), ("dwUser", ctypes.c_size_t),
                ("dwFlags", wt.DWORD), ("dwLoops", wt.DWORD), ("lpNext", ctypes.c_void_p), ("reserved", ctypes.c_size_t)]


CALLBACK_EVENT, WHDR_DONE = 0x50000, 1
STALL = 3.0   # segundos sem chegar áudio: a captura travou (USB engasgou, Q12 saiu e voltou...), abre de novo
winmm.waveInOpen.argtypes = [ctypes.POINTER(ctypes.c_void_p), wt.UINT, ctypes.POINTER(WAVEFORMATEX), ctypes.c_size_t, ctypes.c_size_t, wt.DWORD]
for fn in ("waveInPrepareHeader", "waveInUnprepareHeader", "waveInAddBuffer"):
    getattr(winmm, fn).argtypes = [ctypes.c_void_p, ctypes.POINTER(WAVEHDR), wt.UINT]
for fn in ("waveInStart", "waveInStop", "waveInReset", "waveInClose"):
    getattr(winmm, fn).argtypes = [ctypes.c_void_p]
kernel32.CreateEventW.restype = ctypes.c_void_p
kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.BOOL, ctypes.c_void_p]
kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, wt.DWORD]
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]


def input_names():
    out = []
    for i in range(winmm.waveInGetNumDevs()):
        c = WAVEINCAPSW()
        winmm.waveInGetDevCapsW(i, ctypes.byref(c), ctypes.sizeof(c))
        out.append(c.szPname)
    return out


def find_input(names, wanted):
    """'wanted' = número ou parte do nome; sem nada, procura a Teyun Q12"""
    if wanted and str(wanted).isdigit():
        k = int(wanted)
        return k if 0 <= k < len(names) else None
    keys = [wanted.lower()] if wanted else ["q12", "teyun", "usbaudio"]   # no PC da igreja a Q12 aparece como "Microfone (USBAudio2.0)"
    return next((i for i, n in enumerate(names) if any(k in n.lower() for k in keys)), None)


# ----- espectro -----
N = 8192                     # janela de 170 ms a 48 kHz: 5,9 Hz por linha (abaixo de ~50 Hz as bandas dividem a mesma linha)
M = N // 2
LV = M.bit_length() - 1
REV = [int(format(i, "0%db" % LV)[::-1], 2) for i in range(M)]
TW = [cmath.exp(-2j * math.pi * k / M) for k in range(M // 2)]
TWN = [cmath.exp(-2j * math.pi * k / N) for k in range(M)]
HANN = [0.5 - 0.5 * math.cos(2 * math.pi * i / N) for i in range(N)]
NORM = 2 / (N * N * 3 / 8) / 0.5   # soma |X|² de um lado -> média quadrática; 0 dB = senoide em fundo de escala
CENTERS = [20 * 2 ** (k / 6) for k in range(61)]


def _fft(a):
    size = 2
    while size <= M:
        h, step = size // 2, M // size
        t = TW[::step][:h]
        for s in range(0, M, size):
            for k in range(h):
                i = s + k; j = i + h
                v = a[j] * t[k]; u = a[i]
                a[i] = u + v; a[j] = u - v
        size *= 2
    return a


def power(x):
    """x: N amostras (-1..1) -> |X[k]|² para k = 0..M (FFT real de N pontos feita como complexa de N/2)"""
    w = HANN
    z = _fft([complex(x[2 * r] * w[2 * r], x[2 * r + 1] * w[2 * r + 1]) for r in REV])
    out = [0.0] * (M + 1)
    for k in range(M):
        a, b = z[k], z[-k % M].conjugate()
        X = (a + b) * 0.5 - 0.5j * (a - b) * TWN[k]
        out[k] = X.real * X.real + X.imag * X.imag
    out[M] = (z[0].real - z[0].imag) ** 2
    return out


def bands(p, sr):
    """61 níveis em dB (1/6 de oitava). Banda mais estreita que uma linha da FFT pega a linha mais perto."""
    df, out = sr / N, []
    for fc in CENTERS:
        lo, hi = math.ceil(fc * 2 ** (-1 / 12) / df), math.floor(fc * 2 ** (1 / 12) / df)
        hi = min(hi, M)
        s = sum(p[lo:hi + 1]) if hi >= lo else p[min(M, round(fc / df))]
        out.append(10 * math.log10(s * NORM + 1e-14))
    return out


def to_hex(db):   # formato da página: byte = (dB + 120) * 2
    return "".join("%02x" % max(0, min(255, int(round((d + 120) * 2)))) for d in db)


class Analyzer:
    """Grava da entrada 'dev' (ou gera som de teste com dev=None) e guarda o último espectro em self.hex.
    Só sai espectro novo quando chega áudio novo; se o áudio parar, a captura é aberta de novo sozinha."""

    def __init__(self, dev=None, fps=20, log=print):
        self.dev, self.fps, self.log = dev, fps, log
        self.name = input_names()[dev] if dev is not None else ""   # o número muda se a Q12 for replugada; o nome não
        self.hex, self.at, self.sr, self.erro = "", 0.0, 48000, ""
        self.got, self.heard, self.gen, self.reopens, self.h = 0, 0.0, 0, 0, None
        self.buf = array.array("f", [0.0] * N)
        self.lock = threading.Lock()
        threading.Thread(target=self._watch if dev is not None else self._fake, daemon=True).start()
        threading.Thread(target=self._loop, daemon=True).start()

    def _push(self, samples):
        with self.lock:
            n = len(samples)
            if not n:
                return
            if n >= N:
                self.buf = array.array("f", samples[-N:])
            else:
                del self.buf[:n]; self.buf.extend(samples)
            self.got += n

    def _loop(self):
        done = 0
        while True:
            t0 = time.time()
            with self.lock:
                got = self.got
                x = self.buf.tolist() if got != done else None
            if x is not None:   # sem áudio novo não repete o quadro velho (a página apaga o RTA em vez de congelar)
                done = got
                self.hex, self.at = to_hex(bands(power(x), self.sr)), time.time()
            time.sleep(max(0.005, 1 / self.fps - (time.time() - t0)))

    def _watch(self):
        """Vigia a captura. Cada tentativa roda numa thread própria: se o Windows travar até dentro de uma chamada,
        ela é largada pra trás e outra começa."""
        said = ""
        while True:
            self.gen += 1
            self.heard = start = time.time()
            t = threading.Thread(target=self._record, args=(self.gen,), daemon=True)
            t.start()
            while t.is_alive() and time.time() - self.heard < STALL:
                time.sleep(0.25)
            if self.heard > start:   # tinha áudio e parou
                self.erro, said = "o áudio parou, abrindo a entrada de novo", ""
            elif not self.erro:
                self.erro = "a entrada não manda áudio, tentando de novo"
            if self.erro != said:   # no log só quando muda (com a Q12 desligada tentaria pra sempre)
                said = self.erro
                self.log("RTA: %s" % said)
            self.gen += 1   # manda a tentativa velha fechar
            t.join(1)
            self.reopens += 1
            time.sleep(1)

    def _record(self, gen):
        try:
            self._session(gen)
        except Exception as e:
            self.erro = "falha na captura do áudio: %s" % e

    def _session(self, gen):
        names = input_names()
        dev = names.index(self.name) if self.name in names else find_input(names, None)
        if dev is None:
            self.erro = "a entrada %s sumiu do Windows, esperando voltar" % self.name
            return
        h = ctypes.c_void_p()
        ev = kernel32.CreateEventW(None, False, False, None)
        r = 0
        for sr in (48000, 44100):   # mono 16 bits; o Windows converte se a interface for estéreo
            fmt = WAVEFORMATEX(1, 1, sr, sr * 2, 2, 16, 0)
            r = winmm.waveInOpen(ctypes.byref(h), dev, ctypes.byref(fmt), ev, 0, CALLBACK_EVENT)
            if r == 0:
                self.sr = sr
                break
        if r:   # ex.: microfone bloqueado na privacidade do Windows
            kernel32.CloseHandle(ev)
            self.erro = "não consegui abrir a entrada de áudio %d (erro %d%s), tentando de novo" % (
                dev, r, ": microfone bloqueado? Windows > Privacidade > Microfone" if r == 1 else "")
            return
        nb = self.sr // 40   # blocos de 25 ms
        bufs = [ctypes.create_string_buffer(nb * 2) for _ in range(6)]
        hdrs = [WAVEHDR(ctypes.cast(b, ctypes.c_void_p), nb * 2) for b in bufs]
        try:
            for hd in hdrs:
                winmm.waveInPrepareHeader(h, ctypes.byref(hd), ctypes.sizeof(hd))
                winmm.waveInAddBuffer(h, ctypes.byref(hd), ctypes.sizeof(hd))
            winmm.waveInStart(h)
            self.h, i = h, 0
            while gen == self.gen:
                hd = hdrs[i]
                if not hd.dwFlags & WHDR_DONE:
                    kernel32.WaitForSingleObject(ev, 200)
                    continue
                raw = array.array("h", bufs[i].raw[:hd.dwBytesRecorded])
                self._push([v / 32768 for v in raw])
                if raw:
                    if self.erro:
                        self.erro = ""
                        self.log("RTA: áudio chegando")
                    self.heard = time.time()
                hd.dwFlags &= ~WHDR_DONE
                r = winmm.waveInAddBuffer(h, ctypes.byref(hd), ctypes.sizeof(hd))
                if r:
                    raise OSError("waveInAddBuffer erro %d" % r)
                i = (i + 1) % len(hdrs)
        finally:
            winmm.waveInReset(h)
            for hd in hdrs:
                winmm.waveInUnprepareHeader(h, ctypes.byref(hd), ctypes.sizeof(hd))
            winmm.waveInClose(h)
            kernel32.CloseHandle(ev)

    def _fake(self):   # simulador: ruído rosa-ish + uma "microfonia" em 2,5 kHz que vai e volta
        self.sr, t, last = 48000, 0, 0.0
        while True:
            n = 1200
            amp = 0.3 * max(0.0, math.sin(t / 48000 * 0.8))
            out = []
            for i in range(n):
                w = random.uniform(-1, 1)
                last = 0.97 * last + 0.03 * w
                out.append(0.05 * w + 0.6 * last + amp * math.sin(2 * math.pi * 2500 * (t + i) / 48000))
            t += n
            self._push(out)
            time.sleep(n / 48000)


if __name__ == "__main__":   # auto-teste: senoide de 1 kHz em fundo de escala tem que dar ~0 dB na banda de 1 kHz
    sr = 48000
    db = bands(power([math.sin(2 * math.pi * 1000 * i / sr) for i in range(N)]), sr)
    k = max(range(61), key=lambda i: db[i])
    print("pico em %.0f Hz: %.1f dB | 100 Hz: %.1f dB" % (CENTERS[k], db[k], db[CENTERS.index(min(CENTERS, key=lambda c: abs(c - 101)))]))
    assert abs(CENTERS[k] - 1000) < 80 and abs(db[k]) < 1.5, db[k]
    t0 = time.perf_counter(); power([0.0] * N); print("FFT: %.1f ms" % ((time.perf_counter() - t0) * 1000))
    print("Entradas de áudio:", *["  %d: %s" % x for x in enumerate(input_names())], sep="\n")
