"""Teste local de vídeo. Usa a tela real, sem salvar imagens ou abrir servidor HTTP."""
import asyncio
import json
from unittest.mock import patch
import time

import controle_remoto_pc as controle
import video_rtc as rtc


class Requisicao:
    client_address = ("127.0.0.1", 0)

    def _responder(self, codigo, dados):
        self.codigo = codigo
        self.dados = dados


async def teste():
    pc = rtc.RTCPeerConnection(rtc.RTCConfiguration(iceServers=[]))
    pc.addTransceiver("video", direction="recvonly")
    if rtc.audio_windows:
        pc.addTransceiver("audio", direction="recvonly")
    canal = pc.createDataChannel("qualidade")
    mouse = pc.createDataChannel("mouse", ordered=True)
    pronto = asyncio.Event()

    @mouse.on("message")
    def confirmar(valor):
        if valor == "pronto":
            pronto.set()

    req = Requisicao()
    ip = req.client_address[0]
    celular = {"ip": ip, "token": "teste-local"}
    try:
        await pc.setLocalDescription(await pc.createOffer())
        dados = {"sdp": pc.localDescription.sdp, "nivel": 2}
        args = (req, "/controle/video", celular, ip, dados)
        controle.processar_post(*args)
        assert req.codigo == 403
        controle._sessao.update(ativa=True, chave=object(), **celular)
        await asyncio.to_thread(controle.processar_post, *args)
        assert req.codigo == 200
        sdp = req.dados["sdp"]
        assert "H264/90000" in sdp and "VP8/90000" not in sdp
        await pc.setRemoteDescription(rtc.RTCSessionDescription(sdp=sdp, type="answer"))
        tela = next(r.track for r in pc.getReceivers() if r.track.kind == "video")
        if rtc.audio_windows:
            assert "opus/48000" in sdp.lower()
            som = next(r.track for r in pc.getReceivers() if r.track.kind == "audio")
            primeiro = await asyncio.wait_for(som.recv(), 7)
            segundo = await asyncio.wait_for(som.recv(), 3)
            assert segundo.pts > primeiro.pts and segundo.sample_rate == 48000
            print("Opus", segundo.sample_rate, segundo.samples)
        await asyncio.wait_for(pronto.wait(), 5)
        # Testa os comandos sem mover a seta nem clicar na área de trabalho real.
        with patch.object(controle, "_botao_do_mouse") as botoes, patch.object(controle, "_mover_cursor") as mover:
            mouse.send(json.dumps({"acao": "baixar_direito", "relativo": True}))
            for i in range(60):
                mouse.send(json.dumps({"acao": "mover", "relativo": True, "dx": 1, "dy": 2}))
                await asyncio.sleep(.008)
            mouse.send(json.dumps({"acao": "soltar", "relativo": True}))
            for _ in range(100):
                if botoes.call_count == 2:
                    break
                await asyncio.sleep(.01)
            assert mover.call_count == 60, mover.call_count
            assert [c.args for c in botoes.call_args_list] == [("direito", True), ("direito", False)]
            assert controle._estado_mouse["timer"] is None
            print("Mouse: 60 movimentos entre pressionar e soltar")
        for i in range(90):
            quadro = await asyncio.wait_for(tela.recv(), 7)
            if i == 0:
                inicio = time.monotonic()
                largura = quadro.width
                print("H.264", largura, quadro.height, rtc._atual.getSenders()[0].track.encoder)
            if i == 59:
                print("FPS local", round(59 / (time.monotonic() - inicio), 1))
                canal.send("1")
        print("Perfil reduzido", quadro.width, quadro.height)
        assert quadro.width <= largura
        controle._sessao["ativa"] = False
        for _ in range(20):
            if rtc._atual.connectionState == "closed":
                break
            await asyncio.sleep(.1)
        assert rtc._atual.connectionState == "closed"
        print("Revogação OK")
    finally:
        controle._sessao["ativa"] = False
        await pc.close()


if __name__ == "__main__":
    asyncio.run(teste())
