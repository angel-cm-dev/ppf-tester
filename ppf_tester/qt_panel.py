"""Panel de control del teclado: Start/Stop, secciones, tempo y repertorio, enviados por USB-MIDI."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGridLayout, QLabel, QLineEdit,
                               QPushButton, QSpinBox, QVBoxLayout)

import control_teclado as CT
import midi_test
from qt_fx import caption, card
from qt_pages import Page, btn, cell, hbox, table, vbox
from qt_pages2 import slider
from qt_theme import C

NOTAS = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
ATAJOS = [("Space", "start"), ("Q", "Intro A"), ("W", "Intro B"), ("E", "Intro C"),
          ("1", "Main A"), ("2", "Main B"), ("3", "Main C"), ("4", "Main D"), ("F", "Fill"), ("B", "Break"),
          ("Z", "Ending A"), ("X", "Ending B"), ("C", "Ending C"), ("+", "+1"), ("-", "-1"), ("T", "tap"),
          ("PgDown", "siguiente"), ("PgUp", "anterior")]


class EditarCancion(QDialog):
    def __init__(self, parent, c: CT.Cancion | None):
        super().__init__(parent)
        self.setWindowTitle("Canción del repertorio")
        c = c or CT.Cancion("")
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.e_nombre = QLineEdit(c.nombre)
        self.sp_bpm = QSpinBox()
        self.sp_bpm.setRange(CT.TEMPO_MIN, CT.TEMPO_MAX)
        self.sp_bpm.setValue(c.bpm)
        self.cb_inicio = QComboBox()
        self.cb_inicio.addItems(CT.INTROS + CT.MAINS)
        self.cb_inicio.setCurrentText(c.inicio)
        self.e_reg = QLineEdit(c.registro)
        self.e_reg.setPlaceholderText("Ej.: banco Worship, botón 3 · estilo 6/8 Ballad")
        self.e_notas = QLineEdit(c.notas)
        self.e_notas.setPlaceholderText("Ej.: tono G, coro dos veces, final con Ending B")
        f.addRow("Nombre", self.e_nombre)
        f.addRow("Tempo (BPM)", self.sp_bpm)
        f.addRow("Empieza con", self.cb_inicio)
        f.addRow("Registro / estilo", self.e_reg)
        f.addRow("Notas", self.e_notas)
        lay.addLayout(f)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.resize(460, 0)

    def _ok(self):
        if self.e_nombre.text().strip():
            self.accept()
        else:
            self.e_nombre.setFocus()

    def cancion(self) -> CT.Cancion:
        return CT.Cancion(self.e_nombre.text().strip(), self.sp_bpm.value(), self.cb_inicio.currentText(),
                          self.e_reg.text().strip(), self.e_notas.text().strip())


class PanelControlPage(Page):
    title = "Panel de control"
    subtitle = "Maneja el estilo del teclado desde aquí (Start/Stop, secciones, tempo) y ten tu repertorio a un toque."
    _midi = Signal(int, int, int)            # mensajes del teclado (llegan desde otro hilo)

    def __init__(self, ctx):
        super().__init__(ctx)
        self.out = None
        self.inp = None
        self.ctl = CT.Controlador(self._enviar, 100)
        self.tap = CT.Tap()
        self.rep = CT.cargar_repertorio()
        self.actual = -1
        self.notas_on: dict[int, set[int]] = {}
        self._midi.connect(self._de_teclado)

        root = vbox(self, 0, 12)
        top = card()
        tl = hbox(top, 16, 10)
        tl.setContentsMargins(16, 10, 16, 10)
        tl.addWidget(QLabel("Teclado"))
        self.cb_port = QComboBox()
        self.cb_port.setMinimumWidth(240)
        tl.addWidget(self.cb_port)
        b_con = btn("Conectar", "piano", primary=True)
        b_con.clicked.connect(self.conectar)
        tl.addWidget(b_con)
        self.lbl_con = QLabel("")
        self.lbl_con.setObjectName("Mut")
        tl.addWidget(self.lbl_con, 1)
        root.addWidget(top)

        body = hbox(None, 0, 12)
        # ---------------------------------------------------------- controles
        c1 = card()
        l1 = vbox(c1, 18, 14)
        fila = hbox(None, 0, 16)
        self.b_start = QPushButton("START")
        self.b_start.setObjectName("Big")
        self.b_start.setMinimumSize(190, 84)
        self.b_start.clicked.connect(lambda: self.accion("start"))
        fila.addWidget(self.b_start)
        est = vbox(None, 0, 4)
        self.lbl_estado = QLabel("")
        self.lbl_estado.setStyleSheet("font-size: 17pt; font-weight: 800;")
        est.addWidget(self.lbl_estado)
        self.lbl_cancion = QLabel("")
        self.lbl_cancion.setObjectName("Mut")
        self.lbl_cancion.setWordWrap(True)
        est.addWidget(self.lbl_cancion)
        fila.addLayout(est, 1)
        ac = vbox(None, 0, 0)
        t = QLabel("ACORDE")
        t.setStyleSheet(f"color:{C['mut']}; font-size:10px; font-weight:700; letter-spacing:1px;")
        ac.addWidget(t, 0, Qt.AlignmentFlag.AlignHCenter)
        self.lbl_acorde = QLabel("—")
        self.lbl_acorde.setStyleSheet(f"font-size: 30pt; font-weight: 800; color: {C['gold']};")
        self.lbl_acorde.setMinimumWidth(130)
        self.lbl_acorde.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ac.addWidget(self.lbl_acorde)
        fila.addLayout(ac)
        l1.addLayout(fila)

        g = QGridLayout()
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(8)
        self.botones: dict[str, QPushButton] = {}
        grupos = [("INTRO", CT.INTROS), ("MAIN", CT.MAINS), ("FILL / BREAK", ["Fill", "Break"]), ("ENDING", CT.ENDINGS)]
        for fila_g, (titulo, nombres) in enumerate(grupos):
            t = QLabel(titulo)
            t.setStyleSheet(f"color:{C['mut']}; font-size:10px; font-weight:700; letter-spacing:1px;")
            g.addWidget(t, fila_g, 0)
            for j, n in enumerate(nombres):
                b = QPushButton(n.split()[-1] if n not in ("Fill", "Break") else n)
                b.setObjectName("Ctl")
                b.setMinimumHeight(58)
                b.setToolTip(self._tip(n))
                b.clicked.connect(lambda _=False, n=n: self.accion(n))
                g.addWidget(b, fila_g, j + 1)
                self.botones[n] = b
        l1.addLayout(g)

        l1.addWidget(caption("Tempo"))
        ft = hbox(None, 0, 8)
        for d in (-5, -1):
            b = QPushButton(f"{d}")
            b.setObjectName("Ctl")
            b.setFixedSize(64, 52)
            b.clicked.connect(lambda _=False, d=d: self.set_tempo(self.ctl.bpm + d))
            ft.addWidget(b)
        self.lbl_bpm = QLabel("")
        self.lbl_bpm.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_bpm.setMinimumWidth(120)
        self.lbl_bpm.setStyleSheet("font-size: 24pt; font-weight: 800;")
        ft.addWidget(self.lbl_bpm)
        for d in (1, 5):
            b = QPushButton(f"+{d}")
            b.setObjectName("Ctl")
            b.setFixedSize(64, 52)
            b.clicked.connect(lambda _=False, d=d: self.set_tempo(self.ctl.bpm + d))
            ft.addWidget(b)
        b_tap = QPushButton("TAP")
        b_tap.setObjectName("Ctl")
        b_tap.setFixedSize(84, 52)
        b_tap.setToolTip("Golpea al ritmo (o la tecla T) para fijar el tempo")
        b_tap.clicked.connect(lambda: self.accion("tap"))
        ft.addWidget(b_tap)
        ft.addStretch(1)
        l1.addLayout(ft)
        self.sl_bpm = slider(CT.TEMPO_MIN, CT.TEMPO_MAX, 100)
        self.sl_bpm.sliderReleased.connect(lambda: self.set_tempo(self.sl_bpm.value()))
        self.sl_bpm.valueChanged.connect(lambda v: self.lbl_bpm.setText(f"{v} BPM"))
        self._t_bpm = QTimer(self)                  # rueda, flechas o clic en la barra: se envía al quedarse quieto
        self._t_bpm.setSingleShot(True)
        self._t_bpm.setInterval(250)
        self._t_bpm.timeout.connect(lambda: self.set_tempo(self.sl_bpm.value()))
        self.sl_bpm.valueChanged.connect(
            lambda v: None if self.sl_bpm.isSliderDown() or v == getattr(self.ctl, "bpm", None) else self._t_bpm.start())
        l1.addWidget(self.sl_bpm)
        l1.addStretch(1)
        ayuda = QLabel("Atajos: Espacio Start/Stop · Q W E Intro · 1–4 Main · F Fill · B Break · Z X C Ending · "
                       "+ / − tempo · T tap · RePág / AvPág canción anterior / siguiente")
        ayuda.setObjectName("Mut")
        ayuda.setWordWrap(True)
        l1.addWidget(ayuda)
        body.addWidget(c1, 3)

        # ---------------------------------------------------------- repertorio
        c2 = card()
        l2 = vbox(c2, 14, 8)
        l2.addWidget(caption("Repertorio"))
        self.t_rep = table(["#", "Canción", "BPM", "Empieza", "Registro"], [30, None, 46, 66, 120])
        self.t_rep.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.t_rep.cellDoubleClicked.connect(lambda r, _c: self.cargar_cancion(r))
        l2.addWidget(self.t_rep, 1)
        fb = hbox(None, 0, 6)
        for txt, ic, fn in (("Agregar", "star", self.agregar), ("Editar", None, self.editar),
                            ("Quitar", None, self.quitar), ("↑", None, lambda: self.mover(-1)),
                            ("↓", None, lambda: self.mover(1))):
            b = btn(txt, ic)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(fn)
            fb.addWidget(b)
        fb.addStretch(1)
        l2.addLayout(fb)
        fn = hbox(None, 0, 6)
        b_ant = btn("◀ Anterior")
        b_ant.clicked.connect(lambda: self.accion("anterior"))
        b_sig = btn("Siguiente ▶", primary=True)
        b_sig.clicked.connect(lambda: self.accion("siguiente"))
        for b in (b_ant, b_sig):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            fn.addWidget(b, 1)
        l2.addLayout(fn)
        n = QLabel("Doble clic en una canción para cargarla: pone su tempo y deja lista su sección de inicio. "
                   "El registro se elige en el teclado (por MIDI no se puede); aquí queda como recordatorio.")
        n.setObjectName("Mut")
        n.setWordWrap(True)
        l2.addWidget(n)
        body.addWidget(c2, 2)
        root.addLayout(body, 1)

        for w in self.findChildren(QPushButton):
            w.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            w.setCursor(Qt.CursorShape.PointingHandCursor)
        for tecla, acc in ATAJOS:
            sc = QShortcut(QKeySequence(tecla), self, activated=lambda a=acc: self.accion(a))
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("="), self, activated=lambda: self.accion("+1")).setContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut)

        self.setStyleSheet(f"""
QPushButton#Ctl {{ background: {C['card2']}; border: 1px solid {C['line2']}; border-radius: 10px;
                   font-size: 15pt; font-weight: 800; color: {C['fg']}; padding: 4px 10px; }}
QPushButton#Ctl:hover {{ border-color: {C['gold']}; }}
QPushButton#Ctl:pressed {{ background: {C['line']}; }}
QPushButton#Ctl[estado="sel"] {{ border: 2px solid {C['gold']}; color: {C['gold']}; }}
QPushButton#Ctl[estado="on"] {{ background: {C['gold']}; border-color: {C['gold']}; color: #1a1007; }}
QPushButton#Big {{ border-radius: 14px; font-size: 22pt; font-weight: 900; letter-spacing: 2px;
                   background: #2f8f5b; border: 1px solid #3fb377; color: white; }}
QPushButton#Big:hover {{ background: #36a468; }}
QPushButton#Big[estado="on"] {{ background: #b8453f; border-color: #e0605a; }}
QPushButton#Big[estado="on"]:hover {{ background: #cc524b; }}
""")
        self._pintar_rep()
        self._refrescar()

    # --------------------------------------------------------------- conexión
    @staticmethod
    def _tip(n: str) -> str:
        return {"Fill": "Fill del Main que suena (vuelve al mismo Main)",
                "Break": "Un compás de corte y vuelve al Main"}.get(
            n, f"{n}: si el estilo está parado queda listo para arrancar con START" if "Intro" in n or "Main" in n
            else f"{n}: final; el teclado se detiene al terminar")

    def showEvent(self, e):
        super().showEvent(e)
        if self.out is None:
            self.conectar(silencioso=True)

    def hideEvent(self, e):
        super().hideEvent(e)
        self._cerrar()

    def _llenar_puertos(self):
        actual = self.cb_port.currentText()
        self.cb_port.clear()
        try:
            salidas = midi_test.midi_outputs()
        except Exception:  # noqa: BLE001
            salidas = []
        for i, n in enumerate(salidas):
            if "wavetable" not in n.lower():
                self.cb_port.addItem(n, i)
        pref = actual or self.ctx.settings.value("panel_puerto", "")
        idx = self.cb_port.findText(pref) if pref else -1
        if idx < 0:
            auto = midi_test.find_keyboard_port() if salidas else None
            idx = self.cb_port.findData(auto) if auto is not None else 0
        self.cb_port.setCurrentIndex(max(idx, 0))

    def conectar(self, silencioso=False):
        self._cerrar()
        self._llenar_puertos()
        if self.cb_port.count() == 0:
            self.lbl_con.setText("No se encontró el teclado. Conéctalo al puerto USB TO HOST y pulsa «Conectar».")
            self._refrescar()
            return
        nombre = self.cb_port.currentText()
        try:
            self.out = midi_test.MidiOut(self.cb_port.currentData())
        except Exception as ex:  # noqa: BLE001
            self.out = None
            self.lbl_con.setText(f"No se pudo abrir «{nombre}»: {ex}")
            self._refrescar()
            return
        self.ctx.settings.setValue("panel_puerto", nombre)
        try:                                        # entrada: acordes y Start/Stop pulsados en el teclado
            entradas = midi_test.midi_inputs()
            base = nombre.lower().replace("midiout2 (", "").rstrip(")")
            i = next((k for k, n in enumerate(entradas) if base in n.lower() or n.lower() in base), None)
            if i is not None:
                self.inp = midi_test.MidiIn(i, lambda *_a: None, None,
                                            lambda st, d1, d2: self._midi.emit(st, d1, d2))
        except Exception:  # noqa: BLE001
            self.inp = None
        self.lbl_con.setText(f"Conectado a «{nombre}»" + ("" if self.inp else " (solo envío)"))
        if not silencioso:
            self.ctx.toast("Teclado conectado", "OK")
        self._refrescar()

    def _cerrar(self):
        for x in (self.inp, self.out):
            if x is not None:
                try:
                    x.close()
                except Exception:  # noqa: BLE001
                    pass
        self.inp = self.out = None
        self.notas_on.clear()

    def _enviar(self, data: bytes):
        if self.out is None:
            raise RuntimeError("sin teclado")
        self.out.sysex(data)

    # --------------------------------------------------------------- acciones
    def accion(self, a: str):
        if a in ("siguiente", "anterior"):
            if self.rep.canciones:
                self.cargar_cancion(max(0, min(len(self.rep.canciones) - 1, self.actual + (1 if a == "siguiente" else -1))))
            return
        if a == "tap":
            bpm = self.tap.golpe()
            if bpm:
                self.set_tempo(bpm)
            return
        if a in ("+1", "-1"):
            self.set_tempo(self.ctl.bpm + int(a))
            return
        if self.out is None:
            self.conectar()
            if self.out is None:
                return
        try:
            if a == "start":
                self.ctl.start_stop()
            else:
                self.ctl.pulsar(a)
        except Exception as ex:  # noqa: BLE001
            self.ctx.toast(f"No se pudo enviar al teclado: {ex}", "ERROR")
        self._refrescar()

    def set_tempo(self, bpm):
        bpm = int(max(CT.TEMPO_MIN, min(CT.TEMPO_MAX, bpm)))
        if self.out is not None:
            try:
                self.ctl.tempo(bpm)
            except Exception as ex:  # noqa: BLE001
                self.ctx.toast(f"No se pudo enviar el tempo: {ex}", "ERROR")
        else:
            self.ctl.bpm = bpm
        self._refrescar()

    def _de_teclado(self, st: int, d1: int, d2: int):
        if st in (0xFA, 0xFB, 0xFC):
            self.ctl.sincronizar(st)
            self._refrescar()
            return
        tipo, ch = st & 0xF0, st & 0x0F
        if tipo not in (0x80, 0x90):
            return
        notas = self.notas_on.setdefault(ch, set())
        if tipo == 0x90 and d2 > 0:
            notas.add(d1)
        else:
            notas.discard(d1)
        if 2 in self.notas_on:
            izq = self.notas_on[2]
        else:
            izq = {n for c, s in self.notas_on.items() if c < 8 for n in s if n < 55}
        if len(izq) >= 1:
            import reproductor_estilo as RE
            ac = RE.detectar_acorde(izq)
            if ac:
                self.lbl_acorde.setText(RE.nombre(*ac))

    # ------------------------------------------------------------- repertorio
    def _pintar_rep(self):
        t = self.t_rep
        t.setRowCount(len(self.rep.canciones))
        for i, c in enumerate(self.rep.canciones):
            color = C["gold"] if i == self.actual else None
            t.setItem(i, 0, cell(str(i + 1), color, Qt.AlignmentFlag.AlignCenter))
            t.setItem(i, 1, cell(c.nombre, color, bold=i == self.actual))
            t.setItem(i, 2, cell(str(c.bpm), color, Qt.AlignmentFlag.AlignCenter))
            t.setItem(i, 3, cell(c.inicio, color))
            t.setItem(i, 4, cell(c.registro, color))

    def _guardar(self):
        try:
            CT.guardar_repertorio(self.rep)
        except OSError as ex:
            self.ctx.toast(f"No se pudo guardar el repertorio: {ex}", "ERROR")
        self._pintar_rep()

    def _fila(self) -> int:
        r = self.t_rep.currentRow()
        return r if 0 <= r < len(self.rep.canciones) else -1

    def agregar(self):
        d = EditarCancion(self, CT.Cancion("", self.ctl.bpm))
        if d.exec():
            self.rep.canciones.append(d.cancion())
            self._guardar()

    def editar(self):
        r = self._fila()
        if r < 0:
            return
        d = EditarCancion(self, self.rep.canciones[r])
        if d.exec():
            self.rep.canciones[r] = d.cancion()
            self._guardar()
            if r == self.actual:
                self._refrescar()

    def quitar(self):
        r = self._fila()
        if r < 0:
            return
        del self.rep.canciones[r]
        if self.actual == r:
            self.actual = -1
        elif self.actual > r:
            self.actual -= 1
        self._guardar()
        self._refrescar()

    def mover(self, d: int):
        r = self._fila()
        j = r + d
        if r < 0 or not 0 <= j < len(self.rep.canciones):
            return
        cs = self.rep.canciones
        cs[r], cs[j] = cs[j], cs[r]
        if self.actual in (r, j):
            self.actual = j if self.actual == r else r
        self._guardar()
        self.t_rep.selectRow(j)

    def cargar_cancion(self, r: int):
        c = self.rep.canciones[r]
        self.actual = r
        self.t_rep.selectRow(r)
        self.set_tempo(c.bpm)
        if self.out is not None and not self.ctl.sonando:
            try:
                self.ctl.pulsar(c.inicio)
            except Exception:  # noqa: BLE001
                pass
        else:
            self.ctl.seccion = c.inicio if not self.ctl.sonando else self.ctl.seccion
        self._pintar_rep()
        self._refrescar()

    # ------------------------------------------------------------------ vista
    def _refrescar(self):
        s = self.ctl
        self.b_start.setText("STOP" if s.sonando else "START")
        self.b_start.setProperty("estado", "on" if s.sonando else "")
        if s.sonando:
            self.lbl_estado.setText(f"Sonando · {s.seccion}")
        else:
            self.lbl_estado.setText(f"Detenido · arranca con {s.seccion if s.seccion in CT.INTROS + CT.MAINS else s.main}")
        for n, b in self.botones.items():
            if n == s.seccion or (n == "Fill" and s.seccion.startswith("Fill")):
                est = "on" if s.sonando else "sel"
            elif n == s.main:
                est = "sel"
            else:
                est = ""
            b.setProperty("estado", est)
        for w in list(self.botones.values()) + [self.b_start]:
            w.style().unpolish(w)
            w.style().polish(w)
        self.sl_bpm.blockSignals(True)
        self.sl_bpm.setValue(s.bpm)
        self.sl_bpm.blockSignals(False)
        self.lbl_bpm.setText(f"{s.bpm} BPM")
        if 0 <= self.actual < len(self.rep.canciones):
            c = self.rep.canciones[self.actual]
            extra = " · ".join(x for x in (c.registro, c.notas) if x)
            self.lbl_cancion.setText(f"♪ {self.actual + 1}. {c.nombre}" + (f" — {extra}" if extra else ""))
        else:
            self.lbl_cancion.setText("Elige una canción del repertorio o maneja el estilo directamente.")
