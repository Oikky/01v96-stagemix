# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Um técnico de som de igreja, usando sozinho. Mixa o culto andando pela igreja com o celular (em pé e deitado)
ou um tablet na mão, longe da mesa. Ele já mixa numa Yamaha TF5 e conhece o app TF StageMix de cor.

## Product Purpose
Controlar a Yamaha 01V96 pelo celular/tablet, pelo Wi-Fi, com a mesma lógica e cara do TF StageMix.
A 01V96 não tem app de controle remoto moderno; este projeto preenche isso. Sucesso = mixar um culto inteiro
sem voltar na mesa, com a mesma confiança que ele tem no TF StageMix.

## Positioning
O layout e o fluxo do TF StageMix (que o usuário já domina e gosta), adaptados ao que a 01V96 realmente tem:
32 canais, AUX 1-8, Stereo, EQ de 4 bandas, gate, compressor, cenas.

## Operating Context
- Culto ao vivo: errar um toque muda o som que a igreja está ouvindo. Precisão e toques sem querer importam mais que enfeite.
- Ambiente de igreja, muitas vezes com luz baixa; tela vista de relance enquanto ouve o som.
- PC ao lado da mesa roda a ponte (servidor.py) por USB-MIDI; a página abre em http://IP:8096 no navegador do celular.

## Capabilities and Constraints
- Faders, ON, CUE, pan, envios para AUX, EQ, gate, comp, nomes dos canais e cena, medidores.
- Limites da 01V96 por MIDI: sem RTA (não manda áudio), sem ganho analógico/phantom, efeitos internos ainda não implementados.
- Página única `stagemix.html` (HTML/CSS/JS puro, sem build). Mesmo arquivo da versão REAPER com poucos ajustes.
- Usada como site (HTTP na rede local); instalar como app não fica em tela cheia no Android.

## Brand Commitments
- Base visual: TF StageMix (Yamaha). O usuário gosta desse layout; pode mudar o que ficar melhor,
  desde que continue reconhecível como TF StageMix e coerente com o que a 01V96 tem.
- Textos em português do Brasil quando não forem termos da Yamaha (ON, CUE, AUX, EQ, GATE, COMP ficam em inglês).

## Product Principles
1. Familiaridade primeiro: quem sabe usar o TF StageMix sabe usar este.
2. Ao vivo, nada pode mudar o som sem querer: alvos de toque firmes e estados claros (ON/mute, CUE).
3. Mostrar a verdade da mesa: o que está na tela é o que está na 01V96.
4. Funciona igual em celular em pé, deitado e tablet.

## Accessibility & Inclusion
Leitura rápida em luz baixa e de relance: contraste alto, números e nomes de canal legíveis em tela pequena.
