// Saludo de Willaq Uma al volver (apps/web/js/willaq-saludo.js): franjas, primer nombre y preguntas.
import { test } from '@jest/globals';
import assert from 'node:assert/strict';
import { franjaDeHora, primerNombre, clavesDePreguntas, elegirClavePregunta, debeSaludarAlVolver, saludoReciente, PREGUNTAS_POR_FRANJA } from '../../../apps/web/js/willaq-saludo.js';
import { DICCIONARIOS, IDIOMAS } from '../../../apps/web/js/i18n.js';
import { saludoPorHora } from '../../../apps/web/js/util.js';

const a = (h, m) => new Date(2026, 11, 11, h, m);

test('Las franjas cambian en los bordes 4:59, 5:00, 11:59, 12:00, 18:59 y 19:00', () => {
  assert.equal(franjaDeHora(a(4, 59)), 'noches');
  assert.equal(franjaDeHora(a(5, 0)), 'dias');
  assert.equal(franjaDeHora(a(11, 59)), 'dias');
  assert.equal(franjaDeHora(a(12, 0)), 'tardes');
  assert.equal(franjaDeHora(a(18, 59)), 'tardes');
  assert.equal(franjaDeHora(a(19, 0)), 'noches');
  assert.equal(franjaDeHora(a(0, 0)), 'noches');
});

test('Las franjas coinciden con saludoPorHora de la interfaz', () => {
  const clave = { dias: 'Buenos días', tardes: 'Buenas tardes', noches: 'Buenas noches' };
  for (let h = 0; h < 24; h++) assert.equal(saludoPorHora(a(h, 30)), clave[franjaDeHora(a(h, 30))], `hora ${h}`);
});

test('Solo el primer nombre, sin apellidos ni correo', () => {
  assert.equal(primerNombre({ nombre: 'Cristian Mier Llallahui' }), 'Cristian');
  assert.equal(primerNombre({ nombre: '  Ana  ' }), 'Ana');
  assert.equal(primerNombre({ nombre: 'ana@correo.com' }), '');
  assert.equal(primerNombre({ nombre: '' }), '');
  assert.equal(primerNombre({}), '');
  assert.equal(primerNombre(null), '');
});

test('La pregunta elegida pertenece a su franja y el azar cubre todas', () => {
  for (const f of ['dias', 'tardes', 'noches']) {
    const claves = clavesDePreguntas(f);
    assert.equal(claves.length, PREGUNTAS_POR_FRANJA);
    assert.ok(claves.every(c => c.startsWith(`willaq.hola.q.${f}.`)));
    const vistas = new Set();
    for (let i = 0; i < 100; i++) vistas.add(elegirClavePregunta(f, i / 100));
    assert.deepEqual([...vistas].sort(), [...claves].sort());
    assert.ok(claves.includes(elegirClavePregunta(f)));
    assert.equal(elegirClavePregunta(f, 0.999999), claves[claves.length - 1]);
    assert.equal(elegirClavePregunta(f, 1), claves[claves.length - 1]);
    assert.equal(elegirClavePregunta(f, -1), claves[0]);
  }
});

test('Las preguntas y frases del saludo existen en los cinco idiomas', () => {
  const claves = ['willaq.hola.formato', 'willaq.hola.con_nombre', 'willaq.hola.cerrar', 'willaq.hola.chip_viaje', 'willaq.hola.chip_fiesta', 'willaq.hola.chip_comer', 'willaq.hola.q_comer',
    ...['dias', 'tardes', 'noches'].flatMap(clavesDePreguntas)];
  for (const { codigo } of IDIOMAS) for (const k of claves) {
    assert.ok(DICCIONARIOS[codigo][k], `${codigo}:${k}`);
    if (codigo === 'qu') assert.ok(!/['’`]/.test(DICCIONARIOS.qu[k]), `apóstrofo en qu:${k}`);
  }
  for (const { codigo } of IDIOMAS) assert.ok(DICCIONARIOS[codigo]['willaq.hola.formato'].includes('{saludo}') && DICCIONARIOS[codigo]['willaq.hola.con_nombre'].includes('{nombre}'));
});

test('Volver a saludar tras 6 h y no repetir el saludo en el chat dentro del minuto', () => {
  const h = 3600000;
  assert.equal(debeSaludarAlVolver(1000, 1000 + 6 * h - 1), false);
  assert.equal(debeSaludarAlVolver(1000, 1000 + 6 * h), true);
  assert.equal(debeSaludarAlVolver(NaN, 5), false);
  assert.equal(saludoReciente(1000, 1000 + 59999), true);
  assert.equal(saludoReciente(1000, 1000 + 60000), false);
  assert.equal(saludoReciente(NaN, 1000), false);
});
