@echo off
chcp 65001 >nul
title 01V96 StageMix - SEM WI-FI (hotspot)
cd /d "%~dp0"
rem Liga o hotspot do Windows, abre o servidor (se nao estiver rodando) e mostra a rede e o endereco pro celular.
rem Opcoes extras vao pro INICIAR.bat, ex.: "INICIAR SEM WIFI.bat" --simular
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0hotspot.ps1" %*
echo.
pause
