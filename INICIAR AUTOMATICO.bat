@echo off
chcp 65001 >nul
title 01V96 StageMix (automatico)
cd /d "%~dp0"
echo ==============================================
echo   01V96 StageMix - iniciado junto com o Windows
echo   Deixe esta janela aberta (pode ficar minimizada).
echo   Se a mesa estiver desligada, tenta de novo a cada 15 s.
echo ==============================================
:loop
"%~dp0python\python.exe" "%~dp0servidor.py" %* <nul
echo.
echo Servidor parou. Tentando de novo em 15 segundos...
timeout /t 15 /nobreak >nul
goto loop
