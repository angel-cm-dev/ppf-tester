"""Panel de estilo (.sty): toca la batería de un estilo Yamaha con el kit, con los botones de un PSR-S."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QLabel, QPushButton, QSpinBox

import estilos as E
from qt_fx import caption, icon
from qt_pages import btn, hbox, vbox
from qt_theme import C

FILTRO = "Estilos Yamaha (*.sty *.prs *.sst *.bcs *.pcs *.fps);;Todos los archivos (*)"
GRUPOS = [("INTRO", ["Intro A", "Intro B", "Intro C", "Intro D"]),
          ("MAIN", ["Main A", "Main B", "Main C", "Main D"]),
          ("", ["Fill In BA"]),
          ("ENDING", ["Ending A", "Ending B", "Ending C", "Ending D"])]
OPCIONALES = {"Intro D", "Ending D"}   # solo en algunos estilos

_paneles: list["PanelEstilo"] = []


class PanelEstilo(QFrame):
    """tocar_factory() -> (tocar(nota, vel, ganancia), notas disponibles). Puede lanzar excepción."""

    def __init__(self, ctx, tocar_factory, compacto: bool = False, al_iniciar=None):
        super().__init__()
        self.setObjectName("Card")
        self.ctx = ctx
        self.factory = tocar_factory
        self.al_iniciar = al_iniciar      # para parar otros ritmos de la página
        self.player: E.Reproductor | None = None
        self.disp: set[int] = set()
        self.intro_sel: str | None = None
        self.main_sel: str | None = None
        _paneles.append(self)
        root = vbox(self, 16, 8)
        root.setContentsMargins(16, 10, 16, 12)
        top = hbox(None, 0, 10)
        top.addWidget(caption("Estilo del teclado (.sty)"))
        self.lbl = QLabel("Carga un estilo de tu PSR para oír su batería con este kit.")
        self.lbl.setObjectName("Mut")
        top.addWidget(self.lbl)
        self.falta = QLabel("")
        self.falta.setStyleSheet(f"color:{C['coral']};")
        top.addWidget(self.falta, 1)
        from PySide6.QtWidgets import QComboBox
        self.cb_pack = QComboBox()
        self.cb_pack.setToolTip("Estilos que vienen dentro del pack: se cargan solos al abrirlo")
        self.cb_pack.setMinimumWidth(170)
        self.cb_pack.activated.connect(lambda i: usar_estilo_pack(self.ctx, i))
        self.cb_pack.setVisible(False)
        top.addWidget(self.cb_pack)
        b_acomp = btn("Con acompañamiento…", "music")
        b_acomp.setToolTip("Abre una ventana que toca el estilo completo (bajo, acordes, pads…) siguiendo el acorde que elijas,\n"
                           "por el sintetizador de Windows o por tu PSR")
        b_acomp.clicked.connect(lambda: abrir_acompanamiento(self.ctx))
        top.addWidget(b_acomp)
        b_load = btn("Cargar estilo…", "folder")
        b_load.setToolTip("Archivos .sty de tu PSR (USB o PC). Solo suena la batería del estilo, con tu kit.")
        b_load.clicked.connect(self.cargar)
        top.addWidget(b_load)
        root.addLayout(top)

        fila = hbox(None, 0, 6)
        self.botones: dict[str, QPushButton] = {}
        for titulo, secs in GRUPOS:
            if titulo:
                t = QLabel(titulo)
                t.setStyleSheet(f"color:{C['mut']}; font-size:10px; font-weight:700; letter-spacing:1px;")
                fila.addWidget(t)
            for s in secs:
                b = QPushButton(E.etiqueta(s).split()[-1] if titulo else "BREAK")
                b.setObjectName("Sty")
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setFixedHeight(30)
                b.setMinimumWidth(34 if titulo else 64)
                b.setToolTip(self._tip(s))
                b.clicked.connect(lambda _=False, s=s: self.boton(s))
                self.botones[s] = b
                fila.addWidget(b)
            fila.addSpacing(8)
        fila.addStretch(1)
        root.addLayout(fila)
        abajo = fila
        self.chk_fill = QCheckBox("Auto Fill")
        self.chk_fill.setChecked(True)
        self.chk_fill.setToolTip("Como en el PSR: al pulsar un Main suena su Fill antes de cambiar.\n"
                                 "Pulsar el Main que ya suena toca su Fill.")
        self.chk_fill.toggled.connect(lambda v: self.player and setattr(self.player, "autofill", v))
        abajo.addWidget(self.chk_fill)
        abajo.addWidget(QLabel("Tempo"))
        self.sp_tempo = QSpinBox()
        self.sp_tempo.setRange(30, 300)
        self.sp_tempo.setValue(100)
        self.sp_tempo.setFixedWidth(72)
        self.sp_tempo.valueChanged.connect(lambda v: self.player and setattr(self.player, "bpm", float(v)))
        abajo.addWidget(self.sp_tempo)
        self.b_reset = btn("", "refresh", tip="Tempo original del estilo")
        self.b_reset.clicked.connect(lambda: self.estilo and self.sp_tempo.setValue(round(self.estilo.tempo)))
        abajo.addWidget(self.b_reset)
        self.now = QLabel("")
        self.now.setMinimumWidth(58)
        self.now.setStyleSheet(f"color:{C['gold']}; font-weight:700;")
        abajo.addWidget(self.now)
        self.b_start = btn("Start", "play", primary=True)
        self.b_start.setToolTip("START/STOP del estilo")
        self.b_start.clicked.connect(self.start_stop)
        abajo.addWidget(self.b_start)
        self.setStyleSheet(f"""
QPushButton#Sty {{ background: {C['card2']}; border: 1px solid {C['line2']}; border-radius: 6px; padding: 2px 8px;
                   color: {C['fg']}; font-weight: 700; }}
QPushButton#Sty:hover {{ border-color: {C['gold']}; }}
QPushButton#Sty:disabled {{ color: {C['line2']}; border-color: {C['line']}; background: transparent; }}
QPushButton#Sty[estado="sel"] {{ border: 1px solid {C['gold']}; color: {C['gold']}; }}
QPushButton#Sty[estado="on"] {{ background: {C['gold']}; border-color: {C['gold']}; color: #1a1007; }}
""")
        self._refrescar()

    # ------------------------------------------------------------- datos
    @property
    def estilo(self) -> E.Estilo | None:
        return getattr(self.ctx, "estilo", None)

    @staticmethod
    def _tip(s: str) -> str:
        t = E.tipo(s)
        return {"intro": f"{s}: suena una vez al empezar y pasa al Main elegido",
                "main": f"{s}: patrón principal en bucle. Mientras suena, pulsarlo toca su Fill",
                "break": "Break (Fill In BA): un compás de corte y vuelve al Main",
                "ending": f"{s}: final; el estilo se detiene al terminar"}.get(t, s)

    def cargar(self):
        d = self.ctx.settings.value("dir_sty", "")
        path, _ = QFileDialog.getOpenFileName(self, "Elegir estilo", d, FILTRO)
        if not path:
            return
        try:
            est = E.leer(path)
            with open(path, "rb") as f:
                self.ctx.estilo_bytes = f.read()
        except (E.ErrorEstilo, OSError) as e:
            self.ctx.toast(str(e), "ERROR")
            return
        self.ctx.settings.setValue("dir_sty", os.path.dirname(path))
        _poner_estilo(self.ctx, est, -1)
        self.ctx.toast(f"Estilo «{est.nombre}» cargado", "OK")

    def _pintar_pack(self):
        lista = getattr(self.ctx, "estilos_pack", [])
        self.cb_pack.blockSignals(True)
        self.cb_pack.clear()
        self.cb_pack.addItems([f"Del pack: {n}" for n, _ in lista])
        actual = getattr(self.ctx, "estilo_pack_i", -1)
        if 0 <= actual < len(lista):
            self.cb_pack.setCurrentIndex(actual)
        self.cb_pack.blockSignals(False)
        self.cb_pack.setVisible(bool(lista))

    def set_disponibles(self, notas: set[int]):
        self.disp = set(notas)
        self._refrescar()

    def _refrescar(self):
        self._pintar_pack()
        est = self.estilo
        if est is None:
            for b in self.botones.values():
                b.setEnabled(False)
                b.setVisible(True)
            for s in OPCIONALES:
                self.botones[s].setVisible(False)
            self.b_start.setEnabled(False)
            self.falta.setText("")
            return
        if self.main_sel not in est.secciones:
            self.main_sel = next((s for s in est.ordenadas() if E.tipo(s) == "main"), None)
        num, den = est.compas
        self.lbl.setText(f"{est.nombre}  ·  {est.tempo:g} BPM  ·  {num}/{den}  ·  {len(est.secciones)} secciones")
        self.lbl.setToolTip(est.path)
        for s, b in self.botones.items():
            b.setEnabled(s in est.secciones)
            if s in OPCIONALES:
                b.setVisible(s in est.secciones)
            if s in est.secciones:
                b.setToolTip(self._tip(s) + f"  ({est.compases(s)} comp.)")
        self.b_start.setEnabled(bool(self.main_sel))
        pack = getattr(self.ctx, "pack", None)
        import contenido
        if pack is not None and pack.voices and not contenido.es_kit(pack.voices[0]):
            # un estilo se prueba con la batería: con un sonido (piano, saxo…) no tiene sentido
            kit = next((v for v in pack.voices if contenido.es_kit(v)), None)
            self.b_start.setEnabled(False)
            for b in self.botones.values():
                b.setEnabled(False)
            self.falta.setText("⚠ Estás trabajando con un sonido: elige " + (f"«{kit.name}»" if kit else "un kit de batería")
                               + " arriba, en «Trabajando con», para oír el estilo")
            self.falta.setToolTip("")
            self._pintar()
            return
        f = E.faltantes(est, self.disp) if self.disp else []
        if f:
            total = sum(est.notas().values()) or 1
            pct = 100 * sum(c for _, c in f) / total
            self.falta.setText(f"⚠ Al kit le faltan {len(f)} sonidos del estilo ({pct:.0f} % de los golpes)")
            self.falta.setToolTip(E.resumen_faltantes(est, self.disp, 40))
        else:
            self.falta.setText("✓ El kit tiene todos los sonidos del estilo" if self.disp else "")
            self.falta.setToolTip("")
        self._pintar()

    def _pintar(self):
        actual = self.player.actual if self.player else None
        main = (self.player.main if self.player else None) or self.main_sel
        for s, b in self.botones.items():
            st = "on" if s == actual else "sel" if s in (main, self.intro_sel) else ""
            if b.property("estado") != st:
                b.setProperty("estado", st)
                b.style().unpolish(b)
                b.style().polish(b)
        self.now.setText(E.etiqueta(actual) if actual else "")

    # ------------------------------------------------------------- botones
    def boton(self, s: str):
        if self.estilo is None:
            return
        t = E.tipo(s)
        if self.player is not None and self.player.sonando:
            self.player.pedir(s)
        elif t == "intro":
            self.intro_sel = None if self.intro_sel == s else s
        elif t == "main":
            self.main_sel = s
        elif t in ("ending", "break"):
            # parado: escucharlo suelto
            self.start(s)
            return
        self._pintar()

    def start_stop(self):
        if self.player is not None and self.player.sonando:
            self.stop()
        else:
            self.start(self.intro_sel or self.main_sel)

    def start(self, seccion):
        est = self.estilo
        if est is None or not seccion:
            return
        self.stop()
        if self.al_iniciar:
            self.al_iniciar()
        try:
            tocar, disp = self.factory()
        except Exception as e:  # noqa: BLE001
            self.ctx.toast(str(e), "ERROR")
            return
        if not disp:
            self.ctx.toast("Abre un kit primero.", "AVISO")
            return
        bridge = self.ctx.bridge
        self.player = E.Reproductor(est, tocar, disp, lambda _s: bridge.sig.emit(lambda _: self._cambio(), None))
        self.player.autofill = self.chk_fill.isChecked()
        self.player.bpm = float(self.sp_tempo.value())
        if self.main_sel:
            self.player.main = self.main_sel
        if E.tipo(seccion) in ("ending", "break"):
            # suelto: que no siga con un Main al terminar
            self.player.main = None
        self.player.start(seccion)
        self.intro_sel = None
        self.b_start.setText("  Stop")
        self.b_start.setIcon(icon("stop", "#1a1007", 16))
        self._pintar()

    def _cambio(self):
        if self.player is not None and self.player.actual is None:
            if self.player.main:
                self.main_sel = self.player.main
            self.player = None
            self.b_start.setText("  Start")
            self.b_start.setIcon(icon("play", "#1a1007", 16))
        self._pintar()

    def stop(self):
        if self.player is not None:
            p = self.player
            self.player = None
            if p.main:
                self.main_sel = p.main
            p.al_cambiar = None
            p.stop()
        self.b_start.setText("  Start")
        self.b_start.setIcon(icon("play", "#1a1007", 16))
        self._pintar()

    def showEvent(self, e):
        self._refrescar()
        super().showEvent(e)


# ------------------------------------------------------------------ estilos que vienen dentro del pack
def _poner_estilo(ctx, est, indice_pack: int):
    for p in _paneles:
        p.stop()
    ctx.estilo = est
    ctx.estilo_pack_i = indice_pack
    for p in _paneles:
        p.intro_sel = None
        p.main_sel = next((s for s in est.ordenadas() if E.tipo(s) == "main"), None) if est else None
        if est:
            p.sp_tempo.setValue(round(est.tempo))
        p._refrescar()


def cargar_del_pack(ctx, pack) -> int:
    """Al abrir un pack: si trae estilos, el primero queda cargado para probarlo. Devuelve cuántos trae."""
    import contenido
    c = contenido.analizar(pack)
    ctx.estilos_pack = [(e.nombre, e.indice) for e in c.estilos]
    ctx._pack_estilos = pack
    if ctx.estilos_pack:
        usar_estilo_pack(ctx, 0)
    elif getattr(ctx, "estilo_pack_i", -1) >= 0:
        _poner_estilo(ctx, None, -1)       # el estilo era del pack anterior
    else:
        for p in _paneles:
            p._refrescar()
    return len(ctx.estilos_pack)


def usar_estilo_pack(ctx, i: int):
    import contenido
    nombre, indice = ctx.estilos_pack[i]
    try:
        n, data = contenido.estilo_bytes(ctx._pack_estilos, indice)
        est = E.leer_bytes(data, n + ".sty")
        ctx.estilo_bytes = data
    except (E.ErrorEstilo, ValueError) as e:
        ctx.toast(f"No se pudo leer el estilo «{nombre}»: {e}", "AVISO")
        return
    _poner_estilo(ctx, est, i)


# ------------------------------------------------------------------ ventana: el estilo con todo el acompañamiento
class VentanaAcompanamiento(QDialog):
    """Toca el estilo completo (batería, bajo, acordes, pads, frases) siguiendo el acorde que elijas,
    por el sintetizador de Windows o por el PSR. El acorde se elige con botones o tocando en un teclado MIDI."""

    RAICES = ["Do", "Do#", "Re", "Mib", "Mi", "Fa", "Fa#", "Sol", "Lab", "La", "Sib", "Si"]
    TIPOS = [("M", "Mayor"), ("m", "m"), ("7", "7"), ("M7", "Maj7"), ("m7", "m7"), ("sus4", "sus4"),
             ("dim", "dim"), ("aug", "aug")]

    def __init__(self, ctx):
        super().__init__(ctx)
        import reproductor_estilo as R
        self.R = R
        self.ctx = ctx
        self.est = None
        self.player = None
        self.salida = None
        self.midi_in = None
        self.teclas: set[int] = set()
        self.root, self.tipo = 0, "M"
        self.main_sel = None
        self.intro_sel = None
        self.setWindowTitle("Acompañamiento completo")
        self.resize(820, 470)
        root = vbox(self, 18, 10)

        top = hbox(None, 0, 10)
        self.lbl = QLabel("Ningún estilo")
        self.lbl.setStyleSheet("font-size: 13pt; font-weight: 700;")
        top.addWidget(self.lbl, 1)
        b_abrir = btn("Abrir estilo…", "folder")
        b_abrir.clicked.connect(self.abrir)
        top.addWidget(b_abrir)
        root.addLayout(top)

        fila = hbox(None, 0, 8)
        fila.addWidget(caption("Salida"))
        self.cb_salida = QComboBox()
        self.cb_salida.setMinimumWidth(240)
        self.cb_salida.currentIndexChanged.connect(self._cerrar_salida)
        fila.addWidget(self.cb_salida)
        self.chk_kit = QCheckBox("Batería con mi kit")
        self.chk_kit.setToolTip("La batería suena con el kit abierto (simulación del PSR); el resto, por la salida MIDI")
        fila.addWidget(self.chk_kit)
        fila.addStretch(1)
        fila.addWidget(QLabel("Tempo"))
        self.sp_tempo = QSpinBox()
        self.sp_tempo.setRange(30, 300)
        self.sp_tempo.setValue(100)
        self.sp_tempo.valueChanged.connect(lambda v: self.player and setattr(self.player, "bpm", float(v)))
        fila.addWidget(self.sp_tempo)
        root.addLayout(fila)

        # secciones, como en el panel del PSR
        sec = hbox(None, 0, 6)
        self.botones = {}
        for titulo, secs in GRUPOS:
            if titulo:
                t = QLabel(titulo)
                t.setStyleSheet(f"color:{C['mut']}; font-size:10px; font-weight:700; letter-spacing:1px;")
                sec.addWidget(t)
            for s in secs:
                b = QPushButton(E.etiqueta(s).split()[-1] if titulo else "BREAK")
                b.setObjectName("Sty")
                b.setFixedHeight(34)
                b.setMinimumWidth(36 if titulo else 66)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(lambda _=False, s=s: self.boton(s))
                self.botones[s] = b
                sec.addWidget(b)
            sec.addSpacing(6)
        sec.addStretch(1)
        root.addLayout(sec)

        # acorde
        ac = hbox(None, 0, 14)
        izq = vbox(None, 0, 6)
        izq.addWidget(caption("Acorde"))
        self.lbl_acorde = QLabel("Do")
        self.lbl_acorde.setStyleSheet(f"font-size: 30pt; font-weight: 800; color: {C['gold']};")
        self.lbl_acorde.setMinimumWidth(170)
        izq.addWidget(self.lbl_acorde)
        self.lbl_sec = QLabel("")
        self.lbl_sec.setObjectName("Mut")
        izq.addWidget(self.lbl_sec)
        ac.addLayout(izq)
        der = vbox(None, 0, 6)
        r1 = hbox(None, 0, 4)
        self.b_raiz = []
        for i, nom in enumerate(self.RAICES):
            b = QPushButton(nom)
            b.setObjectName("Sty")
            b.setFixedHeight(38)
            b.setMinimumWidth(46)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=i: self.poner_acorde(i, self.tipo))
            self.b_raiz.append(b)
            r1.addWidget(b)
        der.addLayout(r1)
        r2 = hbox(None, 0, 4)
        self.b_tipo = {}
        for k, nom in self.TIPOS:
            b = QPushButton(nom)
            b.setObjectName("Sty")
            b.setFixedHeight(32)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=k: self.poner_acorde(self.root, k))
            self.b_tipo[k] = b
            r2.addWidget(b)
        der.addLayout(r2)
        r3 = hbox(None, 0, 8)
        r3.addWidget(caption("Acordes desde teclado MIDI"))
        self.cb_in = QComboBox()
        self.cb_in.setMinimumWidth(200)
        r3.addWidget(self.cb_in, 1)
        self.b_in = btn("Escuchar mi mano izquierda", "piano")
        self.b_in.setCheckable(True)
        self.b_in.toggled.connect(self.toggle_midi_in)
        r3.addWidget(self.b_in)
        der.addLayout(r3)
        ac.addLayout(der, 1)
        root.addLayout(ac)

        abajo = hbox(None, 0, 10)
        self.chk_fill = QCheckBox("Auto Fill")
        self.chk_fill.setChecked(True)
        self.chk_fill.toggled.connect(lambda v: self.player and setattr(self.player, "autofill", v))
        abajo.addWidget(self.chk_fill)
        n = QLabel("Elige Intro y Main y pulsa Start. Mientras suena: un Main cambia de variación (con su Fill), "
                   "Break corta, Ending termina. Cambia de acorde con los botones o tocando en tu teclado MIDI.")
        n.setObjectName("Mut")
        n.setWordWrap(True)
        abajo.addWidget(n, 1)
        self.b_start = btn("Start", "play", primary=True)
        self.b_start.setFixedHeight(44)
        self.b_start.setMinimumWidth(120)
        self.b_start.clicked.connect(self.start_stop)
        abajo.addWidget(self.b_start)
        root.addLayout(abajo)
        self.setStyleSheet(f"""
QPushButton#Sty {{ background: {C['card2']}; border: 1px solid {C['line2']}; border-radius: 6px; padding: 2px 8px;
                   color: {C['fg']}; font-weight: 700; }}
QPushButton#Sty:hover {{ border-color: {C['gold']}; }}
QPushButton#Sty:disabled {{ color: {C['line2']}; border-color: {C['line']}; background: transparent; }}
QPushButton#Sty[estado="sel"] {{ border: 1px solid {C['gold']}; color: {C['gold']}; }}
QPushButton#Sty[estado="on"] {{ background: {C['gold']}; border-color: {C['gold']}; color: #1a1007; }}
""")
        self._listar_puertos()
        dark_titlebar_seguro(self)

    # ------------------------------------------------------------- estilo
    def cargar_bytes(self, data: bytes, nombre: str):
        try:
            est = self.R.leer(data, nombre)
        except (E.ErrorEstilo, ValueError) as e:
            self.ctx.toast(str(e), "ERROR")
            return False
        self.stop()
        self.est = est
        self.main_sel = next((s for s in est.ordenadas() if E.tipo(s) == "main"), None)
        self.intro_sel = None
        num, den = est.compas
        self.lbl.setText(f"{nombre}  ·  {est.tempo:g} BPM  ·  {num}/{den}  ·  {len(est.secciones)} secciones")
        self.sp_tempo.setValue(int(round(est.tempo)))
        for s, b in self.botones.items():
            b.setEnabled(s in est.secciones)
            if s in ("Intro D", "Ending D"):
                b.setVisible(s in est.secciones)
        self._pintar()
        return True

    def abrir(self):
        d = self.ctx.settings.value("dir_sty", "")
        path, _ = QFileDialog.getOpenFileName(self, "Elegir estilo", d, FILTRO)
        if path:
            with open(path, "rb") as f:
                if self.cargar_bytes(f.read(), os.path.splitext(os.path.basename(path))[0]):
                    self.ctx.settings.setValue("dir_sty", os.path.dirname(path))

    # ------------------------------------------------------------- salida y entrada MIDI
    def _listar_puertos(self):
        import midi_test
        try:
            outs = midi_test.midi_outputs()
        except Exception:  # noqa: BLE001
            outs = []
        self.cb_salida.clear()
        for i, n in enumerate(outs):
            self.cb_salida.addItem(n, i)
        gs = next((i for i, n in enumerate(outs) if "microsoft" in n.lower() or "gs" in n.lower()), None)
        psr = next((i for i, n in enumerate(outs) if "yamaha" in n.lower() or "psr" in n.lower() or "digital" in n.lower()), None)
        if psr is not None:
            self.cb_salida.setCurrentIndex(psr)
        elif gs is not None:
            self.cb_salida.setCurrentIndex(gs)
        try:
            ins = midi_test.midi_inputs()
        except Exception:  # noqa: BLE001
            ins = []
        self.cb_in.clear()
        for i, n in enumerate(ins):
            self.cb_in.addItem(n, i)
        if not ins:
            self.cb_in.addItem("(sin entradas MIDI)", None)
        self.b_in.setEnabled(bool(ins))
        self.chk_kit.setEnabled(self._motor_kit() is not None)

    def _cerrar_salida(self):
        self.stop()
        if self.salida is not None:
            try:
                self.salida.close()
            except Exception:  # noqa: BLE001
                pass
            self.salida = None

    def _abrir_salida(self):
        import midi_test
        if self.salida is None:
            port = self.cb_salida.currentData()
            if port is None:
                raise RuntimeError("No hay salida MIDI.")
            self.salida = midi_test.MidiOut(port)
        return self.salida

    def toggle_midi_in(self, on):
        import midi_test
        if self.midi_in is not None:
            self.midi_in.close()
            self.midi_in = None
        self.teclas.clear()
        if not on:
            return
        port = self.cb_in.currentData()
        if port is None:
            self.b_in.setChecked(False)
            return
        bridge = self.ctx.bridge

        def on_note(n, v):
            if n < 60:                                     # mano izquierda (debajo del Do central)
                self.teclas.add(n)
                ac = self.R.detectar_acorde(self.teclas)
                if ac:
                    bridge.sig.emit(lambda _: self.poner_acorde(*ac), None)

        def on_off(n):
            self.teclas.discard(n)
        try:
            self.midi_in = midi_test.MidiIn(port, on_note, on_off)
            self.ctx.toast("Toca acordes con la mano izquierda (debajo del Do central)", "OK")
        except Exception as e:  # noqa: BLE001
            self.b_in.setChecked(False)
            self.ctx.toast(str(e), "ERROR")

    # ------------------------------------------------------------- batería con el kit
    def _motor_kit(self):
        pack = getattr(self.ctx, "pack", None)
        if pack is None or not pack.voices:
            return None
        import contenido
        return pack.voices[0] if contenido.es_kit(pack.voices[0]) else None

    def _golpe_kit(self):
        voz = self._motor_kit()
        if voz is None or not self.chk_kit.isChecked():
            return None
        import grooves
        import motor
        eng = motor.Engine(self.ctx.pack, voz)
        disp = {n for _e, _k, lo, hi, _a, _b in voz.zones() for n in range(lo, hi + 1)}
        audio = self.ctx.audio
        audio.mixer()

        def golpe(n, v):
            m = grooves.adaptar(n, disp)
            if m is not None:
                buf, g = eng.render_play(m, v)
                audio.play(buf, g, m)
        return golpe

    # ------------------------------------------------------------- tocar
    def poner_acorde(self, root, tipo):
        self.root, self.tipo = root % 12, tipo
        self.lbl_acorde.setText(self.R.nombre(self.root, tipo))
        if self.player is not None:
            self.player.acorde(self.root, tipo)
        for i, b in enumerate(self.b_raiz):
            self._estado(b, "on" if i == self.root else "")
        for k, b in self.b_tipo.items():
            self._estado(b, "on" if k == tipo else "")

    def boton(self, s):
        if self.est is None:
            return
        t = E.tipo(s)
        if self.player is not None and self.player.sonando:
            self.player.pedir(s)
            if t == "main":
                self.main_sel = s
        elif t == "intro":
            self.intro_sel = None if self.intro_sel == s else s
        elif t == "main":
            self.main_sel = s
        else:
            self.start(s)
            return
        self._pintar()

    def start_stop(self):
        if self.player is not None and self.player.sonando:
            self.stop()
        else:
            self.start(self.intro_sel or self.main_sel)

    def start(self, seccion):
        if self.est is None or not seccion:
            self.ctx.toast("Abre un estilo primero.", "AVISO")
            return
        self.stop()
        try:
            salida = self._abrir_salida()
        except Exception as e:  # noqa: BLE001
            self.ctx.toast(str(e), "ERROR")
            return
        nombre_salida = self.cb_salida.currentText().lower()
        bridge = self.ctx.bridge
        self.player = self.R.Reproductor(self.est, salida.send, lambda s: bridge.sig.emit(lambda _: self._cambio(s), None),
                                         golpe_kit=self._golpe_kit(),
                                         sintetizador_gm="microsoft" in nombre_salida or "wavetable" in nombre_salida)
        self.player.autofill = self.chk_fill.isChecked()
        self.player.bpm = float(self.sp_tempo.value())
        self.player.root, self.player.tipo = self.root, self.tipo
        if self.main_sel:
            self.player.main = self.main_sel
        if E.tipo(seccion) in ("ending", "break", "fill"):
            self.player.main = None
        try:
            self.player.start(seccion)
        except Exception as e:  # noqa: BLE001
            self.ctx.toast(str(e), "ERROR")
            return
        self.intro_sel = None
        self.b_start.setText("  Stop")
        self.b_start.setIcon(icon("stop", "#1a1007", 16))
        self._pintar()

    def _cambio(self, s):
        if s is None and self.player is not None:
            if self.player.main:
                self.main_sel = self.player.main
            self.b_start.setText("  Start")
            self.b_start.setIcon(icon("play", "#1a1007", 16))
        self.lbl_sec.setText(E.etiqueta(s) if s else "")
        self._pintar(s)

    def stop(self):
        if self.player is not None:
            p, self.player = self.player, None
            p.al_cambiar = None
            p.stop()
            if p.main:
                self.main_sel = p.main
        self.b_start.setText("  Start")
        self.b_start.setIcon(icon("play", "#1a1007", 16))
        self.lbl_sec.setText("")
        self._pintar()

    def _estado(self, b, st):
        if b.property("estado") != st:
            b.setProperty("estado", st)
            b.style().unpolish(b)
            b.style().polish(b)

    def _pintar(self, actual=None):
        actual = actual if actual is not None else (self.player.actual if self.player else None)
        main = (self.player.main if self.player and self.player.sonando else None) or self.main_sel
        for s, b in self.botones.items():
            self._estado(b, "on" if s == actual else "sel" if s in (main, self.intro_sel) else "")
        self.poner_acorde_ui()

    def poner_acorde_ui(self):
        for i, b in enumerate(self.b_raiz):
            self._estado(b, "on" if i == self.root else "")
        for k, b in self.b_tipo.items():
            self._estado(b, "on" if k == self.tipo else "")

    def closeEvent(self, e):
        self.stop()
        if self.midi_in is not None:
            self.midi_in.close()
            self.midi_in = None
        self._cerrar_salida()
        super().closeEvent(e)


def dark_titlebar_seguro(w):
    try:
        from qt_theme import dark_titlebar
        dark_titlebar(w)
    except Exception:  # noqa: BLE001
        pass


def abrir_acompanamiento(ctx, data: bytes | None = None, nombre: str = ""):
    """Abre (o reutiliza) la ventana del acompañamiento completo; si se da 'data', carga ese estilo."""
    v = getattr(ctx, "_ventana_acomp", None)
    if v is None:
        v = VentanaAcompanamiento(ctx)
        ctx._ventana_acomp = v
    if data is None:
        data = getattr(ctx, "estilo_bytes", None)
        nombre = getattr(getattr(ctx, "estilo", None), "nombre", "") or nombre
    if data:
        v.cargar_bytes(data, nombre or "Estilo")
    v.show()
    v.raise_()
    v.activateWindow()
    return v
