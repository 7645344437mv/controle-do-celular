"""Testes sem rede, gravação real ou alterações nos aparelhos cadastrados."""
import unittest
import tempfile
from unittest.mock import Mock
from types import SimpleNamespace

import celulares


class DadosAndroid(unittest.TestCase):
    def test_porta_de_conexao(self):
        servicos = [
            "a _adb-tls-pairing._tcp. 192.0.2.10:45454",
            "b _adb._tcp. 192.0.2.11:5555",
            "c _adb-tls-connect._tcp. 192.0.2.11:47474",
            "d _adb-tls-connect._tcp. 192.0.2.12:98765",
        ]
        self.assertEqual(celulares.portas_anunciadas(servicos), {"192.0.2.11": 47474})

    def test_resumo(self):
        saidas = ["Celular A", "14", "Physical size: 1080x2400\nOverride size: 720x1600",
                  "level: 40\nscale: 50\nstatus: 2"]
        adb = Mock(side_effect=[SimpleNamespace(stdout=s, returncode=0) for s in saidas])
        resumo = celulares.consultar_android(adb, "adb", "usbA")
        for dado in ["Celular A", "Android 14", "720 × 1600", "80%", "carregando"]:
            self.assertIn(dado, resumo)
        for chamada in adb.call_args_list:
            self.assertEqual(chamada.args[0][:3], ["adb", "-s", "usbA"])

    def test_estabilidade(self):
        for amostras, esperado in [([], ""), ([1,2,3], "Estável"), ([4,5,87], "Instável"),
                                   ([None,5,10], "Oscilando"), ([None]*8, "Instável")]:
            self.assertEqual(celulares.classificar_ping(amostras), esperado)

    def test_historico(self):
        with tempfile.TemporaryDirectory() as pasta:
            h = celulares.HistoricoIPs(pasta)
            h.antigo.write_text("192.0.2.1", encoding="utf8")
            dispositivos = [{"ip": "192.0.2.2", "porta": 33333, "nome": "B", "token": "privado"}]
            h.importar(dispositivos)
            self.assertEqual([i["ip"] for i in h.listar()], ["192.0.2.1", "192.0.2.2"])
            self.assertNotIn("privado", h.arquivo.read_text(encoding="utf8"))
            h.registrar("192.0.2.2:45678")
            h.registrar("192.0.2.3:5555", "C")
            h = celulares.HistoricoIPs(pasta)
            self.assertEqual([i["ip"] for i in h.listar()], ["192.0.2.3", "192.0.2.2", "192.0.2.1"])
            self.assertEqual(h.listar()[1]["porta"], 45678)
            self.assertEqual(h.listar()[1]["nome"], "B")
            for item in h.listar():
                h.remover(item["ip"])
            h.importar(dispositivos)
            self.assertEqual(h.listar(), [])

    def test_gravacao(self):
        cmd = celulares.comando_gravacao("scrcpy", "usbA", "Meu vídeo.mp4")
        self.assertIn("--record=Meu vídeo.mp4", cmd)
        self.assertIn("--no-audio", cmd)
        self.assertIn("--no-control", cmd)
        self.assertEqual(cmd[1:3], ["-s", "usbA"])


if __name__ == "__main__":
    unittest.main()
