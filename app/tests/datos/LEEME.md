# Datos de prueba (sintéticos)

Todos los archivos de esta carpeta son **sintéticos**: imitan la estructura de las respuestas reales para que las
pruebas no dependan de la red, pero sus valores son inventados.

- `darwinex.json`: misma forma que el JSON de condiciones de Darwinex. Swaps, comisiones, márgenes y spreads
  medios son inventados. Se conservan las especificaciones de contrato (tamaño, tick, tick value, divisa,
  horario, día de triple swap) porque las reglas que se prueban dependen de ellas; entre ellas, el caso de NI225,
  cuyo tick value no cuadra con su tick.
- `precios.json`: precios bid/ask redondos, con las mismas distancias que necesitan las pruebas (por ejemplo,
  0.5 pips en EURUSD).
- `bce.xml`: estructura del XML diario del BCE con tipos inventados.
- `costes.html`: frase inventada con las palabras que busca la app («displayed per order … 2 orders»).

El `medias.json` del spread medio automático no se guarda como archivo: lo crea `medias()` de `apoyo.py`
con valores sintéticos y fechas relativas a hoy.

Solo se usan en las pruebas automáticas. La aplicación siempre consulta las fuentes reales en el momento.
Hasta el 2026-12-01 esta carpeta guardaba respuestas reales del 2026-11-26; siguen en el historial de git.
