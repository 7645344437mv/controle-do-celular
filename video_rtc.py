"""Transmissão local H.264 sem servidores externos de sinalização ou STUN."""
import asyncio
from collections import deque
try:
    import pyaudiowpatch as audio_windows
except (ImportError, OSError):
    audio_windows = None
import threading
import subprocess
import time
from fractions import Fraction

import av
import imageio_ffmpeg
from aiortc import (MediaStreamTrack, RTCConfiguration, RTCPeerConnection,
                    RTCRtpSender, RTCSessionDescription)
from aiortc.mediastreams import MediaStreamError

_loop = asyncio.new_event_loop()
_thread = threading.Thread(target=_loop.run_forever, daemon=True)
_lock = threading.Lock()
_atual = None
# Resolução máxima, fps e kb/s. Até 720p30 para H.264 nível 3.1.
PERFIS = [(640, 20, 750), (800, 30, 1500), (1024, 30, 2600), (1280, 30, 4500)]


def _comando(nivel, encoder):
    largura, fps, taxa = PERFIS[nivel]
    altura = largura * 9 // 16
    entrada = ["-f", "lavfi", "-i",
               f"ddagrab=framerate={fps}:draw_mouse=1,hwdownload,format=bgra"]
    extra = ["-async_depth", "1", "-look_ahead", "0"]
    if encoder == "libx264":
        entrada = ["-f", "gdigrab", "-framerate", str(fps), "-i", "desktop"]
        extra = ["-preset", "ultrafast", "-tune", "zerolatency"]
    filtro = (f"scale=min(iw\\,{largura}):min(ih\\,{altura}):"
              "force_original_aspect_ratio=decrease:force_divisible_by=2:"
              "flags=fast_bilinear,format=nv12")
    return [imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-loglevel", "error",
            *entrada, "-vf", filtro, "-an", "-c:v", encoder, *extra,
            "-profile:v", "baseline", "-bf", "0", "-g", str(fps),
            "-b:v", f"{taxa}k", "-maxrate", f"{taxa}k", "-bufsize", f"{taxa//2}k",
            "-flush_packets", "1", "-muxdelay", "0", "-f", "mpegts", "pipe:1"]


class Fluxo:
    # O pipe do Windows só admite leitura sequencial.
    def __init__(self, stdout):
        self.read = stdout.read


class Tela(MediaStreamTrack):
    kind = "video"

    def __init__(self, permitido, nivel):
        super().__init__()
        self.permitido = permitido
        self.nivel = nivel
        self.processo = self.pacotes = self.container = None
        self.encoder = "h264_qsv"
        self.config = None
        self.inicio = time.monotonic()
        self.pts = -1
        self.trava = threading.RLock()

    def _fechar(self):
        with self.trava:
            self._liberar()

    def _liberar(self):
        if self.processo:
            self.processo.kill()
            self.processo.wait()
            if self.container:
                self.container.close()
            self.processo.stdout.close()
            self.processo = self.container = self.pacotes = None

    def _ler(self):
        with self.trava:
            return self._proximo()

    def _proximo(self):
        while self.readyState == "live" and self.permitido():
            try:
                if self.config != self.nivel or self.pacotes is None:
                    self._fechar()
                    self.config = self.nivel
                    self.processo = subprocess.Popen(
                        _comando(self.config, self.encoder), stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL, bufsize=0,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    self.container = av.open(Fluxo(self.processo.stdout), format="mpegts",
                        options={"probesize": "8192", "analyzeduration": "1"}, buffer_size=4096)
                    self.pacotes = self.container.demux(video=0)
                pacote = next(self.pacotes)
                if not pacote.size:
                    raise EOFError
                return pacote
            except (OSError, ValueError, EOFError, StopIteration, av.error.FFmpegError):
                self._fechar()
                if self.encoder == "libx264":
                    break
                self.encoder = "libx264"
        raise MediaStreamError

    async def recv(self):
        if not self.permitido():
            raise MediaStreamError
        pacote = await asyncio.to_thread(self._ler)
        if self.readyState != "live" or not self.permitido():
            raise MediaStreamError
        self.pts = max(self.pts + 1, int((time.monotonic() - self.inicio) * 90000))
        pacote.time_base = Fraction(1, 90000)
        pacote.pts = pacote.dts = self.pts
        return pacote

    def stop(self):
        super().stop()
        if self.processo:
            self.processo.kill()


class SomPC(MediaStreamTrack):
    """WASAPI loopback da saída padrão. Nunca abre a entrada padrão."""
    kind = "audio"

    def __init__(self, permitido):
        super().__init__()
        self.permitido = permitido
        self.fila = deque(maxlen=3)
        self.fim = threading.Event()
        self.pronto = threading.Event()
        self.taxa = 0
        self.pts = 0
        self.proximo = None
        self.worker = None

    def _capturar(self):
        def receber(dados, amostras, tempo, estado):
            if self.fim.is_set():
                return None, audio_windows.paComplete
            if dados:
                self.fila.append(dados)
            return None, audio_windows.paContinue

        try:
            with audio_windows.PyAudio() as driver:
                dispositivo = driver.get_default_wasapi_loopback()
                if not dispositivo.get("isLoopbackDevice") or not self.permitido():
                    return
                canais = int(dispositivo["maxInputChannels"])
                taxa = int(dispositivo["defaultSampleRate"])
                if canais < 1 or taxa <= 0:
                    return
                self.canais = min(2, canais)
                self.amostras = taxa // 50
                with driver.open(format=audio_windows.paInt16, channels=self.canais,
                                 rate=taxa, input=True, input_device_index=dispositivo["index"],
                                 frames_per_buffer=self.amostras, stream_callback=receber) as fluxo:
                    self.taxa = taxa
                    self.pronto.set()
                    while not self.fim.wait(.2) and self.permitido() and fluxo.is_active():
                        pass
        except (OSError, LookupError, ValueError, RuntimeError):
            pass
        finally:
            self.pronto.set()
            self.fim.set()

    async def recv(self):
        if not self.permitido() or self.fim.is_set():
            raise MediaStreamError
        if self.worker is None:
            self.worker = threading.Thread(target=self._capturar, daemon=True)
            self.worker.start()
            await asyncio.to_thread(self.pronto.wait, 5)
        if not self.taxa or self.fim.is_set():
            raise MediaStreamError
        agora = time.monotonic()
        if self.proximo is None or agora - self.proximo > .06:
            self.proximo = agora
        await asyncio.sleep(max(0, self.proximo - agora))
        if self.fim.is_set() or not self.permitido():
            raise MediaStreamError
        self.proximo += self.amostras / self.taxa
        tamanho = self.amostras * self.canais * 2
        # O Windows pode suspender os callbacks quando não há som.
        dados = self.fila.popleft() if self.fila else bytes(tamanho)
        quadro = av.AudioFrame(format="s16", layout="stereo" if self.canais == 2 else "mono",
                               samples=self.amostras)
        quadro.planes[0].update(dados[:tamanho].ljust(tamanho, b"\0"))
        quadro.sample_rate = self.taxa
        quadro.time_base = Fraction(1, self.taxa)
        quadro.pts = self.pts
        self.pts += self.amostras
        return quadro

    def stop(self):
        self.fim.set()
        super().stop()


async def _negociar(sdp, nivel, permitido, receber_mouse):
    global _atual
    if not permitido():
        raise ValueError
    pc = RTCPeerConnection(RTCConfiguration(iceServers=[]))
    tela = Tela(permitido, nivel)
    som = None
    try:
        trans = pc.addTransceiver(tela, direction="sendonly")
        trans.setCodecPreferences([c for c in RTCRtpSender.getCapabilities("video").codecs
                                   if c.mimeType == "video/H264"])
        if any(l.startswith("m=audio ") for l in sdp.splitlines()) and audio_windows is not None:
            som = SomPC(permitido)
            audio = pc.addTransceiver(som, direction="sendonly")
            audio.setCodecPreferences([c for c in RTCRtpSender.getCapabilities("audio").codecs
                                       if c.mimeType == "audio/opus"])
        await pc.setRemoteDescription(RTCSessionDescription(sdp=sdp, type="offer"))
        if len(pc.getTransceivers()) != (2 if som else 1) or trans.mid is None:
            raise ValueError
        await pc.setLocalDescription(await pc.createAnswer())
        if not permitido():
            raise ValueError
        anterior, _atual = _atual, pc
        if anterior:
            await anterior.close()

        @pc.on("datachannel")
        def canal(ch):
            if ch.label == "mouse" and receber_mouse is not None:
                @ch.on("message")
                def mouse(valor):
                    if pc is _atual and permitido():
                        receber_mouse(valor)
                if pc is _atual and permitido():
                    ch.send("pronto")
                return

            @ch.on("message")
            def qualidade(valor):
                if isinstance(valor, str) and valor in ("0", "1", "2", "3"):
                    tela.nivel = int(valor)

        async def vigiar():
            limite = time.monotonic() + 12
            try:
                while permitido() and pc is _atual and pc.connectionState not in ("closed", "failed"):
                    if pc.connectionState == "connected":
                        limite = time.monotonic() + 6
                    if time.monotonic() > limite or tela.readyState == "ended":
                        break
                    await asyncio.sleep(.2)
            finally:
                tela.stop()
                if som:
                    som.stop()
                await pc.close()
                await asyncio.to_thread(tela._fechar)

        asyncio.create_task(vigiar())
        return pc.localDescription.sdp
    except BaseException:
        tela.stop()
        if som:
            som.stop()
        await pc.close()
        raise


def responder(sdp, nivel, permitido, receber_mouse=None):
    if not isinstance(sdp, str) or type(nivel) is not int or not 0 <= nivel <= 3:
        raise ValueError
    with _lock:
        if not _thread.is_alive():
            _thread.start()
    tarefa = asyncio.run_coroutine_threadsafe(_negociar(sdp, nivel, permitido, receber_mouse), _loop)
    try:
        return tarefa.result(10)
    except TimeoutError:
        tarefa.cancel()
        raise
