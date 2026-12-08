// Lógica pura de la preparación de fotos (apps/web/js/imagen.js). El canvas se prueba en el navegador.
import { test } from '@jest/globals';
import assert from 'node:assert/strict';
import { t } from '../../../apps/web/js/i18n.js';
import { validarFotoEntrada } from '../../../apps/web/js/util.js';
import { BYTES_MAXIMOS, CALIDAD_MINIMA, calcularDimensiones, esHeic, nombreJpeg, siguienteCalidad,
  prepararParaSubir, ErrorFoto, tipoPorFirma, tipoPorExtension, tipoAmbiguo, proporcionCoincide } from '../../../apps/web/js/imagen.js';

test('Dimensiones: reduce al lado máximo conservando la proporción y nunca agranda', () => {
  assert.deepEqual(calcularDimensiones(6000, 4000, 1920), { ancho: 1920, alto: 1280, escala: 0.32 });
  assert.deepEqual(calcularDimensiones(3000, 4000, 1920), { ancho: 1440, alto: 1920, escala: 0.48 });
  assert.equal(calcularDimensiones(800, 600, 1920).ancho, 800);
  assert.equal(calcularDimensiones(800, 600, 1920).escala, 1);
  assert.deepEqual(calcularDimensiones(0, 10, 1920), { ancho: 0, alto: 0, escala: 0 });
  assert.equal(calcularDimensiones(10000, 1, 1920).alto, 1);
});

test('Calidad: se conserva si cabe y baja de a 0.1 hasta el mínimo', () => {
  assert.equal(siguienteCalidad(0.85, 1000), 0.85);
  assert.equal(siguienteCalidad(0.85, BYTES_MAXIMOS), 0.85);
  assert.equal(siguienteCalidad(0.85, BYTES_MAXIMOS + 1), 0.75);
  assert.equal(siguienteCalidad(0.5, BYTES_MAXIMOS + 1), 0.4);
  assert.equal(siguienteCalidad(CALIDAD_MINIMA, BYTES_MAXIMOS + 1), null);
});

test('HEIC se reconoce por tipo o por extensión y hay nombre .jpg seguro', () => {
  assert.equal(esHeic({ type: 'image/heic', name: 'a' }), true);
  assert.equal(esHeic({ type: '', name: 'IMG_1.HEIC' }), true);
  assert.equal(esHeic({ type: 'image/jpeg', name: 'a.jpg' }), false);
  assert.equal(esHeic(null), false);
  assert.equal(nombreJpeg('Mi foto (1).png'), 'Mi-foto-1.jpg');
  assert.equal(nombreJpeg(''), 'foto.jpg');
  assert.match(t('foto.heic'), /Más compatible/);
});

test('prepararParaSubir rechaza GIF y tipos ajenos sin tocar el DOM', async () => {
  await assert.rejects(() => prepararParaSubir({ type: 'image/gif', size: 10, name: 'a.gif' }), e => e instanceof ErrorFoto && /JPG, PNG, WebP o HEIC/.test(e.message));
  await assert.rejects(() => prepararParaSubir({ type: 'image/jpeg', size: 50 * 1024 * 1024, name: 'a.jpg' }), /40 MB/);
});

test('Tipo por firma de bytes y por extensión (archivos con type vacío)', () => {
  const b = (...v) => Uint8Array.from([...v, ...new Array(12).fill(0)].slice(0, 12));
  const ascii = s => [...s].map(c => c.charCodeAt(0));
  assert.equal(tipoPorFirma(b(0xFF, 0xD8, 0xFF, 0xE0)), 'image/jpeg');
  assert.equal(tipoPorFirma(b(0x89, ...ascii('PNG'))), 'image/png');
  assert.equal(tipoPorFirma(Uint8Array.from([...ascii('RIFF'), 1, 2, 3, 4, ...ascii('WEBP')])), 'image/webp');
  assert.equal(tipoPorFirma(Uint8Array.from([0, 0, 0, 24, ...ascii('ftyp'), ...ascii('heic')])), 'image/heic');
  assert.equal(tipoPorFirma(Uint8Array.from([0, 0, 0, 24, ...ascii('ftyp'), ...ascii('mif1')])), 'image/heic');
  assert.equal(tipoPorFirma(Uint8Array.from([0, 0, 0, 24, ...ascii('ftyp'), ...ascii('mp42')])), null);
  assert.equal(tipoPorFirma(b(...ascii('GIF89a'))), 'image/gif');
  assert.equal(tipoPorFirma(new Uint8Array(3)), null);
  assert.equal(tipoPorExtension('IMG.JPG'), 'image/jpeg');
  assert.equal(tipoPorExtension('x.heif'), 'image/heic');
  assert.equal(tipoPorExtension('sin-extension'), null);
  assert.equal(tipoAmbiguo(''), true);
  assert.equal(tipoAmbiguo('application/octet-stream'), true);
  assert.equal(tipoAmbiguo('image/png'), false);
});

test('Entrada con type vacío: se acepta por extensión o sin ella, y la firma decide en prepararParaSubir', async () => {
  assert.equal(validarFotoEntrada({ type: '', size: 10, name: 'IMG_1.jpg' }), null);
  assert.equal(validarFotoEntrada({ type: 'application/octet-stream', size: 10, name: 'foto' }), null);
  assert.match(validarFotoEntrada({ type: '', size: 10, name: 'a.gif' }), /JPG, PNG, WebP o HEIC/);
  const gif = Uint8Array.from([...'GIF89a'].map(c => c.charCodeAt(0)).concat(new Array(10).fill(0)));
  await assert.rejects(() => prepararParaSubir({ type: '', size: 16, name: 'x', slice: () => ({ arrayBuffer: async () => gif.buffer }) }), /JPG, PNG, WebP o HEIC/);
  await assert.rejects(() => prepararParaSubir({ type: '', size: 16, name: 'x', slice: () => ({ arrayBuffer: async () => new Uint8Array(12).buffer }) }), ErrorFoto);
});

test('Proporción tras decodificar con resize', () => {
  assert.equal(proporcionCoincide(1920, 1280, 1920, 1280), true);
  assert.equal(proporcionCoincide(1280, 1920, 1920, 1280), false);   // orientación sin aplicar: respaldo
  assert.equal(proporcionCoincide(1919, 1280, 1920, 1280), true);
  assert.equal(proporcionCoincide(0, 10, 10, 10), false);
});
