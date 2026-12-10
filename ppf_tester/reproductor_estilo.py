"""Reproductor de estilos Yamaha (.sty, SFF1 y SFF2) con TODO el acompañamiento, siguiendo el acorde elegido.

Lee todas las partes del estilo (batería, bajo, acordes, pads, frases) y su tabla CASM, y transforma cada nota
del acorde de origen (normalmente Do mayor séptima) al acorde que tocas, como lo hace el teclado:
- NTR «root trans»: se transporta a la fundamental (hasta la «tecla alta», si no, una octava abajo);
  «root fixed»: cada nota va al tono más cercano del acorde nuevo.
- NTT «bypass»: no cambia (batería); «melody»/«chord»/«bass»: las notas del acorde de origen pasan a las del
  acorde nuevo (tercera, quinta, séptima…).
Sale por MIDI: el sintetizador de Windows (Microsoft GS Wavetable Synth) o el PSR conectado por USB.
"""
from __future__ import annotations

import struct
import threading
import time
from dataclasses import dataclass, field

import crear_estilo as CE
import estilos as E

# tipos de acorde: intervalos desde la fundamental
TIPOS = {"M": (0, 4, 7), "m": (0, 3, 7), "7": (0, 4, 7, 10), "M7": (0, 4, 7, 11), "m7": (0, 3, 7, 10),
         "sus4": (0, 5, 7), "dim": (0, 3, 6, 9), "aug": (0, 4, 8), "m7b5": (0, 3, 6, 10), "6": (0, 4, 7, 9),
         "m6": (0, 3, 7, 9), "7sus4": (0, 5, 7, 10)}
NOMBRE_TIPO = {"M": "", "m": "m", "7": "7", "M7": "Maj7", "m7": "m7", "sus4": "sus4", "dim": "dim", "aug": "aug",
               "m7b5": "m7(b5)", "6": "6", "m6": "m6", "7sus4": "7sus4"}
NOTAS = CE.NOMBRE_NOTA


def nombre(root: int, tipo: str) -> str:
    return NOTAS[root % 12] + NOMBRE_TIPO.get(tipo, tipo)


@dataclass
class Regla:
    """Cómo sigue el acorde una parte (de la tabla CASM)."""
    ntr: int = 0            # 0 root trans, 1 root fixed
    ntt: int = 2            # 0 bypass, 1 melody, 2 chord, 3 bass, otros: melody
    alta: int = 7           # tecla alta (hasta dónde se transporta hacia arriba)
    lo: int = 0
    hi: int = 127
    rtr: int = 1            # al cambiar de acorde: 0 cortar; otros: volver a tocar la nota en el acorde nuevo
    bajo: bool = False

    @property
    def fija(self) -> bool:
        return self.ntt == 0 and self.ntr == 1


REGLA_DEFECTO = {8: Regla(1, 0, 6, rtr=1), 9: Regla(1, 0, 6, rtr=1), 10: Regla(0, 3, 3, 28, 127, 2, True)}


def regla_defecto(ch: int) -> Regla:
    return REGLA_DEFECTO.get(ch, Regla())


@dataclass
class EstiloCompleto:
    nombre: str
    tempo: float
    ppq: int
    compas: tuple[int, int]
    inicio: list = field(default_factory=list)          # (canal_destino, estado, d1, d2) de SInt
    secciones: dict = field(default_factory=dict)       # nombre -> (largo, [(tick, estado, d1, d2)])
    reglas: dict = field(default_factory=dict)          # sección -> {canal destino: Regla}
    destino: dict = field(default_factory=dict)         # sección -> {canal origen: canal destino}

    @property
    def ticks_compas(self) -> int:
        num, den = self.compas
        return int(self.ppq * 4 * num / den)

    def ordenadas(self) -> list[str]:
        r = [s for s in E.ORDEN if s in self.secciones]
        return r + sorted(s for s in self.secciones if s not in r)


def _casm(data: bytes):
    """[(secciones, {origen: (destino, Regla)})]."""
    i = data.find(b"CASM")
    if i < 0:
        return []
    c = data[i + 8:i + 8 + struct.unpack(">I", data[i + 4:i + 8])[0]]
    out, j = [], 0
    while j + 8 <= len(c) and c[j:j + 4] == b"CSEG":
        n = struct.unpack(">I", c[j + 4:j + 8])[0]
        body, k, secs, tabs = c[j + 8:j + 8 + n], 0, [], {}
        while k + 8 <= len(body):
            t, m = body[k:k + 4], struct.unpack(">I", body[k + 4:k + 8])[0]
            b = body[k + 8:k + 8 + m]
            if t == b"Sdec":
                secs = b.decode("latin-1").split(",")
            elif t == b"Ctab" and m >= 27:           # SFF1
                tabs[b[0]] = (b[9], Regla(b[20], b[21], b[22], b[23], b[24], b[25], b[21] == 3))
            elif t == b"Ctb2" and m >= 40:           # SFF2: se usa la zona central de notas
                ntt = b[29]
                tabs[b[0]] = (b[9], Regla(b[28], ntt & 0x7F, b[30], b[31], b[32], b[33], bool(ntt & 0x80)))
            k += 8 + m
        out.append(([s.strip() for s in secs], tabs))
        j += 8 + n
    return out


def leer(data: bytes, nombre_: str = "") -> EstiloCompleto:
    ppq, pistas = E._pistas(data)
    tempos, compases, marcas, ev = [], [], [], []
    for trk in pistas:
        try:
            for x in CE._todos_eventos(trk):
                if x[1] == "meta":
                    mt, d = x[2], x[3]
                    if mt == 0x51 and len(d) == 3 and int.from_bytes(d, "big"):
                        tempos.append((x[0], 60e6 / int.from_bytes(d, "big")))
                    elif mt == 0x58 and len(d) >= 2:
                        compases.append((x[0], (max(1, d[0]), 2 ** min(d[1], 5))))
                    elif mt == 0x06:
                        marcas.append((x[0], d.decode("latin-1").strip()))
                else:
                    ev.append(x)
        except IndexError:
            pass
    ev.sort(key=lambda e: e[0])
    marcas.sort()
    secs = [(t, m) for t, m in marcas if m not in E.NO_SECCION]
    if not secs:
        raise E.ErrorEstilo("No se encontraron secciones (Intro, Main, Fill, Ending) en el estilo.")
    est = EstiloCompleto(nombre_, round(min(tempos)[1], 1) if tempos else 120.0, ppq,
                         min(compases)[1] if compases else (4, 4))
    casm = _casm(data)
    mapa_general = {}
    for secs_c, tabs in casm:
        for src, (dst, regla) in tabs.items():
            mapa_general.setdefault(src, dst)
    t_ini = secs[0][0]
    for t, st, d1, d2 in ev:
        if t >= t_ini:
            break
        if st & 0xF0 in (0xB0, 0xC0, 0xE0):
            est.inicio.append((mapa_general.get(st & 0x0F, st & 0x0F), st & 0xF0, d1, d2))
    fin_total = max((e[0] for e in ev), default=t_ini) + 1
    for k, (t0, sec) in enumerate(secs):
        t1 = secs[k + 1][0] if k + 1 < len(secs) else fin_total
        if t1 <= t0 or sec in est.secciones:
            continue
        est.secciones[sec] = (t1 - t0, [(t - t0, st, d1, d2) for t, st, d1, d2 in ev if t0 <= t < t1])
        reglas, dest = {}, {}
        for secs_c, tabs in casm:
            if sec in secs_c:
                for src, (dst, regla) in tabs.items():
                    reglas[dst] = regla
                    dest[src] = dst
        est.reglas[sec] = reglas
        est.destino[sec] = dest or {ch: ch for ch in range(16)}
    return est


# ------------------------------------------------------------------ seguir el acorde
def _grado(off: int, tipo: str, modo_acorde: bool) -> int:
    """Desplazamiento desde la fundamental de una nota que en Do mayor 7 estaba a 'off' semitonos de Do."""
    iv = TIPOS.get(tipo, TIPOS["M"])
    tercera = 3 if 3 in iv and 4 not in iv else 5 if tipo in ("sus4", "7sus4") else 4
    quinta = 6 if 6 in iv else 8 if 8 in iv else 7
    septima = 11 if 11 in iv else 10 if 10 in iv else 9 if tipo in ("dim", "6", "m6") else 12
    tabla = {0: 0, 4: tercera, 7: quinta, 11: septima, 2: 2, 5: 5 if tipo not in ("sus4", "7sus4") else 4,
             9: 9 if tipo not in ("aug",) else 8, 3: 3, 10: 10 if 10 in iv or 11 not in iv else 11, 1: 1, 6: 6, 8: 8}
    g = tabla.get(off, off)
    if modo_acorde and g % 12 not in iv:
        # en partes de acordes, las notas de paso se llevan al tono del acorde más cercano
        g = min((x for x in iv for _ in (0,)), key=lambda x: (abs(x - g % 12), x)) + (12 if g >= 12 else 0)
    return g


def convertir(nota: int, regla: Regla, root: int, tipo: str) -> int | None:
    """Nota del estilo (en el acorde de origen Do) -> nota para el acorde (root, tipo)."""
    if regla.fija or regla.ntt == 0 and regla.ntr == 0:
        if regla.ntt == 0 and regla.ntr == 0:           # bypass + root trans: solo se transporta
            n = nota + (root if root <= regla.alta else root - 12)
            return n if 0 <= n <= 127 else None
        return nota
    octava, off = divmod(nota, 12)
    g = _grado(off, tipo, regla.ntt == 2 and not regla.bajo)
    if regla.ntr == 0:                                   # root trans
        sube = root if root <= regla.alta else root - 12
        n = octava * 12 + g + sube
    else:                                                # root fixed: el tono más cercano a la nota original
        pc = (root + g) % 12
        n = min((octava * 12 + pc + d for d in (-12, 0, 12)), key=lambda x: abs(x - nota))
    while n < regla.lo and n + 12 <= 127:
        n += 12
    while n > regla.hi and n - 12 >= 0:
        n -= 12
    return n if 0 <= n <= 127 else None


TIPOS_DETECCION = ["M", "m", "7", "M7", "m7", "sus4", "dim", "aug", "m7b5", "6", "m6", "7sus4"]


def detectar_acorde(notas: set[int]) -> tuple[int, str] | None:
    """Acorde a partir de las teclas que se mantienen (como el ACMP del teclado)."""
    if not notas:
        return None
    pcs = {n % 12 for n in notas}
    grave = min(notas) % 12
    if len(pcs) == 1:
        return grave, "M"
    mejor = None
    for r in range(12):
        rel = {(p - r) % 12 for p in pcs}
        for t in TIPOS_DETECCION:
            iv = set(TIPOS[t])
            if not rel <= iv or 0 not in rel:
                continue
            falta = len(iv - rel) - (1 if 7 in iv and 7 not in rel else 0)
            s = (falta, 0 if r == grave else 1, len(iv))
            if mejor is None or s < mejor[0]:
                mejor = (s, r, t)
    if mejor is None:
        return grave, "M"
    return mejor[1], mejor[2]


# ------------------------------------------------------------------ reproductor
class Reproductor:
    """Toca el estilo completo por una salida MIDI. enviar(estado, d1, d2) debe ser thread-safe.
    golpe_kit(nota, vel): si se da, la batería suena con el kit (simulación) en vez de por MIDI."""

    def __init__(self, est: EstiloCompleto, enviar, al_cambiar=None, golpe_kit=None, sintetizador_gm: bool = False):
        self.est = est
        self.enviar = enviar
        self.al_cambiar = al_cambiar
        self.golpe_kit = golpe_kit
        self.gm = sintetizador_gm         # el de Windows no entiende bancos de Yamaha: Rhythm 1 va al canal 10
        self.autofill = True
        self.bpm = est.tempo
        self.root, self.tipo = 0, "M"
        self.main = next((s for s in est.ordenadas() if E.tipo(s) == "main"), None)
        self.actual = None
        self._pedido = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self.th = None
        self._activas: dict = {}           # (canal destino, nota original) -> (canal salida, nota tocada, vel)

    @property
    def sonando(self) -> bool:
        return self.th is not None and self.th.is_alive()

    def _canal(self, dest: int) -> int:
        return 9 if self.gm and dest == 8 else dest

    def inicializar(self):
        for dest, st, d1, d2 in self.est.inicio:
            ch = self._canal(dest)
            if self.gm and st == 0xB0 and d1 in (0, 32):
                continue                   # bancos de Yamaha: el sintetizador GM se quedaría mudo
            self.enviar(st | ch, d1, d2)

    def acorde(self, root: int, tipo: str):
        """Cambiar de acorde mientras suena: las notas largas se vuelven a tocar en el acorde nuevo."""
        with self._lock:
            self.root, self.tipo = root % 12, tipo
            sec = self.actual
            if not sec:
                return
            reglas = self.est.reglas.get(sec, {})
            for (dest, n0), (ch, n1, v) in list(self._activas.items()):
                regla = reglas.get(dest, regla_defecto(dest))
                if regla.fija:
                    continue
                self.enviar(0x80 | ch, n1, 0)
                nueva = convertir(n0, regla, self.root, self.tipo)
                if regla.rtr == 0 or nueva is None:
                    del self._activas[(dest, n0)]
                else:
                    self.enviar(0x90 | ch, nueva, v)
                    self._activas[(dest, n0)] = (ch, nueva, v)

    def pedir(self, seccion: str):
        if seccion not in self.est.secciones:
            return
        t = E.tipo(seccion)
        with self._lock:
            if t == "main" and E.tipo(self.actual or "") in ("intro", "ending"):
                self.main = seccion
            elif t == "main":
                f = E.fill_de(seccion)
                if f not in self.est.secciones and self.main:
                    f = f"Fill In {self.main.split()[-1]}{seccion.split()[-1]}"
                self._pedido = ("pulso", f) if self.autofill and f in self.est.secciones else ("compas", seccion)
                self.main = seccion
            elif t in ("fill", "break"):
                self._pedido = ("pulso", seccion)
            else:
                self._pedido = ("compas", seccion)

    def start(self, seccion: str | None = None):
        self.stop()
        if seccion and E.tipo(seccion) == "main":
            self.main = seccion
        primera = seccion or self.main
        if primera not in self.est.secciones:
            raise ValueError("El estilo no tiene esa sección.")
        self.inicializar()
        self._stop.clear()
        self._pedido = None
        self.th = threading.Thread(target=self._run, args=(primera,), daemon=True)
        self.th.start()

    def stop(self):
        self._stop.set()
        if self.th and threading.current_thread() is not self.th:
            self.th.join(timeout=1)
        self.th = None
        self._silencio()

    def _silencio(self):
        for (dest, n0), (ch, n1, v) in list(self._activas.items()):
            self.enviar(0x80 | ch, n1, 0)
        self._activas.clear()
        for ch in range(8, 16):
            self.enviar(0xB0 | ch, 123, 0)       # all notes off
            self.enviar(0xB0 | ch, 64, 0)

    def _evento(self, sec: str, st: int, d1: int, d2: int):
        est = self.est
        src = st & 0x0F
        dest = est.destino.get(sec, {}).get(src, src)
        hi = st & 0xF0
        ch = self._canal(dest)
        regla = est.reglas.get(sec, {}).get(dest, regla_defecto(dest))
        if hi == 0x90 and d2 > 0:
            if self.golpe_kit is not None and dest in (8, 9):
                self.golpe_kit(d1, d2)
                return
            with self._lock:
                n = d1 if regla.fija else convertir(d1, regla, self.root, self.tipo)
                if n is None:
                    return
                prev = self._activas.pop((dest, d1), None)
                if prev:
                    self.enviar(0x80 | prev[0], prev[1], 0)
                self.enviar(0x90 | ch, n, d2)
                self._activas[(dest, d1)] = (ch, n, d2)
        elif hi == 0x80 or hi == 0x90:
            if self.golpe_kit is not None and dest in (8, 9):
                return
            with self._lock:
                prev = self._activas.pop((dest, d1), None)
                if prev:
                    self.enviar(0x80 | prev[0], prev[1], 0)
        elif hi in (0xB0, 0xE0, 0xC0, 0xD0):
            if self.gm and hi == 0xB0 and d1 in (0, 32):
                return
            self.enviar(hi | ch, d1, d2)

    def _run(self, sec: str):
        est = self.est
        ppq, tc = est.ppq, est.ticks_compas
        tp = tc // est.compas[0]
        t0 = time.perf_counter()
        pos, inicio = 0.0, 0
        while not self._stop.is_set() and sec is not None:
            largo, evs = est.secciones[sec]
            self.actual = sec
            if self.al_cambiar:
                self.al_cambiar(sec)
            spt = 60.0 / max(20.0, self.bpm) / ppq
            pend = [e for e in evs if e[0] >= inicio]
            k, tick, salto = 0, inicio, None
            while tick < largo and not self._stop.is_set():
                ped = None
                with self._lock:
                    if salto is None:
                        ped, self._pedido = self._pedido, None
                if ped is not None:
                    clase, destino = ped
                    paso = tp if clase == "pulso" else tc
                    corte = (tick // paso + 1) * paso
                    salto = (corte, destino, corte % tc if clase == "pulso" else 0)
                limite = min(largo, salto[0]) if salto else largo
                prox = pend[k][0] if k < len(pend) else limite
                objetivo = min(prox, limite, (tick // tp + 1) * tp)
                espera = t0 + pos + (objetivo - inicio) * spt - time.perf_counter()
                if espera > 0.0005:
                    self._stop.wait(min(espera, 0.02))
                    continue
                tick = objetivo
                if tick >= limite:
                    break
                while k < len(pend) and pend[k][0] <= tick:
                    _, st, d1, d2 = pend[k]
                    self._evento(sec, st, d1, d2)
                    k += 1
            if self._stop.is_set():
                break
            fin = min(largo, salto[0]) if salto else largo
            pos += (fin - inicio) * spt
            with self._lock:                      # las notas de la sección que termina no siguen sonando
                for (dest, n0), (ch, n1, v) in list(self._activas.items()):
                    self.enviar(0x80 | ch, n1, 0)
                self._activas.clear()
            if salto:
                sec, inicio = salto[1], salto[2]
            else:
                inicio = 0
                t = E.tipo(sec)
                sec = self.main if t in ("fill", "break", "intro") else None if t == "ending" else sec
        self.actual = None
        self._silencio()
        if self.al_cambiar:
            self.al_cambiar(None)
