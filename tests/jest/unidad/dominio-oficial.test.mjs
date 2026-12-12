// Redirección a la dirección oficial: función pura destinoOficial y portada del Worker.
import { expect, test } from '@jest/globals';
import { destinoOficial, normalizarDominio, DOMINIO_OFICIAL, DOMINIOS_ANTERIORES } from '../../../apps/web/js/dominio.js';
import { crearBorde } from '../../../infra/cloudflare/borde/src/logica.js';

test('destinoOficial redirige workers.dev y www conservando ruta, query y hash', () => {
  expect(destinoOficial('https://llegueya-borde.llegueya-borde.workers.dev/#/lugar/abc?x=1', 'llegueya.lat')).toBe('https://llegueya.lat/#/lugar/abc?x=1');
  expect(destinoOficial('https://www.llegueya.lat/index.html?a=b#/mapa', 'llegueya.lat')).toBe('https://llegueya.lat/index.html?a=b#/mapa');
  expect(destinoOficial(new URL('https://otro.workers.dev/x'), 'llegueya.lat')).toBe('https://llegueya.lat/x');
});

test('destinoOficial no redirige en el dominio oficial, en local ni en hosts ajenos', () => {
  for (const u of ['https://llegueya.lat/', 'http://127.0.0.1:8000/', 'http://localhost:8010/#/x', 'http://[::1]:8000/', 'http://app.localhost/', 'https://ejemplo.com/', 'no es url', ''])
    expect(destinoOficial(u, 'llegueya.lat')).toBeNull();
  expect(destinoOficial('https://llegueya.lat.workers.dev/', '')).toBeNull();
});

test('el dominio oficial es configurable (futuro .com)', () => {
  expect(destinoOficial('https://www.llegueya.com/a', 'llegueya.com')).toBe('https://llegueya.com/a');
  expect(destinoOficial('https://ejemplo.org/', 'llegueya.com')).toBeNull();   // un host ajeno al oficial que no es workers.dev ni www
  expect(typeof DOMINIO_OFICIAL).toBe('string');
});

const env = { ORIGENES: 'https://api.ejemplo.pe', ASSETS: { fetch: () => new Response('<html>web</html>') } };
const borde = crearBorde({ fetch: async () => new Response('{}') });

test('Worker: la portada en workers.dev y www responde 301 al dominio oficial', async () => {
  let r = await borde.fetch(new Request('https://llegueya-borde.llegueya-borde.workers.dev/?a=1'), env);
  expect(r.status).toBe(301);
  expect(r.headers.get('location')).toBe(`https://${DOMINIO_OFICIAL}/?a=1`);
  r = await borde.fetch(new Request('https://www.llegueya.com/index.html'), { ...env, DOMINIO_OFICIAL: 'llegueya.com' });
  expect(r.headers.get('location')).toBe('https://llegueya.com/index.html');
});

test('Worker: dominio oficial, local, otros estáticos y /api en workers.dev no se redirigen', async () => {
  for (const u of [`https://${DOMINIO_OFICIAL}/`, 'http://127.0.0.1:8787/', 'https://x.workers.dev/js/app.js', 'https://x.workers.dev/sitemap.xml']) {
    const r = await borde.fetch(new Request(u), env);
    expect(r.status).toBe(200);
  }
  const api = await borde.fetch(new Request('https://x.workers.dev/api/v1/health'), env);
  expect(api.status).toBe(200);
  expect(api.headers.get('location')).toBeNull();
  const post = await borde.fetch(new Request('https://x.workers.dev/', { method: 'POST', body: 'a' }), env);
  expect(post.status).toBe(200);
});

test('normalizarDominio quita esquema y barra final, e ignora valores con ruta o puerto', () => {
  expect(normalizarDominio('https://Llegueya.com/')).toBe('llegueya.com');
  expect(normalizarDominio(' http://llegueya.com ')).toBe('llegueya.com');
  expect(normalizarDominio('llegueya.com/ruta')).toBe('');
  expect(normalizarDominio('llegueya.com:8080')).toBe('');
  expect(destinoOficial('https://x.workers.dev/a', 'https://llegueya.com/')).toBe('https://llegueya.com/a');
  expect(destinoOficial('https://x.workers.dev/a', 'llegueya.com/mal')).toBeNull();
});

test('DOMINIOS_ANTERIORES (p. ej. la .lat al pasar al .com) redirigen al oficial, con y sin www', () => {
  const viejos = ['llegueya.lat'];
  expect(destinoOficial('https://llegueya.lat/#/mapa', 'llegueya.com', viejos)).toBe('https://llegueya.com/#/mapa');
  expect(destinoOficial('https://www.llegueya.lat/x?a=1', 'llegueya.com', viejos)).toBe('https://llegueya.com/x?a=1');
  expect(destinoOficial('https://llegueya.lat/', 'llegueya.com', [])).toBeNull();
  expect(destinoOficial('http://localhost:8010/', 'llegueya.com', ['localhost'])).toBeNull();
  expect(Array.isArray(DOMINIOS_ANTERIORES)).toBe(true);
});

test('una ruta tipo //evil.com no cambia el host de destino', () => {
  const d = destinoOficial('https://x.workers.dev//evil.com/a', 'llegueya.lat');
  expect(new URL(d).hostname).toBe('llegueya.lat');
  expect(destinoOficial('https://x.workers.dev/\\evil.com', 'llegueya.lat')).toMatch(/^https:\/\/llegueya\.lat\//);
});

test('Worker: HEAD de la portada también redirige y DOMINIOS_ANTERIORES de la env redirigen', async () => {
  let r = await borde.fetch(new Request('https://x.workers.dev/', { method: 'HEAD' }), env);
  expect(r.status).toBe(301);
  r = await borde.fetch(new Request('https://llegueya.lat/index.html?z=1'), { ...env, DOMINIO_OFICIAL: 'llegueya.com', DOMINIOS_ANTERIORES: 'llegueya.lat' });
  expect(r.status).toBe(301);
  expect(r.headers.get('location')).toBe('https://llegueya.com/index.html?z=1');
  r = await borde.fetch(new Request('https://x.workers.dev//evil.com'), env);   // no es la portada: va a los estáticos
  expect(r.status).toBe(200);
  expect(r.headers.get('location')).toBeNull();
});
