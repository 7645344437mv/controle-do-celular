@echo off
setlocal

cd /d "%~dp0"
echo Destino do EXE: "%CD%\EXE - Computador"
set "PYTHON="

py -3.15 -c "import sys" <nul >nul 2>nul
if not errorlevel 1 set "PYTHON=py -3.15"

if not defined PYTHON if exist "%LocalAppData%\Programs\Python\Python315\python.exe" (
    set "PYTHON=%LocalAppData%\Programs\Python\Python315\python.exe"
)

if not defined PYTHON (
    python -c "import sys" <nul >nul 2>nul
    if not errorlevel 1 set "PYTHON=python"
)

if not defined PYTHON (
    echo Nao encontrei o Python 3.15 nem o comando python.
    echo Instale o Python 3.15 e tente novamente.
    pause
    exit /b 1
)

if not exist "scrcpy-win64-v5.0.1\adb.exe" (
    echo Nao encontrei scrcpy-win64-v5.0.1\adb.exe.
    pause
    exit /b 1
)

if not exist "scrcpy-win64-v5.0.1\scrcpy.exe" (
    echo Nao encontrei scrcpy-win64-v5.0.1\scrcpy.exe.
    pause
    exit /b 1
)

if not exist "app-celular2\assets\icon.png" (
    echo Nao encontrei o icone do app em app-celular2\assets\icon.png.
    pause
    exit /b 1
)

set "BUILD_ENV=%TEMP%\controle-do-dispositivo-exe-venv"
if not exist "%BUILD_ENV%\Scripts\python.exe" (
    if "%PYTHON%"=="py -3.15" (
        py -3.15 -m venv "%BUILD_ENV%"
    ) else (
        "%PYTHON%" -m venv "%BUILD_ENV%"
    )
    if errorlevel 1 (
        echo Nao consegui preparar o ambiente de compilacao.
        pause
        exit /b 1
    )
)

"%BUILD_ENV%\Scripts\python.exe" -m pip install --disable-pip-version-check pyinstaller pillow "qrcode[pil]" imageio-ffmpeg pystray pyautogui "mss>=10.2" "aiortc>=1.17,<2" PyAudioWPatch
if errorlevel 1 (
    echo Nao consegui instalar os componentes. Confira a internet e tente novamente.
    pause
    exit /b 1
)

"%BUILD_ENV%\Scripts\python.exe" -c "from PIL import Image; Image.open(r'app-celular2\assets\icon.png').save('controle_dispositivo.ico', format='ICO', sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])"
if errorlevel 1 (
    echo Nao consegui converter o icone do app para ICO.
    pause
    exit /b 1
)

rem Python 3.15 pode carregar extensoes abi3t como cryptography._rust.
set "ABI_DLL="
"%BUILD_ENV%\Scripts\python.exe" -c "import sys; print(sys.base_prefix)" > "%BUILD_ENV%\base-python.txt"
set /p "BASE_PY="<"%BUILD_ENV%\base-python.txt"
if exist "%BASE_PY%\abi3t-compat\python3t.dll" set ABI_DLL=--add-binary "%BASE_PY%\abi3t-compat\python3t.dll;."
"%BUILD_ENV%\Scripts\python.exe" -m PyInstaller %ABI_DLL% --noconfirm --clean --onefile --windowed --name "Controle do Dispositivo" --icon "%CD%\controle_dispositivo.ico" --distpath "%TEMP%\controle-do-dispositivo-exe-dist" --workpath "%TEMP%\controle-do-dispositivo-exe-build" --specpath "%TEMP%\controle-do-dispositivo-exe-build" --add-data "%CD%\scrcpy-win64-v5.0.1;scrcpy-win64-v5.0.1" --collect-all pystray --collect-all imageio_ffmpeg --collect-all qrcode --collect-all PIL --collect-all av --collect-all aiortc --collect-all pyaudiowpatch comtrole_do_dispositivo.py
if errorlevel 1 (
    echo A geracao do EXE falhou.
    pause
    exit /b 1
)

start "" /wait "%TEMP%\controle-do-dispositivo-exe-dist\Controle do Dispositivo.exe" --autoteste-video
if errorlevel 1 (
    echo Falha no teste de video do EXE. Confira o arquivo controle-teste-video.log na pasta TEMP.
    pause
    exit /b 1
)
if not exist "EXE - Computador" mkdir "EXE - Computador"
copy /y "%TEMP%\controle-do-dispositivo-exe-dist\Controle do Dispositivo.exe" "EXE - Computador\Controle do Dispositivo.exe" >nul
if errorlevel 1 (
    echo Nao consegui copiar o EXE para EXE - Computador.
    pause
    exit /b 1
)

echo.
if not exist "%~dp0Prontos para baixar" mkdir "%~dp0Prontos para baixar"
copy /y "%~dp0EXE - Computador\Controle do Dispositivo.exe" "%~dp0Prontos para baixar\Controle do Dispositivo.exe" >nul
if errorlevel 1 (
    echo Arquivo gerado, mas nao foi possivel atualizar a pasta Prontos para baixar.
    pause
    exit /b 1
)
echo Copia para distribuir: "%~dp0Prontos para baixar\Controle do Dispositivo.exe"
echo EXE criado em:
echo "%CD%\EXE - Computador\Controle do Dispositivo.exe"
echo O atalho sera criado quando voce abrir o EXE.
pause
endlocal
