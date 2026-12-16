"""Transferências ADB do dispositivo selecionado, com confirmação de tamanho."""
import os
from pathlib import Path
import secrets
import shlex
import subprocess
import tempfile

PASTA = "/sdcard/Download/Controle do Celular"
OCULTO = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Transferencia:
    def __init__(self, adb, destino, progresso):
        self.base = [adb, "-s", destino]
        self.progresso = progresso

    def shell(self, comando, timeout=12):
        r = subprocess.run([*self.base, "shell", comando], capture_output=True, timeout=timeout,
                           text=True, encoding="utf8", errors="replace", creationflags=OCULTO)
        if r.returncode:
            raise OSError((r.stderr or r.stdout).strip() or "O celular não respondeu.")
        return r.stdout.strip()

    def criar_pasta(self):
        self.shell("mkdir -p " + shlex.quote(PASTA))

    def tamanho(self, remoto, pasta=False):
        caminho = shlex.quote(remoto)
        try:
            if pasta:
                saida = self.shell(f"find {caminho} -type f -exec stat -c %s {{}} +", 30)
                return sum(int(n) for n in saida.splitlines()) if saida else None
            return int(self.shell(f"stat -c %s {caminho}", 3))
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return None

    def copiar(self, argumentos, medir, total):
        self.progresso(0, total)
        # O ADB nem sempre imprime porcentagens se não há terminal interativo.
        with tempfile.TemporaryFile() as erros:
            with subprocess.Popen([*self.base, *argumentos], stdout=subprocess.DEVNULL,
                                  stderr=erros, creationflags=OCULTO) as processo:
                while processo.poll() is None:
                    try:
                        processo.wait(timeout=.4)
                    except subprocess.TimeoutExpired:
                        feito = medir()
                        if feito is not None:
                            self.progresso(feito, total)
                if processo.returncode:
                    erros.seek(0)
                    raise OSError(erros.read().decode("utf8", "replace").strip()[-350:]
                                  or "A transferência foi interrompida.")

    def enviar(self, local):
        origem = Path(local)
        total = origem.stat().st_size
        self.criar_pasta()
        parcial = PASTA + "/.envio-" + secrets.token_hex(12) + ".part"
        temporario = shlex.quote(parcial)
        try:
            self.copiar(["push", str(origem), parcial], lambda: self.tamanho(parcial), total)
            if self.tamanho(parcial) != total:
                raise OSError("O tamanho no celular não corresponde ao arquivo enviado.")
            # Escolhe um nome livre no próprio Android, sem substituir arquivos.
            base = shlex.quote(PASTA + "/" + origem.stem)
            ext = shlex.quote(origem.suffix)
            final = self.shell(
                f'base={base}; ext={ext}; nome="$base$ext"; i=1; '
                'while [ -e "$nome" ]; do nome="$base ($i)$ext"; i=$((i+1)); done; '
                f'mv -n {temporario} "$nome" && test ! -e {temporario} && printf "%s" "$nome"')
            self.progresso(total, total)
            return final.replace("/sdcard/", "", 1)
        except Exception:
            try:
                self.shell("rm -f " + temporario, 4)
            except (OSError, subprocess.TimeoutExpired):
                pass
            raise

    def receber(self, remoto, local, pasta=False):
        total = self.tamanho(remoto, pasta)
        destino = Path(local)
        if pasta:
            nome = remoto.rstrip("/").rsplit("/", 1)[-1]
            if not nome or nome in (".", "..") or Path(nome).name != nome:
                raise ValueError("Nome da pasta inválido.")
            destino = destino / nome
            i = 1
            while destino.exists():
                destino = Path(local) / f"{nome} ({i})"
                i += 1
        # A cópia incompleta fica separada até o ADB confirmar o término.
        with tempfile.TemporaryDirectory(dir=destino.parent, prefix=".recebendo-") as pasta_temp:
            parcial = Path(pasta_temp) / "dados"
            def medir():
                try:
                    if pasta:
                        return sum(f.stat().st_size for f in parcial.rglob("*") if f.is_file())
                    return parcial.stat().st_size
                except OSError:
                    return None
            self.copiar(["pull", remoto, str(parcial)], medir, total)
            tamanho = medir()
            if not pasta and total is not None and tamanho != total:
                raise OSError("O arquivo recebido está incompleto.")
            if pasta:
                parcial.rename(destino)
            else:
                parcial.replace(destino)
            self.progresso(tamanho or 0, tamanho)
        return str(destino)
