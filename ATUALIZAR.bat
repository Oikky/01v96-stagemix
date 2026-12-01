@echo off
chcp 65001 >nul
title 01V96 StageMix - Atualizar
cd /d "%~dp0"
echo ==============================================
echo   01V96 StageMix - baixando a versao nova do GitHub
echo ==============================================

set "GIT=git"
where git >nul 2>nul
if errorlevel 1 set "GIT=C:\Program Files\Git\cmd\git.exe"
if not exist "%GIT%" if not "%GIT%"=="git" (
  echo ERRO: Git nao encontrado. Instale com:  winget install Git.Git
  pause
  exit /b 1
)

"%GIT%" fetch origin
if errorlevel 1 (
  echo ERRO: nao consegui falar com o GitHub. Confira a internet.
  pause
  exit /b 1
)

rem Se alguem mexeu nos arquivos aqui, guarda uma copia (git stash) antes de sobrescrever.
"%GIT%" stash push -u -m "mudancas locais antes de atualizar" >nul 2>nul

"%GIT%" reset --hard origin/main
if errorlevel 1 (
  echo ERRO ao atualizar.
  pause
  exit /b 1
)
echo.
echo Versao atual:
"%GIT%" log -1 --format="  %%h  %%s  (%%cd)" --date=format:"%%d/%%m/%%Y %%H:%%M"

echo.
echo Reiniciando o servidor pra carregar a versao nova...
powershell -NoProfile -Command "$p = Get-CimInstance Win32_Process -Filter \"name='python.exe'\" | Where-Object { $_.CommandLine -like '*servidor.py*' }; if ($p) { $p | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }; 'Servidor parado. O INICIAR AUTOMATICO liga de novo em 15 segundos.' } else { 'Servidor nao estava rodando. Abra o INICIAR.bat (com janela) ou o INICIAR OCULTO.vbs (escondido).' }"
echo.
echo Pronto!
timeout /t 10
