"""MIDI → estilo Yamaha (.sty, formato SFF1) que sigue los acordes que tocas.

Acepta dos tipos de MIDI:
- Patrones por sección: el MIDI trae marcadores con los nombres de Yamaha (Intro A, Main A, Fill In AA, Ending A…).
- Canción completa: se eligen los compases de cada sección (hay una propuesta automática).

Cada pista del MIDI se asigna a una parte del estilo (canales 9-16: Rhythm 1/2, Bass, Chord 1/2, Pad,
Phrase 1/2). Las partes con notas se pasan a Do (el acorde de origen que usan los estilos de Yamaha) y el
bloque CASM le dice al teclado cómo seguir tus acordes, con los valores que usan los estilos SFF1 reales.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

import estilos as E

PPQ = 480                       # resolución estándar de los estilos SFF1 (1920 es de SFF2)
PARTES = {"Rhythm1": 8, "Rhythm2": 9, "Bass": 10, "Chord1": 11, "Chord2": 12, "Pad": 13, "Phrase1": 14, "Phrase2": 15}
NOMBRE_PARTE = {"Rhythm1": "Rhythm 1", "Rhythm2": "Rhythm 2 (batería)", "Bass": "Bajo", "Chord1": "Acordes 1",
                "Chord2": "Acordes 2", "Pad": "Pad", "Phrase1": "Frase 1", "Phrase2": "Frase 2"}
SECCIONES = ["Intro A", "Intro B", "Intro C", "Main A", "Main B", "Main C", "Main D",
             "Fill In AA", "Fill In BB", "Fill In CC", "Fill In DD", "Fill In BA", "Ending A", "Ending B", "Ending C"]

# Valores de la tabla CASM (Ctab, 27 bytes) más usados en estilos SFF1 reales, por canal de destino:
# (NTR, NTT, tecla alta, nota mínima, nota máxima, RTR, silencio por acorde)
CTAB = {
    8: (1, 0, 6, 0, 127, 1, b"\x07\xff\xff\xff\xff"),     # Rhythm 1: no se transporta
    9: (1, 0, 6, 0, 127, 1, b"\x07\xff\xff\xff\xff"),     # Rhythm 2
    10: (0, 3, 3, 28, 127, 2, b"\x03\xff\xff\xff\xff"),   # Bass: sigue la fundamental
    11: (0, 2, 7, 0, 127, 1, b"\x03\xff\xff\xff\xff"),    # Chord 1: sigue el acorde
    12: (0, 2, 7, 0, 127, 1, b"\x03\xff\xff\xff\xff"),
    13: (0, 2, 7, 0, 127, 1, b"\x03\xff\xff\xff\xff"),    # Pad
    14: (0, 2, 7, 0, 127, 1, b"\x03\xff\xff\xff\xff"),    # Phrase 1
    15: (0, 2, 7, 0, 127, 1, b"\x03\xff\xff\xff\xff"),
}
TIPO_ACORDE = {"maj": 2, "min": 10, "7": 19}     # Maj7, min7, 7 (códigos de acorde de Yamaha)
NOMBRE_NOTA = ["Do", "Do#", "Re", "Mib", "Mi", "Fa", "Fa#", "Sol", "Lab", "La", "Sib", "Si"]

GM = ["Acoustic Grand Piano", "Bright Piano", "Electric Grand", "Honky-tonk", "E.Piano 1", "E.Piano 2", "Harpsichord",
      "Clavi", "Celesta", "Glockenspiel", "Music Box", "Vibraphone", "Marimba", "Xylophone", "Tubular Bells", "Dulcimer",
      "Drawbar Organ", "Perc. Organ", "Rock Organ", "Church Organ", "Reed Organ", "Accordion", "Harmonica", "Tango Accordion",
      "Nylon Guitar", "Steel Guitar", "Jazz Guitar", "Clean Guitar", "Muted Guitar", "Overdrive Guitar", "Distortion Guitar",
      "Guitar Harmonics", "Acoustic Bass", "Finger Bass", "Pick Bass", "Fretless Bass", "Slap Bass 1", "Slap Bass 2",
      "Synth Bass 1", "Synth Bass 2", "Violin", "Viola", "Cello", "Contrabass", "Tremolo Strings", "Pizzicato Strings",
      "Harp", "Timpani", "Strings", "Slow Strings", "Synth Strings 1", "Synth Strings 2", "Choir Aahs", "Voice Oohs",
      "Synth Voice", "Orchestra Hit", "Trumpet", "Trombone", "Tuba", "Muted Trumpet", "French Horn", "Brass Section",
      "Synth Brass 1", "Synth Brass 2", "Soprano Sax", "Alto Sax", "Tenor Sax", "Baritone Sax", "Oboe", "English Horn",
      "Bassoon", "Clarinet", "Piccolo", "Flute", "Recorder", "Pan Flute", "Blown Bottle", "Shakuhachi", "Whistle", "Ocarina",
      "Square Lead", "Saw Lead", "Calliope Lead", "Chiff Lead", "Charang", "Voice Lead", "Fifths Lead", "Bass+Lead",
      "New Age Pad", "Warm Pad", "Polysynth", "Choir Pad", "Bowed Pad", "Metallic Pad", "Halo Pad", "Sweep Pad",
      "Rain", "Soundtrack", "Crystal", "Atmosphere", "Brightness", "Goblin", "Echoes", "Sci-fi", "Sitar", "Banjo",
      "Shamisen", "Koto", "Kalimba", "Bagpipe", "Fiddle", "Shanai", "Tinkle Bell", "Agogo", "Steel Drums", "Woodblock",
      "Taiko Drum", "Melodic Tom", "Synth Drum", "Reverse Cymbal", "Fret Noise", "Breath Noise", "Seashore", "Bird Tweet",
      "Telephone", "Helicopter", "Applause", "Gunshot"]


class ErrorMidi(ValueError):
    pass


@dataclass
class Pista:
    canal: int
    programa: int = 0
    banco: tuple[int, int] = (0, 0)
    notas: int = 0
    nota_min: int = 127
    nota_max: int = 0
    polifonia: float = 1.0          # notas sonando a la vez (media)
    bateria: bool = False
    nombre: str = ""
    volumen: int = 100
    pan: int = 64
    reverb: int = 40
    chorus: int = 0

    @property
    def instrumento(self) -> str:
        return "Batería" if self.bateria else GM[self.programa % 128]


@dataclass
class Midi:
    ppq: int
    tempo: float
    compas: tuple[int, int]
    notas: list = field(default_factory=list)       # (inicio, fin, canal, nota, vel)
    ccs: list = field(default_factory=list)         # (tick, canal, tipo, d1, d2)  tipo: "cc" | "pb"
    marcas: list = field(default_factory=list)      # (tick, texto)
    pistas: dict = field(default_factory=dict)      # canal -> Pista
    nombre: str = ""

    @property
    def ticks_compas(self) -> int:
        num, den = self.compas
        return int(self.ppq * 4 * num / den)

    @property
    def compases(self) -> int:
        fin = max([n[1] for n in self.notas] + [0])
        return max(1, -(-fin // self.ticks_compas))


# ------------------------------------------------------------------ lectura
def _todos_eventos(trk: bytes):
    """(tick, estado, d1, d2) y metas (tick, 'meta', tipo, datos)."""
    i, t, st = 0, 0, 0
    n = len(trk)
    while i < n:
        dt, i = E._vlq(trk, i)
        t += dt
        if i >= n:
            break
        b = trk[i]
        if b == 0xFF:
            mt = trk[i + 1]
            ln, j = E._vlq(trk, i + 2)
            yield t, "meta", mt, trk[j:j + ln]
            i = j + ln
            if mt == 0x2F:
                break
            continue
        if b in (0xF0, 0xF7):
            ln, j = E._vlq(trk, i + 1)
            i = j + ln
            continue
        if b & 0x80:
            st = b
            i += 1
        elif not st:
            raise ErrorMidi("Datos MIDI dañados.")
        hi = st & 0xF0
        if hi in (0xC0, 0xD0):
            yield t, st, trk[i], 0
            i += 1
        else:
            yield t, st, trk[i], trk[i + 1]
            i += 2


def leer_midi(data: bytes, nombre: str = "") -> Midi:
    try:
        ppq, pistas = E._pistas(data)
    except (E.ErrorEstilo, struct.error, IndexError) as e:
        raise ErrorMidi("No es un archivo MIDI válido.") from e
    tempos, compases, marcas = [], [], []
    notas, ccs = [], []
    abiertas: dict[tuple[int, int], list] = {}
    info: dict[int, Pista] = {}
    nombres_pista = []
    for trk in pistas:
        try:
            for ev in _todos_eventos(trk):
                t = ev[0]
                if ev[1] == "meta":
                    mt, d = ev[2], ev[3]
                    if mt == 0x51 and len(d) == 3 and int.from_bytes(d, "big"):
                        tempos.append((t, 60e6 / int.from_bytes(d, "big")))
                    elif mt == 0x58 and len(d) >= 2:
                        compases.append((t, (max(1, d[0]), 2 ** min(d[1], 5))))
                    elif mt == 0x06:
                        marcas.append((t, d.decode("latin-1").strip()))
                    elif mt == 0x03:
                        nombres_pista.append(d.decode("latin-1", "replace").strip())
                    continue
                st, d1, d2 = ev[1], ev[2], ev[3]
                hi, ch = st & 0xF0, st & 0x0F
                p = info.setdefault(ch, Pista(ch, bateria=(ch == 9)))
                if hi == 0x90 and d2 > 0:
                    abiertas.setdefault((ch, d1), []).append((t, d2))
                elif hi == 0x80 or (hi == 0x90 and d2 == 0):
                    pila = abiertas.get((ch, d1))
                    if pila:
                        t0, v = pila.pop(0)
                        notas.append((t0, max(t, t0 + 1), ch, d1, v))
                elif hi == 0xC0:
                    if not p.notas:
                        p.programa = d1
                elif hi == 0xB0:
                    if d1 == 0 and not p.notas:
                        p.banco = (d2, p.banco[1])
                        if d2 in (120, 127, 126):
                            p.bateria = True
                    elif d1 == 32 and not p.notas:
                        p.banco = (p.banco[0], d2)
                    elif d1 in (7, 10, 91, 93) and not any(n[2] == ch for n in notas):
                        setattr(p, {7: "volumen", 10: "pan", 91: "reverb", 93: "chorus"}[d1], d2)
                    elif d1 in (1, 11, 64, 66, 67):
                        ccs.append((t, ch, "cc", d1, d2))
                elif hi == 0xE0:
                    ccs.append((t, ch, "pb", d1, d2))
                if hi == 0x90 and d2 > 0:
                    p.notas += 1
        except IndexError:
            pass
    for (ch, n), pila in abiertas.items():           # notas sin final
        for t0, v in pila:
            notas.append((t0, t0 + ppq, ch, n, v))
    notas.sort()
    m = Midi(ppq, round(min(tempos)[1], 1) if tempos else 120.0, min(compases)[1] if compases else (4, 4),
             notas, sorted(ccs), sorted(marcas), {}, nombre or (nombres_pista[0] if nombres_pista else ""))
    for ch, p in info.items():
        ns = [x for x in notas if x[2] == ch]
        if not ns:
            continue
        p.nota_min, p.nota_max = min(x[3] for x in ns), max(x[3] for x in ns)
        dur = sum(x[1] - x[0] for x in ns)
        lapso = max(1, max(x[1] for x in ns) - min(x[0] for x in ns))
        p.polifonia = dur / lapso
        m.pistas[ch] = p
    if not m.pistas:
        raise ErrorMidi("El MIDI no tiene notas.")
    return m


# ------------------------------------------------------------------ partes
def asignar_partes(m: Midi) -> dict[int, str | None]:
    """canal -> parte del estilo (o None si no cabe). Batería -> Rhythm 2/1; bajo -> Bass; pads y cuerdas -> Pad;
    instrumentos de acordes -> Chord 1/2; líneas melódicas -> Phrase 1/2."""
    libres = list(PARTES)
    out: dict[int, str | None] = {}

    def tomar(*pref):
        for x in pref:
            if x in libres:
                libres.remove(x)
                return x
        return None
    pistas = sorted(m.pistas.values(), key=lambda p: -p.notas)
    for p in pistas:
        if p.bateria:
            out[p.canal] = tomar("Rhythm2", "Rhythm1")
    for p in pistas:
        if p.canal in out:
            continue
        mediana = (p.nota_min + p.nota_max) / 2
        if 32 <= p.programa <= 39 or (mediana < 50 and p.polifonia < 1.3):
            out[p.canal] = tomar("Bass", "Phrase2")
    for p in pistas:                                   # cuerdas, pads y órgano: Pad
        g = p.programa
        if p.canal not in out and (48 <= g <= 55 or 88 <= g <= 95 or g in (19, 20)):
            out[p.canal] = tomar("Pad", "Chord2", "Chord1", "Phrase1", "Phrase2")
    for p in pistas:
        if p.canal in out:
            continue
        g = p.programa
        if p.polifonia >= 1.4 or g < 32:
            out[p.canal] = tomar("Chord1", "Chord2", "Phrase1", "Pad", "Phrase2")
        else:
            out[p.canal] = tomar("Phrase1", "Phrase2", "Chord2", "Chord1", "Pad")
    return out


# ------------------------------------------------------------------ secciones
def secciones_auto(m: Midi) -> dict[str, tuple[int, int]]:
    """sección -> (compás inicial, compás final exclusivo), empezando en 0.
    Si el MIDI trae marcadores con nombres de sección, se usan; si no, se propone un reparto de la canción."""
    tc = m.ticks_compas
    marcas = [(t, x) for t, x in m.marcas if x in SECCIONES]
    if marcas:
        out = {}
        fin = m.compases
        for k, (t, nombre) in enumerate(marcas):
            sig = marcas[k + 1][0] if k + 1 < len(marcas) else fin * tc
            a, b = round(t / tc), max(round(t / tc) + 1, round(sig / tc))
            out.setdefault(nombre, (a, b))
        return out
    n = m.compases
    largo = 4 if n >= 24 else 2 if n >= 12 else 1
    intro = min(4, max(1, n // 8))
    final = min(4, max(1, n // 8))
    cuerpo = list(range(intro, max(intro + 1, n - final)))
    out = {"Intro A": (0, intro)}
    mains = ["Main A", "Main B", "Main C", "Main D"]
    paso = max(largo, len(cuerpo) // 4 // largo * largo) if cuerpo else largo
    for k, s in enumerate(mains):
        a = intro + k * paso
        if a + largo > n - final + (1 if n < 8 else 0):
            break
        out[s] = (a, a + largo)
        x = s[-1]
        out[f"Fill In {x}{x}"] = (a + largo - 1, a + largo)      # el último compás del Main como Fill
    if "Main A" not in out:
        out["Main A"] = (0, min(n, max(1, largo)))
    out["Ending A"] = (max(0, n - final), n)
    return out


def compases_de(sec) -> list[int]:
    """(desde, hasta) -> [desde … hasta-1]; una lista de compases sueltos se deja tal cual."""
    if isinstance(sec, tuple) and len(sec) == 2:
        return list(range(sec[0], sec[1]))
    return list(sec)


def acorde(m: Midi, desde, hasta=None, partes: dict | None = None) -> tuple[int, str]:
    """Acorde principal de un tramo (desde, hasta) o de una lista de compases: (fundamental 0-11, 'maj'|'min'|'7')."""
    partes = partes or {}
    tc = m.ticks_compas
    barras = list(range(desde, hasta)) if hasta is not None else list(desde)
    tramos = [(c * tc, (c + 1) * tc) for c in barras]
    peso = [0.0] * 12
    bajo = [0.0] * 12
    for t0, t1, ch, n, v in m.notas:
        if partes.get(ch) in (None, "Rhythm1", "Rhythm2"):
            continue
        for a, b in tramos:
            if t1 <= a or t0 >= b:
                continue
            d = (min(t1, b) - max(t0, a)) * v
            peso[n % 12] += d
            if partes.get(ch) == "Bass":
                bajo[n % 12] += d
    if not any(peso):
        return 0, "maj"
    plantillas = {"maj": (0, 4, 7), "min": (0, 3, 7), "7": (0, 4, 7, 10)}
    mejor = (-1e18, 0, "maj")
    total = sum(peso) or 1
    for r in range(12):
        for tipo, iv in plantillas.items():
            dentro = sum(peso[(r + i) % 12] for i in iv)
            fuera = total - dentro
            s = dentro - 0.6 * fuera + 0.8 * bajo[r] - (0.05 * total if tipo == "7" else 0)
            if s > mejor[0]:
                mejor = (s, r, tipo)
    return mejor[1], mejor[2]


def acordes_por_compas(m: Midi, partes: dict[int, str | None]) -> list[str]:
    """El acorde de cada compás (para elegir tramos que se queden en un mismo acorde)."""
    out = []
    for c in range(m.compases):
        tc = m.ticks_compas
        hay = any(t0 < (c + 1) * tc and t1 > c * tc and partes.get(ch) not in (None, "Rhythm1", "Rhythm2")
                  for t0, t1, ch, n, v in m.notas)
        out.append(nombre_acorde(*acorde(m, c, c + 1, partes)) if hay else "—")
    return out


def nombre_acorde(r: int, tipo: str) -> str:
    return NOMBRE_NOTA[r] + {"maj": "", "min": "m", "7": "7"}[tipo]


# ------------------------------------------------------------------ escritura
def _vlq_bytes(n: int) -> bytes:
    b = [n & 0x7F]
    n >>= 7
    while n:
        b.insert(0, (n & 0x7F) | 0x80)
        n >>= 7
    return bytes(b)


def _meta(tipo: int, data: bytes) -> bytes:
    return bytes([0xFF, tipo]) + _vlq_bytes(len(data)) + data


def _ctab(dest: int, nombre: str, tipo_acorde: int) -> bytes:
    ntr, ntt, alta, lo, hi, rtr, mudo = CTAB[dest]
    b = bytes([dest]) + nombre.encode("ascii", "replace")[:8].ljust(8, b" ") + bytes([dest, 1]) + b"\x0f\xff" + mudo
    b += bytes([0, tipo_acorde, ntr, ntt, alta, lo, hi, rtr, 0])
    assert len(b) == 27
    return b


def _bloque(tag: bytes, body: bytes) -> bytes:
    return tag + struct.pack(">I", len(body)) + body


@dataclass
class Resultado:
    path: str
    secciones: dict          # sección -> (desde, hasta, acorde)
    partes: dict             # parte -> canal de origen
    avisos: list


def crear(m: Midi, partes: dict[int, str | None], secciones: dict, salida: str,
          nombre: str = "", tempo: float | None = None, acordes: dict | None = None) -> Resultado:
    """Escribe el estilo SFF1. 'secciones': sección -> (desde, hasta) en compases del MIDI, o una lista de
    compases sueltos (se tocan uno tras otro). 'acordes': sección -> (fundamental, tipo) para fijar a mano el
    acorde del tramo (por ejemplo, la tonalidad de la canción en Intro y Ending, que recorren varios acordes)."""
    acordes = acordes or {}
    avisos = []
    if not any(s.startswith("Main") for s in secciones):
        raise ErrorMidi("El estilo necesita al menos un Main.")
    usadas = {p: ch for ch, p in partes.items() if p}
    if not usadas:
        raise ErrorMidi("No hay ninguna pista asignada a una parte del estilo.")
    destino = {ch: PARTES[p] for ch, p in partes.items() if p}
    esc = PPQ / m.ppq
    tc_in = m.ticks_compas
    num, den = m.compas
    tc = int(PPQ * 4 * num / den)
    nombre = (nombre or m.nombre or "Estilo").strip()[:30]
    bpm = tempo or m.tempo

    ev: list[tuple[int, int, bytes]] = []     # (tick, orden, datos)
    ev.append((0, 0, _meta(0x58, bytes([num, {1: 0, 2: 1, 4: 2, 8: 3, 16: 4, 32: 5}.get(den, 2), 24, 8]))))
    ev.append((0, 0, _meta(0x51, int(round(60e6 / bpm)).to_bytes(3, "big"))))
    ev.append((0, 0, _meta(0x03, nombre.encode("latin-1", "replace"))))
    ev.append((0, 1, _meta(0x06, b"SFF1")))
    ev.append((0, 1, _meta(0x06, b"SInt")))
    ev.append((0, 2, b"\xf0\x05\x7e\x7f\x09\x01\xf7"))                 # GM on
    ev.append((0, 2, b"\xf0\x08\x43\x10\x4c\x00\x00\x7e\x00\xf7"))     # XG system on
    t = 10
    for ch_in, dest in sorted(destino.items(), key=lambda x: x[1]):
        p = m.pistas[ch_in]
        msb, lsb = (127, 0) if p.bateria else p.banco
        prog = p.programa if not p.bateria else (p.programa if p.banco[0] in (126, 127) or ch_in == 9 else 0)
        for d in (bytes([0xB0 | dest, 0, msb]), bytes([0xB0 | dest, 32, lsb]), bytes([0xC0 | dest, prog]),
                  bytes([0xB0 | dest, 7, p.volumen]), bytes([0xB0 | dest, 10, p.pan]),
                  bytes([0xB0 | dest, 91, p.reverb]), bytes([0xB0 | dest, 93, p.chorus])):
            ev.append((t, 3, d))
            t += 5
    if t >= tc:
        raise ErrorMidi("El compás es demasiado corto para la configuración inicial.")

    pos = tc                    # las secciones empiezan en el compás 1 (el 0 es SInt)
    info = {}
    grupos: dict[int, list[str]] = {}
    for sec in [s for s in SECCIONES if s in secciones]:
        barras = compases_de(secciones[sec])
        if not barras:
            continue
        r, tipo = acordes.get(sec) or acorde(m, barras, None, partes)
        # transportar a Do por el camino más corto (-6..+5 semitonos)
        tr = -r if r <= 6 else 12 - r
        info[sec] = (min(barras), max(barras) + 1, nombre_acorde(r, tipo), barras)
        grupos.setdefault(TIPO_ACORDE[tipo], []).append(sec)
        ev.append((pos, 1, _meta(0x06, sec.encode())))
        largo = len(barras) * tc
        for k_bar, c in enumerate(barras):       # cada compás del MIDI, uno tras otro
            a_in, b_in = c * tc_in, (c + 1) * tc_in
            base = pos + k_bar * tc
            # una nota larga solo sigue sonando si los compases siguientes de la sección son los que la siguen
            # en la canción; si se juntan compases sueltos, se corta al final del suyo
            seguidos = 1
            while k_bar + seguidos < len(barras) and barras[k_bar + seguidos] == c + seguidos:
                seguidos += 1
            limite = base + seguidos * tc - 1
            for t0, t1, ch, n, v in m.notas:
                if ch not in destino or t0 < a_in or t0 >= b_in:
                    continue
                dest = destino[ch]
                nn = n if partes[ch] in ("Rhythm1", "Rhythm2") else n + tr
                if not 0 <= nn <= 127:
                    continue
                s0 = min(base + int((t0 - a_in) * esc), limite - 1)
                s1 = min(limite, base + int(round((t1 - a_in) * esc)))
                ev.append((s0, 5, bytes([0x90 | dest, nn, v])))
                ev.append((max(s0 + 1, s1), 4, bytes([0x80 | dest, nn, 0])))
            for t0, ch, k, d1, d2 in m.ccs:
                if ch not in destino or t0 < a_in or t0 >= b_in:
                    continue
                s0 = base + int(round((t0 - a_in) * esc))
                dest = destino[ch]
                ev.append((s0, 3, bytes([0xE0 | dest, d1, d2]) if k == "pb" else bytes([0xB0 | dest, d1, d2])))
        # al final de cada sección: soltar pedal y volver a la afinación (la sección siguiente empieza limpia)
        for dest in sorted(set(destino.values())):
            ev.append((pos + largo - 1, 3, bytes([0xB0 | dest, 64, 0])))
            ev.append((pos + largo - 1, 3, bytes([0xE0 | dest, 0, 64])))
        pos += largo
    if not info:
        raise ErrorMidi("Las secciones elegidas están vacías.")
    ev.append((pos, 9, b"\xff\x2f\x00"))

    ev.sort(key=lambda e: (e[0], e[1]))
    trk, prev = b"", 0
    for tk, _o, d in ev:
        trk += _vlq_bytes(tk - prev) + d
        prev = tk
    nombres = {d: p[:8] for p, d in PARTES.items()}
    nombres.update({8: "Rhythm1", 9: "Rhythm2", 10: "Bass", 11: "Chord1", 12: "Chord2", 13: "Pad", 14: "Phrase1", 15: "Phrase2"})
    csegs = b""
    for tipo_acorde, secs in grupos.items():
        body = _bloque(b"Sdec", ",".join(secs).encode())
        for dest in sorted(set(destino.values())):
            body += _bloque(b"Ctab", _ctab(dest, nombres[dest], tipo_acorde))
        csegs += _bloque(b"CSEG", body)
    datos = b"MThd" + struct.pack(">IHHH", 6, 0, 1, PPQ) + _bloque(b"MTrk", trk) + _bloque(b"CASM", csegs)
    with open(salida, "wb") as f:
        f.write(datos)
    sin_parte = [m.pistas[ch].instrumento for ch, p in partes.items() if not p and ch in m.pistas]
    if sin_parte:
        avisos.append("Sin parte en el estilo (no se incluyeron): " + ", ".join(sin_parte))
    for sec, (a, b, ac, barras) in info.items():
        if sec.startswith("Fill") and len(barras) != 1:
            avisos.append(f"{sec} dura {len(barras)} compases: en el teclado los Fill suelen ser de 1 compás.")
    return Resultado(salida, info, {p: ch for ch, p in partes.items() if p}, avisos)


# ------------------------------------------------------------------ lectura del CASM (para comprobar)
def leer_casm(data: bytes) -> list[tuple[list[str], list[bytes]]]:
    i = data.find(b"CASM")
    if i < 0:
        return []
    c = data[i + 8:i + 8 + struct.unpack(">I", data[i + 4:i + 8])[0]]
    out, j = [], 0
    while j + 8 <= len(c) and c[j:j + 4] == b"CSEG":
        n = struct.unpack(">I", c[j + 4:j + 8])[0]
        body, k, secs, tabs = c[j + 8:j + 8 + n], 0, [], []
        while k + 8 <= len(body):
            t, m = body[k:k + 4], struct.unpack(">I", body[k + 4:k + 8])[0]
            b = body[k + 8:k + 8 + m]
            if t == b"Sdec":
                secs = b.decode("latin-1").split(",")
            elif t == b"Ctab":
                tabs.append(b)
            k += 8 + m
        out.append((secs, tabs))
        j += 8 + n
    return out


# ------------------------------------------------------------------ propuesta para una canción completa
def propuesta_cancion(m: Midi, partes: dict[int, str | None]) -> tuple[dict, dict]:
    """Elige las secciones como lo haría un arreglista (secciones, acordes fijados):
    - Main A-D: compases en el acorde principal de la canción (de 2 en 2, de más suave a más lleno);
    - Fill: los compases con más redobles de toms; Break: un compás donde calla la batería;
    - Intro: los primeros compases; Ending: el final, terminando en el acorde principal."""
    if any(x in SECCIONES for _, x in m.marcas):
        return secciones_auto(m), {}
    tc = m.ticks_compas
    n = m.compases
    ac = [acorde(m, c, c + 1, partes) for c in range(n)]
    bateria = [ch for ch, p in partes.items() if p in ("Rhythm1", "Rhythm2")]
    melod = [ch for ch, p in partes.items() if p and p not in ("Rhythm1", "Rhythm2")]

    def notas(c, chs):
        return [x for x in m.notas if x[2] in chs and c * tc <= x[0] < (c + 1) * tc]
    # tonalidad: el acorde mayor que más compases ocupa
    cuenta: dict = {}
    for r, t in ac:
        if t == "maj":
            cuenta[r] = cuenta.get(r, 0) + 1
    tono = max(cuenta, key=cuenta.get) if cuenta else ac[0][0]
    tonica = [c for c in range(n) if ac[c] == (tono, "maj") and notas(c, melod) and (not bateria or notas(c, bateria))]
    # de menos a más lleno; se toman pares de compases parecidos
    lleno = sorted(tonica, key=lambda c: (len({x[2] for x in notas(c, melod)}), len(notas(c, melod))))
    out: dict = {}
    if len(lleno) >= 2:
        k = len(lleno)
        for i, s in enumerate(["Main A", "Main B", "Main C", "Main D"]):
            a = lleno[min(k - 2, i * (k - 2) // 3)] if k > 2 else lleno[0]
            b = lleno[min(k - 1, i * (k - 2) // 3 + 1)] if k > 2 else lleno[1]
            out[s] = sorted({a, b}) if a != b else [a]
    elif lleno:
        out["Main A"] = [lleno[0]]
    else:
        return secciones_auto(m), {}
    # fills: más toms y caja; break: batería en silencio con el resto sonando
    toms = {38, 40, 41, 43, 45, 47, 48, 50}
    usados = {c for v in out.values() for c in v}
    fills = sorted((c for c in range(n) if bateria and c not in usados),
                   key=lambda c: -sum(1 for x in notas(c, bateria) if x[3] in toms))
    for s, c in zip(["Fill In AA", "Fill In BB", "Fill In CC", "Fill In DD"], fills):
        if sum(1 for x in notas(c, bateria) if x[3] in toms) >= 4:
            out[s] = [c]
    if bateria:
        for c in range(2, n - 2):
            if not notas(c, bateria) and notas(c, melod) and notas(c - 1, bateria):
                out["Fill In BA"] = [c]
                break
    intro = min(4, max(1, n // 10))
    out["Intro A"] = (0, intro)
    fin = n
    while fin > 1 and ac[fin - 1] != (tono, "maj"):
        fin -= 1
    largo_fin = min(8, max(2, n // 12))
    out["Ending A"] = (max(intro, fin - largo_fin), fin)
    if fin - 4 > out["Ending A"][0]:
        out["Ending B"] = (fin - 4, fin)
    tonalidad = (tono, "maj")
    return out, {s: tonalidad for s in out if s.startswith(("Intro", "Ending"))}


def texto_compases(sec) -> str:
    """Para mostrar: compases empezando en 1 («5-8» o «18, 61»)."""
    b = compases_de(sec)
    if len(b) > 2 and b == list(range(b[0], b[-1] + 1)):
        return f"{b[0] + 1}-{b[-1] + 1}"
    return ", ".join(str(x + 1) for x in b)


def leer_compases(texto: str) -> list[int]:
    """«5-8, 12» (empezando en 1) -> [4, 5, 6, 7, 11]."""
    out = []
    for parte in texto.replace(";", ",").split(","):
        parte = parte.strip()
        if not parte:
            continue
        if "-" in parte:
            a, b = (int(x) for x in parte.split("-", 1))
            out += list(range(a - 1, b))
        else:
            out.append(int(parte) - 1)
    if any(x < 0 for x in out):
        raise ValueError("Los compases empiezan en 1.")
    return out
