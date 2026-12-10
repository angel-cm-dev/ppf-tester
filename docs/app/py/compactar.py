"""Compactar un kit: ocupa menos memoria en el PSR sin que se note al tocar.

- Recorta la cola de cada golpe donde ya casi no suena (con fundido, sin clics), con un largo máximo
  por pieza (bombo, caja, platos…). Solo en muestras one-shot: las que tienen loop no se tocan.
- Une las muestras repetidas (mismo audio guardado dos veces con otro nombre).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

import numpy as np

from ppf_format import Pack, Wave, remove_unused_waves, replace_wave, reparse_voices

# largo máximo razonable de cada pieza, en segundos (con nivel «media»)
LARGO = {"bombo": 1.6, "caja": 1.8, "tom": 2.6, "hihat": 1.8, "ride": 5.0, "crash": 5.5, "perc": 2.2}

# nivel -> (umbral de la cola en dB bajo el pico, factor sobre LARGO)
NIVELES = {"suave": (-66.0, 1.3), "media": (-58.0, 1.0), "fuerte": (-50.0, 0.75)}
# «sin pérdida»: solo se quita el silencio digital del final (por debajo del ruido de 16 bits), que no se oye
SIN_PERDIDA = "sin_perdida"
SILENCIO_DBFS = -90.0


@dataclass
class OpcionesCompactar:
    nivel: str = "media"          # sin_perdida | suave | media | fuerte
    duplicados: bool = True
    proteger: set = field(default_factory=set)   # muestras que usan otros packs: no se cambian


def mb(pack: Pack) -> float:
    """Memoria que ocupa en el teclado (16 bits)."""
    return sum(w.frames * w.channels * 2 for w in pack.waves.values()) / 1e6


def _uso(pack: Pack, solo_kits: bool = False) -> dict[str, list[int]]:
    """muestra -> teclas donde suena. solo_kits: solo las muestras que usan únicamente kits de batería."""
    from contenido import es_kit
    u: dict[str, list[int]] = {}
    otras: set[str] = set()
    for v in pack.voices:
        if solo_kits and not es_kit(v):
            otras.update(s.wave_uid for _, kb, *_r in v.zones() for s in kb.samples)
            continue
        for el, kb, lo, hi, vlo, vhi in v.zones():
            for s in kb.samples:
                u.setdefault(s.wave_uid, [])
                if lo not in u[s.wave_uid]:
                    u[s.wave_uid].append(lo)
    return {k: n for k, n in u.items() if k not in otras}


def recortar_silencio(x: np.ndarray, sr: float) -> np.ndarray:
    """Sin pérdida: quita solo el final que está por debajo de -90 dBFS (silencio digital)."""
    if x.ndim == 1:
        x = x[:, None]
    a = np.abs(x).max(axis=1)
    idx = np.where(a > 10 ** (SILENCIO_DBFS / 20))[0]
    if not len(idx):
        return x
    fin = max(idx[-1] + 1 + int(sr * 0.005), min(len(x), int(sr * 0.02)))
    if len(x) - fin < int(sr * 0.01):
        return x
    return x[:fin].copy()


def recortar(x: np.ndarray, sr: float, tipo: str, nivel: str = "media") -> np.ndarray:
    """Recorta la cola de un golpe. Devuelve el mismo array si no hay nada que ganar."""
    if nivel == SIN_PERDIDA:
        return recortar_silencio(x, sr)
    umbral, factor = NIVELES.get(nivel, NIVELES["media"])
    if x.ndim == 1:
        x = x[:, None]
    a = np.abs(x).max(axis=1)
    if not len(a) or a.max() <= 0:
        return x
    pk = a.max()
    idx = np.where(a > pk * 10 ** (umbral / 20))[0]
    fin = (idx[-1] if len(idx) else len(a)) + int(sr * 0.02)
    fin = min(len(x), fin, int(sr * LARGO.get(tipo, 2.5) * factor))
    fin = max(fin, min(len(x), int(sr * 0.08)))       # nunca menos de 80 ms
    if len(x) - fin < max(int(sr * 0.02), len(x) * 0.03):
        return x
    y = x[:fin].copy()
    n = min(len(y) // 3, int(sr * 0.04))
    if n > 1:
        y[-n:] *= (0.5 + 0.5 * np.cos(np.linspace(0, np.pi, n)))[:, None]
    return y


def _con(w: Wave, x: np.ndarray) -> Wave:
    import copy
    n = copy.copy(w)
    n.samples = x
    n.frames = x.shape[0]
    return n


def unir_duplicados(pack: Pack, proteger: set | None = None) -> list[tuple[str, str]]:
    """Las muestras con el mismo audio pasan a usar una sola. Devuelve [(quitada, conservada)].
    Las de 'proteger' (las usan otros packs) no se quitan."""
    proteger = proteger or set()
    usados = sorted(_uso(pack), key=lambda u: u not in proteger)     # las protegidas quedan como originales
    vistos: dict[str, str] = {}
    cambio: dict[str, str] = {}
    for uid in usados:
        w = pack.waves.get(uid)
        if w is None:
            continue
        h = hashlib.sha1(np.ascontiguousarray(np.round(w.samples * 32768.0).astype(np.int32)).tobytes()
                         + f"{w.channels}/{w.rate}/{w.loop_mode}".encode()).hexdigest()
        if h in vistos and uid not in proteger:
            cambio[uid] = vistos[h]
        else:
            vistos[h] = uid
    if not cambio:
        return []
    for r in pack.resources:
        if r.ext != "uvf":
            continue
        xml = r.get(b"FBIN").decode("utf-8")
        nuevo = re.sub(r"<(waveFile(?:Path)?)>([0-9a-f]{40})</waveFile(?:Path)?>",
                       lambda m: f"<{m.group(1)}>{cambio.get(m.group(2), m.group(2))}</{m.group(1)}>", xml)
        if nuevo != xml:
            r.set(b"FBIN", nuevo.encode("utf-8"))
    res = [(pack.waves[a].name, pack.waves[b].name) for a, b in cambio.items()]
    remove_unused_waves(pack)
    reparse_voices(pack)
    return res


def compactar(pack: Pack, op: OpcionesCompactar | None = None, log=lambda s: None) -> tuple[list[tuple[str, str]], float, float]:
    """Compacta el pack en memoria. Devuelve ([(muestra, cambio)], MB antes, MB después)."""
    from mejora import clasificar
    op = op or OpcionesCompactar()
    mb0 = mb(pack)
    cambios: list[tuple[str, str]] = []
    if op.duplicados:
        log("Buscando muestras repetidas…")
        for quitada, queda in unir_duplicados(pack, op.proteger):
            cambios.append((queda, f"une la copia repetida «{quitada}»"))
    sin_perdida = op.nivel == SIN_PERDIDA
    log("Quitando silencio digital…" if sin_perdida else "Recortando colas…")
    # recortar colas: solo baterías (los sonidos tienen colas largas que no se deben cortar);
    # sin pérdida: todo, porque solo se quita silencio que no se oye
    for uid, notas in _uso(pack, solo_kits=not sin_perdida).items():
        w = pack.waves.get(uid)
        if w is None or w.loop_mode != 0 or uid in op.proteger:
            continue
        tipo = clasificar(w.name, sorted(notas), w)
        y = recortar(w.samples, w.rate, tipo, op.nivel)
        if y is w.samples or y.shape[0] == w.frames:
            continue
        antes = w.frames / w.rate
        replace_wave(pack, uid, _con(w, y))
        cambios.append((w.name, (f"silencio final quitado {antes:.2f} → {y.shape[0] / w.rate:.2f} s" if sin_perdida
                                 else f"cola recortada {antes:.2f} → {y.shape[0] / w.rate:.2f} s")))
    reparse_voices(pack)
    return cambios, mb0, mb(pack)
