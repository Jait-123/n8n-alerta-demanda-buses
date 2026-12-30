"""Demanda SINTÉTICA: no describe a ninguna empresa ni ciudad real.

Cada día se genera con su propia semilla, así que una fecha da siempre los mismos valores sin
importar el rango pedido. La demo usa fechas hasta ayer; la evaluación, un rango fijo.

Uso: python datos/generar.py SALIDA.sql [--dias 180]
"""
import argparse
from datetime import date, timedelta
from math import cos, exp, pi, sqrt
from random import Random

SEMILLA = 2026
RUTAS = [  # base: pasajeros en una hora de punta de un día laborable
    dict(id="R1", nombre="Norte - Centro", capacidad=80, ciclo_min=90, tramo_critico=0.35, intervalo_max_min=30, base=900),
    dict(id="R2", nombre="Sur - Centro", capacidad=80, ciclo_min=80, tramo_critico=0.35, intervalo_max_min=30, base=720),
    dict(id="R3", nombre="Universidad", capacidad=80, ciclo_min=60, tramo_critico=0.45, intervalo_max_min=30, base=520),
    dict(id="R4", nombre="Zona industrial", capacidad=80, ciclo_min=70, tramo_critico=0.50, intervalo_max_min=30, base=330),
]
PERFIL = dict(zip(range(5, 22), [.30, .68, 1.0, .88, .58, .48, .50, .62, .66, .56, .54, .68, .92, 1.0, .74, .46, .28]))
SEMANA = {"R1": [1, .99, 1, 1.01, 1.06, .66, .45], "R2": [1, .99, 1, 1.01, 1.05, .70, .50],
          "R3": [1.03, 1.05, 1.05, 1.02, .90, .38, .15], "R4": [1.02, 1.02, 1.02, 1, .97, .55, .20]}
FESTIVOS_FIJOS = {(1, 1): "Año Nuevo", (5, 1): "Día del Trabajo", (12, 25): "Navidad"}


def festivos(desde, hasta):
    dias = (desde + timedelta(days=i) for i in range((hasta - desde).days + 1))
    return {d: FESTIVOS_FIJOS[d.month, d.day] for d in dias if (d.month, d.day) in FESTIVOS_FIJOS}


def _azar(fecha, que):
    return Random(f"{SEMILLA}|{fecha}|{que}")


def _nivel_del_dia(fecha):
    """Clima, paros y otras causas no registradas: se parecen de un día al siguiente."""
    return sum(0.6 ** k * _azar(fecha - timedelta(days=k), "nivel").gauss(0, 0.045) for k in range(8))


def demanda_del_dia(fecha):
    estacional = 0.06 * cos(2 * pi * (fecha.timetuple().tm_yday - 170) / 365)
    tendencia = 0.03 * (fecha - date(2026, 1, 1)).days / 365
    nivel = exp(estacional + tendencia + _nivel_del_dia(fecha))
    es_festivo = (fecha.month, fecha.day) in FESTIVOS_FIJOS
    for ruta in RUTAS:
        azar = _azar(fecha, ruta["id"])
        propio = exp(azar.gauss(0, 0.05))
        evento = azar.random() < 0.03  # concierto, partido: sube la noche y nadie lo anotó
        dia = 0.85 * SEMANA[ruta["id"]][6] if es_festivo else SEMANA[ruta["id"]][fecha.weekday()]
        for hora, perfil in PERFIL.items():
            media = ruta["base"] * perfil * dia * nivel * propio * (1.4 if evento and hora >= 17 else 1)
            valor = azar.gauss(media, sqrt(media + (0.07 * media) ** 2))
            yield fecha, ruta["id"], hora, max(0, round(valor))


def generar(desde, hasta):
    for i in range((hasta - desde).days + 1):
        yield from demanda_del_dia(desde + timedelta(days=i))


def main():
    args = argparse.ArgumentParser(description="Genera el SQL con datos sintéticos hasta ayer")
    args.add_argument("salida")
    args.add_argument("--dias", type=int, default=180)
    opciones = args.parse_args()
    ayer = date.today() - timedelta(days=1)
    desde = ayer - timedelta(days=opciones.dias - 1)
    columnas = ["id", "nombre", "capacidad", "ciclo_min", "tramo_critico", "intervalo_max_min"]
    with open(opciones.salida, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"COPY rutas ({', '.join(columnas)}) FROM stdin;\n")
        f.writelines("\t".join(str(r[c]) for c in columnas) + "\n" for r in RUTAS)
        f.write("\\.\nCOPY festivos (fecha, nombre) FROM stdin;\n")
        f.writelines(f"{d}\t{n}\n" for d, n in festivos(desde, ayer + timedelta(days=366)).items())
        f.write("\\.\nCOPY demanda (fecha, ruta_id, hora, pasajeros) FROM stdin;\n")
        f.writelines("\t".join(map(str, fila)) + "\n" for fila in generar(desde, ayer))
        f.write("\\.\n")
    print(f"Datos sintéticos del {desde} al {ayer}")


if __name__ == "__main__":
    main()
