// Respaldo en KV del borde: guarda lecturas públicas y las sirve si el origen falla. Con un KV falso.
import { expect, test } from '@jest/globals';
import { crearBorde, esRespaldable, RESPALDO_INTERVALO_MS, RESPALDO_ESCRITURAS_MAX } from '../../../infra/cloudflare/borde/src/logica.js';

function kvFalso() {
  const m = new Map();
  return {
    m, puts: 0,
    async get(k) { return m.has(k) ? m.get(k).valor : null; },
    async getWithMetadata(k) { return m.has(k) ? { value: m.get(k).valor, metadata: m.get(k).metadata } : { value: null, metadata: null }; },
    async put(k, valor, op) { this.puts += 1; m.set(k, { valor, metadata: op && op.metadata }); },
  };
}
const json = (o, extra = {}) => new Response(JSON.stringify(o), { status: 200, headers: { 'content-type': 'application/json', ...extra } });
function montar({ kv, origen }) {
  let t = 1_000_000;
  const borde = crearBorde({ fetch: async () => origen.actual(), ahora: () => t, esperar: async () => {}, cache: { match: async () => undefined, put: async () => {} } });
  const env = { ORIGENES: 'https://api.ejemplo.pe', ASSETS: { fetch: () => new Response('') }, ...(kv ? { RESPALDO: kv } : {}) };
  return { env, avanzar: ms => { t += ms; }, pedir: (ruta, init) => borde.fetch(new Request('https://llegueya.lat' + ruta, init), env, { waitUntil: p => { pendientes.push(p); } }) };
}
let pendientes = [];
const vaciar = async () => { await Promise.all(pendientes); pendientes = []; };

test('esRespaldable: solo GET público sin sesión y sin rutas de administración', () => {
  const pedido = (ruta, init) => { const r = new Request('https://x.pe' + ruta, init); return esRespaldable(r, new URL(r.url)); };
  expect(pedido('/api/v1/catalogo/lugares?limite=48')).toBe(true);
  expect(pedido('/api/v1/catalogo/lugares?limite=12')).toBe(true);
  expect(pedido('/api/v1/catalogo/mapa')).toBe(true);
  expect(pedido('/api/v1/catalogo/lugares')).toBe(false);   // sin la query exacta que pide la web
  expect(pedido('/api/v1/catalogo/lugares?limite=48&q=x')).toBe(false);
  expect(pedido('/api/v1/catalogo/lugares/abc')).toBe(false);
  expect(pedido('/api/v1/catalogo/mapa?z=' + 'a'.repeat(300))).toBe(false);
  expect(pedido('/api/v1/catalogo/lugares?limite=48', { headers: { cookie: 'otra=1; ly_session=' } })).toBe(false);   // cookie vacía también es sesión
  expect(pedido('/api/v1/catalogo/lugares?limite=48', { headers: { cookie: 'ly_session=a' } })).toBe(false);
  expect(pedido('/api/v1/catalogo/lugares?limite=48', { headers: { cookie: 'x_ly_session=a' } })).toBe(true);
  expect(pedido('/api/v1/eventos')).toBe(true);
  expect(pedido('/api/v1/catalogo/musica')).toBe(true);
  expect(pedido('/api/v1/catalogo/sonido-aviso')).toBe(true);
  expect(pedido('/api/v1/eventos/admin')).toBe(false);
  expect(pedido('/api/v1/catalogo/mapa', { method: 'POST', body: 'x' })).toBe(false);
  expect(pedido('/api/v1/comunidad/publicaciones')).toBe(false);
});

test('guarda el 200 JSON y, si el origen cae, sirve la copia con X-Respaldo-Borde', async () => {
  const kv = kvFalso();
  const origen = { actual: () => json({ items: [1, 2] }) };
  const { pedir } = montar({ kv, origen });
  const ok = await pedir('/api/v1/catalogo/lugares?limite=48');
  expect(ok.status).toBe(200);
  expect(ok.headers.get('X-Respaldo-Borde')).toBeNull();
  await vaciar();
  expect(kv.puts).toBe(1);
  origen.actual = () => new Response('{"detail":"x"}', { status: 500, headers: { 'content-type': 'application/json' } });
  const r = await pedir('/api/v1/catalogo/lugares?limite=48');
  expect(r.status).toBe(200);
  expect(r.headers.get('X-Respaldo-Borde')).toBe('KV');
  expect(await r.json()).toEqual({ items: [1, 2] });
});

test('si el origen no responde (error de red) también sirve el respaldo', async () => {
  const kv = kvFalso();
  const origen = { actual: () => json({ items: ['a'] }) };
  const { pedir } = montar({ kv, origen });
  await pedir('/api/v1/eventos');
  await vaciar();
  origen.actual = () => { throw new Error('red'); };
  const r = await pedir('/api/v1/eventos');
  expect(r.headers.get('X-Respaldo-Borde')).toBe('KV');
  expect(await r.json()).toEqual({ items: ['a'] });
});

test('sin copia guardada el fallo pasa tal cual (503 de mantenimiento)', async () => {
  const origen = { actual: () => { throw new Error('red'); } };
  const { pedir } = montar({ kv: kvFalso(), origen });
  const r = await pedir('/api/v1/catalogo/destinos');
  expect(r.status).toBe(503);
  expect(r.headers.get('X-Respaldo-Borde')).toBeNull();
});

test('escribe solo si el cuerpo cambió y máximo una vez cada 10 minutos por clave', async () => {
  const kv = kvFalso();
  let cuerpo = { v: 1 };
  const { pedir, avanzar } = montar({ kv, origen: { actual: () => json(cuerpo) } });
  await pedir('/api/v1/catalogo/mapa'); await vaciar();
  await pedir('/api/v1/catalogo/mapa'); await vaciar();
  expect(kv.puts).toBe(1);
  cuerpo = { v: 2 };
  avanzar(RESPALDO_INTERVALO_MS - 1000);
  await pedir('/api/v1/catalogo/mapa'); await vaciar();
  expect(kv.puts).toBe(1);   // cambió, pero aún no pasan 10 min
  avanzar(2000);
  await pedir('/api/v1/catalogo/mapa'); await vaciar();
  expect(kv.puts).toBe(2);   // cambió y ya pasaron
  avanzar(RESPALDO_INTERVALO_MS + 1);
  await pedir('/api/v1/catalogo/mapa'); await vaciar();
  expect(kv.puts).toBe(2);   // pasó el tiempo pero el cuerpo es igual
});

test('no respalda respuestas con sesión ni con set-cookie, y sin binding todo sigue igual', async () => {
  const kv = kvFalso();
  const { pedir } = montar({ kv, origen: { actual: () => json({ a: 1 }) } });
  await pedir('/api/v1/catalogo/lugares', { headers: { cookie: 'ly_session=zzz' } }); await vaciar();
  expect(kv.puts).toBe(0);
  const { pedir: sinKv } = montar({ origen: { actual: () => json({ a: 1 }) } });
  const r = await sinKv('/api/v1/catalogo/lugares?limite=48');
  expect(r.status).toBe(200);
  expect(await r.json()).toEqual({ a: 1 });
});

test('con set-cookie, 200 no JSON o query no permitida no se escribe en KV', async () => {
  const kv = kvFalso();
  const origen = { actual: () => json({ a: 1 }, { 'set-cookie': 'x=1' }) };
  const { pedir } = montar({ kv, origen });
  await pedir('/api/v1/catalogo/mapa'); await vaciar();
  origen.actual = () => new Response('<html></html>', { status: 200, headers: { 'content-type': 'text/html' } });
  await pedir('/api/v1/catalogo/destinos'); await vaciar();
  origen.actual = () => json({ a: 1 });
  await pedir('/api/v1/catalogo/lugares?limite=48&q=sopa'); await vaciar();
  await pedir('/api/v1/catalogo/lugares?pagina=2'); await vaciar();
  expect(kv.puts).toBe(0);
});

test('un 4xx con copia guardada pasa tal cual (no se sirve el respaldo)', async () => {
  const kv = kvFalso();
  const origen = { actual: () => json({ ok: true }) };
  const { pedir } = montar({ kv, origen });
  await pedir('/api/v1/catalogo/mapa'); await vaciar();
  origen.actual = () => new Response('{"detail":"no"}', { status: 404, headers: { 'content-type': 'application/json' } });
  const r = await pedir('/api/v1/catalogo/mapa');
  expect(r.status).toBe(404);
  expect(r.headers.get('X-Respaldo-Borde')).toBeNull();
});

test('tope global de escrituras por aislamiento', async () => {
  const kv = kvFalso();
  let n = 0;
  const { pedir, avanzar } = montar({ kv, origen: { actual: () => json({ n: n++ }) } });
  const urls = ['/api/v1/catalogo/lugares?limite=48', '/api/v1/catalogo/lugares?limite=12', '/api/v1/catalogo/mapa', '/api/v1/catalogo/destinos', '/api/v1/catalogo/musica', '/api/v1/catalogo/sonido-aviso', '/api/v1/eventos'];
  for (let i = 0; i < RESPALDO_ESCRITURAS_MAX / urls.length + 3; i++) {
    for (const u of urls) { await pedir(u); await vaciar(); }
    avanzar(RESPALDO_INTERVALO_MS + 1);
  }
  expect(kv.puts).toBe(RESPALDO_ESCRITURAS_MAX);
});
