---
name: StageMix 01V96
description: Controle da Yamaha 01V96 no celular/tablet com o layout do TF StageMix.
colors:
  stage-black: "#000000"
  strip-charcoal: "#232122"
  panel-graphite: "#212121"
  control-slate: "#4a4a4a"
  text-silver: "#e8e8e8"
  text-muted: "#8b8b8b"
  plate-light: "#e8e8e8"
  plate-ink: "#121212"
  lit-white: "#e4e4e4"
  cue-amber: "#f08c00"
  cue-amber-hi: "#ffc34f"
  meter-green: "#5ec42a"
  meter-yellow: "#f2b130"
  meter-red: "#e8352e"
  online-green: "#6cbe2d"
typography:
  body:
    fontFamily: "DIN Alternate, Bahnschrift, DIN Condensed, Roboto Condensed, Arial Narrow, system-ui, sans-serif"
    fontSize: "14px"
    lineHeight: 1.2
  button:
    fontFamily: "DIN Alternate, Bahnschrift, DIN Condensed, Roboto Condensed, Arial Narrow, system-ui, sans-serif"
    fontSize: "21px"
    fontWeight: 700
  value:
    fontFamily: "DIN Alternate, Bahnschrift, DIN Condensed, Roboto Condensed, Arial Narrow, system-ui, sans-serif"
    fontSize: "16px"
    fontFeature: "tnum"
  label:
    fontFamily: "DIN Alternate, Bahnschrift, DIN Condensed, Roboto Condensed, Arial Narrow, system-ui, sans-serif"
    fontSize: "12px"
    letterSpacing: "0.05em"
rounded:
  cap: "3px"
  tile: "5px"
  block: "6px"
  pill: "19px"
  panel: "13px"
spacing:
  hair: "2px"
  xs: "4px"
  sm: "8px"
  md: "16px"
components:
  button-on:
    backgroundColor: "{colors.control-slate}"
    textColor: "{colors.text-muted}"
    rounded: "{rounded.pill}"
    width: "66px"
    height: "37px"
  button-on-lit:
    backgroundColor: "{colors.lit-white}"
    textColor: "{colors.plate-ink}"
    rounded: "{rounded.pill}"
  button-cue-lit:
    backgroundColor: "{colors.cue-amber}"
    textColor: "{colors.plate-ink}"
    rounded: "{rounded.pill}"
  name-plate:
    backgroundColor: "{colors.plate-light}"
    textColor: "{colors.plate-ink}"
    height: "86px"
  channel-strip:
    backgroundColor: "{colors.strip-charcoal}"
    width: "94.5px"
---

# Design System: StageMix 01V96

## Overview

**Creative North Star: "Painel de culto no escuro"**

A página reproduz o TF StageMix da Yamaha: fundo preto, tiras de canal em grafite, faders com capa metálica,
botões em pílula e a plaquinha clara com o nome do canal embaixo. É usada de relance, no escuro, durante o culto,
por alguém que está ouvindo o som e não olhando a tela. Tudo o que importa (o canal está ligado? está no CUE?
onde está o fader? o medidor está batendo?) tem que ser lido em meio segundo.

A direção para as próximas mudanças é ler melhor no escuro: contraste alto onde há informação, menos brilho e
enfeite onde não há. O layout do TF continua sendo a base reconhecível; o que muda serve à leitura rápida e ao
que a 01V96 realmente tem.

**Key Characteristics:**
- Fundo preto puro; superfícies em grafite muito escuro, separadas por frestas de 2px.
- Estado = luz: botão aceso é claro (ON) ou âmbar (CUE); apagado é cinza escuro.
- Medidores em verde/amarelo/vermelho são a única cor viva da tela.
- Números em algarismos tabulares, fonte condensada estilo DIN.

## Colors

Paleta quase toda em tons de cinza; a cor é reservada para estado e sinal.

### Primary
- **Âmbar CUE** (cue-amber, com cue-amber-hi no topo do degradê): CUE ligado e botões de modo ativos. É o único acento de interface.

### Neutral
- **Preto de palco** (stage-black): fundo da página e frestas entre tiras.
- **Carvão da tira** (strip-charcoal): corpo das tiras de canal.
- **Grafite de painel** (panel-graphite): blocos de medidores no topo.
- **Ardósia de controle** (control-slate): botões apagados e controles em repouso.
- **Prata de texto** (text-silver): texto principal e valores.
- **Cinza apagado** (text-muted): escala do fader, rótulos secundários, ON desligado.
- **Placa clara** (plate-light) com **Tinta** (plate-ink): plaquinha de nome e pan embaixo de cada canal.
- **Branco aceso** (lit-white): ON ligado.

### Sinal
- **Verde / Amarelo / Vermelho de medidor** (meter-green, meter-yellow, meter-red): só em medidores e no aviso de clip.
- **Verde ONLINE** (online-green): texto do indicador de conexão com a mesa.

### Named Rules
**The Cor É Sinal Rule.** Cor saturada só aparece para dizer algo sobre o som ou o estado (medidor, CUE, conexão). Nada decorativo é colorido.

## Typography

**Body Font:** DIN Alternate (com Bahnschrift no Windows, Roboto Condensed / Arial Narrow de reserva)

**Character:** Fonte condensada de painel de equipamento: cabe em tiras estreitas e lê como serigrafia de mesa.

### Hierarchy
- **Button** (700, 21px): ON e CUE.
- **Value** (16px, tabular): valor do fader em dB embaixo de cada tira.
- **Body** (14px, 1.2): texto geral e valores de knob.
- **Label** (12px, 0.05em): nomes nos blocos de medidor, chips, CONNECT.
- Escala do fader (10px): números ao lado do trilho.

### Named Rules
**The Número Não Pula Rule.** Todo número que muda ao vivo usa algarismos tabulares, para não tremer enquanto o valor mexe.

## Layout

Tela cheia, sem rolagem. De cima para baixo: faixa de medidores (96px, com CONNECT, UTILITY/LOCK e blocos de 8 canais),
corpo com as tiras de canal (94.5px cada, com knob/medidor, ON, CUE, fader e plaquinha de nome), e barra de abas
embaixo (HOME, INPUT, EQ, GATE, COMP, SEND TO, FX). À direita, a tira do Stereo (master) fica sempre visível.
Medidas tiradas do TF StageMix no iPad (1280×960) × 0,8. Quebras em 860px e 599px de largura e 560px de altura
reduzem quantas tiras cabem; no celular em pé cabem 4 canais + Stereo.

## Elevation & Depth

Sem sombras de elevação. A profundidade vem de degradês verticais sutis que imitam peças físicas (tira, botão,
capa do fader) e de um brilho de 1px no topo dos botões (`inset 0 1px 0`). A única sombra real é a da capa do
fader (`0 3px 4px rgba(0,0,0,.7)`), que a faz parecer solta sobre o trilho.

## Shapes

Pílulas para ON/CUE (19px), cantos de 5-6px nos botões quadrados e blocos, 13px no contorno do grupo de tiras,
3px na capa do fader. Trilho do fader é uma fenda arredondada de 13px de largura.

## Components

### Botões ON / CUE
- **Shape:** pílula (66×37px, raio 19px).
- **ON apagado:** ardósia com texto cinza apagado. **ON aceso:** branco aceso com tinta escura.
- **CUE aceso:** degradê âmbar com tinta escura.

### Fader
- **Capa:** metálica cinza (canal), cobre (envio para AUX), vermelha (Stereo). 40×20px, linha central clara.
- **Trilho:** fenda escura com medidor vertical à esquerda e escala em dB à direita.

### Plaquinha de nome
- **Style:** placa clara (86px) com pan em cima, número do canal e nome em tinta escura; faixa colorida embaixo.

### Blocos de medidor (topo)
- **Style:** blocos grafite com 8 barras verde/amarelo/vermelho; o bloco da tela atual tem contorno claro.

## Do's and Don'ts

### Do:
- **Do** manter fundo preto (#000000) e tiras em grafite: a tela não pode ofuscar no escuro.
- **Do** usar cor só para estado e sinal (Cor É Sinal).
- **Do** manter alvos de toque grandes (ON/CUE 66×37px no mínimo) e números tabulares.
- **Do** manter a ordem e o lugar das peças do TF StageMix (medidores em cima, abas embaixo, Stereo à direita).

### Don't:
- **Don't** colocar fundo claro em áreas grandes: só a plaquinha de nome é clara.
- **Don't** usar cor de acento em enfeite, título ou borda decorativa.
- **Don't** criar controles que existam no TF mas não na 01V96 (RTA, ganho analógico, phantom).
