import unittest
from array import array
from amplificador import amplificar


class TesteGanho(unittest.TestCase):
    def test_niveis_e_estereo(self):
        entrada = array("f", [0.125, -0.25] * 512).tobytes()
        for ganho in (1, 1.5, 2, 3):
            saida = array("f", amplificar(entrada, ganho))
            self.assertEqual(saida, array("f", [0.125 * ganho, -0.25 * ganho] * 512))

    def test_picos(self):
        entrada = array("f", [-1, -0.9, 0, 0.9, 1]).tobytes()
        self.assertEqual(amplificar(entrada, 1), entrada)
        saida = list(array("f", amplificar(entrada, 3)))
        self.assertLess(max(map(abs, saida)), 0.98)
        self.assertEqual(saida, sorted(saida))
        self.assertEqual(saida[0], -saida[-1])
        self.assertEqual(saida[2], 0)


if __name__ == "__main__":
    unittest.main()
