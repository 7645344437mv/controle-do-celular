"""Transferências simuladas em uma pasta temporária, sem conectar ao Android."""
from contextlib import nullcontext
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from transferencias import PASTA, Transferencia


class TesteTransferencias(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.eventos = []
        self.t = Transferencia("adb", "USB123", lambda n, total: self.eventos.append((n, total)))

    def test_envio(self):
        origem = self.pasta / "D'água 1.txt"
        origem.write_bytes(b"abcd")
        self.t.shell = Mock(side_effect=["", "4", PASTA + "/D'água 1 (1).txt"])
        with patch.object(self.t, "copiar") as copiar:
            self.assertEqual(self.t.enviar(origem), "Download/Controle do Celular/D'água 1 (1).txt")
            self.assertEqual(copiar.call_args.args[0][0], "push")
            self.assertEqual(self.t.base, ["adb","-s","USB123"])
        self.assertIn("mkdir -p", self.t.shell.call_args_list[0].args[0])
        self.assertIn("mv -n", self.t.shell.call_args_list[-1].args[0])

    def test_progresso(self):
        destino = self.pasta / "teste.txt"
        self.t.tamanho = Mock(return_value=8)
        def executar(cmd, **opcoes):
            self.assertEqual(cmd[:4], ["adb", "-s", "USB123", "pull"])
            processo = Mock(returncode=0)
            processo.poll.side_effect = [None, None, 0]
            def passo(timeout):
                with open(cmd[-1], "ab") as f:
                    f.write(b"abcd")
                raise subprocess.TimeoutExpired(cmd, timeout)
            processo.wait.side_effect = passo
            return nullcontext(processo)
        with patch("transferencias.subprocess.Popen", executar):
            self.t.receber("/sdcard/teste.txt", destino)
        self.assertIn((4, 8), self.eventos)
        self.assertEqual(self.eventos[-1], (8, 8))
        self.assertEqual(destino.read_bytes(), b"abcdabcd")

    def test_interrupcao(self):
        destino = self.pasta / "teste.txt"
        destino.write_bytes(b"original")
        self.t.tamanho = Mock(return_value=20)
        def interromper(args, medir, total):
            Path(args[2]).write_bytes(b"abc")
        self.t.copiar = interromper
        with self.assertRaises(OSError):
            self.t.receber("/sdcard/teste.txt", destino)
        self.assertEqual(destino.read_bytes(), b"original")
        self.assertEqual(list(self.pasta.iterdir()), [destino])

    def test_pasta_repetida(self):
        (self.pasta / "Fotos").mkdir()
        self.t.tamanho = Mock(return_value=4)
        def copiar(args, medir, total):
            Path(args[2]).mkdir()
            (Path(args[2]) / "a.txt").write_bytes(b"abcd")
            self.assertEqual(medir(), 4)
        self.t.copiar = copiar
        self.t.receber("/sdcard/Fotos/", self.pasta, True)
        self.assertEqual((self.pasta / "Fotos (1)" / "a.txt").read_bytes(), b"abcd")


if __name__ == "__main__":
    unittest.main()
