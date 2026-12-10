"""Puente entre la web app (JavaScript) y el núcleo de PPF Tester (Python en Pyodide).

Todo devuelve JSON (texto) o bytes, para pasarlo fácil al hilo de la interfaz.
"""
from __future__ import annotations

import io
import json
import struct

import numpy as np

import analisis
import compat
import contenido
import demo
import estilos
import grooves
import importar_wav as I
import motor
import ppf_format as P

ESTADO: dict = {"pack": None, "engine": None, "voz": 0, "estilo": None,
               "bytes": None, "nombre": "", "original": None, "mejorado": None, "version": "original"}


def _bytes(data) -> bytes:
    """Bytes desde JavaScript (Uint8Array) o desde Python."""
    if hasattr(data, "to_bytes"):
        return data.to_bytes()
    return bytes(data)


def _disp() -> set[int]:
    e = ESTADO["engine"]
    if e is None:
        return set()
    return {n for _, _, lo, hi, _, _ in e.voice.zones() for n in range(lo, hi + 1)}


def _nombre_nota(n: int) -> str:
    return estilos.nombre_nota(n)


# ------------------------------------------------------------------ kit
def abrir_kit(data, nombre: str) -> str:
    data = _bytes(data)
    pack = P.load_pack_bytes(data, nombre)
    if not pack.voices:
        raise ValueError("El pack no tiene voces.")
    ESTADO.update(pack=pack, bytes=data, nombre=nombre, original=pack, mejorado=None, version="original")
    c = contenido.analizar(pack)
    # empieza por el primer kit de batería; si no hay, por el primer sonido que se pueda tocar
    ini = next((v.indice for v in c.kits if v.reproducible), None)
    if ini is None:
        ini = next((v.indice for v in c.voces if v.reproducible and v.clase == "sonido"), 0)
    return elegir_voz(ini)


def _teclas(v) -> dict:
    """Teclas que se preparan para tocar: en un kit, todas las que suenan; en un sonido (piano, cuerdas…),
    dos octavas centrales para no llenar la memoria del teléfono."""
    kit = contenido.es_kit(v)
    zonas: dict = {}
    for el, kb, lo, hi, vlo, vhi in v.zones():
        for n in range(lo, (min(hi, lo + 60) if kit else hi) + 1):
            zonas.setdefault(n, []).append((el, kb, vlo, vhi))
    if kit or not zonas:
        return zonas
    centro = [n for n in range(48, 73) if n in zonas]
    if not centro:
        ns = sorted(zonas)
        m = ns[len(ns) // 2]
        centro = [n for n in ns if abs(n - m) <= 12]
    return {n: zonas[n] for n in centro}


def _voz_dict(v) -> dict:
    return {"indice": v.indice, "nombre": v.nombre, "clase": v.clase, "tipo": v.tipo, "teclas": v.teclas,
            "muestras": v.muestras, "mb": v.mb, "rango": v.rango, "reproducible": v.reproducible, "faltan": v.faltan}


def _extra_dict(e) -> dict:
    return {"indice": e.indice, "nombre": e.nombre, "ext": e.ext, "kb": e.kb}


def contenido_dict() -> dict:
    c = contenido.analizar(ESTADO["pack"])
    return {"resumen": contenido.resumen(c), "faltan": len(c.faltan), "kits": len(c.kits), "sonidos": len(c.sonidos),
            "internas": len(c.internas), "voces": [_voz_dict(v) for v in c.voces],
            "estilos": [_extra_dict(e) for e in c.estilos], "registros": [_extra_dict(e) for e in c.registros],
            "otros": [_extra_dict(e) for e in c.otros], "mb_total": c.mb_total}


def abrir_estilo_pack(indice) -> str:
    """Abre un estilo que viene dentro del pack."""
    nombre, data = contenido.estilo_bytes(ESTADO["original"], int(indice))
    ESTADO["estilo"] = estilos.leer_bytes(data, nombre + ".sty")
    return estilo_json()


def elegir_voz(i: int) -> str:
    pack = ESTADO["pack"]
    v = pack.voices[int(i)]
    if not any(s.wave_uid in pack.waves for _e, kb, *_r in v.zones() for s in kb.samples):
        if v.voice_type == "EKB_LEGACY":
            raise ValueError(f"«{v.name}» viene en el formato de teclados anteriores (muestras comprimidas): "
                             "el teclado la toca, pero la app todavía no puede reproducirla.")
        raise ValueError(f"«{v.name}» no tiene muestras en este pack: usa sonidos internos del teclado o muestras de otros packs.")
    ESTADO["voz"] = int(i)
    ESTADO["engine"] = motor.Engine(pack, v)
    ESTADO["engine"].settings.humanizar = False
    notas = {}
    kit = contenido.es_kit(v)
    for n, zs in _teclas(v).items():
        d = notas.setdefault(n, {"nota": n, "capas": 0, "muestra": ""})
        for el, kb, vlo, vhi in zs:
            d["capas"] += 1
            w = pack.waves.get(kb.samples[0].wave_uid) if kb.samples else None
            if w is not None and vhi == 127:
                d["muestra"] = w.name
    lista = []
    for n in sorted(notas):
        d = notas[n]
        if kit:
            d["nombre"] = I.GM.get(n) or estilos.PERCUSION.get(n) or d["muestra"] or P.note_name(n)
        else:
            d["nombre"] = P.note_name(n)
        d["tecla"] = P.note_name(n)
        lista.append(d)
    mem = analisis.memory_bytes(pack)
    info = {
        "nombre": pack.title if pack.title != "?" else pack.path.rsplit(".", 1)[0],
        "archivo": pack.path,
        "voces": [x.name for x in pack.voices],
        "voz": int(i),
        "tipo": v.voice_type,
        "es_kit": kit,
        "contenido": contenido_dict(),
        "muestras": len(pack.waves),
        "mb": round(mem / 1e6, 2),
        "notas": lista,
    }
    info["version"] = ESTADO["version"]
    info["hay_mejorado"] = ESTADO["mejorado"] is not None
    if ESTADO["estilo"] is not None:
        info["faltan"] = _faltan()
    return json.dumps(info)


def _recortar(x: np.ndarray, sr: int = motor.SR) -> np.ndarray:
    a = np.abs(x).max(axis=1) if x.ndim == 2 else np.abs(x)
    idx = np.where(a > 10 ** (-72 / 20))[0]
    if not len(idx):
        return x[:1]
    largo = 6 if ESTADO["engine"] is None or contenido.es_kit(ESTADO["engine"].voice) else 4
    fin = min(len(x), idx[-1] + int(sr * 0.01), int(sr * largo))
    return x[:fin]


def plan_banco() -> str:
    """Qué renderizar: por nota, sus capas de velocidad reales y la curva de velocidad (dB) del teclado.
    La app renderiza una vez por capa y ajusta el volumen de cada golpe con la curva."""
    e = ESTADO["engine"]
    cortes: dict[int, set[int]] = {}
    elem: dict[int, object] = {}
    for n, zs in _teclas(e.voice).items():
        for el, kb, vlo, vhi in zs:
            cortes.setdefault(n, {1}).add(max(1, vlo))
            cortes[n].add(min(128, vhi + 1))
            elem.setdefault(n, el)
    plan = []
    for n in sorted(cortes):
        c = sorted(x for x in cortes[n] if 1 <= x <= 128)
        if c[-1] != 128:
            c.append(128)
        capas = [[a, b - 1, b - 1] for a, b in zip(c, c[1:]) if b > a]
        es = e.sound.get(elem[n].number, motor.ElementSound(elem[n].number))
        db = [round(float(e.velocity_db(es, max(1, v))), 2) for v in range(128)]
        plan.append({"nota": n, "capas": capas, "db": db})
    return json.dumps(plan)


def render_lote(pedidos_json: str):
    """pedidos: [[nota, velocidad], ...] -> (json meta, bytes float32 L/R intercalado).
    meta: [[nota, vel, inicio, frames, grupo], ...] (inicio en floats)."""
    e = ESTADO["engine"]
    meta, partes, pos = [], [], 0
    for n, v in json.loads(pedidos_json):
        buf, g = e.render(int(n), int(v))
        x = _recortar(np.asarray(buf, np.float32))
        flat = np.ascontiguousarray(x, np.float32).reshape(-1)
        meta.append([int(n), int(v), pos, len(x), int(g)])
        partes.append(flat)
        pos += len(flat)
    data = np.concatenate(partes).astype(np.float32).tobytes() if partes else b""
    return json.dumps(meta), data


# ------------------------------------------------------------------ mejorar y compactar
SOLO_COMPACTAR = dict(intensidad=0.0, correcciones=True, procesado=False, balance=False, afinar_toms=False,
                      hihat=False, abrir_filtro=False, capas="0", fase=False)


def plantillas() -> str:
    import mejora
    import modelos
    nombres = ["Solo compactar"] + list(mejora.PLANTILLAS)
    return json.dumps({"plantillas": nombres, "modelos": list(modelos.MODELOS),
                       "notas": {k: m.nota for k, m in modelos.MODELOS.items()}})


def mejorar_kit(opciones_json: str) -> str:
    """Mejora una copia del kit original. opciones: modelo, plantilla, compactar ('' | suave | media | fuerte), capas."""
    import mejora
    import modelos
    o = json.loads(opciones_json)
    pack = P.load_pack_bytes(ESTADO["bytes"], ESTADO["nombre"])
    # se trabaja con la voz elegida (kit o sonido), no con todo mezclado
    P.usar_voz(pack, pack.voices[ESTADO["voz"]].uid)
    plantilla = o.get("plantilla") or "Worship moderno"
    base = SOLO_COMPACTAR if plantilla == "Solo compactar" else mejora.PLANTILLAS[plantilla]
    op = mejora.OpcionesMejora(**base)
    op.modelo = o.get("modelo") or modelos.POR_DEFECTO
    op.compactar = o.get("compactar") or ""
    if o.get("capas") == "0":
        op.capas = "0"
    filas, avisos, mb0, mb1 = mejora.mejorar(pack, op)
    data = pack.to_bytes()
    chk = P.load_pack_bytes(data, ESTADO["nombre"])    # orden del archivo: ESTADO["voz"] sigue valiendo    # orden del archivo: ESTADO["voz"] sigue valiendo
    if chk.errors or not chk.voices:
        raise ValueError("El kit mejorado no pasó la verificación; no se guardó nada.")
    ESTADO["mejorado"] = chk
    ESTADO["mejorado_bytes"] = data
    ESTADO["mejorado_sufijo"] = "_PRO_" + op.modelo.replace("PSR-", "")
    return json.dumps({
        "mb0": round(mb0, 3), "mb1": round(mb1, 3),
        "filas": [{"nombre": f.nombre, "tipo": mejora.NOMBRE_TIPO.get(f.tipo, f.tipo), "cambios": f.cambios} for f in filas],
        "avisos": avisos,
        "compat": [{"modelo": n, "estado": e, "texto": t} for n, e, t in modelos.compatibilidad(mb1)],
        "sufijo": ESTADO["mejorado_sufijo"],
    })


def ajustar_pack(modelo: str) -> str:
    """Reduce TODO el pack hasta que quepa en la memoria del teclado (sin quitar voces ni teclas)."""
    import ajustar as AJ
    import modelos
    m = modelos.MODELOS[modelo]
    pack = P.load_pack_bytes(ESTADO["bytes"], ESTADO["nombre"])
    r = AJ.ajustar(pack, m.memoria_mb)
    data = pack.to_bytes()
    chk = P.load_pack_bytes(data, ESTADO["nombre"])
    if chk.errors or not chk.voices:
        raise ValueError("El pack ajustado no pasó la verificación; no se guardó nada.")
    ESTADO["mejorado"] = chk
    ESTADO["mejorado_bytes"] = data
    ESTADO["mejorado_sufijo"] = "_" + m.nombre.replace("PSR-", "")
    return json.dumps({
        "mb0": r.mb0, "mb1": r.mb1, "cabe": r.cabe, "objetivo": m.memoria_mb,
        "filas": [{"nombre": x.voz, "tipo": x.accion, "cambios": [f"{x.mb_antes:.2f} → {x.mb_despues:.2f} MB · {x.detalle}"]}
                  for x in r.pasos],
        "avisos": [] if r.cabe else [f"Ni así cabe en {m.nombre}: habría que quitar alguna voz."],
        "compat": [{"modelo": n, "estado": e, "texto": t} for n, e, t in modelos.compatibilidad(r.mb1)],
        "sufijo": ESTADO["mejorado_sufijo"],
    })


def usar_version(cual: str) -> str:
    """Escuchar el kit 'original' o el 'mejorado'."""
    if cual == "mejorado" and ESTADO["mejorado"] is not None:
        ESTADO["pack"], ESTADO["version"] = ESTADO["mejorado"], "mejorado"
    else:
        ESTADO["pack"], ESTADO["version"] = ESTADO["original"], "original"
    return elegir_voz(min(ESTADO["voz"], len(ESTADO["pack"].voices) - 1))


def guardar_mejorado() -> bytes:
    if ESTADO.get("mejorado_bytes") is None:
        raise ValueError("Primero mejora el kit.")
    return ESTADO["mejorado_bytes"]


# ------------------------------------------------------------------ revisión
def revisar() -> str:
    pack = ESTADO["pack"]
    v = pack.voices[ESTADO["voz"]]
    rep = analisis.analyze_voice(pack, v)
    probs = [{"nivel": p.level, "texto": p.text} for p in rep.problems]
    comp = [{"modelo": r.modelo, "estado": r.estado, "resumen": r.resumen, "detalles": r.detalles}
            for r in compat.revisar(pack)]
    return json.dumps({"problemas": probs, "compat": comp})


# ------------------------------------------------------------------ ritmos
def ritmos() -> str:
    disp = _disp()
    out = {}
    for nombre, (pasos, sub, notas) in grooves.PATRONES.items():
        ev = []
        for st, n, v in notas:
            m = grooves.adaptar(n, disp)
            if m is not None:
                ev.append([st, m, v])
        out[nombre] = {"pasos": pasos, "sub": sub, "eventos": ev}
    return json.dumps(out)


# ------------------------------------------------------------------ estilos
def _faltan() -> dict:
    est = ESTADO["estilo"]
    disp = _disp()
    f = estilos.faltantes(est, disp)
    total = sum(est.notas().values()) or 1
    return {"lista": [[_nombre_nota(n), c] for n, c in f],
            "pct": round(100 * sum(c for _, c in f) / total)}


def abrir_estilo(data, nombre: str) -> str:
    import os
    import tempfile
    d = tempfile.mkdtemp()
    p = os.path.join(d, nombre)
    with open(p, "wb") as f:
        f.write(_bytes(data))
    est = estilos.leer(p)
    ESTADO["estilo"] = est
    return estilo_json()


def estilo_json() -> str:
    est = ESTADO["estilo"]
    disp = _disp()
    mapa = {n: grooves.adaptar(n, disp) for n in est.notas()}
    secs = {}
    for s in est.ordenadas():
        sec = est.secciones[s]
        ev = [[t, mapa[n], v, ch] for t, n, v, ch in sec.eventos if mapa.get(n) is not None]
        secs[s] = {"largo": sec.largo, "compases": est.compases(s), "tipo": sec.tipo,
                   "etiqueta": estilos.etiqueta(s), "eventos": ev}
    return json.dumps({"nombre": est.nombre, "tempo": est.tempo, "compas": list(est.compas), "ppq": est.ppq,
                       "orden": est.ordenadas(), "secciones": secs,
                       "ganancia": {str(k): v for k, v in est.ganancia.items()},
                       "faltan": _faltan() if disp else None})


# ------------------------------------------------------------------ demo
def _wav16(x: np.ndarray, sr: int = motor.SR) -> bytes:
    y = (np.clip(x, -1, 1) * 32767).astype("<i2")
    b = io.BytesIO()
    n = y.size * 2
    b.write(b"RIFF" + struct.pack("<I", 36 + n) + b"WAVEfmt " +
            struct.pack("<IHHIIHH", 16, 1, 2, sr, sr * 4, 4, 16) + b"data" + struct.pack("<I", n))
    b.write(y.tobytes())
    return b.getvalue()


def crear_demo(opciones_json: str) -> bytes:
    o = json.loads(opciones_json)
    e = motor.Engine(ESTADO["pack"], ESTADO["pack"].voices[ESTADO["voz"]])
    est = ESTADO["estilo"] if o.get("estilo") else None
    x = demo.demo_kit(e, o.get("ritmos", []), float(o.get("bpm", 76)), int(o.get("compases", 4)),
                      bool(o.get("recorrido", True)), est, o.get("bpm_estilo"))
    return _wav16(x)
