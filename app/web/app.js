"use strict";
// Instrumentos SQX: interfaz. La consulta de fuentes, la validación y el PDF se hacen en el servidor
// (api/instrumento), porque Darwinex y el BCE no permiten que un navegador lea sus datos desde otra web.
// Idiomas: español (textos originales del HTML y del servidor) e inglés (traducción de la interfaz).
// Las explicaciones detalladas, las notas y el PDF salen del código de cálculo y quedan en español.

const TABLA1 = ["nombre", "tipo", "pip_tick", "point_value", "no_pip_tick", "spread",
                "spread_instantaneo", "slippage", "min_dist", "order_mult", "order_step"];
const TABLA2 = ["modelo_comision", "comision", "tipo_swap", "swap_largo", "swap_corto", "triple_swap",
                "rollover", "cobro_swap"];
const PEND = "PENDIENTE DE VERIFICAR";
const CLAVE_IDIOMA = "isqx-idioma";

// Inglés. Las claves de «ui» coinciden con los data-i18n del HTML; el español es el texto del HTML.
const EN = {
  ui: {
    sub: "Instrument data for StrategyQuant X · Darwinex",
    pregunta: "Which instrument do you want data for?",
    obtener: "Get data",
    ayuda_ticker: "Darwinex ticker (EURUSD, NDX, XAUUSD…) or the Dukascopy equivalent (USATECHIDXUSD).",
    ayuda_spread: "Default Spread = Darwinex 30-day, 24-hour average spread, without commission. It is computed automatically from a sample every 15 minutes: you do not need to type anything.",
    descargar: "Download PDF",
    aviso_idioma: "Detailed explanations, notes and the PDF are in Spanish.",
    h_perfil: "Profile and account",
    h_tabla1: "1. Main instrument settings",
    h_tabla2: "2. Commissions, swaps and rollover",
    h_pruebas: "Checks still to do in SQX",
    h_fuentes: "Sources queried",
    h_notas: "Warnings and notes",
    h_leyenda: "What each origin means",
    o_dato: "Broker data", l_dato: "read today from Darwinex data.",
    o_promedio: "Average spread · 30 days", l_promedio: "Darwinex spread averaged over 30 days, 24 hours, without commission, measured automatically every 15 minutes. This is the value for Default Spread.",
    o_observado: "Live reading (for information)", l_observado: "spread seen right now in the Darwinex price feed. It does not go into StrategyQuant.",
    o_calculo: "Calculation", l_calculo: "formula with its inputs and sources (e.g. conversion to USD with the ECB rate).",
    o_regla: "Format rule", l_regla: "documented convention of the skill.",
    o_ajuste: "Personal setting", l_ajuste: "profile choice, not broker data.",
    o_pendiente: "Pending verification", l_pendiente: "evidence is missing: check it in MT5 → Specification.",
    pie_1: "Copy the values into StrategyQuant X by hand and compare them with MT5 → Specification. This is not financial advice.",
    pie_2: "Independent project, not affiliated with Darwinex or StrategyQuant. Data comes from its sources (Darwinex, ECB) at the time of the query.",
    pie_3: "Based on the skill “Instrumentos Darwinex para StrategyQuant X” by Kike Argandona · MIT licence.",
  },
  casilla: {
    nombre: "Suggested name", tipo: "Type", pip_tick: "Pip/Tick Size", point_value: "Point Value $",
    no_pip_tick: "Pip/Tick Step", spread: "Default Spread", spread_instantaneo: "Live spread (for information)",
    modelo_comision: "Commission model", comision: "Commission for SQ", swap_largo: "Swap long",
    swap_corto: "Swap short", triple_swap: "Triple swap", tipo_swap: "Swap type",
    cobro_swap: "Swap charged at (Darwinex)", slippage: "Slippage", min_dist: "Min dist.",
    order_mult: "Order mult.", order_step: "Order step", rollover: "Rollover (SQX)",
  },
  origen: {
    dato: "Broker data", promedio: "Average spread · 30 days", observado: "Live reading (for information)",
    calculo: "Calculation", regla: "Format rule", ajuste: "Personal setting", pendiente: "Pending verification",
  },
  fuente: {
    "Darwinex (condiciones de trading)": "Darwinex (trading conditions)",
    "Feed de precios (spread instantáneo)": "Price feed (live spread)",
    "Spread medio automático (muestreo de Darwinex)": "Automatic average spread (Darwinex sampling)",
    "Ayuda de Darwinex (costes)": "Darwinex help (costs)",
    "BCE (tipos de referencia)": "ECB (reference rates)",
  },
  estado_fuente: { correcto: "OK", fallo: "failed", desactualizado: "outdated", "sin confirmar": "not confirmed" },
  clase: { forex: "Forex", indices: "Indices", commodities: "Commodities", crypto: "Crypto" },
  error: {
    simbolo_no_valido: "That is not a valid symbol. Type a ticker such as EURUSD.",
    simbolo_desconocido: "Darwinex has no instrument with that name.",
    fuera_de_alcance: "Out of scope: stocks, ETFs and futures are not covered.",
    fuente_no_disponible: "A data source could not be reached. Without the broker's data no table is prepared. Try again in a few minutes.",
    tabla_no_valida: "The data obtained does not pass the skill's validation, so no table is delivered.",
    demasiadas_consultas: "Too many requests in a row. Please wait a minute.",
    sin_conexion: "Offline: the app needs Internet to query the sources at that moment.",
    no_existe: "Unknown route.",
  },
};

const $ = (id) => document.getElementById(id);
let ultimo = null;
let idioma = "es";
const ORIGINAL = {};  // textos en español del HTML, por clave data-i18n

const t = (es, en) => (idioma === "en" ? en : es);

function el(etiqueta, clase, texto) {
  const e = document.createElement(etiqueta);
  if (clase) e.className = clase;
  if (texto !== undefined && texto !== null) e.textContent = texto;
  return e;
}

function leerIdiomaGuardado() {
  try { return localStorage.getItem(CLAVE_IDIOMA); } catch (e) { return null; }
}

function guardarIdioma(valor) {
  try { localStorage.setItem(CLAVE_IDIOMA, valor); } catch (e) { /* sin almacenamiento: no pasa nada */ }
}

function idiomaInicial() {
  const q = new URLSearchParams(location.search).get("lang");
  if (q === "es" || q === "en") return q;
  const guardado = leerIdiomaGuardado();
  if (guardado === "es" || guardado === "en") return guardado;
  return (navigator.language || "es").toLowerCase().startsWith("es") ? "es" : "en";
}

function aplicarIdioma(valor) {
  idioma = valor === "en" ? "en" : "es";
  document.documentElement.lang = idioma;
  for (const nodo of document.querySelectorAll("[data-i18n]")) {
    const clave = nodo.dataset.i18n;
    if (!(clave in ORIGINAL)) ORIGINAL[clave] = nodo.textContent;
    nodo.textContent = idioma === "en" ? (EN.ui[clave] || ORIGINAL[clave]) : ORIGINAL[clave];
  }
  for (const b of document.querySelectorAll(".idioma")) {
    b.setAttribute("aria-pressed", String(b.dataset.idioma === idioma));
  }
  $("aviso-idioma").hidden = idioma !== "en";
  if (ultimo) mostrar(ultimo);
}

function mensaje(tipo, texto, sugerencias) {
  const caja = $("mensaje");
  caja.replaceChildren();
  if (!texto) return;
  const div = el("div", `aviso ${tipo}`, texto);
  div.setAttribute("role", tipo === "error" ? "alert" : "status");
  if (sugerencias && sugerencias.length) {
    const s = el("div", "sugerencias");
    for (const sug of sugerencias) {
      const b = el("button", "", sug);
      b.type = "button";
      b.addEventListener("click", () => { $("simbolo").value = sug; consultar(sug); });
      s.append(b);
    }
    div.append(s);
  }
  caja.append(div);
}

function textoError(err, codigoHttp) {
  if (idioma === "en") {
    const base = EN.error[err.codigo] || `The server answered with code ${codigoHttp}.`;
    return err.mensaje && err.codigo === "fuente_no_disponible" ? `${base} (Detail, in Spanish: ${err.mensaje})` : base;
  }
  return err.mensaje || `El servidor respondió con el código ${codigoHttp}.`;
}

function casillas(destino, campos, detalle, textos) {
  const porCampo = Object.fromEntries(detalle.map((f) => [f.campo, f]));
  const ul = el("ul", "casillas");
  for (const c of campos) {
    const f = porCampo[c];
    if (!f) continue;
    const li = el("li");
    const det = el("details");
    const sum = el("summary");
    const pend = f.valor === PEND;
    const texto = (textos && textos[c]) ? String(textos[c]).replace(/\n/g, " · ") : f.valor;
    const nombre = idioma === "en" ? (EN.casilla[c] || f.casilla) : f.casilla;
    const valor = pend && idioma === "en" ? "PENDING VERIFICATION" : texto;
    sum.append(el("span", "nombre", nombre), el("span", "valor" + (pend ? " pend" : ""), valor));
    const meta = el("span", "meta");
    meta.append(el("span", `origen o-${f.tipo}`, idioma === "en" ? (EN.origen[f.tipo] || f.origen) : f.origen));
    sum.append(meta);
    det.append(sum, el("p", "explicacion", f.explicacion));
    li.append(det);
    ul.append(li);
  }
  destino.replaceChildren(ul);
}

function textoEstado(r) {
  if (idioma !== "en") return r.estado_texto;
  if (r.estado === "COMPLETA") return "Complete data";
  if (r.estado === "PROVISIONAL") return "Provisional spread (not yet the 30-day average) · rest of the data complete";
  const faltan = (r.pendientes || []).map((c) => EN.casilla[c] || c);
  return `Incomplete data · missing: ${faltan.join(", ")}`;
}

function mostrar(r) {
  ultimo = r;
  const completa = r.estado === "COMPLETA";
  const provisional = r.estado === "PROVISIONAL";
  const estado = $("estado");
  estado.className = `tarjeta estado ${completa ? "completa" : provisional ? "provisional" : "incompleta"}`;
  const destino = r.ticker_darwinex !== r.simbolo ? ` → Darwinex ${r.ticker_darwinex}` : "";
  const clase = idioma === "en" ? (EN.clase[r.clase] || r.clase) : r.clase;
  estado.replaceChildren(
    el("span", "titulo", `${r.simbolo}${destino} · ${textoEstado(r)}`),
    el("span", "linea", t(`${clase} · consultado el ${r.consulta_utc} UTC`, `${clase} · queried at ${r.consulta_utc} UTC`)),
  );
  if (provisional) {
    estado.append(el("span", "linea", t("Sirve para pruebas; vuelve a prepararla cuando el spread medio llegue a 30 días.",
      "Fine for testing; prepare it again when the average spread reaches 30 days.")));
  } else if (!completa) {
    estado.append(el("span", "linea", t("No uses esas casillas en StrategyQuant hasta completarlas.",
      "Do not use those fields in StrategyQuant until they are complete.")));
  }
  const p = r.perfil;
  $("perfil").textContent = t(
    `${p.nombre} · Bróker ${p.broker} · ${p.plataforma} · Cuenta en ${p.divisa_cuenta} · ` +
    `Datos ${p.datos.proveedor} («${p.datos.broker_profile_descarga}») clonados a «${p.datos.zona_clon}».`,
    `${p.nombre} · Broker ${p.broker} · ${p.plataforma} · Account in ${p.divisa_cuenta} · ` +
    `${p.datos.proveedor} data («${p.datos.broker_profile_descarga}») cloned to «${p.datos.zona_clon}».`);
  casillas($("tabla1"), TABLA1, r.detalle, r.textos);
  casillas($("tabla2"), TABLA2, r.detalle, r.textos);

  const pruebas = $("pruebas");
  pruebas.replaceChildren();
  if (r.pendientes.length) {
    const faltan = idioma === "en" ? r.pendientes.map((c) => EN.casilla[c] || c) : r.faltan;
    pruebas.append(el("li", "aviso-linea", t(`Faltan datos: ${faltan.join(", ")}.`, `Missing data: ${faltan.join(", ")}.`)));
  }
  for (const linea of r.pruebas_sqx) pruebas.append(el("li", "", linea));
  pruebas.append(el("li", "", t("Compara también cada valor con MT5 → Observación del mercado → Especificación.",
    "Also compare each value with MT5 → Market Watch → Specification.")));

  const cons = $("consultas");
  cons.replaceChildren();
  for (const c of r.consultas) {
    const fuente = idioma === "en" ? (EN.fuente[c.fuente] || c.fuente) : c.fuente;
    const est = idioma === "en" ? (EN.estado_fuente[c.estado] || c.estado) : c.estado;
    const li = el("li", c.estado === "correcto" ? "" : "fallo",
      `${fuente}: ${est}${c.hora_utc ? ` (${c.hora_utc} UTC)` : ""}${c.detalle ? ` · ${c.detalle}` : ""}`);
    cons.append(li);
  }
  const notas = $("notas");
  notas.replaceChildren();
  for (const l of r.spread_lineas) notas.append(el("li", l.includes("PENDIENTE") ? "aviso-linea" : "", l));
  for (const a of r.avisos) notas.append(el("li", "aviso-linea", a));
  for (const n of r.tabla.notas) notas.append(el("li", "", n));
  $("bloque-notas").hidden = !notas.children.length;

  $("resultado").hidden = false;
  $("descargar").textContent = t("Descargar PDF", "Download PDF");
}

async function consultar(texto) {
  const simbolo = (texto || "").trim();
  if (!simbolo) {
    mensaje("error", t("Escribe un símbolo, por ejemplo EURUSD.", "Type a symbol, for example EURUSD."));
    $("simbolo").focus();
    return;
  }
  if (navigator.onLine === false) {
    mensaje("error", t("No hay conexión a Internet. La aplicación necesita consultar las fuentes en el momento.",
      "No Internet connection. The app needs to query the sources at that moment."));
    return;
  }
  const boton = $("obtener");
  boton.disabled = true;
  $("resultado").hidden = true;
  const sim = simbolo.toUpperCase();
  mensaje("cargando", t(`Consultando Darwinex, el spread medio, el feed de precios y el BCE para ${sim}…`,
    `Querying Darwinex, the average spread, the price feed and the ECB for ${sim}…`));
  const q = new URLSearchParams({ simbolo });
  try {
    const resp = await fetch(`api/instrumento?${q}`, { cache: "no-store" });
    let datos = null;
    try { datos = await resp.json(); } catch (e) { datos = null; }
    if (!resp.ok || !datos || datos.error) {
      const err = (datos && datos.error) || {};
      mensaje("error", textoError(err, resp.status), err.sugerencias);
      return;
    }
    mensaje(null);
    mostrar(datos);
    const params = new URLSearchParams(location.search);
    params.set("simbolo", datos.simbolo);
    history.replaceState(null, "", `?${params}`);
  } catch (e) {
    mensaje("error", t("No se pudo contactar con el servidor de la aplicación. Comprueba la conexión e inténtalo de nuevo.",
      "Could not reach the app's server. Check your connection and try again."));
  } finally {
    boton.disabled = false;
  }
}

function descargarPdf() {
  if (!ultimo || !ultimo.pdf) return;
  const binario = atob(ultimo.pdf.base64);
  const bytes = new Uint8Array(binario.length);
  for (let i = 0; i < binario.length; i++) bytes[i] = binario.charCodeAt(i);
  const url = URL.createObjectURL(new Blob([bytes], { type: "application/pdf" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = ultimo.pdf.nombre;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
  $("descargar").textContent = t(`PDF descargado: ${ultimo.pdf.nombre}`, `PDF downloaded: ${ultimo.pdf.nombre}`);
}

document.addEventListener("DOMContentLoaded", () => {
  aplicarIdioma(idiomaInicial());
  for (const b of document.querySelectorAll(".idioma")) {
    b.addEventListener("click", () => { guardarIdioma(b.dataset.idioma); aplicarIdioma(b.dataset.idioma); });
  }
  $("consulta").addEventListener("submit", (ev) => { ev.preventDefault(); consultar($("simbolo").value); });
  $("descargar").addEventListener("click", descargarPdf);
  const inicial = new URLSearchParams(location.search).get("simbolo");
  if (inicial) { $("simbolo").value = inicial; consultar(inicial); }
  if ("serviceWorker" in navigator && window.isSecureContext) {
    navigator.serviceWorker.register("sw.js").catch(() => {});
  }
});
