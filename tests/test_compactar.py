"""Pruebas de «compactar»: recorte de colas, muestras repetidas y uso dentro de «Mejorar kit»."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ppf_tester"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import compactar as K  # noqa: E402
import mejora as Mj  # noqa: E402
import ppf_format as P  # noqa: E402
from test_v5 import SR, Base  # noqa: E402


def _golpe_con_cola(seg=3.0, decae=6.0):
    t = np.arange(int(SR * seg)) / SR
    x = np.sin(2 * np.pi * 180 * t) * np.exp(-t * decae)
    return np.stack([x, x * 0.9], axis=1) * 0.8


class Recorte(unittest.TestCase):
    def test_recorta_cola(self):
        x = _golpe_con_cola()
        y = K.recortar(x, SR, "bombo", "media")
        self.assertLess(len(y), len(x))
        self.assertLessEqual(len(y), int(SR * K.LARGO["bombo"]) + 1)
        self.assertLess(np.abs(y[-10:]).max(), 1e-3)          # termina con fundido
        np.testing.assert_allclose(y[:1000], x[:1000])         # el ataque no cambia
        f = K.recortar(x, SR, "bombo", "fuerte")
        s = K.recortar(x, SR, "bombo", "suave")
        self.assertLessEqual(len(f), len(y))
        self.assertGreaterEqual(len(s), len(y))

    def test_no_toca_lo_corto(self):
        x = _golpe_con_cola(0.15, 40)
        self.assertIs(K.recortar(x, SR, "caja", "media"), x)


class Kit(Base):
    def test_compactar_kit(self):
        pack = P.load_pack(self.kit_path)
        cambios, mb0, mb1 = K.compactar(pack, K.OpcionesCompactar("fuerte"))
        self.assertLessEqual(mb1, mb0)
        q = P.load_pack_bytes(pack.to_bytes(), "x")
        self.assertEqual(q.errors, [])
        self.assertTrue(q.voices[0].zones)

    def test_duplicados(self):
        pack = P.load_pack(self.kit_path)
        uids = list(K._uso(pack))
        self.assertGreater(len(uids), 1)
        a, b = pack.waves[uids[0]], pack.waves[uids[1]]
        # la segunda muestra pasa a tener el mismo audio que la primera
        import copy
        w = copy.copy(b)
        w.samples, w.frames, w.channels = a.samples.copy(), a.frames, a.channels
        P.replace_wave(pack, uids[1], w)
        P.reparse_voices(pack)
        n0 = len(pack.waves)
        res = K.unir_duplicados(pack)
        self.assertEqual(len(res), 1)
        self.assertEqual(len(pack.waves), n0 - 1)
        self.assertEqual(P.load_pack_bytes(pack.to_bytes(), "x").errors, [])

    def test_mejorar_con_compactar(self):
        pack = P.load_pack(self.kit_path)
        op = Mj.OpcionesMejora(capas="0", compactar="media")
        filas, avisos, mb0, mb1 = Mj.mejorar(pack, op)
        self.assertLessEqual(mb1, mb0)
        self.assertEqual(P.load_pack_bytes(pack.to_bytes(), "x").errors, [])


if __name__ == "__main__":
    unittest.main()
