"""Spread medio automático: muestreo del bid/ask de Darwinex (solo biblioteca estándar).

Una tarea programada de GitHub Actions (.github/workflows/spread-medio.yml) ejecuta
app/muestreo_spread.py cada 15 minutos:
  1. lee la lista de símbolos y sus horarios de los datos de Darwinex,
  2. lee el bid/ask de todos ellos en el feed de precios que usa la web de Darwinex,
  3. guarda ask − bid en pips (mismo Pip/Tick Size que la tabla) solo si el mercado está abierto
     y la cotización ha cambiado desde la muestra anterior (así no cuentan festivos ni pausas),
  4. publica medias.json con la media de los últimos 30 días de cada símbolo y, de los que tienen
     el mercado cerrado, su último spread antes del cierre («cierres»): la app y la skill lo usan
     como Default Spread provisional mientras la media siga pendiente y el mercado no reabra.
  5. vigila el feed: si un símbolo con el mercado abierto repite la misma cotización durante
     RONDAS_CONGELADO rondas seguidas (2 horas), lo publica en «sin_cotizacion»: sin cotizaciones
     nuevas no hay muestras, y la app y la skill lo dicen en vez de esperar sin más.
Los datos viven en la rama «datos-spread» del repositorio; la app y la skill los leen de
tabla.URL_DATOS_SPREAD. Sin comisiones: es solo el spread.
"""
import datetime as dt
import json
from decimal import Decimal
from pathlib import Path

from . import tabla
from .instrumento import CLASES, hora_nueva_york, pip_regla

DIAS_MEDIA = 30          # ventana de la media (días naturales, el de hoy incluido)
DIAS_GUARDADOS = 40      # se borran los días más antiguos
POR_PETICION = 30        # símbolos por petición al feed de precios
RONDAS_CONGELADO = 8     # rondas seguidas sin cotización nueva con el mercado abierto (2 horas)


def hora_londres(utc):
    """Hora de Londres con el horario de verano del Reino Unido (último domingo de marzo a último
    domingo de octubre, a la 01:00 UTC)."""
    a = utc.year

    def ultimo_domingo(mes):
        d = dt.date(a, mes + 1, 1) - dt.timedelta(days=1) if mes < 12 else dt.date(a, 12, 31)
        return d - dt.timedelta(days=(d.weekday() + 1) % 7)

    inicio = dt.datetime.combine(ultimo_domingo(3), dt.time(1), dt.timezone.utc)
    fin = dt.datetime.combine(ultimo_domingo(10), dt.time(1), dt.timezone.utc)
    return utc + dt.timedelta(hours=1 if inicio <= utc < fin else 0)


def hora_local(zona, utc):
    if zona == "Europe/London":
        return hora_londres(utc)
    return hora_nueva_york(utc)  # America/New_York y, si llega otra zona, la de Darwinex


def leer_hora(texto):
    try:
        h, m, *s = (int(x) for x in str(texto).split(":"))
        return dt.time(h, m, s[0] if s else 0)
    except (ValueError, TypeError):
        return None


def abierto(r, utc):
    """True si el instrumento cotiza en ese momento según el horario que publica Darwinex
    (opentime/closetime en su zona). Sesión dentro del día (p. ej., 01:30–20:55): de lunes a
    viernes. Sesión que cruza la medianoche (17:05–16:55): abre el domingo y cierra el viernes."""
    apertura, cierre = leer_hora(r.get("opentime")), leer_hora(r.get("closetime"))
    if apertura is None or cierre is None:
        return False
    local = hora_local(r.get("timezone"), utc)
    dia, hora = local.weekday(), local.time()  # lunes = 0 … domingo = 6
    if apertura < cierre:
        return dia <= 4 and apertura <= hora < cierre
    return (dia in (6, 0, 1, 2, 3) and hora >= apertura) or (dia <= 4 and hora < cierre)


BUSQUEDA_MAX = dt.timedelta(days=10)  # tope al buscar el cierre o la reapertura (festivos largos)


def cambio_estado(r, utc, hacia_atras):
    """Primer minuto (UTC) en que el mercado está abierto, buscando desde «utc» hacia delante
    (reapertura) o el minuto siguiente al último abierto hacia atrás (cierre). None si no lo
    encuentra en BUSQUEDA_MAX. Busca en pasos de 15 min y afina minuto a minuto."""
    t = utc.replace(second=0, microsecond=0)
    signo = -1 if hacia_atras else 1
    grueso, fino = dt.timedelta(minutes=15 * signo), dt.timedelta(minutes=signo)
    recorrido = dt.timedelta(0)
    while recorrido <= BUSQUEDA_MAX:
        if abierto(r, t + grueso):
            for _ in range(15):
                t += fino
                if abierto(r, t):
                    return t + dt.timedelta(minutes=1) if hacia_atras else t
            return None
        t += grueso
        recorrido += abs(grueso)
    return None


def cierre_reapertura(r, utc):
    """(cierre, reapertura) en UTC de un mercado cerrado en «utc», o None si está abierto o no se
    encuentran."""
    if abierto(r, utc):
        return None
    cierre, reabre = cambio_estado(r, utc, True), cambio_estado(r, utc, False)
    return (cierre, reabre) if cierre and reabre else None


def entrada_cierre(r, bid, ask, pip, utc):
    """Entrada de «cierres» de medias.json: último spread (pips) antes del cierre, o None."""
    cr = cierre_reapertura(r, utc)
    if cr is None or ask < bid:
        return None
    return {"spread": format(((ask - bid) / pip).normalize(), "f"),
            "pip": format(pip.normalize(), "f"), "bid": format(bid, "f"), "ask": format(ask, "f"),
            "cierre_utc": cr[0].strftime("%Y-%m-%d %H:%M"),
            "reabre_utc": cr[1].strftime("%Y-%m-%d %H:%M")}


def cierres(dx, precios, ultimas, ahora):
    """{símbolo: entrada} de los símbolos con el mercado cerrado. La cotización es la que da el
    feed con el mercado cerrado (la última antes del cierre); si no da ninguna, la última muestra
    guardada en ultimas.json."""
    res = {}
    for ticker, _, r, pip in instrumentos(dx):
        if abierto(r, ahora):
            continue
        q = precios.get(ticker)
        if not q and ultimas.get(ticker):
            try:
                q = tuple(Decimal(x) for x in ultimas[ticker])
            except ArithmeticError:
                q = None
        e = entrada_cierre(r, q[0], q[1], pip, ahora) if q else None
        if e:
            res[ticker] = e
    return res


def instrumentos(dx):
    """[(ticker, clase, registro de Darwinex, Pip/Tick Size)] de las clases que cubre la skill."""
    res = []
    for clase in CLASES:
        for r in dx.get(clase) or []:
            if not isinstance(r, dict) or not r.get("asset"):
                continue
            pip = pip_regla(clase, r)
            if pip is not None:
                res.append((str(r["asset"]).upper(), clase, r, pip))
    return res


def cargar(ruta, defecto):
    try:
        return json.loads(Path(ruta).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return defecto


def guardar(ruta, datos):
    Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    Path(ruta).write_text(json.dumps(datos, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                          encoding="utf-8")


def vigilar(vigilancia, ticker, ahora, cambio):
    """Cuenta las rondas seguidas con el mercado abierto sin cotización nueva de un símbolo.
    vigilancia: {símbolo: {"rondas": n, "desde": "AAAA-MM-DD HH:MM"}} («desde» = última vez que
    la cotización cambió o, si nunca cambió, la primera vez que se vio)."""
    marca = ahora.strftime("%Y-%m-%d %H:%M")
    if cambio:
        vigilancia[ticker] = {"rondas": 0, "desde": marca}
        return
    e = vigilancia.setdefault(ticker, {"rondas": 0, "desde": marca})
    e["rondas"] = int(e.get("rondas", 0)) + 1


def muestrear(dx, precios, ultimas, dia, ahora, vigilancia=None):
    """Añade a «dia» ({símbolo: {n, suma, min, max, pip}}) una muestra por símbolo abierto cuya
    cotización ha cambiado. precios: {símbolo: (bid, ask) o None}. ultimas: {símbolo: [bid, ask]}
    de la muestra anterior (se actualiza). La primera cotización de un símbolo (sin una anterior
    con la que compararla) solo se guarda como referencia: no cuenta, porque podría ser una
    cotización congelada. vigilancia: ver vigilar(). Devuelve {"anadidas", "cerrados",
    "sin_cambio", "sin_datos", "primera"}."""
    vigilancia = {} if vigilancia is None else vigilancia
    cuenta = {"anadidas": 0, "cerrados": 0, "sin_cambio": 0, "sin_datos": 0, "primera": 0}
    for ticker, _, r, pip in instrumentos(dx):
        if not abierto(r, ahora):
            cuenta["cerrados"] += 1
            continue
        q = precios.get(ticker)
        if not q or q[1] < q[0]:
            cuenta["sin_datos"] += 1
            vigilar(vigilancia, ticker, ahora, False)
            continue
        bid, ask = q
        actual = [format(bid, "f"), format(ask, "f")]
        anterior = ultimas.get(ticker)
        if anterior == actual:
            cuenta["sin_cambio"] += 1
            vigilar(vigilancia, ticker, ahora, False)
            continue
        ultimas[ticker] = actual
        if anterior is None:
            cuenta["primera"] += 1
            vigilar(vigilancia, ticker, ahora, False)
            continue
        vigilar(vigilancia, ticker, ahora, True)
        pips = (ask - bid) / pip
        e = dia.setdefault(ticker, {"n": 0, "suma": "0", "pip": format(pip.normalize(), "f")})
        if e.get("pip") != format(pip.normalize(), "f"):  # cambió el Pip/Tick Size: se reinicia
            e = dia[ticker] = {"n": 0, "suma": "0", "pip": format(pip.normalize(), "f")}
        e["n"] += 1
        e["suma"] = format(Decimal(e["suma"]) + pips, "f")
        e["min"] = format(min(Decimal(e.get("min", pips)), pips), "f")
        e["max"] = format(max(Decimal(e.get("max", pips)), pips), "f")
        cuenta["anadidas"] += 1
    return cuenta


def sin_cotizacion(vigilancia):
    """{símbolo: {"desde", "rondas"}} de los que llevan RONDAS_CONGELADO rondas o más con el
    mercado abierto y sin cotización nueva."""
    return {s: {"desde": e.get("desde"), "rondas": int(e.get("rondas", 0))}
            for s, e in sorted((vigilancia or {}).items())
            if int(e.get("rondas", 0)) >= RONDAS_CONGELADO}


def calcular_medias(dias, hoy, inicio, generado, cierres_=None, vigilancia=None):
    """medias.json a partir de {fecha: {símbolo: acumulado}} de los últimos DIAS_MEDIA días.
    cierres_: último spread de los símbolos con el mercado cerrado (ver cierres()).
    vigilancia: rondas sin cotización nueva (ver vigilar())."""
    desde_min = hoy - dt.timedelta(days=DIAS_MEDIA - 1)
    acum = {}
    for fecha in sorted(dias):
        f = dt.date.fromisoformat(fecha)
        if not desde_min <= f <= hoy:
            continue
        for s, e in dias[fecha].items():
            a = acum.get(s)
            if a and a["pip"] != e["pip"]:  # Pip/Tick Size distinto: solo cuentan los días nuevos
                a = None
            if not a:
                a = acum[s] = {"n": 0, "suma": Decimal(0), "pip": e["pip"], "desde": fecha,
                               "min": Decimal(e["min"]), "max": Decimal(e["max"])}
            a["n"] += e["n"]
            a["suma"] += Decimal(e["suma"])
            a["hasta"] = fecha
            a["min"] = min(a["min"], Decimal(e["min"]))
            a["max"] = max(a["max"], Decimal(e["max"]))
    simbolos = {}
    for s, a in sorted(acum.items()):
        if not a["n"]:
            continue
        media = (a["suma"] / a["n"]).quantize(Decimal("0.000001"))
        simbolos[s] = {"spread": format(media.normalize(), "f"), "pip": a["pip"],
                       "muestras": a["n"], "desde": a["desde"], "hasta": a["hasta"],
                       "min": tabla.redondear_spread(a["min"]),
                       "max": tabla.redondear_spread(a["max"])}
    return {"fuente": tabla.FUENTE_MUESTREO, "broker": "Darwinex", "unidad": "pips",
            "comision": "excluida", "franja": "24 horas", "periodo_dias": DIAS_MEDIA,
            "intervalo_min": tabla.INTERVALO_MUESTREO, "inicio": inicio,
            "generado_utc": generado.strftime("%Y-%m-%d %H:%M"),
            "metodo": ("media de ask − bid del feed de precios de Darwinex (widgets.fxbluelabs.com), "
                       "en pips del Pip/Tick Size de la tabla, una muestra cada 15 min con el mercado "
                       "abierto según el horario de Darwinex y solo si la cotización cambió"),
            "simbolos": simbolos,
            "cierres": dict(sorted((cierres_ or {}).items())),
            "cierres_metodo": ("con el mercado cerrado: ask − bid de la última cotización de Darwinex "
                               "antes del cierre, en pips; vale hasta la reapertura (reabre_utc)"),
            "sin_cotizacion": sin_cotizacion(vigilancia),
            "sin_cotizacion_metodo": (f"símbolos con el mercado abierto cuya cotización no cambia "
                                      f"desde hace {RONDAS_CONGELADO} rondas o más ({RONDAS_CONGELADO * tabla.INTERVALO_MUESTREO} "
                                      "min): no se añaden muestras; «desde» = último cambio visto")}


def ejecutar(carpeta, fuentes, ahora=None):
    """Una ronda de muestreo sobre la carpeta de datos. Devuelve el recuento."""
    ahora = ahora or dt.datetime.now(dt.timezone.utc)
    carpeta = Path(carpeta)
    dx, _ = fuentes.darwinex()
    tickers = [t for t, *_ in instrumentos(dx)]
    precios = {}
    for i in range(0, len(tickers), POR_PETICION):
        precios.update(fuentes.precios_varios(tickers[i:i + POR_PETICION]))
    ultimas = cargar(carpeta / "ultimas.json", {})
    vigilancia = cargar(carpeta / "vigilancia.json", {})
    hoy = ahora.date()
    ruta_dia = carpeta / "dias" / f"{hoy.isoformat()}.json"
    dia = cargar(ruta_dia, {})
    cuenta = muestrear(dx, precios, ultimas, dia, ahora, vigilancia)
    cerrados = cierres(dx, precios, ultimas, ahora)
    guardar(ruta_dia, dia)
    guardar(carpeta / "ultimas.json", ultimas)
    guardar(carpeta / "vigilancia.json", vigilancia)
    dias = {}
    for p in sorted((carpeta / "dias").glob("*.json")):
        try:
            f = dt.date.fromisoformat(p.stem)
        except ValueError:
            continue
        if (hoy - f).days >= DIAS_GUARDADOS:
            p.unlink()
            continue
        dias[p.stem] = cargar(p, {})
    inicio = cargar(carpeta / "medias.json", {}).get("inicio") or hoy.isoformat()
    medias = calcular_medias(dias, hoy, inicio, ahora, cerrados, vigilancia)
    guardar(carpeta / "medias.json", medias)
    cuenta["sin_cotizacion"] = len(medias["sin_cotizacion"])
    return cuenta
