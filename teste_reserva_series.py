import unittest
from reserva_series import Monitor, NIVEIS, opcoes

FALHA = b"VERBOSE: [Audio] Buffering: target=12480 avg=0 cur=0 compensation=0 (underflow=2400)"
QUADROS = b"INFO: 24 fps (+5 frames skipped)"


class Reserva(unittest.TestCase):
    def test_falhas_repetidas(self):
        m = Monitor(0, 0)
        self.assertFalse(m.registrar(FALHA, 21))
        self.assertFalse(m.registrar(QUADROS, 21.1))
        self.assertFalse(m.registrar(QUADROS, 25))
        self.assertTrue(m.registrar(FALHA, 28))
        for t in range(29, 116):
            self.assertFalse(m.registrar(FALHA, t))

    def test_inicio_e_falhas_isoladas(self):
        m = Monitor(0, 0)
        for t in range(20):
            self.assertFalse(m.registrar(FALHA, t))
        for t in range(20, 150):
            self.assertFalse(m.registrar(b"INFO: 24 fps", t))
            self.assertFalse(m.registrar(b"underflow=0", t))
        for t in range(150, 500, 40):
            self.assertFalse(m.registrar(QUADROS, t))

    def test_reservas(self):
        for nivel, ms in enumerate(NIVEIS):
            self.assertIn(f"--video-buffer={ms}", opcoes(nivel, True))
            self.assertIn(f"--audio-buffer={ms-40}", opcoes(nivel, True))
            self.assertFalse(any("audio" in x for x in opcoes(nivel, False)))
