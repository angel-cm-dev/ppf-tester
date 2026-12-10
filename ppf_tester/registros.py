"""Registros (.RGT) dentro de un pack: comprobar que encuentran sus voces y estilos, y repararlos.

Un registro no guarda «qué pack usar» sino rutas dentro del teclado, por ejemplo
    C:/VOICE/Expansion/ODM 340/Brass&TrbSect.S190.vce
    C:/STYLE/Expansion/ODM 340/MI ESTILO.S716.sty
- «ODM 340» es el nombre (título) del pack: si el pack se llama distinto, el teclado lo instala en otra carpeta.
- Cada voz se guarda como «nombre.ícono.vce»: si la voz cambió de nombre o de ícono, el registro no la encuentra.
"""
from __future__ import annotations

import collections
import difflib
import re
from dataclasses import dataclass

from ppf_format import Pack, reparse_voices

RE_RUTA = re.compile(rb"[A-Z]:/(VOICE|STYLE)/Expansion/([^/\x00]+)/([ -~]+?)\.([A-Z]\d{3})\.(vce|sty)")


@dataclass
class Ruta:
    tipo: str          # VOICE | STYLE
    pack: str          # carpeta (título del pack)
    nombre: str
    icono: str
    ext: str
    veces: int = 1

    @property
    def texto(self) -> str:
        return f"{self.tipo}/Expansion/{self.pack}/{self.nombre}.{self.icono}.{self.ext}"


@dataclass
class Problema:
    ruta: Ruta
    causa: str
    arreglo: str       # lo que hace reparar()


def rutas(data: bytes) -> list[Ruta]:
    vistas: dict[tuple, Ruta] = {}
    for m in RE_RUTA.finditer(data):
        clave = tuple(x.decode("latin-1") for x in m.groups())
        if clave in vistas:
            vistas[clave].veces += 1
        else:
            vistas[clave] = Ruta(*clave)
    return list(vistas.values())


def _registros(pack: Pack):
    return [r for r in pack.resources if r.ext.lower() == "rgt"]


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def revisar(pack: Pack) -> list[Problema]:
    """Rutas de los registros del pack que el teclado no encontraría, con su causa y cómo se arregla."""
    titulo = pack.title
    voces = {(r.name, (r.get(b"EICO") or b"").decode("ascii", "replace")) for r in pack.resources if r.ext == "uvf"}
    estilos = {(r.name, (r.get(b"EICO") or b"").decode("ascii", "replace")) for r in pack.resources if r.ext.lower() == "sty"}
    out: list[Problema] = []
    titulo_avisado = set()
    # nombres que los registros ya usan tal cual: esas voces no se renombran para otra ruta parecida
    todas = [ru for reg in _registros(pack) for ru in rutas(reg.get(b"FBIN") or b"")]
    # carpeta de este pack: la de su título si algún registro la usa; si no, la que más usan los registros
    # (las rutas a otras carpetas son de otros packs instalados y no se tocan)
    carpetas = collections.Counter(ru.pack for ru in todas)
    propia = titulo if titulo in carpetas or not carpetas else carpetas.most_common(1)[0][0]
    pedidos = {ru.nombre for ru in todas if ru.pack == propia}
    for reg in _registros(pack):
        for ru in rutas(reg.get(b"FBIN") or b""):
            if ru.pack != propia:
                continue
            if ru.pack != titulo and ru.pack not in titulo_avisado:
                titulo_avisado.add(ru.pack)
                out.append(Problema(ru, f"el pack se llama «{titulo}» y el registro lo busca como «{ru.pack}»",
                                    f"el pack vuelve a llamarse «{ru.pack}»"))
            lista = voces if ru.tipo == "VOICE" else estilos
            if (ru.nombre, ru.icono) in lista:
                continue
            mismo = [ic for n, ic in lista if n == ru.nombre]
            if mismo:
                out.append(Problema(ru, f"«{ru.nombre}» tiene el ícono {mismo[0]} y el registro la busca con {ru.icono}",
                                    f"«{ru.nombre}» pasa al ícono {ru.icono}"))
                continue
            parecido = _parecido(ru, [(n, ic) for n, ic in lista if n not in pedidos])
            if parecido:
                out.append(Problema(ru, f"no hay «{ru.nombre}»; la más parecida es «{parecido[0]}» ({parecido[1]})",
                                    f"«{parecido[0]}» pasa a llamarse «{ru.nombre}» con el ícono {ru.icono}"))
            else:
                out.append(Problema(ru, f"«{ru.nombre}» no está en el pack", ""))
    return out


def _parecido(ru: Ruta, lista) -> tuple[str, str] | None:
    usados = set()
    cands = [(n, ic) for n, ic in lista if (n, ic) not in usados]
    mejor = max(cands, key=lambda c: difflib.SequenceMatcher(None, _norm(c[0]), _norm(ru.nombre)).ratio(), default=None)
    if mejor and difflib.SequenceMatcher(None, _norm(mejor[0]), _norm(ru.nombre)).ratio() >= 0.75:
        return mejor
    return None


def reparar(pack: Pack) -> list[str]:
    """Ajusta el pack para que sus registros encuentren todo: título, nombre e ícono de las voces y estilos.
    No toca el registro ni el sonido. Devuelve lo que cambió."""
    hechos: list[str] = []
    for pr in revisar(pack):
        ru = pr.ruta
        if pr.arreglo.startswith("el pack vuelve") and pack.title != ru.pack:
            pack.top = [(t, ru.pack.encode("utf-8") if t == b"ETIT" else b) for t, b in pack.top]
            hechos.append(pr.arreglo)
            continue
        if not pr.arreglo or pr.arreglo.startswith("el pack"):
            continue
        ext = "uvf" if ru.tipo == "VOICE" else "sty"
        if "pasa al ícono" in pr.arreglo:
            nombre_actual = ru.nombre
        else:
            nombre_actual = pr.causa.split("«")[2].split("»")[0]
        for r in pack.resources:
            if r.ext.lower() == ext and r.name == nombre_actual:
                r.name = ru.nombre
                r.set(b"ETIT", ru.nombre.encode("utf-8"))
                r.set(b"EICO", ru.icono.encode("ascii"))
                hechos.append(pr.arreglo)
                break
    if hechos:
        reparse_voices(pack)
    return hechos


def extraer(pack: Pack) -> list[tuple[str, bytes]]:
    """[(nombre de archivo, datos)] de los registros del pack, para guardarlos sueltos (.RGT)."""
    out, vistos = [], set()
    for r in _registros(pack):
        base = re.sub(r"[^\w\- .&]", "", r.name).strip() or "Registro"
        nombre, k = base, 2
        while nombre.lower() in vistos:
            nombre, k = f"{base} ({k})", k + 1
        vistos.add(nombre.lower())
        out.append((nombre + ".RGT", r.get(b"FBIN") or b""))
    return out
