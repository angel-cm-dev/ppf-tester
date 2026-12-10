"""Pruebas de «MIDI a estilo»: lectura del MIDI, partes, secciones, transporte a Do y bloque CASM (SFF1)."""
import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ppf_tester"))

import crear_estilo as CE  # noqa: E402
import estilos as E  # noqa: E402

PPQ = 480
C = PPQ * 4


def _vlq(n):
    b = [n & 0x7F]
    n >>= 7
    while n:
        b.insert(0, (n & 0x7F) | 0x80)
        n >>= 7
    return bytes(b)


def midi_cancion(path, marcadores=False):
    """16 compases en Sol mayor: Sol-Mim-Do-Re7 (x4). Batería (canal 10), bajo (2), piano (1) y cuerdas (3).
    El compás 7 tiene un redoble de toms y en el 11 calla la batería."""
    acordes = [(43, (55, 59, 62)), (40, (52, 55, 59)), (36, (48, 52, 55)), (38, (50, 54, 57, 60))]
    ev = [(0, b"\xff\x51\x03" + (500000).to_bytes(3, "big")), (0, b"\xff\x58\x04\x04\x02\x18\x08"),
          (0, bytes([0xC1, 33])), (0, bytes([0xC0, 0])), (0, bytes([0xC2, 48]))]
    for c in range(16):
        t = c * C
        bajo, triada = acordes[c % 4]
        if marcadores and c in (0, 4, 8, 9):
            nombre = {0: "Intro A", 4: "Main A", 8: "Fill In AA", 9: "Ending A"}[c].encode()
            ev.append((t, b"\xff\x06" + _vlq(len(nombre)) + nombre))
        ev += [(t, bytes([0x91, bajo, 100])), (t + C - 10, bytes([0x81, bajo, 0]))]
        for n in triada:
            ev += [(t, bytes([0x90, n, 80])), (t + C - 10, bytes([0x80, n, 0]))]
            ev += [(t, bytes([0x92, n + 12, 60])), (t + C - 10, bytes([0x82, n + 12, 0]))]
        if c != 10:
            for k in range(4):
                tk = t + k * PPQ
                ev += [(tk, bytes([0x99, 36 if k % 2 == 0 else 38, 110])), (tk + 60, bytes([0x89, 36 if k % 2 == 0 else 38, 0]))]
                ev += [(tk, bytes([0x99, 42, 80])), (tk + 60, bytes([0x89, 42, 0]))]
        if c == 7:
            for k in range(8):
                tk = t + k * PPQ // 2
                ev += [(tk, bytes([0x99, (48, 45, 43, 41)[k // 2], 100])), (tk + 60, bytes([0x89, (48, 45, 43, 41)[k // 2], 0]))]
    ev.append((16 * C, b"\xff\x2f\x00"))
    ev.sort(key=lambda e: e[0])
    trk, prev = b"", 0
    for tk, d in ev:
        trk += _vlq(tk - prev) + d
        prev = tk
    with open(path, "wb") as f:
        f.write(b"MThd" + struct.pack(">IHHH", 6, 0, 1, PPQ) + b"MTrk" + struct.pack(">I", len(trk)) + trk)
    return path


class MidiAEstilo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="ppf_sty_")
        cls.mid = midi_cancion(os.path.join(cls.dir, "cancion.mid"))

    def leer(self, p=None):
        with open(p or self.mid, "rb") as f:
            return CE.leer_midi(f.read(), "cancion")

    def test_lectura_y_partes(self):
        m = self.leer()
        self.assertEqual(m.compases, 16)
        self.assertAlmostEqual(m.tempo, 120, delta=0.5)
        partes = CE.asignar_partes(m)
        self.assertEqual(partes[9], "Rhythm2")
        self.assertEqual(partes[1], "Bass")
        self.assertEqual(partes[2], "Pad")              # cuerdas
        self.assertEqual(partes[0], "Chord1")           # piano con acordes
        self.assertEqual(CE.acordes_por_compas(m, partes)[:4], ["Sol", "Mim", "Do", "Re7"])

    def test_propuesta_y_estilo(self):
        m = self.leer()
        partes = CE.asignar_partes(m)
        secs, fijos = CE.propuesta_cancion(m, partes)
        self.assertTrue(all(c % 4 == 0 for c in CE.compases_de(secs["Main A"])))     # compases en Sol
        self.assertEqual(secs["Fill In AA"], [7])                                     # el redoble
        self.assertEqual(secs["Fill In BA"], [10])                                    # calla la batería
        self.assertEqual(fijos["Intro A"], (7, "maj"))
        out = os.path.join(self.dir, "estilo.sty")
        r = CE.crear(m, partes, secs, out, nombre="Prueba", acordes=fijos)
        est = E.leer(out)
        self.assertIn("Main A", est.secciones)
        self.assertGreater(sum(est.notas().values()), 0)
        # todo pasado a Do: el bajo del Main toca Do (Sol - 7 o + 5 semitonos)
        m2 = CE.leer_midi(open(out, "rb").read(), "x")
        t = next(t for t, x in m2.marcas if x == "Main A")
        bajos = {n % 12 for t0, t1, ch, n, v in m2.notas if ch == 10 and t <= t0 < t + m2.ticks_compas}
        self.assertEqual(bajos, {0})
        casm = CE.leer_casm(open(out, "rb").read())
        self.assertTrue(casm)
        tabs = {t[9]: t for secs_, tabs_ in casm for t in tabs_}
        self.assertEqual((tabs[9][20], tabs[9][21]), (1, 0))      # batería: no se transporta
        self.assertEqual((tabs[10][20], tabs[10][21]), (0, 3))    # bajo: sigue la fundamental
        self.assertEqual(tabs[11][21], 2)                         # acordes
        self.assertTrue(all(len(t) == 27 for t in tabs.values()))
        self.assertEqual(r.avisos, [])

    def test_compases_sueltos_no_se_pisan(self):
        """Al juntar compases sueltos, una nota larga no sigue sonando encima del siguiente."""
        m = self.leer()
        partes = CE.asignar_partes(m)
        out = os.path.join(self.dir, "sueltos.sty")
        CE.crear(m, partes, {"Main A": [0, 8]}, out)
        m2 = CE.leer_midi(open(out, "rb").read(), "x")
        t = next(t for t, x in m2.marcas if x == "Main A")
        tc = m2.ticks_compas
        self.assertFalse([n for n in m2.notas if n[2] != 9 and t <= n[0] < t + tc and n[1] > t + tc])

    def test_marcadores(self):
        p = midi_cancion(os.path.join(self.dir, "patrones.mid"), marcadores=True)
        m = self.leer(p)
        secs, fijos = CE.propuesta_cancion(m, CE.asignar_partes(m))
        self.assertEqual(CE.compases_de(secs["Main A"]), [4, 5, 6, 7])
        self.assertEqual(CE.compases_de(secs["Fill In AA"]), [8])
        self.assertEqual(fijos, {})

    def test_texto_compases(self):
        self.assertEqual(CE.leer_compases("5-8, 12"), [4, 5, 6, 7, 11])
        self.assertEqual(CE.texto_compases([4, 5, 6, 7]), "5-8")
        self.assertEqual(CE.texto_compases([17, 60]), "18, 61")
        with self.assertRaises(ValueError):
            CE.leer_compases("0")

    def test_no_es_midi(self):
        with self.assertRaises(CE.ErrorMidi):
            CE.leer_midi(b"RIFF....", "x")


if __name__ == "__main__":
    unittest.main()
