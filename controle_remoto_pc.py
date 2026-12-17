import ctypes
import json
try:
    import video_rtc
except ImportError as erro:
    erro_video_rtc = erro
    video_rtc = None

from concurrent.futures import ThreadPoolExecutor

try:
    from mss import MSS
except ImportError:
    MSS = None

import io
import os
import secrets
import socket
import threading
import time
from urllib.parse import parse_qs
from tkinter import messagebox
import tkinter as tk

try:
    import pyautogui
except ImportError:
    pyautogui = None

try:
    from PIL import Image as PILImage
except ImportError:
    PILImage = None

try:
    from PIL import ImageDraw as PILImageDraw
    from PIL import ImageGrab
except ImportError:
    PILImageDraw = None
    ImageGrab = None

if pyautogui is not None:
    # Sem pausa de 0,1 s a cada comando e sem o "canto da tela" que cancela tudo:
    # quem controla é o celular, e arrastar até o canto é normal.
    pyautogui.PAUSE = 0
    pyautogui.FAILSAFE = False

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_ushort),
        ("wScan", ctypes.c_ushort),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_ulong),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", ctypes.c_ulong),
        ("wParamL", ctypes.c_ushort),
        ("wParamH", ctypes.c_ushort),
    ]


class INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("union", INPUTUNION)]


_pedido = None
_sessao = {"ativa": False, "ip": None, "token": None, "nome": ""}
_trava_sessao = threading.Lock()


def _sessao_ativa():
    with _trava_sessao:
        return _sessao["ativa"]


def _sessao_do_dispositivo(dispositivo, ip):
    with _trava_sessao:
        return (
            _sessao["ativa"]
            and _sessao["ip"] == ip
            and bool(dispositivo.get("token"))
            and secrets.compare_digest(
                str(_sessao["token"]), str(dispositivo["token"])
            )
        )


def _ip_autorizado(dispositivo, ip):
    return bool(dispositivo.get("ip")) and secrets.compare_digest(
        str(dispositivo["ip"]), str(ip)
    )


def _digitar_texto(texto):
    unidades = texto.encode("utf-16-le")
    quantidade = len(unidades) // 2
    eventos = (INPUT * (quantidade * 2))()
    for i in range(quantidade):
        unidade = unidades[i * 2] | (unidades[i * 2 + 1] << 8)
        eventos[i * 2] = INPUT(
            type=INPUT_KEYBOARD,
            union=INPUTUNION(
                ki=KEYBDINPUT(0, unidade, KEYEVENTF_UNICODE, 0, 0)
            ),
        )
        eventos[i * 2 + 1] = INPUT(
            type=INPUT_KEYBOARD,
            union=INPUTUNION(
                ki=KEYBDINPUT(
                    0, unidade, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0
                )
            ),
        )
    enviar = ctypes.windll.user32.SendInput
    enviar.argtypes = (ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int)
    enviar.restype = ctypes.c_uint
    enviados = enviar(len(eventos), eventos, ctypes.sizeof(INPUT))
    if enviados != len(eventos):
        raise OSError(ctypes.get_last_error(), "Falha ao enviar texto ao PC.")


# ---------------------------------------------------------------------------
# TRANSMISSÃO DA TELA
# ---------------------------------------------------------------------------
# Cada quadro é um JPEG pedido pelo celular assim que o anterior chega. O celular
# informa a região visível (zoom), a largura máxima e a qualidade desejadas.

LARGURA_PADRAO = 1280
QUALIDADE_PADRAO = 55
# Reutiliza os recursos gráficos do Windows na mesma thread entre pedidos HTTP.
_executor_captura = ThreadPoolExecutor(max_workers=1)
_captura = None


def _capturar_rapido():
    global _captura
    if MSS is not None and os.name == "nt":
        try:
            if _captura is None:
                _captura = MSS()
            # Mesmas coordenadas da tela principal usadas nos cliques e no zoom.
            largura, altura = pyautogui.size()
            tela = _captura.grab((0, 0, largura, altura))
            return PILImage.frombytes("RGB", tela.size, tela.raw, "raw", "BGRX")
        except Exception:
            if _captura is not None:
                _captura.close()
                _captura = None
    return _capturar_imagem()



def _numero_da_consulta(consulta, nome, padrao, minimo, maximo):
    try:
        valor = float((consulta.get(nome) or [padrao])[0])
    except (TypeError, ValueError):
        return padrao
    if valor != valor:  # NaN
        return padrao
    return min(maximo, max(minimo, valor))


def _regiao_da_consulta(consulta):
    x0 = _numero_da_consulta(consulta, "x0", 0.0, 0.0, 1.0)
    y0 = _numero_da_consulta(consulta, "y0", 0.0, 0.0, 1.0)
    x1 = _numero_da_consulta(consulta, "x1", 1.0, 0.0, 1.0)
    y1 = _numero_da_consulta(consulta, "y1", 1.0, 0.0, 1.0)
    if x1 - x0 < 0.05 or y1 - y0 < 0.05:
        return (0.0, 0.0, 1.0, 1.0)
    return (x0, y0, x1, y1)


def _capturar_imagem():
    if ImageGrab is not None:
        imagem = ImageGrab.grab()
    else:
        imagem = pyautogui.screenshot()
    return imagem if imagem.mode == "RGB" else imagem.convert("RGB")


def _desenhar_cursor(imagem, caixa, largura_origem, altura_origem):
    # A captura não inclui o ponteiro do mouse: desenha um, para o celular ver
    # onde o clique vai cair.
    if PILImageDraw is None:
        return
    try:
        cursor_x, cursor_y = pyautogui.position()
    except Exception:
        return
    esquerda, topo, direita, base = caixa
    if not (esquerda <= cursor_x < direita and topo <= cursor_y < base):
        return
    px = (cursor_x - esquerda) * imagem.width / max(1, direita - esquerda)
    py = (cursor_y - topo) * imagem.height / max(1, base - topo)
    flecha = [(0, 0), (0, 17), (4, 13), (7, 20), (10, 19), (7, 12), (12, 12)]
    PILImageDraw.Draw(imagem).polygon(
        [(px + x, py + y) for x, y in flecha], fill="white", outline="black"
    )


def gerar_quadro(largura_max=LARGURA_PADRAO, qualidade=QUALIDADE_PADRAO,
                 regiao=(0.0, 0.0, 1.0, 1.0)):
    captura = _executor_captura.submit(_capturar_rapido)
    try:
        imagem = captura.result(timeout=1)
    except (OSError, RuntimeError, ValueError, AttributeError):
        captura.cancel()
        imagem = _capturar_imagem()
    else:
        if imagem.resize((64, 36), PILImage.Resampling.NEAREST).getbbox() is None:
            imagem = _capturar_imagem()
    largura_tela, altura_tela = imagem.size
    caixa = (
        int(regiao[0] * largura_tela), int(regiao[1] * altura_tela),
        max(int(regiao[0] * largura_tela) + 16, round(regiao[2] * largura_tela)),
        max(int(regiao[1] * altura_tela) + 16, round(regiao[3] * altura_tela)),
    )
    caixa = (caixa[0], caixa[1], min(caixa[2], largura_tela), min(caixa[3], altura_tela))
    if caixa != (0, 0, largura_tela, altura_tela):
        imagem = imagem.crop(caixa)
    if imagem.width > largura_max:
        altura = max(1, round(imagem.height * largura_max / imagem.width))
        filtro = PILImage.Resampling.NEAREST if qualidade <= 45 else PILImage.Resampling.BILINEAR
        imagem = imagem.resize((int(largura_max), altura), filtro, reducing_gap=2.0)
    _desenhar_cursor(imagem, caixa, largura_tela, altura_tela)
    buffer = io.BytesIO()
    imagem.save(buffer, format="JPEG", quality=int(qualidade))
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# MOUSE
# ---------------------------------------------------------------------------
# No Windows usa a API direta (sem a pausa do pyautogui). Em outros sistemas cai
# no pyautogui. O botão esquerdo é solto sozinho se o celular sumir no meio de
# um arrasto, para o mouse não ficar "preso" apertado.

TEMPO_MAXIMO_ARRASTO = 8.0
_trava_mouse = threading.RLock()
_estado_mouse = {"pressionado": None, "timer": None}
ACOES_MOUSE = {"baixar_direito", "mover", "baixar", "soltar", "clique", "duplo", "direito"}


def _mover_cursor(px, py):
    if os.name == "nt":
        ctypes.windll.user32.SetCursorPos(int(px), int(py))
    else:
        pyautogui.moveTo(px, py, _pause=False)


def _rolar_mouse(passos):
    if os.name == "nt":
        # MOUSEEVENTF_WHEEL usa WHEEL_DELTA (120) por passo da rodinha.
        ctypes.windll.user32.mouse_event(0x0800, 0, 0, passos * 120, 0)
    else:
        pyautogui.scroll(passos)


def _botao_do_mouse(botao, baixo):
    if os.name == "nt":
        baixar, soltar = (0x0002, 0x0004) if botao == "esquerdo" else (0x0008, 0x0010)
        ctypes.windll.user32.mouse_event(baixar if baixo else soltar, 0, 0, 0, 0)
    else:
        nome = "left" if botao == "esquerdo" else "right"
        (pyautogui.mouseDown if baixo else pyautogui.mouseUp)(button=nome, _pause=False)


def _verificar_liberacao():
    with _trava_mouse:
        if _estado_mouse["timer"] is not threading.current_thread():
            return
        restante = _estado_mouse["prazo"] - time.monotonic()
        if restante <= 0:
            soltar_mouse()
        else:
            _iniciar_timer(restante)


def _iniciar_timer(segundos):
    temporizador = threading.Timer(segundos, _verificar_liberacao)
    temporizador.daemon = True
    _estado_mouse["timer"] = temporizador
    temporizador.start()


def _agendar_liberacao():
    _estado_mouse["prazo"] = time.monotonic() + TEMPO_MAXIMO_ARRASTO
    if _estado_mouse["timer"] is None:
        _iniciar_timer(TEMPO_MAXIMO_ARRASTO)


def soltar_mouse():
    with _trava_mouse:
        temporizador = _estado_mouse["timer"]
        if temporizador is not None:
            temporizador.cancel()
            _estado_mouse["timer"] = None
        botao = _estado_mouse["pressionado"]
        if botao:
            _estado_mouse["pressionado"] = None
            try:
                _botao_do_mouse(botao, False)
            except Exception:
                pass


def executar_mouse(acao, x=None, y=None):
    with _trava_mouse:
        if x is not None and y is not None:
            largura, altura = pyautogui.size()
            _mover_cursor(round(x * (largura - 1)), round(y * (altura - 1)))
        if acao in ("baixar", "baixar_direito"):
            botao = "direito" if acao == "baixar_direito" else "esquerdo"
            if _estado_mouse["pressionado"] != botao:
                soltar_mouse()
                _botao_do_mouse(botao, True)
                _estado_mouse["pressionado"] = botao
            _agendar_liberacao()
        elif acao == "mover":
            if _estado_mouse["pressionado"]:
                _agendar_liberacao()
        elif acao == "soltar":
            soltar_mouse()
        elif acao == "clique":
            _botao_do_mouse("esquerdo", True)
            _botao_do_mouse("esquerdo", False)
        elif acao == "duplo":
            for _ in range(2):
                _botao_do_mouse("esquerdo", True)
                _botao_do_mouse("esquerdo", False)
                time.sleep(0.03)
        elif acao == "direito":
            _botao_do_mouse("direito", True)
            _botao_do_mouse("direito", False)


def _coordenada_valida(valor):
    return (
        not isinstance(valor, bool) and isinstance(valor, (int, float))
        and valor == valor and 0 <= valor <= 1
    )


def adicionar_controles(secao, Botao, adicionar, janela, cor_ok, cor_mudo, atualizar_status):
    def revogar():
        with _trava_sessao:
            _sessao.update(ativa=False, ip=None, token=None, nome="")
        soltar_mouse()
        atualizar_status("Transmissão encerrada.")

    botao = Botao(secao, "Encerrar transmissão e controle", revogar, estilo="primario")
    adicionar(secao, botao, 1, 0, 2)
    botao.grid_remove()
    rotulo = tk.Label(secao, bg=secao.cget("bg"), fg=cor_mudo,
                      font=("Segoe UI", 10), anchor="w", wraplength=330, justify="left")
    rotulo.grid(row=2, column=0, columnspan=2, sticky="ew", padx=4, pady=(5, 2))
    exibido = aviso = None

    def atualizar():
        nonlocal exibido, aviso
        with _trava_sessao:
            pedido = _pedido
            nome = _sessao["nome"] if _sessao["ativa"] else None
        if nome:
            botao.grid()
            rotulo.config(text=f"Transmitindo para {nome}", fg=cor_ok)
        else:
            botao.grid_remove()
            rotulo.config(text="Peça a transmissão pelo celular", fg=cor_mudo)
        if pedido is not exibido:
            if aviso is not None:
                aviso.destroy()
                aviso = None
            exibido = pedido
            if pedido:
                aviso = tk.Toplevel(janela)
                aviso.title("Pedido de transmissão")
                aviso.attributes("-topmost", True)
                aviso.resizable(False, False)
                tk.Label(aviso, text=f"{pedido['nome']} ({pedido['ip']})",
                         font=("Segoe UI", 13, "bold"), wraplength=380).pack(padx=24, pady=14)
                tk.Label(aviso, text="Permitir que este celular veja a tela, ouça o som do PC e controle "
                         "o mouse e o teclado? Você pode encerrar em Controles.",
                         wraplength=370, font=("Segoe UI", 11)).pack(padx=24)
                botoes = tk.Frame(aviso)
                botoes.pack(pady=18)
                def decidir(aceitar):
                    nonlocal aviso
                    _responder_pedido(pedido, aceitar)
                    aviso.destroy()
                    aviso = None
                aviso.protocol("WM_DELETE_WINDOW", lambda: decidir(False))
                tk.Button(botoes, text="Recusar", width=14,
                          command=lambda: decidir(False)).pack(side="left", padx=6)
                tk.Button(botoes, text="Aceitar", width=14, bg="#146b45", fg="white",
                          command=lambda: decidir(True)).pack(side="left", padx=6)
        janela.after(250, atualizar)

    atualizar()


def _responder_pedido(pedido, aceitar):
    global _pedido
    with _trava_sessao:
        if _pedido is not pedido:
            return
        if aceitar and time.monotonic() < pedido["limite"]:
            _sessao.update(ativa=True, chave=object(), ip=pedido["ip"], token=pedido["token"], nome=pedido["nome"])
            pedido["aceito"] = True
        _pedido = None
        pedido["fim"].set()


def _solicitar_transmissao(dispositivo, ip):
    global _pedido
    if pyautogui is None or PILImage is None:
        return False, "Instale os componentes pelo Iniciar Programa PC.bat."
    with _trava_sessao:
        if _sessao["ativa"] or _pedido is not None:
            return False, "Já existe uma transmissão ou um pedido em andamento."
        pedido = {"ip": ip, "token": dispositivo["token"],
                  "nome": " ".join(str(dispositivo.get("nome") or "Celular").split())[:60] or "Celular",
                  "limite": time.monotonic() + 45, "fim": threading.Event(), "aceito": False}
        _pedido = pedido
    if not pedido["fim"].wait(45):
        _responder_pedido(pedido, False)
    if pedido["aceito"]:
        return True, "Transmissão autorizada."
    if time.monotonic() >= pedido["limite"]:
        return False, "O pedido expirou. Solicite novamente."
    return False, "Pedido recusado no PC."


def _validar_requisicao(handler, dispositivo):
    ip = handler.client_address[0]
    if not _ip_autorizado(dispositivo, ip):
        handler._responder(403, {
            "ok": False,
            "mensagem": "Este celular mudou de IP. Registre-o novamente no PC.",
        })
        return False
    if not _sessao_do_dispositivo(dispositivo, ip):
        handler._responder(403, {
            "ok": False, "mensagem": "Solicite a transmissão pelo celular.",
        })
        return False
    if pyautogui is None or PILImage is None:
        handler._responder(503, {
            "ok": False,
            "mensagem": "Abra Iniciar Programa PC.bat para instalar o controle remoto.",
        })
        return False
    return True


def _transmitir(handler, dispositivo, buscar, largura, qualidade, regiao):
    # JPEG com tamanho em 4 bytes, sem abrir uma conexão a cada quadro.
    ip = handler.client_address[0]
    token = dispositivo["token"]
    intervalo = 1 / (40 if qualidade <= 45 else 30 if qualidade <= 60 else 20)
    def permitido():
        atual = buscar(token)
        return atual and _ip_autorizado(atual, ip) and _sessao_do_dispositivo(atual, ip)
    try:
        handler.close_connection = True
        handler.connection.settimeout(2)
        handler.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        handler.connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 65536)
        handler.send_response(200)
        handler.send_header("Content-Type", "application/octet-stream")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Connection", "close")
        handler.end_headers()
        while permitido():
            inicio = time.monotonic()
            jpeg = gerar_quadro(largura, qualidade, regiao)
            if not permitido():
                break
            handler.wfile.write(len(jpeg).to_bytes(4, "big") + jpeg)
            restante = intervalo - (time.monotonic() - inicio)
            if restante > 0:
                time.sleep(restante)
    except (OSError, RuntimeError, ValueError, pyautogui.PyAutoGUIException):
        return


def servir_tela(handler, url, dispositivo_por_token):
    consulta = parse_qs(url.query)
    dispositivo = dispositivo_por_token((consulta.get("token") or [""])[0])
    if dispositivo is None:
        handler._responder(401, {"ok": False, "mensagem": "Celular não registrado."})
        return
    if not _validar_requisicao(handler, dispositivo):
        return
    largura = int(_numero_da_consulta(consulta, "w", LARGURA_PADRAO, 320, 2560))
    qualidade = int(_numero_da_consulta(consulta, "q", QUALIDADE_PADRAO, 20, 90))
    if consulta.get("fluxo") == ["1"]:
        return _transmitir(handler, dispositivo, dispositivo_por_token, largura, qualidade,
                           _regiao_da_consulta(consulta))
    try:
        conteudo = gerar_quadro(largura, qualidade, _regiao_da_consulta(consulta))
    except (OSError, RuntimeError, ValueError, pyautogui.PyAutoGUIException) as erro:
        handler._responder(500, {
            "ok": False,
            "mensagem": f"Não consegui capturar a tela do PC: {erro}",
        })
        return

    try:
        handler.send_response(200)
        handler.send_header("Content-Type", "image/jpeg")
        handler.send_header("Content-Length", str(len(conteudo)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(conteudo)
    except (OSError, ConnectionError):
        pass


class _MouseRTC:
    """Usa a mesma validação de comandos do HTTP, sem reter a conexão HTTP."""
    def __init__(self, ip):
        self.client_address = (ip, 0)

    def _responder(self, codigo, dados):
        self.ok = codigo == 200


def processar_post(handler, caminho, dispositivo, ip, dados):
    caminhos = {
        "/controle/estado", "/controle/autorizar", "/controle/video", "/controle/clique", "/controle/texto",
        "/controle/tecla", "/controle/rolagem", "/controle/mouse",
    }
    if caminho not in caminhos:
        return False

    if not _ip_autorizado(dispositivo, ip):
        handler._responder(403, {
            "ok": False,
            "mensagem": "Este celular mudou de IP. Registre-o novamente no PC.",
        })
        return True

    if caminho == "/controle/estado":
        try:
            tela = pyautogui.size() if pyautogui is not None else (0, 0)
        except (OSError, RuntimeError, pyautogui.PyAutoGUIException) as erro:
            handler._responder(503, {
                "ok": False,
                "mensagem": f"Não consegui consultar a tela do PC: {erro}",
            })
            return True
        ativo = _sessao_do_dispositivo(dispositivo, ip)
        with _trava_sessao:
            outra_sessao = _sessao["ativa"] and not ativo
            pendente = _pedido is not None
        handler._responder(200, {
            "ok": True,
            "versao": 7, "audio": video_rtc is not None and video_rtc.audio_windows is not None, "touchpad": True, "fluxo": True, "rtc": video_rtc is not None,
            "ativo": ativo,
            "largura": tela[0],
            "altura": tela[1],
            "mensagem": (
                "Controle remoto ativo."
                if ativo else
                "O acesso já está liberado para outro celular."
                if outra_sessao else
                "Aguardando confirmação no PC."
                if pendente else
                "Solicite a transmissão e clique em Aceitar no PC."
            ),
        })
        return True

    if caminho == "/controle/autorizar":
        ok, mensagem = _solicitar_transmissao(dispositivo, ip)
        handler._responder(200 if ok else 403, {"ok": ok, "mensagem": mensagem})
        return True

    if not _validar_requisicao(handler, dispositivo):
        return True

    if caminho == "/controle/video":
        chave = _sessao.get("chave")
        def permitido():
            return (chave is not None and _sessao.get("chave") is chave
                    and _ip_autorizado(dispositivo, ip)
                    and _sessao_do_dispositivo(dispositivo, ip))
        def receber_mouse(texto):
            if not permitido() or not isinstance(texto, str) or len(texto) > 512:
                return
            try:
                item = json.loads(texto)
            except ValueError:
                return
            if not isinstance(item, dict) or not isinstance(item.get("acao"), str):
                return
            rota = "/controle/rolagem" if item["acao"] == "rolar" else "/controle/mouse"
            processar_post(_MouseRTC(ip), rota, dispositivo, ip, item)

        try:
            if video_rtc is None:
                raise RuntimeError
            resposta = video_rtc.responder(dados.get("sdp"), dados.get("nivel"), permitido, receber_mouse)
        except Exception:
            handler._responder(503, {"ok": False, "mensagem": "Vídeo indisponível."})
        else:
            handler._responder(200, {"ok": True, "sdp": resposta})
        return True

    if caminho in ("/controle/clique", "/controle/mouse"):
        acao = "clique" if caminho == "/controle/clique" else dados.get("acao")
        x, y = dados.get("x"), dados.get("y")
        if acao not in ACOES_MOUSE:
            handler._responder(400, {"ok": False, "mensagem": "Ação de mouse inválida."})
            return True
        if dados.get("relativo") is True:
            dx, dy = dados.get("dx", 0), dados.get("dy", 0)
            if not all(type(v) in (int, float) and -100000 <= v <= 100000 for v in (dx, dy)):
                handler._responder(400, {"ok": False, "mensagem": "Movimento inválido."})
                return True
            try:
                with _trava_mouse:
                    if dx or dy:
                        px, py = pyautogui.position()
                        largura, altura = pyautogui.size()
                        _mover_cursor(max(0, min(largura - 1, round(px + dx))),
                                      max(0, min(altura - 1, round(py + dy))))
                    executar_mouse(acao)
            except (OSError, RuntimeError, pyautogui.PyAutoGUIException):
                handler._responder(500, {"ok": False, "mensagem": "Falha ao mover o mouse."})
                return True
            handler._responder(200, {"ok": True})
            return True
        precisa_ponto = acao != "soltar"
        tem_ponto = x is not None or y is not None
        if (precisa_ponto or tem_ponto) and not (
            _coordenada_valida(x) and _coordenada_valida(y)
        ):
            handler._responder(400, {"ok": False, "mensagem": "Toque inválido."})
            return True
        try:
            executar_mouse(acao, x, y)
        except (OSError, RuntimeError) as erro:
            handler._responder(500, {"ok": False, "mensagem": f"Falha no mouse: {erro}"})
            return True
        handler._responder(200, {"ok": True})
        return True

    if caminho == "/controle/texto":
        texto = dados.get("texto")
        if (not isinstance(texto, str) or not texto or len(texto) > 200
                or any(ord(caractere) < 32 for caractere in texto)):
            handler._responder(400, {
                "ok": False,
                "mensagem": "Digite um texto de até 200 caracteres, sem quebras de linha.",
            })
            return True
        try:
            _digitar_texto(texto)
        except OSError as erro:
            handler._responder(500, {"ok": False, "mensagem": str(erro)})
            return True
        handler._responder(200, {"ok": True})
        return True

    if caminho == "/controle/tecla":
        tecla = dados.get("tecla")
        permitidas = {
            "enter", "backspace", "tab", "esc", "delete", "up", "down",
            "left", "right", "home", "end", "space", "pageup", "pagedown",
        }
        if not isinstance(tecla, str) or tecla not in permitidas:
            handler._responder(400, {"ok": False, "mensagem": "Tecla não permitida."})
            return True
        try:
            pyautogui.press(tecla)
        except (OSError, RuntimeError, pyautogui.FailSafeException) as erro:
            handler._responder(500, {"ok": False, "mensagem": f"Falha na tecla: {erro}"})
            return True
        handler._responder(200, {"ok": True})
        return True

    linhas = dados.get("linhas")
    if isinstance(linhas, bool) or not isinstance(linhas, int) or not -8 <= linhas <= 8 or linhas == 0:
        handler._responder(400, {"ok": False, "mensagem": "Rolagem inválida."})
        return True
    try:
        _rolar_mouse(linhas)
    except (OSError, RuntimeError, pyautogui.FailSafeException) as erro:
        handler._responder(500, {"ok": False, "mensagem": f"Falha na rolagem: {erro}"})
        return True
    handler._responder(200, {"ok": True})
    return True
