"""Evaluación con validación temporal. Uso: python evaluacion/evaluar.py [--comprobar]

  2025            historia previa: solo alimenta las primeras predicciones
  2026, ene-jun   validación: elige el método y calcula el rango de incertidumbre
  2026, jul-dic   prueba: se usa una vez, con todo lo anterior ya fijado

Cada día se predice con datos hasta dos días antes, igual que en producción.
"""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ / "servicio"), str(RAIZ / "datos")]
from generar import RUTAS, festivos, generar  # noqa: E402
from planificador import HORAS, SEMANAS, buses_necesarios, ocupacion, planificar, predecir  # noqa: E402

INICIO, FIN = date(2025, 1, 1), date(2026, 12, 27)
VALIDACION = date(2026, 1, 1), date(2026, 6, 30)
PRUEBA = date(2026, 7, 1), FIN
OCUPACION_OBJETIVO, FLOTA = 0.85, 26  # los mismos valores del nodo Configuración
NIVELES = {"p10": 0.10, "p50": 0.50, "p80": 0.80, "p90": 0.90}


def dias(periodo):
    return [periodo[0] + timedelta(days=i) for i in range((periodo[1] - periodo[0]).days + 1)]


def cuantil(valores, q):
    orden = sorted(valores)
    posicion = q * (len(orden) - 1)
    i = int(posicion)
    return orden[i] + (orden[min(i + 1, len(orden) - 1)] - orden[i]) * (posicion - i)


def pares(real, fest, periodo, metodo):
    """(hora, ruta, real, predicción). Los festivos se excluyen: siempre los decide una persona."""
    for dia in dias(periodo):
        if dia in fest:
            continue
        predicciones, _ = predecir(real, RUTAS, dia, fest, metodo)
        for (ruta, hora), valor in predicciones.items():
            yield hora, ruta, real[dia, ruta, hora], valor


def errores(filas):
    total = sum(f[2] for f in filas)
    return {"wape": sum(abs(f[2] - f[3]) for f in filas) / total, "sesgo": sum(f[3] - f[2] for f in filas) / total}


def evaluar():
    real = {(f, r, h): p for f, r, h, p in generar(INICIO, FIN)}
    fest = set(festivos(INICIO, FIN))
    validacion = {m: list(pares(real, fest, VALIDACION, m)) for m in SEMANAS}
    metodo = min(SEMANAS, key=lambda m: errores(validacion[m])["wape"])
    factores = {str(h): {n: round(cuantil([r / p for hh, _, r, p in validacion[metodo] if hh == h], q), 4)
                         for n, q in NIVELES.items()} for h in HORAS}
    calibracion = {"metodo": metodo, "validacion": [d.isoformat() for d in VALIDACION], "datos": "sintéticos", "factores": factores}

    # A partir de aquí no se ajusta nada.
    prueba = {m: list(pares(real, fest, PRUEBA, m)) for m in SEMANAS}
    filas, por_id = prueba[metodo], {r["id"]: r for r in RUTAS}
    dentro = [factores[str(h)]["p10"] * p <= r <= factores[str(h)]["p90"] * p for h, _, r, p in filas]
    reglas = {}
    for nombre in ("p50", "p80", "p90", "real"):
        buses = [buses_necesarios(r if nombre == "real" else p * factores[str(h)][nombre], por_id[i], OCUPACION_OBJETIVO)
                 for h, i, r, p in filas]
        ocup = [ocupacion(f[2], b, por_id[f[1]]) for f, b in zip(filas, buses)]
        reglas[nombre] = {"sobre_objetivo": sum(o > OCUPACION_OBJETIVO + 1e-9 for o in ocup) / len(ocup),
                          "lleno": sum(o > 1 for o in ocup) / len(ocup), "bus_horas_dia": sum(buses) / (len(buses) / (len(RUTAS) * len(HORAS)))}
    planes = [planificar(real, RUTAS, d, fest, FLOTA, OCUPACION_OBJETIVO, calibracion) for d in dias(PRUEBA)]
    laborables = sum(d.weekday() < 5 for d in dias(PRUEBA))
    resultado = {
        "validacion": {m: errores(v) for m, v in validacion.items()},
        "prueba": {m: errores(v) for m, v in prueba.items()},
        "cobertura_80": sum(dentro) / len(dentro),
        "cobertura_por_ruta": {i: sum(c for c, f in zip(dentro, filas) if f[1] == i) * len(RUTAS) / len(dentro) for i in por_id},
        "reglas": reglas,
        "horas_que_decide_la_frecuencia_minima": sum(
            buses_necesarios(p * factores[str(h)]["p90"], por_id[i], OCUPACION_OBJETIVO) == buses_necesarios(0, por_id[i], 1)
            for h, i, _, p in filas) / len(filas),
        "dias_prueba": len(planes), "dias_laborables": laborables,
        "dias_con_revision": sum(bool(p["motivos"]) for p in planes),
    }
    return calibracion, resultado


def main():
    calibracion, resultado = evaluar()
    archivos = {RAIZ / "servicio" / "calibracion.json": calibracion, RAIZ / "evaluacion" / "resultados.json": resultado}
    if "--comprobar" in sys.argv:
        for archivo, valor in archivos.items():
            if json.loads(archivo.read_text(encoding="utf-8")) != json.loads(json.dumps(valor)):
                sys.exit(f"{archivo.name} no coincide con el código: ejecuta evaluacion/evaluar.py")
        return print("La calibración y los resultados se reproducen.")
    for archivo, valor in archivos.items():
        archivo.write_text(json.dumps(valor, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(resultado, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
