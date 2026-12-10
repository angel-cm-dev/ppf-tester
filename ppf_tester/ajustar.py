"""Ajustar un pack a la memoria de un teclado (por ejemplo, un pack de 67 MB para un PSR-S670 de 30 MB).

Aplica los pasos de menor a mayor pérdida de calidad y se detiene en cuanto el pack cabe:

1. Sin pérdida: quitar el silencio digital del final y unir muestras repetidas.
2. Mono en los sonidos cuyos canales izquierdo y derecho son casi iguales (no se nota), y luego en el resto.
3. 22 kHz en los sonidos con menos agudos (lo que se pierde está por encima de 11 kHz y casi no se oye).
4. Lo mismo en el kit de batería, solo si todavía no cabe.

No se quita ninguna voz ni ninguna tecla. Las voces de teclados anteriores (muestras comprimidas) no se tocan.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field

import numpy as np

import compactar as K
import contenido as Ct
from ppf_format import Pack, Voice, orden_archivo, remove_unused_waves, replace_wave, reparse_voices, usa_onda

MARGEN_MB = 1.5          # memoria libre mínima (para packs pequeños)
# Caso real en un PSR-S670 (memoria de 30 MB según Expansion Manager): un pack que aquí mide 28,13 MB
# aparecía como «30 / 30 MB» en Expansion Manager, pero el teclado lo rechazó al instalar («la cantidad de
# datos de onda de la voz es demasiado grande»). Se apunta a un 84 % de la memoria: unos 27 de 30 MB en
# Expansion Manager.
USO_MAXIMO = 0.84


@dataclass
class Paso:
    voz: str
    accion: str          # «mono», «22 kHz», «sin pérdida»
    mb_antes: float
    mb_despues: float
    detalle: str = ""


@dataclass
class Resultado:
    mb0: float
    mb1: float
    objetivo: float
    cabe: bool
    pasos: list[Paso] = field(default_factory=list)


def mb(pack: Pack) -> float:
    """Memoria de muestras (PCM de 16 bits en MB decimales, más las comprimidas tal como están guardadas).
    Expansion Manager cuenta algo más (cabeceras y bloques de memoria). Caso real comprobado: un pack que aquí
    mide 28,13 MB aparece como «30 / 30 MB» en un PSR-S670 y entra; uno de 29,82 MB ya no habría entrado.
    Por eso se deja MARGEN_MB libre."""
    comp = sum(len(r.get(b"FBIN") or b"") for r in pack.resources if r.ext == "APCp" and r.uid in pack.comprimidas)
    return K.mb(pack) + comp / 1e6


def _voz_uvf(pack: Pack, uid: str):
    return next(r for r in pack.resources if r.ext == "uvf" and r.uid == uid)


def _ondas_de(v: Voice) -> set[str]:
    return {s.wave_uid for _, kb, *_r in v.zones() for s in kb.samples}


def _mb_de(pack: Pack, v: Voice) -> float:
    return sum(pack.waves[u].frames * pack.waves[u].channels * 2 for u in _ondas_de(v) if u in pack.waves) / 1e6


PROTEGER: set[str] = set()     # muestras que usan otros packs (se fija desde ajustar(..., proteger=...))


def _compartidas(pack: Pack, v: Voice) -> set[str]:
    """Muestras de 'v' que también usa otra voz u otro pack: no se tocan (cambiarían la otra voz)."""
    from ppf_format import referencias
    otras: set[str] = set(PROTEGER)
    for r in pack.resources:
        if r.ext == "uvf" and r.uid != v.uid:
            otras |= referencias((r.get(b"FBIN") or b"").decode("utf-8", "replace"))
    return otras


# ------------------------------------------------------------------ estéreo -> mono
def correlacion_lr(pack: Pack, v: Voice) -> float | None:
    """Parecido medio entre izquierda y derecha (1 = iguales). None si la voz no tiene zonas estéreo."""
    cs, pesos = [], []
    for _, kb, *_r in v.zones():
        if len(kb.samples) != 2:
            continue
        a, b = (pack.waves.get(s.wave_uid) for s in kb.samples)
        if a is None or b is None or a.uid == b.uid:
            continue
        n = min(a.frames, b.frames)
        x, y = a.samples[:n, 0], b.samples[:n, 0]
        if x.std() == 0 or y.std() == 0:
            continue
        cs.append(float(np.corrcoef(x, y)[0, 1]))
        pesos.append(n)
    return float(np.average(cs, weights=pesos)) if cs else None


def _mezclar_mono(l: np.ndarray, r: np.ndarray) -> np.ndarray:
    """(L+R)/2 conservando la energía (si los canales son distintos, la suma pierde volumen)."""
    n = min(len(l), len(r))
    l, r = l[:n, :1], r[:n, :1]
    m = (l + r) / 2
    e_in = np.sqrt((np.mean(l ** 2) + np.mean(r ** 2)) / 2)
    e_m = np.sqrt(np.mean(m ** 2))
    if e_m > 0:
        m = m * min(e_in / e_m, 10 ** (3 / 20))      # como mucho +3 dB
    pk = np.abs(m).max()
    if pk > 0.995:
        m = m * (0.995 / pk)
    return m


def a_mono(pack: Pack, v: Voice) -> int:
    """Convierte las zonas estéreo (muestra LEFT + RIGHT) de una voz en una sola muestra MONO.
    Devuelve cuántas zonas cambió."""
    res = _voz_uvf(pack, v.uid)
    xml = res.get(b"FBIN").decode("utf-8")
    hechos = 0
    pares = []
    otras = _compartidas(pack, v)
    papel: dict[str, set] = {}                     # onda -> combinaciones en las que aparece
    candidatos = []
    for m in re.finditer(r'<keybank number="\d+">.*?</keybank>', xml, re.S):
        kb = m.group(0)
        lu = re.search(r'<sample position="LEFT">\s*<waveFile(?:Path)?>([0-9a-f]{40})</waveFile(?:Path)?>', kb)
        ru = re.search(r'<sample position="RIGHT">\s*<waveFile(?:Path)?>([0-9a-f]{40})</waveFile(?:Path)?>', kb)
        if lu and ru:
            par = (lu.group(1), ru.group(1))
            candidatos.append(par)
            papel.setdefault(par[0], set()).add(("L",) + par)
            papel.setdefault(par[1], set()).add(("R",) + par)
        for u in re.findall(r"<waveFile(?:Path)?>([0-9a-f]{40})</waveFile(?:Path)?>", kb):
            if not (lu and ru):
                papel.setdefault(u, set()).add(("otra",))
    for par in dict.fromkeys(candidatos):          # sin repetir: una zona estéreo puede usarse en varias teclas
        lu_, ru_ = par
        if (lu_ != ru_ and lu_ in pack.waves and ru_ in pack.waves and not {lu_, ru_} & otras
                and len(papel[lu_]) == 1 and len(papel[ru_]) == 1):
            pares.append(par)
    for lu, ru in pares:
        if lu not in pack.waves or ru not in pack.waves:
            continue
        wl, wr = pack.waves[lu], pack.waves[ru]
        nw = copy.copy(wl)
        nw.samples = _mezclar_mono(wl.samples, wr.samples)
        nw.frames, nw.channels = nw.samples.shape[0], 1
        nuevo = replace_wave(pack, lu, nw)
        xml = res.get(b"FBIN").decode("utf-8")

        def keybank(mm):
            kb = mm.group(0)
            if not usa_onda(kb, nuevo) or not usa_onda(kb, ru):
                return kb
            kb = re.sub(r'\s*<sample position="RIGHT">.*?</sample>', "", kb, count=1, flags=re.S)
            return kb.replace('<sample position="LEFT">', '<sample position="MONO">', 1)
        xml = re.sub(r'<keybank number="\d+">.*?</keybank>', keybank, xml, flags=re.S)
        res.set(b"FBIN", xml.encode("utf-8"))
        hechos += 1

    # cada forma de onda: maxSampleCount = 1 si ya no le quedan zonas estéreo
    def waveform(mm):
        wf = mm.group(0)
        if 'position="RIGHT"' not in wf:
            wf = re.sub(r"<maxSampleCount>\d+</maxSampleCount>", "<maxSampleCount>1</maxSampleCount>", wf, count=1)
        return wf
    xml = res.get(b"FBIN").decode("utf-8")
    res.set(b"FBIN", re.sub(r'<waveform number="\d+">.*?</waveform>', waveform, xml, flags=re.S).encode("utf-8"))
    remove_unused_waves(pack)
    reparse_voices(pack)
    return hechos


# ------------------------------------------------------------------ 44,1 -> 22,05 kHz
def agudos_db(pack: Pack, v: Voice, corte: float = 11000.0) -> float:
    """Energía por encima de 'corte' respecto al total (dB, mediana de las muestras). Más negativo = más oscuro."""
    vals = []
    for u in _ondas_de(v):
        w = pack.waves.get(u)
        if w is None or w.frames < 256:
            continue
        x = w.samples[: min(w.frames, 1 << 16), 0]
        X = np.abs(np.fft.rfft(x)) ** 2
        f = np.fft.rfftfreq(len(x), 1 / w.rate)
        vals.append(10 * np.log10((X[f > corte].sum() + 1e-12) / (X.sum() + 1e-12)))
    return float(np.median(vals)) if vals else 0.0


def _remuestrear(x: np.ndarray, m: int) -> np.ndarray:
    """Cambia la longitud de x a m muestras por FFT, con una transición suave cerca del corte (sin «ringing»)."""
    n = x.shape[0]
    pad = max(256, n // 20)
    xp = np.concatenate([x, np.zeros((pad, x.shape[1]))])
    mp = int(round(xp.shape[0] * m / n))
    X = np.fft.rfft(xp, axis=0)
    k = min(len(X), mp // 2 + 1)
    Y = np.zeros((mp // 2 + 1, x.shape[1]), complex)
    Y[:k] = X[:k]
    t = max(1, int(k * 0.06))                     # 6 % superior: bajada en coseno
    Y[k - t:k] *= (0.5 + 0.5 * np.cos(np.linspace(0, np.pi, t)))[:, None]
    y = np.fft.irfft(Y, mp, axis=0)[:m] * (mp / xp.shape[0])
    pk = np.abs(y).max()
    return y * (0.999 / pk) if pk > 0.999 else y


def empalmar_loop(y: np.ndarray, ls: int, le: int, sr: float, ms: float = 12.0) -> np.ndarray:
    """Que el loop vuelva a empezar sin clic: los últimos milisegundos antes de 'le' se funden con los que hay
    antes de 'ls' (el mismo sonido un ciclo antes), y la muestra 'le' queda igual a la 'ls'."""
    if le <= ls or le >= len(y):
        return y
    k = min(ls, (le - ls) // 4, int(sr * ms / 1000))
    y = y.copy()
    if k >= 4:
        a = (0.5 - 0.5 * np.cos(np.linspace(0, np.pi, k)))[:, None]
        y[le - k:le] = y[le - k:le] * (1 - a) + y[ls - k:ls] * a
    y[le] = y[ls]
    return y


def a_22k(pack: Pack, v: Voice) -> int:
    """Baja a la mitad la frecuencia de muestreo de las muestras de una voz (44,1 -> ~22,05 kHz).
    Los loops se ajustan para que sigan sin clics: la longitud del loop queda entera."""
    res = _voz_uvf(pack, v.uid)
    xml = res.get(b"FBIN").decode("utf-8")
    def datos(b):
        u = re.search(r"<waveFile(?:Path)?>([0-9a-f]{40})</waveFile(?:Path)?>", b)
        ls = re.search(r"<loopStartPoint>(\d+)</loopStartPoint>", b)
        le = re.search(r"<loopEndPoint>(\d+)</loopEndPoint>", b)
        ss = re.search(r"<sampleSize>(\d+)</sampleSize>", b)
        return (u.group(1) if u else None, int(ls.group(1)) if ls else 0, int(le.group(1)) if le else 0,
                int(ss.group(1)) if ss else None)

    zonas = [[datos(s.group(1)) for s in re.finditer(r'<sample position="[A-Z]+">(.*?)</sample>', kb.group(0), re.S)]
             for kb in re.finditer(r'<keybank number="\d+">.*?</keybank>', xml, re.S)]
    loops: dict[str, set] = {}
    for z in zonas:
        for u, ls, le, _ in z:
            if u:
                loops.setdefault(u, set()).add((ls, le))
    otras = _compartidas(pack, v)

    def proporcion(uid):
        w = pack.waves.get(uid)
        if w is None or w.rate < 40000 or w.frames < 64 or uid in otras or len(loops.get(uid, ())) != 1:
            return None                                # no se toca (o usa loops distintos según la zona)
        ls, le = next(iter(loops[uid]))
        largo = le - ls
        return round(largo / 2) / largo if w.loop_mode != 0 and largo > 8 else 0.5

    # una zona se baja entera o no se baja: izquierda y derecha con la misma proporción
    malas: set[str] = set()
    cambio = True
    while cambio:
        cambio = False
        for z in zonas:
            us = [u for u, *_ in z if u]
            ps = {None if u in malas else proporcion(u) for u in us}
            if us and (None in ps or len(ps) > 1) and not set(us) <= malas:
                malas |= set(us)
                cambio = True
    hechos = 0
    for uid in dict.fromkeys(u for z in zonas for u, *_ in z if u and u not in malas):
        w = pack.waves[uid]
        ratio = proporcion(uid)
        ls, le = next(iter(loops[uid]))
        largo = le - ls
        nf = max(1, int(round(w.frames * ratio)))
        nw = copy.copy(w)
        nw.samples = _remuestrear(w.samples, nf)
        nw.frames = nf
        nw.rate = w.rate * ratio
        if hasattr(nw, "_rate_raw"):
            del nw._rate_raw
        nw.markers = {k: (min(nf, int(round(p * ratio))), nm) for k, (p, nm) in w.markers.items()}
        n_ls, n_le = int(round(ls * ratio)), min(nf, int(round(ls * ratio)) + int(round(largo * ratio)))

        def tam(ss, le=le, n_le=n_le, nf=nf, ratio=ratio, frames=w.frames):
            # parte que suena de cada zona: se escala igual que el audio (algunas notas no usan el archivo entero)
            if ss is None:
                return None
            if ss >= le:
                return min(nf + max(0, ss - frames), n_le + (ss - le))
            return min(nf, int(round(ss * ratio)))
        if w.loop_mode != 0 and largo > 8:
            nw.samples = empalmar_loop(nw.samples, n_ls, n_le, nw.rate)
        # tamaño original de cada zona que usa esta onda (replace_wave lo recorta; se escala desde el original)
        originales = iter([datos(s.group(1))[3] for s in re.finditer(r'<sample position="[A-Z]+">(.*?)</sample>', xml, re.S)
                           if datos(s.group(1))[0] == uid])
        nuevo = replace_wave(pack, uid, nw)
        xml = res.get(b"FBIN").decode("utf-8")

        def muestra(sm, nuevo=nuevo, n_ls=n_ls, n_le=n_le, tam=tam, originales=originales):
            # cada <sample> que usa esta onda (una zona puede tener izquierda y derecha)
            b = sm.group(0)
            if not usa_onda(b, nuevo):
                return b
            n_ss = tam(next(originales, None))
            b = re.sub(r"<loopStartPoint>\d+</loopStartPoint>", f"<loopStartPoint>{n_ls}</loopStartPoint>", b, count=1)
            b = re.sub(r"<loopEndPoint>\d+</loopEndPoint>", f"<loopEndPoint>{n_le}</loopEndPoint>", b, count=1)
            if n_ss is not None:
                b = re.sub(r"<sampleSize>\d+</sampleSize>", f"<sampleSize>{n_ss}</sampleSize>", b, count=1)
            return b

        def keybank(mm, nuevo=nuevo, rate=nw.rate):
            kb = mm.group(0)
            if not usa_onda(kb, nuevo):
                return kb
            kb = re.sub(r"<samplingFrequency>[^<]*</samplingFrequency>", f"<samplingFrequency>{rate:.6f}</samplingFrequency>", kb, count=1)
            return re.sub(r'<sample position="[A-Z]+">.*?</sample>', muestra, kb, flags=re.S)
        xml = re.sub(r'<keybank number="\d+">.*?</keybank>', keybank, xml, flags=re.S)
        res.set(b"FBIN", xml.encode("utf-8"))
        hechos += 1
    reparse_voices(pack)
    return hechos


# ------------------------------------------------------------------ plan
def ajustar(pack: Pack, objetivo_mb: float, log=lambda s: None, proteger: set | None = None) -> Resultado:
    """Reduce el pack (en memoria) hasta que ocupe como mucho objetivo_mb. No quita voces ni teclas.
    'proteger': muestras que usan otros packs (no se cambian, para no romperlos)."""
    global PROTEGER
    PROTEGER = set(proteger or ())
    meta = min(objetivo_mb - MARGEN_MB, objetivo_mb * USO_MAXIMO)
    activa = pack.activa
    mb0 = mb(pack)
    r = Resultado(round(mb0, 2), round(mb0, 2), objetivo_mb, mb0 <= meta)

    if mb0 <= meta:
        return r                     # ya cabe: no se toca nada

    def hecho(voz, accion, antes, detalle=""):
        r.pasos.append(Paso(voz, accion, round(antes, 2), round(mb(pack), 2), detalle))
        log(f"{accion}: {voz} ({antes:.2f} → {mb(pack):.2f} MB)")

    # 1. sin pérdida
    antes = mb(pack)
    cambios, _a, _b = K.compactar(pack, K.OpcionesCompactar(K.SIN_PERDIDA, proteger=PROTEGER))
    if cambios:
        hecho("todo el pack", "sin pérdida", antes, f"{len(cambios)} muestras")

    def voces(kits: bool):
        return [v for v in orden_archivo(pack) if Ct.es_kit(v) == kits and any(True for _ in v.zones())]

    def por_uid(u):
        return next(v for v in pack.voices if v.uid == u)

    # 2. mono: primero los sonidos con L y R más parecidos; 3. 22 kHz: primero los más oscuros
    for kits in (False, True):
        candidatas = [(correlacion_lr(pack, v), v.name, v.uid) for v in voces(kits)]
        for c, nombre, uid in sorted([x for x in candidatas if x[0] is not None], key=lambda x: -x[0]):
            if mb(pack) <= meta:
                break
            antes = mb(pack)
            n = a_mono(pack, por_uid(uid))
            if n:
                hecho(nombre, "mono", antes, f"{n} zonas · parecido L/R {c * 100:.0f} %")
        oscuras = sorted(((agudos_db(pack, v), v.name, v.uid) for v in voces(kits)), key=lambda x: x[0])
        for hf, nombre, uid in oscuras:
            if mb(pack) <= meta:
                break
            antes = mb(pack)
            n = a_22k(pack, por_uid(uid))
            if n:
                hecho(nombre, "22 kHz", antes, f"{n} muestras · agudos {hf:.0f} dB")
        if mb(pack) <= meta:
            break
    pack.activa = activa
    reparse_voices(pack)
    r.mb1 = round(mb(pack), 2)
    r.cabe = mb(pack) <= meta
    return r


def texto(r: Resultado) -> str:
    if not r.pasos and r.cabe:
        return f"{r.mb0:.2f} MB: ya cabe en {r.objetivo:.0f} MB, no hace falta reducir nada."
    lin = [f"{r.mb0:.2f} MB → {r.mb1:.2f} MB (objetivo {r.objetivo:.0f} MB): " + ("CABE" if r.cabe else "NO CABE")]
    for p in r.pasos:
        lin.append(f"  · {p.accion:<12} {p.voz:<24} {p.mb_antes:6.2f} → {p.mb_despues:6.2f} MB   {p.detalle}")
    return "\n".join(lin)
