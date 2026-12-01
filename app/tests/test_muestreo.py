"""Pruebas del spread medio automático (app/sqx/muestreo.py)."""
import datetime as dt
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from apoyo import fuentes_simuladas, respuesta, tabla
from sqx import muestreo as M
from sqx.fuentes import leer_darwinex

UTC = dt.timezone.utc
DX = leer_darwinex(respuesta("darwinex.json"))


def registro(asset):
    for clase in ("forex", "indices", "commodities", "crypto"):
        for r in DX[clase]:
            if r["asset"] == asset:
                return r
    raise KeyError(asset)


def utc(*a):
    return dt.datetime(*a, tzinfo=UTC)


class TestHorario(unittest.TestCase):
    def test_hora_de_londres(self):
        self.assertEqual(M.hora_londres(utc(2026, 1, 15, 12)).hour, 12)   # invierno: UTC
        self.assertEqual(M.hora_londres(utc(2026, 7, 15, 12)).hour, 13)   # verano: UTC+1
        self.assertEqual(M.hora_londres(utc(2026, 3, 29, 0, 59)).hour, 0)  # justo antes del cambio
        self.assertEqual(M.hora_londres(utc(2026, 3, 29, 1)).hour, 2)
        self.assertEqual(M.hora_londres(utc(2026, 10, 25, 1)).hour, 1)    # vuelve a UTC

    def test_forex_de_domingo_a_viernes(self):
        r = registro("EURUSD")  # 17:05 → 16:55 Nueva York
        self.assertFalse(M.abierto(r, utc(2026, 11, 28, 12)))      # sábado
        self.assertFalse(M.abierto(r, utc(2026, 11, 29, 21)))      # domingo 16:00 NY
        self.assertTrue(M.abierto(r, utc(2026, 11, 29, 22, 10)))   # domingo 17:10 NY
        self.assertTrue(M.abierto(r, utc(2026, 11, 25, 3)))        # martes 22:00 NY
        self.assertFalse(M.abierto(r, utc(2026, 11, 25, 22)))      # pausa diaria 17:00 NY
        self.assertTrue(M.abierto(r, utc(2026, 11, 27, 21, 50)))   # viernes 16:50 NY
        self.assertFalse(M.abierto(r, utc(2026, 11, 27, 22)))      # viernes tras el cierre

    def test_sesion_dentro_del_dia(self):
        dax = registro("GDAXI")  # 01:30 → 20:55 Londres, de lunes a viernes
        self.assertTrue(M.abierto(dax, utc(2026, 11, 25, 10)))
        self.assertFalse(M.abierto(dax, utc(2026, 11, 25, 22)))
        self.assertFalse(M.abierto(dax, utc(2026, 11, 28, 10)))   # sábado
        nikkei = registro("NI225")  # 09:31 → 15:59 Nueva York
        self.assertFalse(M.abierto(nikkei, utc(2026, 11, 25, 3)))
        self.assertTrue(M.abierto(nikkei, utc(2026, 11, 25, 16)))  # 11:00 NY

    def test_horario_ilegible(self):
        self.assertFalse(M.abierto({"opentime": "x", "closetime": None}, utc(2026, 11, 25, 12)))


class TestMuestrear(unittest.TestCase):
    MARTES = utc(2026, 11, 24, 14)

    def test_pips_con_el_pip_de_la_tabla(self):
        dia = {}
        ultimas = {"EURUSD": ["1", "1"], "XAUUSD": ["1", "1"], "NDX": ["1", "1"]}
        precios = {"EURUSD": (Decimal("1.09707"), Decimal("1.09712")),
                   "XAUUSD": (Decimal("3642.81"), Decimal("3643.22")),
                   "NDX": (Decimal("26714.3"), Decimal("26715.2"))}
        c = M.muestrear(DX, precios, ultimas, dia, self.MARTES)
        self.assertEqual(c["anadidas"], 3)
        self.assertEqual((dia["EURUSD"]["suma"], dia["EURUSD"]["pip"]), ("0.5", "0.0001"))
        self.assertEqual((dia["XAUUSD"]["suma"], dia["XAUUSD"]["pip"]), ("41", "0.01"))
        self.assertEqual((dia["NDX"]["suma"], dia["NDX"]["pip"]), ("0.9", "1"))

    def test_cotizacion_repetida_no_cuenta(self):
        dia, ultimas = {}, {"EURUSD": ["1", "1"]}
        precios = {"EURUSD": (Decimal("1.1"), Decimal("1.10005"))}
        M.muestrear(DX, precios, ultimas, dia, self.MARTES)
        c = M.muestrear(DX, precios, ultimas, dia, self.MARTES + dt.timedelta(minutes=15))
        self.assertEqual((c["sin_cambio"], dia["EURUSD"]["n"]), (1, 1))
        precios["EURUSD"] = (Decimal("1.1001"), Decimal("1.1002"))
        M.muestrear(DX, precios, ultimas, dia, self.MARTES + dt.timedelta(minutes=30))
        self.assertEqual(dia["EURUSD"]["n"], 2)
        self.assertEqual(Decimal(dia["EURUSD"]["suma"]), Decimal("1.5"))
        self.assertEqual((dia["EURUSD"]["min"], dia["EURUSD"]["max"]), ("0.5", "1"))

    def test_primera_cotizacion_no_cuenta(self):
        dia, ultimas, vig = {}, {}, {}
        precios = {"EURUSD": (Decimal("1.1"), Decimal("1.10005"))}
        c = M.muestrear(DX, precios, ultimas, dia, self.MARTES, vig)
        self.assertEqual((c["primera"], c["anadidas"], dia), (1, 0, {}))
        self.assertEqual(ultimas["EURUSD"], ["1.1", "1.10005"])

    def test_cotizacion_congelada(self):
        dia, vig = {}, {}
        ultimas = {"BTCUSD": ["58844.5", "58855.5"]}
        precios = {"BTCUSD": (Decimal("58844.5"), Decimal("58855.5"))}
        for i in range(M.RONDAS_CONGELADO):
            precios["EURUSD"] = (Decimal("1.1") + Decimal(i) / 10000, Decimal("1.10005") + Decimal(i) / 10000)
            M.muestrear(DX, precios, ultimas, dia, self.MARTES + dt.timedelta(minutes=15 * i), vig)
        self.assertEqual(vig["BTCUSD"]["rondas"], M.RONDAS_CONGELADO)
        m = M.calcular_medias({}, self.MARTES.date(), "2026-11-28", self.MARTES, {}, vig)
        self.assertIn("BTCUSD", m["sin_cotizacion"])
        self.assertNotIn("EURUSD", m["sin_cotizacion"])  # se mueve: no está congelado
        self.assertIn("NDX", m["sin_cotizacion"])  # 2 h abierto sin ningún precio: también
        precios["BTCUSD"] = (Decimal("58850"), Decimal("58861"))  # vuelve a moverse
        M.muestrear(DX, precios, ultimas, dia, self.MARTES + dt.timedelta(hours=3), vig)
        self.assertEqual((vig["BTCUSD"]["rondas"], dia["BTCUSD"]["n"]), (0, 1))
        self.assertEqual(M.sin_cotizacion(vig), {k: v for k, v in M.sin_cotizacion(vig).items()
                                                 if k != "BTCUSD"})

    def test_mercado_cerrado_e_incoherente(self):
        dia = {}
        precios = {"EURUSD": (Decimal("1.1"), Decimal("1.2"))}
        c = M.muestrear(DX, precios, {}, dia, utc(2026, 11, 28, 12))  # sábado
        self.assertEqual((c["anadidas"], dia), (0, {}))
        c = M.muestrear(DX, {"EURUSD": (Decimal("1.2"), Decimal("1.1"))}, {}, dia, self.MARTES)
        self.assertNotIn("EURUSD", dia)  # ask < bid


class TestMedias(unittest.TestCase):
    def dia(self, n, suma, pip="0.0001"):
        return {"EURUSD": {"n": n, "suma": suma, "pip": pip, "min": "0.3", "max": "0.9"}}

    def test_media_de_los_ultimos_30_dias(self):
        hoy = dt.date(2026, 12, 31)
        dias = {"2026-11-30": self.dia(100, "100"),        # fuera de la ventana
                "2026-12-02": self.dia(96, "38.4"),
                "2026-12-31": self.dia(4, "2")}
        m = M.calcular_medias(dias, hoy, "2026-11-30", utc(2026, 12, 31, 10))
        e = m["simbolos"]["EURUSD"]
        self.assertEqual((e["muestras"], e["desde"], e["hasta"]), (100, "2026-12-02", "2026-12-31"))
        self.assertEqual(e["spread"], "0.404")  # (38.4 + 2) / 100
        self.assertEqual(m["fuente"], tabla.FUENTE_MUESTREO)
        v, f = tabla.spread_desde_medias("EURUSD", m, "0.0001", utc(2026, 12, 31, 11))
        self.assertEqual(v, "0.40")
        self.assertEqual(f["muestras"], "100")

    def test_cambio_de_pip_reinicia(self):
        dias = {"2026-12-01": self.dia(50, "50", pip="0.001"), "2026-12-02": self.dia(60, "30")}
        e = M.calcular_medias(dias, dt.date(2026, 12, 2), "2026-12-01",
                              utc(2026, 12, 2, 1))["simbolos"]["EURUSD"]
        self.assertEqual((e["muestras"], e["pip"], e["desde"]), (60, "0.0001", "2026-12-02"))


class TestCierres(unittest.TestCase):
    SABADO = utc(2026, 11, 28, 9, 30)

    def test_cierre_y_reapertura(self):
        casos = {"EURUSD": ("2026-11-27 21:55", "2026-11-29 22:05"),  # 16:55 → 17:05 Nueva York
                 "GDAXI": ("2026-11-27 20:55", "2026-11-30 01:30"),   # Londres, lunes a viernes
                 "NDX": ("2026-11-27 21:55", "2026-11-29 23:00")}
        for s, (c, r) in casos.items():
            cr = M.cierre_reapertura(registro(s), self.SABADO)
            self.assertEqual([x.strftime("%Y-%m-%d %H:%M") for x in cr], [c, r], s)
        self.assertIsNone(M.cierre_reapertura(registro("EURUSD"), utc(2026, 11, 24, 14)))  # abierto

    def test_pausa_diaria(self):
        cr = M.cierre_reapertura(registro("EURUSD"), utc(2026, 11, 25, 22))  # 17:00 NY, miércoles
        self.assertEqual([x.strftime("%H:%M") for x in cr], ["21:55", "22:05"])

    def test_ultimo_spread_de_los_cerrados(self):
        precios = {"EURUSD": (Decimal("1.09707"), Decimal("1.09715")), "NDX": None}
        ultimas = {"NDX": ["26714.3", "26715.5"]}
        c = M.cierres(DX, precios, ultimas, self.SABADO)
        self.assertEqual((c["EURUSD"]["spread"], c["EURUSD"]["pip"]), ("0.8", "0.0001"))
        self.assertEqual(c["NDX"]["spread"], "1.2")  # sin cotización en el feed: última muestra
        self.assertNotIn("XAUUSD", c)                 # sin cotización ni muestra
        self.assertEqual(M.cierres(DX, precios, ultimas, utc(2026, 11, 24, 14)), {})  # abierto
        # La skill lo usa mientras la media siga pendiente
        m = M.calcular_medias({}, self.SABADO.date(), "2026-11-28", self.SABADO, c)
        v, f = tabla.spread_desde_medias("EURUSD", m, "0.0001", self.SABADO)
        self.assertEqual((v, f["tipo"], f["cierre_utc"]), ("0.80", "cierre", "2026-11-27 21:55"))


class TestRonda(unittest.TestCase):
    def test_ronda_completa_en_disco(self):
        with tempfile.TemporaryDirectory() as tmp:
            carpeta = Path(tmp)
            viejo = carpeta / "dias" / "2026-10-01.json"
            viejo.parent.mkdir()
            viejo.write_text("{}", encoding="utf-8")
            ahora = utc(2026, 11, 24, 14)
            c = M.ejecutar(carpeta, fuentes_simuladas(), ahora)
            self.assertEqual(c["anadidas"], 0)  # primera ronda: solo cotizaciones de referencia
            self.assertGreater(c["primera"], 0)
            u = json.loads((carpeta / "ultimas.json").read_text(encoding="utf-8"))
            u["EURUSD"] = ["1", "1"]  # cotización anterior distinta: la siguiente ronda cuenta
            (carpeta / "ultimas.json").write_text(json.dumps(u), encoding="utf-8")
            ahora += dt.timedelta(minutes=15)
            c = M.ejecutar(carpeta, fuentes_simuladas(), ahora)
            self.assertEqual(c["anadidas"], 1)
            self.assertFalse(viejo.exists())  # más de 40 días: se borra
            m = json.loads((carpeta / "medias.json").read_text(encoding="utf-8"))
            self.assertEqual((m["inicio"], m["generado_utc"]), ("2026-11-24", "2026-11-24 14:15"))
            self.assertTrue((carpeta / "vigilancia.json").exists())
            self.assertIn("EURUSD", m["simbolos"])
            # Segunda ronda con las mismas cotizaciones: no se cuentan dos veces
            c2 = M.ejecutar(carpeta, fuentes_simuladas(), ahora + dt.timedelta(minutes=15))
            self.assertEqual(c2["anadidas"], 0)
            m2 = json.loads((carpeta / "medias.json").read_text(encoding="utf-8"))
            self.assertEqual(m2["simbolos"]["EURUSD"]["muestras"], 1)
            self.assertEqual(m2["inicio"], "2026-11-24")


if __name__ == "__main__":
    unittest.main()
