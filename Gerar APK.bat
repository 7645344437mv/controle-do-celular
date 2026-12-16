@echo off
setlocal

echo Destino do APK: "%~dp0APK - Celular"
if not exist "%~dp0APK - Celular" mkdir "%~dp0APK - Celular"
cd /d "%~dp0app-celular2"
if not exist "app.json" if exist "app.example.json" copy /-y "app.example.json" "app.json" >nul
set EAS_NO_VCS=1
if not exist "package.json" (
    echo Nao encontrei o projeto Expo em:
    echo "%~dp0app-celular2"
    pause
    exit /b 1
)

where node >nul 2>nul
if errorlevel 1 (
    echo Nao encontrei o Node.js. Instale em https://nodejs.org e tente novamente.
    pause
    exit /b 1
)

echo Conferindo as dependencias do app. Na primeira vez demora um pouco...
call npm.cmd install --no-audit --no-fund
if errorlevel 1 (
    echo.
    echo A instalacao falhou. Verifique a internet e o espaco em disco.
    pause
    exit /b 1
)

echo.
echo Verificando sua conta Expo...
call npx.cmd --yes eas-cli@latest whoami >nul 2>nul
if errorlevel 1 (
    echo Voce precisa entrar na sua conta Expo. Se nao tiver, crie uma gratis em:
    echo https://expo.dev/signup
    echo.
    call npx.cmd --yes eas-cli@latest login
    if errorlevel 1 (
        pause
        exit /b 1
    )
)

echo.
echo Enviando o app para o Expo gerar o APK. Pode levar de 10 a 20 minutos.
echo Se perguntar sobre criar um projeto, responda Y.
echo.
call npx.cmd --yes eas-cli@latest build --platform android --profile preview --wait
if errorlevel 1 (
    echo O build terminou com erro. Role a janela para ver o motivo.
    pause
    exit /b 1
)
set "RESULTADO=%TEMP%\controle-apk-%RANDOM%-%RANDOM%.json"
call npx.cmd --yes eas-cli@latest build:list --platform android --build-profile preview --limit 1 --json --non-interactive > "%RESULTADO%"
if errorlevel 1 (
    echo.
    del /q "%RESULTADO%" 2>nul
    echo Nao consegui consultar o APK. Use o link do Expo acima.
    pause
    exit /b 1
)

echo.
echo Baixando o APK gerado pelo Expo...
node "%~dp0baixar-apk.cjs" "%RESULTADO%"
if errorlevel 1 (
    del /q "%RESULTADO%" 2>nul
    echo Confira o download no painel de builds em https://expo.dev
    pause
    exit /b 1
)
del /q "%RESULTADO%" 2>nul
if not exist "%~dp0Prontos para baixar" mkdir "%~dp0Prontos para baixar"
copy /y "%~dp0APK - Celular\Controle do Celular.apk" "%~dp0Prontos para baixar\Controle do Celular.apk" >nul
if errorlevel 1 (
    echo Arquivo gerado, mas nao foi possivel atualizar a pasta Prontos para baixar.
    pause
    exit /b 1
)
echo Copia para distribuir: "%~dp0Prontos para baixar\Controle do Celular.apk"
echo APK salvo em "%~dp0APK - Celular\Controle do Celular.apk"
pause
endlocal
