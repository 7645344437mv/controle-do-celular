"""Reserva do modo Séries. Não salva o conteúdo dos registros do scrcpy."""
import re
import time
from collections import deque

NIVEIS = (300, 500, 800, 1200)


def tela_cheia(pid):
    """Verifica a janela do espelho no monitor atual, inclusive em telas secundárias."""
    import ctypes as c
    from ctypes import wintypes as w

    class InfoMonitor(c.Structure):
        _fields_ = [("tamanho", w.DWORD), ("tela", w.RECT),
                    ("trabalho", w.RECT), ("flags", w.DWORD)]

    api = c.WinDLL("user32")
    api.MonitorFromWindow.restype = w.HANDLE
    encontrado = False

    @c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def verificar(handle, _):
        nonlocal encontrado
        janela = w.HWND(handle)
        dono = w.DWORD()
        api.GetWindowThreadProcessId(janela, c.byref(dono))
        if dono.value != pid or not api.IsWindowVisible(janela) or api.IsIconic(janela):
            return True
        if api.GetWindowLongW(janela, -16) & 0x00C00000:  # WS_CAPTION
            return True
        monitor = api.MonitorFromWindow(janela, 0)
        info = InfoMonitor()
        info.tamanho = c.sizeof(info)
        area = w.RECT()
        if (monitor and api.GetMonitorInfoW(w.HANDLE(monitor), c.byref(info))
                and api.GetWindowRect(janela, c.byref(area))):
            encontrado = all(abs(getattr(area, lado) - getattr(info.tela, lado)) <= 1
                             for lado in ("left", "top", "right", "bottom"))
        return not encontrado

    api.EnumWindows(verificar, 0)
    return encontrado


def opcoes(nivel, audio):
    ms = NIVEIS[nivel]
    args = ["--print-fps", "--verbosity=verbose", f"--video-buffer={ms}"]
    if audio:
        args.append(f"--audio-buffer={ms - 40}")
    return args


class Monitor:
    def __init__(self, nivel, inicio):
        self.liberado = inicio + (20 if nivel == 0 else 90)
        self.eventos = deque()

    def registrar(self, linha, agora):
        if agora < self.liberado:
            return False
        audio = re.search(rb"underflow=(\d+)", linha)
        video = re.search(rb"(\d+) fps \(\+(\d+) frames skipped\)", linha)
        # 960 amostras a 48 kHz equivalem a 20 ms sem som.
        falta = audio and int(audio[1]) >= 960
        salto = video and int(video[2]) >= max(3, int(video[1]) // 8)
        if not (falta or salto):
            return False
        while self.eventos and agora - self.eventos[0] > 35:
            self.eventos.popleft()
        if not self.eventos or agora - self.eventos[-1] >= 1.5:
            self.eventos.append(agora)
        if len(self.eventos) < 3:
            return False
        self.eventos.clear()
        self.liberado = agora + 90
        return True


def observar(processo, nivel, aumentar):
    monitor = Monitor(nivel, time.monotonic())
    with processo.stdout as linhas:
        for linha in linhas:
            if monitor.registrar(linha, time.monotonic()):
                aumentar(processo, nivel)
