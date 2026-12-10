# Cambios

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y [versionado semántico](https://semver.org/lang/es/).

## [5.1.0] - 2026-12-10

### Correcciones (revisión completa del código nuevo)
- **Ajustar a la memoria del teclado:**
  - «Mono» ya no se cuelga en kits que repiten la misma muestra estéreo en varias teclas, como Real Drums o Worship Daniel.
  - «22 kHz» baja juntos la izquierda y la derecha de cada zona. Antes, si un lado estaba protegido o lo usaba otra voz, ese lado sonaba una octava más grave.
  - «22 kHz» respeta la parte que suena de cada nota cuando varias notas comparten una muestra.
  - Dos voces con el mismo nombre ya no se confunden.
- **Registros:**
  - Las rutas a otros packs instalados ya no se tocan.
  - El pack solo recupera su nombre anterior si ningún registro usa el actual.
  - Al extraer registros, dos registros ya no pueden pisarse por tener el mismo nombre.
  - El comando `registros` vuelve a funcionar con Python 3.10 y 3.11.
- **Guardar:** nunca sobrescribe el .ppf original, aunque la ruta cambie de mayúsculas o llegue por otro camino.
- **Muestras repetidas:**
  - Dos muestras que quedan idénticas tras compactar se guardan una sola vez.
  - La detección de duplicados ya no junta dos muestras casi iguales.
- **Panel de control:**
  - El tempo del deslizador se envía también con la rueda, las flechas o un clic en la barra.
  - El acorde solo lee la mano izquierda, no la batería ni las partes del estilo.
  - Un repertorio dañado ya no impide abrir la app. Se guarda una copia `.bak` antes de reemplazarlo.
- **Estilos:**
  - Una sección pedida rápido ya no se pierde al cambiar de sección.
  - Al terminar el Ending, el botón vuelve a «Start».
  - Al crear un .sty, una nota en el último pulso del compás ya no se sale de su sección.
  - El compás /32 se escribe bien.
- **MIDI en Windows:** el SysEx espera a que el driver termine antes de liberar la memoria y avisa si el puerto no acepta el mensaje.
- 3 pruebas automáticas nuevas (87 en total).

### Importar WAV: kits con capas instalables
- **Corregido:** al crear capas de velocidad desde WAV, el kit declaraba `maxSampleCount` = 2 × capas, y Expansion Manager no dejaba instalarlo («cannot be installed»). Ahora es 2 (izquierda + derecha), porque suena una capa por golpe.
- **Nuevas opciones del importador:**
  - Máximo de capas y memoria por kit, para repartir la memoria del teclado entre varios kits.
  - **Dinámica**: reduce la diferencia de volumen entre capas grabadas, para que se note sobre todo el cambio de timbre y la batería no suene floja a velocidades normales.

### Panel de control del teclado
- Nueva página **Panel de control**: maneja el estilo del teclado conectado por USB (USB TO HOST) con botones grandes.
  - START/STOP, Intro A–C, Main A–D, Fill, Break y Ending A–C.
  - Tempo con ±1, ±5, TAP y deslizador.
  - Muestra el acorde de la mano izquierda.
- **Repertorio:** canciones con tempo, sección de inicio y recordatorio del registro. Se cargan con doble clic o con «Siguiente» y se guardan solas.
- **Atajos para tocar en vivo:** Espacio, 1–4, Q W E, F, B, Z X C, T, + / − y RePág / AvPág.
- Si el estilo se arranca o se para desde el propio teclado, el panel lo sigue (con MIDI Clock activado).
- Usa los mensajes de control de Yamaha (Start/Stop, Section Control y tempo). Probado en un PSR-S670.

### Estilos del teclado (.sty)
- **Carga un estilo Yamaha** (.sty, .prs, .sst…) en «Escuchar» o «En vivo» y escucha la batería del estilo
  (Rhythm 1 y 2) tocada con tu kit, con el volumen de cada canal de ritmo del estilo.
- **Botones como en la serie PSR-S**: Intro A/B/C, Main A/B/C/D, Break y Ending A/B/C (Intro D y Ending D si el
  estilo los trae). **Auto Fill**: al cambiar de Main suena el Fill del nuevo Main; pulsar el Main que ya suena toca
  su Fill. Los Fill entran en el siguiente pulso; Intro, Ending y cambios sin Fill, en el siguiente compás.
- Tempo del estilo o el tuyo; en «Escuchar» también por el PSR real (MIDI) o con las muestras originales.
- **Aviso de sonidos que faltan**: qué notas usa el estilo que el kit no tiene (pandereta, shaker, congas…) y qué
  parte de los golpes representan.
- **Demo MP3 con el estilo**: Intro, cada Main con su Fill y Ending. En la línea de comandos: `estilo` y `demo --estilo`.
- 5 pruebas automáticas nuevas (34 en total).

### Kits con capas instalables
- Corregido: al crear capas de velocidad, cada tecla declaraba como muestras simultáneas (`maxSampleCount`) la
  suma de todas sus capas (por ejemplo 8) en lugar de las de una capa (1 o 2). Expansion Manager no dejaba
  instalar el kit («This content cannot be installed on the selected instrument»). «Mejorar» lo deja bien,
  la revisión lo detecta y `reparar_max_muestras()` corrige packs hechos antes.

### IDs propios para las variantes
- `nuevos_ids()`: al crear varias versiones de un mismo pack, cada una recibe IDs nuevos de pack y de voz.
  Si comparten IDs, Expansion Manager mezcla sus voces y no deja instalarlas.

### Más capas y reverb
- **4 capas de velocidad** (muy suave, suave, medio y fuerte) en «Mejorar y comprimir».
- **Reverb del teclado** para el kit (envío de la voz, 0-127: da eco sin gastar memoria) y **reverb por pieza**
  como en una mezcla (bombo casi seco, caja y toms con más, platos en medio).

### Registros (.RGT) del pack
- Se revisa que los registros del pack encuentren sus voces y estilos: el teclado los busca por ruta
  («Expansion/NOMBRE DEL PACK/voz.ícono.vce»), así que fallan si el pack o una voz cambió de nombre o de ícono.
  Al abrir el pack se avisa y `registros PACK.ppf --reparar` ajusta título, nombres e íconos (sin tocar el sonido
  ni el registro); `--extraer CARPETA` guarda los registros sueltos.

### Acompañamiento completo
- Ventana **«Con acompañamiento…»** (en «Escuchar», «En vivo» y «MIDI a estilo»): toca el estilo **completo**
  (batería, bajo, acordes, pads y frases) por el sintetizador de Windows o por el PSR conectado, con los botones
  Intro / Main / Break / Ending y Auto Fill, y **cambia de acorde** con botones (12 notas × Mayor, m, 7, Maj7,
  m7, sus4, dim, aug) o tocando la mano izquierda en un teclado MIDI.
- Sigue el acorde como el teclado, con las reglas de cada parte del propio estilo (SFF1 y SFF2): la batería no
  cambia, el bajo sigue la fundamental y las demás partes llevan sus notas a las del acorde nuevo; las notas largas
  se vuelven a tocar al cambiar de acorde. La batería puede sonar con el kit abierto.

### MIDI a estilo (.sty)
- Nueva pestaña **«MIDI a estilo»**: convierte un MIDI en un **estilo Yamaha SFF1** (PSR-S, SX, Tyros, Genos y la
  mayoría de PSR-E) que **sigue los acordes que tocas**, no una canción secuenciada.
- Acepta **patrones con marcadores** (Intro A, Main A, Fill In AA…) o una **canción completa**: propone Main A–D
  en el acorde principal (de más suave a más lleno), Fills en los redobles de toms, Break donde calla la batería,
  Intro al principio y Ending al final. Todo se puede editar (compases sueltos o tramos) y se ve el acorde de cada compás.
- Cada pista va a su parte (Rhythm 1/2, Bass, Chord 1/2, Pad, Phrase 1/2) con su voz, volumen y paneo; las
  secciones se pasan a Do y el bloque CASM usa los valores de los estilos SFF1 reales (bajo sigue la fundamental,
  acordes siguen el acorde, batería fija). El estilo creado queda cargado para probarlo con el kit.
- Línea de comandos: `midi-estilo cancion.mid --secciones "Main A=18,61"`.

### Capas de velocidad más naturales
- Las capas suaves se igualan por **volumen percibido** (energía de los primeros 200 ms) y no por el pico: antes,
  con menos ataque, la capa media podía sonar tan fuerte o más que la dura y la curva de velocidad quedaba plana
  (o al revés) entre capas. Ahora cada golpe más fuerte suena más fuerte, sin saltos.
- «Mejorar y comprimir»: **Golpe inmediato** (quita el silencio antes del golpe) y, si eliges 2 o 3 capas a mano,
  el kit puede usar hasta un tercio de la memoria del teclado (capas también en hi-hats y platos).

### Formato nuevo de Yamaha (uvf 1.5) y packs que dependen de otros
- Se leen, tocan, revisan y comprimen las voces del formato nuevo (las teclas apuntan a sus muestras con
  `<waveFile>`). Antes aparecían como «voces con sonidos internos» y sin teclas.
- **Muestras en otros packs**: algunos packs usan muestras que vienen en otros packs (Expansion Manager las
  comparte si se instalan juntos). Ahora se cuentan («⚠ faltan N muestras, están en otros packs»), las teclas
  aparecen como «en otro pack» en lugar de error y se pueden **proteger** al comprimir
  (`compactar --proteger OTRO.ppf`, `ajustar --proteger OTRO.ppf`) para no romper el otro pack.
- Estilos con la extensión en mayúsculas (`.STY`) dentro del pack.

### Que entre en el teclado
- **«Que entre en el teclado»** (en «Mejorar y comprimir», en la app del móvil y con `ajustar`): reduce **todo el
  pack** hasta que quepa en la memoria del modelo elegido, sin quitar voces ni teclas. Va de menor a mayor
  pérdida y se detiene en cuanto cabe: sin pérdida → mono en los sonidos con izquierda y derecha más parecidas →
  22 kHz en los sonidos con menos agudos → el kit de batería, solo si hace falta. Los loops se empalman sin clic
  y la afinación se conserva. Ejemplo: un pack de 67,6 MB (1 kit, 22 sonidos, 2 estilos) queda en 29,8 MB para el
  PSR-S670 con el kit intacto.

- «Que entre en el teclado» deja más margen: un PSR-S670 rechazó un pack que Expansion Manager mostraba como
  «30 / 30 MB». Ahora se apunta a un 84 % de la memoria (unos 27 de 30 MB en Expansion Manager).
- Memoria real de cada modelo según Yamaha Expansion Manager: **PSR-S670 30 MB** (antes 32) y PSR-S770 158 MB.
- Corregido: en notas que solo usan parte de su muestra (`sampleSize` menor que el archivo), bajar a 22 kHz o
  recortar dejaba el final del loop fuera de lo que suena. Ahora esa parte se escala con el audio, también en
  zonas con izquierda y derecha. `compactar --nivel sin_perdida` en la línea de comandos.

### Elegir kit o sonido, estilos del pack y comprimir sin pérdida
- **Al abrir un pack con varios kits y sonidos, eliges con cuál trabajar** (PC y móvil). Todas las páginas usan
  solo esa voz, sin mezclar; se cambia cuando quieras en «Trabajando con» (PC) o en la pestaña Kit (móvil).
  El archivo guardado mantiene su orden original. «Muestras», el piano, «Revisión», los contadores de errores y
  avisos, el informe y la prueba en el teclado muestran **solo** las teclas y muestras de esa voz.
- **Los estilos que trae el pack se cargan solos** en «Escuchar» y «En vivo» (y en la app del móvil), con un
  selector para cambiar entre ellos. Si estás con un sonido, te propone pasar al kit para oír el estilo.
- **«Mejorar y comprimir»**: nueva opción **«Sin pérdida»** (por defecto): quita solo el silencio digital del final
  (por debajo de -90 dB, no se oye) y une las muestras repetidas; suena exactamente igual. Funciona también con
  sonidos. Ejemplos: «Kit Worship I» 9,19 → 6,77 MB (-26 %). Suave/Media/Fuerte siguen recortando colas de batería.
- Corregido: el metrónomo con ritmo en «Escuchar» daba error.

### Contenido del pack
- **Qué trae cada .ppf**: cuántos **kits de batería**, cuántos **sonidos** (voces con muestras), voces que usan
  sonidos internos, **estilos** y **registros**, con la memoria de cada voz. En la app del móvil se puede tocar
  cada kit o sonido y **probar los estilos que vienen dentro del pack**; en el PC aparece en «Voces» y al abrir
  el pack; en la línea de comandos, `contenido`.
- **Voces de teclados anteriores** (EKB_LEGACY, muestras comprimidas WXC): se reconocen y se conservan. Antes
  se marcaban como errores y, al guardar un kit mejorado, sus muestras se borraban (la voz quedaba muda).
- «Mejorar kit» y «Compactar» trabajan con el kit de batería del pack y **no tocan los sonidos** (pianos, cuerdas…).

### Compactar el kit
- **Compactar** (Suave / Media / Fuerte) en «Mejorar kit»: recorta la cola de cada golpe donde ya casi no suena
  (con fundido y un largo máximo por pieza; las muestras con loop no se tocan) y une las muestras repetidas.
  El kit ocupa menos memoria en el PSR. También en la línea de comandos: `compactar` y `mejorar --compactar`.

### App para el móvil (web app)
- **PPF Tester en iPhone, Android y el navegador** (`docs/app`, publicada en GitHub Pages): abre un `.ppf`, tócalo con
  **pads** (más abajo = más fuerte) o con un teclado MIDI (Android/PC), ritmos de prueba, **estilos .sty** con el
  panel Intro/Main/Fill/Break/Ending, **revisión y compatibilidad** por modelo y **demo WAV** para compartir.
- Usa el mismo núcleo en Python (Pyodide en un worker) que la app de escritorio; el audio se toca con Web Audio,
  con corte de hi-hat y el secuenciador con la misma lógica que el PSR. Solo se renderiza una vez cada capa de
  velocidad real del kit, para que quepa en la memoria del teléfono.
- **Mejorar** en el móvil: elige teclado, sonido (plantillas) y compactación; compara **Original / Mejorado** con
  pads y guarda el `.ppf` mejorado (compartir o descargar). Se verifica antes de guardarlo.
- **Instalable y sin conexión** (manifest + service worker). Los archivos se procesan en el teléfono.
- `python build.py web` copia el núcleo a la web app; una prueba avisa si se queda desactualizado (70 pruebas en total).

## [5.0.0] - 2026-11-22

### Sonido
- **Mezcla de micrófonos**: en kits multi-micrófono (cercano, abajo/afuera, overheads, sala) junta cada golpe y
  deja elegir cuánto «ambiente» lleva. Una carpeta «OH» ya no se confunde con hi-hat abierto.
- **Sala integrada** en las muestras (al importar y en «Mejorar kit»): suena más grande sin gastar efectos del PSR.
- **Capas suaves mejores**: modelo de timbre por velocidad (menos brillo y ataque, más cuerpo relativo, platos que se apagan antes).
- **Nivel como los kits del teclado**: cada pieza a un nivel de referencia para que el kit no salte al cambiar de voz.
- **Fase estéreo**: detecta canales invertidos o desfasados (pérdida de graves en mono) y los corrige.

### Teclado y Expansion Manager
- **Compatibilidad por modelo** (S670 a S975) en «Revisión» y en la línea de comandos (`compat`).
- **Abrir en Expansion Manager** y pasos para instalar en el PSR. El archivo de instalación lo sigue creando
  Expansion Manager porque va cifrado para cada teclado.
- **Asistente paso a paso** para probar en el PSR: conexión, MIDI, audio, prueba completa, calibración e informe.

### Edición
- **Biblioteca de muestras** con búsqueda, etiquetas y favoritos; añade carpetas, kits abiertos o golpes de «Importar WAV».
- **Kit desde cero** con muestras de la biblioteca.
- **Set del teclado**: suma varios packs contra la memoria del modelo y sugiere qué quitar si no caben.
- **Comparar dos versiones** de un kit: qué cambió en cada tecla (capas, nivel, duración, brillo, afinación…) con A/B.

### Voces
- **Voces melódicas multisample**: detecta la nota de cada WAV (por el nombre o por el sonido), reparte el teclado
  y crea la voz usando una plantilla de voz normal hecha en Expansion Manager (comando `voz`).
- **Pads y sonidos sostenidos** con loop sin clics (búsqueda del mejor punto y crossfade).

### App
- **Modo En vivo** con pads grandes, ritmos, entrada MIDI y pantalla completa (F11).
- **Demos en MP3** (o WAV) para compartir: recorrido por cada pieza y ritmos (también `demo` en la línea de comandos).
- **Versión para macOS** (Apple Silicon) y MIDI multiplataforma (python-rtmidi fuera de Windows).
- Más estabilidad: la recolección de memoria de Python se hace solo en el hilo de la interfaz.
- 14 pruebas automáticas nuevas (29 en total).

## [4.0.0] - 2026-11-22

Las 20 mejoras de la hoja de ruta en una sola versión.

### Sonido
- **Variación humana** (round robin aproximado): al tocar, cada golpe varía un poco en afinación, volumen
  y brillo; al importar WAV, cada tecla puede alternar hasta 3 versiones del golpe por tramos de velocidad.
  El PSR no tiene round robin real: esto lo aproxima y ocupa más memoria.
- **Estéreo real** por pieza al importar (Auto / Sí / No), con su coste de memoria en cada modelo.
- **Calibrar la simulación con tu PSR**: toca unas notas por MIDI, las graba y ajusta la simulación
  (curva de tono y respuesta a la velocidad) para que suene como tu teclado.
- **Tocar desde un teclado MIDI** o desde el propio PSR (entrada MIDI) con el kit simulado.
- **Más ritmos** (worship 4/4 con toms, worship 6/8 build, balada 12/8, gospel shuffle, bossa, fill de toms),
  **metrónomo** y **swing**.
- **Grabar un loop** de lo que tocas (simulación o PSR real) y guardarlo en WAV.

### Edición
- **Ajuste fino por pieza** (golpe, cuerpo, brillo) con Antes / Después.
- **Plantillas de mejora**: Worship suave, Worship moderno, Rock potente, Natural, Solo limpieza y las tuyas.
- **Mejorar una carpeta** completa de .ppf para un modelo (también por línea de comandos).
- **Comparar con un kit de referencia**: balance entre piezas, brillo y largo de colas, con sugerencias.
- **Deshacer / rehacer** (Ctrl+Z / Ctrl+Y) en Muestras e Importar WAV.
- **Editor de mapeo**: arrastra una tecla a otra para mover o intercambiar su sonido y edita los rangos de velocidad.
- **Recortes y fades manuales** sobre la forma de onda (clic izquierdo = inicio, derecho = final).

### App
- **Actualización desde la app**: descarga la versión nueva e instala con un clic (versión .exe).
- **Registro de errores** y **reportar un problema** a GitHub con la información técnica (sin datos personales).
- **Idiomas**: español, inglés y portugués (la interfaz; los diagnósticos detallados siguen en español).
- **Tema claro** opcional.
- **Instalador `PPF-Tester-Setup.exe`**: accesos directos, desinstalador y «Abrir con» para archivos .ppf
  (sin quitarle los .ppf a Expansion Manager). Instalación por usuario, sin administrador.
- **Página del programa** en GitHub Pages.
- **Pruebas automáticas** (formato .ppf, audio, importación, mejora, mapeo, idiomas) en cada versión.

## [3.1.0] - 2026-11-22

### Añadido
- **Importar WAV**: elige (o arrastra) una carpeta con golpes de batería y la app arma el `.ppf` sola.
  - Lee WAV PCM 8/16/24/32 bits y float, mono o estéreo, a cualquier frecuencia (se convierte a 44.1 kHz).
  - Detecta cada pieza por las carpetas y el nombre (Kick, Snare, Toms/Floor Tom, Cymbals/Hi Hat…,
    en inglés, español y portugués) o por el sonido, e ignora loops y demos.
  - Agrupa las versiones de cada golpe y las capas de velocidad marcadas en el nombre (soft/hard, pp/ff, v1…).
  - Propone el kit en las teclas General MIDI (bombo 2, caja 2, crash 2, toms afinados en las teclas libres)
    y separa hi-hat cerrado/abierto por su duración.
  - Todo editable: tecla, pieza, versión, capas, afinación y activar/quitar; arrastra filas o archivos al
    piano para mover o asignar piezas (si la tecla está ocupada, se intercambian).
  - Ajusta el kit a la memoria del teclado elegido (S670 a S975) y aplica la mejora por pieza.
- Comando `importar` en la línea de comandos.

## [3.0.0] - 2026-11-22

### Añadido
- Interfaz completamente nueva con Qt (PySide6): barra lateral con indicador animado, tarjetas,
  transiciones de página, tipografía y espaciado profesionales, barra de título oscura.
- Fondo animado estilo worship: luces de escenario, rayos de luz y partículas que laten con el audio.
  Optimizado (≈15 % de un núcleo) y desactivable en Ajustes.
- Pantalla de bienvenida, arrastrar y soltar `.ppf`, archivos recientes, avisos (toasts), atajos
  (Ctrl+O, Ctrl+S, Ctrl+1…5), diálogo de Ajustes y Acerca de con enlaces a angelcm.com y GitHub.
- Piano con brillo al sonar, medidores de nivel, barras de memoria por modelo, logo que pulsa con la música.
- Aviso de nueva versión disponible en GitHub.

### Cambiado
- La interfaz Tkinter se reemplazó por Qt. El motor de audio, el formato `.ppf` y la línea de comandos no cambian.

## [2.0.0] - 2026-11-22

### Añadido
- Nuevo diseño "worship": negro profundo, luces doradas/coral, logo e ícono nuevos.
- Créditos "Desarrollado por Angel Cm" con enlace a angelcm.com (pie, Acerca de e informes).
- Pestaña **Mejorar kit**: procesado por pieza, balance, afinación de toms, corte de hi-hat,
  apertura de filtro y capas de velocidad ligeras, con control de memoria por modelo
  (PSR-S670, S770, S775, S970, S975).
- Pestaña **Escuchar**: simulación del motor del PSR, PSR real por MIDI con monitor y grabación,
  comparación A/B y ritmos de prueba.
- Editor de parámetros por tecla, reemplazo de muestras por WAV, vista de espectro y "Guardar como".
- Comando `mejorar` en la línea de comandos.
- Ejecutable para Windows (`PPF-Tester.exe`) publicado en cada versión.

### Cambiado
- Se eliminó la dependencia de SciPy (filtros con NumPy) para que el ejecutable pese menos.

## [1.0.0] - 2026-11-22

### Añadido
- Lectura y escritura del formato `.ppf` de Yamaha Expansion Manager.
- Análisis de muestras y del kit, correcciones automáticas, exportación a WAV e informe HTML.
- Prueba en el teclado por USB-MIDI con grabación.
