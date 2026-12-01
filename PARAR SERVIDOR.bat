@echo off
chcp 65001 >nul
title 01V96 StageMix - Parar servidor
echo Parando o servidor do 01V96 StageMix (inclusive o que roda escondido)...
powershell -NoProfile -Command "$n=0; Get-CimInstance Win32_Process -Filter \"name='cmd.exe'\" | Where-Object { $_.CommandLine -like '*INICIAR AUTOMATICO*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force; $n++ }; Get-CimInstance Win32_Process -Filter \"name='python.exe'\" | Where-Object { $_.CommandLine -like '*servidor.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force; $n++ }; if ($n) { 'Parado.' } else { 'Nao estava rodando.' }"
echo.
echo Pra ligar de novo: INICIAR.bat (com janela) ou INICIAR OCULTO.vbs (escondido).
timeout /t 8
