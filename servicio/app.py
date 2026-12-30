"""Servicio HTTP mínimo: POST /plan recibe los datos que leyó n8n y devuelve el plan del día."""
import json
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from planificador import leer_historial, planificar

CALIBRACION = json.loads((Path(__file__).parent / "calibracion.json").read_text())


def crear_plan(datos):
    return planificar(
        historial=leer_historial(datos["historial"]),
        rutas=datos["rutas"],
        fecha=date.fromisoformat(datos["fecha"]),
        festivos={date.fromisoformat(f) for f in datos["festivos"]},
        flota=datos["flota"],
        ocupacion_objetivo=datos["ocupacion_objetivo"],
        calibracion=CALIBRACION,
    )


class Manejador(BaseHTTPRequestHandler):
    def responder(self, codigo, cuerpo):
        contenido = json.dumps(cuerpo, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(contenido)))
        self.end_headers()
        self.wfile.write(contenido)

    def do_GET(self):
        self.responder(200, {"estado": "ok"}) if self.path == "/salud" else self.responder(404, {"error": "no existe"})

    def do_POST(self):
        cuerpo = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path != "/plan":
            return self.responder(404, {"error": "no existe"})
        try:
            self.responder(200, crear_plan(json.loads(cuerpo)))
        except (KeyError, TypeError, ValueError) as error:  # DatosInsuficientes es un ValueError
            self.responder(422, {"error": f"{type(error).__name__}: {error}"})


if __name__ == "__main__":
    print("Planificador en :8000", flush=True)
    ThreadingHTTPServer(("", 8000), Manejador).serve_forever()
