@echo off
setlocal

cd /d "%~dp0app-celular2"
if not exist "app.json" if exist "app.example.json" copy /-y "app.example.json" "app.json" >nul
if not exist "package.json" (
    echo Nao encontrei o projeto Expo em:
    echo "%~dp0app-celular2"
    echo.
    echo Verifique se a pasta app-celular2 existe nesta pasta.
    pause
    exit /b 1
)

if not exist "node_modules\.bin\expo.cmd" (
    echo As dependencias do app ainda nao foram instaladas.
    echo Libere espaco em disco e rode npm.cmd install nesta pasta:
    echo "%~dp0app-celular2"
    pause
    exit /b 1
)

where npm >nul 2>nul
if errorlevel 1 (
    echo Nao encontrei o npm. Instale o Node.js e tente novamente.
    pause
    exit /b 1
)

echo Iniciando o Expo. Mantenha esta janela aberta.
call npm start
if errorlevel 1 (
    echo.
    echo O Expo terminou com erro.
    pause
)

endlocal
