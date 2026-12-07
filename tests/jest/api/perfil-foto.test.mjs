// Foto de perfil guardada en el servidor: se sube, se ve desde otra sesión, se reemplaza y se quita.
import { describe, expect, test } from '@jest/globals';
import { Cliente } from './cliente.mjs';

const JPG = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, ...new Array(60).fill(48)]);
const PNG = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, ...new Array(60).fill(48)]);
const formulario = (bytes, tipo, nombre) => { const f = new FormData(); f.set('foto', new Blob([bytes], { type: tipo }), nombre); return f; };

describe('Foto de perfil', () => {
  test('sin sesión no se puede subir ni ver', async () => {
    expect((await new Cliente().pedir('PUT', '/api/v1/perfil/foto', formulario(JPG, 'image/jpeg', 'a.jpg'))).status).toBe(401);
  });

  test('subir, verla desde otra cuenta, reemplazar (la anterior se borra) y quitar', async () => {
    const ana = await Cliente.conCuenta();
    const beto = await Cliente.conCuenta();
    const subida = await ana.pedir('PUT', '/api/v1/perfil/foto', formulario(JPG, 'image/jpeg', 'a.jpg'));
    expect(subida.status).toBe(200);
    const url = subida.json.avatar;
    expect(url).toMatch(/^\/api\/v1\/perfil\/[0-9a-f-]{36}\/foto\?v=[0-9a-f]{32}\.jpg$/);
    expect((await ana.get('/api/v1/auth/me')).json.avatar).toBe(url);
    const vista = await beto.get(url);
    expect(vista.status).toBe(200);
    expect(vista.headers.get('content-type')).toBe('image/jpeg');
    expect(vista.headers.get('cache-control')).toBe('private, max-age=300');

    const nueva = (await ana.pedir('PUT', '/api/v1/perfil/foto', formulario(PNG, 'image/png', 'a.png'))).json.avatar;
    expect(nueva).not.toBe(url);
    // La URL vieja (otro `v`) sirve la foto NUEVA: así las publicaciones antiguas nunca se rompen.
    const conVieja = await beto.get(url);
    expect(conVieja.status).toBe(200);
    expect(conVieja.headers.get('content-type')).toBe('image/png');
    expect((await beto.get(nueva)).status).toBe(200);

    expect((await beto.del('/api/v1/perfil/foto')).status).toBe(204);   // solo toca la foto de quien pide
    expect((await ana.get('/api/v1/auth/me')).json.avatar).toBe(nueva);
    expect((await ana.del('/api/v1/perfil/foto')).status).toBe(204);
    expect((await ana.get('/api/v1/auth/me')).json.avatar).toBeNull();
    expect((await beto.get(nueva)).status).toBe(404);
    expect((await beto.get(url)).status).toBe(404);
    expect((await beto.get('/api/v1/perfil/no-es-uuid/foto')).status).toBe(404);
  });

  test('rechaza lo que no es una imagen JPG, PNG o WebP', async () => {
    const ana = await Cliente.conCuenta();
    const r = await ana.pedir('PUT', '/api/v1/perfil/foto', formulario(new TextEncoder().encode('<script>alert(1)</script>'), 'image/jpeg', 'a.jpg'));
    expect(r.status).toBe(422);
    expect((await ana.get('/api/v1/auth/me')).json.avatar).toBeNull();
  });
});
