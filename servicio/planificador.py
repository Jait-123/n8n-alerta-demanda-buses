"""Predicción de demanda y dimensionamiento de buses. Funciones puras, solo biblioteca estándar.

La evaluación histórica (evaluacion/evaluar.py) y el servicio que usa n8n llaman a este mismo
código: lo que se mide es lo que se ejecuta.
"""
from datetime import date, timedelta
from math import ceil

HORAS = range(5, 22)   # 05:00 a 21:59
DIAS_ANTICIPO = 2      # se planifica la tarde anterior: el último día completo es fecha - 2
DOMINGO = 6
SEMANAS = {"naive_semanal": 1, "media_4_semanas": 4}
BUSQUEDA_SEMANAS = 8   # hasta dónde retroceder si hay festivos o días sin datos


class DatosInsuficientes(ValueError):
    pass


def dias_comparables(fecha, festivos, dias_con_datos, semanas):
    """Últimos días del mismo tipo, sin festivos y sin mirar más allá del corte."""
    corte = fecha - timedelta(days=DIAS_ANTICIPO)
    dia_semana = DOMINGO if fecha in festivos else fecha.weekday()  # un festivo se trata como domingo
    dia = fecha - timedelta(days=(fecha.weekday() - dia_semana) % 7 or 7)
    limite = fecha - timedelta(weeks=BUSQUEDA_SEMANAS)
    elegidos = []
    while dia >= limite and len(elegidos) < semanas:
        if dia <= corte and dia not in festivos and dia in dias_con_datos:
            elegidos.append(dia)
        dia -= timedelta(days=7)
    return elegidos


def predecir(historial, rutas, fecha, festivos, metodo):
    """historial: {(fecha, ruta, hora): pasajeros}. Devuelve {(ruta, hora): predicción} y los días usados."""
    dias_con_datos = {clave[0] for clave in historial}
    dias = dias_comparables(fecha, festivos, dias_con_datos, SEMANAS[metodo])
    if not dias:
        raise DatosInsuficientes(f"No hay días comparables para {fecha}")
    predicciones = {}
    for ruta in rutas:
        for hora in HORAS:
            valores = [historial[d, ruta["id"], hora] for d in dias if (d, ruta["id"], hora) in historial]
            if not valores:
                raise DatosInsuficientes(f"Sin historial para {ruta['id']} a las {hora} h")
            predicciones[ruta["id"], hora] = sum(valores) / len(valores)
    return predicciones, dias


def buses_necesarios(pasajeros_hora, ruta, ocupacion_objetivo):
    """Buses en circulación para llevar la carga del tramo crítico con la ocupación objetivo.

    No basta con pasajeros / capacidad: un bus tarda ciclo_min en volver a pasar, y no todos los
    que suben coinciden en el tramo más cargado.
    """
    carga = pasajeros_hora * ruta["tramo_critico"]
    viajes_hora = carga / (ruta["capacidad"] * ocupacion_objetivo)
    minimo = ceil(ruta["ciclo_min"] / ruta["intervalo_max_min"])
    return max(minimo, ceil(viajes_hora * ruta["ciclo_min"] / 60))


def ocupacion(pasajeros_hora, buses, ruta):
    """Carga del tramo crítico dividida entre la capacidad ofrecida en una hora (1.0 = lleno)."""
    return pasajeros_hora * ruta["tramo_critico"] / (buses * 60 / ruta["ciclo_min"] * ruta["capacidad"])


def repartir_flota(demanda, necesarios, rutas, flota):
    """Si no alcanza la flota en una hora, da cada bus a la ruta que quedaría más llena."""
    if sum(necesarios.values()) <= flota:
        return dict(necesarios)
    por_id = {r["id"]: r for r in rutas}
    asignados = {r["id"]: 1 for r in rutas}
    if sum(asignados.values()) > flota:
        raise ValueError("La flota no alcanza para un bus por ruta")
    while sum(asignados.values()) < flota:
        candidatas = [i for i in asignados if asignados[i] < necesarios[i]]
        peor = max(candidatas, key=lambda i: ocupacion(demanda[i], asignados[i], por_id[i]))
        asignados[peor] += 1
    return asignados


def planificar(historial, rutas, fecha, festivos, flota, ocupacion_objetivo, calibracion):
    metodo = calibracion["metodo"]
    predicciones, dias = predecir(historial, rutas, fecha, festivos, metodo)
    detalle, horas_deficit = [], []
    for hora in HORAS:
        factor = calibracion["factores"][str(hora)]
        superior = {r["id"]: predicciones[r["id"], hora] * factor["p90"] for r in rutas}
        necesarios = {r["id"]: buses_necesarios(superior[r["id"]], r, ocupacion_objetivo) for r in rutas}
        propuestos = repartir_flota(superior, necesarios, rutas, flota)
        total = sum(necesarios.values())
        if total > flota:
            horas_deficit.append({"hora": hora, "necesarios": total, "faltan": total - flota})
        for r in rutas:
            media = predicciones[r["id"], hora]
            detalle.append({
                "ruta": r["id"], "hora": hora, "prediccion": round(media, 1),
                "inferior": round(media * factor["p10"], 1), "superior": round(superior[r["id"]], 1),
                "buses_necesarios": necesarios[r["id"]], "buses_propuestos": propuestos[r["id"]],
            })
    motivos = []
    if horas_deficit:
        motivos.append("flota_insuficiente")
    if fecha in festivos:
        motivos.append("festivo")
    if len(dias) < SEMANAS[metodo]:
        motivos.append("historial_incompleto")
    return {"fecha": fecha.isoformat(), "metodo": metodo, "flota": flota, "motivos": motivos,
            "dias_usados": [d.isoformat() for d in dias], "horas_deficit": horas_deficit, "detalle": detalle}


def leer_historial(filas):
    return {(date.fromisoformat(f), ruta, hora): pasajeros for f, ruta, hora, pasajeros in filas}
