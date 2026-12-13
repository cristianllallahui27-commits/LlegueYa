// Segundo origen de respaldo (ORIGENES_RESPALDO): solo recibe tráfico si el principal falla. Sin Cloudflare: fetch simulado.
import { expect, jest, test } from '@jest/globals';
import { crearBorde, listarRespaldos, ordenDeIntento, TIMEOUT_RESPALDO_MS } from '../../../infra/cloudflare/borde/src/logica.js';

const P = 'https://principal.ejemplo.pe', R = 'https://respaldo.ejemplo.pe';
const env = { ORIGENES: P, ORIGENES_RESPALDO: R, BORDE_CLAVE: 'secreto', ASSETS: { fetch: () => new Response('') } };
const sinEspera = async () => {};
const pet = (ruta, init) => new Request('https://llegueya.lat' + ruta, init);
const ok = () => new Response('{"ok":true}', { status: 200, headers: { 'content-type': 'application/json' } });
const render503 = () => new Response('Service Unavailable', { status: 503, headers: { 'content-type': 'text/plain' } });

function montar(porOrigen) {
  const llamadas = [];
  const pedir = async (url, init) => {
    const origen = new URL(url).origin;
    llamadas.push({ origen, url, init });
    const r = porOrigen[origen];
    if (r instanceof Error) throw r;
    return r();
  };
  return { llamadas, borde: crearBorde({ fetch: pedir, esperar: sinEspera, azar: () => 0 }) };
}

test('tráfico normal: va al principal y nunca al respaldo', async () => {
  const { borde, llamadas } = montar({ [P]: ok, [R]: ok });
  for (let i = 0; i < 5; i++) {
    const r = await borde.fetch(pet('/api/v1/eventos'), env);
    expect(r.status).toBe(200);
    expect(r.headers.get('X-LlegueYa-Backend')).toBe('1');
  }
  expect(llamadas.every(l => l.origen === P)).toBe(true);
});

test('principal con 5xx de Render: el GET pasa al respaldo y lo marca', async () => {
  const { borde, llamadas } = montar({ [P]: render503, [R]: ok });
  const r = await borde.fetch(pet('/api/v1/eventos'), env);
  expect(r.status).toBe(200);
  expect(r.headers.get('X-LlegueYa-Backend')).toBe('respaldo');
  expect(llamadas.map(l => l.origen)).toEqual([P, R]);
});

test('principal con error de red o timeout: pasa al respaldo, con espera larga solo en el respaldo', async () => {
  for (const fallo of [new TypeError('red'), Object.assign(new Error('t'), { name: 'TimeoutError' })]) {
    const { borde, llamadas } = montar({ [P]: fallo, [R]: ok });
    const r = await borde.fetch(pet('/api/v1/eventos'), env);
    expect(r.headers.get('X-LlegueYa-Backend')).toBe('respaldo');
    expect(llamadas.map(l => l.origen)).toEqual([P, R]);
    expect(llamadas[1].init.signal).toBeInstanceOf(AbortSignal);
  }
});

test('el timeout del respaldo es de 75 s y el del principal baja a 30 s (GET público) cuando hay respaldo', async () => {
  const espiar = jest.spyOn(AbortSignal, 'timeout');
  const { borde } = montar({ [P]: render503, [R]: ok });
  await borde.fetch(pet('/api/v1/eventos'), env);
  expect(espiar.mock.calls.map(c => c[0])).toEqual([30_000, TIMEOUT_RESPALDO_MS]);
  expect(TIMEOUT_RESPALDO_MS).toBe(75_000);
  espiar.mockClear();
  await borde.fetch(escritura('/api/v1/auth/entrar'), env);
  expect(espiar.mock.calls[0][0]).toBe(75_000);   // las escrituras conservan el timeout largo
  espiar.mockRestore();
});

const escritura = (ruta = '/api/v1/comunidad/publicaciones', cookie) => pet(ruta, { method: 'POST', body: '{}', headers: { 'content-length': '2', ...(cookie ? { cookie } : {}) } });

test('con el principal pausado, un GET público va directo al respaldo', async () => {
  const { borde, llamadas } = montar({ [P]: render503, [R]: ok });
  await borde.fetch(pet('/api/v1/eventos'), env);
  llamadas.length = 0;
  const r = await borde.fetch(pet('/api/v1/eventos'), env);
  expect(r.headers.get('X-LlegueYa-Backend')).toBe('respaldo');
  expect(llamadas.map(l => l.origen)).toEqual([R]);
});

test('POST con el principal pausado va al principal, nunca al respaldo', async () => {
  const { borde, llamadas } = montar({ [P]: render503, [R]: ok });
  await borde.fetch(pet('/api/v1/eventos'), env);   // pausa el principal
  llamadas.length = 0;
  for (const ruta of ['/api/v1/comunidad/publicaciones', '/api/v1/auth/entrar']) await borde.fetch(escritura(ruta), env);
  expect(llamadas.map(l => l.origen)).toEqual([P, P]);
});

test('GET con sesión (o callback OAuth) no va al respaldo; GET sin sesión sí', async () => {
  const { borde, llamadas } = montar({ [P]: render503, [R]: ok });
  const con = await borde.fetch(pet('/api/v1/perfil', { headers: { cookie: 'ly_session=abc' } }), env);
  expect(con.status).toBe(503);
  const vacia = await borde.fetch(pet('/api/v1/perfil', { headers: { cookie: 'ly_session=' } }), env);
  expect(vacia.status).toBe(503);
  await borde.fetch(pet('/api/v1/auth/callback?code=1'), env);
  expect(llamadas.every(l => l.origen === P)).toBe(true);
  const sin = await borde.fetch(pet('/api/v1/eventos', { headers: { cookie: 'otra=1' } }), env);
  expect(sin.headers.get('X-LlegueYa-Backend')).toBe('respaldo');
});

test('respaldo con 404 no-server: se reintenta el principal y, si ya volvió, no hay 503', async () => {
  let t = 1_000_000, n = 0;
  const llamadas = [];
  const pedir = async (url) => {
    const origen = new URL(url).origin;
    llamadas.push(origen);
    if (origen === R) return new Response('', { status: 404, headers: { 'x-render-routing': 'no-server' } });
    n++;
    if (n === 1) { t += 30_000; return render503(); }   // el principal falla tras agotar 30 s
    return ok();
  };
  const borde = crearBorde({ fetch: pedir, ahora: () => t, esperar: async () => {}, azar: () => 0 });
  const r = await borde.fetch(pet('/api/v1/eventos'), env);
  expect(r.status).toBe(200);
  expect(r.headers.get('X-LlegueYa-Backend')).toBe('1');
  expect(llamadas).toEqual([P, R, P]);
});

test('el timeout de 30 s del principal solo aplica a GET sin sesión y con el respaldo vivo', async () => {
  const espiar = jest.spyOn(AbortSignal, 'timeout');
  const { borde } = montar({ [P]: ok, [R]: ok });
  await borde.fetch(pet('/api/v1/eventos'), env);
  await borde.fetch(pet('/api/v1/eventos', { headers: { cookie: 'ly_session=a' } }), env);
  expect(espiar.mock.calls.map(c => c[0])).toEqual([30_000, 75_000]);
  espiar.mockClear();
  // Con el respaldo marcado caído, el principal vuelve al timeout normal.
  const m = montar({ [P]: render503, [R]: () => new Response('', { status: 404, headers: { 'x-render-routing': 'no-server' } }) });
  await m.borde.fetch(pet('/api/v1/eventos'), env);   // marca ambos caídos
  espiar.mockClear();
  await m.borde.fetch(pet('/api/v1/eventos'), env);
  expect(espiar.mock.calls[0][0]).toBe(75_000);
  espiar.mockRestore();
});

test('si fallan principal y respaldo: 503 de mantenimiento', async () => {
  const { borde } = montar({ [P]: render503, [R]: render503 });
  const r = await borde.fetch(pet('/api/v1/eventos'), env);
  expect(r.status).toBe(503);
  expect((await r.json()).mantenimiento).toBe(true);
});

test('una escritura que falla en el principal no va al respaldo', async () => {
  const { borde, llamadas } = montar({ [P]: new TypeError('red'), [R]: ok });
  const r = await borde.fetch(escritura(), env);
  expect(r.status).toBe(503);
  expect(llamadas.map(l => l.origen)).toEqual([P]);
});

test('el cron (scheduled) solo llama al principal, nunca al respaldo', async () => {
  const llamadas = [];
  const logs = jest.spyOn(console, 'log').mockImplementation(() => {});
  const borde = crearBorde({ fetch: async (url) => { llamadas.push(url); return new Response('{}'); }, esperar: sinEspera });
  await borde.scheduled({}, env, undefined);
  expect(llamadas).toEqual([`${P}/api/v1/health`]);
  logs.mockRestore();
});

test('respaldo vacío, ausente o repetido: comportamiento idéntico al de hoy', async () => {
  for (const extra of [{ ORIGENES_RESPALDO: '' }, { ORIGENES_RESPALDO: undefined }, { ORIGENES_RESPALDO: P }]) {
    const { borde, llamadas } = montar({ [P]: render503 });
    const r = await borde.fetch(pet('/api/v1/eventos'), { ...env, ...extra });
    expect(r.status).toBe(503);
    expect(llamadas.every(l => l.origen === P)).toBe(true);
  }
  expect(listarRespaldos({ ORIGENES: P, ORIGENES_RESPALDO: `${P}, ${R}/, ${R}` })).toEqual([R]);
  expect(ordenDeIntento([P], 's', new Map(), 0, () => 0, [])).toEqual([P]);
});

test('ordenDeIntento: activos vivos, respaldos vivos, activos caídos, respaldos caídos', () => {
  const caidos = new Map([[P, 100]]);
  expect(ordenDeIntento([P], null, caidos, 0, () => 0, [R])).toEqual([R, P]);
  expect(ordenDeIntento([P], null, new Map(), 0, () => 0, [R])).toEqual([P, R]);
  expect(ordenDeIntento([P], null, new Map([[P, 100], [R, 100]]), 0, () => 0, [R])).toEqual([P, R]);
});
