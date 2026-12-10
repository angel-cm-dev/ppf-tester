"""Pruebas de registros (.RGT) dentro del pack: rutas, causas y reparación."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ppf_tester"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ppf_format as P  # noqa: E402
import registros as RG  # noqa: E402
from test_contenido import pack_mixto  # noqa: E402
from test_estilos import sty_sintetico  # noqa: E402
from test_v5 import Base  # noqa: E402


class Registros(Base):
    def _pack(self, rgt: bytes):
        p, _ = pack_mixto(self.kit_path, sty_sintetico(os.path.join(self.dir, "r.sty")))
        reg = next(r for r in p.resources if r.ext == "RGT")
        reg.set(b"FBIN", rgt)
        return P.load_pack_bytes(p.to_bytes(), "x")

    def test_reparar(self):
        p0 = self._pack(b"")
        titulo, piano = p0.title, next(v for v in p0.voices if v.name == "Piano Prueba")
        icono = piano.icon
        rgt = (b"SpfF\x00RGST" + f"C:/VOICE/Expansion/{titulo}/Piano Prueba.S999.vce\x00".encode()
               + f"C:/VOICE/Expansion/{titulo}/Piano Pruebas.S777.vce\x00".encode()
               + b"C:/VOICE/Expansion/Otro Nombre/Bajo Antiguo.S128.vce\x00")
        p = self._pack(rgt)
        self.assertEqual(len(RG.rutas(rgt)), 3)
        causas = [x.causa for x in RG.revisar(p)]
        self.assertTrue(any("ícono" in c for c in causas))
        self.assertFalse(any("se llama" in c for c in causas))
        hechos = RG.reparar(p)
        self.assertTrue(hechos)
        q = P.load_pack_bytes(p.to_bytes(), "x")
        # la ruta a «Otro Nombre» es de otro pack instalado: no se toca ni cambia el título de este
        self.assertEqual(q.title, titulo)
        self.assertFalse(any("Otro Nombre" in x.ruta.texto for x in RG.revisar(p0) + RG.revisar(q)))
        self.assertIn(("Piano Prueba", "S999"), {(v.name, v.icon) for v in q.voices} | {(r.name, (r.get(b"EICO") or b"").decode()) for r in q.resources if r.ext == "uvf"})
        self.assertNotEqual(icono, "S999")
        self.assertEqual(q.errors, [])
        n, data = RG.extraer(q)[0]
        self.assertTrue(n.endswith(".RGT"))
        self.assertEqual(data, rgt)

    def test_titulo_cambiado(self):
        # todas las rutas buscan el pack con otro nombre: el pack recupera ese nombre
        p0 = self._pack(b"")
        rgt = b"SpfF\x00RGST" + b"C:/VOICE/Expansion/Nombre Viejo/Piano Prueba.S999.vce\x00"
        p = self._pack(rgt)
        self.assertTrue(any("se llama" in x.causa for x in RG.revisar(p)))
        RG.reparar(p)
        q = P.load_pack_bytes(p.to_bytes(), "x")
        self.assertEqual(q.title, "Nombre Viejo")
        self.assertNotEqual(p0.title, "Nombre Viejo")

    def test_extraer_nombres_distintos(self):
        p = self._pack(b"SpfF\x00RGST")
        reg = next(r for r in p.resources if r.ext == "RGT")
        p.resources.append(P.Resource(reg.uid[:-1] + "0", "?!", reg.ext, list(reg.chunks)))
        reg.name = "!?"
        nombres = [n for n, _ in RG.extraer(p)]
        self.assertEqual(len(nombres), len(set(n.lower() for n in nombres)))

    def test_sin_registro(self):
        p = P.load_pack(self.kit_path)
        self.assertEqual(RG.revisar(p), [])
        self.assertEqual(RG.extraer(p), [])


if __name__ == "__main__":
    unittest.main()
