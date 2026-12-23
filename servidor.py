# 01V96 StageMix: servidor que liga a página StageMix (celular/tablet) à Yamaha 01V96 pelo USB-MIDI.
# A página é a mesma do REAPER: este servidor responde na "língua" da API web do REAPER + ponte igreja_remote
# e traduz tudo para SysEx da mesa (parameter change). Sem instalar nada além do Python.
#
#   python servidor.py              -> procura a 01V96 nas portas MIDI
#   python servidor.py --simular    -> mesa de mentira (pra testar sem a mesa)
#   python servidor.py --listar     -> mostra as portas MIDI
#   python servidor.py --porta 8096 --midi "01V96"
import http.server, socketserver, urllib.parse, threading, time, math, random, json, os, sys, socket, argparse, subprocess, shutil
from collections import deque
import yamaha01v96 as Y

RTA = {"pede": 0, "t": 0.0, "on": 0, "an": None, "dev": "nenhuma"}   # canal pedido pela página (EQ com RTA ON), hora; canal com o AUX 6 aberto; analisador
RTA_AUX = 6

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = open(os.path.join(HERE, "servidor.log"), "a", encoding="utf-8", buffering=1)


def log(*a):
    s = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.write(s + "\n")


NCH, NAUX = 32, 8
AUX0 = NCH          # track da página: canal n = n, AUX a = 32 + a, Stereo = 0
AUX_COLORS = [0xE8A33A, 0x3FB27F, 0x9B6BD6, 0xD9534F, 0x3A9AD9, 0xC9C93A, 0xD97AB3, 0x7A8A99]

DEFAULTS = {
    "on": 1, "fader": 0, "pan": 0, "phase": 0, "pair": 0, "solo": 0, "att": 0,
    "gate.on": 0, "gate.type": 0, "gate.attack": 0, "gate.range": -56, "gate.hold": 60, "gate.decay": 44, "gate.thr": -260,
    "comp.loc": 1, "comp.on": 0, "comp.type": 0, "comp.attack": 60, "comp.release": 37, "comp.ratio": 6, "comp.gain": 0, "comp.knee": 2, "comp.thr": -80,
    "eq.mode": 0, "eq.lowQ": 41, "eq.lowF": 36, "eq.lowG": 0, "eq.hpfOn": 1, "eq.lmQ": 23, "eq.lmF": 72, "eq.lmG": 0,
    "eq.hmQ": 23, "eq.hmF": 96, "eq.hmG": 0, "eq.hiQ": 42, "eq.hiF": 112, "eq.hiG": 0, "eq.lpfOn": 1, "eq.on": 1,
    "aux.on": 1, "aux.fader": 1023, "st.on": 1, "st.bal": 0, "st.fader": 823,
}
for _a in range(1, 9):
    DEFAULTS.update({"send%d.on" % _a: 1, "send%d.pre" % _a: 0, "send%d.level" % _a: 0})
DEFAULTS.update({"aux." + k: v for k, v in DEFAULTS.items() if k.startswith(("eq.", "comp."))})
DEFAULTS.update({k: 0 for k in Y.GRP_PARAMS})
DEFAULTS.update({k: 0 if k.endswith("master") else 1 for k in Y.GRP_ON})
DEFAULTS.update({"fx.in%d" % i: 0 for i in range(2)})
DEFAULTS.update({"fx.title%d" % i: 32 for i in range(16)})
NFX = 4   # efeitos internos da 01V96


def idx(n):
    """track da página -> canal da mesa (0..): canal 1-32 -> 0-31, AUX 33-40 -> 0-7"""
    return n - 1 if n <= NCH else n - AUX0 - 1


class Mixer:
    """Estado da mesa, como a ponte enxerga (valores crus da 01V96)."""

    def __init__(self, dev=0):
        self.dev = dev
        self.low_res = False   # "Fader Resolution" LOW na mesa: faders/envios vão de 0 a 255 em vez de 0 a 1023
        self.lock = threading.RLock()
        self.v = {}            # (nome, canal 0..) -> valor
        self.got = set()       # o que já veio da mesa
        self.names = {}        # ("ch"/"aux"/"st", canal) -> lista de 20 letras
        self.title = [" "] * 16
        self.scene = None
        self.meters = {}       # (grupo, ponto, canal) -> (dB, hora)
        self.meter_hist = {}   # (grupo, ponto, canal) -> deque[(hora, dB)] últimos 300 ms
        self.meter_raw = {}    # pra tela de diagnóstico
        self.meter_regs = {}   # (grupo, ponto) -> (canal, quantidade, hora do pedido)
        self.meter_stat = {}   # (grupo, ponto) -> [respostas, descartadas, hora da última, canais na última] (pro /diag)
        self.focus = {}        # canal (1..) -> hora do último pedido da página
        self.last_rx = 0
        self.rx_count = 0
        self.heartbeat = 0     # quantas "f0 43 10 3e 0d 7f f7" chegaram
        self.recent = deque(maxlen=60)
        self.link = None
        self.sync_busy = False
        self.sync_again = False   # pediram outra leitura no meio de uma (troca de cena)
        self.faltou = []       # o que a mesa não respondeu na última leitura completa (pro /diag)

    # ----- valores -----
    def get(self, name, ch):
        with self.lock:
            return self.v.get((name, ch), DEFAULTS.get(name, 0))

    def set(self, name, ch, value, send=True):
        lo, hi = Y.P[name][4:6]
        value = max(lo, min(hi, int(round(value))))
        with self.lock:
            self.v[(name, ch)] = value
        if send and self.link:
            self.link.send(Y.change(self.dev, name, ch, self._to_dev(name, value)))

    def _is_fader(self, name):
        return Y.P[name][5] == 1023

    def _to_dev(self, name, value):
        return int(round(value * 255 / 1023)) if self.low_res and self._is_fader(name) else value

    def _from_dev(self, name, value):
        return int(round(value * 1023 / 255)) if self.low_res and self._is_fader(name) else value

    def name_of(self, kind, ch):
        with self.lock:
            n = self.names.get((kind, ch))
        if not n:
            return ""
        long_, short = "".join(n[4:20]).strip(), "".join(n[0:4]).strip()
        return long_ or short

    # ----- mensagens da mesa -----
    def on_midi(self, msg):
        self.last_rx = time.time(); self.rx_count += 1
        r = Y.parse(msg)
        if r is None:
            if msg == b"\xF0\x43\x10\x3E\x0D\x7F\xF7":   # a mesa manda isso sem parar (sinal de vida?): só conta, senão enche o /diag
                self.heartbeat += 1
            elif msg[:1] == b"\xF0" or (len(msg) and msg[0] & 0xF0 != 0xF0):
                self.recent.append("?? " + msg.hex(" "))
            return
        if r[0] == "fcall":   # alguém chamou uma library (na mesa ou resposta ao nosso pedido)
            _, func, num, chan = r
            if func == 0x04 and 0 <= chan < NFX:   # EFF LIB RECALL: anota o número e relê nome/tipo
                with self.lock:
                    self.v[("lib11.1", chan)] = num
                log("efeito %d: library %d chamada" % (chan + 1, num))
                threading.Timer(0.3, self.fx_refresh, args=(chan,)).start()
            else:
                self.recent.append("function call %02X número %d canal %d" % (func, num, chan))
            return
        if r[0] == "pc":
            self.scene = r[1] + 1
            with undo_lock:
                EQ_UNDO.clear()   # cena nova: desfazer traria valores da cena velha
            grp_reset()
            log("troca de cena (program change %d): sincronizando" % r[1])
            threading.Timer(0.4, self.sync, kwargs={"full": True}).start()
            return
        if r[0] == "meter":
            _, g, p, ch0, vals = r
            reg = self.meter_regs.get((g, p))
            now = time.time()
            st = self.meter_stat.setdefault((g, p), [0, 0, 0.0, 0])
            if reg and len(vals) != reg[1]:
                st[1] += 1
                return   # resposta curta / eco do pedido
            st[0] += 1
            st[2], st[3] = now, len(vals)
            with self.lock:
                for k, raw in enumerate(vals):
                    key = (g, p, ch0 + k)
                    db = Y.meter_db(raw)
                    self.meters[key] = (db, now)
                    self.meter_raw[key] = raw
                    h = self.meter_hist.setdefault(key, deque())
                    h.append((now, db))
                    while h and now - h[0][0] > 0.3:
                        h.popleft()
            return
        _, name, ch, value = r
        self.recent.append("%s ch%d = %d" % (name, ch + 1, value))
        with self.lock:
            if name.startswith("scene.title"):
                self.title[int(name[11:])] = chr(value) if 32 <= value < 127 else " "
            elif ".name" in name:
                kind, idx = name.split(".name")
                self.names.setdefault((kind, ch), [" "] * 20)[int(idx)] = chr(value) if 32 <= value < 127 else " "
            else:
                self.v[(name, ch)] = self._from_dev(name, value)
            self.got.add((name, ch))

    # ----- pedidos -----
    def _burst(self, msgs):
        n = 0
        for m in msgs:
            self.link.send(m)
            n += 1
            if n % 24 == 0:
                time.sleep(0.03)   # muita coisa de uma vez e a mesa perde respostas

    def read(self, keys, rounds=8):
        """Pede os parâmetros (nome, canal) e pede DE NOVO os que não responderam: numa rajada grande a mesa
        (ou o USB) perde respostas, e aí o nome saía faltando letra. Devolve o que ficou sem resposta."""
        with self.lock:
            self.got.difference_update(keys)
        pend, parado = list(keys), 0
        for _ in range(rounds):
            self._burst([Y.request(self.dev, n, c) for n, c in pend])
            left, quiet = len(pend), time.time()
            while left and time.time() - quiet < 0.4:   # espera enquanto ainda estiver chegando resposta
                time.sleep(0.05)
                with self.lock:
                    now = sum(k not in self.got for k in pend)
                if now != left:
                    left, quiet = now, time.time()
            with self.lock:
                rest = [k for k in pend if k not in self.got]
            parado = parado + 1 if len(rest) == len(pend) else 0
            pend = rest
            if not pend or parado >= 2:   # o que sobrou a mesa não responde mesmo
                break
        return pend

    def sync(self, full=True, channels=None):
        if not self.link:
            return
        if self.sync_busy:
            self.sync_again = True
            return
        self.sync_busy = True
        try:
            chs = channels if channels is not None else range(NCH)
            keys = []
            if full:   # nomes primeiro: é o que aparece na tela
                for c in chs:
                    keys += [("ch.name%d" % i, c) for i in range(20)]
                for a in range(NAUX):
                    keys += [("aux.name%d" % i, a) for i in range(20)]
                keys += [("st.name%d" % i, 0) for i in range(20)]
            for c in chs:
                keys += [(n, c) for n in Y.CH_PARAMS]
            for a in range(NAUX):
                keys += [("aux.on", a), ("aux.fader", a)]
            keys += [("st.on", 0), ("st.fader", 0), ("st.bal", 0)]
            faltou = self.read(keys)
            if full:
                keys = [("scene.title%d" % i, 0) for i in range(16)]
                # efeitos: qual AUX entra em cada um (canal = efeito, índice 0/1 = entrada; conferido na mesa) e o programa
                for e in range(NFX):
                    keys += [("fx.in%d" % i, e) for i in (0, 1)]
                    keys += [("fx.title%d" % i, e) for i in range(16)]
                    keys.append(("fx.tipo", e))
                # 0x11 = kBackupMemoryEfLibrary (planilha), um "canal" por efeito: lê os 4 (só leitura)
                keys += [("lib11.%d" % i, e) for e in range(NFX) for i in range(3)]
                faltou += self.read(keys)
                # o resto da biblioteca é só curiosidade pro /diag: um pedido só, sem insistir
                self._burst([Y.request(self.dev, "lib%02X.%d" % (el, i), 0) for el in Y.LIB_EL for i in range(6)]
                            + [Y.request(self.dev, "lib11.%d" % i, e) for e in range(NFX) for i in range(3, 6)])
                keys = [(k, 0) for k in Y.GRP_ON]
                for c in chs:
                    keys += [(n, c) for n in Y.GRP_PARAMS]
                faltou += self.read(keys)
                keys = []
                for c in chs:
                    keys += [(n, c) for n in Y.DYN_PARAMS]
                for a in range(NAUX):
                    keys += [(n, a) for n in Y.AUX_DYN_PARAMS]
                faltou += self.read(keys)
                self.faltou = faltou
                log("mesa lida: %s" % ("%d parâmetros sem resposta" % len(faltou) if faltou else "tudo respondido"))
        finally:
            self.sync_busy = False
        if self.sync_again:
            self.sync_again = False
            self.sync(full=True)

    def sync_channel_dyn(self, n):
        if self.link:
            self._burst([Y.request(self.dev, k, idx(n)) for k in (Y.DYN_PARAMS if n <= NCH else Y.AUX_DYN_PARAMS)])

    def meter_loop(self):
        """Pede os medidores de novo antes dos 10 s; e os pontos internos (gate/EQ/comp) do canal aberto."""
        last_focus = None
        while True:
            now = time.time()
            foc = [n for n, t in self.focus.items() if now - t < 6]
            cur = max(foc, key=lambda n: self.focus[n]) if foc else None
            want = {(0, 0): (0, NCH), (2, 0): (0, NAUX), (4, 0): (0, 2)}
            if cur and cur > NCH:   # AUX aberto: saída do EQ, saída do compressor e redução de ganho dele
                for p in (1, 2, 3):
                    want[(2, p)] = (min(idx(cur), NAUX - 2), 2)
            if cur and cur <= NCH:
                c0 = cur - 1 if cur < NCH else cur - 2   # dois canais (com um só a resposta parece eco do pedido)
                for p in (1, 2, 3, 4, 5):
                    want[(0, p)] = (c0, 2)
            for (g, p), (c, cnt) in want.items():
                reg = self.meter_regs.get((g, p))
                if not reg or reg[0] != c or reg[1] != cnt or now - reg[2] > 8:
                    self.meter_regs[(g, p)] = (c, cnt, now)
                    if self.link:
                        self.link.send(Y.meter_request(self.dev, g, p, c, cnt))
            if cur != last_focus and cur:
                threading.Thread(target=self.sync_channel_dyn, args=(cur,), daemon=True).start()
            last_focus = cur
            time.sleep(0.25)

    def fx_of_aux(self):
        """{AUX 0-7: efeito 1-4} pelo patch de entrada dos efeitos internos"""
        out = {}
        for e in range(NFX):
            for i in (0, 1):
                v = self.get("fx.in%d" % i, e)
                if 1 <= v <= 8:   # valor 1-8 = AUX1-8 (o resto é insert, outro efeito ou nada)
                    out.setdefault(v - 1, e + 1)
        return out

    def fx_refresh(self, e):
        """relê o que identifica o programa do efeito e (0-3): library chamada, tipo e nome"""
        if self.link:
            self._burst([Y.request(self.dev, "lib11.%d" % i, e) for i in range(3)] + [Y.request(self.dev, "fx.tipo", e)]
                        + [Y.request(self.dev, "fx.title%d" % i, e) for i in range(16)])
            threading.Timer(1.0, learn_fxlib, args=(e,)).start()

    def fx_recall(self, e, num):
        """Chama a library 'num' (1-128) no efeito e (0-3). Só RECALL (Function call 0x04); nada é gravado."""
        if not self.link or not (0 <= e < NFX and 1 <= num <= 128) or (num in Y.EFF_ONLY_12 and e > 1):
            return False
        self.link.send(Y.eff_lib_recall(self.dev, e, num))
        log("EFFECT %d: chamando a library %d (%s)" % (e + 1, num, fx_lib_name(num) or "?"))
        threading.Timer(0.5, self.fx_refresh, args=(e,)).start()
        return True

    def fx_title(self, e):
        with self.lock:
            return "".join(chr(self.v.get(("fx.title%d" % i, e), 32)) for i in range(16)).strip()

    def meter(self, g, p, ch, peak=False):
        with self.lock:
            m = self.meters.get((g, p, ch))
            if not m or time.time() - m[1] > 0.6:
                return -150.0
            if peak:
                h = self.meter_hist.get((g, p, ch))
                return max(x[1] for x in h) if h else m[0]
            return m[0]


# ---------- simulador (mesa de mentira, fala o mesmo SysEx) ----------
class Sim01V96:
    NAMES = ["BUMBO", "CAIXA", "HH", "TOM 1", "TOM 2", "SURDO", "OH L", "OH R", "BAIXO", "GUIT 1", "GUIT 2", "VIOLAO",
             "TECLADO L", "TECLADO R", "PIANO", "VOZ 1", "VOZ 2", "VOZ 3", "VOZ 4", "PASTOR", "MIC SEM FIO", "", "", ""]

    def __init__(self, on_message):
        self.out = on_message
        self.v = {}
        for c in range(NCH):
            self.v[("fader", c)] = random.choice([600, 700, 780, 823]) if c < 21 else 0
            self.v[("pan", c)] = [0, -20, 20, -40, 40][c % 5]
            self.v[("send1.level", c)] = 600 if c >= 15 else 0
            self.v[("send5.level", c)] = 500 if c in (15, 16, 17, 18) else 0
            self.v[("gate.on", c)] = 1 if c < 6 else 0
            self.v[("comp.on", c)] = 1 if c >= 8 else 0
            self.v[("eq.lowQ", c)] = 44 if c >= 15 else 41
            self.v[("eq.lmG", c)] = -35 if c == 0 else 0
            self.v[("eq.hmG", c)] = 40 if c in (1, 15) else 0
            self.v[("on", c)] = 0 if c >= 21 else 1
            self._name("ch", c, (self.NAMES[c] if c < len(self.NAMES) else "") or "ch%d" % (c + 1))
        for a, nm in enumerate(["MON 1", "MON 2", "MON 3", "IN EAR", "REVERB", "DELAY", "AUX7", "AUX8"]):
            self._name("aux", a, nm)
            self.v[("aux.fader", a)] = 823
        for e, (aux, lib) in enumerate([(5, 1), (6, 8)]):   # REVERB -> EFFECT 1 (Reverb Hall), DELAY -> EFFECT 2 (Mono Delay)
            self.v[("fx.in0", e)] = self.v[("fx.in1", e)] = aux
            self._fx_lib(e, lib)
        self.user_libs = {50: "Igreja Voz", 51: "Coral Plate"}
        self._fx_lib(2, 13); self._fx_lib(3, 50, "Igreja Voz")   # efeitos sem AUX; o 4 com uma library "do usuário"
        for i, ch_ in enumerate("CULTO DOMINGO".ljust(16)):
            self.v[("scene.title%d" % i, 0)] = ord(ch_)
        self.regs = {}
        self.q = deque()
        threading.Thread(target=self._loop, daemon=True).start()

    def _fx_lib(self, e, num, title=None):
        title = title or (Y.EFF_PRESETS[num - 1] if num <= len(Y.EFF_PRESETS) else "User %d" % num)
        for i, letter in enumerate(title[:16].ljust(16)):
            self.v[("fx.title%d" % i, e)] = ord(letter)
        self.v[("lib11.0", e)] = self.v[("lib11.1", e)] = num
        self.v[("lib11.2", e)] = 0
        self.v[("fx.tipo", e)] = num - 1 if num <= len(Y.EFF_PRESETS) else 0

    def _name(self, kind, c, nm):
        for i, letter in enumerate(nm[:4].ljust(4) + nm[:16].ljust(16)):   # 4 letras (curto) + 16 (longo)
            self.v[("%s.name%d" % (kind, i), c)] = ord(letter)

    def get(self, name, ch):
        return self.v.get((name, ch), DEFAULTS.get(name, 32 if ".name" in name or "title" in name else 0))

    def send(self, msg):
        msg = bytes(msg)
        if msg[4] == Y.D and msg[5] == 0x21:   # pedido de medidor
            self.regs[(msg[6], msg[7])] = (msg[8], (msg[9] << 7) | msg[10], time.time())
            return
        if len(msg) == 12 and msg[4] == 0x7F and msg[5] == 0x10:   # Function call: só o RECALL de efeito; responde igual à mesa
            if msg[6] == 0x04:
                num, e = (msg[7] << 7) | msg[8], (msg[9] << 7) | msg[10]
                self._fx_lib(e, num, self.user_libs.get(num))
                self.q.append(msg)
            return
        name = Y.BY_ADDR.get(tuple(msg[4:8]))
        if not name:
            return
        if (msg[2] & 0xF0) == 0x30:   # pedido -> responde com o valor
            self.q.append(Y.change(0, name, msg[8], self.get(name, msg[8])))
        elif len(msg) == 14:
            self.v[(name, msg[8])] = Y.dec(msg[9:13])

    def level(self, c, t):
        if c >= 21 or not self.get("on", c):
            return -150.0
        base = -20 + 6 * math.sin(t * 2.1 + c) + 4 * math.sin(t * 6.3 + 2 * c) * (0.5 + 0.5 * math.sin(t * 0.7)) + random.uniform(-2, 2)
        if c in (0, 1, 3, 4, 5) and math.sin(t * 7 + c) < 0.2:
            base -= 40   # bateria: batidas com silêncio no meio
        return base

    def _loop(self):
        nxt = time.time()
        while True:
            while self.q:
                self.out(self.q.popleft())
            now = time.time()
            if now >= nxt:
                nxt = now + 0.05
                for (g, p), (c0, cnt, t0) in list(self.regs.items()):
                    if now - t0 > 10:
                        continue
                    vals = []
                    for c in range(c0, c0 + cnt):
                        lv = self.level(c, now) if g == 0 else -18 + 4 * math.sin(now * 2 + c) if g in (2, 4) else -150
                        if g == 0 and p in (3, 5):   # redução de ganho (comp / gate), como ganho: 0 dB = sem redução
                            thr = self.get("comp.thr" if p == 3 else "gate.thr", c) / 10
                            if p == 3:
                                ratio = Y.RATIO[self.get("comp.ratio", c)]
                                gr = max(0, (lv - thr) * (1 - 1 / ratio)) if self.get("comp.on", c) else 0
                            else:
                                gr = -self.get("gate.range", c) if self.get("gate.on", c) and lv < thr else 0
                            lv = -gr
                        if g == 2 and p in (2, 3):   # compressor do AUX
                            gr = max(0, (lv - self.get("aux.comp.thr", c) / 10) * (1 - 1 / Y.RATIO[self.get("aux.comp.ratio", c)])) if self.get("aux.comp.on", c) else 0
                            lv = -gr if p == 3 else lv - gr + (self.get("aux.comp.gain", c) / 10 if self.get("aux.comp.on", c) else 0)
                        vals.append(Y.meter_value(lv))
                    body = []
                    for v in vals:
                        body += [(v >> 7) & 0x7F, v & 0x7F]
                    self.out(bytes([0xF0, 0x43, 0x10, 0x3E, Y.D, 0x21, g, p, c0] + body + [0xF7]))
            time.sleep(0.005)


# ---------- emulação da API web do REAPER + ponte igreja_remote ----------
MIX = Mixer()
acks, ack_order = {}, []
seq = [0]


def clean(s):
    return str(s).replace("|", " ").replace("^", " ").replace("~", " ").replace("\t", " ")


def ch_name(n):
    return MIX.name_of("ch", n - 1) or "ch%d" % n


def aux_name(a):
    return MIX.name_of("aux", a - 1) or "AUX%d" % a


def track_line(num, fxmap=None):
    g = MIX.get
    if num == 0:
        vol, on, pan, name, color = Y.fader_to_lin(g("st.fader", 0), True), g("st.on", 0), g("st.bal", 0), "MASTER", 0
        pk = max(MIX.meter(4, 0, 0), MIX.meter(4, 0, 1))
        flags, sendcnt = 0, 0
    elif num <= NCH:
        c = num - 1
        vol, on, pan, name, color = Y.fader_to_lin(g("fader", c)), g("on", c), g("pan", c), "%d - %s" % (num, ch_name(num)), 0
        pk = MIX.meter(0, 0, c)
        flags, sendcnt = (16 if g("solo", c) else 0), NAUX
    else:
        a = num - AUX0 - 1
        vol, on, pan, name, color = Y.fader_to_lin(g("aux.fader", a), True), g("aux.on", a), 0, aux_name(a + 1), AUX_COLORS[a] | 0x1000000
        pk = MIX.meter(2, 0, a)
        flags, sendcnt = 0, 0
    fx, fxname = 0, ""   # AUX que entra num efeito interno: número do efeito (1-4) e nome do programa
    if num > NCH:
        fx = (fxmap if fxmap is not None else MIX.fx_of_aux()).get(num - AUX0 - 1, 0)
        fxname = MIX.fx_title(fx - 1) if fx else ""
    fxlib = MIX.get("lib11.1", fx - 1) if fx else 0          # library chamada no efeito (campo 15)
    fxedit = MIX.get("lib11.2", fx - 1) if fx else 0         # 1 = mexeram no efeito depois de chamar (campo 16)
    if not on:
        flags |= 8
    pk = int(round(max(-150, pk) * 10))
    return "\t".join(map(str, ["TRACK", num, clean(name), flags, "%.6f" % vol, "%.6f" % (pan / 63), pk, pk, "1.000000", fx, sendcnt, 0, 0, color, clean(fxname), fxlib, fxedit]))


# ----- "plugins" do canal: GATE, EQ e COMP da própria 01V96 -----
def fmt_g(v):
    return ("%.2f" % v).rstrip("0").rstrip(".") if v < 10 else "%d" % round(v)


def lin_spec(name, lo, hi, scale=1, fmt="%.1f"):
    return dict(key=name, fmt=lambda r: fmt % (r / scale), norm=lambda r: (r - lo) / (hi - lo),
                from_norm=lambda p: lo + p * (hi - lo), from_val=lambda v: v * scale)


def tab_spec(name, table):
    keys = sorted(table)
    return dict(key=name, fmt=lambda r: fmt_g(table.get(r, 0)), norm=lambda r: keys.index(r) / (len(keys) - 1) if r in keys else 0,
                from_norm=lambda p: keys[int(round(p * (len(keys) - 1)))], from_val=lambda v: Y.nearest(table, max(v, 0.01), log=True))


Q_LISTS = {   # ordem do arrasto: Q de largo (0.10) a estreito (10.0); shelving/HPF/LPF só pelo seletor de tipo
    "eq.lowQ": list(range(40, -1, -1)),
    "eq.lmQ": list(range(40, -1, -1)),
    "eq.hmQ": list(range(40, -1, -1)),
    "eq.hiQ": list(range(40, -1, -1)),
}
# tipo de curva das bandas LOW (0) e HIGH (3), tabela PRM #11: o Q 41-44 é o tipo; hpfOn/lpfOn = liga/desliga do filtro
EQ_BANDS = {0: ("eq.lowQ", 41, 44, "eq.hpfOn"), 3: ("eq.hiQ", 42, 43, "eq.lpfOn")}
Q_NORMAL = 23   # 0.70: Q de volta pro Peaking quando a banda nunca teve um Q normal
last_q = {}     # (chave do Q, canal) -> último Q normal (0-40), pra voltar nele quando sai do shelving/filtro


# Desfazer do EQ, por canal/AUX: cada mexida (um arrasto, um tipo de curva, um COLAR) guarda só os valores que ela trocou.
# A página põe no fim do comando "@<código do toque>", o mesmo durante o arrasto inteiro.
EQ_UNDO, EQ_UNDO_MAX = {}, 30                 # n -> [{"id": toque, "old": {parâmetro: valor de antes}}]
eq_undone, undo_seen = deque(maxlen=300), deque(maxlen=300)   # toques já desfeitos / pedidos de desfazer já atendidos (a página repete até o ack)
undo_lock = threading.RLock()


def eq_set(n, key, value, gid=""):
    """muda um parâmetro do EQ anotando o valor de antes (o que a mesa ainda não mandou não dá pra desfazer)"""
    c = idx(n)
    with undo_lock:
        if gid and gid in eq_undone:   # comando repetido de uma mexida que já foi desfeita
            return
        old = MIX.v.get((key, c))
        MIX.set(key, c, value)
        if not gid or old is None or old == MIX.get(key, c):
            return
        st = EQ_UNDO.setdefault(n, [])
        e = next((x for x in st if x["id"] == gid), None)
        if e is None:
            e = {"id": gid, "old": {}}
            st.append(e)
            del st[:-EQ_UNDO_MAX]
        e["old"].setdefault(key, old)


def eq_can_undo(n):
    with undo_lock:
        return any(MIX.get(k, idx(n)) != v for e in EQ_UNDO.get(n, []) for k, v in e["old"].items())


def eq_undo(n, token):
    with undo_lock:
        if token in undo_seen:
            return
        undo_seen.append(token)
        st = EQ_UNDO.get(n, [])
        while st:
            e = st.pop()
            eq_undone.append(e["id"])
            back = {k: v for k, v in e["old"].items() if MIX.get(k, idx(n)) != v}
            for k, v in back.items():
                MIX.set(k, idx(n), v)
            if back:   # mexida que voltou sozinha pro mesmo lugar não conta: desfaz a anterior
                return


def eq_set_type(n, band, kind, gid=""):
    """t.<n>.<banda>=pk|sh|fl|on|off: Peaking, Shelving, HPF/LPF (já ligado), ou liga/desliga o filtro"""
    if band not in EQ_BANDS or not (1 <= n <= NCH + NAUX):
        return
    c, pre = idx(n), "aux." if n > NCH else ""
    qk, shelf, filt, onk = EQ_BANDS[band]
    q = MIX.get(pre + qk, c)
    if q <= 40:
        last_q[(pre + qk, c)] = q
    if kind == "pk":
        eq_set(n, pre + qk, last_q.get((pre + qk, c), Q_NORMAL), gid)
    elif kind == "sh":
        eq_set(n, pre + qk, shelf, gid)
    elif kind == "fl":
        eq_set(n, pre + qk, filt, gid)
        eq_set(n, pre + onk, 1, gid)
    elif kind in ("on", "off"):
        eq_set(n, pre + onk, 1 if kind == "on" else 0, gid)


# EQ inteiro em valores crus da mesa (copiar/colar). Fica de fora o liga/desliga do EQ: colar não liga nem desliga nada
EQ_SNAP = ["eq." + k for k in ("mode", "lowQ", "lowF", "lowG", "hpfOn", "lmQ", "lmF", "lmG", "hmQ", "hmF", "hmG", "hiQ", "hiF", "hiG", "lpfOn")]


def eq_snap(n):
    """os 15 valores do EQ do canal/AUX n, ou None se a mesa ainda não respondeu algum (não copiar valor inventado)"""
    c, pre = idx(n), "aux." if n > NCH else ""
    with MIX.lock:
        vals = [MIX.v.get((pre + k, c)) for k in EQ_SNAP]
    return None if None in vals else vals


def eq_apply(n, vals, gid=""):
    """grava os 15 valores no EQ do canal/AUX n; valor faltando ou fora da faixa = não grava nada"""
    pre = "aux." if n > NCH else ""
    if not (1 <= n <= NCH + NAUX) or len(vals) != len(EQ_SNAP) or any(not Y.P[k][4] <= v <= Y.P[k][5] for k, v in zip(EQ_SNAP, vals)):
        log("EQ: valores inválidos, não colei", n, vals)
        return
    for k, v in zip(EQ_SNAP, vals):
        eq_set(n, pre + k, v, gid)


def q_spec(name):
    lst = Q_LISTS[name.replace("aux.", "")]
    return dict(key=name, fmt=lambda r: Y.EQ_Q.get(r, "1.0"), norm=lambda r: lst.index(r) / (len(lst) - 1) if r in lst else 0.5,
                from_norm=lambda p: lst[int(round(p * (len(lst) - 1)))],
                from_val=lambda v: Y.nearest({i: float(Y.EQ_Q[i]) for i in range(41)}, v, log=True))


F_TAB = {i: Y.EQ_F[i] for i in range(5, 125)}
GATE = [(10, "Threshold", lin_spec("gate.thr", -540, 0, 10)), (7, "Range", lin_spec("gate.range", -70, 0, 1, "%d")),
        (6, "Attack", lin_spec("gate.attack", 0, 120, 1, "%d")), (8, "Hold", tab_spec("gate.hold", Y.HOLD_MS)),
        (9, "Release", tab_spec("gate.decay", Y.DECAY_MS))]
def comp_params(pre=""):   # pre = "aux." pro compressor do master dos AUX
    return [(9, "Threshold", lin_spec(pre + "comp.thr", -540, 0, 10)),
        (6, "Ratio", dict(key=pre + "comp.ratio", fmt=lambda r: "inf" if Y.RATIO[r] == math.inf else fmt_g(Y.RATIO[r]), norm=lambda r: r / 15,
                          from_norm=lambda p: round(p * 15), from_val=lambda v: Y.nearest(Y.RATIO, v))),
        (4, "Attack", lin_spec(pre + "comp.attack", 0, 120, 1, "%d")), (5, "Release", tab_spec(pre + "comp.release", Y.DECAY_MS)),
        (7, "Wet", lin_spec(pre + "comp.gain", 0, 180, 10, "%+.1f")), (8, "Knee", lin_spec(pre + "comp.knee", 0, 5, 1, "%d"))]


def eq_params(pre=""):   # pre = "aux." pro EQ do master dos AUX
    out = []
    for lab, q, f, g in (("Low", "eq.lowQ", "eq.lowF", "eq.lowG"), ("LowMid", "eq.lmQ", "eq.lmF", "eq.lmG"),
                         ("HiMid", "eq.hmQ", "eq.hmF", "eq.hmG"), ("High", "eq.hiQ", "eq.hiF", "eq.hiG")):
        out += [(Y.P[f][3], "Freq-" + lab, tab_spec(pre + f, F_TAB)), (Y.P[g][3], "Gain-" + lab, lin_spec(pre + g, -180, 180, 10)),
                (Y.P[q][3], "Q-" + lab, q_spec(pre + q))]
    return out


EQ, AUX_EQ = eq_params(), eq_params("aux.")
COMP, AUX_COMP = comp_params(), comp_params("aux.")


def chain(n):
    """[(nome do 'plugin', parâmetro de liga/desliga, lista de parâmetros)] na ordem do sinal na 01V96"""
    if n > NCH:
        eq, comp = ("EQ (01V96)", "aux.eq.on", AUX_EQ), ("COMP (01V96)", "aux.comp.on", AUX_COMP)
        if n == AUX0 + RTA_AUX:   # AUX do RTA: sem compressor, senão o RTA mostra o som comprimido
            return [eq]
        return [comp, eq] if MIX.get("aux.comp.loc", idx(n)) == 0 else [eq, comp]
    gate, eq, comp = ("GATE (01V96)", "gate.on", GATE), ("EQ (01V96)", "eq.on", EQ), ("COMP (01V96)", "comp.on", COMP)
    return [gate, comp, eq] if MIX.get("comp.loc", n - 1) == 0 else [gate, eq, comp]


def eq_types(c, pre=""):
    """tipo de cada banda (códigos BANDTYPE do ReaEQ) e se ela está ligada (filtro HPF/LPF desligado = 0)"""
    g = lambda k: MIX.get(pre + k, c)
    lq, hq = g("eq.lowQ"), g("eq.hiQ")
    for k, q in (("eq.lowQ", lq), ("eq.hiQ", hq)):
        if q <= 40:
            last_q[(pre + k, c)] = q   # Q normal atual (vale também pra mudança feita na mesa)
    low = "0" if lq == 41 else "4" if lq == 44 else "8"
    high = "1" if hq == 42 else "3" if hq == 43 else "8"
    lon = "0" if lq == 44 and not g("eq.hpfOn") else "1"
    hon = "0" if hq == 43 and not g("eq.lpfOn") else "1"
    return [low, "8", "8", high], [lon, "1", "1", hon]


def chan_lines(n, with_meters):
    c, aux = idx(n), n > NCH
    seq[0] += 1
    out = ["Z|ok|48000|%d" % seq[0], "C|%d" % n, "U|%d" % eq_can_undo(n)]
    meters = []
    grs = {"GATE (01V96)": 5, "COMP (01V96)": 3}
    for f, (fname, onkey, params) in enumerate(chain(n)):
        out.append("|".join(map(str, ["FX", n, f, "", fname, MIX.get(onkey, c), -1, 0, ""])))
        for i, label, sp in params:
            r = MIX.get(sp["key"], c)
            out.append("|".join(map(str, ["P", n, f, i, label, "%.5f" % max(0, min(1, sp["norm"](r))), sp["fmt"](r), ""])))
        if fname.startswith("EQ"):
            ty, on = eq_types(c, "aux." if aux else "")
            out.append("E|%d|%d|%s|%s" % (n, f, ",".join(ty), ",".join(on)))
        if fname in grs:
            gr = MIX.meter(2 if aux else 0, grs[fname], c)
            gr = 0.0 if gr <= -149 else max(0.0, min(70.0, -gr))   # GR vem como ganho: 0 dB = sem redução (conferir na mesa: /diag)
            meters.append("G|%d|%d|%.2f" % (n, f, gr if gr >= 0.1 else 0.0))
    if with_meters and aux:   # AUX: entrada do master e a saída do último da fila (EQ ou compressor)
        m, mx = MIX.meter(2, 0, c), MIX.meter(2, 0, c, True)
        p = 2 if chain(n)[-1][0].startswith("COMP") else 1
        o, ox = MIX.meter(2, p, c), MIX.meter(2, p, c, True)
        if o <= -149:   # a mesa não respondeu esse ponto: usa o medidor do próprio AUX
            o, ox = m, mx
        meters.append("M|%d|%d|%d|%d|%d" % (n, round(m * 10), round(o * 10), round(mx * 10), round(ox * 10)))
    elif with_meters:
        an = RTA["an"]
        if an and RTA["on"] == n and an.hex and time.time() - an.at < 0.5:   # espectro do AUX 6 (só este canal está nele)
            meters.append("R|%d|%s|%s" % (n, an.hex, an.hex))
        last = chain(n)[-1][0]
        post_p = 2 if last.startswith("COMP") else 1
        pre, post = MIX.meter(0, 0, c), MIX.meter(0, post_p, c)
        prex, postx = MIX.meter(0, 0, c, True), MIX.meter(0, post_p, c, True)
        meters.append("M|%d|%d|%d|%d|%d" % (n, round(pre * 10), round(post * 10), round(prex * 10), round(postx * 10)))
    return out, meters


def find_param(n, f, i):
    ch = chain(n)
    if not (0 <= f < len(ch)):
        return None, None
    for pi, _, sp in ch[f][2]:
        if pi == i:
            return ch[f], sp
    return ch[f], None


FX_LAST_CMD = {}
FXLIBS = os.path.join(HERE, "fxlibs.json")   # nomes das libraries do usuário (45-128) vistos na mesa (fora do git)
fxlibs = {}
try:
    fxlibs = {int(k): v for k, v in json.load(open(FXLIBS, encoding="utf-8")).items()}
except Exception:
    pass


def fx_lib_name(num):
    return Y.EFF_PRESETS[num - 1] if 1 <= num <= len(Y.EFF_PRESETS) else fxlibs.get(num, "")


def learn_fxlib(e):
    """a mesa não manda o nome das libraries do usuário: guarda o nome quando uma delas está carregada no efeito"""
    num, title = MIX.get("lib11.1", e), MIX.fx_title(e)
    if len(Y.EFF_PRESETS) < num <= 128 and title and fxlibs.get(num) != title and not MIX.get("lib11.2", e):
        fxlibs[num] = title
        if isinstance(MIX.link, Sim01V96):
            return   # simulador: não grava nomes de mentira no arquivo da mesa de verdade
        try:
            json.dump({str(k): v for k, v in sorted(fxlibs.items())}, open(FXLIBS, "w", encoding="utf-8"), ensure_ascii=False)
        except OSError:
            pass


# ----- grupos (mute groups e fader groups dos canais 1-32) -----
# Quem participa fica NA MESA (kInputGroup). O nome do grupo e a memória do mute (quem estava aberto) ficam no PC, em grupos.json.
GRUPOS = os.path.join(HERE, "grupos.json")   # fora do git, como o abas.json
grp_lock = threading.RLock()
grp_nomes, MUTED, LINK = {}, {}, {}   # {"m1": nome}; {grupo: canais que o mute fechou}; {grupo: arrasto do fader group}
try:
    _g = json.load(open(GRUPOS, encoding="utf-8"))
    grp_nomes = {str(k): str(v) for k, v in _g.get("nomes", {}).items()}
    MUTED = {int(k): [int(c) for c in v] for k, v in _g.get("mudos", {}).items()}
except FileNotFoundError:
    pass
except Exception as _e:
    log("grupos.json estragado, começando sem nomes:", _e)


def grp_save():
    mudos = {} if isinstance(MIX.link, Sim01V96) else {str(k): v for k, v in MUTED.items()}   # simulador: não mistura com a mesa de verdade
    try:
        with open(GRUPOS + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"nomes": grp_nomes, "mudos": mudos}, f, ensure_ascii=False, indent=1)
        os.replace(GRUPOS + ".tmp", GRUPOS)
    except OSError as e:
        log("grupos: não salvei", e)


def grp_reset():
    """cena nova: ON e grupos vêm da cena, a memória do mute não vale mais"""
    with grp_lock:
        LINK.clear()
        if MUTED:
            MUTED.clear(); grp_save()


def grp_members(kind, g):
    with MIX.lock:
        return [c for c in range(NCH) if MIX.v.get(("grp.%s%d" % (kind, g), c))]


def grp_prune():
    """canal que o mute fechou e alguém abriu sozinho depois sai da memória"""
    for g in list(MUTED):
        MUTED[g] = [c for c in MUTED[g] if not MIX.get("on", c)]
        if not MUTED[g]:
            del MUTED[g]


def mute_group(g, want):
    """want=True fecha todos os canais do grupo; False abre só os que estavam abertos antes. Repetir o mesmo pedido não faz nada."""
    with grp_lock:
        grp_prune()
        mem = grp_members("m", g)
        on = [c for c in mem if MIX.get("on", c)]
        if not mem or want == (not on):
            return
        # a mesa pode inverter o grupo inteiro quando um canal muda: desliga o grupo durante a troca e devolve como estava
        ligado = MIX.get("grp.mon%d" % g, 0)
        if ligado:
            MIX.set("grp.mon%d" % g, 0, 0)
        if want:
            MUTED[g] = sorted({c for c in MUTED.get(g, []) if c in mem} | set(on))
            for c in on:
                MIX.set("on", c, 0)
        else:
            for c in [c for c in MUTED.pop(g, []) if c in mem] or mem:
                hold = next((h for h in MUTED if c in grp_members("m", h)), None)
                if hold:   # outro mute group ainda segura este canal: quem abre é ele
                    MUTED[hold] = sorted(set(MUTED[hold]) | {c})
                else:
                    MIX.set("on", c, 1)
        if ligado:
            MIX.set("grp.mon%d" % g, 0, 1)
        grp_save()
    threading.Timer(0.4, lambda: MIX.link and MIX._burst([Y.request(MIX.dev, "on", c) for c in mem])).start()   # confere o que a mesa fez


def fader_db(v):
    x = Y.fader_to_lin(v)
    return 20 * math.log10(x) if x > 0 else -math.inf


def link_flush(g):
    """manda os outros faders do grupo (no máximo a cada 60 ms, pra não entupir o MIDI)"""
    with grp_lock:
        s = LINK.get(g)
        if not s:
            return
        s["timer"], s["sent"] = None, time.time()
        c, val = s["want"]
        d = fader_db(val) - fader_db(s["base"][c])
        for m in s["mem"]:
            if m == c:
                continue
            b = fader_db(s["base"][m])
            new = 0 if math.isinf(b) or math.isinf(d) else Y.lin_to_fader(10 ** ((b + d) / 20))
            new = max(0, min(1023, int(round(new))))
            if new != MIX.get("fader", m):
                MIX.set("fader", m, new)
            s["last"][m] = new


def fader_move(c, val):
    """fader do canal c; se ele está num fader group ligado, os outros andam os mesmos dB. A diferença entre eles é guardada
    mesmo se algum bater no topo ou no fundo, até alguém mexer num deles por fora."""
    val = max(0, min(1023, int(round(val))))
    with grp_lock:
        g = next((g for g in range(1, 9) if MIX.get("grp.fon%d" % g, 0) and MIX.v.get(("grp.f%d" % g, c))), 0)
        mem = grp_members("f", g) if g else []
        if len(mem) < 2:
            MIX.set("fader", c, val)
            return
        now, s, cur = time.time(), LINK.get(g), {m: MIX.get("fader", m) for m in mem}
        if not s or s["mem"] != mem or (now - s["t"] > 1.5 and any(abs(cur[m] - s["last"][m]) > 2 for m in mem)):
            if s and s["timer"]:
                s["timer"].cancel()
            s = LINK[g] = {"mem": mem, "base": cur, "last": dict(cur), "timer": None, "sent": 0, "t": now, "chk": None}
        MIX.set("fader", c, val)
        s["t"], s["last"][c], s["want"] = now, val, (c, val)
        if s["chk"]:
            s["chk"].cancel()
        # parou de mexer: relê os faders do grupo, pra página mostrar o que a mesa fez de verdade
        s["chk"] = threading.Timer(0.5, lambda: MIX.link and MIX._burst([Y.request(MIX.dev, "fader", m) for m in mem]))
        s["chk"].daemon = True
        s["chk"].start()
        if s["base"][c] == 0:   # estava no fundo: não dá pra saber quantos dB subiu, então sobe sozinho
            LINK.pop(g)
        elif not s["timer"]:
            wait = 0.06 - (now - s["sent"])
            if wait <= 0:
                link_flush(g)
            else:
                s["timer"] = threading.Timer(wait, link_flush, args=(g,))
                s["timer"].daemon = True
                s["timer"].start()


def grupos_json():
    with grp_lock:
        grp_prune()
        out = {"lido": all((k, c) in MIX.got for k in Y.GRP_PARAMS for c in range(NCH)), "m": [], "f": []}
        for g in range(1, 9):
            mem = grp_members("m", g)
            out["m"].append({"nome": grp_nomes.get("m%d" % g, ""), "c": [c + 1 for c in mem],
                             "on": int(bool(mem) and not any(MIX.get("on", c) for c in mem)), "mem": int(g in MUTED)})
            out["f"].append({"nome": grp_nomes.get("f%d" % g, ""), "c": [c + 1 for c in grp_members("f", g)], "on": MIX.get("grp.fon%d" % g, 0)})
        return json.dumps(out, ensure_ascii=False)


def grupos_edit(d):
    """{tipo: "m"|"f", g: 1-8, nome, canais: [1-32]}: grava na mesa só o que mudou. Um canal fica em um fader group só."""
    kind, g, chs = d.get("tipo"), d.get("g"), d.get("canais")
    if kind not in ("m", "f") or type(g) is not int or not 1 <= g <= 8 or not isinstance(chs, list) or any(type(c) is not int or not 1 <= c <= NCH for c in chs):
        raise ValueError("pedido inválido")
    want = {c - 1 for c in chs}
    with grp_lock:
        for c in range(NCH):
            for h in range(1, 9):
                k = "grp.%s%d" % (kind, h)
                v = int(c in want) if h == g else 0 if kind == "f" and c in want else None
                if v is not None and MIX.v.get((k, c)) != v:
                    MIX.set(k, c, v)
        nome = " ".join(clean(str(d.get("nome", ""))).split())[:12].strip()
        grp_nomes.pop("%s%d" % (kind, g), None)
        if nome:
            grp_nomes["%s%d" % (kind, g)] = nome
        if kind == "m" and g in MUTED:
            MUTED[g] = [c for c in MUTED[g] if c in want]
        LINK.clear()
        grp_save()
    return grupos_json()


def apply_bridge(cmds):
    for cmd in filter(None, cmds.split(",")):
        kind, _, rest = cmd.partition(".")
        addr, _, val = rest.partition("=")
        val, _, gid = val.partition("@")   # código do toque (pro desfazer do EQ)
        try:
            nums = [int(x) for x in addr.split(".")]
        except ValueError:
            continue
        if kind == "f":
            MIX.focus[nums[0]] = time.time()
            continue
        if kind == "x":   # trocar o programa do efeito: x.<efeito 1-4>=<library 1-128> (a página reenvia até o ack: só uma vez)
            if nums and val.isdigit():
                k = (nums[0], int(val))
                if FX_LAST_CMD.get(k, 0) < time.time() - 4:
                    FX_LAST_CMD.clear(); FX_LAST_CMD[k] = time.time()
                    MIX.fx_recall(nums[0] - 1, int(val))
            continue
        if kind == "t":   # tipo de curva da banda LOW/HIGH do EQ: t.<n>.<banda 0|3>=pk|sh|fl|on|off
            if len(nums) == 2:
                eq_set_type(nums[0], nums[1], val, gid)
            continue
        if kind == "e":   # colar o EQ inteiro: e.<n>=<15 valores crus separados por _>
            try:
                eq_apply(nums[0], [int(x) for x in val.split("_")], gid)
            except ValueError:
                pass
            continue
        if kind == "u":   # desfazer a última mexida do EQ: u.<n>=<código do pedido>
            if nums and 1 <= nums[0] <= NCH + NAUX and val:
                eq_undo(nums[0], val)
            continue
        if kind == "m":   # mute group: m.<1-8>=1 fecha, 0 abre
            if nums and 1 <= nums[0] <= 8 and val in ("0", "1"):
                mute_group(nums[0], val == "1")
            continue
        if kind == "g":   # fader group ligado/desligado: g.<1-8>=1|0
            if nums and 1 <= nums[0] <= 8 and val in ("0", "1"):
                MIX.set("grp.fon%d" % nums[0], 0, int(val))
            continue
        if kind == "s":   # envio PRE/POST: s.<canal>.<envio 0-7>=1 (PRE) | 0 (POST). O AUX do RTA fica de fora
            if len(nums) == 2 and 1 <= nums[0] <= NCH and 0 <= nums[1] < NAUX and nums[1] + 1 != RTA_AUX and val in ("0", "1"):
                MIX.set("send%d.pre" % (nums[1] + 1), nums[0] - 1, int(val))
            continue
        if kind == "r":   # EQ aberto com RTA ON: este canal vai sozinho pro AUX 6
            if nums and 1 <= nums[0] <= NCH:
                RTA["pede"], RTA["t"] = nums[0], time.time()
            continue
        if not nums or not (1 <= nums[0] <= NCH + NAUX) or len(nums) < 2:
            continue
        n, c = nums[0], idx(nums[0])
        fx, sp = find_param(n, nums[1], nums[2] if len(nums) > 2 else -1)
        put = lambda k, v: eq_set(n, k, v, gid) if k.replace("aux.", "").startswith("eq.") else MIX.set(k, c, v)
        if kind == "b" and fx:
            MIX.set(fx[1], c, 1 if val == "1" else 0)
        elif kind == "p" and sp:
            put(sp["key"], sp["from_norm"](max(0.0, min(1.0, float(val)))))
        elif kind == "v" and sp:
            v = math.inf if val == "inf" else -math.inf if val == "-inf" else float(val)
            if v == -math.inf:
                v = -1e6
            put(sp["key"], sp["from_val"](v))


def send_line(num, y):
    a = y + 1
    if not (1 <= num <= NCH) or not (1 <= a <= NAUX):
        return "SEND\t%d\t%d\t0\t0.000000\t0.000000\t-1" % (num, y)
    c = num - 1
    flags = 0 if MIX.get("send%d.on" % a, c) else 8
    return "SEND\t%d\t%d\t%d\t%.6f\t0.000000\t%d\t%d" % (num, y, flags, Y.fader_to_lin(MIX.get("send%d.level" % a, c)), AUX0 + a, MIX.get("send%d.pre" % a, c))


def rta_route():
    """'Solo' do RTA no AUX 6: o canal pedido manda PRE-fader em 0 dB, os outros zerados. Sem pedido há 2,5 s, zera todos."""
    while True:
        want = RTA["pede"] if time.time() - RTA["t"] < 2.5 else 0
        if want != RTA["on"] and MIX.link:
            a, msgs = RTA_AUX, []
            for c in range(NCH):
                vals = {"send%d.pre" % a: 1, "send%d.on" % a: 1, "send%d.level" % a: Y.lin_to_fader(1.0)} if c + 1 == want else {"send%d.level" % a: 0}
                for k, v in vals.items():
                    MIX.set(k, c, v, send=False)
                    msgs.append(Y.change(MIX.dev, k, c, MIX._to_dev(k, v)))
            if want:   # master do AUX ligado em 0 dB, senão nada sai pra Q12 (fica só o chiado da entrada)
                for k, v in (("aux.on", 1), ("aux.fader", Y.lin_to_fader(1.0, True))):
                    MIX.set(k, a - 1, v, send=False)
                    msgs.append(Y.change(MIX.dev, k, a - 1, MIX._to_dev(k, v)))
            MIX._burst(msgs)
            log("RTA: AUX %d %s" % (a, "só com o canal %d" % want if want else "zerado em todos os canais"))
            RTA["on"] = want
        time.sleep(0.2)


def toggle(name, ch):
    MIX.set(name, ch, 0 if MIX.get(name, ch) else 1)


def handle(cmd):
    parts = cmd.split("/")
    if cmd == "TRACK":
        fxmap = MIX.fx_of_aux()
        return "\n".join(track_line(n, fxmap) for n in range(0, NCH + NAUX + 1))
    if cmd == "GRUPOS":
        return "GRUPOS\t" + grupos_json()
    if cmd == "TRANSPORT":
        t = "".join(MIX.title).strip()
        lbl = ("%02d " % MIX.scene if MIX.scene else "") + (t or "--")
        return "TRANSPORT\t0\t0.000000\t0\t%s\t%s" % (clean(lbl), clean(lbl))
    if parts[0] == "GET" and len(parts) == 5 and parts[1] == "TRACK" and parts[3] == "SEND":
        return send_line(int(parts[2]), int(parts[4]))
    if parts[0] == "GET" and len(parts) == 4 and parts[1] == "TRACK" and parts[3] == "B_PHASE":
        n = int(parts[2])
        return "GET/TRACK/%d/B_PHASE\t%d" % (n, MIX.get("phase", n - 1) if 1 <= n <= NCH else 0)
    if cmd.startswith("GET/EXTSTATE/IGREJA/"):
        key = parts[3]
        if key == "state":
            return "EXTSTATE\tIGREJA\tstate\t" + "^".join("A|%s|%s" % (c, acks[c]) for c in ack_order)
        if key[:1] in "cm" and key[1:].isdigit():
            n = int(key[1:])
            if not (1 <= n <= NCH + NAUX) or time.time() - MIX.focus.get(n, 0) > 6:
                return "EXTSTATE\tIGREJA\t%s\t" % key
            lines, meters = chan_lines(n, key[0] == "m")
            body = lines if key[0] == "c" else [lines[0]] + meters
            return "EXTSTATE\tIGREJA\t%s\t" % key + "^".join(body)
        return "EXTSTATE\tIGREJA\t%s\t" % key
    if cmd.startswith("SET/EXTSTATE/IGREJA/in/"):
        msg = urllib.parse.unquote(cmd[len("SET/EXTSTATE/IGREJA/in/"):])
        head, _, cmds = msg.partition("|")
        client, _, s = head.partition(":")
        apply_bridge(cmds)
        if client not in acks:
            ack_order.append(client)
            if len(ack_order) > 8:
                acks.pop(ack_order.pop(0), None)
        acks[client] = s
        return ""
    if parts[0] == "SET" and parts[1] == "TRACK" and len(parts) >= 4:
        n = int(parts[2])
        what = parts[3]
        val = parts[4].rstrip("eg") if len(parts) > 4 else ""
        if n == 0:
            if what == "VOL": MIX.set("st.fader", 0, Y.lin_to_fader(float(val), True))
            elif what == "MUTE": toggle("st.on", 0)
            elif what == "PAN": MIX.set("st.bal", 0, float(val) * 63)
        elif n <= NCH:
            c = n - 1
            if what == "VOL": fader_move(c, Y.lin_to_fader(float(val)))
            elif what == "MUTE": toggle("on", c)
            elif what == "SOLO": toggle("solo", c)
            elif what == "PAN": MIX.set("pan", c, float(val) * 63)
            elif what == "B_PHASE": MIX.set("phase", c, int(float(val)))
            elif what == "SEND" and len(parts) >= 7:
                a = int(parts[4]) + 1
                if parts[5] == "VOL": MIX.set("send%d.level" % a, c, Y.lin_to_fader(float(parts[6].rstrip("eg"))))
                elif parts[5] == "MUTE": toggle("send%d.on" % a, c)
        elif n <= NCH + NAUX:
            a = n - AUX0 - 1
            if what == "VOL": MIX.set("aux.fader", a, Y.lin_to_fader(float(val), True))
            elif what == "MUTE": toggle("aux.on", a)
        return ""
    return ""


def diag_text():
    now = time.time()
    out = ["01V96 StageMix - diagnóstico", "",
           "ligação: %s" % ("simulador" if isinstance(MIX.link, Sim01V96) else "MIDI" if MIX.link else "nenhuma"),
           "mensagens recebidas da mesa: %d (última há %.1f s)" % (MIX.rx_count, now - MIX.last_rx if MIX.last_rx else -1),
           "parâmetros já lidos: %d" % len(MIX.got), "cena: %s %s" % (MIX.scene, "".join(MIX.title).strip()), "",
           "medidores por pedido (grupo 0 = canais, 2 = AUX, 4 = Stereo):"]
    with MIX.lock:
        for (g, p), (c, cnt, _) in sorted(MIX.meter_regs.items()):
            st = MIX.meter_stat.get((g, p), [0, 0, 0.0, 0])
            raws = [MIX.meter_raw.get((g, p, c + k), 0) for k in range(cnt)]
            top = max(raws) if raws else 0
            out.append("  %d.%d canais %d-%d: %d respostas, %d descartadas, última há %s, %d valores, maior 0x%04X (%.1f dB)" % (
                g, p, c + 1, c + cnt, st[0], st[1], "%.1f s" % (now - st[2]) if st[2] else "nunca", st[3], top, Y.meter_db(top)))
    out += ["", "medidores com sinal (grupo.ponto.canal = valor cru -> dB):"]
    with MIX.lock:
        for k in sorted(MIX.meter_raw)[:80]:
            if MIX.meter_raw[k]:
                out.append("  %d.%d.%d = 0x%04X -> %.1f dB" % (k[0], k[1], k[2] + 1, MIX.meter_raw[k], Y.meter_db(MIX.meter_raw[k])))
    # efeitos: o que a mesa respondeu sobre a entrada de cada efeito (pra conferir o formato da planilha)
    out += ["", "efeitos (entrada: 0 = nada, 1-8 = AUX1-8):"]
    with MIX.lock:
        got = {k: MIX.v.get(k) for k in MIX.got if k[0].startswith("fx.in")}
    for e in range(NFX):
        ins = ["fx.in%d=%s" % (i, got.get(("fx.in%d" % i, e), "-")) for i in (0, 1)]
        out.append("  EFFECT %d (canal %d): %s | programa: %s" % (e + 1, e, " ".join(ins), MIX.fx_title(e) or "-"))
    out.append("  tipo (fx.tipo): " + "  ".join("EFFECT %d=%s" % (e + 1, MIX.v.get(("fx.tipo", e), "-")) for e in range(NFX)))
    fxm = MIX.fx_of_aux()
    out.append("  AUX que a página trata como FX: %s" % (", ".join("AUX%d -> EFFECT %d" % (a + 1, e) for a, e in sorted(fxm.items())) or "nenhum (usa o nome do AUX)"))
    out += ["", "biblioteca (SÓ LEITURA, nada é gravado; índices 0-5, '-' = a mesa não respondeu):"]
    with MIX.lock:
        for el in Y.LIB_EL:
            out.append("  %02X: %s" % (el, " ".join(str(MIX.v.get(("lib%02X.%d" % (el, i), 0), "-")) for i in range(6))))
        # planilha: 0A cena, 0B/0C patch, 0D canal, 0E EQ, 0F gate, 10 comp, 11 EFEITO (canal = efeito), 12-14 GEQ/B2S/monitor
        # índices: 0 Now (número da library chamada), 1 Last, 2 EditFlag, 3 UndoStatus, 4 UndoKind (Store/Recall/Undo/Clear), 5 UndoNum
        out.append("  biblioteca de efeito (elemento 11, Now = número da library):")
        for e in range(NFX):
            vals = [MIX.v.get(("lib11.%d" % i, e), "-") for i in range(6)]
            out.append("    EFFECT %d: Now=%s Last=%s Edit=%s | %s" % (e + 1, vals[0], vals[1], vals[2], MIX.fx_title(e) or "-"))
    out += ["", "grupos dos canais (ligado na mesa; canais):"]
    for k, nm in (("m", "MUTE"), ("f", "FADER")):
        for g in range(1, 9):
            mem = grp_members(k, g)
            if mem:
                out.append("  %s %d: ligado=%d canais %s" % (nm, g, MIX.get("grp.%son%d" % (k, g), 0), " ".join(str(c + 1) for c in mem)))
    out.append("  modo group master da mesa: fader=%d mute=%d (0 = grupo normal)" % (MIX.get("grp.fmaster", 0), MIX.get("grp.mmaster", 0)))
    out += ["", "sem resposta na última leitura: %d" % len(MIX.faltou)]
    out += ["  %s ch%d" % (n, c + 1) for n, c in MIX.faltou[:40]]
    an = RTA["an"]
    out += ["", "RTA: entrada de áudio %s | %s | AUX %d com: %s" % (RTA["dev"], an.erro if an and an.erro else "%d Hz, último quadro há %.1f s" % (an.sr, now - an.at) if an and an.at else "sem áudio",
                                                                RTA_AUX, "canal %d" % RTA["on"] if RTA["on"] else "nenhum canal")]
    if an and an.dev is not None and an.reopens:
        out.append("RTA: captura reaberta %d vezes desde que o servidor ligou" % an.reopens)
    out += ["", "versão: %s | atualização automática: %s" % (VERSAO[:7] or "?", AUTO["estado"])]
    out += ["", "mensagem f0 43 10 3e 0d 7f f7 recebida %d vezes (não mostrada abaixo)" % MIX.heartbeat]
    out += ["", "últimas mensagens:"] + ["  " + x for x in list(MIX.recent)[::-1]]
    return "\n".join(out)


# ----- atualização automática pelo GitHub (só quando roda pelo INICIAR AUTOMATICO, no PC da igreja) -----
GIT = shutil.which("git") or next((p for p in (r"C:\Program Files\Git\cmd\git.exe",) if os.path.exists(p)), None)
LAST_USE = [0.0]            # hora do último pedido da página
AUTO = {"estado": "desligada (só no INICIAR AUTOMATICO)"}
IDLE_S, CHECK_S = 600, 300  # só atualiza com 10 min sem ninguém usando; confere o GitHub a cada 5 min


def git(*args):
    return subprocess.run([GIT, *args], cwd=HERE, capture_output=True, text=True, timeout=120,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


VERSAO = ""
try:
    VERSAO = git("rev-parse", "HEAD").stdout.strip() if GIT else ""
except Exception:
    pass


def under_auto_loop():
    """True se o pai é o INICIAR AUTOMATICO.bat (aí, ao sair, o .bat liga o servidor de novo em 15 s)"""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "(Get-CimInstance Win32_Process -Filter 'ProcessId=%d').CommandLine" % os.getppid()],
                           capture_output=True, text=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return "INICIAR AUTOMATICO" in r.stdout.upper()
    except Exception:
        return False


def auto_update():
    if not GIT or not under_auto_loop():
        return
    AUTO["estado"] = "ligada, conferindo o GitHub a cada 5 min"
    time.sleep(60)
    while True:
        try:
            if git("fetch", "-q", "origin").returncode == 0:
                head, new = git("rev-parse", "HEAD").stdout.strip(), git("rev-parse", "origin/main").stdout.strip()
                # só anda pra frente: se este PC tiver commit que não está no GitHub, não mexe
                if head and new and head != new and git("merge-base", "--is-ancestor", head, new).returncode == 0:
                    if time.time() - LAST_USE[0] > IDLE_S:
                        log("Atualização: versão nova no GitHub (%s) e ninguém usando a página. Atualizando e reiniciando..." % new[:7])
                        git("stash", "push", "-u", "-m", "mudancas locais antes de atualizar (automatico)")
                        r = git("reset", "--hard", "origin/main")
                        if r.returncode == 0:
                            os._exit(0)   # o INICIAR AUTOMATICO liga de novo em 15 s, já com a versão nova
                        log("Atualização falhou:", r.stderr.strip())
                    elif AUTO["estado"] != "versão nova esperando ninguém usar a página":
                        AUTO["estado"] = "versão nova esperando ninguém usar a página"
                        log("Atualização: versão nova no GitHub (%s); espera 10 min sem ninguém usando a página." % new[:7])
        except Exception as e:
            log("Atualização automática:", e)
        time.sleep(CHECK_S)


ABAS = os.path.join(HERE, "abas.json")   # abas custom (fora do git: o ATUALIZAR.bat não mexe)
abas_lock = threading.Lock()


def clean_abas(data):
    """valida o que a página mandou: [{nome, canais: [1-32], aux: [33-40]}], no máximo 20 abas"""
    if not isinstance(data, list):
        raise ValueError("lista esperada")
    out = []
    for a in data[:20]:
        if not isinstance(a, dict):
            raise ValueError("aba inválida")
        nums = lambda k, lo, hi: sorted({int(x) for x in a.get(k, []) if isinstance(x, (int, float)) and lo <= int(x) <= hi})
        out.append({"nome": clean(str(a.get("nome", "")))[:12].strip() or "CUSTOM",
                    "canais": nums("canais", 1, NCH), "aux": nums("aux", AUX0 + 1, AUX0 + NAUX)})
    return out


EQS = os.path.join(HERE, "eqs.json")   # EQs prontos com nome (fora do git, como o abas.json; nada disso vai pra memória da mesa)
eqs_lock = threading.Lock()


def eq_valid(v):
    return isinstance(v, list) and len(v) == len(EQ_SNAP) and all(type(x) is int and Y.P[k][4] <= x <= Y.P[k][5] for k, x in zip(EQ_SNAP, v))


def eqs_load():
    """lista salva; arquivo estragado dá erro (melhor não salvar do que apagar os EQs por cima)"""
    try:
        data = json.load(open(EQS, encoding="utf-8"))
    except FileNotFoundError:
        return []
    return [e for e in data if isinstance(e, dict) and e.get("nome") and eq_valid(e.get("v"))]


def eqs_edit(d):
    """{op: salvar, nome, v} (nome igual = substitui) ou {op: apagar, nome}. Uma mudança por vez: dois aparelhos não se atropelam"""
    nome = " ".join(clean(str(d.get("nome", ""))).split())[:24].strip()
    if not nome or d.get("op") not in ("salvar", "apagar") or (d["op"] == "salvar" and not eq_valid(d.get("v"))):
        raise ValueError("pedido inválido")
    with eqs_lock:
        lst = [e for e in eqs_load() if e["nome"].casefold() != nome.casefold()]
        if d["op"] == "salvar":
            if len(lst) >= 200:
                raise ValueError("limite de 200 EQs")
            lst.append({"nome": nome, "v": d["v"]})
        lst.sort(key=lambda e: e["nome"].casefold())
        with open(EQS + ".tmp", "w", encoding="utf-8") as f:
            json.dump(lst, f, ensure_ascii=False, indent=1)
        os.replace(EQS + ".tmp", EQS)
    return lst


class H(http.server.SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"   # mantém a conexão aberta: o celular não abre ~40 conexões novas por segundo no Wi-Fi
    timeout = 30                    # conexão parada (celular dormiu) libera a thread

    def __init__(self, *a, **k):
        super().__init__(*a, directory=HERE, **k)

    def do_POST(self):
        if self.path == "/grupos":
            try:
                n = int(self.headers.get("Content-Length", 0))
                if not 0 < n <= 4096:
                    raise ValueError("tamanho")
                body = grupos_edit(json.loads(self.rfile.read(n).decode("utf-8")))
            except Exception as e:
                log("grupos: não salvei", e)
                self.send_error(400); return
            return self._text(body, "application/json; charset=utf-8")
        if self.path == "/eqs":
            try:
                n = int(self.headers.get("Content-Length", 0))
                if not 0 < n <= 4096:
                    raise ValueError("tamanho")
                lst = eqs_edit(json.loads(self.rfile.read(n).decode("utf-8")))
            except Exception as e:
                log("EQs prontos: não salvei", e)
                self.send_error(400); return
            return self._text(json.dumps(lst, ensure_ascii=False), "application/json; charset=utf-8")
        if self.path != "/abas":
            self.send_error(404); return
        try:
            n = int(self.headers.get("Content-Length", 0))
            if not 0 < n <= 65536:
                raise ValueError("tamanho")
            abas = clean_abas(json.loads(self.rfile.read(n).decode("utf-8")))
            with abas_lock:
                tmp = ABAS + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(abas, f, ensure_ascii=False, indent=1)
                os.replace(tmp, ABAS)   # grava inteiro ou nada (não corrompe se cair no meio)
        except Exception as e:
            log("abas: não salvei", e)
            self.send_error(400); return
        self._text(json.dumps(abas, ensure_ascii=False), "application/json; charset=utf-8")

    def log_message(self, *a):
        pass

    def _text(self, body, ctype="text/plain; charset=utf-8"):
        b = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith("/_/"):
            LAST_USE[0] = time.time()
            out = []
            for c in self.path[3:].split(";"):
                if not c:
                    continue
                try:
                    r = handle(c if c.startswith("SET/EXTSTATE") else urllib.parse.unquote(c))
                except Exception as e:
                    log("erro no comando", c[:80], e)
                    r = ""
                if r:
                    out.append(r)
            return self._text("\n".join(out) + "\n")
        if self.path in ("/", "/index.html"):
            self.send_response(302); self.send_header("Location", "/stagemix.html"); self.send_header("Content-Length", "0"); self.end_headers(); return
        if self.path == "/abas":
            with abas_lock:
                try:
                    body = open(ABAS, encoding="utf-8").read()
                except FileNotFoundError:
                    body = "[]"
            return self._text(body, "application/json; charset=utf-8")
        if self.path == "/fxlibs":   # lista pra trocar o programa do efeito: presets + libraries do usuário já vistas
            for e in range(NFX):
                learn_fxlib(e)
            lst = [{"n": i + 1, "nome": nm} for i, nm in enumerate(Y.EFF_PRESETS)] + [{"n": k, "nome": v, "user": 1} for k, v in sorted(fxlibs.items())]
            return self._text(json.dumps({"libs": lst, "so12": list(Y.EFF_ONLY_12)}, ensure_ascii=False), "application/json; charset=utf-8")
        if self.path == "/eqs":
            try:
                with eqs_lock:
                    lst = eqs_load()
            except Exception as e:
                log("EQs prontos: não consegui ler o eqs.json", e)
                self.send_error(500); return
            return self._text(json.dumps(lst, ensure_ascii=False), "application/json; charset=utf-8")
        if self.path.startswith("/eq/"):   # valores crus do EQ de um canal/AUX, pra copiar
            n = int(self.path[4:]) if self.path[4:].isdigit() else 0
            if not 1 <= n <= NCH + NAUX:
                self.send_error(404); return
            return self._text(json.dumps({"v": eq_snap(n)}), "application/json; charset=utf-8")
        if self.path == "/versao":   # a página recarrega sozinha quando muda (servidor atualizado)
            return self._text(VERSAO)
        if self.path.startswith("/diag"):
            return self._text(diag_text())
        p = self.path.split("?")[0]
        if p == "/sw.js":   # instalar como app: o service worker tem que vir da raiz
            return self._text(open(os.path.join(HERE, "app", "sw.js"), encoding="utf-8").read(), "text/javascript; charset=utf-8")
        if p == "/app/manifest.json":
            return self._text(open(os.path.join(HERE, "app", "manifest.json"), encoding="utf-8").read(), "application/manifest+json")
        if p not in ("/stagemix.html", "/favicon.ico", "/app/icone-180.png", "/app/icone-192.png", "/app/icone-512.png"):
            self.send_error(404); return
        return super().do_GET()


def lan_ips():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(("10.255.255.255", 1)); ips.add(s.getsockname()[0]); s.close()
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127."))


def main():
    ap = argparse.ArgumentParser(description="Ponte StageMix <-> Yamaha 01V96")
    ap.add_argument("--simular", action="store_true", help="usa uma mesa de mentira")
    ap.add_argument("--listar", action="store_true", help="lista as portas MIDI e sai")
    ap.add_argument("--porta", type=int, default=8096, help="porta web (padrão 8096)")
    ap.add_argument("--midi", default=None, help="porta MIDI: número ou parte do nome (padrão: procura '01V96')")
    ap.add_argument("--canal", type=int, default=1, help="canal MIDI (Tx/Rx da mesa), 1-16")
    ap.add_argument("--audio", default=None, help="entrada de áudio do RTA: número ou parte do nome (padrão: procura 'Q12'/'Teyun')")
    ap.add_argument("--fader-low", action="store_true", help="mesa com Fader Resolution LOW (0-255)")
    a = ap.parse_args()
    MIX.dev = max(0, min(15, a.canal - 1))
    MIX.low_res = a.fader_low
    log("Fader Resolution esperado na mesa: %s" % ("LOW (0-255)" if MIX.low_res else "HIGH (0-1023)"))
    if a.listar or not a.simular:
        import midi_win as M
        ins, outs = M.input_names(), M.output_names()
        print("Entradas MIDI:", *["  %d: %s" % x for x in enumerate(ins)] or ["  (nenhuma)"], sep="\n")
        print("Saídas MIDI:", *["  %d: %s" % x for x in enumerate(outs)] or ["  (nenhuma)"], sep="\n")
        import rta
        auds = rta.input_names()
        print("Entradas de áudio (RTA):", *["  %d: %s" % x for x in enumerate(auds)] or ["  (nenhuma)"], sep="\n")
        if a.listar:
            return
        i, o = M.find_port(ins, a.midi), M.find_port(outs, a.midi)
        if i is None or o is None:
            log("NÃO ACHEI A 01V96 nas portas MIDI. Confira: cabo USB ligado, mesa ligada, driver Yamaha USB-MIDI instalado.")
            log("Pra testar sem a mesa: INICIAR (simulador).bat  |  pra escolher a porta: --midi <número>")
            input("Enter pra sair...")
            return
        log("Mesa: entrada '%s' / saída '%s'" % (ins[i], outs[o]))
        MIX.link = M.MidiPort(i, o, MIX.on_midi)
    else:
        log("MODO SIMULADOR (sem mesa)")
        MIX.link = Sim01V96(MIX.on_midi)
    import rta
    auds = rta.input_names()
    k = rta.find_input(auds, a.audio)
    if k is not None:
        RTA["dev"] = "%d: %s" % (k, auds[k])
        RTA["an"] = rta.Analyzer(k, log=log)
    elif a.simular and a.audio is None:
        RTA["dev"] = "simulada (ruído + apito em 2,5 kHz)"
        RTA["an"] = rta.Analyzer(None)
    log("RTA: entrada de áudio %s" % RTA["dev"] if RTA["an"] else
        "RTA: não achei a entrada de áudio (Teyun Q12). Escolha com --audio <número>: " + ", ".join("%d=%s" % x for x in enumerate(auds)))

    def rta_wait():   # a Q12 foi ligada (ou reconhecida pelo Windows) depois: procura de novo a cada 10 s
        while not RTA["an"]:
            time.sleep(10)
            names = rta.input_names()
            k = rta.find_input(names, a.audio)
            if k is not None:
                RTA["dev"] = "%d: %s" % (k, names[k])
                RTA["an"] = rta.Analyzer(k, log=log)
                log("RTA: entrada de áudio %s (apareceu agora)" % RTA["dev"])
    if not RTA["an"] and not (a.audio and str(a.audio).isdigit()):
        threading.Thread(target=rta_wait, daemon=True).start()
    threading.Thread(target=rta_route, daemon=True).start()
    threading.Thread(target=MIX.meter_loop, daemon=True).start()
    threading.Thread(target=MIX.sync, daemon=True).start()

    def watchdog():   # sem resposta nenhuma da mesa: avisa e tenta sincronizar de novo
        time.sleep(4)
        while True:
            if not MIX.rx_count:
                log("A mesa ainda não respondeu. Confira na 01V96: DIO/SETUP > MIDI/HOST (porta USB) e MIDI > SETUP (Parameter Change Tx/Rx ON).")
                threading.Thread(target=MIX.sync, daemon=True).start()
            time.sleep(10)
    threading.Thread(target=watchdog, daemon=True).start()
    threading.Thread(target=auto_update, daemon=True).start()

    socketserver.ThreadingTCPServer.allow_reuse_address = True
    socketserver.ThreadingTCPServer.daemon_threads = True
    with socketserver.ThreadingTCPServer(("0.0.0.0", a.porta), H) as srv:
        log("Pronto. Abra no celular/tablet (mesma rede Wi-Fi):")
        for ip in lan_ips():
            log("   http://%s:%d" % (ip, a.porta))
        log("Neste PC: http://127.0.0.1:%d   |   diagnóstico: /diag" % a.porta)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
