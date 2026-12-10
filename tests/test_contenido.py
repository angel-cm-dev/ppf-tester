"""Pruebas de «contenido del pack»: kits de batería, sonidos, voces de teclados anteriores y estilos."""
import hashlib
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ppf_tester"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import compactar as K  # noqa: E402
import contenido as C  # noqa: E402
import estilos as E  # noqa: E402
import mejora as Mj  # noqa: E402
import ppf_format as P  # noqa: E402
from test_estilos import sty_sintetico  # noqa: E402
from test_v5 import Base  # noqa: E402


def _recurso(uid, nombre, ext, fbin, icono=b""):
    chunks = [(b"EUID", uid.encode()), (b"ETIT", nombre.encode()), (b"EEXT", ext.encode())]
    if icono:
        chunks.append((b"EICO", icono))
    return P.Resource(uid, nombre, ext, chunks + [(b"FBIN", fbin)])


def pack_mixto(kit_path, sty_path):
    """Un kit + el mismo kit como «sonido» (UNIVERSAL) + una voz EKB_LEGACY con una muestra comprimida
    + un estilo y un registro, como los packs que convierten voces de otros teclados."""
    pack = P.load_pack(kit_path)
    kit = next(r for r in pack.resources if r.ext == "uvf")
    xml = kit.get(b"FBIN").decode("utf-8").replace("<voiceType>DRUM_KIT</voiceType>", "<voiceType>UNIVERSAL</voiceType>", 1)
    pack.resources.append(_recurso("{11111111-2222-3333-4444-555555555555}", "Piano Prueba", "uvf", xml.encode(), b"S001"))
    # muestra comprimida (formato WXC de teclados anteriores)
    cuerpo = b"YTWV" + b"APCp" + struct.pack(">I", 36) + b"\0" * 36 + b"WXC1" + struct.pack(">I", 64) + b"\x11" * 64
    fbin = b"FORM" + struct.pack(">I", len(cuerpo)) + cuerpo
    cuid = hashlib.sha1(fbin).hexdigest()
    pack.resources.append(_recurso(cuid, "wavefile_1 001", "APCp", fbin))
    ekb = (f'<?xml version="1.0" encoding="UTF-8"?><uvf:voiceData xmlns:uvf="http://www.yamaha.com/uvf">'
           f'<voiceType>EKB_LEGACY</voiceType><voiceCommon></voiceCommon>'
           f'<keybank><sample position="MONO"><waveFile>{cuid}</waveFile><waveType>WXC</waveType></sample></keybank>'
           f'</uvf:voiceData>')
    pack.resources.append(_recurso("{99999999-2222-3333-4444-555555555555}", "Bajo Antiguo", "uvf", ekb.encode(), b"S128"))
    with open(sty_path, "rb") as f:
        pack.resources.append(_recurso("{aaaaaaaa-2222-3333-4444-555555555555}", "M I   E S T I L O", "sty", f.read()))
    pack.resources.append(_recurso("{bbbbbbbb-2222-3333-4444-555555555555}", "Mi registro", "RGT", b"SpfF" + b"\0" * 40))
    return P.load_pack_bytes(pack.to_bytes(), "mixto.ppf"), cuid


class Contenido(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sty = sty_sintetico(os.path.join(cls.dir, "c.sty"))
        cls.mixto, cls.cuid = pack_mixto(cls.kit_path, cls.sty)

    def test_kit_solo(self):
        c = C.analizar(P.load_pack(self.kit_path))
        self.assertEqual((len(c.kits), len(c.sonidos), len(c.estilos)), (1, 0, 0))
        self.assertEqual(C.resumen(c), "1 kit de batería")

    def test_pack_mixto(self):
        p = self.mixto
        self.assertEqual(p.errors, [])                      # la muestra comprimida no es un error
        self.assertIn(self.cuid, p.comprimidas)
        c = C.analizar(p)
        self.assertEqual(len(c.kits), 1)
        self.assertEqual(len(c.sonidos), 2)                 # el piano y la voz antigua
        antigua = next(v for v in c.voces if v.tipo == "EKB_LEGACY")
        self.assertFalse(antigua.reproducible)
        self.assertEqual(antigua.muestras, 1)
        self.assertEqual(len(c.estilos), 1)
        self.assertEqual(c.estilos[0].nombre, "MI ESTILO")  # nombre con espacios entre letras, limpio
        self.assertEqual(len(c.registros), 1)
        self.assertEqual(C.resumen(c), "1 kit de batería · 2 sonidos · 1 estilo · 1 registro")
        self.assertIn("Bajo Antiguo", C.texto(c))

    def test_estilo_del_pack(self):
        c = C.analizar(self.mixto)
        nombre, data = C.estilo_bytes(self.mixto, c.estilos[0].indice)
        est = E.leer_bytes(data, nombre + ".sty")
        self.assertIn("Main A", est.secciones)

    def test_no_borra_muestras_comprimidas(self):
        """Mejorar y compactar conservan las muestras de las voces antiguas y no tocan los sonidos."""
        import copy
        p = copy.deepcopy(self.mixto)
        n0 = len(p.resources)
        piano = next(v for v in p.voices if v.name == "Piano Prueba")
        Mj.mejorar(p, Mj.OpcionesMejora(capas="0", compactar="fuerte"))
        self.assertEqual(len([r for r in p.resources if r.ext == "APCp" and r.uid == self.cuid]), 1)
        q = P.load_pack_bytes(p.to_bytes(), "x")
        self.assertEqual(q.errors, [])
        self.assertIn(self.cuid, q.comprimidas)
        self.assertGreaterEqual(len(q.resources), n0 - 0)
        self.assertEqual(C.resumen(C.analizar(q)), "1 kit de batería · 2 sonidos · 1 estilo · 1 registro")
        self.assertTrue(piano.name)
        # «compactar» solo recorta muestras que usan únicamente kits
        solo = K._uso(q, solo_kits=True)
        compartidas = {s.wave_uid for v in q.voices if not C.es_kit(v) for _, kb, *_r in v.zones() for s in kb.samples}
        self.assertFalse(set(solo) & compartidas)

    def test_voz_elegida(self):
        """Elegir un sonido: pasa a ser pack.voices[0] para toda la app, pero el archivo no cambia de orden."""
        import copy
        p = copy.deepcopy(self.mixto)
        orden = [v.name for v in p.voices]
        piano = next(v for v in p.voices if v.name == "Piano Prueba")
        P.usar_voz(p, piano.uid)
        self.assertEqual(p.voices[0].name, "Piano Prueba")
        self.assertEqual([v.name for v in P.orden_archivo(p)], orden)
        P.reparse_voices(p)                                   # tras editar, sigue elegida
        self.assertEqual(p.voices[0].name, "Piano Prueba")
        self.assertEqual([v.name for v in P.load_pack_bytes(p.to_bytes(), "x").voices], orden)
        c = C.analizar(p)                                     # el resumen usa el orden del archivo
        self.assertEqual([v.nombre for v in c.voces], orden)
        filas, avisos, mb0, mb1 = Mj.mejorar(p, Mj.OpcionesMejora(compactar="sin_perdida"))
        self.assertTrue(any("es un sonido" in a for a in avisos))
        self.assertEqual(filas, [])


class Ids(Base):
    def test_nuevos_ids(self):
        """Las variantes de un pack necesitan IDs propios para que Expansion Manager no mezcle sus voces."""
        p = P.load_pack(self.kit_path)
        pack0, voz0 = dict(p.top)[b"EUID"], p.voices[0].uid
        muestras = sorted(p.waves)
        P.nuevos_ids(p)
        q = P.load_pack_bytes(p.to_bytes(), "x")
        self.assertNotEqual(dict(q.top)[b"EUID"], pack0)
        self.assertNotEqual(q.voices[0].uid, voz0)
        self.assertEqual(sorted(q.waves), muestras)
        self.assertEqual(q.errors, [])


class MaxMuestras(Base):
    def test_capas_declaran_las_muestras_de_una_capa(self):
        """Con capas de velocidad, maxSampleCount es lo que suena por golpe (1 o 2), no la suma de las capas."""
        import re
        p = P.load_pack(self.kit_path)
        Mj.mejorar(p, Mj.OpcionesMejora(capas="4", presupuesto_mb=50))
        q = P.load_pack_bytes(p.to_bytes(), "x")
        for wf in re.findall(r'<waveform number="\d+">.*?</waveform>', q.voices[0].xml_bytes.decode(), re.S):
            kbs = [k.count("<sample ") for k in re.findall(r"<keybank number=.*?</keybank>", wf, re.S)]
            m = re.search(r"<maxSampleCount>(\d+)<", wf)
            if kbs and m:
                self.assertEqual(int(m.group(1)), max(kbs))
        # y se repara en packs hechos antes
        r = next(x for x in q.resources if x.ext == "uvf")
        r.set(b"FBIN", re.sub(rb"<maxSampleCount>2<", b"<maxSampleCount>8<", r.get(b"FBIN")))
        P.reparse_voices(q)
        self.assertGreater(P.reparar_max_muestras(q), 0)
        self.assertEqual(P.reparar_max_muestras(q), 0)


class SinPerdida(unittest.TestCase):
    def test_solo_quita_silencio_digital(self):
        import numpy as np
        sr = 44100
        t = np.arange(sr) / sr
        sonido = (np.sin(2 * np.pi * 220 * t) * np.exp(-t * 3) * 0.5)[:, None]
        x = np.vstack([sonido, np.zeros((sr * 2, 1)), np.full((10, 1), 1e-6)])     # 2 s de silencio digital
        y = K.recortar(x, sr, "perc", K.SIN_PERDIDA)
        self.assertLess(len(y), len(x) - sr)
        np.testing.assert_array_equal(y[:len(sonido)], sonido)                   # lo que suena, intacto
        self.assertLess(np.abs(x[len(y):]).max(), 10 ** (-90 / 20))              # lo quitado no se oye
        self.assertIs(K.recortar(sonido, sr, "perc", K.SIN_PERDIDA), sonido)   # nada que quitar: no cambia


if __name__ == "__main__":
    unittest.main()


class FormatoNuevo(Base):
    """uvf 1.5: las teclas apuntan a sus muestras con <waveFile> (no <waveFilePath>) y pueden usar muestras de
    otros packs instalados junto a este."""

    def _pack15(self):
        p = P.load_pack(self.kit_path)
        r = next(x for x in p.resources if x.ext == "uvf")
        xml = r.get(b"FBIN").decode().replace("<waveFilePath>", "<waveFile>").replace("</waveFilePath>", "</waveFile>")
        xml = xml.replace('version="1.3"', 'version="1.5"')
        # una tecla apunta a una muestra que está en otro pack
        import re
        xml = re.sub(r"<waveFile>[0-9a-f]{40}</waveFile>", "<waveFile>" + "ab" * 20 + "</waveFile>", xml, count=1)
        r.set(b"FBIN", xml.encode())
        return P.load_pack_bytes(p.to_bytes(), "nuevo.ppf")

    def test_lee_y_toca(self):
        import numpy as np
        import motor
        p = self._pack15()
        v = p.voices[0]
        self.assertTrue(list(v.zones()))
        c = C.analizar(p)
        self.assertEqual(len(c.kits), 1)
        self.assertEqual(c.voces[0].faltan, 1)
        self.assertIn("faltan 1 muestras", C.resumen(c))
        e = motor.Engine(p, v)
        notas = [lo for _e, kb, lo, hi, a, b in v.zones() if all(s.wave_uid in p.waves for s in kb.samples)]
        self.assertGreater(np.abs(e.render(notas[0], 100)[0]).max(), 0.01)

    def test_comprimir_respeta_formato_y_protegidas(self):
        p = self._pack15()
        uids = sorted(p.waves)
        cambios, _a, _b = K.compactar(p, K.OpcionesCompactar(K.SIN_PERDIDA, proteger={uids[0]}))
        self.assertIn(uids[0], p.waves)                     # la protegida sigue igual
        x = p.voices[0].xml_bytes.decode()
        self.assertNotIn("<waveFilePath>", x)               # no mezcla los dos formatos
        q = P.load_pack_bytes(p.to_bytes(), "x")
        self.assertEqual(q.errors, [])
        self.assertEqual(C.analizar(q).voces[0].faltan, 1)  # la de otro pack se sigue esperando
