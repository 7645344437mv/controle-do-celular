import tkinter as tk
from tkinter import filedialog, simpledialog, messagebox, ttk
import subprocess
import re
import threading
import time
import io
import os
import glob
import shutil
import json
import secrets
import socket
import sys
import base64
import ctypes
import mimetypes
import webbrowser
from urllib.parse import urlparse, parse_qs, quote
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import controle_remoto_pc
import amplificador
import reserva_series
import celulares
import transferencias

try:
    import imageio_ffmpeg
except ImportError:
    imageio_ffmpeg = None

try:
    import pystray
except ImportError:
    pystray = None

# QR code é opcional: pip install qrcode[pil]
try:
    import qrcode
    from PIL import ImageTk
    QR_OK = True
except ImportError:
    QR_OK = False

# Pillow é opcional: mostra miniaturas das imagens nas mensagens
try:
    from PIL import Image as PILImage, ImageDraw as PILImageDraw
    from PIL import ImageOps as PILImageOps, ImageTk as PILImageTk
    PIL_OK = True
except ImportError:
    PIL_OK = False

# CAMINHOS DOS PROGRAMAS (adb e scrcpy)
#
# Procura o caminho salvo, a cópia local, o PATH e as pastas do usuário.
# Se não achar, pergunta onde estão (veja garantir_programas()).

PASTA_PROGRAMA = os.path.dirname(os.path.abspath(
    sys.executable if getattr(sys, "frozen", False) else __file__
))
CAMINHO_PROGRAMAS = os.path.join(PASTA_PROGRAMA, "caminhos_programas.json")
PASTA_SCRCPY = os.path.join(getattr(sys, "_MEIPASS", PASTA_PROGRAMA), "scrcpy-win64-v5.0.1")

def _carregar_caminhos():
    try:
        with open(CAMINHO_PROGRAMAS, "r", encoding="utf-8") as arquivo:
            dados = json.load(arquivo)
        return dados if isinstance(dados, dict) else {}
    except Exception:
        return {}

def _salvar_caminhos(dados):
    try:
        with open(CAMINHO_PROGRAMAS, "w", encoding="utf-8") as arquivo:
            json.dump(dados, arquivo, ensure_ascii=False, indent=2)
    except Exception:
        pass

def procurar_programa(exe, preferidos=()):
    """Devolve o caminho completo de exe, ou o próprio nome se não achar."""
    for p in preferidos:
        if p and os.path.isfile(p):
            return p
    no_path = shutil.which(exe)
    if no_path:
        return no_path
    casa = os.path.expanduser("~")
    raizes = [
        PASTA_PROGRAMA,
        os.path.dirname(PASTA_PROGRAMA),
        os.path.join(casa, "Desktop"),
        os.path.join(casa, "OneDrive", "Desktop"),
        os.path.join(casa, "Downloads"),
        os.path.join(casa, "Documents"),
        os.path.join(casa, "OneDrive", "Documents"),
    ]
    pasta_empacotada = getattr(sys, "_MEIPASS", None)
    if pasta_empacotada:
        raizes.insert(1, pasta_empacotada)
    for raiz in raizes:
        for nivel in ("", "*", "*/*", "*/*/*", "*/*/*/*"):
            achados = sorted(glob.glob(os.path.join(raiz, nivel, exe)))
            if achados:
                return achados[0]
    return exe

_caminhos_salvos = _carregar_caminhos()
adb = procurar_programa("adb.exe", (_caminhos_salvos.get("adb"), os.path.join(PASTA_SCRCPY, "adb.exe")))
scrcpy = procurar_programa("scrcpy.exe", (_caminhos_salvos.get("scrcpy"), os.path.join(PASTA_SCRCPY, "scrcpy.exe")))

def _existe(caminho):
    return os.path.isfile(caminho) or shutil.which(caminho) is not None

def garantir_programas():
    """Se o adb/scrcpy não foram achados, pede para o usuário escolher."""
    global adb, scrcpy

    if not _existe(adb):
        messagebox.showinfo(
            "Programa não encontrado",
            "Não achei o adb.exe.\n\nNa próxima janela, escolha o adb.exe "
            "que fica dentro da pasta do scrcpy."
        )
        escolhido = filedialog.askopenfilename(
            title="Escolha o adb.exe",
            filetypes=[("adb.exe", "adb.exe"), ("Todos os arquivos", "*.*")]
        )
        if escolhido:
            adb = escolhido

    if _existe(adb) and not _existe(scrcpy):
        vizinho = os.path.join(os.path.dirname(adb), "scrcpy.exe")
        if os.path.isfile(vizinho):
            scrcpy = vizinho

    if not _existe(scrcpy):
        messagebox.showinfo(
            "Programa não encontrado",
            "Não achei o scrcpy.exe.\n\nNa próxima janela, escolha o scrcpy.exe."
        )
        escolhido = filedialog.askopenfilename(
            title="Escolha o scrcpy.exe",
            filetypes=[("scrcpy.exe", "scrcpy.exe"), ("Todos os arquivos", "*.*")]
        )
        if escolhido:
            scrcpy = escolhido

    if _existe(adb) and _existe(scrcpy):
        _salvar_caminhos({"adb": adb, "scrcpy": scrcpy})
    else:
        atualizar_status("adb/scrcpy não encontrados. Feche e abra o programa para escolher de novo.")

historico_ips = celulares.HistoricoIPs(PASTA_PROGRAMA)

def alvo(ip):
    """Endereço ADB: aceita 'ip' (usa a porta 5555) ou 'ip:porta'."""
    return ip if ":" in ip else f"{ip}:5555"

def executar_adb(comando, **opcoes):
    opcoes.setdefault("creationflags", getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return subprocess.run(comando, **opcoes)

def registrar_endereco(endereco, nome=""):
    try:
        host = endereco.partition(":")[0]
        if not nome:
            nome = next((d.get("nome") for d in dispositivos_salvos if d.get("ip") == host), "")
        historico_ips.registrar(endereco, nome)
    except (OSError, ValueError) as erro:
        atualizar_status(f"Não foi possível salvar o IP: {erro}")


def listar_enderecos():
    try:
        return historico_ips.listar()
    except (OSError, ValueError) as erro:
        atualizar_status(f"Não foi possível ler o histórico: {erro}")
        return []


def carregar_ultimo_ip():
    itens = listar_enderecos()
    if itens:
        return f"{itens[0]['ip']}:{itens[0]['porta']}"
    return None


transferindo = False


def iniciar_transferencia(destino, local, remoto=None, pasta=False):
    global transferindo
    if transferindo:
        atualizar_status("Aguarde a transferência atual terminar.")
        return
    if not destino or destino != dispositivo_conectado:
        atualizar_status("A conexão mudou. Selecione o arquivo novamente.")
        return
    transferindo = True
    nome = os.path.basename((remoto or local).rstrip("/"))
    titulo = ("Recebendo " if remoto else "Enviando ") + nome
    painel_transferencia.pack(fill="x", padx=22, pady=(10, 0), before=area_conteudo)
    texto_transferencia.config(text=titulo)
    bytes_transferencia.config(text="Preparando…")
    barra_transferencia.config(mode="indeterminate")
    barra_transferencia.start(15)
    for botao in (botao_enviar, botao_receber):
        botao.config(state=tk.DISABLED)

    def mostrar(feito, total):
        if total:
            barra_transferencia.stop()
            percentual = min(99, int(100 * feito / total))
            barra_transferencia.config(mode="determinate", value=percentual)
            texto = f"{percentual}%   ·   {formatar_tamanho(feito)} / {formatar_tamanho(total)}"
        else:
            texto = formatar_tamanho(feito) + " transferidos"
        bytes_transferencia.config(text=texto)

    def concluir(ok, mensagem):
        global transferindo
        transferindo = False
        barra_transferencia.stop()
        barra_transferencia.config(mode="determinate", value=100 if ok else 0)
        bytes_transferencia.config(text="100%   ·   Concluído" if ok else "Falha na transferência")
        status.config(text=mensagem)
        for botao in (botao_enviar, botao_receber):
            botao.config(state=tk.NORMAL)
        janela.after(4500, lambda: None if transferindo else painel_transferencia.pack_forget())

    def executar():
        tarefa = transferencias.Transferencia(adb, destino, lambda n, total: janela.after(0, mostrar, n, total))
        try:
            caminho = tarefa.receber(remoto, local, pasta) if remoto else tarefa.enviar(local)
            janela.after(0, concluir, True, f"Salvo em {caminho}")
        except (OSError, ValueError, subprocess.SubprocessError) as erro:
            janela.after(0, concluir, False, f"Transferência interrompida: {erro}")

    threading.Thread(target=executar, daemon=True).start()


def enviar_arquivo():
    destino = dispositivo_conectado
    if not destino:
        atualizar_status("Conecte o celular por USB ou Wi-Fi antes de enviar.")
        return
    local = filedialog.askopenfilename(parent=janela, title="Enviar para Download/Controle do Celular")
    if local:
        iniciar_transferencia(destino, local)


# ---------------------------------------------------------------------------
# ESCOLHER ARQUIVO/PASTA DO CELULAR
# ---------------------------------------------------------------------------

# Linha do "ls -la" do Android: tipo, permissões, [links], dono, grupo, tamanho, data, hora, nome
PADRAO_LS = re.compile(
    r"^([\-dlbcps])\S{9}\.?\s+(?:\d+\s+)?\S+\s+\S+\s+(\d+)\s+"
    r"(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})\s+(.+)$"
)

def aspas_shell(texto):
    # O adb shell junta os argumentos num texto só; sem aspas, nomes com
    # espaço (ex.: "WhatsApp Images") eram quebrados em dois.
    return "'" + texto.replace("'", "'\\''") + "'"

def formatar_tamanho(numero):
    if numero is None:
        return ""
    unidades = ["B", "KB", "MB", "GB", "TB"]
    valor = float(numero)
    posicao = 0
    while valor >= 1024 and posicao < len(unidades) - 1:
        valor /= 1024
        posicao += 1
    if posicao == 0:
        return f"{int(valor)} B"
    return f"{valor:.1f} {unidades[posicao]}".replace(".", ",")

def formatar_data(data, hora):
    try:
        ano, mes, dia = data.split("-")
        return f"{dia}/{mes}/{ano} {hora}"
    except ValueError:
        return ""

def listar_detalhado_remoto(ip, caminho):
    # Lista uma pasta do celular. Devolve (itens, erro); itens é None se falhou.
    caminho_listagem = caminho if caminho.endswith("/") else f"{caminho}/"
    resultado = executar_adb(
        [adb, "-s", ip, "shell", "ls", "-la", aspas_shell(caminho_listagem)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace"
    )
    if resultado.returncode != 0:
        detalhe = (resultado.stderr or resultado.stdout).strip()
        return None, detalhe or "não foi possível abrir a pasta."

    itens = []
    for linha in resultado.stdout.splitlines():
        achou = PADRAO_LS.match(linha.rstrip("\r"))
        if achou:
            tipo, tamanho, data, hora, nome = achou.groups()
            tamanho = int(tamanho)
            data_texto = formatar_data(data, hora)
            data_ordem = f"{data} {hora}"
        else:
            partes = linha.split(maxsplit=7)
            if len(partes) < 8:
                continue
            tipo, nome = partes[0][0], partes[7]
            tamanho, data_texto, data_ordem = None, "", ""
        if tipo == "l":
            nome = nome.split(" -> ")[0]
        if nome in (".", ".."):
            continue
        itens.append({
            "nome": nome,
            "pasta": tipo in ("d", "l"),
            "caminho": f"{caminho.rstrip('/')}/{nome}",
            "local": "",
            "tamanho": tamanho,
            "data": data_texto,
            "data_ordem": data_ordem,
        })
    return itens, None

def pesquisar_arquivos_remotos(ip, termo):
    itens = []
    padrao = "'*" + termo.replace("'", "'\\''") + "*'"
    for tipo, eh_pasta in (("f", False), ("d", True)):
        resultado = executar_adb(
            [
                adb, "-s", ip, "shell", "find", "/sdcard/",
                "-type", tipo, "-iname", padrao, "-print"
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace"
        )
        achados = [c.strip() for c in resultado.stdout.splitlines() if c.strip()]
        # O find devolve código de erro quando alguma pasta é protegida; se
        # ele achou resultados, eles valem mesmo assim.
        if resultado.returncode != 0 and not achados:
            detalhe = (resultado.stderr or resultado.stdout).strip()
            atualizar_status(f"Erro ao pesquisar no celular: {detalhe}".strip())
            return None
        itens.extend(
            (caminho.rsplit("/", 1)[-1], eh_pasta, caminho) for caminho in achados
        )

    if not itens:
        atualizar_status("Nenhum arquivo ou pasta encontrado.")
    return itens

def icone_do_arquivo(nome, eh_pasta):
    if eh_pasta:
        return "📁"

    extensao = os.path.splitext(nome)[1].lower()
    if extensao in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"):
        return "🖼️"
    if extensao in (".mp4", ".mkv", ".avi", ".mov", ".3gp", ".webm"):
        return "🎬"
    if extensao in (".mp3", ".wav", ".ogg", ".m4a", ".flac"):
        return "🎵"
    if extensao == ".pdf":
        return "📕"
    if extensao in (".doc", ".docx", ".txt", ".odt", ".rtf"):
        return "📄"
    if extensao in (".zip", ".rar", ".7z", ".tar", ".gz"):
        return "📦"
    return "📃"

def selecionar_caminho_remoto(ip):
    estado = {
        "caminho": "/sdcard/", "pesquisa": False, "termo": "",
        "ordem": "nome", "inverter": False, "buscando": False, "erro": "",
    }
    selecao = {"caminho": None, "pasta": False}
    itens = []   # itens da tela atual (dicionários)
    ids = {}     # linha da tabela -> item

    dialogo = tk.Toplevel(janela)
    dialogo.title("Escolher arquivo do celular")
    dialogo.configure(bg=COR_FUNDO)
    dialogo.minsize(640, 520)
    largura = 820
    altura = min(700, dialogo.winfo_screenheight() - 90)
    pos_x = max(0, (dialogo.winfo_screenwidth() - largura) // 2)
    pos_y = max(0, (dialogo.winfo_screenheight() - altura) // 2 - 20)
    dialogo.geometry(f"{largura}x{altura}+{pos_x}+{pos_y}")
    dialogo.transient(janela)
    try:
        dialogo.wait_visibility()
        dialogo.grab_set()
    except tk.TclError:
        pass

    # Estilo escuro da tabela
    estilo = ttk.Style(dialogo)
    estilo.theme_use("clam")
    estilo.layout("Celular.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    estilo.configure(
        "Celular.Treeview", background=COR_CARTAO, fieldbackground=COR_CARTAO,
        foreground=COR_TEXTO, rowheight=32, font=("Segoe UI", 11),
        borderwidth=0, relief="flat"
    )
    estilo.map(
        "Celular.Treeview",
        background=[("selected", COR_PRIMARIA)],
        foreground=[("selected", "#ffffff")]
    )
    estilo.configure(
        "Celular.Treeview.Heading", background=COR_BOTAO, foreground=COR_MUDO,
        font=FONTE_NEGRITO, relief="flat", padding=(8, 7)
    )
    estilo.map("Celular.Treeview.Heading", background=[("active", COR_BOTAO_HOVER)])
    estilo.configure(
        "Celular.Vertical.TScrollbar", background=COR_BOTAO, troughcolor=COR_CARTAO,
        bordercolor=COR_CARTAO, arrowcolor=COR_MUDO, lightcolor=COR_BOTAO,
        darkcolor=COR_BOTAO
    )
    estilo.map("Celular.Vertical.TScrollbar", background=[("active", COR_BOTAO_HOVER)])

    # ----- Barra inferior (fixa, nunca é cortada) -----
    barra = tk.Frame(dialogo, bg=COR_FUNDO)
    barra.pack(side="bottom", fill="x", padx=14, pady=(0, 14))
    rotulo_info = tk.Label(
        dialogo, text="", anchor="w", bg=COR_FUNDO, fg=COR_MUDO, font=FONTE_PEQUENA
    )
    rotulo_info.pack(side="bottom", fill="x", padx=14, pady=(0, 8))

    # ----- Atalhos -----
    barra_atalhos = tk.Frame(dialogo, bg=COR_FUNDO)
    barra_atalhos.pack(fill="x", padx=14, pady=(14, 0))

    def criar_atalho(texto, destino):
        botao = tk.Button(
            barra_atalhos, text=texto, command=lambda: abrir_pasta(destino),
            bg=COR_BOTAO, fg=COR_TEXTO, activebackground=COR_BOTAO_ATIVO,
            activeforeground=COR_TEXTO, relief="flat", bd=0, highlightthickness=0,
            padx=12, pady=6, font=FONTE_NORMAL, cursor="hand2"
        )
        botao.pack(side="left", padx=(0, 6))
        botao.bind("<Enter>", lambda _e: botao.config(bg=COR_BOTAO_HOVER))
        botao.bind("<Leave>", lambda _e: botao.config(bg=COR_BOTAO))

    for _texto, _destino in (
        ("🏠  Início", "/sdcard/"),
        ("📥  Downloads", "/sdcard/Download/"),
        ("Do PC", transferencias.PASTA + "/"),
        ("📷  Câmera", "/sdcard/DCIM/"),
        ("🖼  Imagens", "/sdcard/Pictures/"),
        ("📄  Documentos", "/sdcard/Documents/"),
    ):
        criar_atalho(_texto, _destino)

    # ----- Caminho (clicável) + mostrar ocultos -----
    linha_caminho = tk.Frame(dialogo, bg=COR_FUNDO)
    linha_caminho.pack(fill="x", padx=14, pady=(12, 0))
    barra_caminho = tk.Frame(linha_caminho, bg=COR_FUNDO)
    barra_caminho.pack(side="left")
    mostrar_ocultos = tk.BooleanVar(value=False)
    tk.Checkbutton(
        linha_caminho, text="Mostrar ocultos", variable=mostrar_ocultos,
        command=lambda: atualizar_tabela(), bg=COR_FUNDO, fg=COR_MUDO,
        activebackground=COR_FUNDO, activeforeground=COR_TEXTO,
        selectcolor=COR_CARTAO, highlightthickness=0, bd=0, font=FONTE_PEQUENA,
        cursor="hand2"
    ).pack(side="right")

    # ----- Filtro + pesquisa no celular inteiro -----
    linha_busca = tk.Frame(dialogo, bg=COR_FUNDO)
    linha_busca.pack(fill="x", padx=14, pady=(10, 0))
    texto_pesquisa = tk.StringVar()
    campo_pesquisa = tk.Entry(
        linha_busca, textvariable=texto_pesquisa, bg=COR_CARTAO, fg=COR_TEXTO,
        insertbackground=COR_TEXTO, relief="flat", font=("Segoe UI", 11),
        highlightthickness=1, highlightbackground=COR_BORDA,
        highlightcolor=COR_PRIMARIA
    )
    campo_pesquisa.pack(side="left", fill="x", expand=True, ipady=7)
    botao_pesquisa = Botao(linha_busca, "🔎  Pesquisar no celular todo", lambda: pesquisar_no_celular())
    botao_pesquisa.pack(side="left", padx=(8, 0))
    tk.Label(
        dialogo, anchor="w", bg=COR_FUNDO, fg=COR_MUDO, font=FONTE_PEQUENA,
        text="Digite para filtrar esta pasta. Para procurar em todo o celular, digite e clique em Pesquisar."
    ).pack(fill="x", padx=14, pady=(3, 0))

    # ----- Tabela -----
    moldura = tk.Frame(dialogo, bg=COR_BORDA)
    moldura.pack(fill="both", expand=True, padx=14, pady=(10, 8))
    moldura.columnconfigure(0, weight=1)
    moldura.rowconfigure(0, weight=1)
    tabela = ttk.Treeview(
        moldura, columns=("nome", "local", "tamanho", "data"), show="headings",
        selectmode="browse", style="Celular.Treeview"
    )
    rolagem = ttk.Scrollbar(
        moldura, orient="vertical", command=tabela.yview,
        style="Celular.Vertical.TScrollbar"
    )
    tabela.configure(yscrollcommand=rolagem.set)
    tabela.grid(row=0, column=0, sticky="nsew", padx=(1, 0), pady=1)
    rolagem.grid(row=0, column=1, sticky="ns", pady=1, padx=(0, 1))
    tabela.column("nome", width=380, minwidth=200, stretch=True)
    tabela.column("local", width=260, minwidth=120, stretch=True)
    tabela.column("tamanho", width=90, minwidth=70, stretch=False, anchor="e")
    tabela.column("data", width=140, minwidth=110, stretch=False)

    def atualizar_cabecalhos():
        seta = " ▼" if estado["inverter"] else " ▲"
        titulos = {"nome": "Nome", "local": "Local", "tamanho": "Tamanho", "data": "Modificado"}
        for coluna, titulo in titulos.items():
            marca = seta if coluna == estado["ordem"] else ""
            alinhamento = "e" if coluna == "tamanho" else "w"
            if coluna == "local":
                tabela.heading(coluna, text=titulo, anchor=alinhamento)
            else:
                tabela.heading(
                    coluna, text=titulo + marca, anchor=alinhamento,
                    command=lambda c=coluna: ordenar_por(c)
                )

    def ordenar_por(coluna):
        if estado["ordem"] == coluna:
            estado["inverter"] = not estado["inverter"]
        else:
            estado["ordem"], estado["inverter"] = coluna, False
        atualizar_cabecalhos()
        atualizar_tabela()

    def eh_oculto(item):
        if estado["pesquisa"]:
            return any(p.startswith(".") for p in item["caminho"].split("/") if p)
        return item["nome"].startswith(".")

    def itens_visiveis():
        filtro = texto_pesquisa.get().strip().lower()
        visiveis = []
        for item in itens:
            if filtro and filtro not in item["nome"].lower():
                continue
            if not mostrar_ocultos.get() and eh_oculto(item):
                continue
            visiveis.append(item)

        def chave(item):
            if estado["ordem"] == "tamanho":
                return item["tamanho"] or 0
            if estado["ordem"] == "data":
                return item["data_ordem"]
            return item["nome"].lower()

        visiveis.sort(key=chave, reverse=estado["inverter"])
        visiveis.sort(key=lambda item: not item["pasta"])  # pastas sempre primeiro
        return visiveis

    def definir_info(texto, cor=COR_MUDO):
        rotulo_info.config(text=texto, fg=cor)

    def atualizar_tabela(*_args):
        tabela.delete(*tabela.get_children())
        ids.clear()
        visiveis = itens_visiveis()
        for item in visiveis:
            linha = tabela.insert("", "end", values=(
                f"{icone_do_arquivo(item['nome'], item['pasta'])}   {item['nome']}",
                item["local"],
                "" if item["pasta"] else formatar_tamanho(item["tamanho"]),
                item["data"],
            ))
            ids[linha] = item

        pastas = sum(1 for item in visiveis if item["pasta"])
        arquivos = len(visiveis) - pastas
        escondidos = 0 if mostrar_ocultos.get() else sum(1 for item in itens if eh_oculto(item))
        if not visiveis:
            resumo = "Nada encontrado." if (estado["pesquisa"] or texto_pesquisa.get().strip()) else "Pasta vazia."
        else:
            resumo = f"{pastas} {'pasta' if pastas == 1 else 'pastas'}  ·  {arquivos} {'arquivo' if arquivos == 1 else 'arquivos'}"
        if escondidos:
            resumo += f"  ·  {escondidos} oculto(s) escondido(s)"
        definir_info(resumo + "     |     Duplo clique abre a pasta ou escolhe o arquivo.")

    def desenhar_caminho():
        for filho in barra_caminho.winfo_children():
            filho.destroy()
        if estado["pesquisa"]:
            tk.Label(
                barra_caminho, text=f"🔎  Resultados para “{estado['termo']}”",
                bg=COR_FUNDO, fg=COR_TEXTO, font=FONTE_NEGRITO
            ).pack(side="left")
            return

        trilha = []
        acumulado = ""
        for parte in [p for p in estado["caminho"].split("/") if p]:
            acumulado += "/" + parte
            trilha.append((parte, acumulado + "/"))
        if len(trilha) > 5:
            trilha = [("…", None)] + trilha[-4:]

        tk.Label(barra_caminho, text="📱", bg=COR_FUNDO, fg=COR_MUDO, font=FONTE_NORMAL).pack(side="left")
        for posicao, (nome, destino) in enumerate(trilha):
            ultimo = posicao == len(trilha) - 1
            tk.Label(barra_caminho, text=" › ", bg=COR_FUNDO, fg=COR_MUDO, font=FONTE_NORMAL).pack(side="left")
            clicavel = destino is not None and not ultimo
            rotulo = tk.Label(
                barra_caminho, text=nome, bg=COR_FUNDO, font=FONTE_NEGRITO,
                fg=COR_PRIMARIA_HOVER if clicavel else COR_TEXTO,
                cursor="hand2" if clicavel else "arrow"
            )
            rotulo.pack(side="left")
            if clicavel:
                rotulo.bind("<Button-1>", lambda _e, d=destino: abrir_pasta(d))

    def atualizar_botoes():
        botao_esta_pasta.config(state=tk.DISABLED if estado["pesquisa"] else tk.NORMAL)
        botao_subir.config(text="↩  Sair da pesquisa" if estado["pesquisa"] else "⬆  Subir")
        tabela.configure(displaycolumns=(
            ("nome", "local") if estado["pesquisa"] else ("nome", "tamanho", "data")
        ))

    def abrir_pasta(caminho):
        novos, erro = listar_detalhado_remoto(ip, caminho)
        if novos is None:
            estado["erro"] = erro
            definir_info(f"Não foi possível abrir {caminho}  ({erro})", COR_PERIGO)
            return False
        estado["caminho"] = caminho if caminho.endswith("/") else caminho + "/"
        estado["pesquisa"] = False
        itens[:] = novos
        texto_pesquisa.set("")
        atualizar_botoes()
        desenhar_caminho()
        atualizar_tabela()
        return True

    def subir():
        if estado["pesquisa"]:
            abrir_pasta(estado["caminho"])
            return
        atual = estado["caminho"].rstrip("/")
        if not atual:
            return
        abrir_pasta(atual.rsplit("/", 1)[0] or "/")

    def pesquisar_no_celular():
        if estado["buscando"]:
            return
        termo = texto_pesquisa.get().strip()
        if not termo:
            termo = simpledialog.askstring(
                "Pesquisar no celular inteiro",
                "Nome ou parte do nome do arquivo/pasta:",
                parent=dialogo
            )
        if not termo or not termo.strip():
            return
        termo = termo.strip()

        estado["buscando"] = True
        botao_pesquisa.config(state=tk.DISABLED)
        definir_info(f"Pesquisando “{termo}” no celular... isso pode levar alguns segundos.")

        def concluir(encontrados):
            estado["buscando"] = False
            botao_pesquisa.config(state=tk.NORMAL)
            if encontrados is None:
                definir_info("A pesquisa falhou. Confira a conexão com o celular.", COR_PERIGO)
                return
            if not encontrados:
                definir_info(f"Nenhum arquivo ou pasta encontrado para “{termo}”.", COR_PERIGO)
                return
            itens[:] = [{
                "nome": nome, "pasta": eh_pasta, "caminho": caminho,
                "local": caminho.rsplit("/", 1)[0] or "/",
                "tamanho": None, "data": "", "data_ordem": "",
            } for nome, eh_pasta, caminho in encontrados]
            estado["pesquisa"] = True
            estado["termo"] = termo
            texto_pesquisa.set("")
            atualizar_botoes()
            desenhar_caminho()
            atualizar_tabela()

        def tarefa():
            encontrados = pesquisar_arquivos_remotos(ip, termo)
            try:
                dialogo.after(0, lambda: concluir(encontrados))
            except (tk.TclError, RuntimeError):
                pass  # a janela foi fechada durante a pesquisa

        threading.Thread(target=tarefa, daemon=True).start()

    def item_selecionado():
        marcada = tabela.selection()
        return ids.get(marcada[0]) if marcada else None

    def escolher_item():
        item = item_selecionado()
        if item is None:
            definir_info("Clique em um arquivo ou pasta da lista primeiro.", COR_PERIGO)
            return
        selecao["caminho"] = item["caminho"]
        selecao["pasta"] = item["pasta"]
        dialogo.destroy()

    def escolher_pasta_atual():
        selecao["caminho"] = estado["caminho"]
        selecao["pasta"] = True
        dialogo.destroy()

    def ao_duplo_clique(evento):
        linha = tabela.identify_row(evento.y)
        if not linha:
            return
        tabela.selection_set(linha)
        item = ids.get(linha)
        if item is None:
            return
        if item["pasta"]:
            abrir_pasta(item["caminho"])
        else:
            escolher_item()

    def ao_enter(_evento=None):
        item = item_selecionado()
        if item is None:
            return
        if item["pasta"]:
            abrir_pasta(item["caminho"])
        else:
            escolher_item()

    tabela.bind("<Double-Button-1>", ao_duplo_clique)
    tabela.bind("<Return>", ao_enter)
    tabela.bind("<BackSpace>", lambda _e: subir())
    campo_pesquisa.bind("<Return>", lambda _e: pesquisar_no_celular())
    campo_pesquisa.bind("<Down>", lambda _e: (tabela.focus_set(), (tabela.selection_set(tabela.get_children()[0]) if tabela.get_children() else None)))
    dialogo.bind("<Escape>", lambda _e: dialogo.destroy())
    texto_pesquisa.trace_add("write", atualizar_tabela)

    # ----- Botões de baixo -----
    barra.columnconfigure(0, weight=1)
    botao_subir = Botao(barra, "⬆  Subir", subir)
    botao_subir.grid(row=0, column=0, sticky="w")
    botao_cancelar = Botao(barra, "Cancelar", dialogo.destroy, estilo="fantasma")
    botao_cancelar.grid(row=0, column=1, padx=(0, 6))
    botao_esta_pasta = Botao(barra, "📂  Escolher esta pasta", escolher_pasta_atual)
    botao_esta_pasta.grid(row=0, column=2, padx=(0, 6))
    Botao(barra, "✔  Escolher selecionado", escolher_item, estilo="primario").grid(row=0, column=3)

    atualizar_cabecalhos()
    if not abrir_pasta("/sdcard/"):
        atualizar_status(f"Erro ao listar o celular: {estado['erro']}".strip())
        dialogo.destroy()
        return None, False
    campo_pesquisa.focus_set()
    janela.wait_window(dialogo)
    if selecao["caminho"] is None:
        return None, False
    return selecao["caminho"], selecao["pasta"]

def receber_arquivo():
    ip = dispositivo_conectado
    if not ip:
        atualizar_status("Conecte o celular por USB ou Wi-Fi antes de receber.")
        return

    caminho_remoto, eh_pasta = selecionar_caminho_remoto(ip)
    if not caminho_remoto:
        return

    nome_item = os.path.basename(caminho_remoto.rstrip("/"))
    if eh_pasta:
        caminho_local = filedialog.askdirectory(
            title="Escolha onde salvar a pasta"
        )
    else:
        caminho_local = filedialog.asksaveasfilename(
            title="Escolha onde salvar o arquivo",
            initialfile=nome_item
        )
    if not caminho_local:
        return

    iniciar_transferencia(ip, caminho_local, caminho_remoto, eh_pasta)


def comando_adb(comando):
    if dispositivo_conectado is None:
        atualizar_status("Celular desconectado. Conecte-o primeiro.")
        return False

    executar_adb([
        adb,
        "-s",
        dispositivo_conectado,
        "shell",
        "input",
        "keyevent",
        str(comando)
    ])
    return True

# Controla se o loop de tentativas está rodando
tentando_conectar = False
tentando_usb = False
dispositivo_conectado = None
controles_celular = []
processo_scrcpy = None
destino_scrcpy = None
audio_scrcpy_ativado = True
ganho_celular = 1.0
amplificador_disponivel = True
reiniciando_scrcpy = False
janela_controles_rapidos = None
botoes_print_rapido = []
arrasto_controles_rapidos_x = 0
arrasto_controles_rapidos_y = 0

# Qualidade da imagem do scrcpy: nome do botão, detalhes, dica e opções extras.
# "melhor" não passa nenhuma opção: é o comportamento padrão do scrcpy.
QUALIDADES = {
    "rapido": (
        "Rápido", "800 px · 2 Mb/s · 30 fps", "para Wi-Fi fraco ou ping alto",
        ["--max-size=800", "--video-bit-rate=2M", "--max-fps=30"],
    ),
    "equilibrado": (
        "Equilibrado", "1280 px · 6 Mb/s · 60 fps", "para o uso normal no Wi-Fi",
        ["--max-size=1280", "--video-bit-rate=6M", "--max-fps=60"],
    ),
    "melhor": (
        "Máxima", "resolução total · padrão do scrcpy", "para Wi-Fi bom ou cabo USB",
        [],
    ),
    "series": (
        "Séries", "1280 px · 4 Mb/s · até 60 fps", "mais estabilidade com leve atraso nos controles",
        ["--max-size=1280", "--video-bit-rate=4M", "--max-fps=60"],
    ),
}
QUALIDADE_PADRAO = "melhor"
CAMINHO_PREFERENCIAS = os.path.join(PASTA_PROGRAMA, "preferencias.json")

def carregar_qualidade():
    try:
        with open(CAMINHO_PREFERENCIAS, "r", encoding="utf-8") as arquivo:
            dados = json.load(arquivo)
        chave = dados.get("qualidade") if isinstance(dados, dict) else None
        return chave if chave in QUALIDADES else QUALIDADE_PADRAO
    except Exception:
        return QUALIDADE_PADRAO

def salvar_qualidade(chave):
    try:
        try:
            with open(CAMINHO_PREFERENCIAS, "r", encoding="utf-8") as arquivo:
                dados = json.load(arquivo)
            if not isinstance(dados, dict):
                dados = {}
        except (OSError, json.JSONDecodeError):
            dados = {}
        dados["qualidade"] = chave
        with open(CAMINHO_PREFERENCIAS, "w", encoding="utf-8") as arquivo:
            json.dump(dados, arquivo, ensure_ascii=False, indent=2)
    except Exception:
        pass

qualidade_atual = carregar_qualidade()
nivel_reserva = 0
AJUSTES_TELA = {
    "preencher": ("Tela: preencher", "stretched"),
    "proporcao": ("Tela: manter proporção", "letterbox"),
}
AJUSTE_TELA_PADRAO = "preencher"

def carregar_ajuste_tela():
    try:
        with open(CAMINHO_PREFERENCIAS, "r", encoding="utf-8") as arquivo:
            dados = json.load(arquivo)
        chave = dados.get("ajuste_tela") if isinstance(dados, dict) else None
        return chave if chave in AJUSTES_TELA else AJUSTE_TELA_PADRAO
    except Exception:
        return AJUSTE_TELA_PADRAO

def salvar_ajuste_tela(chave):
    try:
        try:
            with open(CAMINHO_PREFERENCIAS, "r", encoding="utf-8") as arquivo:
                dados = json.load(arquivo)
            if not isinstance(dados, dict):
                dados = {}
        except (OSError, json.JSONDecodeError):
            dados = {}
        dados["ajuste_tela"] = chave
        with open(CAMINHO_PREFERENCIAS, "w", encoding="utf-8") as arquivo:
            json.dump(dados, arquivo, ensure_ascii=False, indent=2)
    except Exception:
        pass

ajuste_tela_atual = carregar_ajuste_tela()
indicador_conexao: tk.Label
indicador_ping: tk.Label
ping_monitor_id = 0

def atualizar_controles_celular(ativado):
    estado = tk.NORMAL if ativado else tk.DISABLED
    janela.after(
        0,
        lambda: [controle.config(state=estado) for controle in controles_celular]
    )

def atualizar_status(texto):
    # janela.after garante que a atualização do label acontece
    # de forma segura, já que essa função pode ser chamada de
    # dentro de uma thread separada.
    janela.after(0, lambda: status.config(text=texto))

def atualizar_indicador_conexao(destino, tipo=None):
    if destino:
        modo = f" · {tipo}" if tipo else ""
        texto = f"Conectado em {destino}{modo}"
        cor_texto = COR_OK
    else:
        texto = "Celular desconectado"
        cor_texto = COR_MUDO
    janela.after(
        0,
        lambda: indicador_conexao.config(text=texto, fg=cor_texto)
    )

def atualizar_ping(texto, cor_texto=None, monitor_id=None):
    if cor_texto is None:
        cor_texto = COR_MUDO

    def atualizar():
        if monitor_id is None or monitor_id == ping_monitor_id:
            indicador_ping.config(text=texto, fg=cor_texto)
    janela.after(0, atualizar)

def iniciar_monitor_ping(destino):
    global ping_monitor_id
    host = destino.split(":", 1)[0]
    ping_monitor_id += 1
    monitor_id = ping_monitor_id
    atualizar_ping("Ping medindo...", monitor_id=monitor_id)
    threading.Thread(
        target=monitorar_ping,
        args=(host, monitor_id),
        daemon=True
    ).start()

def parar_monitor_ping(texto="Ping —"):
    global ping_monitor_id
    ping_monitor_id += 1
    atualizar_ping(texto)

def monitorar_ping(host, monitor_id):
    amostras = []
    padrao = re.compile(r"\b(?:time|tempo)\s*(=|<)\s*(\d+)\s*ms\b", re.IGNORECASE)
    while (
        monitor_id == ping_monitor_id
        and dispositivo_conectado is not None
        and dispositivo_conectado.split(":", 1)[0] == host
    ):
        medida = None
        try:
            # Sem text=True: o ping do Windows escreve no código de página
            # do console (cp850 no Brasil), que não é UTF-8 válido. Decodificar
            # como texto fazia a thread morrer e o indicador ficar "medindo...".
            # CREATE_NO_WINDOW evita a janela preta piscando a cada medição.
            resultado = subprocess.run(
                ["ping", "-n", "1", "-w", "1000", host],
                capture_output=True,
                timeout=3,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )
        except subprocess.TimeoutExpired:
            texto = "Ping sem resposta"
            cor_texto = COR_PERIGO
        except Exception as erro:
            # Qualquer falha é mostrada no indicador em vez de matar a thread.
            if monitor_id == ping_monitor_id:
                atualizar_ping(
                    f"Ping ICMP indisponível: {erro}",
                    COR_PERIGO,
                    monitor_id
                )
            return
        else:
            resposta = (resultado.stdout + resultado.stderr).decode("latin-1")
            medida = padrao.search(resposta)
            if medida:
                operador, milissegundos = medida.groups()
                latencia = (
                    f"<{milissegundos} ms"
                    if operador == "<"
                    else f"{milissegundos} ms"
                )
                texto = f"Ping {latencia}"
                cor_texto = COR_TEXTO
            else:
                texto = "Ping sem resposta"
                cor_texto = COR_PERIGO

        if monitor_id != ping_monitor_id:
            return
        amostras.append(int(medida.group(2)) if medida else None)
        amostras = amostras[-8:]
        estabilidade = celulares.classificar_ping(amostras)
        if estabilidade:
            texto += " · " + estabilidade
            cor_texto = COR_OK if estabilidade == "Estável" else "#ffc779"
        atualizar_ping(texto, cor_texto, monitor_id)

        time.sleep(2)

def atualizar_botao_conectar(texto):
    janela.after(0, lambda: botao_conectar.config(text=texto))

def atualizar_botao_usb(texto):
    janela.after(0, lambda: botao_usb.config(text=texto))

def atualizar_botao_audio_scrcpy():
    texto = (
        "🔇  Desativar áudio"
        if audio_scrcpy_ativado
        else "🔊  Ativar áudio"
    )
    botao_audio_scrcpy.config(text=texto)

# O scrcpy já suporta zoom com o mouse usando Ctrl + clique e arraste.
# Configuramos o atalho para Ctrl para deixar o uso mais intuitivo.
espelhos_extras = {}
gravador = None
arquivo_gravacao = None
geracao_conexao = 0
portas_visiveis = {}
buscando = False
reconectando = False


def falha_amplificador(processo, erro):
    def recuperar():
        global amplificador_disponivel, reiniciando_scrcpy
        if processo is processo_scrcpy and processo.poll() is None and not reiniciando_scrcpy:
            amplificador_disponivel = False
            seletor_ganho.set("100%")
            seletor_ganho.configure(state="disabled")
            aplicar_ganho()
            reiniciando_scrcpy = True
            atualizar_status(f"Falha na saída de áudio. Voltando ao som normal: {erro}")
            threading.Thread(target=reiniciar_scrcpy_com_audio, args=(processo, destino_scrcpy),
                             daemon=True).start()
    janela.after(0, recuperar)


def aplicar_ganho(evento=None):
    global ganho_celular
    ganho_celular = int(seletor_ganho.get().rstrip("%")) / 100
    atualizar_status(f"Som do celular no PC: {ganho_celular:.0%}")


def aumentar_reserva(processo, nivel):
    def aplicar():
        global nivel_reserva, reiniciando_scrcpy
        if (qualidade_atual != "series" or processo is not processo_scrcpy
                or processo.poll() is not None or reiniciando_scrcpy
                or nivel != nivel_reserva or nivel + 1 >= len(reserva_series.NIVEIS)
                or not destino_scrcpy or dispositivo_conectado != destino_scrcpy
                or (gravador is not None and gravador.poll() is None)):
            return
        nivel_reserva += 1
        atualizar_botoes_qualidade()
        reiniciando_scrcpy = True
        atualizar_status(f"Aumentando a reserva para {reserva_series.NIVEIS[nivel_reserva]} ms...")
        threading.Thread(target=reiniciar_scrcpy_com_qualidade,
                         args=(processo, destino_scrcpy, "series"), daemon=True).start()
    janela.after(0, aplicar)


def iniciar_scrcpy(destino, tela_cheia=False):
    global processo_scrcpy, destino_scrcpy, geracao_conexao, reconectando

    if gravador is not None and gravador.poll() is None and destino_scrcpy != destino:
        atualizar_status("Finalize a gravação antes de mudar o celular principal.")
        return False
    if destino_scrcpy == destino and processo_scrcpy is not None and processo_scrcpy.poll() is None:
        return True
    novo = espelhos_extras.get(destino)
    if novo is None or novo.poll() is not None:
        comando = [
            scrcpy,
            "--always-on-top",
            "--shortcut-mod=lctrl",
            f"--render-fit={AJUSTES_TELA[ajuste_tela_atual][1]}",
            "-s",
            destino,
        ]
        if tela_cheia:
            comando.append("--fullscreen")
        if not audio_scrcpy_ativado:
            comando.append("--no-audio")
        comando.extend(QUALIDADES[qualidade_atual][3])
        series = qualidade_atual == "series"
        nivel = nivel_reserva
        if series:
            comando.extend(reserva_series.opcoes(nivel, audio_scrcpy_ativado))
        try:
            def abrir(args, **opcoes):
                if series:
                    opcoes.update(stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                return subprocess.Popen(args, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), **opcoes)
            if audio_scrcpy_ativado and amplificador_disponivel:
                novo = amplificador.iniciar(comando, abrir, lambda: ganho_celular, falha_amplificador)
            else:
                novo = abrir(comando)
            if series:
                threading.Thread(target=reserva_series.observar,
                                 args=(novo, nivel, aumentar_reserva), daemon=True).start()
        except OSError as erro:
            atualizar_status(f"Erro ao iniciar o scrcpy: {erro}")
            return False

    if processo_scrcpy is not None and processo_scrcpy.poll() is None:
        espelhos_extras[destino_scrcpy] = processo_scrcpy
    espelhos_extras.pop(destino, None)
    geracao_conexao += 1
    reconectando = False
    processo_scrcpy, destino_scrcpy = novo, destino
    return True

def reiniciar_scrcpy_com_audio(processo_anterior, destino):
    global processo_scrcpy, reiniciando_scrcpy

    try:
        if processo_anterior.poll() is None:
            processo_anterior.terminate()
            try:
                processo_anterior.wait(timeout=5)
            except subprocess.TimeoutExpired:
                processo_anterior.kill()
                processo_anterior.wait()

        if processo_scrcpy is processo_anterior:
            processo_scrcpy = None

        if dispositivo_conectado == destino:
            if iniciar_scrcpy(destino):
                estado = "ativado" if audio_scrcpy_ativado else "desativado"
                atualizar_status(f"Áudio do celular {estado} no computador.")
        else:
            atualizar_status(
                "Preferência de áudio salva para a próxima conexão scrcpy."
            )
    except OSError as erro:
        atualizar_status(f"Erro ao alternar o áudio do scrcpy: {erro}")
    finally:
        reiniciando_scrcpy = False
        janela.after(0, lambda: botao_audio_scrcpy.config(state=tk.NORMAL))

def alternar_audio_scrcpy():
    global audio_scrcpy_ativado, reiniciando_scrcpy

    if reiniciando_scrcpy:
        return

    audio_scrcpy_ativado = not audio_scrcpy_ativado
    atualizar_botao_audio_scrcpy()

    processo = processo_scrcpy
    destino = destino_scrcpy
    if processo is None or processo.poll() is not None or destino is None:
        estado = "ativado" if audio_scrcpy_ativado else "desativado"
        atualizar_status(
            f"Áudio do celular {estado} na próxima abertura do scrcpy."
        )
        return

    reiniciando_scrcpy = True
    botao_audio_scrcpy.config(state=tk.DISABLED)
    atualizar_status("Alternando o áudio do celular no scrcpy...")
    threading.Thread(
        target=reiniciar_scrcpy_com_audio,
        args=(processo, destino),
        daemon=True
    ).start()

def atualizar_botoes_qualidade():
    for chave, botao in botoes_qualidade.items():
        if chave == qualidade_atual:
            botao._bg, botao._hover, botao._fg = COR_PRIMARIA, COR_PRIMARIA_HOVER, "#ffffff"
            ativo = COR_PRIMARIA
        else:
            botao._bg, botao._hover, botao._fg = COR_BOTAO, COR_BOTAO_HOVER, COR_TEXTO
            ativo = COR_BOTAO_ATIVO
        botao.config(bg=botao._bg, fg=botao._fg,
                     activebackground=ativo, activeforeground=botao._fg)
    _nome, detalhes, dica, _opcoes = QUALIDADES[qualidade_atual]
    if qualidade_atual == "series":
        dica = f"Reserva automática: {reserva_series.NIVEIS[nivel_reserva]} ms"
    descricao_qualidade.config(text=f"{detalhes}\n{dica[0].upper() + dica[1:]}")

def reiniciar_scrcpy_com_qualidade(processo_anterior, destino, chave):
    global processo_scrcpy, reiniciando_scrcpy

    try:
        tela_cheia = reserva_series.tela_cheia(processo_anterior.pid)
        if processo_anterior.poll() is None:
            processo_anterior.terminate()
            try:
                processo_anterior.wait(timeout=5)
            except subprocess.TimeoutExpired:
                processo_anterior.kill()
                processo_anterior.wait()

        if processo_scrcpy is processo_anterior:
            processo_scrcpy = None

        if dispositivo_conectado == destino:
            if iniciar_scrcpy(destino, tela_cheia=tela_cheia):
                atualizar_status(
                    f"Qualidade aplicada: {QUALIDADES[chave][0].split()[-1]}."
                )
    except OSError as erro:
        atualizar_status(f"Erro ao trocar a qualidade do scrcpy: {erro}")
    finally:
        reiniciando_scrcpy = False

def atualizar_botao_ajuste_tela():
    if "botao_ajuste_tela" in globals():
        botao_ajuste_tela.config(text=AJUSTES_TELA[ajuste_tela_atual][0])

def reiniciar_scrcpy_com_ajuste(processo_anterior, destino, chave):
    global processo_scrcpy, reiniciando_scrcpy

    try:
        if processo_anterior.poll() is None:
            processo_anterior.terminate()
            try:
                processo_anterior.wait(timeout=5)
            except subprocess.TimeoutExpired:
                processo_anterior.kill()
                processo_anterior.wait()

        if processo_scrcpy is processo_anterior:
            processo_scrcpy = None

        if dispositivo_conectado == destino:
            if iniciar_scrcpy(destino):
                rotulo = AJUSTES_TELA[chave][0].replace("Tela: ", "")
                atualizar_status(f"Ajuste da tela aplicado: {rotulo}.")
    except OSError as erro:
        atualizar_status(f"Erro ao ajustar a tela do scrcpy: {erro}")
    finally:
        reiniciando_scrcpy = False
        janela.after(0, lambda: botao_ajuste_tela.config(state=tk.NORMAL))

def alternar_ajuste_tela():
    global ajuste_tela_atual, reiniciando_scrcpy

    if reiniciando_scrcpy:
        return

    ajuste_tela_atual = (
        "proporcao" if ajuste_tela_atual == "preencher" else "preencher"
    )
    salvar_ajuste_tela(ajuste_tela_atual)
    atualizar_botao_ajuste_tela()

    processo = processo_scrcpy
    destino = destino_scrcpy
    if processo is None or processo.poll() is not None or destino is None:
        atualizar_status(
            f"{AJUSTES_TELA[ajuste_tela_atual][0]} será usado na próxima abertura."
        )
        return

    reiniciando_scrcpy = True
    botao_ajuste_tela.config(state=tk.DISABLED)
    atualizar_status("Aplicando ajuste da tela...")
    threading.Thread(
        target=reiniciar_scrcpy_com_ajuste,
        args=(processo, destino, ajuste_tela_atual),
        daemon=True,
    ).start()

def escolher_qualidade(chave):
    global qualidade_atual, reiniciando_scrcpy, nivel_reserva

    if chave == qualidade_atual or reiniciando_scrcpy:
        return

    qualidade_atual = chave
    nivel_reserva = 0
    salvar_qualidade(chave)
    atualizar_botoes_qualidade()
    rotulo = QUALIDADES[chave][0].split()[-1]

    processo = processo_scrcpy
    destino = destino_scrcpy
    if processo is None or processo.poll() is not None or destino is None:
        atualizar_status(f"Qualidade {rotulo} será usada na próxima abertura do scrcpy.")
        return

    reiniciando_scrcpy = True
    atualizar_status(f"Aplicando qualidade {rotulo}...")
    threading.Thread(
        target=reiniciar_scrcpy_com_qualidade,
        args=(processo, destino, chave),
        daemon=True
    ).start()

def tentar_conectar_uma_vez():
    """Faz UMA tentativa de conexão. Retorna True se conectou."""

    atualizar_status("Verificando celular...")

    # -d limita a consulta ao USB, mesmo com outros celulares no Wi-Fi.
    geracao = geracao_conexao
    resultado = executar_adb([adb, "-d", "get-serialno"], capture_output=True, text=True, timeout=8)
    serial = resultado.stdout.strip()
    if resultado.returncode or not serial or serial == "unknown":
        atualizar_status("Conecte um celular pelo cabo e autorize a Depuração USB.")
        return False

    # Pega as informações da rede do celular
    atualizar_status("Procurando IP do celular...")

    resultado = executar_adb(
        [adb, "-s", serial, "shell", "ip", "route"],
        capture_output=True,
        text=True
    )

    texto = resultado.stdout

    # Procura o IP depois de "src"
    resultado_ip = re.search(
        r"src\s+(\d+\.\d+\.\d+\.\d+)",
        texto
    )

    if resultado_ip is None:
        atualizar_status("IP não encontrado. Tentando novamente...")
        return False

    ip_celular = resultado_ip.group(1)

    if not tentando_conectar or geracao != geracao_conexao:
        return False
    # Ativa ADB por Wi-Fi
    atualizar_status("Ativando conexão Wi-Fi...")

    executar_adb(
        [adb, "-s", serial, "tcpip", "5555"],
        capture_output=True,
        text=True
    )

    if not tentando_conectar or geracao != geracao_conexao:
        return False
    return tentar_conectar_por_ip_uma_vez(ip_celular, geracao)


def loop_de_tentativas():
    global tentando_conectar

    hosts_tentados = set()
    salvos = sorted(
        (
            d for d in dispositivos_salvos
            if isinstance(d, dict) and d.get("ip")
        ),
        key=lambda d: not bool(d.get("favorito")),
    )
    portas = celulares.portas_anunciadas(listar_servicos_mdns()) if salvos else {}

    for disp in salvos:
        if not tentando_conectar:
            return
        host = str(disp["ip"]).strip()
        if not host or host in hosts_tentados:
            continue
        hosts_tentados.add(host)
        porta = portas.get(host) or disp.get("porta") or 5555
        endereco = f"{host}:{porta}"
        nome = disp.get("nome") or disp.get("modelo") or host
        atualizar_status(f"Tentando conectar a {nome} em {endereco}...")
        try:
            if tentar_conectar_por_ip_uma_vez(endereco):
                tentando_conectar = False
                atualizar_botao_conectar("Conectar automaticamente")
                return
        except (OSError, subprocess.TimeoutExpired) as erro:
            atualizar_status(f"Falha ao conectar a {nome} ({erro}).")

    if not tentando_conectar:
        return

    ip = carregar_ultimo_ip()
    if ip:
        host, _, porta = ip.partition(":")
        if host not in hosts_tentados:
            ip = f"{host}:{portas.get(host) or descobrir_porta_conexao(host) or porta}"
            hosts_tentados.add(host)
            atualizar_status(f"Tentando o último IP salvo: {ip}...")
            try:
                if tentar_conectar_por_ip_uma_vez(ip):
                    tentando_conectar = False
                    atualizar_botao_conectar("Conectar automaticamente")
                    return
            except (OSError, subprocess.TimeoutExpired) as erro:
                atualizar_status(f"Falha no último IP ({erro}).")

    if not tentando_conectar:
        return

    if hosts_tentados:
        atualizar_status("Celulares salvos sem resposta. Tentando conectar pelo cabo USB...")
    else:
        atualizar_status("Nenhum celular salvo. Tentando conectar pelo cabo USB...")

    tentativa = 0

    while tentando_conectar:
        tentativa += 1
        try:
            atualizar_status(f"[Tentativa {tentativa}] Verificando celular pelo cabo USB...")
            conectou = tentar_conectar_uma_vez()
        except (OSError, subprocess.TimeoutExpired) as erro:
            atualizar_status(f"Erro ao tentar pelo cabo USB: {erro}")
            conectou = False

        if conectou:
            tentando_conectar = False
            atualizar_botao_conectar("Conectar automaticamente")
            break

        if not tentando_conectar:
            # Usuário clicou em "Parar tentativas" durante a checagem
            break

        # Espera um pouco antes de tentar de novo, para não
        # sobrecarregar o ADB nem a CPU
        time.sleep(3)

def conectar_automaticamente():
    global tentando_conectar, geracao_conexao

    if tentando_ip:
        atualizar_status("Pare a tentativa por IP antes de usar a conexão automática.")
        return

    if tentando_usb:
        atualizar_status("Aguarde a tentativa de conexão USB terminar.")
        return

    if tentando_conectar:
        # Já está tentando -> clicar de novo cancela as tentativas
        geracao_conexao += 1
        tentando_conectar = False
        atualizar_status("Tentativas de conexão interrompidas.")
        atualizar_botao_conectar("Conectar automaticamente")
        return

    tentando_conectar = True
    atualizar_botao_conectar("⏹  Parar tentativas")

    thread = threading.Thread(target=loop_de_tentativas, daemon=True)
    thread.start()

def desconectar():
    global tentando_conectar, dispositivo_conectado, processo_scrcpy, destino_scrcpy
    global tentando_ip, geracao_conexao, reconectando
    geracao_conexao += 1
    reconectando = tentando_ip = False
    destino_anterior = dispositivo_conectado
    if gravador is not None:
        parar_gravacao()
    atualizar_botao_conectar_salvo("Conectar celular salvo")

    # Se estiver no meio de tentativas de conexão, cancela o loop
    tentando_conectar = False
    dispositivo_conectado = None
    ocultar_controles_rapidos()
    atualizar_indicador_conexao(None)
    parar_monitor_ping()
    atualizar_controles_celular(False)
    atualizar_botao_conectar("Conectar automaticamente")

    status.config(text="Desconectando...")
    janela.update_idletasks()

    if processo_scrcpy is not None and processo_scrcpy.poll() is None:
        try:
            processo_scrcpy.terminate()
        except OSError as erro:
            atualizar_status(f"Erro ao fechar o scrcpy: {erro}")
    processo_scrcpy = None
    destino_scrcpy = None

    if destino_anterior and ":" in destino_anterior:
        threading.Thread(target=desconectar_adb, args=(destino_anterior,), daemon=True).start()

    status.config(text="Celular desconectado.")

# CONECTAR PELO ÚLTIMO IP (SEM PRECISAR DO CABO USB)
#
# Só funciona se o modo "ADB por Wi-Fi" do celular ainda estiver
# ativo (esse modo é desligado quando o celular reinicia; nesse
# caso é preciso conectar 1x pelo USB de novo para reativá-lo).

tentando_ip = False
tentativa_historico = None

def atualizar_botao_conectar_salvo(texto):
    janela.after(0, lambda: botao_conectar_salvo.config(text=texto))

def desconectar_adb(destino):
    try:
        executar_adb([adb, "disconnect", destino], capture_output=True, timeout=6)
    except (OSError, subprocess.TimeoutExpired):
        pass


def tentar_conectar_por_ip_uma_vez(ip, geracao=None):
    atualizar_status(f"Conectando por Wi-Fi em {ip}...")

    if geracao is None:
        geracao = geracao_conexao
    try:
        resultado = executar_adb([adb, "connect", alvo(ip)], capture_output=True,
                                 text=True, errors="replace", timeout=8)
    except (OSError, subprocess.TimeoutExpired):
        return False
    if geracao != geracao_conexao:
        return False
    resposta = (resultado.stdout + resultado.stderr).strip().lower()
    if resultado.returncode == 0 and re.search(r"(?m)^(?:already )?connected to ", resposta):
        if not iniciar_scrcpy(alvo(ip)):
            return False
        global dispositivo_conectado
        dispositivo_conectado = alvo(ip)
        atualizar_indicador_conexao(dispositivo_conectado, "Wi-Fi")
        iniciar_monitor_ping(dispositivo_conectado)
        atualizar_status(f"Conectado por Wi-Fi! IP: {ip}")
        atualizar_controles_celular(True)
        registrar_endereco(alvo(ip))

        janela.after(0, mostrar_controles_rapidos)

        return True

    else:
        atualizar_status(
            f"Sem resposta de {ip}. Tentando novamente..."
        )
        return False

def loop_de_tentativas_ip(ip):
    global tentando_ip

    tentativa = 0

    geracao = geracao_conexao
    host, _, porta = alvo(ip).partition(":")
    while tentando_ip and geracao == geracao_conexao:
        porta = descobrir_porta_conexao(host) or porta
        if not tentando_ip or geracao != geracao_conexao:
            break
        ip = f"{host}:{porta}"
        tentativa += 1
        atualizar_status(
            f"[Tentativa {tentativa}] Conectando em {ip} via Wi-Fi..."
        )

        conectou = tentar_conectar_por_ip_uma_vez(ip, geracao)

        if conectou:
            tentando_ip = False
            atualizar_botao_conectar_salvo("Conectar celular salvo")
            break

        if not tentando_ip:
            break

        time.sleep(3)

    if tentando_ip and geracao != geracao_conexao and threading.current_thread() is tentativa_historico:
        tentando_ip = False
        atualizar_botao_conectar_salvo("Conectar celular salvo")


def conectar_pelo_ultimo_ip(endereco=None):
    global tentando_ip, geracao_conexao, tentativa_historico

    if tentando_usb:
        atualizar_status("Aguarde a tentativa de conexão USB terminar.")
        return

    if tentando_ip:
        # Já está tentando -> clicar de novo cancela
        geracao_conexao += 1
        tentando_ip = False
        status.config(text="Tentativas de conexão via IP interrompidas.")
        atualizar_botao_conectar_salvo("Conectar celular salvo")
        return

    ip = endereco or carregar_ultimo_ip()

    if not ip:
        status.config(
            text="Nenhum IP salvo ainda. Conecte 1x pelo USB primeiro."
        )
        return

    tentando_ip = True
    atualizar_botao_conectar_salvo("⏹  Parar tentativas")

    tentativa_historico = threading.Thread(target=loop_de_tentativas_ip, args=(ip,), daemon=True)
    tentativa_historico.start()

def conectar_so_a_cabo():
    global tentando_usb

    if tentando_usb:
        return
    if tentando_conectar or tentando_ip:
        atualizar_status("Pare a outra tentativa de conexão antes de usar USB.")
        return

    tentando_usb = True
    atualizar_botao_usb("⏳  Conectando USB...")
    threading.Thread(target=conectar_usb, daemon=True).start()

def conectar_usb():
    global tentando_usb, dispositivo_conectado
    geracao = geracao_conexao

    try:
        atualizar_status("Procurando celular conectado por USB...")
        resultado = executar_adb(
            [adb, "-d", "get-serialno"],
            capture_output=True,
            text=True,
            timeout=15
        )
        serial = resultado.stdout.strip()
        if resultado.returncode != 0 or not serial or serial == "unknown":
            detalhe = (resultado.stderr or resultado.stdout).strip()
            detalhe_lower = detalhe.lower()
            if "more than one device" in detalhe_lower:
                atualizar_status(
                    "Há mais de um aparelho USB conectado. Deixe conectado "
                    "somente o celular que deseja usar."
                )
            elif "unauthorized" in detalhe_lower:
                atualizar_status(
                    "Autorize a Depuração USB na tela do celular e tente novamente."
                )
            elif "no devices" in detalhe_lower:
                atualizar_status(
                    "Nenhum celular detectado por USB. Ative a Depuração USB, "
                    "desbloqueie o celular e use um cabo de dados."
                )
            else:
                atualizar_status(
                    f"Erro ao detectar celular por USB: {detalhe or 'ADB não respondeu.'}"
                )
            return

        if geracao != geracao_conexao or not iniciar_scrcpy(serial):
            return

        dispositivo_conectado = serial
        janela.after(0, mostrar_controles_rapidos)
        atualizar_indicador_conexao(dispositivo_conectado, "USB")
        parar_monitor_ping("Ping não se aplica (USB)")
        atualizar_controles_celular(True)
        atualizar_status(f"Conectado somente por USB: {serial}")
    except (OSError, subprocess.TimeoutExpired) as erro:
        atualizar_status(f"Erro ao conectar por USB: {erro}")
    finally:
        tentando_usb = False
        atualizar_botao_usb("Usar cabo USB")

# CONTROLES DO CELULAR

def aumentar_volume():
    comando_adb(24)

def diminuir_volume():
    comando_adb(25)

def aumentar_brilho():
    comando_adb(221)

def diminuir_brilho():
    comando_adb(220)

def voltar():
    comando_adb(4)

def inicio():
    comando_adb(3)

def recentes():
    comando_adb(187)

def bloquear():
    comando_adb(26)

def alternar_recolhimento_controles_rapidos(recolher):
    if janela_controles_rapidos is None or not janela_controles_rapidos.winfo_exists():
        return

    if recolher:
        cabecalho_controles_rapidos.pack_forget()
        corpo_controles_rapidos.pack_forget()
        barra_recolhida_controles_rapidos.pack(fill="both", expand=True)
    else:
        barra_recolhida_controles_rapidos.pack_forget()
        cabecalho_controles_rapidos.pack(fill="x")
        corpo_controles_rapidos.pack(padx=4, pady=(0, 4))

def mover_controles_rapidos_iniciar(evento):
    global arrasto_controles_rapidos_x, arrasto_controles_rapidos_y
    if janela_controles_rapidos is None:
        return
    arrasto_controles_rapidos_x = evento.x_root - janela_controles_rapidos.winfo_x()
    arrasto_controles_rapidos_y = evento.y_root - janela_controles_rapidos.winfo_y()

def mover_controles_rapidos(evento):
    if janela_controles_rapidos is None:
        return
    janela_controles_rapidos.geometry(
        f"+{evento.x_root - arrasto_controles_rapidos_x}"
        f"+{evento.y_root - arrasto_controles_rapidos_y}"
    )

def verificar_controles_rapidos():
    if janela_controles_rapidos is None or not janela_controles_rapidos.winfo_exists():
        return
    visivel = janela_controles_rapidos.winfo_ismapped()
    if visivel and dispositivo_conectado is None:
        ocultar_controles_rapidos()
    elif visivel and os.name == "nt":
        # A barra já está acessível sob o ponteiro. Não mude a ordem das
        # janelas durante um clique ou enquanto o usuário arrasta a barra.
        x, y = janela_controles_rapidos.winfo_pointerxy()
        sob_mouse = janela_controles_rapidos.winfo_containing(x, y)
        if sob_mouse is not None and sob_mouse.winfo_toplevel() == janela_controles_rapidos:
            janela.after(150, verificar_controles_rapidos)
            return
        celulares.manter_barra_acima(
            janela_controles_rapidos.winfo_id(),
            [processo_scrcpy, gravador, *espelhos_extras.values()],
        )
    janela.after(150 if visivel else 500, verificar_controles_rapidos)

def alternar_controles_rapidos():
    if (
        janela_controles_rapidos is not None
        and janela_controles_rapidos.winfo_exists()
        and janela_controles_rapidos.winfo_ismapped()
    ):
        ocultar_controles_rapidos()
    else:
        mostrar_controles_rapidos()

def adicionar_fechar_barra(pai):
    tk.Button(
        pai, text="×", command=ocultar_controles_rapidos,
        bg=COR_PERIGO, fg="white", activebackground=COR_PERIGO,
        activeforeground="white", font=("Segoe UI", 11, "bold"),
        relief="flat", bd=0, width=3, cursor="hand2",
    ).pack(side="right", padx=3, pady=3)


def mostrar_controles_rapidos():
    global janela_controles_rapidos
    if dispositivo_conectado is None:
        atualizar_status("Conecte o celular para abrir os controles rápidos.")
        return

    if janela_controles_rapidos is None or not janela_controles_rapidos.winfo_exists():
        janela_controles_rapidos = tk.Toplevel(janela)
        janela_controles_rapidos.overrideredirect(True)
        janela_controles_rapidos.attributes("-topmost", True)
        janela_controles_rapidos.configure(bg=COR_BARRA_RAPIDA)
        janela_controles_rapidos.resizable(False, False)

        global cabecalho_controles_rapidos
        global corpo_controles_rapidos
        global barra_recolhida_controles_rapidos
        cabecalho_controles_rapidos = tk.Frame(
            janela_controles_rapidos, bg=COR_BARRA_RAPIDA
        )
        cabecalho_controles_rapidos.pack(fill="x")
        alca = tk.Label(
            cabecalho_controles_rapidos, text="⠿",
            bg=COR_BARRA_RAPIDA, fg="#123b2a", font=("Segoe UI Symbol", 11),
            padx=8, pady=2, cursor="fleur",
        )
        alca.pack(side="left")
        adicionar_fechar_barra(cabecalho_controles_rapidos)
        alca.bind("<ButtonPress-1>", mover_controles_rapidos_iniciar)
        alca.bind("<B1-Motion>", mover_controles_rapidos)
        tk.Button(
            cabecalho_controles_rapidos, text="−",
            command=lambda: alternar_recolhimento_controles_rapidos(True),
            bg=COR_BOTAO_RAPIDO, fg="#ffffff",
            activebackground=COR_BOTAO_RAPIDO_HOVER,
            activeforeground="#ffffff", font=("Segoe UI", 11, "bold"),
            relief="flat", bd=0, width=3, cursor="hand2",
        ).pack(side="right")

        corpo_controles_rapidos = tk.Frame(
            janela_controles_rapidos, bg=COR_BARRA_RAPIDA
        )
        acoes = [
            ("◀", voltar),
            ("⌂", inicio),
            ("▣", recentes),
            ("🔉", diminuir_volume),
            ("🔊", aumentar_volume),
            ("☀−", diminuir_brilho),
            ("☀+", aumentar_brilho),
            ("🔒", bloquear),
        ]
        for indice, (icone, acao) in enumerate(acoes):
            tk.Button(
                corpo_controles_rapidos, text=icone, command=acao,
                bg=COR_BOTAO_RAPIDO, fg="#ffffff",
                activebackground=COR_BOTAO_RAPIDO_HOVER,
                activeforeground="#ffffff", font=("Segoe UI Emoji", 11),
                relief="flat", bd=0, width=3, height=1, padx=1, pady=3,
                cursor="hand2", takefocus=False,
            ).grid(row=indice // 5, column=indice % 5, padx=2, pady=2)

        botao_captura_rapida = tk.Button(
            corpo_controles_rapidos, text="📸", command=tirar_print_celular,
            bg=COR_BOTAO_RAPIDO, fg="#ffffff",
            activebackground=COR_BOTAO_RAPIDO_HOVER,
            activeforeground="#ffffff", font=("Segoe UI Emoji", 11),
            relief="flat", bd=0, width=3, height=1, padx=1, pady=3,
            cursor="hand2", takefocus=False,
        )
        botao_captura_rapida.grid(row=1, column=3, padx=2, pady=2)
        botoes_print_rapido.append(botao_captura_rapida)

        barra_recolhida_controles_rapidos = tk.Frame(
            janela_controles_rapidos, bg=COR_BARRA_RAPIDA
        )
        adicionar_fechar_barra(barra_recolhida_controles_rapidos)
        tk.Button(
            barra_recolhida_controles_rapidos, text="☰",
            command=lambda: alternar_recolhimento_controles_rapidos(False),
            bg=COR_BOTAO_RAPIDO, fg="#ffffff",
            activebackground=COR_BOTAO_RAPIDO_HOVER,
            activeforeground="#ffffff", font=("Segoe UI Symbol", 12),
            relief="flat", bd=0, width=3, height=1, cursor="hand2",
        ).pack(side="left", padx=3, pady=3)

        janela_controles_rapidos.geometry("+20+80")
        janela.after(150, verificar_controles_rapidos)

    if janela_controles_rapidos.winfo_ismapped() and corpo_controles_rapidos.winfo_ismapped():
        return
    alternar_recolhimento_controles_rapidos(False)
    janela_controles_rapidos.deiconify()
    janela_controles_rapidos.lift()
    botao_controles_rapidos.config(text="⚡  Desativar barra flutuante")

def ocultar_controles_rapidos():
    if janela_controles_rapidos is not None and janela_controles_rapidos.winfo_exists():
        janela_controles_rapidos.withdraw()
    botao_controles_rapidos.config(text="⚡  Ativar barra flutuante")

def capturar_print_celular(destino):
    caminho = None
    erro = None
    try:
        resultado = executar_adb(
            [adb, "-s", destino, "exec-out", "screencap", "-p"],
            capture_output=True,
            timeout=30,
        )
        if resultado.returncode != 0:
            detalhe = (resultado.stderr or resultado.stdout).decode(
                "utf-8", errors="replace"
            ).strip()
            erro = f"Erro ao tirar print do celular: {detalhe or 'ADB não respondeu.'}"
        elif not resultado.stdout.startswith(b"\x89PNG\r\n\x1a\n"):
            erro = "O celular não retornou uma imagem válida."
        else:
            pasta_capturas = os.path.join(
                os.path.expanduser("~"), "Pictures", "Capturas do celular"
            )
            os.makedirs(pasta_capturas, exist_ok=True)
            nome = f"print_{time.strftime('%Y%m%d_%H%M%S')}_{time.time_ns() % 1_000_000_000:09d}.png"
            caminho = os.path.join(pasta_capturas, nome)
            with open(caminho, "wb") as arquivo:
                arquivo.write(resultado.stdout)
    except subprocess.TimeoutExpired:
        erro = "Tempo esgotado ao capturar a tela. Verifique a conexão com o celular."
    except OSError as falha:
        erro = f"Não foi possível salvar o print do celular: {falha}"

    janela.after(0, lambda: concluir_print_celular(caminho, erro))

def concluir_print_celular(caminho, erro):
    estado = tk.NORMAL if dispositivo_conectado is not None else tk.DISABLED
    botao_print.config(state=estado)
    for botao in botoes_print_rapido:
        botao.config(state=estado)
    if erro:
        atualizar_status(erro)
        return

    try:
        os.startfile(caminho)
    except OSError as falha:
        atualizar_status(f"Print salvo em {caminho}, mas não consegui abrir: {falha}")
    else:
        atualizar_status(f"Print salvo e aberto no PC: {caminho}")

def tirar_print_celular():
    if dispositivo_conectado is None:
        atualizar_status("Conecte o celular antes de tirar um print.")
        return

    botao_print.config(state=tk.DISABLED)
    for botao in botoes_print_rapido:
        botao.config(state=tk.DISABLED)
    atualizar_status("Capturando a tela do celular...")
    threading.Thread(
        target=capturar_print_celular,
        args=(dispositivo_conectado,),
        daemon=True,
    ).start()

# CELULAR -> PC: o scrcpy já sincroniza o clipboard automaticamente
# nos dois sentidos (celular -> PC e PC -> celular), sem precisar de
# nenhum botão. Basta deixar a janela do scrcpy aberta.
#
# Uma tentativa anterior de ler o clipboard diretamente via ADB
# ("adb shell service call clipboard 2") foi removida: esse comando
# usa um número de transação interno que NÃO é padronizado entre
# versões/fabricantes do Android. Em alguns aparelhos ele acaba
# caindo em outra função do sistema (como setPrimaryClip em vez de
# getPrimaryClip), causando erros internos no serviço de clipboard
# do Android. Por isso não é seguro manter esse recurso.

# PAREAMENTO SEM CABO (APP NO CELULAR, QR CODE E CELULARES SALVOS)
#
# O app do celular registra o aparelho aqui (com QR code ou código) e depois
# pede para o PC conectar. A conexão em si usa a "Depuração sem fio" do
# Android 11+ (adb pair / adb connect), sem precisar do cabo USB.

PORTA_PADRAO = 8765
PORTA_SERVIDOR = None
CAMINHO_DISPOSITIVOS = os.path.join(
    PASTA_PROGRAMA,
    "dispositivos_salvos.json"
)

dispositivos_salvos = []
trava_dispositivos = threading.Lock()
pareamento_pin = {"valor": None, "expira": 0.0, "tentativas": 0}
pareamento_atual = {"servico": None, "senha": None}
estado_pareamento = {"fase": "", "mensagem": ""}
janela_registro = None
rotulo_registro = None
janela_pareamento = None
rotulo_pareamento = None
imagens_qr = {}
lista_dispositivos = None

def carregar_dispositivos():
    global dispositivos_salvos
    try:
        with open(CAMINHO_DISPOSITIVOS, "r", encoding="utf-8") as arquivo:
            dados = json.load(arquivo)
        dispositivos_salvos = dados if isinstance(dados, list) else []
    except Exception:
        dispositivos_salvos = []

def salvar_dispositivos():
    try:
        with trava_dispositivos:
            with open(CAMINHO_DISPOSITIVOS, "w", encoding="utf-8") as arquivo:
                json.dump(dispositivos_salvos, arquivo, ensure_ascii=False, indent=2)
    except Exception:
        pass

def ip_local_do_pc():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()

def criar_imagem_qr(texto, tamanho=250):
    if not QR_OK:
        return None
    qr = qrcode.QRCode(border=4)
    qr.add_data(texto)
    qr.make(fit=True)
    # Módulos inteiros e margem branca, sem interpolação nas bordas.
    qr.box_size = max(1, tamanho // (qr.modules_count + 2 * qr.border))
    imagem = qr.make_image().get_image().convert("RGB")
    return ImageTk.PhotoImage(imagem)

def atualizar_lista_dispositivos():
    if lista_dispositivos is None:
        return
    selecao = lista_dispositivos.curselection()
    lista_dispositivos.delete(0, tk.END)
    if dispositivos_salvos:
        aviso_lista_vazia.place_forget()
    else:
        aviso_lista_vazia.place(relx=0.5, rely=0.5, anchor="center")
    for d in dispositivos_salvos:
        nome = str(d.get("nome") or "").strip()
        modelo = str(d.get("modelo") or "").strip()
        if not nome or nome.casefold() == "celular" or nome.casefold().startswith("celular "):
            nome = modelo or nome or "Celular"
        partes_nome = nome.split()
        while len(partes_nome) > 1 and partes_nome[0].casefold() == partes_nome[1].casefold():
            partes_nome.pop(0)
        nome = " ".join(partes_nome)
        ip = str(d.get("ip") or "?").strip()
        estrela = "★  " if d.get("favorito") else ""
        rede = "   ·   Wi-Fi" if ip in portas_visiveis else ""
        lista_dispositivos.insert(tk.END, f"  {estrela}{nome}    ·    {ip}{rede}")
    favorito = next((i for i, d in enumerate(dispositivos_salvos) if d.get("favorito")), None)
    indice = selecao[0] if selecao and selecao[0] < len(dispositivos_salvos) else favorito
    if indice is not None:
        lista_dispositivos.selection_set(indice)
        lista_dispositivos.see(indice)
    atualizar_favorito()

def dispositivo_por_token(token):
    if not token:
        return None
    for d in dispositivos_salvos:
        if d.get("token") and secrets.compare_digest(d["token"], str(token)):
            return d
    return None

def achar_ou_criar_dispositivo(ip):
    for d in dispositivos_salvos:
        if d.get("ip") == ip:
            return d
    d = {"nome": f"Celular {ip}", "modelo": "", "ip": ip, "porta": None, "token": None}
    dispositivos_salvos.append(d)
    salvar_dispositivos()
    janela.after(0, atualizar_lista_dispositivos)
    return d

# --- Descoberta e conexão pela Depuração sem fio ---

def listar_servicos_mdns():
    try:
        r = executar_adb([adb, "mdns", "services"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return r.stdout.splitlines()

def descobrir_porta_conexao(ip):
    return celulares.portas_anunciadas(listar_servicos_mdns()).get(ip)


def parear_com_adb(endereco, codigo):
    try:
        r = executar_adb([adb, "pair", endereco, codigo], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as erro:
        return False, str(erro)
    saida = (r.stdout + r.stderr).strip()
    return "successfully paired" in saida.lower(), saida

def conectar_celular_salvo(disp, ip, porta=None):
    """Conecta a um celular já pareado. Devolve um dicionário para o app."""
    geracao = geracao_conexao
    disp["ip"] = ip
    if not porta:
        porta = descobrir_porta_conexao(ip) or disp.get("porta")
    if not porta:
        return {
            "ok": False, "precisa_parear": True,
            "mensagem": "Não achei a Depuração sem fio ligada. Ligue-a no celular "
                        "(ou faça o pareamento, se for a primeira vez)."
        }

    destino = f"{ip}:{porta}"
    if (dispositivo_conectado == destino and processo_scrcpy is not None
            and processo_scrcpy.poll() is None):
        return {"ok": True, "mensagem": "Já conectado."}

    if tentar_conectar_por_ip_uma_vez(destino, geracao):
        disp["porta"] = int(porta)
        salvar_dispositivos()
        janela.after(0, atualizar_lista_dispositivos)
        return {"ok": True, "mensagem": "Conectado! A tela do celular abriu no computador."}

    return {
        "ok": False, "precisa_parear": True,
        "mensagem": "Não consegui conectar. Confira se a Depuração sem fio está ligada "
                    "e, se for a primeira vez, faça o pareamento."
    }

def definir_fase(fase, mensagem):
    estado_pareamento["fase"] = fase
    estado_pareamento["mensagem"] = mensagem
    def _atualizar():
        if rotulo_pareamento is not None and rotulo_pareamento.winfo_exists():
            cor = COR_OK if fase == "ok" else (COR_PERIGO if fase == "erro" else COR_TEXTO)
            rotulo_pareamento.config(text=mensagem, fg=cor)
    janela.after(0, _atualizar)
    atualizar_status(mensagem)

def finalizar_pareamento(ip, disp=None):
    definir_fase("conectando", "Pareado! Procurando a porta de conexão...")
    porta = None
    for _ in range(10):
        porta = descobrir_porta_conexao(ip)
        if porta:
            break
        time.sleep(2)
    if not porta:
        definir_fase(
            "erro",
            "Pareou, mas não achei a porta de conexão. Deixe a tela "
            "'Depuração sem fio' aberta no celular e tente conectar de novo."
        )
        return False
    if disp is None:
        disp = achar_ou_criar_dispositivo(ip)
    res = conectar_celular_salvo(disp, ip, porta)
    definir_fase("ok" if res["ok"] else "erro", res["mensagem"])
    return res["ok"]

def esperar_pareamento_qr(servico, senha, cancelar, disp):
    limite = time.time() + 180
    definir_fase("aguardando", "Aguardando você escanear o QR no celular...")
    while time.time() < limite and not cancelar.is_set():
        for linha in listar_servicos_mdns():
            if servico in linha and "_adb-tls-pairing" in linha:
                m = re.search(r"(\d+\.\d+\.\d+\.\d+):(\d+)", linha)
                if m:
                    ip, porta = m.group(1), m.group(2)
                    definir_fase("pareando", "Celular encontrado. Pareando...")
                    ok, saida = parear_com_adb(f"{ip}:{porta}", senha)
                    if ok:
                        finalizar_pareamento(ip, disp)
                    else:
                        definir_fase("erro", f"Falha ao parear: {saida}")
                    return
        time.sleep(2)
    if not cancelar.is_set():
        definir_fase("erro", "Tempo esgotado. Abra o pareamento de novo e escaneie o QR.")

def parear_manual(endereco, codigo, disp):
    endereco = endereco.strip()
    codigo = codigo.strip()
    if ":" not in endereco or not codigo:
        definir_fase("erro", "Informe IP:porta do pareamento e o código de 6 dígitos.")
        return
    definir_fase("pareando", "Pareando com o código...")
    ok, saida = parear_com_adb(endereco, codigo)
    if ok:
        finalizar_pareamento(endereco.split(":")[0], disp)
    else:
        definir_fase("erro", f"Falha ao parear: {saida}")

def estilo_entrada(pai, **opcoes):
    return tk.Entry(
        pai, bg=COR_CARTAO, fg=COR_TEXTO, insertbackground=COR_TEXTO,
        relief="flat", font=FONTE_NORMAL, highlightthickness=1,
        highlightbackground=COR_BORDA, highlightcolor=COR_PRIMARIA, **opcoes
    )

# --- Janela 1: registrar o celular pelo app (QR / código) ---

def pin_valido(pin):
    if not pareamento_pin["valor"] or time.time() > pareamento_pin["expira"]:
        return False
    if secrets.compare_digest(pareamento_pin["valor"], pin):
        pareamento_pin["valor"] = None
        return True
    pareamento_pin["tentativas"] += 1
    if pareamento_pin["tentativas"] >= 5:
        pareamento_pin["valor"] = None
    return False

def ao_registrar(nome):
    if janela_registro is not None and janela_registro.winfo_exists():
        rotulo_registro.config(text=f"✔ {nome} registrado!", fg=COR_OK)
        janela_registro.after(1800, janela_registro.destroy)

def abrir_registro_app():
    global janela_registro, rotulo_registro
    if PORTA_SERVIDOR is None:
        iniciar_servidor()
        if PORTA_SERVIDOR is None:
            messagebox.showerror("Registro indisponível", "Não consegui iniciar o servidor. Feche outras cópias do programa e tente novamente.")
            return
    if janela_registro is not None and janela_registro.winfo_exists():
        janela_registro.lift()
        return

    pin = f"{secrets.randbelow(10**6):06d}"
    pareamento_pin.update({"valor": pin, "expira": time.time() + 600, "tentativas": 0})
    ip = ip_local_do_pc()
    carga = json.dumps({"app": "controle-celular", "host": ip, "porta": PORTA_SERVIDOR, "pin": pin}, separators=(",", ":"))

    win = tk.Toplevel(janela)
    janela_registro = win
    win.title("Registrar celular")
    win.configure(bg=COR_FUNDO)
    win.resizable(False, False)
    win.transient(janela)

    tk.Label(win, text="Registrar celular pelo app", bg=COR_FUNDO, fg=COR_TEXTO,
             font=("Segoe UI", 14, "bold")).pack(padx=28, pady=(18, 2))
    tk.Label(win, text="No app, toque em “Adicionar computador” e escaneie o QR code.",
             bg=COR_FUNDO, fg=COR_MUDO, font=FONTE_PEQUENA).pack()

    imagem = criar_imagem_qr(carga)
    if imagem is not None:
        imagens_qr["registro"] = imagem
        tk.Label(win, image=imagem, bg="#ffffff", bd=0).pack(pady=14)
    else:
        tk.Label(win, text="Para mostrar o QR code, instale no PC:\npip install qrcode[pil]",
                 bg=COR_FUNDO, fg=COR_PERIGO, font=FONTE_NORMAL).pack(pady=14)

    aviso = ("Ou digite no app:" if PORTA_SERVIDOR == PORTA_PADRAO else
             "Porta padrão ocupada. Use o QR desta janela.\nSe a porta mudar ao reiniciar, registre novamente.")
    tk.Label(win, text=aviso, bg=COR_FUNDO, fg=COR_MUDO,
             font=FONTE_PEQUENA).pack()
    endereco = ip if PORTA_SERVIDOR == PORTA_PADRAO else f"{ip}:{PORTA_SERVIDOR}"
    tk.Label(win, text=f"IP do PC   {endereco}", bg=COR_FUNDO, fg=COR_TEXTO,
             font=("Consolas", 12)).pack(pady=(4, 0))
    tk.Label(win, text=f"Código   {pin[:3]} {pin[3:]}", bg=COR_FUNDO, fg=COR_PRIMARIA,
             font=("Consolas", 22, "bold")).pack(pady=(0, 6))

    rotulo_registro = tk.Label(win, text="Aguardando o celular (código válido por 10 minutos)...",
                               bg=COR_FUNDO, fg=COR_MUDO, font=FONTE_PEQUENA)
    rotulo_registro.pack(pady=(0, 8))

    def fechar():
        pareamento_pin["valor"] = None
        win.destroy()

    Botao(win, "Fechar", fechar, estilo="fantasma").pack(pady=(0, 16))
    win.protocol("WM_DELETE_WINDOW", fechar)

# --- Janela 2: parear a Depuração sem fio (QR do Android ou código) ---

def abrir_pareamento_adb(disp=None):
    global janela_pareamento, rotulo_pareamento
    if janela_pareamento is not None and janela_pareamento.winfo_exists():
        janela_pareamento.lift()
        return

    servico = "ctrl-" + secrets.token_hex(3)
    senha = f"{secrets.randbelow(10**6):06d}"
    pareamento_atual.update({"servico": servico, "senha": senha})
    cancelar = threading.Event()

    win = tk.Toplevel(janela)
    janela_pareamento = win
    win.title("Parear depuração sem fio")
    win.configure(bg=COR_FUNDO)
    win.resizable(False, False)
    win.transient(janela)

    tk.Label(win, text="Parear depuração sem fio", bg=COR_FUNDO, fg=COR_TEXTO,
             font=("Segoe UI", 14, "bold")).pack(padx=28, pady=(18, 2))
    tk.Label(
        win, justify="left", bg=COR_FUNDO, fg=COR_MUDO, font=FONTE_PEQUENA,
        text=("Este QR é só para o Android. Para o app, use Registrar com QR Code.\n"
              "No celular: Configurações > Opções do desenvolvedor >\n"
              "Depuração sem fio > Parear dispositivo com código QR.\n"
              "Escaneie o QR abaixo (celular e PC no mesmo Wi-Fi).")
    ).pack(padx=28)

    imagem = criar_imagem_qr(f"WIFI:T:ADB;S:{servico};P:{senha};;")
    if imagem is not None:
        imagens_qr["pareamento"] = imagem
        tk.Label(win, image=imagem, bg="#ffffff", bd=0).pack(pady=14)
    else:
        tk.Label(win, text="Para mostrar o QR code, instale no PC:\npip install qrcode[pil]",
                 bg=COR_FUNDO, fg=COR_PERIGO, font=FONTE_NORMAL).pack(pady=14)

    rotulo_pareamento = tk.Label(win, text="Aguardando...", bg=COR_FUNDO, fg=COR_TEXTO,
                                 font=FONTE_NORMAL, wraplength=680, justify="center")
    rotulo_pareamento.pack(pady=(0, 10))

    # Alternativa sem QR: código de 6 dígitos mostrado pelo Android
    tk.Label(win, text="Sem QR? Use “Parear com código” no celular e digite aqui:",
             bg=COR_FUNDO, fg=COR_MUDO, font=FONTE_PEQUENA).pack()
    caixa = tk.Frame(win, bg=COR_FUNDO)
    caixa.pack(pady=6, padx=28, fill="x")
    caixa.columnconfigure(0, weight=2)
    caixa.columnconfigure(1, weight=1)
    campo_endereco = estilo_entrada(caixa)
    campo_endereco.grid(row=0, column=0, sticky="ew", padx=(0, 4), ipady=5)
    campo_codigo = estilo_entrada(caixa, width=8)
    campo_codigo.grid(row=0, column=1, sticky="ew", ipady=5)
    tk.Label(caixa, text="IP:porta do pareamento", bg=COR_FUNDO, fg=COR_MUDO,
             font=("Segoe UI", 8)).grid(row=1, column=0, sticky="w")
    tk.Label(caixa, text="Código", bg=COR_FUNDO, fg=COR_MUDO,
             font=("Segoe UI", 8)).grid(row=1, column=1, sticky="w")

    def parear_com_codigo():
        threading.Thread(
            target=parear_manual,
            args=(campo_endereco.get(), campo_codigo.get(), disp),
            daemon=True
        ).start()

    Botao(win, "Parear com código", parear_com_codigo).pack(padx=28, fill="x")

    def fechar():
        cancelar.set()
        win.destroy()

    Botao(win, "Fechar", fechar, estilo="fantasma").pack(pady=(8, 16))
    win.protocol("WM_DELETE_WINDOW", fechar)

    threading.Thread(
        target=esperar_pareamento_qr,
        args=(servico, senha, cancelar, disp),
        daemon=True
    ).start()

# --- Servidor que conversa com o app do celular ---

def salvar_celular_registrado(dados, ip):
    token = secrets.token_hex(16)
    nome = str(dados.get("nome") or "Celular")[:40]
    modelo = str(dados.get("modelo") or "")[:40]
    favorito = any(d.get("favorito") and d.get("nome") == nome and d.get("modelo") == modelo
                   for d in dispositivos_salvos)
    dispositivos_salvos[:] = [
        d for d in dispositivos_salvos
        if not (d.get("nome") == nome and d.get("modelo") == modelo)
    ]
    dispositivos_salvos.append(
        {"nome": nome, "modelo": modelo, "ip": ip, "porta": None, "token": token, "favorito": favorito}
    )
    salvar_dispositivos()
    janela.after(0, atualizar_lista_dispositivos)
    janela.after(0, lambda: ao_registrar(nome))
    atualizar_status(f"{nome} registrado pelo app.")
    return 200, {"ok": True, "token": token, "pc_nome": socket.gethostname()}

def registrar_celular(dados, ip):
    if not pin_valido(str(dados.get("pin", ""))):
        return 403, {"ok": False, "mensagem": "Código inválido ou expirado. Gere outro no PC."}
    return salvar_celular_registrado(dados, ip)

def celular_atual_conectado_por_wifi(ip):
    host_conectado = (dispositivo_conectado or "").partition(":")[0]
    return (
        ip == host_conectado
        and processo_scrcpy is not None
        and processo_scrcpy.poll() is None
    )

def registrar_celular_detectado(dados, ip):
    if not celular_atual_conectado_por_wifi(ip):
        return 403, {
            "ok": False,
            "mensagem": "Conecte este celular ao PC antes de adicioná-lo.",
        }
    return salvar_celular_registrado(dados, ip)

class ManipuladorApp(BaseHTTPRequestHandler):
    timeout = 60

    def log_message(self, *args):
        pass

    def _responder(self, codigo, dados):
        corpo = json.dumps(dados).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _servir_arquivo(self, url):
        consulta = parse_qs(url.query)
        disp = dispositivo_por_token((consulta.get("token") or [""])[0])
        if disp is None:
            self._responder(401, {"ok": False, "mensagem": "Celular não registrado."})
            return
        try:
            mid = int(url.path.rsplit("/", 1)[-1])
        except ValueError:
            self._responder(404, {"ok": False})
            return

        caminho, msg = msg_caminho_arquivo(chave_dispositivo(disp), mid)
        if caminho is None:
            self._responder(404, {"ok": False, "mensagem": "Arquivo não encontrado."})
            return

        tipo_mime = mimetypes.guess_type(caminho)[0] or "application/octet-stream"
        disposicao = "inline" if msg["tipo"] == "imagem" else "attachment"
        try:
            self.send_response(200)
            self.send_header("Content-Type", tipo_mime)
            self.send_header("Content-Length", str(os.path.getsize(caminho)))
            self.send_header(
                "Content-Disposition",
                f"{disposicao}; filename*=UTF-8''{quote(msg['nome'] or 'arquivo')}"
            )
            self.end_headers()
            with open(caminho, "rb") as arquivo:
                shutil.copyfileobj(arquivo, self.wfile)
        except (OSError, ConnectionError):
            pass  # o celular cancelou o download

    def _servir_miniatura(self, url):
        consulta = parse_qs(url.query)
        disp = dispositivo_por_token((consulta.get("token") or [""])[0])
        if disp is None:
            self._responder(401, {"ok": False, "mensagem": "Celular não registrado."})
            return
        try:
            mid = int(url.path.rsplit("/", 1)[-1])
        except ValueError:
            self._responder(404, {"ok": False})
            return

        caminho, msg = msg_caminho_arquivo(chave_dispositivo(disp), mid)
        if caminho is None or msg["tipo"] != "video":
            self._responder(404, {"ok": False, "mensagem": "Vídeo não encontrado."})
            return
        try:
            miniatura = gerar_miniatura_video(caminho)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as erro:
            self._responder(500, {"ok": False, "mensagem": f"Prévia do vídeo indisponível: {erro}"})
            return

        try:
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(miniatura)))
            self.send_header("Cache-Control", "private, max-age=3600")
            self.end_headers()
            self.wfile.write(miniatura)
        except (OSError, ConnectionError):
            pass

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/ping":
            self._responder(200, {"ok": True, "pc": socket.gethostname()})
        elif url.path == "/descobrir":
            self._responder(200, {
                "ok": True,
                "app": "controle-celular",
                "pc_nome": socket.gethostname(),
                "este_celular_conectado": celular_atual_conectado_por_wifi(
                    self.client_address[0]
                ),
            })
        elif url.path == "/controle/tela":
            controle_remoto_pc.servir_tela(self, url, dispositivo_por_token)
        elif url.path.startswith("/miniatura/"):
            self._servir_miniatura(url)
        elif url.path.startswith("/arquivo/"):
            self._servir_arquivo(url)
        else:
            self._responder(404, {"ok": False})

    def do_POST(self):
        try:
            tamanho = int(self.headers.get("Content-Length") or 0)
            limite = LIMITE_CORPO_ARQUIVO if self.path == "/mensagem/arquivo" else 65536
            if tamanho > limite:
                self.close_connection = True
                self._responder(413, {"ok": False, "mensagem": "Conteúdo grande demais."})
                return
            dados = json.loads(self.rfile.read(tamanho) or b"{}")
            if not isinstance(dados, dict):
                raise ValueError("corpo não é um objeto")
        except (ValueError, OSError):
            self._responder(400, {"ok": False, "mensagem": "Requisição inválida."})
            return

        ip = self.client_address[0]
        if self.path == "/registrar":
            codigo, resposta = registrar_celular(dados, ip)
            self._responder(codigo, resposta)
            return
        if self.path == "/registrar-detectado":
            codigo, resposta = registrar_celular_detectado(dados, ip)
            self._responder(codigo, resposta)
            return

        disp = dispositivo_por_token(dados.get("token"))
        if disp is None:
            self._responder(401, {"ok": False, "mensagem": "Celular não registrado. Registre de novo."})
            return

        if self.path == "/conectar":
            self._responder(200, conectar_celular_salvo(disp, ip, dados.get("porta")))
        elif self.path == "/parear-adb":
            janela.after(0, lambda: abrir_pareamento_adb(disp))
            self._responder(200, {"ok": True, "mensagem": "QR de pareamento aberto no PC."})
        elif self.path == "/estado":
            conectado = any(destino and destino.split(":")[0] == ip
                            for destino in [dispositivo_conectado, *espelhos_extras])
            self._responder(200, {
                "ok": True, "conectado": conectado,
                "fase": estado_pareamento["fase"],
                "mensagem": estado_pareamento["mensagem"],
            })
        elif self.path == "/mensagens":
            self._responder(*msg_listar(disp))
        elif self.path == "/mensagem/texto":
            self._responder(*msg_receber_texto(disp, dados))
        elif self.path == "/mensagem/arquivo":
            self._responder(*msg_receber_arquivo(disp, dados))
        elif self.path == "/mensagem/fixar":
            self._responder(*msg_fixar_do_celular(disp, dados))
        elif self.path == "/mensagem/apagar":
            self._responder(*msg_apagar_do_celular(disp, dados))
        elif controle_remoto_pc.processar_post(self, self.path, disp, ip, dados):
            return
        else:
            self._responder(404, {"ok": False})


class ServidorApp(ThreadingHTTPServer):
    # No Windows, SO_REUSEADDR pode entregar os pedidos à outra janela.
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def iniciar_servidor():
    global PORTA_SERVIDOR
    if PORTA_SERVIDOR is not None:
        return
    for porta in range(PORTA_PADRAO, PORTA_PADRAO + 5):
        try:
            servidor = ServidorApp(("0.0.0.0", porta), ManipuladorApp)
        except OSError as erro:
            ultimo_erro = erro
            continue
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        PORTA_SERVIDOR = servidor.server_port
        return
    atualizar_status(f"Servidor do app indisponível: {ultimo_erro}")

# ---------------------------------------------------------------------------
# MENSAGENS ENTRE O CELULAR E O PC (texto, links, imagens e arquivos)
# ---------------------------------------------------------------------------
# O histórico fica em mensagens.json. Os arquivos que chegam do celular são
# guardados na pasta fixa "Recebidos" (ao lado do programa) e os que o PC manda
# ficam em "Enviados" até o celular abrir a conversa e buscar. O celular
# consulta o PC a cada poucos segundos enquanto a conversa está aberta.

PASTA_RECEBIDOS = os.path.join(PASTA_PROGRAMA, "Recebidos")
PASTA_ENVIADOS = os.path.join(PASTA_PROGRAMA, "Enviados")
CAMINHO_MENSAGENS = os.path.join(PASTA_PROGRAMA, "mensagens.json")
LIMITE_MENSAGENS_SALVAS = 100
LIMITE_ARQUIVO = 45 * 1024 * 1024          # tamanho máximo de um arquivo
LIMITE_CORPO_ARQUIVO = 64 * 1024 * 1024    # o base64 ocupa ~4/3 do arquivo
EXT_IMAGEM = (".jpg", ".jpeg", ".jfif", ".png", ".gif", ".webp", ".bmp", ".heic")
EXT_VIDEO = (".mp4", ".m4v", ".mov", ".3gp", ".mkv", ".webm", ".avi")
EXT_PERIGOSAS = (
    ".exe", ".bat", ".cmd", ".com", ".msi", ".scr", ".ps1", ".vbs", ".vbe",
    ".js", ".jse", ".wsf", ".jar", ".lnk", ".reg", ".hta", ".apk",
)
PADRAO_LINK = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
NOMES_RESERVADOS = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10)),
}

CACHE_MINIATURAS_VIDEO = {}
TRAVA_CACHE_MINIATURAS_VIDEO = threading.Lock()

def gerar_miniatura_video(caminho):
    if imageio_ffmpeg is None:
        raise RuntimeError("A biblioteca de vídeo não está instalada. Abra Iniciar Programa PC.bat.")

    estado = os.stat(caminho)
    chave = (os.path.realpath(caminho), estado.st_mtime_ns, estado.st_size)
    with TRAVA_CACHE_MINIATURAS_VIDEO:
        if chave in CACHE_MINIATURAS_VIDEO:
            return CACHE_MINIATURAS_VIDEO[chave]

        comando = [
            imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error",
            "-ss", "0.1", "-i", caminho, "-frames:v", "1",
            "-vf", "scale=320:-2", "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1",
        ]
        try:
            resultado = subprocess.run(
                comando, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired as erro:
            raise RuntimeError("A extração do primeiro quadro demorou demais.") from erro

        if resultado.returncode != 0 or not resultado.stdout:
            detalhe = resultado.stderr.decode("utf-8", "replace").strip()
            raise RuntimeError(detalhe or "Não foi possível ler o vídeo.")

        if len(CACHE_MINIATURAS_VIDEO) >= 64:
            CACHE_MINIATURAS_VIDEO.clear()
        CACHE_MINIATURAS_VIDEO[chave] = resultado.stdout
        return resultado.stdout

mensagens = []
trava_mensagens = threading.RLock()
nao_lidas = 0
botao_mensagens = None
jm = None  # estado da janela de mensagens (None enquanto fechada)

def carregar_mensagens():
    global mensagens
    try:
        with open(CAMINHO_MENSAGENS, "r", encoding="utf-8") as arquivo:
            dados = json.load(arquivo)
        mensagens = [
            m for m in dados if isinstance(m, dict) and isinstance(m.get("id"), int)
        ] if isinstance(dados, list) else []
        corrigidas = len(mensagens) > LIMITE_MENSAGENS_SALVAS
        mensagens = mensagens[-LIMITE_MENSAGENS_SALVAS:]
        for mensagem in mensagens:
            nome = mensagem.get("nome") or mensagem.get("arquivo") or ""
            extensao = os.path.splitext(str(nome))[1].lower()
            if mensagem.get("tipo") == "arquivo" and extensao in EXT_IMAGEM:
                mensagem["tipo"] = "imagem"
                corrigidas = True
            elif mensagem.get("tipo") == "arquivo" and extensao in EXT_VIDEO:
                mensagem["tipo"] = "video"
                corrigidas = True
        if corrigidas:
            salvar_mensagens()
    except Exception:
        mensagens = []

def salvar_mensagens():
    try:
        with trava_mensagens:
            temporario = CAMINHO_MENSAGENS + ".tmp"
            with open(temporario, "w", encoding="utf-8") as arquivo:
                json.dump(mensagens, arquivo, ensure_ascii=False, indent=1)
            os.replace(temporario, CAMINHO_MENSAGENS)
    except Exception:
        pass

def chave_dispositivo(disp):
    return f"{disp.get('nome', 'Celular')}|{disp.get('modelo', '')}"

def nome_do_dispositivo(chave):
    return str(chave).split("|")[0]

def nome_seguro(nome):
    nome = os.path.basename(str(nome or "").replace("\\", "/")).strip()
    nome = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", nome).strip(" .")
    if not nome:
        nome = "arquivo"
    base, extensao = os.path.splitext(nome)
    if len(nome) > 120:
        nome = base[:100] + extensao[:15]
        base = os.path.splitext(nome)[0]
    if base.upper() in NOMES_RESERVADOS:
        nome = "_" + nome
    return nome

def guardar_arquivo(pasta, nome, origem=None, conteudo=None):
    # Grava sem sobrescrever nada: se já existe, vira "nome (2).ext".
    os.makedirs(pasta, exist_ok=True)
    base, extensao = os.path.splitext(nome)
    atual = nome
    tentativa = 1
    while True:
        try:
            with open(os.path.join(pasta, atual), "xb") as destino:
                if origem is not None:
                    with open(origem, "rb") as fonte:
                        shutil.copyfileobj(fonte, destino)
                else:
                    destino.write(conteudo)
            return atual
        except FileExistsError:
            tentativa += 1
            atual = f"{base} ({tentativa}){extensao}"

def tipo_do_texto(texto):
    return "link" if PADRAO_LINK.fullmatch(texto.strip()) else "texto"

def tipo_do_arquivo(nome, mime=""):
    extensao = os.path.splitext(str(nome))[1].lower()
    mime = str(mime or "").lower()
    if extensao in EXT_IMAGEM or mime.startswith("image/"):
        return "imagem"
    if extensao in EXT_VIDEO or mime.startswith("video/"):
        return "video"
    return "arquivo"

def adicionar_mensagem(chave, de, tipo, texto="", arquivo=None, pasta=None, tamanho=0):
    with trava_mensagens:
        mensagem = {
            "id": max((m["id"] for m in mensagens), default=0) + 1,
            "disp": chave, "de": de, "tipo": tipo, "texto": texto,
            "arquivo": arquivo, "pasta": pasta, "nome": arquivo,
            "tamanho": tamanho, "hora": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "fixada": False,
        }
        mensagens.append(mensagem)
        if len(mensagens) > LIMITE_MENSAGENS_SALVAS:
            del mensagens[:-LIMITE_MENSAGENS_SALVAS]
        salvar_mensagens()
    return mensagem

def mensagem_publica(m):
    publica = {k: m.get(k) for k in ("id", "de", "tipo", "texto", "nome", "tamanho", "hora", "fixada")}
    publica["tem_arquivo"] = bool(m.get("arquivo"))
    return publica

def _achar_mensagem(chave, mid):
    for m in mensagens:
        if m["id"] == mid and m["disp"] == chave:
            return m
    return None

def _inteiro(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None

def msg_caminho_arquivo(chave, mid):
    with trava_mensagens:
        m = _achar_mensagem(chave, mid)
        m = dict(m) if m else None
    if not m or not m.get("arquivo"):
        return None, None
    pasta = os.path.realpath(PASTA_RECEBIDOS if m.get("pasta") == "Recebidos" else PASTA_ENVIADOS)
    caminho = os.path.realpath(os.path.join(pasta, m["arquivo"]))
    try:
        if os.path.commonpath([caminho, pasta]) != pasta:
            return None, None
    except ValueError:
        return None, None
    if not os.path.isfile(caminho):
        return None, None
    return caminho, m

# --- Respostas para o celular ---

def msg_listar(disp):
    chave = chave_dispositivo(disp)
    with trava_mensagens:
        lista = [mensagem_publica(m) for m in mensagens if m["disp"] == chave][-300:]
    return 200, {"ok": True, "mensagens": lista}

def msg_receber_texto(disp, dados):
    texto = str(dados.get("texto") or "").strip()[:20000]
    if not texto:
        return 400, {"ok": False, "mensagem": "Mensagem vazia."}
    mensagem = adicionar_mensagem(chave_dispositivo(disp), "celular", tipo_do_texto(texto), texto=texto)
    avisar_mensagem_nova(mensagem)
    return 200, {"ok": True, "id": mensagem["id"]}

def msg_receber_arquivo(disp, dados):
    try:
        conteudo = base64.b64decode(str(dados.get("base64") or ""), validate=True)
    except ValueError:
        return 400, {"ok": False, "mensagem": "Arquivo corrompido no envio."}
    if not conteudo:
        return 400, {"ok": False, "mensagem": "Arquivo vazio."}
    if len(conteudo) > LIMITE_ARQUIVO:
        return 413, {"ok": False, "mensagem": "Arquivo grande demais."}

    try:
        salvo = guardar_arquivo(PASTA_RECEBIDOS, nome_seguro(dados.get("nome")), conteudo=conteudo)
    except OSError as erro:
        return 500, {"ok": False, "mensagem": f"O PC não conseguiu salvar o arquivo: {erro}"}

    mensagem = adicionar_mensagem(
        chave_dispositivo(disp), "celular", tipo_do_arquivo(salvo, dados.get("mime")),
        arquivo=salvo, pasta="Recebidos", tamanho=len(conteudo)
    )
    avisar_mensagem_nova(mensagem)
    return 200, {"ok": True, "id": mensagem["id"], "nome": salvo}

def msg_fixar_do_celular(disp, dados):
    mid = _inteiro(dados.get("id"))
    with trava_mensagens:
        m = _achar_mensagem(chave_dispositivo(disp), mid)
        if m is None:
            return 404, {"ok": False, "mensagem": "Mensagem não encontrada."}
        m["fixada"] = bool(dados.get("fixada"))
        salvar_mensagens()
    janela.after(0, atualizar_janela_mensagens)
    return 200, {"ok": True}

def msg_apagar_do_celular(disp, dados):
    mid = _inteiro(dados.get("id"))
    with trava_mensagens:
        m = _achar_mensagem(chave_dispositivo(disp), mid)
        if m is None:
            return 404, {"ok": False, "mensagem": "Mensagem não encontrada."}
        mensagens.remove(m)  # o arquivo continua na pasta
        salvar_mensagens()
    janela.after(0, atualizar_janela_mensagens)
    return 200, {"ok": True}

# --- Avisos no PC quando chega mensagem ---

def tocar_aviso():
    try:
        import winsound
        winsound.MessageBeep(winsound.MB_ICONASTERISK)
    except Exception:
        try:
            janela.bell()
        except tk.TclError:
            pass

def atualizar_botao_mensagens():
    if botao_mensagens is not None:
        botao_mensagens.config(
            text=f"💬  Mensagens ({nao_lidas} nova{'s' if nao_lidas != 1 else ''})"
            if nao_lidas else "💬  Mensagens"
        )

def avisar_mensagem_nova(mensagem):
    try:
        janela.after(0, lambda: ao_chegar_mensagem(mensagem))
    except (tk.TclError, RuntimeError):
        pass

def ao_chegar_mensagem(mensagem):
    global nao_lidas
    previa = (
        f"🎬 {mensagem['nome']}" if mensagem["tipo"] == "video"
        else f"📎 {mensagem['nome']}" if mensagem["tipo"] in ("imagem", "arquivo")
        else mensagem["texto"].replace("\n", " ")[:60]
    )
    atualizar_status(f"💬 {nome_do_dispositivo(mensagem['disp'])}: {previa}")
    aberta = (
        jm is not None and jm["janela"].winfo_exists()
        and jm["chave"] == mensagem["disp"]
    )
    if aberta:
        desenhar_mensagens()
        if jm["janela"].focus_displayof() is None:
            tocar_aviso()
    else:
        nao_lidas += 1
        atualizar_botao_mensagens()
        tocar_aviso()

# --- Envio feito pelo PC ---

def msg_enviar_texto_do_pc(chave, texto):
    texto = texto.strip()[:20000]
    if not texto:
        return None
    return adicionar_mensagem(chave, "pc", tipo_do_texto(texto), texto=texto)

def msg_enviar_arquivos_do_pc(chave, caminhos, avisar):
    enviados = 0
    for origem in caminhos:
        nome = os.path.basename(origem)
        try:
            tamanho = os.path.getsize(origem)
            if tamanho > LIMITE_ARQUIVO:
                avisar(f"“{nome}” passa de {LIMITE_ARQUIVO // (1024 * 1024)} MB e não foi enviado.")
                continue
            if tamanho == 0:
                avisar(f"“{nome}” está vazio e não foi enviado.")
                continue
            salvo = guardar_arquivo(PASTA_ENVIADOS, nome_seguro(nome), origem=origem)
            adicionar_mensagem(
                chave, "pc", tipo_do_arquivo(salvo), arquivo=salvo,
                pasta="Enviados", tamanho=tamanho
            )
            enviados += 1
        except OSError as erro:
            avisar(f"Não consegui enviar “{nome}”: {erro}")
    return enviados

def preparar_estilo_ttk():
    estilo = ttk.Style(janela)
    estilo.theme_use("clam")
    estilo.configure(
        "Celular.Vertical.TScrollbar", background=COR_BOTAO, troughcolor=COR_CARTAO,
        bordercolor=COR_CARTAO, arrowcolor=COR_MUDO, lightcolor=COR_BOTAO,
        darkcolor=COR_BOTAO
    )
    estilo.map("Celular.Vertical.TScrollbar", background=[("active", COR_BOTAO_HOVER)])

# ---------------------------------------------------------------------------
# JANELA DE MENSAGENS NO PC
# ---------------------------------------------------------------------------

def abrir_no_sistema(caminho):
    try:
        if os.name == "nt":
            os.startfile(caminho)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", caminho])
        else:
            subprocess.Popen(["xdg-open", caminho])
    except OSError as erro:
        atualizar_status(f"Não consegui abrir: {erro}")

def mostrar_na_pasta(caminho):
    try:
        if os.name == "nt":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(caminho)])
        else:
            abrir_no_sistema(os.path.dirname(caminho))
    except OSError as erro:
        atualizar_status(f"Não consegui abrir a pasta: {erro}")

def abrir_pasta_recebidos():
    os.makedirs(PASTA_RECEBIDOS, exist_ok=True)
    abrir_no_sistema(PASTA_RECEBIDOS)

def abrir_arquivo_da_mensagem(m):
    caminho, _ = msg_caminho_arquivo(m["disp"], m["id"])
    if caminho is None:
        atualizar_status("O arquivo não está mais na pasta.")
        return
    if os.path.splitext(caminho)[1].lower() in EXT_PERIGOSAS:
        if not messagebox.askyesno(
            "Arquivo executável",
            "Esse tipo de arquivo pode rodar programas no seu PC.\n\n"
            "Só abra se você confia em quem enviou. Abrir mesmo assim?",
            default="no", parent=jm["janela"] if jm else None
        ):
            return
    abrir_no_sistema(caminho)

def formatar_hora_mensagem(iso):
    try:
        quando = time.strptime(iso, "%Y-%m-%dT%H:%M:%S")
    except (TypeError, ValueError):
        return ""
    hoje = time.localtime()
    if (quando.tm_year, quando.tm_yday) == (hoje.tm_year, hoje.tm_yday):
        return time.strftime("%H:%M", quando)
    return time.strftime("%d/%m %H:%M", quando)

def dispositivos_com_token():
    return [d for d in dispositivos_salvos if d.get("token")]

def miniatura_imagem(caminho):
    cache = jm["cache_fotos"]
    if caminho in cache:
        return cache[caminho]
    foto = None
    if PIL_OK:
        try:
            with PILImage.open(caminho) as imagem:
                imagem = PILImageOps.exif_transpose(imagem)
                imagem.thumbnail((280, 280))
                foto = PILImageTk.PhotoImage(imagem.copy())
        except Exception:
            foto = None
    cache[caminho] = foto
    return foto

def miniatura_video(caminho):
    estado = jm
    chave = os.path.realpath(caminho)
    cache = estado["cache_videos"]
    pendentes = estado["videos_pendentes"]
    if chave in cache or chave in pendentes:
        return cache.get(chave)
    if not PIL_OK or imageio_ffmpeg is None:
        cache[chave] = None
        atualizar_status(
            "Prévia de vídeo indisponível. Feche e abra Iniciar Programa PC.bat para instalar os componentes."
        )
        return None

    pendentes.add(chave)

    def gerar():
        imagem = None
        erro = None
        try:
            with PILImage.open(io.BytesIO(gerar_miniatura_video(caminho))) as quadro:
                imagem = PILImageOps.exif_transpose(quadro).convert("RGBA")
            imagem.thumbnail((320, 180))
            largura, altura = imagem.size
            raio = max(18, min(30, min(largura, altura) // 5))
            centro_x, centro_y = largura // 2, altura // 2
            desenho = PILImageDraw.Draw(imagem, "RGBA")
            desenho.ellipse(
                (centro_x - raio, centro_y - raio, centro_x + raio, centro_y + raio),
                fill=(0, 0, 0, 165),
            )
            desenho.polygon(
                [
                    (centro_x - 6, centro_y - 11),
                    (centro_x - 6, centro_y + 11),
                    (centro_x + 12, centro_y),
                ],
                fill=(255, 255, 255, 255),
            )
        except (OSError, RuntimeError, ValueError) as excecao:
            erro = str(excecao)

        def concluir():
            pendentes.discard(chave)
            if jm is not estado or not estado["janela"].winfo_exists():
                return
            if erro:
                cache[chave] = None
                atualizar_status(f"Não consegui criar a prévia de {os.path.basename(caminho)}: {erro}")
                return
            cache[chave] = PILImageTk.PhotoImage(imagem)
            atualizar_janela_mensagens()

        try:
            janela.after(0, concluir)
        except tk.TclError:
            pendentes.discard(chave)

    threading.Thread(target=gerar, daemon=True).start()
    return None

def _tag_dinamica():
    jm["contador_tags"] += 1
    nome = f"d{jm['contador_tags']}"
    jm["tags_dinamicas"].append(nome)
    return nome

def _ligar_clique(texto, tag, funcao):
    texto.tag_bind(tag, "<Button-1>", lambda _e: funcao())
    texto.tag_bind(tag, "<Enter>", lambda _e: texto.config(cursor="hand2"))
    texto.tag_bind(tag, "<Leave>", lambda _e: texto.config(cursor="arrow"))

def inserir_texto_com_links(texto, conteudo):
    posicao = 0
    for achado in PADRAO_LINK.finditer(conteudo):
        url = achado.group(0).rstrip(".,;:!?)")
        texto.insert("end", conteudo[posicao:achado.start()])
        tag = _tag_dinamica()
        texto.insert("end", url, ("link", tag))
        _ligar_clique(texto, tag, lambda u=url: webbrowser.open(u))
        posicao = achado.start() + len(url)
    texto.insert("end", conteudo[posicao:])

def inserir_mensagem(texto, m):
    inicio = texto.index("end-1c")
    do_pc = m["de"] == "pc"
    quem = "Você (PC)" if do_pc else nome_do_dispositivo(m["disp"])
    texto.insert("end", f"{quem}  ·  {formatar_hora_mensagem(m['hora'])}", "cab_pc" if do_pc else "cab_cel")
    if m["fixada"]:
        texto.insert("end", "   📌", "pino")
    texto.insert("end", "\n")

    if m["tipo"] in ("texto", "link"):
        inserir_texto_com_links(texto, m["texto"])
    else:
        caminho, _ = msg_caminho_arquivo(m["disp"], m["id"])
        tag = _tag_dinamica()
        if m["tipo"] == "imagem" and caminho:
            foto = miniatura_imagem(caminho)
            if foto is not None:
                texto.image_create("end", image=foto, padx=2, pady=4)
                texto.tag_add(tag, "end-2c", "end-1c")
                texto.insert("end", "\n")
        elif m["tipo"] == "video" and caminho:
            foto = miniatura_video(caminho)
            if foto is not None:
                texto.image_create("end", image=foto, padx=2, pady=4)
                texto.tag_add(tag, "end-2c", "end-1c")
                _ligar_clique(texto, tag, lambda mm=dict(m): abrir_arquivo_da_mensagem(mm))
                texto.insert("end", "\n")
        icone = "🖼" if m["tipo"] == "imagem" else "🎬" if m["tipo"] == "video" else "📎"
        detalhe = f"  ({formatar_tamanho(m.get('tamanho'))})" if m.get("tamanho") else ""
        if caminho is None:
            texto.insert("end", f"{icone} {m['nome']}{detalhe} — arquivo não encontrado na pasta")
        else:
            texto.insert("end", f"{icone} {m['nome']}{detalhe}", ("arquivo", tag))
            _ligar_clique(texto, tag, lambda mm=dict(m): abrir_arquivo_da_mensagem(mm))
    texto.insert("end", "\n\n")
    texto.tag_add(f"m{m['id']}", inicio, texto.index("end-1c"))

def desenhar_mensagens():
    if jm is None or not jm["janela"].winfo_exists():
        return
    texto = jm["texto"]
    posicao = texto.yview()
    no_fim = posicao[1] >= 0.999
    for tag in jm["tags_dinamicas"]:
        texto.tag_delete(tag)
    jm["tags_dinamicas"] = []

    texto.config(state="normal")
    texto.delete("1.0", "end")
    chave = jm["chave"]
    if not chave:
        texto.insert("end", "Nenhum celular registrado ainda.\n\nUse “Registrar celular (app / QR)” "
                            "na janela principal e depois volte aqui.", "vazio")
    else:
        with trava_mensagens:
            lista = [dict(m) for m in mensagens if m["disp"] == chave]
        if jm["so_fixadas"].get():
            lista = [m for m in lista if m["fixada"]]
        if not lista:
            texto.insert("end", "Nenhuma mensagem fixada ainda." if jm["so_fixadas"].get()
                         else "Nenhuma mensagem ainda. Escreva abaixo ou envie um arquivo.", "vazio")
        for m in lista:
            inserir_mensagem(texto, m)
    texto.config(state="disabled")
    if no_fim:
        texto.see("end")
    else:
        texto.yview_moveto(posicao[0])

def atualizar_janela_mensagens():
    if jm is not None and jm["janela"].winfo_exists():
        desenhar_mensagens()

def _mensagem_local(mid):
    with trava_mensagens:
        for m in mensagens:
            if m["id"] == mid and m["disp"] == jm["chave"]:
                return dict(m)
    return None

def alternar_fixada(mid):
    with trava_mensagens:
        for m in mensagens:
            if m["id"] == mid and m["disp"] == jm["chave"]:
                m["fixada"] = not m["fixada"]
        salvar_mensagens()
    desenhar_mensagens()

def apagar_mensagem(mid):
    if not messagebox.askyesno(
        "Apagar mensagem",
        "Apagar esta mensagem da conversa?\n\nSe tiver arquivo, ele continua na pasta.",
        parent=jm["janela"]
    ):
        return
    with trava_mensagens:
        mensagens[:] = [m for m in mensagens if not (m["id"] == mid and m["disp"] == jm["chave"])]
        salvar_mensagens()
    desenhar_mensagens()

def menu_da_mensagem(evento):
    texto = jm["texto"]
    marcas = texto.tag_names(f"@{evento.x},{evento.y}")
    mid = next((int(t[1:]) for t in marcas if re.fullmatch(r"m\d+", t)), None)
    m = _mensagem_local(mid) if mid is not None else None
    if m is None:
        return
    menu = tk.Menu(
        texto, tearoff=0, bg=COR_CARTAO, fg=COR_TEXTO, activebackground=COR_PRIMARIA,
        activeforeground="#ffffff", bd=0, relief="flat", font=FONTE_NORMAL
    )
    menu.add_command(
        label="📌  Desafixar" if m["fixada"] else "📌  Fixar",
        command=lambda: alternar_fixada(mid)
    )
    if m["tipo"] in ("texto", "link"):
        def copiar():
            texto.clipboard_clear()
            texto.clipboard_append(m["texto"])
        menu.add_command(label="📋  Copiar texto", command=copiar)
    else:
        caminho, _ = msg_caminho_arquivo(m["disp"], m["id"])
        if caminho:
            menu.add_command(label="📂  Abrir arquivo", command=lambda: abrir_arquivo_da_mensagem(m))
            menu.add_command(label="📁  Mostrar na pasta", command=lambda: mostrar_na_pasta(caminho))
    menu.add_separator()
    menu.add_command(label="🗑  Apagar mensagem", command=lambda: apagar_mensagem(mid))
    try:
        menu.tk_popup(evento.x_root, evento.y_root)
    finally:
        menu.grab_release()

def definir_aviso_mensagens(texto, cor=None):
    if jm is not None and jm["janela"].winfo_exists():
        jm["aviso"].config(text=texto, fg=cor or COR_MUDO)

def enviar_texto_do_pc(_evento=None):
    if not jm["chave"]:
        definir_aviso_mensagens("Registre um celular primeiro.", COR_PERIGO)
        return "break"
    conteudo = jm["entrada"].get()
    if msg_enviar_texto_do_pc(jm["chave"], conteudo) is not None:
        jm["entrada"].delete(0, "end")
        definir_aviso_mensagens("")
        desenhar_mensagens()
        jm["texto"].see("end")
    return "break"

def escolher_e_enviar_arquivos(tipo):
    if not jm["chave"]:
        definir_aviso_mensagens("Registre um celular primeiro.", COR_PERIGO)
        return
    tipos = [("Todos os arquivos", "*.*")]
    if tipo == "imagem":
        tipos.insert(0, ("Imagens", "*.jpg *.jpeg *.png *.gif *.webp *.bmp *.heic"))
        titulo = "Escolher imagens"
    elif tipo == "video":
        tipos.insert(0, ("Vídeos", " ".join(f"*{ext}" for ext in EXT_VIDEO)))
        titulo = "Escolher vídeos"
    else:
        titulo = "Escolher arquivos"
    caminhos = filedialog.askopenfilenames(
        parent=jm["janela"], title=titulo, filetypes=tipos
    )
    if not caminhos:
        return
    chave = jm["chave"]
    definir_aviso_mensagens(f"Enviando {len(caminhos)} arquivo(s)...")

    def avisar(texto):
        janela.after(0, lambda: definir_aviso_mensagens(texto, COR_PERIGO))

    def tarefa():
        enviados = msg_enviar_arquivos_do_pc(chave, list(caminhos), avisar)
        def concluir():
            if enviados:
                definir_aviso_mensagens(f"{enviados} arquivo(s) enviado(s). O celular recebe ao abrir a conversa.")
            desenhar_mensagens()
            if jm is not None and jm["janela"].winfo_exists():
                jm["texto"].see("end")
        janela.after(0, concluir)

    threading.Thread(target=tarefa, daemon=True).start()

def _mapa_conversas():
    mapa = {}
    for disp in dispositivos_com_token():
        rotulo = f"📱 {disp.get('nome', 'Celular')}"
        while rotulo in mapa:
            rotulo += " ·"
        mapa[rotulo] = chave_dispositivo(disp)
    return mapa

def trocar_conversa(rotulo):
    jm["chave"] = jm["mapa"].get(rotulo)
    jm["var_conversa"].set(rotulo)
    desenhar_mensagens()
    jm["texto"].see("end")

def atualizar_conversas(chave_preferida=None):
    jm["mapa"] = _mapa_conversas()
    menu = jm["opcoes"]["menu"]
    menu.delete(0, "end")
    if not jm["mapa"]:
        jm["var_conversa"].set("Nenhum celular registrado")
        jm["chave"] = None
        return
    for rotulo in jm["mapa"]:
        menu.add_command(label=rotulo, command=lambda r=rotulo: trocar_conversa(r))
    escolhida = next((r for r, c in jm["mapa"].items() if c == (chave_preferida or jm["chave"])), None)
    jm["chave"] = jm["mapa"].get(escolhida) if escolhida else None
    if escolhida is None:
        escolhida = list(jm["mapa"])[-1]
        jm["chave"] = jm["mapa"][escolhida]
    jm["var_conversa"].set(escolhida)

def fechar_janela_mensagens():
    global jm
    if jm is not None:
        try:
            jm["janela"].destroy()
        except tk.TclError:
            pass
    jm = None

def abrir_mensagens(chave_preferida=None):
    global jm, nao_lidas
    nao_lidas = 0
    atualizar_botao_mensagens()

    if jm is not None and jm["janela"].winfo_exists():
        atualizar_conversas(chave_preferida)
        jm["janela"].deiconify()
        jm["janela"].lift()
        desenhar_mensagens()
        jm["entrada"].focus_set()
        return

    preparar_estilo_ttk()
    janela_chat = tk.Toplevel(janela)
    janela_chat.title("Mensagens")
    janela_chat.configure(bg=COR_FUNDO)
    janela_chat.minsize(560, 480)
    largura = 760
    altura = min(700, janela_chat.winfo_screenheight() - 90)
    janela_chat.geometry(
        f"{largura}x{altura}+{max(0, janela.winfo_rootx() + 40)}+{max(0, janela.winfo_rooty() + 20)}"
    )

    jm = {
        "janela": janela_chat, "chave": None, "mapa": {}, "cache_fotos": {},
        "cache_videos": {}, "videos_pendentes": set(),
        "contador_tags": 0, "tags_dinamicas": [],
        "var_conversa": tk.StringVar(), "so_fixadas": tk.BooleanVar(value=False),
    }
    janela_chat.protocol("WM_DELETE_WINDOW", fechar_janela_mensagens)

    # Rodapé primeiro, para nunca ser cortado quando a janela é pequena
    rodape = tk.Frame(janela_chat, bg=COR_FUNDO)
    rodape.pack(side="bottom", fill="x", padx=14, pady=(0, 14))
    jm["aviso"] = tk.Label(rodape, text="", anchor="w", bg=COR_FUNDO, fg=COR_MUDO, font=FONTE_PEQUENA)
    jm["aviso"].pack(side="bottom", fill="x", pady=(6, 0))

    linha_envio = tk.Frame(rodape, bg=COR_FUNDO)
    linha_envio.pack(side="top", fill="x")
    jm["entrada"] = tk.Entry(
        linha_envio, bg=COR_CARTAO, fg=COR_TEXTO, insertbackground=COR_TEXTO, relief="flat",
        font=("Segoe UI", 11), highlightthickness=1, highlightbackground=COR_BORDA,
        highlightcolor=COR_PRIMARIA
    )
    jm["entrada"].pack(side="left", fill="x", expand=True, ipady=9)
    jm["entrada"].bind("<Return>", enviar_texto_do_pc)
    Botao(linha_envio, "Enviar  ➤", enviar_texto_do_pc, estilo="primario").pack(side="left", padx=(8, 0))

    linha_anexos = tk.Frame(rodape, bg=COR_FUNDO)
    linha_anexos.pack(side="top", fill="x", pady=(8, 0))
    for rotulo, comando in (
        ("🖼  Imagem", lambda: escolher_e_enviar_arquivos("imagem")),
        ("🎬  Vídeo", lambda: escolher_e_enviar_arquivos("video")),
        ("📎  Arquivo", lambda: escolher_e_enviar_arquivos("arquivo")),
        ("📁  Pasta Recebidos", abrir_pasta_recebidos),
    ):
        botao = tk.Button(
            linha_anexos, text=rotulo, command=comando, bg=COR_BOTAO, fg=COR_TEXTO,
            activebackground=COR_BOTAO_ATIVO, activeforeground=COR_TEXTO, relief="flat",
            bd=0, highlightthickness=0, padx=12, pady=6, font=FONTE_NORMAL, cursor="hand2"
        )
        botao.pack(side="left", padx=(0, 6))
        botao.bind("<Enter>", lambda _e, b=botao: b.config(bg=COR_BOTAO_HOVER))
        botao.bind("<Leave>", lambda _e, b=botao: b.config(bg=COR_BOTAO))

    # Barra de cima: conversa + filtro de fixadas
    topo = tk.Frame(janela_chat, bg=COR_FUNDO)
    topo.pack(side="top", fill="x", padx=14, pady=(14, 8))
    tk.Label(topo, text="💬  Conversa com", bg=COR_FUNDO, fg=COR_MUDO, font=FONTE_NORMAL).pack(side="left")
    jm["opcoes"] = tk.OptionMenu(topo, jm["var_conversa"], "")
    jm["opcoes"].config(
        bg=COR_BOTAO, fg=COR_TEXTO, activebackground=COR_BOTAO_HOVER, activeforeground=COR_TEXTO,
        relief="flat", bd=0, highlightthickness=0, font=FONTE_NEGRITO, padx=10, pady=4
    )
    jm["opcoes"]["menu"].config(bg=COR_CARTAO, fg=COR_TEXTO, activebackground=COR_PRIMARIA, font=FONTE_NORMAL)
    jm["opcoes"].pack(side="left", padx=(8, 0))
    tk.Checkbutton(
        topo, text="📌 Só fixadas", variable=jm["so_fixadas"],
        command=lambda: (desenhar_mensagens(), jm["texto"].see("end")),
        bg=COR_FUNDO, fg=COR_MUDO, activebackground=COR_FUNDO, activeforeground=COR_TEXTO,
        selectcolor=COR_CARTAO, highlightthickness=0, bd=0, font=FONTE_NORMAL, cursor="hand2"
    ).pack(side="right")

    # Conversa
    moldura = tk.Frame(janela_chat, bg=COR_BORDA)
    moldura.pack(side="top", fill="both", expand=True, padx=14)
    moldura.columnconfigure(0, weight=1)
    moldura.rowconfigure(0, weight=1)
    texto = tk.Text(
        moldura, wrap="word", bg=COR_CARTAO, fg=COR_TEXTO, font=("Segoe UI", 11),
        relief="flat", bd=0, padx=16, pady=12, spacing1=1, spacing3=1,
        highlightthickness=0, cursor="arrow", state="disabled", insertwidth=0
    )
    rolagem = ttk.Scrollbar(moldura, orient="vertical", command=texto.yview, style="Celular.Vertical.TScrollbar")
    texto.configure(yscrollcommand=rolagem.set)
    texto.grid(row=0, column=0, sticky="nsew", padx=(1, 0), pady=1)
    rolagem.grid(row=0, column=1, sticky="ns", padx=(0, 1), pady=1)
    jm["texto"] = texto
    texto.tag_configure("cab_pc", foreground=COR_PRIMARIA_HOVER, font=("Segoe UI", 10, "bold"), spacing1=6)
    texto.tag_configure("cab_cel", foreground="#4de4bc", font=("Segoe UI", 10, "bold"), spacing1=6)
    texto.tag_configure("pino", foreground="#f5c542")
    texto.tag_configure("link", foreground="#6ea8ff", underline=True)
    texto.tag_configure("arquivo", foreground="#6ea8ff", underline=True)
    texto.tag_configure("vazio", foreground=COR_MUDO, justify="center", spacing1=60)
    texto.bind("<Button-3>", menu_da_mensagem)
    if sys.platform == "darwin":
        texto.bind("<Button-2>", menu_da_mensagem)
    janela_chat.bind("<Escape>", lambda _e: fechar_janela_mensagens())

    atualizar_conversas(chave_preferida)
    desenhar_mensagens()
    texto.see("end")
    jm["entrada"].focus_set()

def abrir_mensagens_do_selecionado():
    chave = None
    selecionado = lista_dispositivos.curselection()
    if selecionado and selecionado[0] < len(dispositivos_salvos):
        disp = dispositivos_salvos[selecionado[0]]
        if disp.get("token"):
            chave = chave_dispositivo(disp)
    abrir_mensagens(chave)

# --- Lista de celulares salvos na janela principal ---

def conectar_dispositivo_selecionado():
    if tentando_ip:
        conectar_pelo_ultimo_ip()
        return
    selecao = lista_dispositivos.curselection()
    if not selecao:
        conectar_pelo_ultimo_ip()
        return
    disp = dispositivos_salvos[selecao[0]]
    if not disp.get("ip"):
        atualizar_status("Esse celular ainda não tem IP. Conecte pelo app.")
        return

    def _conectar():
        res = conectar_celular_salvo(disp, disp["ip"])
        atualizar_status(res["mensagem"])

    atualizar_status(f"Conectando em {disp.get('nome', 'celular')}...")
    threading.Thread(target=_conectar, daemon=True).start()

def abrir_historico_ips():
    if tentando_conectar or tentando_ip or tentando_usb:
        atualizar_status("Pare a tentativa de conexão antes de escolher outro endereço.")
        return
    dialogo = tk.Toplevel(janela)
    dialogo.title("Histórico de IPs")
    dialogo.configure(bg=COR_FUNDO, padx=18, pady=16)
    dialogo.transient(janela)
    dialogo.minsize(440, 300)
    tk.Label(dialogo, text="Endereços salvos", font=FONTE_TITULO,
             bg=COR_FUNDO, fg=COR_TEXTO).pack(anchor="w")
    dica = tk.Label(dialogo, font=FONTE_NORMAL, fg=COR_MUDO, bg=COR_FUNDO)
    dica.pack(anchor="w", pady=(2, 12))
    estilo = ttk.Style(dialogo)
    estilo.configure("Historico.Treeview", background=COR_CARTAO, fieldbackground=COR_CARTAO,
                     foreground=COR_TEXTO, rowheight=30, font=FONTE_NORMAL)
    estilo.map("Historico.Treeview", background=[("selected", COR_PRIMARIA)],
               foreground=[("selected", "#ffffff")])
    tabela = ttk.Treeview(dialogo, columns=("nome", "ip", "porta"), show="headings", style="Historico.Treeview",
                          selectmode="browse", height=9)
    for campo, texto, largura in (("nome", "Celular", 200), ("ip", "IP", 145), ("porta", "Porta", 80)):
        tabela.heading(campo, text=texto, anchor="w")
        tabela.column(campo, width=largura, anchor="w")
    rodape = tk.Frame(dialogo, bg=COR_FUNDO)
    rodape.pack(side="bottom", fill="x", pady=(12, 0))
    scroll = ttk.Scrollbar(dialogo, orient="vertical", command=tabela.yview)
    tabela.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    tabela.pack(fill="both", expand=True)
    def preencher():
        tabela.delete(*tabela.get_children())
        itens = listar_enderecos()
        for item in itens:
            tabela.insert("", "end", iid=item["ip"],
                          values=(item["nome"] or "Celular", item["ip"], item["porta"]))
        dica.config(text="Mais recentes primeiro. Escolha um endereço para conectar." if itens
                    else "Os endereços aparecerão após a primeira conexão Wi-Fi.")
        for acao in (conectar, remover):
            acao.config(state=tk.NORMAL if itens else tk.DISABLED)
        if itens:
            tabela.selection_set(itens[0]["ip"])
    def usar(_evento=None):
        if not tabela.selection():
            return
        host = tabela.selection()[0]
        porta = tabela.set(host, "porta")
        dialogo.destroy()
        conectar_pelo_ultimo_ip(f"{host}:{porta}")
    def esquecer():
        if not tabela.selection():
            return
        host = tabela.selection()[0]
        if messagebox.askyesno("Remover endereço", f"Remover {host} do histórico? O cadastro será mantido.", parent=dialogo):
            try:
                historico_ips.remover(host)
                preencher()
            except (OSError, ValueError) as erro:
                messagebox.showerror("Histórico de IPs", str(erro), parent=dialogo)
    conectar = Botao(rodape, "Conectar", usar, estilo="primario")
    conectar.pack(side="right")
    remover = Botao(rodape, "Remover do histórico", esquecer)
    remover.pack(side="left")
    tabela.bind("<Double-1>", lambda e: usar() if tabela.identify_row(e.y) else None)
    tabela.bind("<Return>", usar)
    preencher()
    dialogo.grab_set()


def esquecer_dispositivo_selecionado():
    selecao = lista_dispositivos.curselection()
    if not selecao:
        atualizar_status("Selecione um celular na lista.")
        return
    disp = dispositivos_salvos[selecao[0]]
    if messagebox.askyesno("Esquecer celular", f"Remover {disp.get('nome', 'este celular')} da lista?"):
        if disp.get("ip"):
            try:
                historico_ips.remover(disp["ip"])
            except (OSError, ValueError) as erro:
                atualizar_status(f"Não foi possível atualizar o histórico: {erro}")
        dispositivos_salvos.pop(selecao[0])
        salvar_dispositivos()
        atualizar_lista_dispositivos()

# RECURSOS DA CONEXÃO

def selecionado_na_lista():
    indices = lista_dispositivos.curselection()
    if indices and indices[0] < len(dispositivos_salvos):
        return dispositivos_salvos[indices[0]]
    return None


def atualizar_favorito(_evento=None):
    disp = selecionado_na_lista()
    botao_favorito.config(text="★  Remover favorito" if disp and disp.get("favorito") else "☆  Favoritar")


def alternar_favorito():
    disp = selecionado_na_lista()
    if not disp:
        atualizar_status("Selecione um celular salvo para marcar como favorito.")
        return
    marcar = not disp.get("favorito")
    for item in dispositivos_salvos:
        item["favorito"] = marcar and item is disp
    salvar_dispositivos()
    atualizar_lista_dispositivos()
    atualizar_status("A conexão automática vai tentar o favorito primeiro." if marcar else "Favorito removido.")


def busca_periodica():
    if dispositivos_salvos:
        buscar_na_rede(False)
    janela.after(30000, busca_periodica)


def buscar_na_rede(manual=True):
    global buscando
    if buscando:
        return
    buscando = True
    if manual:
        botao_buscar.config(state=tk.DISABLED, text="Buscando...")

    def concluir(portas):
        global buscando, portas_visiveis
        buscando = False
        mudou = portas != portas_visiveis
        portas_visiveis = portas
        botao_buscar.config(state=tk.NORMAL, text="Buscar no Wi-Fi")
        if mudou or manual:
            atualizar_lista_dispositivos()
        if manual:
            encontrados = sum(d.get("ip") in portas for d in dispositivos_salvos)
            atualizar_status(f"Celulares salvos anunciando Wi-Fi: {encontrados}." if encontrados else
                             "Nenhum celular salvo encontrado. Confira o Wi-Fi e a Depuração sem fio.")

    def buscar():
        portas = celulares.portas_anunciadas(listar_servicos_mdns())
        janela.after(0, concluir, portas)

    threading.Thread(target=buscar, daemon=True).start()


def parar_gravacao():
    if gravador is not None and not celulares.finalizar_gravacao(gravador):
        atualizar_status("Feche a janela Gravando tela do celular para concluir o vídeo.")


def alternar_gravacao():
    global gravador, arquivo_gravacao
    if gravador is not None:
        parar_gravacao()
        return
    destino = dispositivo_conectado
    if not destino:
        atualizar_status("Conecte um celular antes de gravar.")
        return
    caminho = filedialog.asksaveasfilename(parent=janela, title="Gravar tela sem áudio",
        defaultextension=".mp4", filetypes=[("Vídeo MP4", "*.mp4")],
        initialfile=time.strftime("Celular-%Y%m%d-%H%M%S.mp4"))
    if not caminho or destino != dispositivo_conectado:
        return
    if os.path.exists(caminho):
        atualizar_status("Escolha um novo nome para não substituir uma gravação existente.")
        return
    try:
        gravador = subprocess.Popen(celulares.comando_gravacao(scrcpy, destino, caminho),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as erro:
        atualizar_status(f"Não foi possível iniciar a gravação: {erro}")
        return
    arquivo_gravacao = caminho
    botao_gravar.config(text="■  Parar gravação")
    atualizar_status("Gravação sem áudio. Para salvar, clique em Parar gravação ou feche a prévia.")


def verificar_gravacao():
    global gravador
    if gravador is None or gravador.poll() is None:
        return
    salvo = gravador.returncode == 0 and os.path.isfile(arquivo_gravacao) and os.path.getsize(arquivo_gravacao) > 0
    gravador = None
    botao_gravar.config(text="●  Gravar tela")
    atualizar_status(f"Vídeo salvo em {arquivo_gravacao}" if salvo else
                     "A gravação foi interrompida. Confira o arquivo e o suporte do celular a dois vídeos.")


def tentar_reconectar(destino, geracao):
    global reconectando
    host = destino.split(":")[0]
    for tentativa in range(1, 7):
        time.sleep(min(2 * tentativa, 8))
        if geracao_conexao != geracao:
            return
        porta = descobrir_porta_conexao(host)
        if geracao_conexao != geracao:
            return
        endereco = f"{host}:{porta}" if porta else destino
        if tentar_conectar_por_ip_uma_vez(endereco, geracao):
            return
    if geracao_conexao == geracao:
        reconectando = False
        atualizar_status("Não foi possível reconectar. Confira a Depuração sem fio e o IP do celular.")


def observar_espelho():
    global dispositivo_conectado, processo_scrcpy, destino_scrcpy, reconectando
    global ultima_consulta
    verificar_gravacao()
    for destino, processo in list(espelhos_extras.items()):
        if processo.poll() is not None and espelhos_extras.get(destino) is processo:
            espelhos_extras.pop(destino, None)
    processo = processo_scrcpy
    destino = dispositivo_conectado
    if processo is not None and destino and not reiniciando_scrcpy:
        codigo = processo.poll()
        if codigo is not None and processo is processo_scrcpy:
            processo_scrcpy = destino_scrcpy = dispositivo_conectado = None
            atualizar_indicador_conexao(None)
            parar_monitor_ping()
            atualizar_controles_celular(False)
            ocultar_controles_rapidos()
            detalhes_celular.config(text="")
            if gravador is not None:
                parar_gravacao()
            if codigo == 2 and ":" in destino and reconexao.get():
                reconectando = True
                atualizar_status("Wi-Fi interrompido. Tentando reconectar. Use Desconectar para cancelar.")
                threading.Thread(target=tentar_reconectar, args=(destino, geracao_conexao), daemon=True).start()
            else:
                atualizar_status("Espelhamento encerrado." if codigo == 0 else
                                 "Espelhamento interrompido. Confira a conexão do celular.")
        elif codigo is None and (ultima_consulta[0] is not processo or time.monotonic() >= ultima_consulta[1]):
            ultima_consulta = (processo, time.monotonic() + 25)
            def ler():
                try:
                    texto = celulares.consultar_android(executar_adb, adb, destino)
                except (OSError, subprocess.TimeoutExpired):
                    texto = "Informações do celular indisponíveis"
                def exibir():
                    if processo_scrcpy is processo and dispositivo_conectado == destino:
                        detalhes_celular.config(text=texto)
                janela.after(0, exibir)
            threading.Thread(target=ler, daemon=True).start()
    elif not destino:
        detalhes_celular.config(text="")
    if gravador is not None and str(botao_gravar["state"]) != "normal":
        botao_gravar.config(state=tk.NORMAL)
    quantidade = len(espelhos_extras)
    legenda = f"TELA PRINCIPAL   ·   +{quantidade} EM OUTRAS JANELAS" if quantidade else "TELA DO CELULAR"
    if titulo_espelho.cget("text") != legenda:
        titulo_espelho.config(text=legenda)
    janela.after(750, observar_espelho)


def alterar_reconexao():
    global geracao_conexao, reconectando
    if not reconexao.get() and reconectando:
        geracao_conexao += 1
        reconectando = False
        atualizar_status("Reconexão cancelada.")


ultima_consulta = (None, 0)

# TEMA E BOTÕES

COR_FUNDO = "#0c121c"
COR_CARTAO = "#151f2e"
COR_BORDA = "#26374b"
COR_TEXTO = "#f1f6fc"
COR_MUDO = "#a5b6cb"
COR_PRIMARIA = "#1769d9"
COR_PRIMARIA_HOVER = "#267cf0"
COR_PERIGO = "#b44155"
COR_OK = "#4de4bc"
COR_BARRA_RAPIDA = "#00c853"
COR_BOTAO_RAPIDO = "#087f23"
COR_BOTAO_RAPIDO_HOVER = COR_BOTAO_RAPIDO
COR_PERIGO_HOVER = "#d15063"
COR_BOTAO = "#22334b"
COR_BOTAO_HOVER = "#304967"
COR_BOTAO_ATIVO = "#2458a0"
COR_DESATIVADO_BG = "#1b283a"
COR_DESATIVADO_FG = "#8395ab"

FONTE_NORMAL = ("Segoe UI", 10)
FONTE_NEGRITO = ("Segoe UI", 10, "bold")
FONTE_PEQUENA = ("Segoe UI", 9)
FONTE_TITULO = ("Segoe UI", 18, "bold")

_ESTILOS = {
    # estilo: (fundo, fundo_hover, texto)
    "normal":   (COR_BOTAO, COR_BOTAO_HOVER, COR_TEXTO),
    "primario": (COR_PRIMARIA, COR_PRIMARIA_HOVER, "#ffffff"),
    "perigo":   (COR_PERIGO, COR_PERIGO_HOVER, "#ffffff"),
    "desconectar": ("#382431", "#532c40", "#ffabba"),
    "fantasma": (COR_FUNDO, COR_BOTAO, COR_MUDO),
}

class Botao(tk.Button):
    """Botão plano e moderno, com efeito ao passar o mouse e estado desativado."""

    def __init__(self, master, texto, comando, estilo="normal", **opcoes):
        bg, hover, fg = _ESTILOS[estilo]
        self._bg, self._hover, self._fg = bg, hover, fg
        super().__init__(
            master,
            text=texto,
            command=comando,
            bg=bg,
            fg=fg,
            activebackground=COR_BOTAO_ATIVO if estilo != "primario" else COR_PRIMARIA,
            activeforeground=fg,
            disabledforeground=COR_DESATIVADO_FG,
            font=FONTE_NEGRITO if estilo in ("primario", "perigo") else FONTE_NORMAL,
            relief="flat",
            bd=0,
            highlightthickness=0,
            padx=12,
            pady=9,
            cursor="hand2",
            takefocus=True,
            **opcoes
        )
        self.bind("<Enter>", self._ao_entrar)
        self.bind("<Leave>", self._ao_sair)

    def _ao_entrar(self, _evento=None):
        if str(self["state"]) == "normal":
            self.config(bg=self._hover)

    def _ao_sair(self, _evento=None):
        if str(self["state"]) == "normal":
            self.config(bg=self._bg)
        else:
            self.config(bg=COR_DESATIVADO_BG)

    def config(self, cnf=None, **kw):
        resultado = super().config(cnf, **kw)
        if "state" in kw:
            if kw["state"] == tk.DISABLED:
                super().config(bg=COR_DESATIVADO_BG, cursor="arrow")
            else:
                super().config(bg=self._bg, cursor="hand2")
        return resultado

    configure = config

# JANELA

janela = tk.Tk()
janela.title("Controle do Celular")
janela.configure(bg=COR_FUNDO)
janela.resizable(True, True)
try:
    janela.iconbitmap(os.path.join(PASTA_PROGRAMA, "controle_dispositivo.ico"))
except tk.TclError:
    pass

def area_util_da_tela():
    if os.name == "nt":
        class Retangulo(ctypes.Structure):
            _fields_ = [
                ("esquerda", ctypes.c_long),
                ("topo", ctypes.c_long),
                ("direita", ctypes.c_long),
                ("base", ctypes.c_long),
            ]

        area = Retangulo()
        if ctypes.windll.user32.SystemParametersInfoW(
            0x0030, 0, ctypes.byref(area), 0
        ):
            return area.esquerda, area.topo, area.direita, area.base
    return 0, 0, janela.winfo_screenwidth(), janela.winfo_screenheight()

esquerda_tela, topo_tela, direita_tela, base_tela = area_util_da_tela()
largura_janela = min(980, direita_tela - esquerda_tela - 24)
altura_janela = min(720, base_tela - topo_tela - 32)
pos_x = esquerda_tela + max(0, (direita_tela - esquerda_tela - largura_janela) // 2)
pos_y = topo_tela + max(0, (base_tela - topo_tela - altura_janela) // 2)
janela.geometry(
    f"{largura_janela}x{altura_janela}+{pos_x}+{pos_y}"
)
janela.minsize(min(460, largura_janela), min(490, altura_janela))

icone_bandeja = None

def restaurar_janela():
    janela.deiconify()
    janela.lift()
    janela.focus_force()

def restaurar_da_bandeja(_icone, _item):
    janela.after(0, restaurar_janela)

def encerrar_programa():
    global geracao_conexao
    geracao_conexao += 1
    if gravador is not None and gravador.poll() is None:
        parar_gravacao()
        atualizar_status("Finalizando a gravação. Após salvar, clique em Sair novamente.")
        return
    for processo in [processo_scrcpy, *espelhos_extras.values()]:
        if processo is not None and processo.poll() is None:
            try:
                processo.terminate()
            except OSError:
                pass
    controle_remoto_pc.soltar_mouse()
    if icone_bandeja is not None:
        icone_bandeja.stop()
    janela.destroy()


def sair_pela_bandeja(icone, _item):
    janela.after(0, encerrar_programa)

def ocultar_na_bandeja():
    global icone_bandeja
    if pystray is None or not PIL_OK:
        janela.iconify()
        atualizar_status("Para ocultar na bandeja, abra Iniciar Programa PC.bat para instalar os componentes.")
        return

    if icone_bandeja is None:
        imagem = PILImage.new("RGBA", (64, 64), (0, 0, 0, 0))
        desenho = PILImageDraw.Draw(imagem)
        desenho.rounded_rectangle((5, 5, 59, 59), radius=12, fill=COR_PRIMARIA)
        desenho.rectangle((16, 13, 48, 48), fill=COR_FUNDO)
        desenho.line((22, 42, 42, 42), fill="#ffffff", width=3)
        desenho.ellipse((29, 50, 35, 56), fill="#ffffff")
        menu = pystray.Menu(
            pystray.MenuItem("Abrir Controle do Celular", restaurar_da_bandeja, default=True),
            pystray.MenuItem("Sair", sair_pela_bandeja),
        )
        icone_bandeja = pystray.Icon(
            "controle-do-celular", imagem, "Controle do Celular", menu
        )
        try:
            icone_bandeja.run_detached()
        except (OSError, RuntimeError) as erro:
            icone_bandeja = None
            messagebox.showerror(
                "Bandeja do sistema",
                f"Não consegui criar o ícone na bandeja: {erro}",
                parent=janela,
            )
            return
    janela.withdraw()

janela.protocol("WM_DELETE_WINDOW", ocultar_na_bandeja)

# Navegação fixa. Só a área de trabalho rola em janelas pequenas.
topo = tk.Frame(janela, bg=COR_FUNDO)
topo.pack(fill="x", padx=22, pady=(18, 12))
marca = tk.Canvas(topo, width=40, height=40, bg=COR_FUNDO, highlightthickness=0)
marca.pack(side="left", padx=(0, 12))
marca.create_oval(0, 0, 39, 39, fill=COR_PRIMARIA, outline="")
marca.create_rectangle(8, 11, 28, 25, outline="white", width=2)
marca.create_line(13, 29, 22, 29, fill="white", width=2)
marca.create_rectangle(23, 17, 32, 30, fill=COR_FUNDO, outline=COR_OK, width=2)
tk.Label(topo, text="Controle do Celular", bg=COR_FUNDO, fg=COR_TEXTO,
         font=("Segoe UI", 16, "bold")).pack(side="left")
Botao(topo, "Sair", encerrar_programa, estilo="fantasma").pack(side="right")
abas = tk.Frame(janela, bg=COR_FUNDO)
abas.pack(fill="x", padx=22)
tk.Frame(janela, height=1, bg=COR_BORDA).pack(fill="x")

painel_transferencia = tk.Frame(janela, bg=COR_CARTAO, padx=12, pady=8)
painel_transferencia.columnconfigure(0, weight=1)
texto_transferencia = tk.Label(painel_transferencia, bg=COR_CARTAO, fg=COR_TEXTO,
                               anchor="w", width=1, font=FONTE_NEGRITO)
texto_transferencia.grid(row=0, column=0, sticky="ew")
bytes_transferencia = tk.Label(painel_transferencia, bg=COR_CARTAO, fg=COR_OK, font=FONTE_PEQUENA)
bytes_transferencia.grid(row=0, column=1)
barra_transferencia = ttk.Progressbar(painel_transferencia, maximum=100, orient="horizontal")
barra_transferencia.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(5, 0))

area_conteudo = tk.Canvas(janela, bg=COR_FUNDO, highlightthickness=0, borderwidth=0)
rolagem_conteudo = ttk.Scrollbar(janela, orient="vertical", command=area_conteudo.yview)
area_conteudo.configure(yscrollcommand=rolagem_conteudo.set)
area_conteudo.pack(side="left", fill="both", expand=True)
principal = tk.Frame(area_conteudo, bg=COR_FUNDO)
janela_principal = area_conteudo.create_window((22, 16), window=principal, anchor="nw")

def atualizar_area_rolagem(_evento=None):
    largura, altura = area_conteudo.winfo_width(), area_conteudo.winfo_height()
    total = principal.winfo_reqheight() + 30
    area_conteudo.configure(scrollregion=(0, 0, largura, max(total, altura)))
    if total > altura:
        if not rolagem_conteudo.winfo_manager():
            rolagem_conteudo.pack(side="right", fill="y", before=area_conteudo)
    else:
        rolagem_conteudo.pack_forget()
        area_conteudo.yview_moveto(0)

def rolar_conteudo(evento):
    if evento.widget.winfo_toplevel() == janela and principal.winfo_reqheight() + 30 > area_conteudo.winfo_height():
        area_conteudo.yview_scroll(int(-evento.delta / 120), "units")

principal.bind("<Configure>", atualizar_area_rolagem)
janela.bind_all("<MouseWheel>", rolar_conteudo)

# Faixa de conexão com desenho vetorial do computador e do celular.
fundo_faixa = "#102b42"
faixa = tk.Frame(principal, bg=fundo_faixa, padx=18, pady=13)
faixa.pack(fill="x", pady=(0, 2))
ilustracao = tk.Canvas(faixa, width=180, height=94, bg=fundo_faixa, highlightthickness=0)
for raio in (33, 47, 62):
    ilustracao.create_oval(95-raio, 47-raio, 95+raio, 47+raio, outline="#1b405c")
ilustracao.create_rectangle(25, 17, 116, 71, fill="#142437", outline="#6baeff", width=2)
ilustracao.create_rectangle(31, 23, 110, 65, fill="#1a4972", outline="")
ilustracao.create_polygon(31, 65, 65, 35, 85, 53, 110, 30, 110, 65, fill="#2778cf")
ilustracao.create_polygon(54, 65, 90, 41, 110, 55, 110, 65, fill="#469ffa")
ilustracao.create_line(70, 71, 70, 80, fill="#6baeff", width=3)
ilustracao.create_line(51, 81, 89, 81, fill="#6baeff", width=2)
ilustracao.create_rectangle(105, 34, 135, 83, fill="#132639", outline=COR_OK, width=2)
ilustracao.create_rectangle(109, 39, 131, 75, fill="#1a635f", outline="")
ilustracao.create_line(116, 79, 124, 79, fill=COR_OK, width=2)
for r in (7, 13, 19):
    ilustracao.create_arc(140-r, 28-r, 140+r, 28+r, start=48, extent=84,
                          style="arc", outline=COR_OK, width=2)
ilustracao.create_oval(138, 26, 142, 30, fill=COR_OK, outline="")
info = tk.Frame(faixa, bg=fundo_faixa)
info.pack(side="left", fill="both", expand=True)
titulo_espelho = tk.Label(info, text="TELA DO CELULAR", font=("Segoe UI", 9, "bold"),
                          bg=fundo_faixa, fg="#73c4ff")
titulo_espelho.pack(anchor="w")
indicador_conexao = tk.Label(info, text="Celular desconectado", font=("Segoe UI", 15, "bold"),
                            bg=fundo_faixa, fg=COR_TEXTO, justify="left", anchor="w")
indicador_conexao.pack(fill="x", pady=(2, 0))
status = tk.Label(info, text="Conecte pelo Wi-Fi ou use um cabo USB.", bg=fundo_faixa,
                  fg="#c1d6ec", font=FONTE_NORMAL, justify="left", anchor="w")
status.pack(fill="x")
detalhes_celular = tk.Label(info, text="", font=FONTE_PEQUENA, fg=COR_OK, bg=fundo_faixa,
                           anchor="w", justify="left")
detalhes_celular.pack(fill="x")
def ajustar_info(evento):
    for rotulo in (status, indicador_conexao, detalhes_celular):
        rotulo.configure(wraplength=max(180, evento.width - 8))
info.bind("<Configure>", ajustar_info)
indicador_ping = tk.Label(abas, text="Ping —", bg=COR_FUNDO, fg=COR_MUDO, font=FONTE_PEQUENA,
                          wraplength=175)
indicador_ping.pack(side="right", padx=8)

paginas = {}
for nome in ("conexao", "controles"):
    pagina = tk.Frame(principal, bg=COR_FUNDO)
    paginas[nome] = (pagina, tk.Frame(pagina, bg=COR_FUNDO), tk.Frame(pagina, bg=COR_FUNDO))
_, conexao_esq, conexao_dir = paginas["conexao"]
_, controles_esq, controles_dir = paginas["controles"]

def ajustar_largura_conteudo(evento):
    area_conteudo.itemconfigure(janela_principal, width=max(1, evento.width - 44))
    dupla = evento.width >= 860
    if dupla and not ilustracao.winfo_manager():
        ilustracao.pack(side="right", before=info)
    elif not dupla:
        ilustracao.pack_forget()
    for pagina, esq, direita in paginas.values():
        pagina.columnconfigure(0, weight=1, uniform="paineis")
        pagina.columnconfigure(1, weight=int(dupla), uniform="paineis" if dupla else "")
        esq.grid(row=0, column=0, sticky="new", padx=(0, 8 if dupla else 0))
        direita.grid(row=0 if dupla else 1, column=1 if dupla else 0,
                     sticky="new", padx=(8 if dupla else 0, 0))
    atualizar_area_rolagem()

area_conteudo.bind("<Configure>", ajustar_largura_conteudo)
guias = {}
def selecionar_painel(nome):
    for chave, (pagina, _, _) in paginas.items():
        ativo = nome == chave
        if ativo:
            pagina.pack(fill="x")
        else:
            pagina.pack_forget()
        botao, linha = guias[chave]
        botao.config(fg=COR_TEXTO if ativo else COR_MUDO)
        linha.config(bg="#56a6ff" if ativo else COR_FUNDO)
    area_conteudo.yview_moveto(0)

for chave, titulo in (("conexao", "Conexão"), ("controles", "Controles")):
    aba = tk.Frame(abas, bg=COR_FUNDO)
    aba.pack(side="left", padx=(0, 12))
    botao = tk.Button(aba, text=titulo, command=lambda c=chave: selecionar_painel(c),
                      bg=COR_FUNDO, activebackground=COR_BOTAO, activeforeground=COR_TEXTO,
                      relief="flat", bd=0, padx=14, pady=8, cursor="hand2", font=FONTE_NEGRITO)
    botao.pack()
    linha = tk.Frame(aba, height=3)
    linha.pack(fill="x")
    guias[chave] = (botao, linha)
selecionar_painel("conexao")

def nova_secao(titulo, pai):
    cartao = tk.Frame(pai, bg=COR_CARTAO, highlightthickness=1, highlightbackground=COR_BORDA)
    cartao.pack(fill="x", pady=(14, 0))
    tk.Label(cartao, text=titulo, bg=COR_CARTAO, fg=COR_TEXTO,
             font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=15, pady=(12, 5))
    interno = tk.Frame(cartao, bg=COR_CARTAO)
    interno.pack(fill="x", padx=15, pady=(2, 13))
    for i in range(2):
        interno.columnconfigure(i, weight=1, uniform="col")
    return interno

def adicionar(secao, botao, linha, coluna=0, largura=1):
    padx = (0, 0) if largura == 2 else ((0, 4) if coluna == 0 else (4, 0))
    botao.grid(row=linha, column=coluna, columnspan=largura, sticky="ew", padx=padx, pady=4)
    return botao

sec = nova_secao("Conectar celular", conexao_esq)
botao_conectar = Botao(sec, "Conectar automaticamente", conectar_automaticamente, estilo="primario")
adicionar(sec, botao_conectar, 0, 0, 2)
botao_usb = Botao(sec, "Usar cabo USB", conectar_so_a_cabo)
adicionar(sec, botao_usb, 1, 0)
adicionar(sec, Botao(sec, "Desconectar", desconectar, estilo="desconectar"), 1, 1)

reconexao = tk.BooleanVar(value=True)
tk.Checkbutton(sec, text="Reconectar se o Wi-Fi cair", variable=reconexao, command=alterar_reconexao,
               bg=COR_CARTAO, fg=COR_TEXTO, activebackground=COR_CARTAO, activeforeground=COR_TEXTO,
               selectcolor=COR_BOTAO, font=FONTE_NORMAL, cursor="hand2", anchor="w").grid(
                   row=2, column=0, columnspan=2, sticky="ew", pady=(4, 0))

# QUALIDADE DA IMAGEM

sec = nova_secao("Qualidade da imagem", conexao_esq)
tk.Label(sec, text="Escolha como exibir a tela do celular no PC.",
         bg=COR_CARTAO, fg=COR_MUDO, font=FONTE_NORMAL, anchor="w").grid(
             row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
linha_qualidade = tk.Frame(sec, bg=COR_CARTAO)
linha_qualidade.grid(row=1, column=0, columnspan=2, sticky="ew")
botoes_qualidade = {}
for _i, _chave in enumerate(QUALIDADES):
    linha_qualidade.columnconfigure(_i % 2, weight=1, uniform="qualidade")
    _botao = Botao(
        linha_qualidade, QUALIDADES[_chave][0],
        lambda chave=_chave: escolher_qualidade(chave)
    )
    _botao.grid(
        row=_i // 2, column=_i % 2, sticky="ew", pady=3,
        padx=(0, 3) if _i % 2 == 0 else (3, 0)
    )
    botoes_qualidade[_chave] = _botao
descricao_qualidade = tk.Label(
    sec, text="", bg=COR_CARTAO, fg=COR_MUDO, font=FONTE_NORMAL, anchor="w", justify="left"
)
descricao_qualidade.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 4))
botao_ajuste_tela = Botao(
    sec,
    AJUSTES_TELA[ajuste_tela_atual][0],
    alternar_ajuste_tela,
)
adicionar(sec, botao_ajuste_tela, 3, 0, 2)
atualizar_botoes_qualidade()

# CELULARES SALVOS E PAREAMENTO SEM CABO

sec = nova_secao("Celulares salvos", conexao_dir)
sec_parear = nova_secao("Adicionar celular", conexao_dir)
adicionar(sec_parear, Botao(sec_parear, "Registrar com QR Code (app)", abrir_registro_app), 0, 0, 2)
adicionar(sec_parear, Botao(sec_parear, "Parear depuração sem fio", abrir_pareamento_adb), 1, 0, 2)

lista_dispositivos = tk.Listbox(
    sec, height=3, bg=COR_FUNDO, fg=COR_TEXTO, font=FONTE_NORMAL,
    selectbackground=COR_PRIMARIA, selectforeground="#ffffff",
    relief="flat", highlightthickness=1, highlightbackground=COR_BORDA,
    activestyle="none", exportselection=False
)
lista_dispositivos.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(6, 3))
aviso_lista_vazia = tk.Label(lista_dispositivos, text="Nenhum celular salvo",
                            bg=COR_FUNDO, fg=COR_MUDO, font=FONTE_NORMAL)
botao_conectar_salvo = Botao(sec, "Conectar celular salvo", conectar_dispositivo_selecionado)
adicionar(sec, botao_conectar_salvo, 1, 0)
botao_buscar = Botao(sec, "Buscar no Wi-Fi", buscar_na_rede)
adicionar(sec, botao_buscar, 1, 1)
botao_favorito = Botao(sec, "☆  Favoritar", alternar_favorito)
adicionar(sec, botao_favorito, 2, 0)
lista_dispositivos.bind("<<ListboxSelect>>", atualizar_favorito)
adicionar(sec, Botao(sec, "Esquecer", esquecer_dispositivo_selecionado, estilo="fantasma"), 2, 1)
adicionar(sec, Botao(sec, "Histórico de IPs", abrir_historico_ips), 3, 0, 2)

carregar_dispositivos()
try:
    historico_ips.importar(dispositivos_salvos)
except (OSError, ValueError) as erro:
    atualizar_status(f"Não foi possível importar os endereços: {erro}")
atualizar_lista_dispositivos()
carregar_mensagens()

# CONTROLES RÁPIDOS FLUTUANTES

sec = nova_secao("Controles rápidos", controles_esq)
botao_controles_rapidos = Botao(
    sec, "⚡  Ativar barra flutuante", alternar_controles_rapidos,
    estilo="primario",
)
adicionar(sec, botao_controles_rapidos, 0, 0, 2)

# MENSAGENS E CONTROLE DO PC

sec = nova_secao("Mensagens e controle do PC", controles_esq)
botao_mensagens = Botao(sec, "💬  Mensagens", abrir_mensagens_do_selecionado)
adicionar(sec, botao_mensagens, 0, 0, 2)
controle_remoto_pc.adicionar_controles(
    sec, Botao, adicionar, janela, COR_OK, COR_MUDO, atualizar_status
)

# ARQUIVOS

sec = nova_secao("Arquivos", controles_esq)
botao_enviar = adicionar(sec, Botao(sec, "⬆  Enviar", enviar_arquivo), 0, 0)
botao_receber = adicionar(sec, Botao(sec, "⬇  Receber", receber_arquivo), 0, 1)
botao_print = Botao(sec, "Capturar tela", tirar_print_celular)
adicionar(sec, botao_print, 1, 0)
botao_gravar = Botao(sec, "●  Gravar tela", alternar_gravacao)
adicionar(sec, botao_gravar, 1, 1)

# SOM E BRILHO

sec = nova_secao("Som e brilho", controles_dir)
b_vol_mais = Botao(sec, "🔊  Volume +", aumentar_volume)
b_vol_menos = Botao(sec, "🔉  Volume −", diminuir_volume)
b_bri_mais = Botao(sec, "☀  Brilho +", aumentar_brilho)
b_bri_menos = Botao(sec, "◐  Brilho −", diminuir_brilho)
adicionar(sec, b_vol_mais, 0, 0)
adicionar(sec, b_vol_menos, 0, 1)
adicionar(sec, b_bri_mais, 1, 0)
adicionar(sec, b_bri_menos, 1, 1)
botao_audio_scrcpy = Botao(sec, "🔇  Desativar áudio", alternar_audio_scrcpy)
adicionar(sec, botao_audio_scrcpy, 2, 0, 2)
painel_som = adicionar(sec, tk.Frame(sec, bg=COR_CARTAO), 3, 0, 2)
painel_som.columnconfigure(0, weight=1)
tk.Label(painel_som, text="Amplificar som do celular", bg=COR_CARTAO, fg=COR_TEXTO,
         font=FONTE_NORMAL).grid(row=0, column=0, sticky="w")
tk.Label(painel_som, text="100% = volume original no PC", bg=COR_CARTAO, fg=COR_MUDO,
         font=FONTE_PEQUENA).grid(row=1, column=0, sticky="w")
seletor_ganho = ttk.Combobox(painel_som, values=("100%", "150%", "200%", "300%"),
                             state="readonly", width=7, font=FONTE_NORMAL)
seletor_ganho.current(0)
seletor_ganho.bind("<<ComboboxSelected>>", aplicar_ganho)
seletor_ganho.grid(row=0, column=1, rowspan=2, sticky="e", padx=(6, 0))

# NAVEGAÇÃO

sec = nova_secao("Navegação", controles_dir)
b_voltar = Botao(sec, "◀  Voltar", voltar)
b_inicio = Botao(sec, "🏠  Início", inicio)
b_recentes = Botao(sec, "▣  Recentes", recentes)
b_bloquear = Botao(sec, "🔒  Bloquear", bloquear)
adicionar(sec, b_voltar, 0, 0)
adicionar(sec, b_inicio, 0, 1)
adicionar(sec, b_recentes, 1, 0)
adicionar(sec, b_bloquear, 1, 1)

# Botões que só fazem sentido com o celular conectado
controles_celular.extend([
    b_vol_mais, b_vol_menos, b_bri_mais, b_bri_menos,
    b_voltar, b_inicio, b_recentes, b_bloquear, botao_print, botao_gravar,
    botao_controles_rapidos,
])

for _controle in controles_celular:
    _controle.config(state=tk.DISABLED)

# Rótulo do botão de áudio coerente com o estado inicial
atualizar_botao_audio_scrcpy()

def criar_atalho_desktop():
    comando = """
    $ErrorActionPreference = 'Stop'
    $desktop = [Environment]::GetFolderPath('DesktopDirectory')
    $arquivo = Join-Path $desktop 'Controle do Dispositivo.lnk'
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($arquivo)
    $descricao = 'Abrir Controle do Dispositivo'
    if (Test-Path -LiteralPath $arquivo) {
        if ($link.Description -ne $descricao -or $link.TargetPath -eq $env:APP_EXE) { exit 0 }
    }
    $link.TargetPath = $env:APP_EXE
    $link.WorkingDirectory = Split-Path -LiteralPath $env:APP_EXE
    $link.IconLocation = $env:APP_EXE
    $link.Description = $descricao
    $link.Save()
    """
    try:
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", comando],
            env=dict(os.environ, APP_EXE=sys.executable),
            creationflags=subprocess.CREATE_NO_WINDOW, timeout=15, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        # O painel continua disponível mesmo sem permissão para criar o atalho.
        return


if getattr(sys, "frozen", False) and os.name == "nt":
    if "--autoteste-video" in sys.argv:
        janela.withdraw()
        try:
            quadro = controle_remoto_pc.gerar_quadro(1024, 50)
            imagem = controle_remoto_pc.PILImage.open(io.BytesIO(quadro))
            if not imagem.getbbox():
                sys.exit(2)
            if controle_remoto_pc.video_rtc is None:
                raise controle_remoto_pc.erro_video_rtc
            if not _existe(controle_remoto_pc.video_rtc.imageio_ffmpeg.get_ffmpeg_exe()):
                sys.exit(4)
        except Exception:
            import traceback
            with open(os.path.join(os.environ["TEMP"], "controle-teste-video.log"), "w") as log:
                traceback.print_exc(file=log)
            sys.exit(1)
        sys.exit(0)
    if "--autoteste" in sys.argv:
        janela.update_idletasks()
        janela.destroy()
        sys.exit(0 if _existe(adb) and _existe(scrcpy) else 1)
    janela.after(500, lambda: threading.Thread(target=criar_atalho_desktop, daemon=True).start())

# Confere se adb e scrcpy existem (senão pergunta onde estão)
garantir_programas()
janela.after(750, observar_espelho)
if _existe(adb):
    janela.after(1200, busca_periodica)

# Servidor que recebe o app do celular
iniciar_servidor()

if sys.argv[1:] == ["--reconectar"] and _existe(adb):
    janela.after(1500, conectar_automaticamente)

# MANTÉM A JANELA ABERTA

janela.mainloop()
