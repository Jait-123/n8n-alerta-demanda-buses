# Alerta de demanda de pasajeros y buses

[![Pruebas](https://github.com/Jait-123/n8n-alerta-demanda-buses/actions/workflows/pruebas.yml/badge.svg)](https://github.com/Jait-123/n8n-alerta-demanda-buses/actions/workflows/pruebas.yml)

Cada tarde, este flujo de n8n predice cuántos pasajeros habrá al día siguiente por ruta y hora, y sugiere cuántos buses habilitar. Si la flota no alcanza, avisa a un operador, que aprueba o corrige el plan. Después compara lo predicho con lo que ocurrió.

![Flujo principal en n8n](docs/flujo-principal.png)

> **In English:** n8n workflow that forecasts next-day bus demand per route and hour, turns the forecast range into a fleet plan, and asks a human to decide when buses fall short. It then tracks forecast error against actual demand. Runs locally with Docker on synthetic data, no accounts needed.

**Tecnologías:** n8n, Python, PostgreSQL, Telegram, Docker, JavaScript, GitHub Actions.

> **Los datos son sintéticos.** Los genera [`datos/generar.py`](datos/generar.py) y no describen a ninguna empresa ni ciudad. Los resultados muestran que el sistema funciona, no qué precisión tendría en una operación real.

## Probarlo

Necesitas Docker y, para las pruebas, Node 20 o superior. Usa los puertos 5678 y 8080: si ya tienes otro n8n abierto, detenlo antes.

```bash
docker compose up -d --wait
```

Pide un plan para mañana:

```bash
curl -X POST http://localhost:5678/webhook/planificar-buses \
  -H "X-API-Key: demo-key" -H "Content-Type: application/json" -d '{}'

docker compose logs mock   # muestra el aviso que habría llegado a Telegram
```

En PowerShell (Windows):

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:5678/webhook/planificar-buses `
  -Headers @{ "X-API-Key" = "demo-key" } -ContentType "application/json" -Body '{}'
```

Para ver el caso con decisión humana, reduce la flota de un día pasado y pide su plan (cambia la fecha por un día laborable reciente):

```bash
docker compose exec postgres psql -U transporte -c "INSERT INTO flota_diaria VALUES ('2026-12-22', 20)"
curl -X POST http://localhost:5678/webhook/planificar-buses \
  -H "X-API-Key: demo-key" -H "Content-Type: application/json" -d '{"fecha":"2026-12-22"}'
```

El aviso trae un enlace al formulario (usuario `operador`, clave `demo`). El editor de n8n está en http://localhost:5678 y la primera vez pide crear un usuario local.

La demo carga datos hasta ayer solo la primera vez. Si la retomas otro día, el flujo avisará de que faltan datos. `docker compose down -v` la borra, y al levantarla de nuevo se actualiza.

## Cómo funciona

```mermaid
flowchart LR
  A[Cada tarde o por webhook] --> B[(Leer historial hasta fecha - 2)]
  B --> C{¿Datos al día?}
  C -- no --> D[Avisar y no predecir]
  C -- sí --> E[Predecir demanda y rango]
  E --> F[Calcular buses por ruta y hora]
  F --> G[(Guardar un plan por fecha)]
  G --> H{¿Requiere decisión?}
  H -- no --> I[Informar]
  H -- sí --> J[Formulario: aprobar o corregir]
  G -. cuando llega la demanda real .-> K[Medir error y avisar si empeora]
```

| Archivo | Función |
|---|---|
| [`1-planificar-dia.json`](workflows/1-planificar-dia.json) | Flujo principal |
| [`2-decision-operador.json`](workflows/2-decision-operador.json) | Formulario para aprobar o corregir |
| [`3-comparar-con-real.json`](workflows/3-comparar-con-real.json) | Compara el plan con la demanda real |
| [`4-manejo-errores.json`](workflows/4-manejo-errores.json) | Registra y alerta los fallos de los otros tres |
| [`servicio/planificador.py`](servicio/planificador.py) | Predicción, cálculo de buses y reparto de la flota |
| [`evaluacion/evaluar.py`](evaluacion/evaluar.py) | Validación temporal y calibración del rango |
| [`db/schema.sql`](db/schema.sql) | Tablas |

## De pasajeros a buses

1. **Predicción.** Media de los cuatro últimos días comparables: mismo día de la semana y sin festivos.
2. **Rango.** La predicción se multiplica por los percentiles 10 y 90 del cociente real / predicho, medidos para cada hora en el periodo de validación.
3. **Buses.** Se dimensiona con el límite superior del rango:

```text
carga   = pasajeros por hora × parte que coincide en el tramo más cargado
viajes  = carga / (capacidad × ocupación objetivo)
buses   = techo(viajes × duración del ciclo / 60), con un mínimo por frecuencia
```

Dividir pasajeros entre capacidad no basta: un bus con un ciclo de 90 minutos no vuelve a pasar en la misma hora, y no todos los pasajeros van a bordo a la vez.

4. **Reparto.** Si la suma supera la flota, cada bus se asigna a la ruta que quedaría más llena. Esa propuesta espera la decisión del operador.

## Decisiones de diseño

| Decisión | Motivo |
|---|---|
| Cortar el historial dos días antes de la fecha | El plan se hace la tarde anterior, cuando el día en curso no ha terminado. Usar datos posteriores sería fuga de información. |
| El servicio y la evaluación usan el mismo código | Lo que se mide es lo que se ejecuta. |
| Una persona decide si falta flota, es festivo o hay poco historial | Son los casos en que la regla no tiene una respuesta fiable. |
| Conservar la propuesta junto a la decisión | Permite estudiar cuándo y cuánto corrige el operador. |
| Un solo plan por fecha | Repetir la ejecución no duplica planes ni avisos, ni siquiera con peticiones simultáneas. |
| Sin datos recientes no se predice | Un aviso claro es mejor que un plan calculado con datos viejos. |

## Evaluación

Los datos se dividen por tiempo, nunca al azar: 2025 es historia previa, de enero a junio de 2026 se elige el método y se calibra el rango, y del 1 de julio al 27 de diciembre se prueba con todo fijado. Los festivos se excluyen de las métricas de predicción.

| Método | WAPE en validación | WAPE en prueba |
|---|---|---|
| Mismo día de la semana anterior | 13.6 % | 13.0 % |
| **Media de cuatro semanas** (elegido) | **10.7 %** | **10.3 %** |

WAPE es el error absoluto total dividido entre la demanda total. El rango debía contener el 80 % de los valores reales y contuvo el 80.6 %, aunque de forma desigual: 84 % en R1 y 76 % en R4.

Lo que importa para operar es la decisión que resulta. Cada fila dimensiona con un valor distinto, sin límite de flota:

| Dimensionar con | Horas-ruta sobre la ocupación objetivo (85 %) | Horas-ruta con el bus lleno | Bus-horas por día |
|---|---|---|---|
| Percentil 50 | 7.6 % | 0.90 % | 238 |
| Percentil 80 | 2.2 % | 0.25 % | 255 |
| **Percentil 90** (elegido) | **0.9 %** | **0.11 %** | **266** |
| Demanda real, inalcanzable | 0 % | 0 % | 236 |

El percentil 90 cuesta un 12 % más de bus-horas que el 50 y reduce unas nueve veces las horas sobre el objetivo. Elegirlo es una **política de servicio, no un óptimo**: depende de cuánto cueste un bus de más frente a un pasajero que no puede subir.

En el 47 % de las horas-ruta el número de buses lo fija la frecuencia mínima y no la predicción. Con 26 buses, 10 de los 180 días de prueba habrían pedido una decisión humana.

`python evaluacion/evaluar.py` reproduce estas cifras y solo necesita Python.

## Por qué no usa Machine Learning ni lógica difusa

Porque todavía no hay evidencia de que mejoren la decisión. Un modelo más complejo tendría que superar a la media de cuatro semanas en la misma partición temporal, y no solo en error: también en horas saturadas y bus-horas. Con datos sintéticos esa comparación diría más del generador que del modelo.

La lógica difusa podría sustituir al paso del rango a los buses, por ejemplo para combinar demanda, incertidumbre y flota con reglas del operador. Su referencia sería la regla del percentil 90.

## Qué se probó

- `python -m unittest discover tests`: 11 pruebas del cálculo, incluida una que altera los datos posteriores al corte y comprueba que el plan no cambia.
- `node tests/e2e.mjs`: 9 pruebas contra n8n, PostgreSQL y el servicio reales, con Telegram simulado. Cubren acceso, falta de flota, correcciones no válidas, diez peticiones simultáneas, datos desactualizados, caída del servicio y aviso de deterioro. **Borra los planes de la demo.**

## Usarlo con datos propios

Se desarrolló con n8n 2.49.9 instalado en local.

1. Ejecuta [`db/schema.sql`](db/schema.sql) y carga `rutas`, `festivos` y `demanda` (pasajeros por fecha, ruta y hora). No uses `cargar-demo.sh`.
2. Cambia `evaluar.py` para leer tus datos y vuelve a calibrar. **Los factores incluidos no sirven para otra operación.**
3. Despliega `servicio/` en una red a la que llegue n8n. No tiene autenticación, así que no lo expongas a internet.
4. Importa los flujos empezando por el 4, crea las credenciales y revisa los nodos **Configuración**.
5. Ajusta la zona horaria de cada flujo (viene `America/Lima`) y elige el flujo 4 como *Error Workflow* en los otros tres.
6. Publica los cuatro.

## Limitaciones

- **No se ha probado con datos reales ni con la API real de Telegram.**
- **Los pasajeros registrados no son toda la demanda.** Si un bus pasa lleno, quien no subió no aparece. Entrenar con ese dato puede perpetuar la falta de buses.
- El rango supone que el futuro se parece al periodo de validación. Los errores de un mismo día están relacionados, así que un día malo falla en muchas horas a la vez.
- No conoce clima, eventos ni obras. El operador puede corregir por esos motivos solo cuando el plan queda pendiente.
- Cada hora se calcula por separado: no considera turnos de conductores ni el traslado de buses entre rutas.
- Los umbrales de deterioro (cobertura menor que 65 % o WAPE mayor que 18 % en 14 días) no se cruzaron nunca en validación, pero habría que fijarlos de nuevo con datos reales.
