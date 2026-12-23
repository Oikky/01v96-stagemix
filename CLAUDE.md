# 01V96 StageMix

Controle da mesa Yamaha 01V96 pelo celular/tablet com o visual do Yamaha TF StageMix, sem REAPER.
O PC fica ligado na mesa por USB-MIDI; o celular abre a página pelo Wi-Fi (ou pelo Tailscale, de longe).

    celular/tablet --Wi-Fi--> PC (INICIAR.bat, porta 8096) --USB--> 01V96

## Quem é o usuário e como trabalhar
- Técnico de som de igreja (mixa numa Yamaha TF5 e usa REAPER). Não é programador: explicar em linguagem simples.
- Responder sempre em português do Brasil, tom direto e informal.
- Decisões de produto (o que aparece na tela, fluxos) são dele: perguntar antes.
- A interface tem que ser cópia fiel do TF StageMix, peça por peça.
- Commits curtos em pt-BR no formato `Área: o que mudou` (ex.: `Ponte: medidor de GR do compressor`).
- Windows 11, PowerShell. Testar a página em celular e desktop antes de dizer que está pronto.

## Como funciona
- `servidor.py` imita a API web do REAPER + a ponte `igreja_remote` (projeto irmão, ver abaixo) e traduz tudo para SysEx da 01V96.
  Por isso `stagemix.html` é praticamente a mesma página da versão REAPER, com poucos ajustes:
  AUX 1-8 = tracks 33-40 como destinos de envio, SCENE no lugar do transporte, sem Width.
- EQ/GATE/COMP da mesa viram "plugins" falsos no protocolo de chaves `c<N>` (plugins, 10/s) e `m<N>` (medidores, rápido).
- `yamaha01v96.py`: mapa de parâmetros, tirado da planilha oficial "01V96 V2 Parameter Change List"
  (cópia em `referencia\`, vinda do projeto kryops/remote-mixer, MIT).
- `midi_win.py`: MIDI do Windows (winmm). `tabelas_01v96.json`: tabelas de fader, Q, frequência, ratio, tempos.
- Python portátil em `python\` (não precisa instalar). Driver Yamaha USB-MIDI 3.1.5 em `drivers\`
  (instalar `drivers\YamahaUSBMIDI\um3151\setup.exe` ANTES de ligar o cabo).
- Rodar: `INICIAR.bat` (mesa real), `INICIAR (simulador sem mesa).bat` (`--simular`), `LISTAR PORTAS MIDI.bat`.
  Opções: `--midi NUMERO`, `--fader-low`. Log em `servidor.log`. Valores crus da mesa em `http://IP:8096/diag`.
- Passo a passo de configuração da mesa e solução de problemas: `LEIA-ME.txt`.

## Estado (2026-10-09)
Testado na mesa real (PC da igreja, IP 10.10.10.25).
1. OK: porta MIDI achada sozinha ("Yamaha 01V96-1").
2. OK: Fader Resolution HIGH (0-1023) confere (CH 0 dB = 1.0 na página, fader embaixo = 0). Não usar `--fader-low`.
3. PENDENTE: GR do gate/comp.
4. OK (2026-12-12): vários pedidos de medidor ao mesmo tempo (canais 1-32, AUX, Stereo: ~20 respostas/s cada,
   nenhuma descartada). Resumo por pedido no topo do /diag.
5. PENDENTE: troca de cena.
- Medidor: música no CH 11 aparece em ~-36 dB na página. A fórmula bate com a tabela da planilha, mas falta
  comparar com o medidor da própria mesa (METER, e qual METERING POINT). Medidor do Stereo e dos AUX chega (respostas
  certas), mas só foi visto sem som tocando (0x0000): conferir com música.
- RTA: em 2026-12-12 a Q12 estava plugada mas o Windows não reconhecia ("Dispositivo USB Desconhecido - Falha na Solicitação de Descritor"). Quando funciona aparece como "Microfone (USBAudio2.0)".
  O Windows bloqueava o microfone (Privacidade > Microfone): liberado no registro HKCU (ConsentStore\microphone = Allow).
  Só vale pra processos abertos depois. RTA FUNCIONANDO na mesa real em 2026-12-12 (48 kHz, AUX 6).
  A Q12 recebe o AUX 6 no lado ESQUERDO (direito vazio, ~-83 dBFS). O master do AUX 6 estava OFF e no fundo: agora o
  `rta_route` liga o master em 0 dB quando põe um canal (não desliga depois; os envios zerados já calam).
- A mesa manda sem parar `f0 43 10 3e 0d 7f f7`, que o servidor não reconhece (aparece como `??` no /diag). Investigar.

## GitHub e atualização
- Repositório público: https://github.com/Oikky/01v96-stagemix (branch `main`).
- Fluxo: o usuário edita no PC dele, faz commit e push; no PC da igreja roda `ATUALIZAR.bat`
  (git fetch + reset --hard origin/main, guarda mudanças locais em `git stash`, reinicia o servidor).
  Atalhos "Atualizar 01V96 StageMix" na área de trabalho e no menu Iniciar (via `cmd.exe /c`, pra poder fixar).
- Atualização automática: o servidor, quando roda pelo `INICIAR AUTOMATICO.bat` (confere o processo pai), faz
  `git fetch` a cada 5 min; se `origin/main` estiver à frente (só anda pra frente) e ninguém pediu nada à página
  há 10 min, faz stash + reset --hard e sai; o .bat liga de novo em 15 s. A página olha `/versao` a cada 20 s e
  recarrega sozinha quando muda. Estado no /diag ("versão | atualização automática").
- Por isso: nada de importante deve ser editado direto no PC da igreja (é sobrescrito; fica só no stash).
- Claude: `git pull` antes de começar a mexer; toda mudança aprovada vira commit + `git push origin main`
- Colaborador luizgubatera10: também faz push direto na `main`, sem PR e sem passar pelo Ikky (ele autorizou). Mesmo fluxo acima: `git pull` antes, commit curto, `git push origin main`.
  (permissões em `.claude\settings.json`, sem pedir confirmação).

## Início automático e app
- `INICIAR AUTOMATICO.bat`: roda o servidor em loop (se cair ou a mesa estiver desligada, tenta de novo a cada 15 s).
  `INICIAR OCULTO.vbs` roda esse loop sem janela. Atalho em `shell:startup` ("01V96 StageMix.lnk" →
  `wscript.exe "INICIAR OCULTO.vbs"`) liga junto com o Windows (só depois do login), escondido.
  `PARAR SERVIDOR.bat` mata o loop escondido e o python. Pra ver o que acontece: `servidor.log`.
- Instalar como app: `app\manifest.json` (display fullscreen), ícones `app\icone-*.png`, `app\sw.js` servido em `/sw.js`.
  Em HTTP o Chrome do Android abre o app COM a barra de endereço, mesmo com a flag
  "Insecure origins treated as secure". Tem um código que entra em tela cheia no 1º toque, mas só com `?app=1` na URL.
  Decisão do usuário: usar como site mesmo. Se for mexer de novo: tela cheia no 1º toque sempre em celular/tablet,
  ou HTTPS de verdade (Tailscale).

## Abas custom, PAN e EQ dos AUX (2026-12-01)
- Abas custom: blocos depois do Stereo na barra de cima (+ cria; tocar de novo na aba aberta edita; também em UTILITY).
  Cada aba = lista de canais + AUX escolhidos (viram faders do master depois dos canais e filtram a coluna SEND).
  Aba fixa "AUX" (bloco antes das custom, `ui.aba = -2`): os 8 masters dos AUX como faders. Salvas no PC em `abas.json` (GET/POST `/abas`),
  fora do git (no `.gitignore`, então o `ATUALIZAR.bat` não apaga nem guarda no stash).
- PAN na HOME só mostra; tocar nele abre o canal na tela INPUT (arrastar de lado ali passa os canais).
- EQ do master dos AUX: elemento `0x3C` (mesmo formato do EQ do canal, `0x20`), chaves `aux.eq.*`.
  Tracks 33-40 viram "canal" com um plugin só (EQ). Tocar no nome do AUX (faixa da direita no modo SEND) abre o EQ.
- FX = AUX que a mesa manda pra um efeito interno: lido do EFFECT INPUT PATCH (modelo 0D, tipo 02, elemento 03,
  tabela PRM #21: 1-8 = AUX1-8) e o nome do programa do efeito (7F/01/58, índices 0-15). Vai no TRACK do AUX
  (campo 9 = efeito 1-4, campo 14 = nome). Canal = efeito (0-3), índice 0/1 = entrada. CONFERIDO na mesa real
  (2026-12-01: EFFECT 2-4 <- AUX2-4, programas certos). Sem patch, cai no nome do AUX. Seção "efeitos" no /diag.
- Tela FX: faders dos AUX de efeito; tocar no nome abre painel (efeito, programa, envios na HOME, EQ).
  Trocar o programa do efeito (library recall) AINDA NÃO: o elemento de library (0D/04/0A-0D, índice 4 =
  Store/Recall/Undo/Clear) não diz qual é a library de efeito; errar pode GRAVAR por cima de um preset. Testar com cuidado.
  Passo 1 (feito): só PEDIDOS de leitura de `lib0A`-`lib14` (índices 0-5) e `fx.tipo` (7F/01/58 índice 0x31), seção
  "biblioteca" no /diag.
  Passo 2 (2026-12-12, conferido na mesa): a planilha diz que o elemento 0x11 é kBackupMemoryEfLibrary, canal = efeito (0-3);
  índices 0 Now, 1 Last, 2 EditFlag, 3 UndoStatus, 4 UndoKind, 5 UndoNum. Na mesa: EFFECT 3 Last=13 (Chorus), EFFECT 4 Last=38
  (Delay+Rev), EFFECT 1/2 Last=1 (Reverb Hall) -> Last = library chamada; Now parece ser só o cursor da tela (EFFECT 4 Now=2).
  fx.tipo = Last-1 nos presets. 0A (cena) deu Now=Last=9: conferir se é a cena 9 ou 8 na mesa.
  Teste no EFFECT 1 (2026-12-12, com autorização): escrever Now (0x11 idx 0) só move o cursor, NÃO chama a library.
  Escrever fx.tipo (7F/01/58 0x31) a mesa aceita, mas o nome continua o antigo: troca só o algoritmo, não carrega o preset.
  Voltado pra Now=1 / tipo 0 (os parâmetros do EFFECT 1 podem ter ido pro padrão do algoritmo; ele está sem AUX).
  RECALL DE VERDADE (achado e testado 2026-12-12): manual 01V96i, 2.8.3.10 "Function call: Library store / recall":
  `F0 43 1n 3E 7F 10 ff mh ml ch cl F7`, ff 0x04 = EFF LIB RECALL, número 1-128, canal = efeito 0-3 (`Y.eff_lib_recall`).
  No EFFECT 1: library 2 -> virou Reverb Room (nome, tipo, Last=2); library 1 -> voltou Reverb Hall. Funções 0x20+ = STORE: NUNCA mandar.
  Mesma mensagem com ff 0x00 = SCENE RECALL (número 0-99, canal 256), 0x01 EQ, 0x02 GATE, 0x03 COMP, 0x06 CANAL.
  Tela FX (2026-12-12): painel do efeito > "Trocar o programa" > Escolher abre a lista (presets 1-44 do manual em grupos,
  atual marcado, HQ.Pitch/Freeze só no EFFECT 1/2) > confirmação > página manda `x.<efeito>=<library>`; servidor manda só o RECALL
  (repetição em 4 s ignorada) e relê nome/tipo. TRACK ganhou campo 15 = library chamada, 16 = EditFlag (avisa que mudanças se perdem).
  A mesa não diz o nome das libraries do usuário (45-128): o servidor guarda em `fxlibs.json` (fora do git) quando uma está carregada.
  Recall feito NA MESA chega como Function call e atualiza a página. Respeita o LOCK. Testado só no simulador.
- Tipo de curva do EQ (2026-12-18): botão desenho + ▼ no cabeçalho do EQ (no celular, ao lado do botão EQ), só nas bandas L/H.
  Tabela #11: LOW 41 = Low Shelving, 44 = HPF; HIGH 42 = High Shelving, 43 = LPF (cada um só na sua banda). Página manda
  `t.<canal>.<0|3>=pk|sh|fl|on|off`; HPF/LPF liga `eq.hpfOn`/`eq.lpfOn` (= ON/OFF na caixinha azul, no lugar do Gain); Peaking
  volta no último Q normal (`last_q`, ou 0.70). Arrasto do Q agora só vai de 0.10 a 10. Vale pro EQ dos AUX. Testado só no simulador.
- Servidor fala HTTP/1.1 (conexão mantida aberta) pra aguentar melhor Wi-Fi fraco; quedas: olhar `servidor.log` no PC da igreja.

## LOCK, EQ, PRE/POST, grupos e COMP dos AUX (2026-12-23)
Tudo testado só no simulador (tablet 1280x800, celular 904x407 e em pé). Teste na mesa real marcado pra quinta, 2026-12-24.
- LOCK: segurar 0,7 s destrava (classe `trav`; nunca usar `on`, que é bloqueada na tela travada). O que muda o som fica
  depois do `if (locked)` no tratador de cliques, ou na lista `body.locked` do CSS.
- EQ copiar/colar (`GET /eq/<n>`, comando `e.<n>=`), DESFAZER (`u.<n>=`, 30 passos por canal, some na troca de cena; `@código`
  no fim do comando = o mesmo toque) e EQs prontos em `eqs.json` (GET/POST `/eqs`). Nada disso vai pra memória da mesa.
- PRE/POST: `s.<canal>.<envio>=1|0`. O servidor recusa o AUX do RTA (`RTA_AUX`).
- Grupos: quem participa fica NA MESA (elemento 0x26, por canal: 0-7 fader, 8-15 mute); ligado/desligado no elemento 0x15.
  Nome e memória do mute (quem estava aberto) em `grupos.json`. Comandos `m.<g>` (mute) e `g.<g>` (fader), POST `/grupos`, linha `GRUPOS`.
  O mute desliga o grupo na mesa durante a troca, pra ela não inverter o resto. Fader group: o servidor move os outros em dB.
- COMP dos AUX: elemento 0x3B, chaves `aux.comp.*`, medidores 2.2 (saída) e 2.3 (GR). AUX 6 sem COMP, pra não alterar o RTA.
- CONFERIR NA MESA: se ela propaga ON/fader do grupo quando a mudança chega por MIDI (ON de um canal só pode inverter o grupo),
  GR do AUX, PRE/POST, e o tempo da leitura inicial (512 parâmetros a mais).

## Notebook da igreja sem Wi-Fi
- A mesa agora é usada com o notebook SEM internet, só com o hotspot (`INICIAR SEM WIFI.bat` -> `hotspot.ps1`).
  No começo o `hotspot.ps1` confere o GitHub: com internet, instala a versão nova (`merge --ff-only`; não mexe se a página
  estiver aberta em algum aparelho); sem internet, avisa e abre com a que já está lá.

## RTA (2026-12-12)
- A 01V96 não manda áudio: o AUX 6 sai num OMNI OUT ligado na Teyun Q12 (USB no PC). `rta.py` grava essa entrada pela winmm
  (acha "Q12"/"Teyun"/"USBAudio" sozinho, e procura de novo a cada 10 s se não achou; ou `--audio NUMERO`, lista no `LISTAR PORTAS MIDI.bat`) e faz FFT em Python puro (8192 pontos, 20 quadros/s)
  em 61 bandas de 1/6 de oitava (as mesmas da página). Vai na linha `R|n|...` da chave `m<N>` (o canal de medidores, ~30x/s), sem WebSocket.
  No simulador gera ruído + apito em 2,5 kHz. Auto-teste: `python\python.exe rta.py`. Estado no /diag ("RTA:").
- Botão RTA ON/OFF no EQ (salvo na página, respeita o LOCK): a página manda `r.<canal>` no ping; o servidor (`rta_route`) põe só esse canal
  no AUX 6 (PRE, ON, 0 dB) e zera os outros 31; sem pedido há 2,5 s (fechou o EQ, desligou), zera o AUX 6 em todos. O AUX 6 fica só pro RTA (era o 8; trocado a pedido em 2026-12-12, `RTA_AUX` no servidor).
  PENDENTE na mesa real: conferir PRE = 1, AUX 5/6 sem par estéreo, nível na Q12.
- Travamento (2026-12-13, no PC da igreja): a winmm parou de entregar áudio sem erro e o servidor repetia o último quadro.
  Agora só sai quadro com áudio novo, e um vigia reabre a entrada após 3 s sem som (`STALL` em `rta.py`, contagem no /diag).
- Linha de pico vermelha: cai 4 dB/s; HOLD deixa parada.

- Leitura da mesa (2026-12-13): numa rajada a mesa perde mais da metade das respostas (nomes faltando letra, valores no
  padrão). `Mixer.read` pede de novo o que faltou. A leitura completa leva ~100 s na mesa real; log "mesa lida" e /diag.

Limites da mesa: sem ganho analógico/phantom por MIDI.
Ainda não implementado: efeitos internos (REV/DELAY da mesa).

## Impeccable (design)
- Skill instalada em `.claude\skills\impeccable` (release skill-v4.5.2, sem Node; motor baixado em `%USERPROFILE%\.impeccable`).
  Os hooks do pacote (sintaxe sh) NÃO foram instalados: dariam erro no Windows.
- Contexto: `PRODUCT.md` e `DESIGN.md` (ideia-guia "Painel de culto no escuro": ler rápido no escuro, layout do TF).
- Live: `.claude\skills\impeccable\scripts\impeccable.cmd live` injeta um script de `localhost:8400` no fim do
  `stagemix.html`; ao terminar, `impeccable.cmd live-server stop` tira. Não deixar a injeção no arquivo.

## Projeto irmão (só existe no PC do REAPER)
A página original fica em `C:\REAPER SITE\stagemix.html` (controla o REAPER pela interface web, porta 8080,
com a ponte Lua `igreja_remote.lua`). Melhorias feitas lá podem ser portadas pra cá reaplicando as trocas de texto
que diferenciam as duas versões (AUX/SCENE/Width). Não está neste repositório.
