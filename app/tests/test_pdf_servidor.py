"""Pruebas del PDF, de la lectura de fuentes y del servidor."""
import base64
import http.client
import json
import re
import socket
import tempfile
import threading
import unittest
import unittest.mock
import urllib.error
import zlib
from pathlib import Path

from apoyo import APP, JUEVES, PERFIL, en_hora, medias_bytes, fuentes_simuladas, respuesta, tabla
from sqx import fuentes as F
from sqx import instrumento as I
from sqx import pdf

import servidor


def textos_pdf(datos):
    """Textos dibujados en el PDF (cadenas hexadecimales de los flujos comprimidos)."""
    textos = []
    for m in re.finditer(rb"stream\n(.*?)\nendstream", datos, re.S):
        flujo = zlib.decompress(m.group(1)).decode("latin-1")
        textos += [bytes.fromhex(h).decode("cp1252") for h in re.findall(r"<([0-9a-f]+)> Tj", flujo)]
    return textos


class TestPdf(unittest.TestCase):
    def generar(self, *simbolos, **kw):
        rs = [I.preparar(s, fuentes_simuladas(**kw), PERFIL) for s in simbolos]
        return rs, pdf.generar(rs)

    def test_pdf_valido_con_estructura_de_la_skill(self):
        rs, datos = self.generar("EURUSD")
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "x.pdf"
            p.write_bytes(datos)
            self.assertIsNone(tabla.comprobar_pdf(p))
        t = textos_pdf(datos)
        for esperado in (tabla.TITULO, tabla.CREDITO, "1. Configuración principal del instrumento",
                         "2. Comisiones, swaps y rollover", "EURUSD_Darwinex", "WEDNESDAY", "23:59",
                         "Fuentes y cálculos", "Ajuste personal", "Comprobaciones pendientes en SQX",
                         "Datos completos · pendiente de validar en SQX", "Pip/Tick Size",
                         "Pip/Tick Step", "Tipo de swap", "Dinero / Money", "USD por lote y día",
                         "Default Spread", "0.42 pips", "medio 30 días · 24 h", tabla.ETIQUETA_MUESTREO,
                         "1900 muestras cada 15 min", "solo informativo",
                         "USD por lote, ida y vuelta", "= 00:00 servidor MT5"):
            self.assertIn(esperado, " ".join(t), esperado)
        todo = " ".join(t)
        self.assertNotIn("No Pip/Tick", todo)
        self.assertNotIn("lectura puntual", todo)
        self.assertNotIn("INCOMPLET", todo)
        self.assertIn("cuenta en USD", todo)
        self.assertEqual(datos.count(b"/Type /Page /Parent"), 2)  # sin tercera página

    def test_enlaces_clicables(self):
        _, datos = self.generar("EURUSD")
        uris = re.findall(rb"/Subtype /Link /Border \[0 0 0\] /Rect \[[\d. ]+\] /A << /S /URI /URI "
                          rb"\((https://[^)]+)\)", datos)
        self.assertGreater(len(uris), 10)
        for esperado in (b"https://www.darwinex.com/graphics/spreads", b"eurofxref-daily.xml",
                         b"raw.githubusercontent.com/Strato-Kikal/instrumentos-darwinex-para-strategyquant-x/datos-spread/medias.json",
                         b"help.darwinex.com/execution-costs", b"help.darwinex.com/metatrader-time"):
            self.assertTrue(any(esperado in u for u in uris), esperado)
        # Las anotaciones están en la página 2 (fuentes), no en la 1
        paginas = re.findall(rb"/Type /Page /Parent 2 0 R [^\n]*", datos)
        self.assertNotIn(b"/Annots", paginas[0])
        self.assertIn(b"/Annots", paginas[1])

    def test_pdf_incompleto(self):
        with en_hora(JUEVES):  # mercado abierto: sin media, Default Spread queda pendiente
            rs, datos = self.generar("EURUSD", "BTCUSD", sustituir={
                "https://raw.githubusercontent.com": medias_bytes(quitar=("BTCUSD",))})
        t = " ".join(textos_pdf(datos))
        self.assertIn("BTCUSD: Datos incompletos · faltan: Default Spread, Swap largo, Swap corto", t)
        self.assertIn("BTCUSD: Default Spread PENDIENTE DE VERIFICAR. El muestreo automático todavía", t)
        self.assertIn("EURUSD: Datos completos · pendiente de validar en SQX", t)
        self.assertIn(tabla.PEND, t)
        self.assertEqual(pdf.nombre_archivo(rs)[-15:], "_INCOMPLETA.pdf")
        self.assertGreaterEqual(datos.count(b"/Type /Page /Parent"), 3)  # más páginas si hace falta
        _, datos = self.generar("BTCUSD")
        self.assertEqual(datos.count(b"/Type /Page /Parent"), 2)

    def test_nombre_archivo(self):
        rs, _ = self.generar("EURUSD")
        self.assertRegex(pdf.nombre_archivo(rs), r"^EURUSD_Darwinex_\d{4}-\d{2}-\d{2}\.pdf$")
        with en_hora(JUEVES):  # mercado abierto (con NI225 cerrado saldría el último spread: PROVISIONAL)
            rs, _ = self.generar("NI225")  # aún sin muestras del spread medio
        self.assertRegex(pdf.nombre_archivo(rs), r"^NI225_Darwinex_\d{4}-\d{2}-\d{2}_INCOMPLETA\.pdf$")

    def test_texto_fuera_de_cp1252(self):
        self.assertEqual(pdf.a_cp1252("a → b ≠ c − d"), b"a -> b != c - d")
        self.assertEqual(pdf.a_cp1252("€ ñ « » ÷ ×"), "€ ñ « » ÷ ×".encode("cp1252"))

    def test_envolver(self):
        url = "https://www.darwinex.com/graphics/spreads?dx_platform=DX" * 3
        for linea in pdf.envolver(url, "normal", 7, 100):
            self.assertLessEqual(pdf.ancho_texto(linea, "normal", 7), 100)


class TestLecturaFuentes(unittest.TestCase):
    def test_precios(self):
        p = F.leer_precios(respuesta("precios.json"))
        self.assertIsNone(p["FOO"])
        bid, ask = p["EURUSD"]
        self.assertEqual(str(ask - bid), "0.000050")

    def test_bce(self):
        fecha, tipos = F.leer_bce(respuesta("bce.xml"))
        self.assertRegex(fecha, r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual(tipos["EUR"], 1)
        self.assertIn("JPY", tipos)
        with self.assertRaises(F.FuenteError):
            F.leer_bce(b"<html/>")

    def test_costes(self):
        self.assertIn("2 orders", F.leer_costes(respuesta("costes.html")))
        self.assertIsNone(F.leer_costes(b"<p>nada</p>"))

    def test_errores_de_conexion(self):
        casos = [urllib.error.URLError("Name or service not known"),
                 urllib.error.URLError(socket.timeout("timed out")), socket.timeout("timed out"),
                 urllib.error.HTTPError(F.URL_DARWINEX, 403, "Forbidden", {}, None),
                 ConnectionResetError("reset")]
        for exc in casos:
            with unittest.mock.patch("urllib.request.urlopen", side_effect=exc):
                with self.assertRaises(F.FuenteError) as e:
                    F.descargar(F.URL_DARWINEX, "Darwinex")
                self.assertTrue(e.exception.motivo)

    def test_sin_cabecera_origin(self):
        capturada = {}

        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b"{}"

        def falso(req, timeout):
            capturada.update(dict(req.header_items()))
            return Resp()
        with unittest.mock.patch("urllib.request.urlopen", side_effect=falso):
            F.descargar(F.URL_DARWINEX, "Darwinex")
        self.assertNotIn("Origin", capturada)

    def test_cache_de_darwinex(self):
        llamadas = []

        def descargar(url, fuente, timeout=None):
            llamadas.append(url)
            return respuesta("darwinex.json"), F.ahora_utc()
        f = F.Fuentes(descargar)
        f.darwinex()
        f.darwinex()
        self.assertEqual(len(llamadas), 1)


class TestServidor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        servidor.Manejador.log_message = lambda *a: None
        cls.fuentes = fuentes_simuladas()
        cls.srv = servidor.crear_servidor("127.0.0.1", 0, fuentes=cls.fuentes, perfil=PERFIL)
        cls.puerto = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def get(self, ruta):
        c = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=20)
        c.request("GET", ruta)
        r = c.getresponse()
        cuerpo = r.read()
        c.close()
        return r.status, dict(r.getheaders()), cuerpo

    def test_pagina_principal(self):
        s, h, cuerpo = self.get("/")
        texto = cuerpo.decode()
        self.assertEqual(s, 200)
        self.assertIn("<h1>Instrumentos SQX</h1>", texto)
        self.assertIn("<title>Instrumentos SQX</title>", texto)
        self.assertIn("¿De qué activo quieres obtener los datos?", texto)
        self.assertIn("Obtener datos", texto)
        self.assertIn("Descargar PDF", texto)
        self.assertIn("default-src 'self'", h["Content-Security-Policy"])

    def test_manifiesto(self):
        s, h, cuerpo = self.get("/manifest.webmanifest")
        m = json.loads(cuerpo)
        self.assertEqual((m["name"], m["short_name"]), ("Instrumentos SQX", "Instrumentos SQX"))
        self.assertEqual(m["display"], "standalone")
        for icono in m["icons"]:
            self.assertTrue((APP / "web" / icono["src"]).is_file(), icono["src"])
        self.assertEqual(self.get("/sw.js")[0], 200)

    def test_consulta_correcta_con_pdf(self):
        s, _, cuerpo = self.get("/api/instrumento?simbolo=EURUSD")
        d = json.loads(cuerpo)
        self.assertEqual(s, 200)
        self.assertEqual(d["estado"], "COMPLETA")
        self.assertEqual(d["tabla"]["spread"], "0.42")  # sin escribir nada
        self.assertEqual(d["tabla"]["fuentes"]["spread"]["fuente"], tabla.FUENTE_MUESTREO)
        self.assertTrue(base64.b64decode(d["pdf"]["base64"]).startswith(b"%PDF-"))
        self.assertEqual(d["perfil"]["divisa_cuenta"], "USD")

    def test_errores(self):
        for ruta, codigo, clave in (("/api/instrumento?simbolo=", 400, "simbolo_no_valido"),
                                    ("/api/instrumento?simbolo=EURUSX", 404, "simbolo_desconocido"),
                                    ("/api/instrumento?simbolo=AAPL", 422, "fuera_de_alcance"),
                                    ("/api/otra", 404, "no_existe")):
            s, _, cuerpo = self.get(ruta)
            self.assertEqual(s, codigo, ruta)
            self.assertEqual(json.loads(cuerpo)["error"]["codigo"], clave)

    def test_fuente_caida(self):
        codigo, d = servidor.consultar("EURUSD", fuentes_simuladas(fallos=[F.URL_DARWINEX]), PERFIL)
        self.assertEqual(codigo, 502)
        self.assertIn("Darwinex", d["error"]["mensaje"])

    def test_rutas_fuera_de_web(self):
        for ruta in ("/../servidor.py", "/%2e%2e/servidor.py", "/../../scripts/tabla.py", "/no-existe.js"):
            self.assertEqual(self.get(ruta)[0], 404, ruta)

    def test_limite_de_consultas(self):
        lim = servidor.Limitador(limite=2)
        self.assertTrue(lim.permitir("1.2.3.4"))
        self.assertTrue(lim.permitir("1.2.3.4"))
        self.assertFalse(lim.permitir("1.2.3.4"))
        self.assertTrue(lim.permitir("5.6.7.8"))

    def test_cabeceras_sin_proxy(self):
        _, h, _ = self.get("/")
        self.assertIn("camera=()", h["Permissions-Policy"])
        self.assertNotIn("Strict-Transport-Security", h)  # en local no hay HTTPS


class TestPublico(unittest.TestCase):
    """Versión pública: proxy del alojamiento, límites, idiomas y configuración de despliegue."""

    def test_ip_del_visitante(self):
        h = {"X-Forwarded-For": "203.0.113.7, 10.0.0.1"}
        self.assertEqual(servidor.ip_visitante("10.0.0.1", h, True), "203.0.113.7")
        self.assertEqual(servidor.ip_visitante("10.0.0.1", h, False), "10.0.0.1")  # sin proxy no se cree
        self.assertEqual(servidor.ip_visitante("10.0.0.1", {}, True), "10.0.0.1")

    def test_proxy_por_entorno(self):
        with unittest.mock.patch.dict("os.environ", {"RENDER": "true"}, clear=True):
            self.assertTrue(servidor.detras_de_proxy())
        with unittest.mock.patch.dict("os.environ", {"ISQX_PROXY": "1"}, clear=True):
            self.assertTrue(servidor.detras_de_proxy())
        with unittest.mock.patch.dict("os.environ", {}, clear=True):
            self.assertFalse(servidor.detras_de_proxy())

    def test_limite_por_visitante_y_global(self):
        servidor.Manejador.log_message = lambda *a: None
        srv = servidor.crear_servidor("127.0.0.1", 0, fuentes=fuentes_simuladas(), perfil=PERFIL, proxy=True)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            srv.RequestHandlerClass.limitador = servidor.Limitador(limite=1)
            srv.RequestHandlerClass.limitador_global = servidor.Limitador(limite=2)

            def estado(ip):
                c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=20)
                c.request("GET", "/api/instrumento?simbolo=EURUSD", headers={"X-Forwarded-For": ip})
                r = c.getresponse()
                r.read()
                c.close()
                return r.status, dict(r.getheaders())

            s, h = estado("198.51.100.1")
            self.assertEqual(s, 200)
            self.assertIn("Strict-Transport-Security", h)  # detrás del proxy HTTPS
            self.assertEqual(estado("198.51.100.1")[0], 429)  # mismo visitante: límite propio
            self.assertEqual(estado("198.51.100.2")[0], 200)  # otro visitante sí puede
            self.assertEqual(estado("198.51.100.3")[0], 429)  # tope global alcanzado
        finally:
            srv.shutdown()
            srv.server_close()

    def test_traducciones_completas(self):
        html = (APP / "web" / "index.html").read_text(encoding="utf-8")
        js = (APP / "web" / "app.js").read_text(encoding="utf-8")
        claves = set(re.findall(r'data-i18n="([a-z0-9_]+)"', html))
        self.assertGreater(len(claves), 20)
        bloque_ui = js[js.index("ui: {"):js.index("casilla: {")]
        for clave in claves:
            self.assertRegex(bloque_ui, rf"\b{clave}: \"", clave)
        self.assertIn('data-idioma="es"', html)
        self.assertIn('data-idioma="en"', html)
        bloque_casillas = js[js.index("casilla: {"):js.index("origen: {")]
        campos = re.findall(r'"([a-z_]+)"', js[js.index("const TABLA1"):js.index("const PEND")])
        for campo in campos:
            self.assertRegex(bloque_casillas, rf"\b{campo}: \"", campo)
        bloque_errores = js[js.index("error: {"):]
        codigos = set(re.findall(r'"codigo": "([a-z_]+)"', (APP / "servidor.py").read_text(encoding="utf-8")))
        codigos |= set(re.findall(r'codigo: "([a-z_]+)"', (APP / "web" / "sw.js").read_text(encoding="utf-8")))
        for codigo in codigos:
            self.assertRegex(bloque_errores, rf"\b{codigo}: \"", codigo)

    def test_configuracion_de_render(self):
        texto = (APP.parent / "render.yaml").read_text(encoding="utf-8")
        for linea in ("runtime: python", "plan: free", "startCommand: python3 app/servidor.py",
                      "healthCheckPath: /api/salud", "key: ISQX_PROXY"):
            self.assertIn(linea, texto)
        self.assertTrue((APP / "DESPLIEGUE.md").is_file())

    def test_arranca_como_en_el_alojamiento(self):
        """python3 app/servidor.py con PORT y RENDER, como lo arranca Render: escucha y responde."""
        import os
        import subprocess
        import sys
        import time
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            puerto = s.getsockname()[1]
        entorno = dict(os.environ, PORT=str(puerto), RENDER="true")
        proc = subprocess.Popen([sys.executable, str(APP / "servidor.py")], env=entorno,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            for _ in range(50):
                try:
                    c = http.client.HTTPConnection("127.0.0.1", puerto, timeout=2)
                    c.request("GET", "/api/salud")
                    r = c.getresponse()
                    cuerpo = json.loads(r.read())
                    c.close()
                    break
                except OSError:
                    time.sleep(0.1)
            else:
                self.fail("el servidor no arrancó")
            self.assertEqual(r.status, 200)
            self.assertEqual(cuerpo["app"], "Instrumentos SQX")
            self.assertIn("Strict-Transport-Security", dict(r.getheaders()))
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    unittest.main()
