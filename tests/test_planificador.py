"""Pruebas del cálculo. Uso: python -m unittest discover tests"""
import json
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ / "servicio"), str(RAIZ / "datos")]
from generar import RUTAS, generar  # noqa: E402
from planificador import (DatosInsuficientes, HORAS, buses_necesarios, dias_comparables, ocupacion, planificar,  # noqa: E402
                          predecir, repartir_flota)

CALIBRACION = json.loads((RAIZ / "servicio" / "calibracion.json").read_text(encoding="utf-8"))
FECHA = date(2026, 9, 16)  # miércoles
HISTORIAL = {(f, r, h): p for f, r, h, p in generar(FECHA - timedelta(days=58), FECHA)}
RUTA = dict(id="X", nombre="X", capacidad=80, ciclo_min=90, tramo_critico=0.5, intervalo_max_min=30)


def plan(historial=HISTORIAL, fecha=FECHA, festivos=frozenset(), flota=100):
    return planificar(historial, RUTAS, fecha, festivos, flota, 0.85, CALIBRACION)


class Prediccion(unittest.TestCase):
    def test_los_datos_posteriores_al_corte_no_cambian_nada(self):
        alterado = {k: 99999 if k[0] > FECHA - timedelta(days=2) else v for k, v in HISTORIAL.items()}
        self.assertEqual(plan(), plan(alterado))

    def test_promedia_los_cuatro_ultimos_dias_iguales(self):
        predicciones, dias = predecir(HISTORIAL, RUTAS, FECHA, set(), "media_4_semanas")
        self.assertEqual(dias, [FECHA - timedelta(weeks=s) for s in (1, 2, 3, 4)])
        self.assertEqual(predicciones["R1", 7], sum(HISTORIAL[d, "R1", 7] for d in dias) / 4)

    def test_salta_festivos_del_historial(self):
        dias = dias_comparables(FECHA, {FECHA - timedelta(weeks=1)}, {k[0] for k in HISTORIAL}, 4)
        self.assertEqual(dias[0], FECHA - timedelta(weeks=2))

    def test_un_festivo_usa_domingos_dentro_del_corte(self):
        con_datos = {k[0] for k in HISTORIAL}
        for i in range(7):
            fecha = FECHA - timedelta(days=i)
            dias = dias_comparables(fecha, {fecha}, con_datos, 4)
            self.assertEqual(len(dias), 4)
            self.assertTrue(all(d.weekday() == 6 and d <= fecha - timedelta(days=2) for d in dias))

    def test_sin_dias_comparables_no_inventa(self):
        with self.assertRaises(DatosInsuficientes):
            predecir({(FECHA - timedelta(days=2), "R1", 7): 10}, RUTAS, FECHA, set(), "media_4_semanas")


class Buses(unittest.TestCase):
    def test_calculo_a_mano(self):
        # 544 * 0.5 = 272 en el tramo crítico; 272 / (80 * 0.85) = 4 viajes/h; con ciclo de 90 min, 6 buses.
        self.assertEqual(buses_necesarios(544, RUTA, 0.85), 6)
        self.assertAlmostEqual(ocupacion(544, 6, RUTA), 0.85)

    def test_respeta_la_frecuencia_minima(self):
        self.assertEqual(buses_necesarios(0, RUTA, 0.85), 3)  # ciclo de 90 min, un bus cada 30

    def test_reparto_no_supera_flota_ni_necesidad(self):
        necesarios = {"R1": 9, "R2": 7, "R3": 5, "R4": 4}
        demanda = {"R1": 1050, "R2": 900, "R3": 600, "R4": 390}
        for flota in range(4, 26):
            reparto = repartir_flota(demanda, necesarios, RUTAS, flota)
            self.assertEqual(sum(reparto.values()), flota)
            self.assertTrue(all(1 <= reparto[r] <= necesarios[r] for r in reparto))

    def test_flota_menor_que_las_rutas_es_un_error(self):
        with self.assertRaises(ValueError):
            plan(flota=3)


class Decision(unittest.TestCase):
    def test_sin_problemas_no_pide_revision(self):
        self.assertEqual(plan()["motivos"], [])
        self.assertEqual(len(plan()["detalle"]), len(RUTAS) * len(HORAS))

    def test_motivos_de_revision(self):
        self.assertEqual(plan(flota=15)["motivos"], ["flota_insuficiente"])
        self.assertEqual(plan(festivos={FECHA})["motivos"], ["festivo"])
        corto = {k: v for k, v in HISTORIAL.items() if k[0] >= FECHA - timedelta(days=15)}
        self.assertEqual(plan(corto)["motivos"], ["historial_incompleto"])


if __name__ == "__main__":
    unittest.main()
