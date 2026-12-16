@echo off
setlocal enableextensions

cd /d "%~dp0"
if not exist "comtrole_do_dispositivo.py" (
    echo Nao encontrei comtrole_do_dispositivo.py nesta pasta.
    pause
    exit /b 1
)

set "PYCMD="

rem 1) O "py", instalado junto com o Python. E o jeito mais confiavel.
py -3 -c "import sys" <nul >nul 2>nul
if not errorlevel 1 set "PYCMD=py -3"

rem 2) O "python" do PATH, mas so se ele realmente funcionar.
rem    O atalho da Microsoft Store existe, porem nao executa nada.
if not defined PYCMD (
    python -c "import sys" <nul >nul 2>nul
    if not errorlevel 1 set "PYCMD=python"
)

rem 3) Pastas padrao de instalacao, mesmo que o Python nao esteja no PATH.
if not defined PYCMD (
    for /d %%D in ("%LocalAppData%\Programs\Python\Python3*" "%ProgramFiles%\Python3*") do (
        if exist "%%~D\python.exe" set PYCMD="%%~D\python.exe"
    )
)

if not defined PYCMD (
    echo Nao consegui achar o Python instalado.
    echo.
    echo Se voce ja instalou, o Windows pode estar chamando o atalho da Microsoft Store.
    echo Faca UMA destas coisas:
    echo.
    echo   1. Abra o instalador do Python de novo, clique em Modify, depois Next,
    echo      e marque "Add Python to environment variables". Conclua e tente de novo.
    echo.
    echo   2. Se voce instalou o novo gerenciador do Python, ele ainda precisa baixar o
    echo      Python em si. Abra o Prompt de Comando e rode:  py install 3.15
    echo      Depois feche e abra este arquivo de novo.
    echo.
    echo   3. Windows: Configuracoes - Aplicativos - Configuracoes avancadas do aplicativo -
    echo      Aliases de execucao do aplicativo. Desligue python.exe e python3.exe.
    echo.
    pause
    exit /b 1
)

rem Bibliotecas do programa: Pillow, qrcode, imageio-ffmpeg, pystray e pyautogui.
%PYCMD% -c "import PIL, qrcode, imageio_ffmpeg, pystray, pyautogui; from mss import MSS; import aiortc, pyaudiowpatch" <nul >nul 2>nul
if errorlevel 1 (
    echo Instalando as bibliotecas do programa. So na primeira vez...
    %PYCMD% -m pip install --disable-pip-version-check pillow "qrcode[pil]" imageio-ffmpeg pystray pyautogui "mss>=10.2" "aiortc>=1.17,<2" PyAudioWPatch
    if errorlevel 1 (
        echo.
        echo Nao consegui instalar as bibliotecas. Confira a internet e tente novamente.
        pause
        exit /b 1
    )
    echo.
)

%PYCMD% "comtrole_do_dispositivo.py"
if errorlevel 1 (
    echo.
    echo O programa terminou com erro.
    pause
)

endlocal
