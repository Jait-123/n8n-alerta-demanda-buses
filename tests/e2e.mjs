// Prueba de extremo a extremo contra la demo de Docker. Uso: node tests/e2e.mjs
// Borra los planes, evaluaciones y errores que haya en la demo.
import { execFileSync } from 'node:child_process';
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';

const N8N = 'http://localhost:5678';
const BASIC = `Basic ${Buffer.from('operador:demo').toString('base64')}`;
const compose = (...args) => execFileSync('docker', ['compose', ...args], { cwd: new URL('..', import.meta.url), encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] });
const ejecutar = (q) => compose('exec', '-T', 'postgres', 'psql', '-U', 'transporte', '-v', 'ON_ERROR_STOP=1', '-qAtc', q);
const sql = (q) => JSON.parse(ejecutar(`SELECT coalesce(json_agg(t), '[]') FROM (${q}) t`));
const post = (ruta, cuerpo = {}, clave = 'demo-key') => fetch(`${N8N}/webhook/${ruta}`, {
  method: 'POST', headers: { 'content-type': 'application/json', 'X-API-Key': clave }, body: JSON.stringify(cuerpo),
});
const planificar = (fecha) => post('planificar-buses', { fecha });
const plan = (id) => sql(`SELECT * FROM planes WHERE id = '${id}'`)[0];
const telegram = async (texto) => (await (await fetch('http://localhost:8080/telegram')).json()).filter((m) => m.text.includes(texto));
async function hasta(condicion, que) {
  for (let i = 0; i < 60; i++) {
    const valor = await condicion();
    if (valor) return valor;
    await new Promise((r) => setTimeout(r, 500));
  }
  assert.fail(`No ocurrió a tiempo: ${que}`);
}
async function decidir(id, decision, correcciones = '') {
  const form = new FormData();
  [id, decision, correcciones, 'Luis', ''].forEach((v, i) => form.append(`field-${i}`, v));
  const r = await fetch(`${N8N}/form/decidir-plan`, { method: 'POST', headers: { authorization: BASIC }, body: form });
  assert.equal(r.status, 200);
}

let dias; // días pasados con datos y sin festivos cerca, del más reciente al más antiguo
before(() => {
  ejecutar('TRUNCATE planes, plan_detalle, evaluaciones, errores_flujo, flota_diaria');
  dias = sql(`SELECT DISTINCT d.fecha::text FROM demanda d WHERE fecha > (SELECT max(fecha) - 90 FROM demanda)
    AND NOT EXISTS (SELECT 1 FROM festivos f WHERE f.fecha BETWEEN d.fecha - 35 AND d.fecha) ORDER BY 1 DESC`).map((f) => f.fecha);
});
after(() => { ejecutar('TRUNCATE flota_diaria'); });

test('rechaza peticiones sin clave y fechas no válidas', async () => {
  assert.equal((await post('planificar-buses', {}, 'incorrecta')).status, 403);
  for (const fecha of ['mañana', '2026-02-30', 5]) assert.equal((await planificar(fecha)).status, 400);
});

test('plan normal: se informa, y la predicción usa solo días anteriores al corte', async () => {
  const fecha = dias[0];
  ejecutar(`INSERT INTO flota_diaria VALUES ('${fecha}', 60)`);
  const r = await planificar(fecha);
  assert.equal(r.status, 201);
  const { plan_id, estado } = await r.json();
  assert.equal(estado, 'automatico');
  const distintas = sql(`SELECT d.ruta_id FROM plan_detalle d WHERE plan_id = '${plan_id}' AND abs(prediccion -
    (SELECT avg(pasajeros) FROM demanda x WHERE x.ruta_id = d.ruta_id AND x.hora = d.hora
     AND x.fecha IN (date '${fecha}' - 7, date '${fecha}' - 14, date '${fecha}' - 21, date '${fecha}' - 28))) > 0.051`);
  assert.deepEqual(distintas, []);
  assert.equal(sql(`SELECT count(*) AS n FROM plan_detalle WHERE plan_id = '${plan_id}' AND buses_finales = buses_propuestos`)[0].n, 68);
  assert.equal((await telegram(`Plan del ${fecha}</b>`)).length > 0, true);
});

test('diez peticiones simultáneas crean un solo plan y un solo aviso', async () => {
  const fecha = dias[1];
  const antes = (await telegram(fecha)).length;
  const r = await Promise.all(Array.from({ length: 10 }, () => planificar(fecha)));
  assert.deepEqual(r.map((x) => x.status).sort(), [...Array(9).fill(200), 201]);
  assert.equal((await telegram(fecha)).length, antes + 1);
  assert.equal(sql(`SELECT count(*) AS n FROM plan_detalle d JOIN planes p ON p.id = d.plan_id WHERE p.fecha = '${fecha}'`)[0].n, 68);
});

test('si la flota no alcanza, propone un reparto posible y espera la decisión', async () => {
  const fecha = dias[2];
  ejecutar(`INSERT INTO flota_diaria VALUES ('${fecha}', 12)`);
  const { plan_id, estado, motivos } = await (await planificar(fecha)).json();
  assert.equal(estado, 'pendiente');
  assert.deepEqual(motivos, ['flota_insuficiente']);
  assert.equal(sql(`SELECT max(s) AS m FROM (SELECT sum(buses_propuestos) s FROM plan_detalle WHERE plan_id = '${plan_id}' GROUP BY hora) x`)[0].m, 12);
  const [aviso] = await telegram(plan_id);
  assert.match(aviso.text, /requiere tu decisión[\s\S]*faltan \d+/);

  const propuesta = sql(`SELECT buses_propuestos AS b FROM plan_detalle WHERE plan_id = '${plan_id}' AND ruta_id = 'R1' AND hora = 7`)[0].b;
  await decidir(plan_id, 'Corregir', 'R1 7 12');          // supera la flota
  await decidir(plan_id, 'Corregir', 'R9 7 1\ncualquier'); // no existe
  await decidir(plan_id, 'Aprobar la propuesta', 'R1 7 1'); // se contradice
  assert.equal(plan(plan_id).estado, 'pendiente');
  await decidir(plan_id, 'Corregir', `R1 7 ${propuesta - 1}`);
  assert.equal(plan(plan_id).estado, 'corregido');
  await decidir(plan_id, 'Aprobar la propuesta');          // ya decidido: no lo pisa
  assert.deepEqual([plan(plan_id).estado, plan(plan_id).decidido_por], ['corregido', 'Luis']);
  const [fila] = sql(`SELECT buses_propuestos, buses_finales FROM plan_detalle WHERE plan_id = '${plan_id}' AND ruta_id = 'R1' AND hora = 7`);
  assert.deepEqual(fila, { buses_propuestos: propuesta, buses_finales: propuesta - 1 });
});

test('un festivo siempre lo decide una persona, que puede aprobar la propuesta', async () => {
  const fecha = dias[3];
  ejecutar(`INSERT INTO festivos VALUES ('${fecha}', 'Prueba')`);
  try {
    const { plan_id, motivos } = await (await planificar(fecha)).json();
    assert.ok(motivos.includes('festivo'));
    await decidir(plan_id, 'Aprobar la propuesta');
    assert.equal(plan(plan_id).estado, 'aprobado');
    assert.equal(sql(`SELECT count(*) AS n FROM plan_detalle WHERE plan_id = '${plan_id}' AND buses_finales = buses_propuestos`)[0].n, 68);
  } finally { ejecutar(`DELETE FROM festivos WHERE nombre = 'Prueba'`); }
});

test('el formulario exige usuario y contraseña', async () => {
  assert.equal((await fetch(`${N8N}/form/decidir-plan`)).status, 401);
});

test('sin datos recientes no predice: avisa y responde 409', async () => {
  const r = await planificar('2035-01-01');
  assert.equal(r.status, 409);
  assert.ok((await telegram('Sin plan para el 2035-01-01')).length);
  assert.equal(sql(`SELECT 1 FROM planes WHERE fecha = '2035-01-01'`).length, 0);
});

test('compara con lo real una sola vez y avisa si las predicciones empeoran', async () => {
  for (const fecha of dias.slice(10, 18)) assert.equal((await planificar(fecha)).status, 201);
  // Se estrecha el rango a un punto para simular una calibración que dejó de servir.
  ejecutar('UPDATE plan_detalle SET inferior = prediccion, superior = prediccion');
  const antes = (await telegram('Las predicciones empeoraron')).length;
  const primera = await (await post('evaluar-planes')).json();
  assert.ok(primera.nuevas >= 8 && primera.cobertura < 0.65, JSON.stringify(primera));
  await hasta(async () => (await telegram('Las predicciones empeoraron')).length === antes + 1, 'aviso');
  assert.equal((await (await post('evaluar-planes')).json()).nuevas, 0);
  const [e] = sql(`SELECT e.wape, (SELECT sum(abs(r.pasajeros - d.prediccion)) / sum(r.pasajeros) FROM plan_detalle d
    JOIN demanda r ON r.fecha = p.fecha AND r.ruta_id = d.ruta_id AND r.hora = d.hora WHERE d.plan_id = p.id) AS esperado
    FROM evaluaciones e JOIN planes p ON p.id = e.plan_id LIMIT 1`);
  assert.ok(Math.abs(e.wape - e.esperado) < 0.0001);
});

test('si el servicio de predicción no responde, no guarda nada y alerta', async () => {
  compose('stop', '-t', '1', 'planificador');
  try {
    assert.equal((await planificar(dias[20])).status, 500);
    const [error] = await hasta(() => { const e = sql('SELECT * FROM errores_flujo'); return e.length && e; }, 'registro del error');
    assert.equal(error.nodo, 'Predecir y dimensionar');
    await hasta(async () => (await telegram(`Ejecución: ${error.ejecucion_id}`)).length, 'alerta');
    assert.equal(sql(`SELECT 1 FROM planes WHERE fecha = '${dias[20]}'`).length, 0);
  } finally { compose('up', '-d', '--wait', 'planificador'); }
});
