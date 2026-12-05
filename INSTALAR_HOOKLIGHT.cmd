@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title Hooklight - Asistente de instalacion

rem Abre el asistente con el PowerShell que trae Windows. No hace falta instalar PowerShell 7.
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0pruebas\asistente-instalacion.ps1" %*
set "HOOKLIGHT_EXIT_CODE=%ERRORLEVEL%"

if not "%HOOKLIGHT_EXIT_CODE%"=="0" (
    echo.
    echo El asistente termino con un aviso. El detalle aparece arriba.
    pause
)

exit /b %HOOKLIGHT_EXIT_CODE%
