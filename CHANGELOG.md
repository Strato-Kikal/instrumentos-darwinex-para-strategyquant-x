# Cambios

## Sin publicar

- **App 2.7.0, lista para publicarse como web**: página en español e inglés (ES/EN, `?lang=en`, recuerda la elección), adaptada a móvil y ordenador (los valores largos ya no se salen de la pantalla en 390 px). `render.yaml` para Render plan gratuito y `app/DESPLIEGUE.md` con los pasos, costes y mantenimiento. No se ha publicado.
- Servidor: detrás de un proxy (`RENDER=true` o `ISQX_PROXY=1`) cuenta las consultas por visitante con `X-Forwarded-For` y envía HSTS; nuevo límite global de 120 consultas por minuto y cabecera `Permissions-Policy`. En local funciona igual que antes.
- Pruebas de la app: 81 → 88 (proxy, límites, cabeceras, traducciones completas, `render.yaml` y arranque como en Render). `test_petroleo_nota_propia` usa ahora la hora fija del jueves: con la hora real fallaba los miércoles (swap de XTIUSD a 1/3 ese día).
- **Datos de prueba sintéticos**: `app/tests/datos/` ya no guarda respuestas reales de Darwinex, del feed de precios, del BCE ni de la página de costes; ahora son datos inventados con la misma estructura. Las pruebas comprueban lo mismo (81 en la app, 110 en la skill); solo cambian los valores esperados. La app y la skill siguen consultando las fuentes reales.
- **Presentación pública** en GitHub Pages (`docs/index.html`), enlazada como «Ver presentación» al principio del README.
- **Sin paquetes ZIP de la app**: se retiran de Releases los `instrumentos-sqx-*.zip` de las versiones 2.2.0 a 2.6.1 (las notas y etiquetas se conservan). El README de la app explica cómo ejecutarla desde el repositorio y cómo probarla en el móvil por la misma Wi-Fi.
- Prueba de la app `test_nombre_archivo` con hora fija de mercado abierto: con la hora real fallaba después del cierre de NI225 (20:59 UTC), porque entonces la tabla sale PROVISIONAL con el último spread. Fallaba igual en la 2.6.1 y la 2.6.2; el código de la app no cambia.

## 2.6.2 (2026-12-01): la skill termina sin validaciones manuales

- **Sin pasos en MT5 ni en SQX**: la skill ya no pide abrir MetaTrader 5 ni StrategyQuant X, ni hacer backtests. Una tabla queda COMPLETA cuando todos sus datos tienen fuente y pasan las comprobaciones automáticas de `tabla.py` (fuentes, fechas, unidades, fórmulas y coherencia). Lo que no tiene respaldo en las fuentes sigue PENDIENTE DE VERIFICAR con su motivo, y el spread de menos de 30 días sigue PROVISIONAL.
- Retirado: la orden `tabla.py prueba`, el paso 5 de la entrega de `SKILL.md` («validada en SQX»), la fila «Revisión final» de `reference/tabla-reglas.md`, las secciones «Prueba en StrategyQuant X» y «Comprobaciones por símbolo» de `reference/verificacion-fuentes.md`, la sección de comprobaciones de `templates/confirmado.md` y las remisiones a MT5 de los motivos de pendiente (spread medio, Pip/Tick, triple swap de XTIUSD/XNGUSD, swaps de cripto) y de los ejemplos. `guias/coherencia.md` queda como lista opcional.
- La comisión ida y vuelta (fija y en %) se documenta como criterio de la skill, con sus fuentes.
- La app «Instrumentos SQX» no cambia: conserva su sección opcional «Comprobaciones pendientes en SQX» y su texto para el feed congelado (comprobado con 29 casos antes y después, sin diferencias).
- Pruebas: skill 105 → 110 (nueva `TestSinValidacionManual`: estados COMPLETA, PROVISIONAL e INCOMPLETA y documentos de la skill sin pasos manuales); app 81, sin cambios.
- La app no cambia de funcionamiento: sigue siendo la 2.6.1 (sin zip nuevo; la descarga sigue siendo `instrumentos-sqx-2.6.1.zip`).

## 2.6.1 (2026-12-01): avisos de datos desactualizados y CI estable

- **Darwinex desactualizado**: si `updateDate` del JSON de Darwinex tiene más de 4 días, la consulta sale «desactualizado» (en rojo en la app) y un aviso pide comprobar swaps, comisión y contrato en MT5 antes de usarlos; si no trae fecha, también avisa. Antes salía «correcto» aunque los swaps fueran de hace días.
- **Feed congelado**: la cotización congelada ya no sirve de precio para la comprobación de la comisión en % (BTCUSD/ETHUSD calculaban el importe con el precio congelado); la comprobación explica cómo calcularlo con el precio de entrada del backtest.
- **Ayuda de costes caída**: la comisión queda pendiente y ahora además lo avisa, como el BCE.
- **CI**: en macOS solo Python 3.9 y 3.13 y límite de 15 min por job; GitHub cancelaba jobs de macOS ARM sin asignarles runner («not acquired by Runner») y dejaba main en rojo sin fallar ninguna prueba.
- Documentación: la media llega a 30 días el 2026-12-29, no el 2026-12-27 (la primera muestra válida es del lunes 2026-11-30; el muestreo empezó en fin de semana). La app ya calculaba bien la fecha.
- `reference/verificacion-fuentes.md`: comprobación concreta por símbolo (EURUSD, NDX, XAUUSD, NI225, XTIUSD, XNGUSD, BTCUSD, ETHUSD) con el dato a mirar en SQX o MT5 y el resultado esperado.
- Pruebas: app 79 → 81 (tres regresiones nuevas o ampliadas; el JSON guardado de Darwinex lleva ahora un `updateDate` reciente). Skill 105, sin cambios. App «Instrumentos SQX» 2.6.1; descarga en Releases (`instrumentos-sqx-2.6.1.zip`).

## 2.6.0 (2026-12-01): spread provisional, vigilancia del muestreo y excepciones

- **Spread medio provisional**: una media de menos de 30 días o el último spread de cierre ya no dejan la tabla COMPLETA, sino **PROVISIONAL** (válida, en ámbar en el PDF y en la app, con la fecha en que la media llegará a 30 días; sufijo `_PROVISIONAL`). `validar --estricto` la cuenta como fallo.
- **Muestreo**: la primera cotización de un símbolo solo sirve de referencia (no cuenta); nueva lista `sin_cotizacion` en `medias.json` con los símbolos que llevan 2 horas con el mercado abierto sin cotización nueva (feed congelado: BTCUSD y ETHUSD desde al menos el 2026-11-26). Default Spread lo explica en vez de decir que faltan muestras, y la app no muestra el spread instantáneo de una cotización congelada. Nuevo archivo de estado `vigilancia.json` en la rama de datos.
- **Vigilancia**: la fuente del spread guarda `generado_utc` y la validación avisa si `medias.json` lleva más de 2 horas sin actualizarse; nueva orden `tabla.py muestreo`; nueva tarea `vigilancia-muestreo.yml` (falla y GitHub avisa si el muestreo se detiene) con `app/vigilar_muestreo.py`.
- **Prueba en SQX con importes**: nueva orden `tabla.py prueba <SÍMBOLO> [--precio P]` y misma función en la app: coste del spread, comisión (fija o en %), swap normal y triple de una operación de 1 lote, para contrastarlos en un backtest.
- **NI225**: Pip/Tick Step = tickSize (1) cuando la cotización del feed lo confirma (el tickValue de Darwinex no cuadra y se descarta); antes quedaba pendiente.
- **XTIUSD y XNGUSD**: según help.darwinex.com/swaps-xtiusd-xngusd no hay triple swap real; Triple swap queda pendiente con el motivo exacto y la prueba en SQX que lo resuelve; los swaps leídos con datos del miércoles quedan pendientes (Darwinex los muestra a 1/3); la hora de cobro sale de la nota de materias primas.
- Documentación: excepciones en `reference/tabla-reglas.md`, revisión de fuentes del 2026-12-01 y procedimiento de la prueba en SQX en `reference/verificacion-fuentes.md`.
- Pruebas: skill 96 → 105; app 74 → 79. App «Instrumentos SQX» 2.6.0 (caché de la PWA v6); descarga en Releases (`instrumentos-sqx-2.6.0.zip`).

## 2.5.1 (2026-12-01): textos neutrales y avisos

- Redacción técnica neutral en los mensajes y la documentación del criterio del spread medio: `scripts/tabla.py` («el criterio de la skill es…», «otra fuente verificable de spread medio con el mismo criterio»), `reference/tabla-reglas.md`, `reference/spread-slippage.md` y `examples/NDX.json` y `examples/BTCUSD.json`. La prueba `test_criterio_de_la_academia` pasa a llamarse `test_criterio_spread`. Las reglas y los cálculos no cambian. Las entradas anteriores de este registro se conservan tal cual.
- Nuevo `NOTICE`: copyright, aviso de no afiliación y de marcas (StrategyQuant, SQX, Darwinex) y atribuciones de terceros (métricas AFM de Adobe y fuentes de datos). Aviso de no afiliación en los dos README.
- **Muestreo**: la tarea `spread-medio.yml` ya no usa el `schedule` de GitHub, que se retrasaba o se saltaba ejecuciones (del 2026-11-29 al 2026-12-01, unas 2 ejecuciones al día en vez de 96). La lanza un cron externo cada 15 minutos mediante `workflow_dispatch`.
- La app no cambia de funcionamiento: sigue siendo la 2.5.0 (sin zip nuevo).

## 2.5.0 (2026-11-28): último spread con el mercado cerrado

- **Mercado cerrado y spread medio pendiente → Default Spread = último spread de la última sesión abierta** (ask − bid de la última cotización de Darwinex antes del cierre, en pips, sin comisiones), provisional hasta la reapertura. Nueva fuente `cierre` (`cierre_utc`, `reabre_utc`); `tabla.validar` la rechaza si se consultó con el mercado ya abierto y siempre avisa de que es provisional. La media, cuando existe, tiene prioridad.
- **Muestreo**: `medias.json` incluye `cierres` con el último spread, la hora de cierre y la de reapertura de cada símbolo cerrado (horario de Darwinex, también pausas diarias).
- **Skill**: `tabla.py spread <SÍMBOLO>` lo devuelve listo para el JSON (aunque el símbolo aún no tenga ninguna muestra). **App**: si `medias.json` aún no lo trae, lo calcula con el feed y el horario de Darwinex; PDF «X pips · último spread · mercado cerrado».
- Pruebas: la hora queda fija donde el resultado depende de si el mercado está abierto (antes fallaban en fin de semana). Skill 90 → 96; app 69 → 74.
- App «Instrumentos SQX» 2.5.0; descarga en Releases (`instrumentos-sqx-2.5.0.zip`).
- Ramas ya fusionadas borradas (`spread-medio-automatico`, `spread-medio-forex-benchmark`, `version-2.3.0`); se conserva `datos-spread`.

## 2.4.0 (2026-11-28): spread medio automático, sin escribir nada

- **Default Spread = Spread medio de 30 días — 24 horas — Darwinex — muestreo automático ISQX cada 15 min — sin comisiones.** Nadie lo escribe: la tarea programada `.github/workflows/spread-medio.yml` lee cada 15 minutos el bid/ask de Darwinex (el feed que usa su web) para todos sus símbolos, guarda ask − bid en pips del Pip/Tick Size de la tabla solo con el mercado abierto (horario de Darwinex) y si la cotización cambió, y publica `medias.json` en la rama `datos-spread`.
- **Cubre forex, índices, metales, petróleo, gas y cripto** (antes, índices, petróleo y cripto quedaban PENDIENTE). Cada símbolo necesita 48 muestras (unas 12 horas de mercado) antes de tener valor; mientras tanto queda PENDIENTE y se rellena solo. El muestreo empezó el 2026-11-28: hasta el 2026-12-27 la media cubre menos de 30 días y la ficha lo dice.
- **App**: desaparecen los campos «Spread medio» y «Fecha final de los datos»; la API ya no lleva `spread_medio` ni `datos_hasta`. Nuevos `sqx/muestreo.py` y `muestreo_spread.py`; `pip_regla()` comparte la regla de Pip/Tick entre la tabla y el muestreo.
- **Skill**: nueva orden `tabla.py spread <SÍMBOLO>`, que descarga la media y muestra el valor y la fuente listos para el JSON. Claude ya no pide el spread al usuario.
- **`tabla.py`**: nueva fuente `promedio` del muestreo (criterio exacto, `muestras` ≥ 48, `desde`/`hasta` de 30 días como máximo, `pip_fuente` = Pip/Tick de la tabla, redondeo comprobado). Se sigue aceptando la de Forex Benchmark de tablas anteriores.
- **XAGUSD**: comprobada la unidad de Forex Benchmark (pips de 0.01) contra el bid/ask de Darwinex del 2026-11-28 (0.019 USD frente a 1.63 → 0.0163 USD).
- PDF de la app: la página de fuentes ya no se pasa a una tercera página cuando hay avisos de fin de semana.
- La tarea de pruebas no se ejecuta en la rama `datos-spread`.
- Pruebas: skill 82 → 90; app 58 → 69.
- Pendiente: comparar la media con la de Forex Benchmark cuando haya 30 días de muestras (a partir del 2026-12-27) y la prueba dentro de StrategyQuant X build 143.

## 2.3.0 (2026-11-27): spread medio de Forex Benchmark (criterio de la academia)

- **Default Spread = Spread medio de 30 días — 24 horas — Darwinex — Forex Benchmark — sin comisiones** en la skill y en la app. Antes era la lectura instantánea de Darwinex. Reglas, unidades y cobertura en `reference/spread-slippage.md`; verificación del 2026-11-27 en `reference/verificacion-fuentes.md`.
- **Esquema 3 del JSON**: nueva fuente `promedio` (fuente, bróker, 30 días, 24 horas, comisión excluida, unidad, lectura, `pip_fuente`, fecha y hora de consulta y, opcional, `datos_hasta`). `tabla.py` rechaza cualquier otro criterio y la lectura instantánea como Default Spread. La lectura instantánea pasa a `spread_instantaneo` (opcional, solo informativa).
- `tabla.py migrar` convierte los esquemas 1 y 2: conserva la lectura en `spread_instantaneo` y deja Default Spread PENDIENTE hasta añadir el spread medio.
- **Forex Benchmark no se consulta de forma automática** (sin API; sus condiciones de uso lo impiden): el usuario copia el valor. La app tiene dos campos nuevos (spread medio y fecha final de los datos).
- **Cobertura**: forex entre USD, EUR, JPY, GBP, CAD, AUD, NZD y CHF, y XAUUSD. XAGUSD y exóticos (unidad sin comprobar), índices, petróleo y cripto quedan PENDIENTE con alternativas (MT5 de Darwinex 30 días, promedio de Darwinex, otra fuente de la academia), sin sustituir la fuente.
- **PDF de la skill**: la columna pasa a «Spread medio (pips)» y debajo de la tabla 1 aparecen el criterio, la fecha de consulta, el periodo (distinto de la consulta) y el spread instantáneo aparte. **PDF de la app**: casilla «Default Spread» («X pips · medio 30 días · 24 h»), las mismas líneas bajo la tabla 1, una comprobación nueva en SQX (spread y comisión separados) y el spread instantáneo como fila informativa en la página de fuentes.
- Aviso si el spread medio y el instantáneo se diferencian más de 5 veces (posible error de copia).
- Ejemplos: EURUSD (0.42) y XAUUSD (48.23) con el spread medio real del 2026-11-27; NDX queda INCOMPLETA (Forex Benchmark no publica índices).
- Sin cambios: comisión (por orden × 2), swaps, triple swap, Pip/Tick, Point Value, perfil (rollover 23:59, MT5, USD, Dukascopy, EST+07).
- `SKILL.md`: la descripción del encabezado va entre comillas (el «: » de «Perfil predeterminado: MT5» rompía el YAML estricto).
- Pruebas: skill 68 → 82; app 50 → 58.
- App «Instrumentos SQX» 2.3.0; descarga en Releases (`instrumentos-sqx-2.3.0.zip`).
- Pendiente de comprobar dentro de StrategyQuant X build 143: coste del spread y comisión cobrada una sola vez. XAGUSD sigue pendiente (unidad de Forex Benchmark sin contrastar).

## 2.2.0 (2026-11-27): aplicación «Instrumentos SQX»

- Nueva carpeta `app/`: aplicación web instalable (PWA) y servidor en Python (solo biblioteca estándar) que preparan la tabla de un símbolo sin Claude: consultan Darwinex, el feed de spread, el BCE y la página de costes de Darwinex, aplican las reglas de `reference/`, validan con `tabla.validar()` y generan el PDF (página 1 igual que la de la skill + anexo de fuentes, fechas, fórmulas y ajustes). Ver `app/README.md`.
- 50 pruebas nuevas en `app/tests/` y un paso más en GitHub Actions.
- Revisión del PDF de la app (comprobada con GBPUSD y NDX en vivo el 2026-11-26): página 1 para rellenar SQX directamente (Pip/Tick Size y Pip/Tick Step; Tipo de swap «Dinero / Money» en USD por lote y día; comisión «X USD por lote, ida y vuelta» con la fecha del cambio del BCE; spread «X pips · lectura puntual» con la hora; rollover 23:59 como ajuste del perfil con la zona de los datos, separado del cobro de Darwinex a las 17:00 NY = 00:00 servidor MT5; estado «Datos completos · pendiente de validar en SQX» o lista de lo que falta; comprobaciones pendientes en SQX bajo las tablas). Página 2 con fuentes, fórmulas y enlaces clicables; sin la tercera página casi vacía. El PDF de la skill (`tabla.py`) no cambia.
- Icono de la app: el texto pasa de «SQX» a «ISQX» (mismos colores y estilo; letras ajustadas para leerse en tamaños pequeños). El nombre de la app sigue siendo «Instrumentos SQX».
- La skill no cambia: `SKILL.md`, `scripts/tabla.py`, `config/`, `reference/`, `guias/`, `examples/` y `tests/` quedan igual.

## 2.1.0 (2026-11-26)

- **Nuevo nombre**: «Instrumentos Darwinex para StrategyQuant X». El comando pasa a ser `/instrumentos-darwinex-para-strategyquant-x` (antes `/strategyquant-darwinex`) y la carpeta de la skill, `~/.claude/skills/instrumentos-darwinex-para-strategyquant-x`. La carpeta de datos (`~/strategyquant-darwinex-datos`) y las variables `SQD_*` no cambian.
- **Acumulado**: si alguna tabla guardada no es válida (p. ej., formato v1) y queda fuera, el acumulado anterior se guarda como `Tablas_<bróker>_todas_anterior_<fecha_hora>.pdf` antes de sustituirlo. Antes se sobrescribía sin copia y se perdían las tablas excluidas. 2 pruebas nuevas (68 en total).
- **Windows**: la salida de `tabla.py` va siempre en UTF-8. Antes, al leerla otro programa (Claude, Git Bash, las pruebas), salía en cp1252 y los acentos y símbolos (✗, ·) llegaban dañados.
- Las rutas de navegadores de macOS se construyen siempre con «/», también al calcularlas en otro sistema (la prueba fallaba en Windows).
- **Publicación en GitHub**: instalación con `git clone` en el README, GitHub Actions que ejecuta las pruebas con Python 3.8 a 3.13 en Linux, macOS y Windows, e insignia de CI.
- `reference/tabla-reglas.md`: triple swap de metales comprobado (WEDNESDAY, nota de Darwinex del 2026-11-26); XTIUSD y XNGUSD remiten a su nota propia.
- README: nuevas limitaciones (feed de spread no documentado; cuentas de Forex y CFD de Darwinex no disponibles para nuevos clientes minoristas en España, según su web) y sistemas probados a mano frente a CI.
- Prueba real de principio a fin en Claude Code con XAUUSD (2026-11-26): tabla COMPLETA, spread leído del feed porque la tabla web mostraba «--- pips».

## 2.0.3 (2026-10-28)

- PDF: la cabecera «Slippage» ya no se parte («Slippag / e»). La columna pasa de 98 a 125 de ancho relativo, tomados de «Spread» (211 → 184); el ancho total de la tabla no cambia.
- Se retiran las referencias al «PDF de referencia», que no forma parte del proyecto. Pasan a llamarse «convenciones de la skill» en `reference/tabla-reglas.md`, `SKILL.md`, `scripts/tabla.py` (comentarios), `examples/` y `tests/`. Las reglas no cambian.

## 2.0.2 (2026-10-28)

- `reference/tabla-reglas.md`: la sección «Indicaciones de la academia» (texto de terceros) se sustituye por «Reglas prácticas», redactada de nuevo y basada en fuentes oficiales (`reference/verificacion-fuentes.md`). Ya no manda sobre las fuentes oficiales: si discrepan, la casilla queda PENDIENTE DE VERIFICAR. Los días de triple swap salen siempre de la nota de Darwinex.
- `SKILL.md`: retirada la mención a la academia.
- PDF: las líneas de las tablas pasan de negro (`#000`) a azul grisáceo (`#7A93B2`). El resto del formato no cambia.

## 2.0.1 (2026-10-27)

- Licencia **MIT** (`LICENSE`, Copyright (c) 2026 Kike Argandona). El README indica la licencia y el autor.
- Sin cambios de funcionalidad, estructura ni configuración. La firma «Skill created by Kike Argandona» sigue en todos los PDF.

## 2.0.0 (2026-10-27)

### Comportamiento unificado (solo PDF)
- Se retiran `scripts/sqd.py` y `templates/instrumento.csv`: la entrega es solo PDF. Se corrigen todas las referencias al CSV en `reference/` y `guias/`.
- **Comisión y triple swap** se rellenan cuando hay evidencia (ya no quedan vacíos para rellenar a mano).
- **Tick real**: `No Pip/Tick` es el tick mínimo de cada instrumento. `÷ 10` solo en forex; en el resto, tick value ÷ contrato. El validador avisa si se aplica `÷ 10` fuera de forex.
- **Comisión ida y vuelta**: comisión por orden de Darwinex × 2, comprobada por el script. La evidencia está en `reference/verificacion-fuentes.md`; la prueba en build 143 sigue pendiente.
- `PENDIENTE DE VERIFICAR` en cualquier dato, con su motivo. La tabla queda **INCOMPLETA**: el PDF lleva `_INCOMPLETA` en el nombre, un aviso bajo el título y las casillas en rojo.

### Validación (`tabla.py validar`)
- Pip/Tick, No Pip/Tick y Point Value > 0; spread y comisión ≥ 0; los swaps admiten cualquier signo.
- Fechas y horas reales (rechaza 2026-02-30, 25:00, fechas futuras y fuentes posteriores a la consulta).
- Tipos de datos (números entre comillas, listas, objetos) y JSON vacío, dañado o con la raíz equivocada, con mensajes que indican línea y columna.
- **Fuentes estructuradas (esquema 2)**: `dato` (url + fecha), `observado` (spread: + hora UTC, unidad y lectura), `calculo` (fórmula + entradas con sus fuentes), `regla`, `pendiente`. Formato en `reference/formato-json.md`.
- Coherencia: conversión del spread, comisión × 2, point value = contrato, tick = tick value ÷ contrato.
- Estados **COMPLETA / INCOMPLETA / NO VÁLIDA**: tener texto en todas las casillas ya no basta para que una tabla cuente como completa.
- Orden `migrar` para pasar los JSON v1 al v2. Guarda una copia `.json.v1` y señala lo que falta completar.

### PDF portable
- Detecta Chrome, Edge, Chromium o Brave en macOS, Windows y Linux. Opción `--navegador` / `SQD_NAVEGADOR` (en macOS admite el paquete `.app`).
- Mensaje con ejemplos si no hay navegador. Repite con `--headless` en navegadores antiguos y usa `--no-sandbox` en Linux como root.
- Comprueba que el PDF es válido (cabecera, `%%EOF`, al menos una página) antes de sustituir el archivo; si falla, no deja un PDF roto.
- Los símbolos usados en nombres de archivo solo admiten `A-Z 0-9 . _ -`, sin `..`, y la ruta final se comprueba dentro de la carpeta de datos. El texto mostrado en el PDF (p. ej., `DAX / GDAXI`) se separa de la clave del archivo (`DAX_GDAXI.json`).

### Perfil configurable
- `config/perfil.json`: Darwinex · MT5 · USD · Dukascopy (SQ default) clonado a «(EST+07) New York Trading hours, US DST», con los **ajustes personales** del autor (slippage 0, min dist. 0, order mult. 1, order step 0.01, rollover 23:59). Se puede sustituir con `DATA/perfil.json`, `SQD_PERFIL` o `--perfil`.
- Las dos tablas y la firma «Skill created by Kike Argandona» se mantienen.

### Entrega
- README (instalación, requisitos, uso, ejemplos, limitaciones), ejemplos reales en `examples/`, 66 pruebas en `tests/` y `.gitignore`.
- `templates/confirmado.md` sin datos personales.
- Licencia: pendiente de decisión del autor (resuelto en 2.0.1: MIT).

### Migración desde 1.x
Los JSON antiguos de `~/strategyquant-darwinex-datos/tablas/` no son válidos en v2 y quedan fuera del PDF acumulado hasta que se migren: `tabla.py migrar <SÍMBOLO>` y completar las entradas de los cálculos que indique.
