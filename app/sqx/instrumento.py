"""Prepara la tabla de un símbolo con datos consultados en vivo.

Hace lo que en la skill hacía Claude siguiendo SKILL.md y reference/tabla-reglas.md:
  1. identificar el ticker de Darwinex (y las equivalencias de Dukascopy comprobadas),
  2. leer contrato, tick, swaps, comisión y triple swap de los datos de Darwinex,
  3. poner en Default Spread el spread medio de 30 días y 24 horas del muestreo automático de
     Darwinex (medias.json, sin intervención del usuario) y leer aparte el spread instantáneo,
     solo como información,
  4. convertir a USD con el tipo del BCE cuando hace falta,
  5. registrar cada valor con su fuente estructurada (esquema 3 de la skill).
El resultado se valida con tabla.validar() de la skill: si hay errores, no se entrega.
Lo que no tiene evidencia queda «PENDIENTE DE VERIFICAR», nunca un valor supuesto.
"""
import datetime as dt
import difflib
import re
from decimal import ROUND_HALF_UP, Decimal

from . import tabla
from .fuentes import (URL_BCE, URL_COSTES, URL_DARWINEX, FuenteError, ahora_utc,
                      fecha_actualizacion)

PEND = tabla.PEND

CLASES = {
    "forex": {"tipo": "Forex", "nombre": "forex",
              "pagina": "https://www.darwinex.com/forex-cfds/forex"},
    "indices": {"tipo": "Index", "nombre": "índices",
                "pagina": "https://www.darwinex.com/forex-cfds/indices"},
    "commodities": {"tipo": "Forex / CFD", "nombre": "materias primas y metales",
                    "pagina": "https://www.darwinex.com/forex-cfds/commodities"},
    "crypto": {"tipo": "Crypto / CFD", "nombre": "cripto",
               "pagina": "https://www.darwinex.com/forex-cfds/crypto"},
}
FUERA_DE_ALCANCE = {"stocks": "una acción de EE. UU.", "etf": "un ETF", "futs": "un futuro"}
# Equivalencias Dukascopy → Darwinex ya comprobadas (reference/tabla-reglas.md)
DUKASCOPY = {"USATECHIDXUSD": "NDX", "USA30IDXUSD": "WS30", "USA500IDXUSD": "SP500"}

# Código «tripleSwapDay» del JSON de Darwinex: 1 = domingo … 7 = sábado. Contrastado el 2026-11-26
# con las notas que publica Darwinex en sus tablas (forex 4 → miércoles, USDCAD 5 → jueves,
# índices 6 → viernes, metales 4 → miércoles).
DIAS = {1: "SUNDAY", 2: "MONDAY", 3: "TUESDAY", 4: "WEDNESDAY", 5: "THURSDAY", 6: "FRIDAY",
        7: "SATURDAY"}
# Darwinex actualiza su JSON varias veces al día en días laborables; 4 días cubren un fin de
# semana largo. Más antiguo: los swaps y la comisión pueden no ser los de hoy.
DARWINEX_ANTIGUO = dt.timedelta(days=4)
FECHA_NOTAS = "2026-11-26"
NOTAS_TRIPLE = {
    "forex": ("WEDNESDAY", "Swaps are charged daily at 17:00 NY City time. Wednesday swaps are "
                           "charged in triple size."),
    "USDCAD": ("THURSDAY", "USDCAD swaps are charged daily at 17:00 NY City time. Thursday swaps "
                           "are charged in triple size."),
    "indices": ("FRIDAY", "Swaps are charged daily on market close (in triple size on Fridays)."),
    "commodities": ("WEDNESDAY", "Swaps are charged daily at 17:00 NY City time (in triple size "
                                 "on Wednesdays)."),
}
NOTA_PROPIA = {"XTIUSD", "XNGUSD"}
URL_NOTA_PROPIA = "https://help.darwinex.com/swaps-xtiusd-xngusd"
# Leída el 2026-12-01: «XTIUSD and XNGUSD swap rates are not 3 times greater on Wednesdays […]
# swap rates for these assets are reflected on Wednesdays as 1/3 of a normal weekday's amount in
# the table of assets and spreads. The MT4 / MT5 terminal then automatically multiplies the rate
# 3 times». Es decir: sin triple real, y el swap de la tabla del miércoles es 1/3 del normal.
FECHA_NOTA_PROPIA = "2026-12-01"
TEXTO_NOTA_PROPIA = ("swap similar todos los días laborables, sin triple: el miércoles la tabla de "
                     "Darwinex lo muestra a 1/3 y MT5 lo multiplica por 3")

REF_REGLAS = "reference/tabla-reglas.md"
REF_VERIF = "reference/verificacion-fuentes.md"
# Definición de Point value (administrador de SQ), verificada el 2026-10-27 en REF_VERIF
URL_SQ_PV = ("https://strategyquant.com/forum/topic/"
             "deep-explanation-of-instrument-specifications-pip-tick-size-step-value-etc/")
FECHA_SQ_PV = "2026-10-27"

# Hora del servidor MT5 de Darwinex (DX-TIME en reference/campos-instrumento.md y horarios.md):
# las 17:00 de Nueva York son siempre las 00:00 del servidor.
URL_HORA_MT = "https://help.darwinex.com/metatrader-time"
URL_REPO = "https://github.com/Strato-Kikal/instrumentos-darwinex-para-strategyquant-x/blob/main/"

# Nombres de las casillas tal como aparecen en StrategyQuant X (la skill mantiene los suyos).
ETIQUETAS = {k: cab for k, cab, _, _ in tabla.T1 + tabla.T2}
ETIQUETAS.update({"pip_tick": "Pip/Tick Size", "no_pip_tick": "Pip/Tick Step",
                  "spread": "Default Spread", "spread_instantaneo": "Spread instantáneo (informativo)",
                  "comision": "Comisión a poner en SQ", "rollover": "Rollover (SQX)",
                  "tipo_swap": "Tipo de swap", "cobro_swap": "Cobro del swap (Darwinex)"})
EXTRAS = ["tipo_swap", "cobro_swap"]
ORIGENES = {"dato": "Dato del bróker", "observado": "Lectura instantánea (informativa)",
            "promedio": "Spread medio · 30 días", "cierre": "Último spread · mercado cerrado",
            "calculo": "Cálculo",
            "regla": "Regla de formato", "pendiente": "Pendiente de verificar",
            "ajuste": "Ajuste personal"}


class ErrorEntrada(Exception):
    """El texto escrito no es un símbolo válido."""


class SimboloNoEncontrado(Exception):
    def __init__(self, simbolo, sugerencias):
        self.simbolo, self.sugerencias = simbolo, sugerencias
        texto = (f"«{simbolo}» no aparece en las tablas de Darwinex (forex, índices, materias "
                 "primas y cripto).")
        if sugerencias:
            texto += " ¿Quizá " + ", ".join(sugerencias) + "?"
        super().__init__(texto)


class FueraDeAlcance(Exception):
    """El símbolo existe en Darwinex, pero no es de las clases que cubre la skill."""


class ErrorInterno(Exception):
    """La tabla preparada no pasa la validación de la skill (no debería ocurrir)."""


# ---------------------------------------------------------------- utilidades

def normalizar(texto):
    s = re.sub(r"[\s/]", "", str(texto or "")).upper()
    if not s:
        raise ErrorEntrada("Escribe un símbolo, por ejemplo EURUSD.")
    if not re.match(r"^[A-Z0-9._-]{1,40}$", s) or ".." in s:
        raise ErrorEntrada(f"«{str(texto).strip()[:40]}» no es un símbolo válido: usa letras y "
                           "números, por ejemplo EURUSD, NDX o XAUUSD.")
    return s


def txt(n):
    """Decimal → texto con punto decimal y sin notación científica."""
    if n == 0:
        return "0"
    return format(n.normalize(), "f")


def cent(n):
    return format(n.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f")


def importe(n):
    """Importe con 2 decimales, o los que tenga si son más (no se pierde precisión)."""
    return txt(n) if -n.normalize().as_tuple().exponent > 2 else cent(n)


def num(r, k):
    v = r.get(k)
    return v if isinstance(v, Decimal) else None


def hora_nueva_york(utc):
    """Hora de Nueva York con el horario de verano de EE. UU. (desde 2007)."""
    a = utc.year

    def domingo(mes, n):
        d = dt.date(a, mes, 1)
        d += dt.timedelta(days=(6 - d.weekday()) % 7)
        return d + dt.timedelta(weeks=n - 1)

    inicio = dt.datetime.combine(domingo(3, 2), dt.time(7), dt.timezone.utc)   # 2:00 EST
    fin = dt.datetime.combine(domingo(11, 1), dt.time(6), dt.timezone.utc)     # 2:00 EDT
    return utc + dt.timedelta(hours=-4 if inicio <= utc < fin else -5)


def fin_de_semana(utc):
    """True entre el viernes 16:55 y el domingo 17:05 de Nueva York (horario de Darwinex)."""
    ny = hora_nueva_york(utc)
    dia, hm = ny.weekday(), (ny.hour, ny.minute)
    return dia == 5 or (dia == 4 and hm >= (16, 55)) or (dia == 6 and hm < (17, 5))


def buscar(dx, simbolo):
    """(clase, registro de Darwinex, ticker buscado)."""
    objetivo = DUKASCOPY.get(simbolo, simbolo)

    def coincide(r):
        return isinstance(r, dict) and objetivo in (str(r.get("asset", "")).upper(),
                                                    str(r.get("assetContract", "")).upper())
    for clase in CLASES:
        for r in dx.get(clase) or []:
            if coincide(r):
                return clase, r, objetivo
    for clase, que in FUERA_DE_ALCANCE.items():
        if any(coincide(r) for r in dx.get(clase) or []):
            raise FueraDeAlcance(f"«{simbolo}» es {que} en Darwinex. Esta versión solo prepara "
                                 "forex, índices, materias primas y cripto, como la skill.")
    todos = sorted({str(r.get("asset")) for c in CLASES for r in dx.get(c) or []
                    if isinstance(r, dict) and r.get("asset")})
    raise SimboloNoEncontrado(simbolo, difflib.get_close_matches(objetivo, todos, n=4, cutoff=0.6))


def pip_regla(clase, r):
    """Pip/Tick Size de la skill para un registro de Darwinex (Decimal) o None si falta el tick.
    Forex 0.0001 (0.01 si cotiza en JPY); índices y cripto 1; metales y materias primas, el tick
    real. La usan la tabla y el muestreo del spread medio, para medir en las mismas unidades."""
    if clase == "forex":
        return Decimal("0.01") if str(r.get("currency") or "").upper() == "JPY" else Decimal("0.0001")
    if clase in ("indices", "crypto"):
        return Decimal(1)
    tick = num(r, "tickSize")
    if tick is None and r.get("tickSize") not in (None, ""):
        try:
            tick = Decimal(str(r["tickSize"]))
        except ArithmeticError:
            tick = None
    return tick if tick is not None and tick > 0 else None


# ---------------------------------------------------------------- preparación de la tabla

class Preparacion:
    def __init__(self, simbolo, fuentes, perfil, ahora=None):
        self.simbolo, self.fuentes, self.perfil = simbolo, fuentes, perfil
        self.ahora = ahora or ahora_utc()
        self.inst = None  # (valor, fuente) del spread instantáneo, si se pudo leer
        self.cotizacion = None  # (bid, ask, url) del feed de precios, si se pudo leer
        self.d, self.fu, self.notas, self.avisos, self.consultas = {}, {}, [], [], []
        # Casillas que no forman parte del JSON de la skill (esquema 2), con la misma forma de fuente
        self.x, self.fx = {}, {}
        self._bce = None

    # -- registro de fuentes consultadas (para la pantalla y el PDF)
    def consulta(self, nombre, url, hora, estado, detalle=""):
        self.consultas.append({"fuente": nombre, "url": url, "estado": estado, "detalle": detalle,
                               "hora_utc": hora.strftime("%Y-%m-%d %H:%M") if hora else None})

    def pend(self, campo, motivo):
        self.d[campo] = PEND
        self.fu[campo] = {"tipo": "pendiente", "motivo": motivo}

    def dato(self, nota):
        return {"tipo": "dato", "url": URL_DARWINEX, "fecha": self.f_dx,
                "nota": f"{nota} (datos de la tabla {self.pagina})"}

    def ent(self, nombre, valor, **extra):
        e = {"nombre": nombre, "valor": valor, "url": URL_DARWINEX, "fecha": self.f_dx}
        e.update(extra)
        return e

    # -- tipos de cambio del BCE, solo si hacen falta
    def usd_por(self, divisa):
        """(USD por 1 unidad de divisa, entradas, texto de la fórmula) o (None, motivo, None)."""
        if divisa == "USD":
            return Decimal(1), [], ""
        if self._bce is None:
            try:
                fecha, tipos, hora = self.fuentes.bce()
                self._bce = (fecha, tipos)
                self.consulta("BCE (tipos de referencia)", URL_BCE, hora, "correcto",
                              f"tipos del {fecha}")
            except FuenteError as e:
                self._bce = False
                self.consulta("BCE (tipos de referencia)", URL_BCE, None, "fallo", e.motivo)
                self.avisos.append(f"No se pudo consultar el BCE ({e.motivo}): los valores que "
                                   "necesitan conversión a USD quedan PENDIENTE DE VERIFICAR.")
        if not self._bce:
            return None, "no se pudo consultar el tipo de cambio del BCE", None
        fecha, tipos = self._bce
        if divisa not in tipos:
            return None, f"el BCE no publica el tipo de {divisa}", None
        e_usd = {"nombre": "tipo_cambio EURUSD", "valor": txt(tipos["USD"]), "url": URL_BCE,
                 "fecha": fecha}
        if divisa == "EUR":
            return tipos["USD"], [e_usd], "EURUSD"
        e_div = {"nombre": f"tipo_cambio EUR{divisa}", "valor": txt(tipos[divisa]), "url": URL_BCE,
                 "fecha": fecha}
        return tipos["USD"] / tipos[divisa], [e_usd, e_div], f"(EURUSD ÷ EUR{divisa})"

    # -- paso principal
    def preparar(self):
        dx, hora_dx = self.fuentes.darwinex()  # sin Darwinex no hay tabla: FuenteError sube
        act = fecha_actualizacion(dx)
        antiguo = act is not None and hora_dx - act > DARWINEX_ANTIGUO
        self.consulta("Darwinex (condiciones de trading)", URL_DARWINEX, hora_dx,
                      "desactualizado" if antiguo else "correcto",
                      f"datos actualizados por Darwinex el {act:%Y-%m-%d %H:%M} UTC" if act
                      else "Darwinex no indica cuándo actualizó los datos")
        if antiguo:
            dias = (hora_dx - act).days
            self.avisos.append(
                f"Darwinex no actualiza sus condiciones de trading desde el {act:%Y-%m-%d %H:%M} UTC "
                f"(hace {dias} días): swaps, comisión y contrato pueden no ser los de hoy. "
                "Compruébalos en MT5 → Observación del mercado → Especificación antes de usarlos.")
        elif act is None:
            self.avisos.append("Darwinex no indica cuándo actualizó sus condiciones de trading: "
                               "comprueba swaps y comisión en MT5 → Especificación antes de usarlos.")
        self.clase, self.r, self.ticker = buscar(dx, self.simbolo)
        self.hora_dx, self.f_dx = hora_dx, hora_dx.date().isoformat()
        self.act = act
        self.pagina = CLASES[self.clase]["pagina"]
        self.divisa = str(self.r.get("currency") or "").upper() or None

        self.campo_nombre_tipo()
        self.campo_pip()
        self.leer_spread_instantaneo()  # la cotización también sirve para contrastar el tick real
        self.campo_tick()
        self.campo_point_value()
        self.campo_spread()
        self.campo_comision()
        self.campos_swap()
        self.campo_triple()
        self.campo_tipo_swap()
        self.campo_cobro()

        if self.ticker != self.simbolo:
            self.notas.append(f"{self.simbolo} (Dukascopy) es el mismo mercado que {self.ticker} "
                              "en Darwinex (equivalencia comprobada en reference/tabla-reglas.md).")
        if act:
            self.notas.append(f"Darwinex indica que sus datos se actualizaron el {act:%Y-%m-%d %H:%M} UTC.")
        if self.r.get("spreadAverage") not in (None, ""):
            self.notas.append(f"Darwinex publica además un promedio de spread ({self.r['spreadAverage']}) "
                              "sin indicar su periodo ni su unidad: no se usa en Default Spread.")
        self.notas.append("Swaps y tipos de cambio son lecturas del momento: vuelve a consultarlos "
                          "antes de usarlos.")

        fechas = [self.f_dx] + [f["fecha"] for f in self.fu.values() if f.get("fecha")]
        consulta = max(fechas)
        tabla_d = {"esquema": tabla.ESQUEMA, "simbolo": self.simbolo, "consulta": consulta,
                   "creada": consulta}
        tabla_d.update({k: self.d[k] for k in tabla.CAMPOS})
        tabla_d["fuentes"] = {k: self.fu[k] for k in tabla.CAMPOS}
        if self.inst:
            tabla_d["spread_instantaneo"], tabla_d["fuentes"]["spread_instantaneo"] = self.inst
        tabla_d["notas"] = self.notas
        r = tabla.validar(tabla_d, self.perfil)
        if r.errores:
            raise ErrorInterno("; ".join(r.errores))
        return tabla_d, r

    # ---------------------------------------------------------- campos
    def campo_nombre_tipo(self):
        sufijo = self.perfil.d.get("sufijo_nombre", "")
        self.d["nombre"] = f"{self.ticker}{sufijo}"
        self.fu["nombre"] = self.dato(f"ticker {self.ticker} + sufijo del perfil ({sufijo})")
        tipo = CLASES[self.clase]["tipo"]
        self.d["tipo"] = tipo
        self.fu["tipo"] = {"tipo": "regla", "regla": f"{CLASES[self.clase]['nombre']} = {tipo}",
                           "referencia": f"{REF_REGLAS} (Tabla 1: Tipo)"}

    def campo_pip(self):
        if self.clase == "forex":
            jpy = self.divisa == "JPY"
            self.d["pip_tick"] = "0.01" if jpy else "0.0001"
            self.fu["pip_tick"] = {"tipo": "regla", "regla": "forex 0.0001 (0.01 si cotiza en JPY)",
                                   "referencia": f"{REF_REGLAS}; https://strategyquant.com/doc/"
                                                 "import-history-data-metatrader-4/"}
        elif self.clase in ("indices", "crypto"):
            self.d["pip_tick"] = "1"
            self.fu["pip_tick"] = {"tipo": "regla",
                                   "regla": "índices: 1" if self.clase == "indices" else "cripto: 1",
                                   "referencia": f"{REF_REGLAS} (convenciones de la skill)"}
            if self.clase == "crypto":
                self.avisos.append("La convención Pip/Tick Size = 1 de cripto se definió con BTCUSD; "
                                   "con precios bajos, revisa si te conviene otro Pip/Tick Size.")
        else:
            tick = num(self.r, "tickSize")
            if tick is None or tick <= 0:
                self.pend("pip_tick", "Darwinex no da el tick de este instrumento (tickSize)")
            else:
                self.d["pip_tick"] = txt(tick)
                self.fu["pip_tick"] = self.dato(f"tickSize = {txt(tick)}; convención: en metales y "
                                                "materias primas Pip/Tick Size = tick real")

    def campo_tick(self):
        pip = self.pip()
        tick_dx = num(self.r, "tickSize")
        if self.clase == "forex":
            if pip is None:
                return self.pend("no_pip_tick", "falta Pip/Tick Size")
            calc = pip / 10
            if tick_dx is None:
                return self.pend("no_pip_tick", "Darwinex no da el tick (tickSize) para confirmarlo")
            if calc != tick_dx:
                return self.pend("no_pip_tick", f"discrepancia: Pip/Tick Size ÷ 10 = {txt(calc)}, pero "
                                                f"Darwinex da tickSize = {txt(tick_dx)}")
            self.d["no_pip_tick"] = txt(calc)
            self.fu["no_pip_tick"] = {
                "tipo": "calculo",
                "formula": "Pip/Tick Size ÷ 10 (Darwinex cotiza el forex con 5 decimales, 3 en JPY)",
                "entradas": [{"nombre": "pip_tick", "valor": self.d["pip_tick"], "campo": "pip_tick"},
                             self.ent("tickSize de Darwinex (comprobación)", txt(tick_dx))]}
            return
        tv, ct = num(self.r, "tickValue"), num(self.r, "contractSize")
        if tv is None or ct is None or ct <= 0 or tv <= 0:
            return self.pend("no_pip_tick", "Darwinex no da el tick value o el contrato")
        calc = tv / ct
        if tick_dx is not None and calc != tick_dx:
            if self.tick_en_cotizacion(tick_dx):
                bid, ask, url = self.cotizacion
                self.d["no_pip_tick"] = txt(tick_dx)
                self.fu["no_pip_tick"] = {
                    "tipo": "calculo",
                    "formula": ("tick real (Pip/Tick Step) = tickSize de Darwinex, confirmado con la "
                                "cotización del feed (bid y ask son múltiplos de tickSize y no de "
                                "10 × tickSize); tickValue ÷ contrato no cuadra y se descarta"),
                    "entradas": [self.ent("tickSize", txt(tick_dx)),
                                 {"nombre": "cotización (bid / ask)", "valor": f"{txt(bid)} / {txt(ask)}",
                                  "url": url, "fecha": self.ahora.date().isoformat()},
                                 self.ent("tickValue de Darwinex (descartado)", txt(tv),
                                          nota=f"{txt(tv)} ÷ contrato {txt(ct)} = {txt(calc)}, que "
                                               "no es el paso de la cotización")]}
                self.avisos.append(f"{self.ticker}: los datos de Darwinex no cuadran (tickValue "
                                   f"{txt(tv)} ÷ contrato {txt(ct)} = {txt(calc)}, tickSize "
                                   f"{txt(tick_dx)}). Pip/Tick Step = {txt(tick_dx)}, el tickSize, "
                                   "porque la cotización del feed va en pasos de "
                                   f"{txt(tick_dx)}. Confírmalo en MT5 → Especificación.")
                return
            return self.pend("no_pip_tick", f"discrepancia en los datos de Darwinex: tick value "
                                            f"{txt(tv)} ÷ contrato {txt(ct)} = {txt(calc)}, pero "
                                            f"tickSize = {txt(tick_dx)}, y la cotización del feed no "
                                            "permite decidirlo. Compruébalo en MT5 → Especificación "
                                            "(Tamaño del tick)")
        self.d["no_pip_tick"] = txt(calc)
        entradas = [self.ent("tick_value", txt(tv), unidad=self.divisa or ""),
                    self.ent("contrato", txt(ct))]
        if tick_dx is not None:
            entradas.append(self.ent("tickSize de Darwinex (comprobación)", txt(tick_dx)))
        self.fu["no_pip_tick"] = {"tipo": "calculo", "formula": "tick real (Pip/Tick Step) = tick_value ÷ contrato",
                                  "entradas": entradas}

    def tick_en_cotizacion(self, tick):
        """True si bid y ask del feed son múltiplos de «tick» y alguno no lo es de 10 × tick: la
        cotización se mueve en pasos de «tick» (no más gruesos)."""
        if not self.cotizacion or tick is None or tick <= 0:
            return False
        bid, ask, _ = self.cotizacion
        if any(x % tick != 0 for x in (bid, ask)):
            return False
        return any(x % (tick * 10) != 0 for x in (bid, ask))

    def campo_point_value(self):
        ct = num(self.r, "contractSize")
        if ct is None or ct <= 0:
            return self.pend("point_value", "Darwinex no da el tamaño del contrato")
        if not self.divisa:
            return self.pend("point_value", "Darwinex no indica la divisa de cotización")
        definicion = {"nombre": "definición de Point value",
                      "valor": "valor en USD de un movimiento de 1.0 con 1 lote",
                      "url": URL_SQ_PV, "fecha": FECHA_SQ_PV}
        if self.divisa == "USD":
            self.d["point_value"] = txt(ct)
            self.fu["point_value"] = {"tipo": "calculo",
                                      "formula": "contrato × 1.0 de precio (cotizado en USD, sin conversión)",
                                      "entradas": [self.ent("contrato", txt(ct)), definicion]}
            return
        f, entradas, formula = self.usd_por(self.divisa)
        if f is None:
            return self.pend("point_value", f"cotiza en {self.divisa} y {entradas}")
        self.d["point_value"] = f"{cent(ct * f)} aprox."
        self.fu["point_value"] = {
            "tipo": "calculo",
            "formula": f"contrato × 1.0 {self.divisa} × {formula} (BCE)",
            "entradas": [self.ent("contrato", txt(ct), unidad=f"cotizado en {self.divisa}")] + entradas
                        + [definicion]}

    def pip(self):
        v = self.d.get("pip_tick")
        return None if v in (None, PEND) else Decimal(v)

    def campo_spread(self):
        """Default Spread = spread medio de 30 días y 24 horas de Darwinex, sin comisiones, del
        muestreo automático (medias.json). No hace falta escribir nada. Si aún no hay bastantes
        muestras o no se puede descargar, queda pendiente y se rellena solo más adelante. El
        spread instantáneo se lee aparte (leer_spread_instantaneo), solo como información."""
        nombre = "Spread medio automático (muestreo de Darwinex)"
        url = tabla.URL_DATOS_SPREAD
        try:
            medias, hora = self.fuentes.medias()
        except FuenteError as e:
            self.consulta(nombre, url, None, "fallo", e.motivo)
            self.avisos.append(f"No se pudo descargar el spread medio automático ({e.motivo}): "
                               "Default Spread queda pendiente. Vuelve a intentarlo en un rato.")
            return self.pend("spread", f"no se pudo descargar el spread medio automático ({e.motivo})")
        est = tabla.estado_muestreo(medias, self.ahora)
        if est["detenido"]:
            self.avisos.append(f"Muestreo automático: {est['avisos'][0]}.")
        hielo = tabla.congelado(self.ticker, medias)
        if hielo:
            self.avisos.append(f"{tabla.texto_congelado(self.ticker, hielo)}.")
            if self.inst:
                self.avisos.append("El spread instantáneo sale de esa cotización congelada: no se "
                                   "muestra.")
                self.inst = None
            # Tampoco vale como precio de referencia de la comprobación de la comisión en %
            self.cotizacion = None
        valor, f = tabla.spread_desde_medias(self.ticker, medias, self.pip(), self.ahora)
        if hielo and tabla.es_pendiente(valor):
            # Texto propio de la app (la skill no remite a MT5)
            f["motivo"] = f["motivo"].replace(tabla.FIN_CONGELADO, "Si persiste, mide el spread "
                                              "medio en MT5 conectado a Darwinex")
        if tabla.es_pendiente(valor) and not hielo:
            valor, f = self.spread_cierre_local() or (valor, f)
        self.d["spread"], self.fu["spread"] = valor, f
        if tabla.es_pendiente(valor):
            self.consulta(nombre, url, hora, "sin datos", f["motivo"])
            return
        if tabla.es_cierre(f):
            # El aviso de valor provisional lo añade tabla.validar()
            self.consulta(nombre, url, hora, "correcto",
                          f"mercado cerrado: último spread {f['lectura']} pips · {tabla.periodo_spread(f)}")
            return
        self.consulta(nombre, url, hora, "correcto",
                      f"{f['lectura']} pips de media · {tabla.periodo_spread(f)}")
        # El aviso de media provisional (menos de 30 días) lo añade tabla.validar()

    def spread_cierre_local(self):
        """Si el muestreo aún no publicó el cierre de este símbolo, el último spread antes del
        cierre a partir de la cotización que da ahora el feed (con el mercado cerrado, la última)."""
        from . import muestreo  # importación tardía: muestreo importa este módulo
        pip = self.pip()
        if not self.cotizacion or pip is None:
            return None
        bid, ask, url = self.cotizacion
        e = muestreo.entrada_cierre(self.r, bid, ask, pip, self.ahora)
        return tabla.spread_desde_cierre(self.ticker, e, pip, self.ahora, url) if e else None

    def leer_spread_instantaneo(self):
        """Spread instantáneo del feed de precios de Darwinex: solo informativo."""
        nombre = "Feed de precios (spread instantáneo)"
        pip = self.pip()
        try:
            precio, hora, url = self.fuentes.precios(self.ticker)
        except FuenteError as e:
            self.consulta(nombre, "https://widgets.fxbluelabs.com", None, "fallo", e.motivo)
            self.avisos.append(f"No se pudo leer el spread instantáneo ({e.motivo}). Es solo "
                               "informativo: no cambia Default Spread.")
            return
        if precio is None:
            self.consulta(nombre, url, hora, "sin datos", f"sin cotización para {self.ticker}")
            return
        bid, ask = precio
        self.cotizacion = (bid, ask, url)
        lectura = ask - bid
        self.consulta(nombre, url, hora, "correcto", f"bid {txt(bid)} · ask {txt(ask)}")
        if lectura < 0:
            self.avisos.append(f"Spread instantáneo incoherente (ask {txt(ask)} < bid {txt(bid)}): "
                               "no se muestra.")
            return
        if pip is None:
            return
        pips = lectura / pip
        valor = txt(pips) if pips == pips.quantize(Decimal("0.01")) else cent(pips)
        self.inst = (valor, {"tipo": "observado", "url": url, "fecha": hora.date().isoformat(),
                             "hora_utc": hora.strftime("%H:%M"), "unidad": "precio",
                             "lectura": txt(lectura),
                             "nota": f"ask {txt(ask)} − bid {txt(bid)}; feed de precios que usa la "
                                     "web de Darwinex; solo informativo, no va en Default Spread"})
        if fin_de_semana(hora):
            self.avisos.append("Mercado cerrado por el fin de semana: el spread instantáneo puede ser "
                               "la última cotización del viernes y no ser representativo.")

    def campo_comision(self):
        porcentaje = self.clase in ("commodities", "crypto")
        self.d["modelo_comision"] = "Comisión en porcentaje" if porcentaje else "En función del tamaño"
        self.fu["modelo_comision"] = self.dato(
            "Darwinex muestra la comisión como % del valor de la orden → Comisión en porcentaje"
            if porcentaje else
            "Darwinex muestra la comisión como importe fijo por contrato y orden → En función del tamaño")
        c = num(self.r, "commission")
        if c is None or c < 0:
            return self.pend("comision", "Darwinex no da la comisión de este instrumento")
        try:
            fragmento, hora = self.fuentes.costes()
        except FuenteError as e:
            self.consulta("Ayuda de Darwinex (costes)", URL_COSTES, None, "fallo", e.motivo)
            self.avisos.append(f"No se pudo consultar la ayuda de costes de Darwinex ({e.motivo}): "
                               "la comisión queda PENDIENTE DE VERIFICAR. Vuelve a intentarlo en un rato.")
            return self.pend("comision", "no se pudo confirmar hoy que Darwinex publica la comisión "
                                         f"por orden ({e.motivo})")
        self.consulta("Ayuda de Darwinex (costes)", URL_COSTES, hora,
                      "correcto" if fragmento else "sin confirmar",
                      f"«{fragmento}»" if fragmento else "no aparece el texto «displayed per order … 2 orders»")
        if not fragmento:
            return self.pend("comision", "la página de costes de Darwinex ya no dice que la comisión "
                                         "se publica por orden: revisa la regla de ida y vuelta")
        ordenes = {"nombre": "órdenes por operación", "valor": "2", "url": URL_COSTES,
                   "fecha": hora.date().isoformat(), "nota": f"«{fragmento}»"}
        f2 = tabla.FACTOR_IDA_VUELTA
        if porcentaje:
            cpo, extra = c, []
            if self.clase == "crypto":
                # La web de Darwinex muestra la comisión de cripto como commission ÷ 100 (en %)
                cpo = c / 100
                extra = [self.ent("commission en los datos de Darwinex", txt(c),
                                  nota="la web lo muestra ÷ 100 como % del valor de la orden")]
            self.d["comision"] = txt(cpo * f2)
            self.fu["comision"] = {"tipo": "calculo", "formula": "comision_por_orden (%) × 2 (ida y vuelta)",
                                   "entradas": [self.ent("comision_por_orden", txt(cpo),
                                                         unidad="% del valor de la orden")]
                                               + extra + [ordenes]}
            return
        # Importe fijo: forex en la divisa base; índices en la divisa de cotización (así lo
        # muestra la web de Darwinex).
        divisa = self.ticker[:3] if self.clase == "forex" else self.divisa
        if not divisa:
            return self.pend("comision", "Darwinex no indica la divisa de la comisión")
        f, entradas, formula = self.usd_por(divisa)
        if f is None:
            return self.pend("comision", f"la comisión está en {divisa} y {entradas}")
        cpo_e = self.ent("comision_por_orden", txt(c), unidad=f"{divisa} por lote")
        if divisa == "USD":
            self.d["comision"] = cent(c * f2)
            formula_txt = "comision_por_orden × 2 (ida y vuelta)"
        else:
            self.d["comision"] = f"{cent(c * f2 * f)} aprox."
            formula_txt = f"comision_por_orden × 2 (ida y vuelta) × {formula} (BCE)"
        self.fu["comision"] = {"tipo": "calculo", "formula": formula_txt,
                               "entradas": [cpo_e, ordenes] + entradas}

    def dia_tabla_miercoles(self):
        """True si los datos de Darwinex son del miércoles de trading (del martes 17:00 al jueves
        00:00 de Nueva York): para XTIUSD y XNGUSD el swap de la tabla vale 1/3 del normal."""
        momento = self.act or self.hora_dx
        ny = hora_nueva_york(momento)
        dia_trading = (ny + dt.timedelta(hours=7)).weekday()  # el día de trading empieza a las 17:00
        return dia_trading == 2 or ny.weekday() == 2

    def campos_swap(self):
        for campo, k in (("swap_largo", "swapLong"), ("swap_corto", "swapShort")):
            v = num(self.r, k)
            if self.ticker in NOTA_PROPIA and self.dia_tabla_miercoles():
                momento = (self.act or self.hora_dx).strftime("%Y-%m-%d %H:%M")
                self.pend(campo, f"{self.ticker}: los datos de Darwinex son del miércoles ({momento} "
                                 f"UTC) y ese día su tabla muestra el swap a 1/3 del normal "
                                 f"({k} = {txt(v) if v is not None else '—'}; {URL_NOTA_PROPIA}). "
                                 "Vuelve a preparar la tabla otro día laborable")
                continue
            if self.clase == "crypto":
                self.pend(campo, "Darwinex no explica en su tabla la unidad del swap de cripto "
                                 f"({k} = {txt(v) if v is not None else '—'}); compruébalo en MT5 "
                                 "→ Especificación")
                continue
            if v is None:
                self.pend(campo, "Darwinex no da este swap")
                continue
            if not self.divisa:
                self.pend(campo, "Darwinex no indica la divisa del swap")
                continue
            if self.divisa == "USD":
                self.d[campo] = importe(v)
                self.fu[campo] = self.dato("USD por lote y día; lectura del día")
                continue
            f, entradas, formula = self.usd_por(self.divisa)
            if f is None:
                self.pend(campo, f"el swap está en {self.divisa} y {entradas}")
                continue
            self.d[campo] = f"{cent(v * f)} aprox."
            self.fu[campo] = {"tipo": "calculo",
                              "formula": f"swap por lote y día en {self.divisa} × {formula} (BCE)",
                              "entradas": [self.ent(k, txt(v), unidad=f"{self.divisa} por lote y día")]
                                          + entradas}

    def campo_triple(self):
        codigo = self.r.get("tripleSwapDay")
        cod = int(codigo) if isinstance(codigo, Decimal) and codigo == int(codigo) else None
        dia = DIAS.get(cod)
        if self.ticker in NOTA_PROPIA:
            return self.pend("triple_swap", (
                f"Darwinex no cobra triple swap en {self.ticker}: {TEXTO_NOTA_PROPIA} "
                f"({URL_NOTA_PROPIA}, leída el {FECHA_NOTA_PROPIA}). StrategyQuant X pide un día "
                "de triple y su documentación no dice cómo indicar «ninguno». Hay que comprobar en "
                "SQX qué opción no triplica: una operación que cruce el rollover del miércoles debe "
                "cargar 1 swap, no 3"))
        nota = NOTAS_TRIPLE.get(self.ticker) or NOTAS_TRIPLE.get(self.clase)
        if nota is None:
            return self.pend("triple_swap", "Darwinex no publica una nota de triple swap para "
                                            f"{CLASES[self.clase]['nombre']} (tripleSwapDay = "
                                            f"{codigo if codigo is not None else '—'})")
        if dia is None:
            return self.pend("triple_swap", "Darwinex no da el día de triple swap (tripleSwapDay)")
        if dia != nota[0]:
            return self.pend("triple_swap", f"discrepancia: tripleSwapDay = {cod} ({dia}), pero la "
                                            f"nota de Darwinex dice «{nota[1]}»")
        self.d["triple_swap"] = dia
        self.fu["triple_swap"] = self.dato(
            f"tripleSwapDay = {cod} (1 = domingo … 7 = sábado) → {dia}; coincide con la nota de "
            f"Darwinex «{nota[1]}» (leída el {FECHA_NOTAS})")


    def pend_extra(self, campo, motivo):
        self.x[campo] = PEND
        self.fx[campo] = {"tipo": "pendiente", "motivo": motivo}

    def campo_tipo_swap(self):
        """Tipo de swap de SQX. Darwinex publica el swap como importe por lote y día en la divisa
        de cotización; la app lo deja en USD (convertido con el BCE si hace falta)."""
        pend = [ETIQUETAS[k] for k in ("swap_largo", "swap_corto") if self.d.get(k) == PEND]
        if pend:
            return self.pend_extra("tipo_swap", f"falta {' y '.join(pend)}")
        self.x["tipo_swap"] = "Dinero / Money"
        self.fx["tipo_swap"] = self.dato(
            f"Darwinex publica swapLong y swapShort como importe en {self.divisa} por lote y día"
            + ("" if self.divisa == "USD" else "; la app los convierte a USD con el BCE")
            + " → en SQX: tipo Dinero / Money, USD por lote y día")

    def campo_cobro(self):
        """Hora a la que Darwinex cobra el swap (dato del bróker, distinto del rollover de SQX)."""
        nota = NOTAS_TRIPLE.get(self.ticker) or NOTAS_TRIPLE.get(self.clase)
        if self.ticker in NOTA_PROPIA and nota:
            self.x["cobro_swap"] = "17:00 Nueva York = 00:00 servidor MT5"
            self.fx["cobro_swap"] = {
                "tipo": "dato", "url": CLASES[self.clase]["pagina"], "fecha": FECHA_NOTAS,
                "nota": f"hora de la nota de materias primas de Darwinex «{nota[1]}»; para "
                        f"{self.ticker} no hay triple ({URL_NOTA_PROPIA}); hora del servidor MT5: "
                        f"las 17:00 de Nueva York son las 00:00 ({URL_HORA_MT})"}
            return
        if nota is None:
            return self.pend_extra("cobro_swap", "Darwinex no publica a qué hora cobra el swap de "
                                                 f"{CLASES[self.clase]['nombre']}")
        if "17:00 NY" in nota[1]:
            self.x["cobro_swap"] = "17:00 Nueva York = 00:00 servidor MT5"
            self.fx["cobro_swap"] = {
                "tipo": "dato", "url": CLASES[self.clase]["pagina"], "fecha": FECHA_NOTAS,
                "nota": f"nota de Darwinex «{nota[1]}»; hora del servidor MT5 de Darwinex: las "
                        f"17:00 de Nueva York son las 00:00 del servidor ({URL_HORA_MT})"}
        else:
            self.x["cobro_swap"] = "Al cierre del mercado"
            self.fx["cobro_swap"] = {"tipo": "dato", "url": CLASES[self.clase]["pagina"],
                                     "fecha": FECHA_NOTAS, "nota": f"nota de Darwinex «{nota[1]}»"}


# ---------------------------------------------------------------- explicación para personas

def explicar(fuente):
    """(origen, texto) de la fuente de una casilla, para la pantalla y el PDF."""
    t = fuente.get("tipo")
    if t == "pendiente":
        return ORIGENES[t], fuente.get("motivo", "")
    if t == "dato":
        texto = f"{fuente.get('url')} · consultado el {fuente.get('fecha')}"
        if fuente.get("nota"):
            texto += f" · {fuente['nota']}"
        return ORIGENES[t], texto
    if t == "observado":
        return ORIGENES[t], (f"{fuente.get('url')} · {fuente.get('fecha')} {fuente.get('hora_utc')} UTC · "
                             f"lectura {fuente.get('lectura')} ({fuente.get('unidad')}) ÷ Pip/Tick Size · "
                             f"{fuente.get('nota', '')}").rstrip(" ·")
    if t == "cierre":
        return ORIGENES[t], (f"{tabla.ETIQUETA_CIERRE} · {fuente.get('url')} · consultado el "
                             f"{fuente.get('fecha')} {fuente.get('hora_utc')} UTC · "
                             f"{tabla.periodo_spread(fuente)} · {fuente.get('lectura')} pips de "
                             f"{fuente.get('pip_fuente')} · {fuente.get('nota', '')}").rstrip(" ·")
    if t == "promedio" and tabla.es_muestreo(fuente):
        return ORIGENES[t], (f"{tabla.etiqueta_spread(fuente)} · {fuente.get('url')} · consultado el "
                             f"{fuente.get('fecha')} {fuente.get('hora_utc')} UTC · periodo: "
                             f"{tabla.periodo_spread(fuente)} · media {fuente.get('lectura')} pips "
                             f"de {fuente.get('pip_fuente')} · {fuente.get('nota', '')}").rstrip(" ·")
    if t == "promedio":
        return ORIGENES[t], (f"{tabla.ETIQUETA_SPREAD} · {fuente.get('url')} · consultado el "
                             f"{fuente.get('fecha')} {fuente.get('hora_utc')} UTC · periodo: "
                             f"{tabla.periodo_spread(fuente)} · valor {fuente.get('lectura')} pips "
                             f"de {fuente.get('pip_fuente')} × pip de Forex Benchmark ÷ Pip/Tick "
                             f"Size · {fuente.get('nota', '')}").rstrip(" ·")
    if t == "regla":
        return ORIGENES[t], f"{fuente.get('regla')} · {fuente.get('referencia')}"
    if t == "calculo":
        partes = []
        for e in fuente.get("entradas", []):
            p = f"{e.get('nombre')} = {e.get('valor')}"
            if e.get("unidad"):
                p += f" {e['unidad']}"
            if e.get("campo"):
                p += " (otra casilla)"
            elif e.get("url"):
                p += f" ({e['url']}, {e.get('fecha')})"
            partes.append(p)
        return ORIGENES[t], f"{fuente.get('formula')}. Entradas: " + "; ".join(partes)
    return t or "", ""


def detalle(tabla_d, perfil, extras=None):
    """Casillas en el orden del PDF, con valor, origen, fuente y explicación; después, los ajustes."""
    valores = dict(tabla_d)
    fuentes = dict(tabla_d["fuentes"])
    for k, (v, f) in (extras or {}).items():
        valores[k], fuentes[k] = v, f
    if "spread_instantaneo" in tabla_d:
        valores["spread_instantaneo"] = tabla_d["spread_instantaneo"]
    filas = []
    campos = list(tabla.CAMPOS)
    if "spread_instantaneo" in valores:
        campos.insert(campos.index("spread") + 1, "spread_instantaneo")
    for k in campos + [k for k in EXTRAS if k in fuentes]:
        origen, texto = explicar(fuentes[k])
        filas.append({"campo": k, "casilla": ETIQUETAS.get(k, k), "valor": valores[k],
                      "tipo": fuentes[k]["tipo"], "origen": origen, "explicacion": texto,
                      "fuente": fuentes[k]})
    zona = perfil.d["datos"]["zona_clon"]
    for k in tabla.AJUSTES:
        texto = (f"Decisión de configuración del perfil «{perfil.d.get('nombre')}», no es un dato "
                 "del bróker")
        if k == "rollover":
            texto = (f"Hora de rollover configurada en SQX (ajuste del perfil). Se aplica sobre los "
                     f"datos clonados a «{zona}»; no es la hora de cobro de Darwinex")
        filas.append({"campo": k, "casilla": ETIQUETAS.get(k, k), "valor": perfil.ajustes[k],
                      "tipo": "ajuste", "origen": ORIGENES["ajuste"], "explicacion": texto,
                      "fuente": {"tipo": "ajuste", "nota": texto}})
    return filas


# ---------------------------------------------------------------- textos de la página 1

ESTADO_COMPLETO = "Datos completos · pendiente de validar en SQX"
ESTADO_PROVISIONAL = ("Spread provisional (aún no es la media de 30 días) · resto de datos completos "
                      "· pendiente de validar en SQX")


def sin_aprox(v):
    return v[:-len(" aprox.")] if v.endswith(" aprox.") else v


def fecha_bce(fuente):
    for e in fuente.get("entradas", []):
        if str(e.get("url", "")).startswith(URL_BCE):
            return e.get("fecha")
    return None


def textos(tabla_d, perfil, extras):
    """Texto de cada casilla tal como se copia en SQX, con su unidad y su contexto."""
    t = {k: tabla_d[k] for k in tabla.CAMPOS}
    t.update({k: v for k, (v, _) in extras.items()})
    t.update(perfil.ajustes)
    fu = tabla_d["fuentes"]
    if tabla.es_cierre(fu.get("spread")):
        t["spread"] = f"{t['spread']} pips\núltimo spread · mercado cerrado"
    elif tabla.media_provisional(fu.get("spread")):
        t["spread"] = (f"{t['spread']} pips\nmedia PROVISIONAL de {tabla.dias_periodo(fu['spread'])} "
                       "días · 24 h")
    elif not tabla.es_pendiente(t["spread"]):
        t["spread"] = f"{t['spread']} pips\nmedio 30 días · 24 h"
    if "spread_instantaneo" in tabla_d:
        f = fu["spread_instantaneo"]
        t["spread_instantaneo"] = (f"{tabla_d['spread_instantaneo']} pips · {f['fecha']} "
                                   f"{f['hora_utc']} UTC · no va en SQX")
    c = t["comision"]
    if not tabla.es_pendiente(c):
        if tabla_d["modelo_comision"] == "Comisión en porcentaje":
            t["comision"] = f"{c} % del valor, ida y vuelta"
        else:
            t["comision"] = f"{sin_aprox(c)} USD por lote, ida y vuelta"
            if c.endswith(" aprox."):
                t["comision"] += f"\naprox. · cambio BCE del {fecha_bce(fu['comision'])}"
    for k in ("swap_largo", "swap_corto"):
        v = t[k]
        if not tabla.es_pendiente(v) and v.endswith(" aprox."):
            t[k] = f"{sin_aprox(v)}\naprox. · BCE {fecha_bce(fu[k])}"
    if t.get("tipo_swap") == "Dinero / Money":
        t["tipo_swap"] = "Dinero / Money\nUSD por lote y día"
    zona = perfil.d["datos"]["zona_clon"]
    t["rollover"] = f"{t['rollover']} · ajuste del perfil\nDatos: {zona}"
    if t.get("cobro_swap", "").startswith("17:00"):
        t["cobro_swap"] = "17:00 Nueva York\n= 00:00 servidor MT5"
    return t


def pruebas_sqx(tabla_d, perfil, precio=None):
    """Comprobaciones que solo se pueden hacer dentro de StrategyQuant X, con los importes que
    debe cargar una operación de prueba de 1 lote (tabla.operacion_prueba, la misma de la skill).
    precio: precio de entrada de referencia (la comisión en porcentaje lo necesita)."""
    pruebas = []
    f_sp = tabla_d["fuentes"].get("spread")
    if tabla.es_cierre(f_sp):
        pruebas.append(f"Default Spread = {tabla_d['spread']} pips es PROVISIONAL (último spread antes "
                       "del cierre). Vuelve a preparar la tabla con el mercado abierto y muestras "
                       "suficientes.")
    elif tabla.media_provisional(f_sp):
        pruebas.append(f"Default Spread = {tabla_d['spread']} pips es una media PROVISIONAL de "
                       f"{tabla.dias_periodo(f_sp)} días; la de 30 días estará el "
                       f"{tabla.fecha_media_completa(f_sp)}.")
    op = tabla.operacion_prueba(tabla_d, precio)
    rollover = perfil.ajustes["rollover"]
    for linea in op["lineas"]:
        if linea.startswith("Swap"):
            linea += f" (rollover de SQX a las {rollover})"
        pruebas.append(linea + ".")
    if "comisión (hace falta el precio de entrada)" in op["faltan"]:
        pruebas.append(f"Comisión: {tabla_d['comision']} % del valor de la operación, ida y vuelta "
                       f"(precio de entrada × Point Value {tabla_d['point_value']} × lotes); el feed no "
                       "da ahora un precio fiable: calcula el importe con el precio de entrada del "
                       "backtest.")
    if op["lineas"]:
        pruebas.append("La comisión va en su casilla y el spread en la suya: comprueba que el "
                       "backtest no cobra ninguno dos veces.")
    return pruebas


def describir_perfil(perfil):
    d = perfil.d
    return {"nombre": d.get("nombre"), "broker": d["broker"], "plataforma": d["plataforma"],
            "divisa_cuenta": d["divisa_cuenta"], "datos": d["datos"], "ajustes": perfil.ajustes,
            "origen": getattr(perfil, "origen", "")}


def preparar(texto, fuentes, perfil):
    """Consulta las fuentes y devuelve el resultado completo de un símbolo."""
    simbolo = normalizar(texto)
    inicio = ahora_utc()
    p = Preparacion(simbolo, fuentes, perfil, inicio)
    tabla_d, r = p.preparar()
    extras = {k: (p.x[k], p.fx[k]) for k in EXTRAS}
    pendientes = r.pendientes + [k for k in EXTRAS if p.x[k] == PEND]
    faltan = [ETIQUETAS.get(k, k) for k in pendientes]
    estado = "INCOMPLETA" if pendientes else "PROVISIONAL" if r.provisionales else "COMPLETA"
    if pendientes:
        estado_texto = "Datos incompletos · faltan: " + ", ".join(faltan)
    elif r.provisionales:
        estado_texto = ESTADO_PROVISIONAL
    else:
        estado_texto = ESTADO_COMPLETO
    precio = (p.cotizacion[0] + p.cotizacion[1]) / 2 if p.cotizacion else None
    fila = tabla.fila_pdf(tabla_d, perfil)
    fila.update({k: v for k, (v, _) in extras.items()})
    return {
        "simbolo": simbolo, "ticker_darwinex": p.ticker, "clase": CLASES[p.clase]["nombre"],
        "consulta_utc": inicio.strftime("%Y-%m-%d %H:%M"),
        "spread_lineas": tabla.lineas_spread(tabla_d),
        "spread_etiqueta": tabla.etiqueta_spread(tabla_d["fuentes"]["spread"]),
        "spread_datos": {"url": tabla.URL_DATOS_WEB},
        "estado": estado, "pendientes": pendientes, "faltan": faltan,
        "provisionales": r.provisionales, "estado_texto": estado_texto,
        "avisos": p.avisos + r.avisos, "consultas": p.consultas,
        "perfil": describir_perfil(perfil), "tabla": tabla_d,
        "fila_pdf": fila, "textos": textos(tabla_d, perfil, extras),
        "pruebas_sqx": pruebas_sqx(tabla_d, perfil, precio),
        "detalle": detalle(tabla_d, perfil, extras),
    }
