"""Amplificação do áudio estéreo do scrcpy 5 com SDL3 no Windows."""
import os
import secrets
import threading
from array import array


def amplificar(bloco, ganho):
    if ganho == 1:
        return bloco
    amostras = array("f", bloco)
    for i, valor in enumerate(amostras):
        x = valor * ganho
        # Compressão suave acima de 80%, com teto em 98%.
        if abs(x) > 0.8:
            excesso = abs(x) - 0.8
            pico = 0.8 + 0.18 * excesso / (0.18 + excesso)
            x = pico if x > 0 else -pico
        amostras[i] = x
    return amostras.tobytes()


def iniciar(comando, abrir, ganho, falha):
    import _winapi as win
    nome = r"\\.\pipe\controle-audio-" + secrets.token_hex(16)
    canal = win.CreateNamedPipe(
        nome, win.PIPE_ACCESS_INBOUND | win.FILE_FLAG_OVERLAPPED | win.FILE_FLAG_FIRST_PIPE_INSTANCE,
        8, 1, 0, 4096, 0, 0,  # PIPE_REJECT_REMOTE_CLIENTS
    )
    try:
        # A saída de som controla o ritmo do pipe, sem espera extra do SDL.
        env = dict(os.environ, SDL_AUDIO_DRIVER="disk", SDL_AUDIO_DISK_OUTPUT_FILE=nome,
                   SDL_AUDIO_DISK_TIMESCALE="0")
        proc = abrir(comando, env=env)
    except Exception:
        win.CloseHandle(canal)
        raise
    proc.amplificado = True
    threading.Thread(target=_tocar, args=(canal, proc, ganho, falha), daemon=True).start()
    return proc


def _aguardar(op, proc):
    import _winapi as win
    while win.WaitForSingleObject(op.event, 250) == win.WAIT_TIMEOUT:
        if proc.poll() is not None:
            op.cancel()
            op.GetOverlappedResult(True)
            return False
    _, erro = op.GetOverlappedResult(True)
    if erro:
        raise OSError(erro, "Canal de áudio encerrado")
    return True


def _tocar(canal, proc, ganho, falha):
    import _winapi as win
    try:
        import pyaudiowpatch as pa
        if not _aguardar(win.ConnectNamedPipe(canal, overlapped=True), proc):
            return
        with pa.PyAudio() as audio:
            try:
                dispositivo = audio.get_host_api_info_by_type(pa.paWASAPI)["defaultOutputDevice"]
                saida = audio.open(format=pa.paFloat32, channels=2, rate=48000, output=True,
                                   output_device_index=dispositivo, frames_per_buffer=512)
            except (OSError, ValueError, KeyError):
                saida = audio.open(format=pa.paFloat32, channels=2, rate=48000, output=True,
                                   frames_per_buffer=512)
            try:
                while proc.poll() is None:
                    op, _ = win.ReadFile(canal, 4096, overlapped=True)
                    if not _aguardar(op, proc):
                        return
                    dados = op.getbuffer()
                    if not dados:
                        break
                    saida.write(amplificar(dados, ganho()), exception_on_underflow=False)
            finally:
                saida.close()
    except Exception as erro:
        # Ao fechar a janela, o SDL fecha o canal antes de sair do processo.
        if getattr(erro, "winerror", None) in (109, 232, 233):
            return
        import subprocess
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            falha(proc, str(erro))
    finally:
        win.CloseHandle(canal)
