"""Pruebas del panel de control: mensajes Yamaha, estado del estilo, tap tempo y repertorio."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ppf_tester"))

import control_teclado as CT  # noqa: E402


class Mensajes(unittest.TestCase):
    def test_start_stop(self):
        self.assertEqual(CT.START.hex(" "), "f0 43 60 7a f7")
        self.assertEqual(CT.STOP.hex(" "), "f0 43 60 7d f7")

    def test_secciones(self):
        self.assertEqual(CT.seccion("Main A").hex(" "), "f0 43 7e 00 08 7f f7")
        self.assertEqual(CT.seccion("Main B")[4], 0x09)
        self.assertEqual(CT.seccion("Ending A")[4], 0x20)
        self.assertEqual(CT.seccion("Fill In CC")[4], 0x12)

    def test_tempo(self):
        m = CT.tempo(120)                                     # 500000 µs por negra
        us = (m[4] << 21) | (m[5] << 14) | (m[6] << 7) | m[7]
        self.assertEqual(us, 500000)
        self.assertEqual(m[:4], bytes([0xF0, 0x43, 0x7E, 0x01]))
        self.assertTrue(all(b < 0x80 for b in m[1:-1]))
        self.assertEqual(CT.tempo(1000), CT.tempo(CT.TEMPO_MAX))


class Estado(unittest.TestCase):
    def setUp(self):
        self.enviados = []
        self.c = CT.Controlador(self.enviados.append)

    def test_flujo(self):
        self.c.pulsar("Intro A")
        self.c.start_stop()
        self.assertTrue(self.c.sonando)
        self.c.pulsar("Main B")
        self.c.pulsar("Fill")
        self.assertEqual(self.enviados[-1], CT.seccion("Fill In BB"))
        self.assertEqual(self.c.main, "Main B")
        self.c.pulsar("Ending A")
        self.assertFalse(self.c.sonando)
        self.assertEqual(self.enviados, [CT.seccion("Intro A"), CT.START, CT.seccion("Main B"),
                                         CT.seccion("Fill In BB"), CT.seccion("Ending A")])

    def test_stop_vuelve_al_main(self):
        self.c.start()
        self.c.pulsar("Break")
        self.c.stop()
        self.assertEqual(self.c.seccion, "Main A")
        self.assertEqual(self.enviados[-1], CT.STOP)

    def test_sincronizar_con_el_teclado(self):
        self.c.sincronizar(0xFA)
        self.assertTrue(self.c.sonando)
        self.c.sincronizar(0xFC)
        self.assertFalse(self.c.sonando)

    def test_tempo_limitado(self):
        self.c.tempo(10)
        self.assertEqual(self.c.bpm, CT.TEMPO_MIN)


class TapTempo(unittest.TestCase):
    def test_tap(self):
        t = CT.Tap()
        self.assertIsNone(t.golpe(0.0))
        for i in range(1, 4):
            bpm = t.golpe(i * 0.5)
        self.assertEqual(bpm, 120)
        self.assertIsNone(t.golpe(10.0))                    # pausa larga: empieza de nuevo


class RepertorioArchivo(unittest.TestCase):
    def test_guardar_y_cargar(self):
        rep = CT.Repertorio([CT.Cancion("Way Maker", 68, "Intro B", "Banco 1 · botón 2", "tono E"),
                             CT.Cancion("Oceans", 66)])
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "sub", "rep.json")
            CT.guardar_repertorio(rep, ruta)
            otro = CT.cargar_repertorio(ruta)
        self.assertEqual(otro, rep)

    def test_archivo_danado_o_valores_raros(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(CT.cargar_repertorio(os.path.join(d, "no.json")).canciones, [])
        rep = CT.Repertorio.from_json('{"canciones": [{"nombre": "X", "bpm": 900, "inicio": "Raro", "extra": 1},'
                                      ' {"nombre": ""}]}')
        self.assertEqual(rep.canciones, [CT.Cancion("X", CT.TEMPO_MAX, "Intro A")])


if __name__ == "__main__":
    unittest.main()
