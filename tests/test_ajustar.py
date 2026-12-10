"""Pruebas de «que entre en el teclado»: mono, 22 kHz con loops sin clic y el plan completo."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ppf_tester"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ajustar as AJ  # noqa: E402
import contenido as C  # noqa: E402
import motor  # noqa: E402
import ppf_format as P  # noqa: E402
from test_v5 import SR, Base  # noqa: E402


def pack_sonido(kit_path):
    """El kit de prueba convertido en un «sonido» (UNIVERSAL) con zonas estéreo izquierda/derecha."""
    p = P.load_pack(kit_path)
    r = next(x for x in p.resources if x.ext == "uvf")
    r.set(b"FBIN", r.get(b"FBIN").replace(b"<voiceType>DRUM_KIT</voiceType>", b"<voiceType>UNIVERSAL</voiceType>", 1))
    return P.load_pack_bytes(p.to_bytes(), "sonido.ppf")


class Piezas(unittest.TestCase):
    def test_remuestrear_conserva_el_tono(self):
        t = np.arange(SR) / SR
        x = np.sin(2 * np.pi * 1000 * t)[:, None] * 0.5
        y = AJ._remuestrear(x, SR // 2)
        self.assertEqual(len(y), SR // 2)
        f = np.fft.rfftfreq(len(y), 2 / SR)
        self.assertAlmostEqual(f[np.argmax(np.abs(np.fft.rfft(y[:, 0])))], 1000, delta=3)

    def test_empalme_sin_clic(self):
        sr = 22050
        n = np.arange(4000)
        y = np.sin(2 * np.pi * n / 97.3)[:, None]       # el loop no cae en un ciclo exacto: habría clic
        ls, le = 1000, 3000
        z = AJ.empalmar_loop(y, ls, le, sr)
        seq = lambda s: np.concatenate([s[le - 40:le, 0], s[ls:ls + 40, 0]])  # noqa: E731
        salto = lambda s: np.abs(np.diff(seq(s), 2))[38]  # noqa: E731
        self.assertGreater(salto(y), 0.05)
        self.assertLess(salto(z), 0.01)
        self.assertEqual(z[le, 0], z[ls, 0])


class Plan(Base):
    def test_ya_cabe_no_toca_nada(self):
        p = P.load_pack(self.kit_path)
        r = AJ.ajustar(p, 32.0)
        self.assertTrue(r.cabe)
        self.assertEqual(r.pasos, [])
        self.assertIn("ya cabe", AJ.texto(r))

    def test_reduce_un_sonido(self):
        p = pack_sonido(self.kit_path)
        v = p.voices[0]
        self.assertFalse(C.es_kit(v))
        zonas0 = len(list(v.zones()))
        mb0 = AJ.mb(p)
        r = AJ.ajustar(p, mb0 * 0.3 + AJ.MARGEN_MB)          # obliga a usar todos los pasos
        acciones = {x.accion for x in r.pasos}
        self.assertIn("mono", acciones)
        self.assertIn("22 kHz", acciones)
        self.assertLess(r.mb1, mb0 * 0.5)
        q = P.load_pack_bytes(p.to_bytes(), "x")
        self.assertEqual(q.errors, [])
        vq = q.voices[0]
        self.assertEqual(len(list(vq.zones())), zonas0)          # ninguna tecla menos
        # ninguna zona queda con dos muestras distintas (las que ya usaban la misma para L y R no ocupan más)
        self.assertTrue(all(len({s.wave_uid for s in kb.samples}) == 1 for _, kb, *_r in vq.zones()))
        self.assertTrue(any(kb.samples[0].position == "MONO" for _, kb, *_r in vq.zones()))
        self.assertTrue(all(abs(w.rate - 22050) < 30 for w in q.waves.values()))
        self.assertIn("<samplingFrequency>22050", vq.xml_bytes.decode())
        self.assertIn("<maxSampleCount>1</maxSampleCount>", vq.xml_bytes.decode())
        e = motor.Engine(q, vq)                                   # sigue sonando
        n = next(iter(vq.zones()))[2]
        self.assertGreater(np.abs(e.render(n, 100)[0]).max(), 0.01)

    def test_nota_que_usa_parte_del_archivo(self):
        """Algunas notas solo suenan hasta 'sampleSize' (menos que el archivo entero): al bajar a 22 kHz esa
        parte se escala igual que el audio y el final del loop no queda fuera de lo que suena."""
        import re
        p = pack_sonido(self.kit_path)
        r = next(x for x in p.resources if x.ext == "uvf")
        xml = r.get(b"FBIN").decode()
        w0 = None

        def acortar(m):
            nonlocal w0
            b = m.group(0)
            u = re.search(r"<waveFilePath>([0-9a-f]{40})<", b).group(1)
            fr = p.waves[u].frames
            if w0 is None:
                w0 = u
            corto = fr * 3 // 4
            b = re.sub(r"<sampleSize>\d+<", f"<sampleSize>{corto + 4}<", b)
            b = re.sub(r"<loopEndPoint>\d+<", f"<loopEndPoint>{corto}<", b)
            return re.sub(r"<loopStartPoint>\d+<", f"<loopStartPoint>{corto // 2}<", b)
        r.set(b"FBIN", re.sub(r'<sample position="[A-Z]+">.*?</sample>', acortar, xml, flags=re.S).encode())
        P.reparse_voices(p)
        AJ.a_22k(p, p.voices[0])
        q = P.load_pack_bytes(p.to_bytes(), "x")
        for m in re.finditer(r'<sample position="[A-Z]+">(.*?)</sample>', q.voices[0].xml_bytes.decode(), re.S):
            b = m.group(1)
            u = re.search(r"<waveFilePath>([0-9a-f]{40})<", b).group(1)
            ss = int(re.search(r"<sampleSize>(\d+)<", b).group(1))
            le = int(re.search(r"<loopEndPoint>(\d+)<", b).group(1))
            self.assertLessEqual(le, ss)
            self.assertAlmostEqual(ss / q.waves[u].frames, 0.75, delta=0.01)

    def test_no_toca_muestras_compartidas(self):
        """Si otra voz usa la misma muestra, no se cambia (cambiaría también la otra voz)."""
        from test_contenido import pack_mixto
        from test_estilos import sty_sintetico
        p, _ = pack_mixto(self.kit_path, sty_sintetico(os.path.join(self.dir, "aj.sty")))
        piano = next(v for v in p.voices if v.name == "Piano Prueba")
        self.assertEqual(AJ.a_mono(p, piano), 0)
        self.assertEqual(AJ.a_22k(p, piano), 0)


if __name__ == "__main__":
    unittest.main()
