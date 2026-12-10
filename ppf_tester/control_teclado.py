"""Control del estilo del teclado Yamaha (PSR-S y similares) por USB-MIDI.

Mensajes exclusivos de Yamaha que el teclado entiende mientras está conectado:
  Start / Stop del estilo   F0 43 60 7A F7 / F0 43 60 7D F7
  Sección (Section Control) F0 43 7E 00 ss 7F F7
  Tempo                     F0 43 7E 01 t4 t3 t2 t1 F7  (microsegundos por negra, en grupos de 7 bits)

Incluye el repertorio (canciones con su tempo, sección de inicio y el registro que usan).
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field

START = bytes([0xF0, 0x43, 0x60, 0x7A, 0xF7])
STOP = bytes([0xF0, 0x43, 0x60, 0x7D, 0xF7])

SECCIONES = {
    "Intro A": 0x00, "Intro B": 0x01, "Intro C": 0x02,
    "Main A": 0x08, "Main B": 0x09, "Main C": 0x0A, "Main D": 0x0B,
    "Fill In AA": 0x10, "Fill In BB": 0x11, "Fill In CC": 0x12, "Fill In DD": 0x13,
    "Break": 0x18,
    "Ending A": 0x20, "Ending B": 0x21, "Ending C": 0x22,
}
INTROS = ["Intro A", "Intro B", "Intro C"]
MAINS = ["Main A", "Main B", "Main C", "Main D"]
ENDINGS = ["Ending A", "Ending B", "Ending C"]
TEMPO_MIN, TEMPO_MAX = 30, 300


def seccion(nombre: str) -> bytes:
    return bytes([0xF0, 0x43, 0x7E, 0x00, SECCIONES[nombre], 0x7F, 0xF7])


def tempo(bpm: float) -> bytes:
    bpm = max(TEMPO_MIN, min(TEMPO_MAX, bpm))
    us = int(round(60_000_000 / bpm))
    return bytes([0xF0, 0x43, 0x7E, 0x01, (us >> 21) & 0x7F, (us >> 14) & 0x7F, (us >> 7) & 0x7F, us & 0x7F, 0xF7])


def fill_de(main: str) -> str:
    """Fill del Main que suena (Main B -> Fill In BB)."""
    letra = main[-1]
    return f"Fill In {letra}{letra}"


class Controlador:
    """Lleva el estado (sonando, sección, tempo) y envía los mensajes.
    `enviar(bytes)` es la función que manda un SysEx al teclado (MidiOut.sysex)."""

    def __init__(self, enviar, bpm: int = 100):
        self.enviar = enviar
        self.sonando = False
        self.seccion = "Main A"          # sección en curso (o la que arrancará)
        self.main = "Main A"             # Main al que vuelven los Fill/Break/Intro
        self.bpm = bpm

    def start(self):
        self.enviar(START)
        self.sonando = True

    def stop(self):
        self.enviar(STOP)
        self.sonando = False
        if self.seccion not in MAINS and self.seccion not in INTROS:
            self.seccion = self.main

    def start_stop(self):
        self.stop() if self.sonando else self.start()

    def pulsar(self, nombre: str):
        """Botón de sección como en el panel del teclado."""
        if nombre == "Fill":
            nombre = fill_de(self.main)
        self.enviar(seccion(nombre))
        if nombre in MAINS:
            self.main = nombre
        self.seccion = nombre
        if nombre in ENDINGS and self.sonando:
            self.sonando = False         # el teclado se detiene solo al terminar el Ending

    def tempo(self, bpm: float):
        self.bpm = int(round(max(TEMPO_MIN, min(TEMPO_MAX, bpm))))
        self.enviar(tempo(self.bpm))

    def sincronizar(self, status: int):
        """Mensajes de tiempo real que manda el teclado si se usan sus propios botones (con MIDI Clock activado)."""
        if status in (0xFA, 0xFB):
            self.sonando = True
        elif status == 0xFC:
            self.sonando = False


class Tap:
    """Tap tempo: promedio de los últimos golpes (se reinicia tras 2 s sin tocar)."""

    def __init__(self):
        self.t: list[float] = []

    def golpe(self, ahora: float | None = None) -> int | None:
        ahora = time.monotonic() if ahora is None else ahora
        if self.t and ahora - self.t[-1] > 2.0:
            self.t = []
        self.t = (self.t + [ahora])[-5:]
        if len(self.t) < 2:
            return None
        dif = [b - a for a, b in zip(self.t, self.t[1:])]
        bpm = 60.0 / (sum(dif) / len(dif))
        return int(round(max(TEMPO_MIN, min(TEMPO_MAX, bpm))))


# ------------------------------------------------------------------ repertorio
@dataclass
class Cancion:
    nombre: str
    bpm: int = 100
    inicio: str = "Intro A"              # sección con la que arranca (Intro o Main)
    registro: str = ""                   # recordatorio: banco y botón de registro, estilo…
    notas: str = ""


@dataclass
class Repertorio:
    canciones: list[Cancion] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps({"version": 1, "canciones": [asdict(c) for c in self.canciones]}, ensure_ascii=False, indent=1)

    @classmethod
    def from_json(cls, texto: str) -> "Repertorio":
        d = json.loads(texto)
        if not isinstance(d, dict) or not isinstance(d.get("canciones", []), list):
            raise ValueError("repertorio con formato desconocido")
        campos = set(Cancion.__dataclass_fields__)
        out = []
        for c in d.get("canciones", []):
            if not isinstance(c, dict):
                continue                               # entrada dañada: se salta, el resto se conserva
            c = {k: (v if k == "bpm" else str(v)) for k, v in c.items() if k in campos and v is not None}
            if c.get("nombre"):
                try:
                    bpm = int(float(c.get("bpm", 100)))
                except (TypeError, ValueError):
                    bpm = 100
                c["bpm"] = max(TEMPO_MIN, min(TEMPO_MAX, bpm))
                if c.get("inicio") not in INTROS + MAINS:
                    c["inicio"] = "Intro A"
                out.append(Cancion(**c))
        return cls(out)


def ruta_repertorio() -> str:
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "PPF Tester", "repertorio.json")


def cargar_repertorio(ruta: str | None = None) -> Repertorio:
    ruta = ruta or ruta_repertorio()
    if not os.path.exists(ruta):
        return Repertorio()
    try:
        with open(ruta, encoding="utf-8") as f:
            return Repertorio.from_json(f.read())
    except (OSError, ValueError, TypeError, AttributeError):
        # archivo dañado: se guarda una copia antes de que el siguiente guardado lo reemplace
        try:
            import shutil
            shutil.copyfile(ruta, ruta + ".bak")
        except OSError:
            pass
        return Repertorio()


def guardar_repertorio(rep: Repertorio, ruta: str | None = None) -> None:
    ruta = ruta or ruta_repertorio()
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(rep.to_json())
    os.replace(tmp, ruta)
