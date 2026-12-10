"""Pruebas del reproductor con todo el acompañamiento: seguir el acorde (NTR/NTT), leer SFF1 y tocar."""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ppf_tester"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import crear_estilo as CE  # noqa: E402
import reproductor_estilo as R  # noqa: E402
from test_crear_estilo import midi_cancion  # noqa: E402


class SeguirAcorde(unittest.TestCase):
    def test_acordes(self):
        acordes = R.Regla(0, 2, 7)
        cmaj7 = [60, 64, 67, 71]
        for root, tipo in ((2, "m"), (7, "7"), (9, "m7"), (11, "dim"), (5, "sus4")):
            pcs = {R.convertir(n, acordes, root, tipo) % 12 for n in cmaj7}
            esperado = {(root + i) % 12 for i in R.TIPOS[tipo]}
            self.assertTrue(pcs <= esperado, (R.nombre(root, tipo), pcs, esperado))

    def test_bajo_y_bateria(self):
        bajo = R.Regla(0, 3, 3, 28, 127, 2, True)
        self.assertEqual(R.convertir(36, bajo, 2, "m"), 38)        # Do -> Re
        self.assertEqual(R.convertir(36, bajo, 9, "m"), 33)        # La está sobre la tecla alta: una octava abajo
        bateria = R.Regla(1, 0, 6)
        self.assertEqual(R.convertir(38, bateria, 7, "7"), 38)     # la batería no cambia

    def test_root_fixed(self):
        """«root fixed»: cada nota va al tono más cercano del acorde nuevo (no salta de octava)."""
        r = R.Regla(1, 2, 7)
        for n in (60, 64, 67):
            m = R.convertir(n, r, 5, "M")                            # Fa mayor
            self.assertLessEqual(abs(m - n), 6)
            self.assertIn((m - 5) % 12, (0, 4, 7))

    def test_detectar(self):
        self.assertEqual(R.detectar_acorde({50, 53, 57}), (2, "m"))
        self.assertEqual(R.detectar_acorde({55, 59, 62, 65}), (7, "7"))
        self.assertEqual(R.detectar_acorde({48}), (0, "M"))
        self.assertIsNone(R.detectar_acorde(set()))


class Tocar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = tempfile.mkdtemp(prefix="ppf_rep_")
        mid = midi_cancion(os.path.join(d, "c.mid"))
        m = CE.leer_midi(open(mid, "rb").read(), "c")
        partes = CE.asignar_partes(m)
        secs, fijos = CE.propuesta_cancion(m, partes)
        cls.sty = os.path.join(d, "c.sty")
        CE.crear(m, partes, secs, cls.sty, acordes=fijos)

    def test_leer_y_tocar(self):
        est = R.leer(open(self.sty, "rb").read(), "c")
        self.assertIn("Main A", est.secciones)
        self.assertTrue(est.inicio)                                     # voces y volúmenes de SInt
        self.assertEqual((est.reglas["Main A"][10].ntr, est.reglas["Main A"][10].ntt), (0, 3))
        enviados, secs = [], []
        r = R.Reproductor(est, lambda st, a, b: enviados.append((st, a, b)), lambda s: secs.append(s), sintetizador_gm=True)
        r.bpm = 600
        r.start("Main A")
        time.sleep(0.25)
        r.acorde(2, "m")                                                # Re menor
        time.sleep(0.4)
        r.pedir("Ending A")
        t = time.time()
        while r.actual is not None and time.time() - t < 10:
            time.sleep(0.02)
        r.stop()
        self.assertEqual(secs[0], "Main A")
        self.assertIn(None, secs)
        ons = [(st, a) for st, a, b in enviados if st & 0xF0 == 0x90 and b > 0]
        self.assertTrue(ons)
        bajos = {a % 12 for st, a in ons if st & 0x0F == 10}
        self.assertIn(2, bajos)                                         # el bajo tocó Re
        self.assertFalse([1 for st, a, b in enviados if st & 0xF0 == 0xB0 and a in (0, 32)])   # sin bancos Yamaha en GM


if __name__ == "__main__":
    unittest.main()
