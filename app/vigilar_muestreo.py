#!/usr/bin/env python3
"""Vigilancia del muestreo del spread medio: falla si medias.json lleva más de 2 horas sin
actualizarse (el cron externo, el token o GitHub Actions se han parado).

    python3 app/vigilar_muestreo.py [--url URL]

Lo ejecuta .github/workflows/vigilancia-muestreo.yml. Si falla, GitHub avisa por correo a quien
administra el repositorio. Los símbolos sin cotización nueva (feed congelado) solo se avisan: no
paran el muestreo de los demás. Solo biblioteca estándar.
"""
import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sqx import tabla  # noqa: E402


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default=tabla.URL_DATOS_SPREAD)
    a = p.parse_args(argv)
    try:
        medias = tabla.descargar_medias(a.url)
    except tabla.ErrorUso as e:
        print(f"::error::{e}")
        return 1
    est = tabla.estado_muestreo(medias, dt.datetime.now(dt.timezone.utc))
    print(f"Última ronda: {est['generado_utc']} UTC (hace {est['retraso_min']} min)")
    for s in est["sin_cotizacion"]:
        e = medias["sin_cotizacion"][s]
        print(f"::warning::{tabla.texto_congelado(s, e, medias.get('intervalo_min', 15))}")
    if est["detenido"]:
        print(f"::error::{est['avisos'][0]}")
        return 1
    print("Muestreo en marcha.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
