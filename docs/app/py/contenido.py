"""Qué trae un pack .ppf: kits de batería, sonidos (voces melódicas), voces que usan sonidos internos,
estilos y registros, con la memoria que ocupa cada parte."""
from __future__ import annotations

from dataclasses import dataclass, field

from ppf_format import Pack, Voice

TIPOS_KIT = {"DRUM_KIT", "SFX_KIT"}
EXT_NOMBRE = {"sty": "estilo", "RGT": "registro", "uvf": "voz", "APCp": "muestra", "mid": "canción", "txt": "texto"}


@dataclass
class VozInfo:
    indice: int
    nombre: str
    clase: str          # bateria | sonido | interna
    tipo: str           # voiceType de Yamaha
    teclas: int         # notas con sonido
    muestras: int       # muestras (waves) que usa
    mb: float           # memoria de sus muestras (las compartidas cuentan en cada voz)
    rango: str = ""     # «C1–A2»
    reproducible: bool = True   # False: muestras comprimidas de teclados anteriores (la app no las puede tocar)
    faltan: int = 0             # muestras que usa y no vienen en el pack (están en otros packs)


@dataclass
class Extra:
    indice: int         # posición en pack.resources
    nombre: str
    ext: str
    kb: float


@dataclass
class Contenido:
    voces: list[VozInfo] = field(default_factory=list)
    estilos: list[Extra] = field(default_factory=list)
    registros: list[Extra] = field(default_factory=list)
    otros: list[Extra] = field(default_factory=list)
    mb_total: float = 0.0
    faltan: set = field(default_factory=set)     # muestras que usan sus voces y no vienen en el pack

    @property
    def kits(self) -> list[VozInfo]:
        return [v for v in self.voces if v.clase == "bateria"]

    @property
    def sonidos(self) -> list[VozInfo]:
        return [v for v in self.voces if v.clase == "sonido"]

    @property
    def internas(self) -> list[VozInfo]:
        return [v for v in self.voces if v.clase == "interna"]


def es_kit(v: Voice) -> bool:
    return v.voice_type in TIPOS_KIT


def indice_kit(pack: Pack) -> int:
    """La primera voz que es un kit de batería (o 0 si no hay ninguno)."""
    return next((i for i, v in enumerate(pack.voices) if es_kit(v)), 0)


def _nombre_limpio(n: str) -> str:
    # algunos packs guardan los títulos con espacios entre letras: «F O L K R O C K»
    partes = n.split(" ")
    if len(partes) > 3 and all(len(p) <= 1 for p in partes):
        return "".join(p or " " for p in partes).replace("  ", " ").strip()
    return n.strip()


def analizar(pack: Pack) -> Contenido:
    from ppf_format import note_name, orden_archivo, referencias
    c = Contenido()
    tam = {r.uid: len(r.get(b"FBIN") or b"") for r in pack.resources if r.ext == "APCp"}
    # índices en el orden del archivo (estables aunque se elija otra voz para trabajar)
    for i, v in enumerate(orden_archivo(pack)):
        uids, notas = set(), set()
        for el, kb, lo, hi, vlo, vhi in v.zones():
            notas.update(range(lo, hi + 1))
            uids.update(s.wave_uid for s in kb.samples if s.wave_uid in pack.waves)
        mb = sum(pack.waves[u].frames * pack.waves[u].channels * 2 for u in uids) / 1e6
        # voces de teclados anteriores: muestras comprimidas, referenciadas con <waveFile>
        todas = referencias(v.xml_bytes.decode("utf-8", "replace"))
        comp = todas & pack.comprimidas
        faltan = todas - comp - set(pack.waves)
        mb += sum(tam.get(u, 0) for u in comp) / 1e6
        clase = "bateria" if es_kit(v) else ("sonido" if uids or comp else "interna")
        rango = f"{note_name(min(notas))}–{note_name(max(notas))}" if notas else ""
        c.voces.append(VozInfo(i, v.name, clase, v.voice_type, len(notas), len(uids) + len(comp), round(mb, 3), rango,
                               reproducible=bool(uids) or not comp, faltan=len(faltan)))
        c.faltan |= faltan
    for i, r in enumerate(pack.resources):
        if r.ext in ("uvf", "APCp"):
            continue
        e = Extra(i, _nombre_limpio(r.name), r.ext, round(len(r.get(b"FBIN") or b"") / 1024, 1))
        ext = r.ext.lower()
        (c.estilos if ext == "sty" else c.registros if ext == "rgt" else c.otros).append(e)
    c.mb_total = round((sum(w.frames * w.channels * 2 for w in pack.waves.values())
                        + sum(tam.get(u, 0) for u in pack.comprimidas)) / 1e6, 3)
    return c


def _plural(n: int, uno: str, varios: str) -> str:
    return f"{n} {uno if n == 1 else varios}"


def resumen(c: Contenido) -> str:
    """«1 kit de batería · 21 sonidos · 2 estilos · 1 registro»."""
    partes = []
    if c.kits:
        partes.append(_plural(len(c.kits), "kit de batería", "kits de batería"))
    if c.sonidos:
        partes.append(_plural(len(c.sonidos), "sonido", "sonidos"))
    if c.internas:
        partes.append(_plural(len(c.internas), "voz con sonidos internos", "voces con sonidos internos"))
    if c.estilos:
        partes.append(_plural(len(c.estilos), "estilo", "estilos"))
    if c.registros:
        partes.append(_plural(len(c.registros), "registro", "registros"))
    if c.otros:
        partes.append(_plural(len(c.otros), "archivo más", "archivos más"))
    texto_ = " · ".join(partes) or "Pack vacío"
    if c.faltan:
        texto_ += f" · ⚠ faltan {len(c.faltan)} muestras (están en otros packs)"
    return texto_


def estilo_bytes(pack: Pack, indice: int) -> tuple[str, bytes]:
    """(nombre, datos .sty) de un estilo incluido en el pack."""
    r = pack.resources[indice]
    if r.ext.lower() != "sty":
        raise ValueError("Ese archivo del pack no es un estilo.")
    return _nombre_limpio(r.name), r.get(b"FBIN") or b""


def texto(c: Contenido) -> str:
    """Informe en texto para la línea de comandos."""
    lin = [resumen(c), f"Memoria de muestras: {c.mb_total:.2f} MB", ""]
    if c.faltan:
        lin[-1:] = ["", f"⚠ Sus voces usan {len(c.faltan)} muestras que no vienen en este pack. Expansion Manager las toma de",
                    "  otros packs que instales junto a este; sin ellos, esas teclas quedan mudas.", ""]
    titulos = (("bateria", "Kits de batería"), ("sonido", "Sonidos (voces con muestras)"),
               ("interna", "Voces que usan sonidos internos del teclado (sin muestras)"))
    for clase, tit in titulos:
        vs = [v for v in c.voces if v.clase == clase]
        if not vs:
            continue
        lin.append(f"{tit}: {len(vs)}")
        for v in vs:
            det = f"{v.teclas} teclas, {v.muestras} muestras, {v.mb:.2f} MB" if v.muestras else v.tipo
            if not v.reproducible:
                det = f"{v.muestras} muestras comprimidas, {v.mb:.2f} MB (formato de teclados anteriores)"
            if v.faltan:
                det += f" · faltan {v.faltan} (en otros packs)"
            lin.append(f"  {v.indice + 1:>2}. {v.nombre:<24} {v.rango:<9} {det}")
        lin.append("")
    for lista, tit in ((c.estilos, "Estilos"), (c.registros, "Registros"), (c.otros, "Otros archivos")):
        if lista:
            lin.append(f"{tit}: {len(lista)}")
            lin += [f"  · {e.nombre} ({e.ext}, {e.kb:.0f} KB)" for e in lista]
            lin.append("")
    return "\n".join(lin).rstrip()
