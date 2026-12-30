// Telegram simulado para la demo y las pruebas: guarda y muestra los mensajes en vez de enviarlos.
import { createServer } from 'node:http';

const enviados = []; // visibles en GET /telegram

createServer(async (req, res) => {
  let crudo = '';
  for await (const parte of req) crudo += parte;
  let respuesta = [404, { ok: false, description: 'Not Found' }];
  if (req.method === 'GET' && req.url === '/telegram') respuesta = [200, enviados];
  if (req.method === 'POST' && /^\/bot[^/]+\/sendMessage$/.test(req.url)) {
    const mensaje = JSON.parse(crudo);
    if (mensaje.text.length > 4096) {
      respuesta = [400, { ok: false, description: 'Bad Request: message is too long' }]; // límite de la API real
    } else {
      enviados.push(mensaje);
      console.log(`\n--- Telegram (${mensaje.chat_id}) ---\n${mensaje.text}`);
      respuesta = [200, { ok: true, result: { message_id: enviados.length } }];
    }
  }
  res.writeHead(respuesta[0], { 'content-type': 'application/json' });
  res.end(JSON.stringify(respuesta[1]));
}).listen(8080, () => console.log('Telegram simulado en :8080'));
