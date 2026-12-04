@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0despliegue\local\abrir-panel-local.ps1"
set "HOOKLIGHT_EXIT_CODE=%ERRORLEVEL%"

if not "%HOOKLIGHT_EXIT_CODE%"=="0" (
    echo.
    echo No se pudo iniciar Hooklight LOCAL. El detalle aparece arriba.
    echo Esta ventana quedara abierta para que puedas leerlo.
    pause
)

exit /b %HOOKLIGHT_EXIT_CODE%
