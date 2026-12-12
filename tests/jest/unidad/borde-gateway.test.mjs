// Pruebas Jest del API Gateway (infra/cloudflare/borde/src/gateway.js y logica.js): rutas, límites, tamaño,
// identificador de petición, caché de fotos, cabeceras de seguridad y reintento cuando el backend despierta.
import { expect, jest, test } from '@jest/globals';
import assert from 'node:assert/strict';
import { crearBorde, resolverServicio, grupoDeLimite, limiteDeCuerpo, idDePeticion, esFotoCatalogo, crearLimitadorMemoria,
  aplicarSeguridad, rutaParaDecidir, LIMITE_JSON_BYTES, LIMITE_SUBIDA_BYTES, MENSAJE_NO_DISPONIBLE, REINTENTO_DESPIERTA_MS }
  from '../../../infra/cloudflare/borde/src/logica.js';

const igual = (a, b) => expect(a).toEqual(b);
const A = 'https://api-1.ejemplo.pe';
const env = { ORIGENES: A, BORDE_CLAVE: 'secreto', ASSETS: { fetch: () => new Response('<html>web</html>') } };
const sinEspera = async () => {};
const pedirOk = (cuerpo = '{}', cabeceras = {}, estado = 200) => {
  const llamadas = [];
  return { llamadas, pedir: async (url, init) => { llamadas.push({ url, init }); return new Response(cuerpo, { status: estado, headers: cabeceras }); } };
};
const nuevo = (extra = {}) => { const b = pedirOk(); return { ...b, borde: crearBorde({ fetch: b.pedir, esperar: sinEspera, ...extra }) }; };
const pet = (ruta, init = {}) => new Request('https://app.pe' + ruta, init);
function cacheMemoria() {
  const m = new Map();
  return { m, match: async r => (m.has(r.url) ? m.get(r.url).clone() : undefined), put: async (r, res) => { m.set(r.url, res); } };
}

// ---- 1. Enrutamiento ----
test('Tabla de rutas: cada prefijo pertenece a un servicio', () => {
  const casos = { '/api/v1/auth/entrar': 'identidad', '/api/v1/perfil/foto': 'identidad', '/api/v1/catalogo/lugares/wari': 'catalogo',
    '/api/v1/comunidad/muro': 'comunidad', '/api/v1/eventos': 'eventos', '/api/v1/publicidad/planes': 'publicidad',
    '/api/v1/recomendaciones/viajes': 'recomendaciones', '/api/v1/asistente/mensajes': 'asistente', '/api/v1/notificaciones': 'notificaciones',
    '/api/v1/admin/resumen': 'administracion', '/api/v1/pagos/izipay/ipn': 'pagos', '/api/v1/pagos/retorno': 'pagos', '/api/v1/tareas/vencimientos': 'tareas', '/api/v1/health': 'sistema', '/api/docs': 'sistema' };
  for (const [ruta, id] of Object.entries(casos)) assert.equal(resolverServicio(ruta)?.id, id, ruta);
  assert.equal(resolverServicio('/api/v1/catalogox'), null);
  assert.equal(resolverServicio('/api/v1/nada'), null);
  assert.equal(resolverServicio('/api/otra'), null);
});

test('Ruta /api desconocida: 404 JSON en el borde sin llamar al backend', async () => {
  const { borde, llamadas } = nuevo();
  const r = await borde.fetch(pet('/api/v1/inventado/x'), env);
  assert.equal(r.status, 404);
  assert.match(r.headers.get('content-type'), /application\/json/);
  assert.equal((await r.json()).ruta, '/api/v1/inventado/x');
  assert.equal(llamadas.length, 0);
});

test('Solo métodos permitidos: 405 con Allow', async () => {
  const { borde, llamadas } = nuevo();
  const r = await borde.fetch(pet('/api/v1/catalogo/lugares', { method: 'PATCH', body: '{}' }), env);
  assert.equal(r.status, 405);
  assert.equal(r.headers.get('allow'), 'GET, HEAD, POST, PUT, DELETE');
  const r2 = await borde.fetch(pet('/api/v1/health', { method: 'POST', body: '{}' }), env);
  assert.equal(r2.status, 405);
  assert.equal(r2.headers.get('allow'), 'GET, HEAD');
  const r3 = await borde.fetch(pet('/api/v1/tareas/vencimientos'), env);
  assert.equal(r3.status, 405);   // las tareas solo aceptan POST
  assert.equal(llamadas.length, 0);
  const ok = await borde.fetch(pet('/api/v1/catalogo/lugares'), env);
  assert.equal(ok.headers.get('x-llegueya-servicio'), 'catalogo');
});

// ---- 2. Límite de peticiones ----
test('Qué rutas están limitadas', () => {
  for (const r of ['entrar', 'registro', 'recuperar', 'recuperar/confirmar', 'verificar', 'reenviar', 'google'])
    assert.equal(grupoDeLimite('POST', '/api/v1/auth/' + r), 'acceso', r);
  assert.equal(grupoDeLimite('POST', '/api/v1/asistente/mensajes'), 'asistente');
  assert.equal(grupoDeLimite('POST', '/api/v1/catalogo/admin/fotos'), 'subidas');
  assert.equal(grupoDeLimite('PUT', '/api/v1/perfil/foto'), 'subidas');
  assert.equal(grupoDeLimite('POST', '/api/v1/publicidad/fotos'), 'subidas');
  assert.equal(grupoDeLimite('POST', '/api/v1/comunidad/publicaciones'), 'subidas');
  assert.equal(grupoDeLimite('GET', '/api/v1/pagos/retorno'), 'pagos');
  assert.equal(grupoDeLimite('POST', '/api/v1/pagos/simulador'), 'pagos');
  assert.equal(grupoDeLimite('POST', '/api/v1/pagos/simulador/decision'), 'pagos');
  assert.equal(grupoDeLimite('POST', '/api/v1/pagos/izipay/ipn'), null);   // Izipay reintenta: sin límite
  assert.equal(grupoDeLimite('GET', '/api/v1/auth/me'), null);
  assert.equal(grupoDeLimite('GET', '/api/v1/auth/entrar'), null);
  assert.equal(grupoDeLimite('POST', '/api/v1/comunidad/likes'), null);
});

test('Respaldo en memoria: 429 con Retry-After al pasar el límite, por IP, y se libera con el tiempo', async () => {
  let reloj = 0;
  const { borde, llamadas } = nuevo({ ahora: () => reloj });
  const login = ip => pet('/api/v1/auth/entrar', { method: 'POST', body: '{}', headers: { 'cf-connecting-ip': ip } });
  for (let i = 0; i < 10; i++) assert.equal((await borde.fetch(login('1.1.1.1'), env)).status, 200);
  reloj = 20_000;
  const r = await borde.fetch(login('1.1.1.1'), env);
  assert.equal(r.status, 429);
  assert.equal(r.headers.get('retry-after'), '40');
  assert.match((await r.json()).detail, /Demasiadas/);
  assert.equal(llamadas.length, 10);                                              // la 11.ª no llegó al backend
  assert.equal((await borde.fetch(login('2.2.2.2'), env)).status, 200);           // otra IP no se ve afectada
  assert.equal((await borde.fetch(pet('/api/v1/auth/me', { headers: { 'cf-connecting-ip': '1.1.1.1' } }), env)).status, 200);   // rutas no sensibles, libres
  reloj = 61_000;
  assert.equal((await borde.fetch(login('1.1.1.1'), env)).status, 200);          // ventana nueva
});

test('Pagos: la IPN de Izipay pasa sin límite; retorno y simulador sí se limitan; solo GET/POST', async () => {
  const { borde, llamadas } = nuevo();
  const ipn = () => pet('/api/v1/pagos/izipay/ipn', { method: 'POST', body: 'vads_order_id=x', headers: { 'content-type': 'application/x-www-form-urlencoded', 'cf-connecting-ip': '5.5.5.5' } });
  for (let i = 0; i < 60; i++) assert.equal((await borde.fetch(ipn(), env)).status, 200);
  assert.equal(llamadas.length, 60);
  const retorno = () => pet('/api/v1/pagos/retorno?vads_order_id=x', { headers: { 'cf-connecting-ip': '6.6.6.6' } });
  for (let i = 0; i < 30; i++) assert.equal((await borde.fetch(retorno(), env)).status, 200);
  assert.equal((await borde.fetch(retorno(), env)).status, 429);
  assert.equal((await borde.fetch(pet('/api/v1/pagos/retorno', { method: 'DELETE' }), env)).status, 405);
});

test('Con binding Rate Limiting: usa su veredicto, la clave lleva grupo e IP y si falla no bloquea', async () => {
  const claves = [];
  let permitir = true;
  const binding = { limit: async ({ key }) => { claves.push(key); return { success: permitir }; } };
  const { borde, llamadas } = nuevo();
  const e = { ...env, LIMITE_ASISTENTE: binding };
  const msg = () => pet('/api/v1/asistente/mensajes', { method: 'POST', body: '{}', headers: { 'cf-connecting-ip': '9.9.9.9' } });
  assert.equal((await borde.fetch(msg(), e)).status, 200);
  assert.equal(claves[0], 'asistente:9.9.9.9');
  permitir = false;
  const r = await borde.fetch(msg(), e);
  assert.equal(r.status, 429);
  assert.equal(r.headers.get('retry-after'), '60');
  assert.equal(llamadas.length, 1);
  const roto = { ...env, LIMITE_ASISTENTE: { limit: async () => { throw new Error('caído'); } } };
  assert.equal((await borde.fetch(msg(), roto)).status, 200);
});

test('Limitador en memoria: ventanas independientes por clave', () => {
  let t = 0;
  const l = crearLimitadorMemoria(() => t);
  assert.equal(l.revisar('a', 1, 10).ok, true);
  assert.equal(l.revisar('a', 1, 10).ok, false);
  assert.equal(l.revisar('b', 1, 10).ok, true);
});

// ---- 3. Tamaño del cuerpo ----
test('Límite de tamaño: 64 KB en JSON y 6 MB en subidas de foto, rechazo 413 en el borde', async () => {
  assert.equal(limiteDeCuerpo('POST', '/api/v1/comunidad/likes'), LIMITE_JSON_BYTES);
  assert.equal(limiteDeCuerpo('PUT', '/api/v1/perfil/foto'), LIMITE_SUBIDA_BYTES);
  const { borde, llamadas } = nuevo();
  const con = (ruta, metodo, bytes) => pet(ruta, { method: metodo, body: 'x', headers: { 'content-length': String(bytes) } });
  assert.equal((await borde.fetch(con('/api/v1/comunidad/likes', 'POST', 64 * 1024 + 1), env)).status, 413);
  assert.equal((await borde.fetch(con('/api/v1/comunidad/likes', 'POST', 64 * 1024), env)).status, 200);
  assert.equal((await borde.fetch(con('/api/v1/perfil/foto', 'PUT', 6 * 1024 * 1024 + 1), env)).status, 413);
  assert.equal((await borde.fetch(con('/api/v1/perfil/foto', 'PUT', 5 * 1024 * 1024), env)).status, 200);
  assert.equal((await borde.fetch(con('/api/v1/catalogo/admin/fotos', 'POST', 7_000_000), env)).status, 413);
  // Música de bienvenida: hasta 20 MB (+ margen del multipart); pasa de 6 MB pero no de 21 MB.
  assert.equal((await borde.fetch(con('/api/v1/catalogo/admin/musica', 'POST', 15_000_000), env)).status, 200);
  assert.equal((await borde.fetch(con('/api/v1/catalogo/admin/musica', 'POST', 22 * 1024 * 1024), env)).status, 413);
  assert.equal(llamadas.length, 3);
  const r = await borde.fetch(con('/api/v1/comunidad/likes', 'POST', 100_000), env);
  assert.match((await r.json()).detail, /supera el máximo/);
});

// ---- 4. X-Request-Id y Server-Timing ----
test('X-Request-Id: se genera, se conserva si es válido, se reenvía al backend y vuelve al cliente', async () => {
  assert.equal(idDePeticion('abc', () => 'nuevo-generado'), 'nuevo-generado');
  assert.equal(idDePeticion('id-valido-1234', () => 'x'), 'id-valido-1234');
  assert.equal(idDePeticion('con espacios y <html>', () => 'seguro-0001'), 'seguro-0001');
  const { borde, llamadas } = nuevo({ generarId: () => 'gen-0000-0001' });
  const r = await borde.fetch(pet('/api/v1/eventos'), env);
  assert.equal(r.headers.get('x-request-id'), 'gen-0000-0001');
  assert.equal(llamadas[0].init.headers.get('x-request-id'), 'gen-0000-0001');
  const r2 = await borde.fetch(pet('/api/v1/eventos', { headers: { 'x-request-id': 'cliente-12345' } }), env);
  assert.equal(r2.headers.get('x-request-id'), 'cliente-12345');
  assert.equal(llamadas[1].init.headers.get('x-request-id'), 'cliente-12345');
  // También en respuestas propias del borde (404, 429, salud).
  assert.equal((await borde.fetch(pet('/api/v1/nada'), env)).headers.get('x-request-id'), 'gen-0000-0001');
  assert.equal((await borde.fetch(pet('/__borde/salud'), env)).headers.get('x-request-id'), 'gen-0000-0001');
});

test('Server-Timing con el tiempo del borde y del origen', async () => {
  let reloj = 0;
  const pedir = async () => { reloj += 42; return new Response('{}'); };
  const borde = crearBorde({ fetch: pedir, ahora: () => reloj, esperar: sinEspera });
  const r = await borde.fetch(pet('/api/v1/eventos'), env);
  assert.equal(r.headers.get('server-timing'), 'borde;dur=42, origen;dur=42');
  assert.match((await borde.fetch(pet('/api/v1/nada'), env)).headers.get('server-timing'), /^borde;dur=\d+$/);
});

// ---- 5. Caché de fotos del catálogo ----
const FOTO = '/api/v1/catalogo/fotos/abc123.jpg';
const cabFoto = { 'cache-control': 'public, max-age=86400', 'content-type': 'image/jpeg' };

test('Fotos públicas del catálogo: MISS, luego HIT sin llamar al backend, incluso con sesión', async () => {
  const cache = cacheMemoria();
  const { pedir, llamadas } = pedirOk('IMG', cabFoto);
  const borde = crearBorde({ fetch: pedir, cache, esperar: sinEspera });
  assert.ok(esFotoCatalogo('GET', FOTO));
  assert.ok(!esFotoCatalogo('GET', '/api/v1/catalogo/fotos/'));
  assert.ok(!esFotoCatalogo('POST', FOTO));
  const r1 = await borde.fetch(pet(FOTO), env);
  assert.equal(r1.headers.get('x-cache-borde'), 'MISS');
  const r2 = await borde.fetch(pet(FOTO, { headers: { cookie: 'ly_session=s' } }), env);   // la clave no incluye cookies
  assert.equal(r2.headers.get('x-cache-borde'), 'HIT');
  assert.equal(await r2.text(), 'IMG');
  assert.equal(llamadas.length, 1);
});

test('Nunca se cachea lo privado, con Set-Cookie, parcial o que no es foto pública', async () => {
  for (const cab of [{ 'cache-control': 'private, max-age=60' }, { 'cache-control': 'no-store' }, { ...cabFoto, 'set-cookie': 'a=1' }]) {
    const cache = cacheMemoria();
    const { pedir } = pedirOk('IMG', cab);
    await crearBorde({ fetch: pedir, cache, esperar: sinEspera }).fetch(pet(FOTO), env);
    assert.equal(cache.m.size, 0);
  }
  const cache = cacheMemoria();
  const { pedir, llamadas } = pedirOk('IMG', cabFoto);
  const borde = crearBorde({ fetch: pedir, cache, esperar: sinEspera });
  await borde.fetch(pet(FOTO, { headers: { range: 'bytes=0-9' } }), env);
  await borde.fetch(pet('/api/v1/comunidad/fotos/x1', { headers: {} }), env);
  assert.equal(cache.m.size, 0);
  assert.equal(llamadas.length, 2);
  // Los GET del catálogo con sesión siguen sin pasar por la caché compartida.
  await borde.fetch(pet('/api/v1/catalogo/lugares', { headers: { cookie: 'ly_session=s' } }), env);
  assert.equal(cache.m.size, 0);
});

// ---- 5b. Caché de la música de bienvenida ----
test('Música de bienvenida: se guarda entera sin Range y los Range salen de la caché', async () => {
  const { esMusicaCatalogo } = await import('../../../infra/cloudflare/borde/src/logica.js');
  const MUS = '/api/v1/catalogo/musica/' + 'a'.repeat(32) + '.mp3';
  assert.ok(esMusicaCatalogo('GET', MUS));
  assert.ok(!esMusicaCatalogo('GET', '/api/v1/catalogo/musica'));
  assert.ok(!esMusicaCatalogo('GET', '/api/v1/catalogo/musica/'));
  assert.ok(!esMusicaCatalogo('POST', MUS));
  const cache = cacheMemoria();
  const vistos = [];
  const pedir = async (url, init) => { vistos.push(new Headers(init.headers).get('range')); return new Response('AUDIO', { status: 200, headers: { 'cache-control': 'public, max-age=31536000, immutable', 'content-type': 'audio/mpeg' } }); };
  const borde = crearBorde({ fetch: pedir, cache, esperar: sinEspera });
  const r1 = await borde.fetch(pet(MUS, { headers: { range: 'bytes=0-' } }), env);   // el primer Range llega con la caché vacía
  assert.equal(r1.headers.get('x-cache-borde'), 'MISS');
  assert.deepEqual(vistos, [null]);                                                   // al origen se pidió SIN Range
  assert.equal(cache.m.size, 1);
  const r2 = await borde.fetch(pet(MUS, { headers: { range: 'bytes=2-3' } }), env);
  assert.equal(r2.headers.get('x-cache-borde'), 'HIT');
  const r3 = await borde.fetch(pet(MUS), env);
  assert.equal(r3.headers.get('x-cache-borde'), 'HIT');
  assert.equal(vistos.length, 1);
});

// ---- 6. Cabeceras de seguridad ----
test('Cabeceras de seguridad: se completan las que faltan y se conservan las del backend (sin duplicar)', async () => {
  const csp = "default-src 'self'; connect-src 'self'";
  const { pedir } = pedirOk('{}', { 'x-content-type-options': 'nosniff', 'strict-transport-security': 'max-age=1; includeSubDomains', 'content-security-policy': csp,
    'permissions-policy': 'camera=()', 'referrer-policy': 'no-referrer' });
  const r = await crearBorde({ fetch: pedir, esperar: sinEspera }).fetch(pet('/api/v1/eventos'), env);
  assert.equal(r.headers.get('content-security-policy'), csp);
  assert.equal(r.headers.get('x-content-type-options'), 'nosniff');           // sin «nosniff, nosniff»
  assert.equal(r.headers.get('strict-transport-security'), 'max-age=1; includeSubDomains');   // no se debilita
  assert.equal(r.headers.get('permissions-policy'), 'camera=()');
  assert.equal(r.headers.get('referrer-policy'), 'no-referrer');              // callback OAuth, más estricto
  assert.equal(r.headers.get('x-frame-options'), 'DENY');                     // faltaba: lo añade el borde
  // Backend sin ninguna: el borde pone todas.
  const { pedir: p2 } = pedirOk();
  const r2 = await crearBorde({ fetch: p2, esperar: sinEspera }).fetch(pet('/api/v1/eventos'), env);
  assert.equal(r2.headers.get('strict-transport-security'), 'max-age=31536000');
  assert.equal(r2.headers.get('permissions-policy'), 'geolocation=(self)');
  assert.equal(r2.headers.get('referrer-policy'), 'strict-origin-when-cross-origin');
  assert.equal(r2.headers.get('x-content-type-options'), 'nosniff');
  // Respuestas propias del borde sin CSP reciben una mínima.
  const n = await crearBorde({ esperar: sinEspera }).fetch(pet('/api/v1/nada'), env);
  assert.match(n.headers.get('content-security-policy'), /default-src 'none'/);
  const h = new Headers();
  aplicarSeguridad(h);
  assert.equal(h.has('content-security-policy'), false);
});

// ---- 7. Backend dormido ----
const dormido = () => new Response('Not Found', { status: 404, headers: { 'x-render-routing': 'no-server' } });

test('GET con backend dormido: un único reintento tras esperar y se recupera', async () => {
  let n = 0;
  const esperas = [];
  const pedir = async () => (++n === 1 ? dormido() : new Response('{"ok":1}'));
  const borde = crearBorde({ fetch: pedir, esperar: async ms => { esperas.push(ms); } });
  const r = await borde.fetch(pet('/api/v1/eventos'), env);
  assert.equal(r.status, 200);
  assert.deepEqual(esperas, [REINTENTO_DESPIERTA_MS]);
  assert.equal(n, 2);
});

test('GET con backend que sigue dormido: 503 JSON claro con Retry-After y solo 2 intentos', async () => {
  let n = 0;
  const borde = crearBorde({ fetch: async () => { n++; return dormido(); }, esperar: sinEspera });
  const r = await borde.fetch(pet('/api/v1/eventos'), env);
  assert.equal(r.status, 503);
  assert.equal(r.headers.get('retry-after'), '15');
  igual(await r.json(), { detail: 'El servidor está despertando, intenta en unos segundos', mantenimiento: true });
  assert.equal(MENSAJE_NO_DISPONIBLE, 'El servidor está despertando, intenta en unos segundos');
  assert.equal(n, 2);
});

test('Escrituras no se reintentan; un GET lento (timeout) tampoco', async () => {
  let n = 0;
  const esperas = [];
  const b1 = crearBorde({ fetch: async () => { n++; return dormido(); }, esperar: async ms => esperas.push(ms) });
  const r = await b1.fetch(pet('/api/v1/comunidad/likes', { method: 'POST', body: '{}' }), env);
  assert.equal(r.status, 503);
  assert.equal(n, 1);
  assert.equal(esperas.length, 0);
  let reloj = 0;
  const lento = async () => { reloj += 75_000; throw Object.assign(new Error('t'), { name: 'TimeoutError' }); };
  const b2 = crearBorde({ fetch: lento, ahora: () => reloj, esperar: async ms => esperas.push(ms) });
  assert.equal((await b2.fetch(pet('/api/v1/eventos'), env)).status, 503);
  assert.equal(esperas.length, 0);
});

// ---- Revisión: %-codificación, cuerpos sin Content-Length y callback OAuth ----
test('Las rutas con %-códigos no esquivan límites, tamaño ni caché; se reenvía la ruta original', async () => {
  let reloj = 0;
  const { borde, llamadas } = nuevo({ ahora: () => reloj });
  const login = () => pet('/api/v1/auth/%65ntrar', { method: 'POST', body: '{}', headers: { 'cf-connecting-ip': '5.5.5.5' } });
  for (let i = 0; i < 10; i++) assert.equal((await borde.fetch(login(), env)).status, 200);
  assert.equal((await borde.fetch(login(), env)).status, 429);
  assert.equal(llamadas[0].url, `${A}/api/v1/auth/%65ntrar`);                       // el backend recibe lo que mandó el cliente
  const msg = () => pet('/api/v1/asistente/%6Densajes', { method: 'POST', body: '{}', headers: { 'cf-connecting-ip': '5.5.5.5' } });
  for (let i = 0; i < 20; i++) assert.equal((await borde.fetch(msg(), env)).status, 200);
  assert.equal((await borde.fetch(msg(), env)).status, 429);
  // Subida con %66oto: tope de subida (no el de JSON) y límite del grupo «subidas».
  const sube = pet('/api/v1/perfil/%66oto', { method: 'PUT', body: 'x', headers: { 'content-length': '5000000' } });
  assert.equal((await borde.fetch(sube, env)).status, 200);
  assert.equal((await borde.fetch(pet('/api/v1/perfil/%66oto', { method: 'PUT', body: 'x', headers: { 'content-length': '7000000' } }), env)).status, 413);
  // Barras repetidas o finales tampoco cambian el grupo.
  assert.equal(grupoDeLimite('POST', rutaParaDecidir('/api/v1/auth//entrar/')), 'acceso');
  assert.equal(rutaParaDecidir('/api/v1/auth%2Fentrar'), '/api/v1/auth/entrar');
  // Foto del catálogo con %66otos: se cachea igual.
  const cache = cacheMemoria();
  const f = pedirOk('IMG', cabFoto);
  const b2 = crearBorde({ fetch: f.pedir, cache, esperar: sinEspera });
  await b2.fetch(pet('/api/v1/catalogo/%66otos/abc.jpg'), env);
  assert.equal(cache.m.size, 1);
  // Mal codificada: 400 JSON sin llegar al backend.
  const n = llamadas.length;
  const r = await borde.fetch(pet('/api/v1/auth/%E0%A4%A'), env);
  assert.equal(r.status, 400);
  assert.equal(llamadas.length, n);
});

const trozos = (n, bytes) => new ReadableStream({ start(c) { for (let i = 0; i < n; i++) c.enqueue(new Uint8Array(bytes)); c.close(); } });
const streaming = (ruta, metodo, n, bytes) => pet(ruta, { method: metodo, body: trozos(n, bytes), duplex: 'half' });
const leerTodo = async (init) => { let t = 0; for await (const c of init.body) t += c.byteLength; return t; };

test('Cuerpo sin Content-Length (chunked): el tope se aplica contando bytes, 413 y el backend no queda «caído»', async () => {
  const llamadas = [];
  const pedir = async (url, init) => { llamadas.push(url); await leerTodo(init); return new Response('{}'); };
  const borde = crearBorde({ fetch: pedir, esperar: sinEspera });
  const grande = streaming('/api/v1/comunidad/likes', 'POST', 3, 30_000);          // 90 KB > 64 KB
  assert.equal(grande.headers.get('content-length'), null);
  const r = await borde.fetch(grande, env);
  assert.equal(r.status, 413);
  assert.match((await r.json()).detail, /supera el máximo/);
  igual(await (await borde.fetch(pet('/__borde/salud'), env)).json(), { estado: 'ok' });
  assert.equal((await borde.fetch(streaming('/api/v1/comunidad/likes', 'POST', 2, 30_000), env)).status, 200);   // 60 KB pasa
  // Subida: 7 MB en trozos de 1 MB se corta; 5 MB pasa.
  assert.equal((await borde.fetch(streaming('/api/v1/perfil/foto', 'PUT', 7, 1024 * 1024), env)).status, 413);
  assert.equal((await borde.fetch(streaming('/api/v1/perfil/foto', 'PUT', 5, 1024 * 1024), env)).status, 200);
});

test('GET /auth/callback consume el code de OAuth: nunca se reintenta ni cambia de backend', async () => {
  let n = 0;
  const esperas = [];
  const borde = crearBorde({ fetch: async () => { n++; return dormido(); }, esperar: async ms => esperas.push(ms), azar: () => 0 });
  const r = await borde.fetch(pet('/api/v1/auth/callback?code=1'), { ...env, ORIGENES: A + ',https://api-2.ejemplo.pe' });
  assert.equal(r.status, 503);
  assert.equal(n, 1);
  assert.equal(esperas.length, 0);
  // La variante codificada tampoco.
  n = 0;
  await borde.fetch(pet('/api/v1/auth/%63allback?code=1'), env);
  assert.equal(n, 1);
});

// ---- Cron Trigger: mantener despierto el backend ----
test('scheduled: GET /api/v1/health a cada origen con la firma, usando waitUntil', async () => {
  const llamadas = [];
  const pedir = async (url, init) => { llamadas.push({ url, init }); return new Response('{}'); };
  const logs = jest.spyOn(console, 'log').mockImplementation(() => {});
  const borde = crearBorde({ fetch: pedir, esperar: sinEspera });
  const pendientes = [];
  await borde.scheduled({ cron: '*/10 * * * *' }, { ...env, ORIGENES: `${A}, https://api-2.ejemplo.pe/` }, { waitUntil: p => pendientes.push(p) });
  assert.equal(pendientes.length, 1);
  await Promise.all(pendientes);
  assert.deepEqual(llamadas.map(l => l.url).sort(), [`${A}/api/v1/health`, 'https://api-2.ejemplo.pe/api/v1/health']);
  for (const l of llamadas) {
    assert.equal(l.init.method, 'GET');
    assert.equal(l.init.headers['X-LlegueYa-Borde'], 'secreto');
    assert.ok(l.init.signal instanceof AbortSignal);
  }
  const texto = logs.mock.calls.map(c => c.join(' ')).join('\n');
  assert.match(texto, /backend 1: 200/);
  assert.ok(!texto.includes('secreto'));
  logs.mockRestore();
});

test('scheduled: tolera errores y caídas, no reintenta y no rompe el fetch', async () => {
  let n = 0;
  const logs = jest.spyOn(console, 'log').mockImplementation(() => {});
  const pedir = async (url) => { n++; if (url.startsWith(A)) throw Object.assign(new Error('clave secreto filtrada'), { name: 'TimeoutError' }); return dormido(); };
  const borde = crearBorde({ fetch: pedir, esperar: sinEspera });
  await borde.scheduled({}, { ...env, ORIGENES: `${A},https://api-2.ejemplo.pe` }, undefined);   // sin ctx: espera directamente
  assert.equal(n, 2);                                                                              // un intento por origen
  const texto = logs.mock.calls.map(c => c.join(' ')).join('\n');
  assert.match(texto, /backend 1: error \(TimeoutError\)/);
  assert.match(texto, /backend 2: 404/);
  assert.ok(!texto.includes('secreto filtrada'));
  logs.mockRestore();
  await borde.scheduled({}, { ...env, ORIGENES: '' }, {});                                         // sin backends: no hace nada
  assert.equal(n, 2);
  const b = nuevo();
  assert.equal((await b.borde.fetch(pet('/api/v1/eventos'), env)).status, 200);                    // el fetch sigue igual
});

test('Valores por defecto: fetch global, reloj, identificador y espera reales (sin inyecciones)', async () => {
  const antes = { fetch: globalThis.fetch, setTimeout: globalThis.setTimeout };
  let n = 0;
  globalThis.fetch = async () => (++n === 1 ? dormido() : new Response('{"ok":1}'));
  globalThis.setTimeout = (f) => { f(); return 0; };   // la espera de 5 s del reintento no debe durar de verdad
  try {
    const r = await crearBorde().fetch(pet('/api/v1/eventos'), env);
    assert.equal(r.status, 200);
    assert.equal(n, 2);
    assert.match(r.headers.get('x-request-id'), /^[0-9a-f-]{36}$/);
    assert.ok(r.headers.get('server-timing').startsWith('borde;dur='));
    await crearBorde().scheduled({}, env, undefined);   // calentar con el fetch global
    assert.equal(n, 3);
  } finally {
    globalThis.fetch = antes.fetch; globalThis.setTimeout = antes.setTimeout;
  }
});
