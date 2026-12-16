"""Dados do Android e controle das janelas de espelhamento no Windows."""
import ctypes
from ctypes import wintypes
import ipaddress
import json
from pathlib import Path
import threading
import re


def portas_anunciadas(linhas):
    portas = {}
    for linha in linhas:
        if "_adb-tls-connect._tcp" not in linha and "_adb._tcp" not in linha:
            continue
        endereco = re.search(r"(?:^|\s)([0-9.]+):(\d{1,5})(?:\s|$)", linha)
        if not endereco:
            continue
        ip, porta = endereco.groups()
        try:
            ipaddress.IPv4Address(ip)
        except ValueError:
            continue
        if 0 < int(porta) <= 65535:
            if "_adb-tls-connect" in linha:
                portas[ip] = int(porta)
            else:
                portas.setdefault(ip, int(porta))
    return portas


def resumo_android(modelo, versao, tela, bateria):
    partes = [modelo.strip()[:48] or "Android"]
    if versao.strip():
        partes.append("Android " + versao.strip()[:16])
    tamanhos = re.findall(r"(\d{2,5})x(\d{2,5})", tela)
    if tamanhos:
        partes.append(" × ".join(tamanhos[-1]))
    campos = dict(re.findall(r"^\s*(level|scale|status):\s*(\d+)", bateria, re.M))
    if "level" in campos:
        escala = max(1, int(campos.get("scale", "100")))
        nivel = min(100, round(int(campos["level"]) * 100 / escala))
        carga = {"2": " · carregando", "5": " · carga completa"}.get(campos.get("status"), "")
        partes.append(f"Bateria {nivel}%{carga}")
    return "   ·   ".join(partes)


def consultar_android(executar, adb, destino):
    def ler(*args):
        r = executar([adb, "-s", destino, "shell", *args], capture_output=True,
                     text=True, errors="replace", timeout=4)
        return r.stdout if r.returncode == 0 else ""
    return resumo_android(ler("getprop", "ro.product.model"), ler("getprop", "ro.build.version.release"),
                          ler("wm", "size"), ler("dumpsys", "battery"))


def classificar_ping(amostras):
    recentes = amostras[-8:]
    if len(recentes) < 3:
        return ""
    valores = [x for x in recentes if x is not None]
    if len(valores) < len(recentes) - 1 or max(valores) - min(valores) > 60:
        return "Instável"
    if len(valores) < len(recentes) or max(valores) > 80:
        return "Oscilando"
    return "Estável"


def comando_gravacao(scrcpy, destino, caminho):
    # Uma segunda instância mantém a gravação independente das opções do espelho.
    return [scrcpy, "-s", destino, "--no-control", "--no-audio", "--window-width=320",
            "--window-title=Gravando tela do celular", "--record=" + caminho]


def manter_barra_acima(id_tk, processos):
    """Eleva a barra apenas quando uma janela do scrcpy passou à frente."""
    pids = {p.pid for p in processos if p is not None and p.poll() is None}
    if not pids:
        return
    user = ctypes.windll.user32
    user.GetAncestor.restype = wintypes.HWND
    barra = user.GetAncestor(wintypes.HWND(id_tk), 2)  # GA_ROOT
    if not barra or not user.IsWindowVisible(wintypes.HWND(barra)):
        return
    limites = wintypes.RECT()
    if not user.GetWindowRect(wintypes.HWND(barra), ctypes.byref(limites)):
        return
    acima = False

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visitar(hwnd, _):
        nonlocal acima
        if hwnd == barra:
            return False
        pid = wintypes.DWORD()
        janela = wintypes.HWND(hwnd)
        user.GetWindowThreadProcessId(janela, ctypes.byref(pid))
        if pid.value in pids and user.IsWindowVisible(janela) and not user.IsIconic(janela):
            tela = wintypes.RECT()
            if (user.GetWindowRect(janela, ctypes.byref(tela))
                    and tela.left < limites.right and tela.right > limites.left
                    and tela.top < limites.bottom and tela.bottom > limites.top):
                acima = True
                return False
        return True

    user.EnumWindows(visitar, 0)
    if acima:
        # HWND_TOPMOST, sem alterar tamanho, posição ou foco do teclado.
        user.SetWindowPos(wintypes.HWND(barra), wintypes.HWND(-1), 0, 0, 0, 0, 0x0013)


def finalizar_gravacao(processo):
    """Solicita o fechamento normal da janela do gravador para finalizar o MP4."""
    if processo.poll() is not None:
        return True
    achou = False
    user = ctypes.windll.user32

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visitar(hwnd, _):
        nonlocal achou
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        if pid.value == processo.pid and user.IsWindowVisible(wintypes.HWND(hwnd)):
            achou = bool(user.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0))
            return not achou
        return True

    user.EnumWindows(visitar, 0)
    return achou

class HistoricoIPs:
    """Endereços ADB recentes, separados das credenciais de cadastro."""
    def __init__(self, pasta):
        self.arquivo = Path(pasta) / "historico_ips.json"
        self.antigo = Path(pasta) / "ultimo_ip.txt"
        self.trava = threading.RLock()

    @staticmethod
    def entrada(endereco, nome=""):
        host, separador, porta = str(endereco).strip().partition(":")
        ip = str(ipaddress.IPv4Address(host))
        numero = int(porta) if separador else 5555
        if not 1 <= numero <= 65535:
            raise ValueError("Porta inválida.")
        return {"ip": ip, "porta": numero, "nome": str(nome or "").strip()[:60]}

    def listar(self):
        with self.trava:
            if not self.arquivo.exists():
                try:
                    return [self.entrada(self.antigo.read_text(encoding="utf8").strip())]
                except (FileNotFoundError, ValueError):
                    return []
            dados = json.loads(self.arquivo.read_text(encoding="utf8"))
            if not isinstance(dados, list):
                raise ValueError("Histórico de IPs inválido.")
            lista = []
            for d in dados:
                if isinstance(d, dict):
                    try:
                        lista.append(self.entrada(f"{d['ip']}:{d['porta']}", d.get("nome")))
                    except (KeyError, ValueError):
                        continue
            return lista

    def _gravar(self, itens):
        temporario = self.arquivo.with_suffix(".json.tmp")
        temporario.write_text(json.dumps(itens, ensure_ascii=False, indent=2), encoding="utf8")
        temporario.replace(self.arquivo)

    def importar(self, dispositivos):
        """Na primeira execução, preserva o último IP e as portas já conhecidas."""
        with self.trava:
            if self.arquivo.exists():
                return
            itens = {item["ip"]: item for item in self.listar()}
            for disp in dispositivos:
                host = disp.get("ip")
                if not host:
                    continue
                if host in itens:
                    itens[host]["nome"] = str(disp.get("nome") or "")[:60]
                elif disp.get("porta"):
                    try:
                        itens[host] = self.entrada(f"{host}:{disp['porta']}", disp.get("nome"))
                    except ValueError:
                        continue
            if itens:
                self._gravar(list(itens.values()))

    def registrar(self, endereco, nome=""):
        novo = self.entrada(endereco, nome)
        with self.trava:
            itens = self.listar()
            anterior = next((i for i in itens if i["ip"] == novo["ip"]), None)
            if anterior and not novo["nome"]:
                novo["nome"] = anterior["nome"]
            self._gravar([novo] + [i for i in itens if i["ip"] != novo["ip"]])

    def remover(self, ip):
        with self.trava:
            self._gravar([i for i in self.listar() if i["ip"] != ip])
