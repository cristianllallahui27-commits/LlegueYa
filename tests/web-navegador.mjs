// Prueba End to End en navegador real (Playwright).
// 1) python -m uvicorn tests.servidor_e2e:app --port 8010
// 2) node tests/web-navegador.mjs   (BASE_URL, PLAYWRIGHT_MODULE y BROWSER_PATH opcionales)
// Usa el proveedor de identidad DOBLE del servidor de pruebas: no toca Google real.
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import assert from 'node:assert/strict';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const out = path.join(root, 'reports'); await fs.mkdir(out, { recursive: true });
const BASE = process.env.BASE_URL || 'http://127.0.0.1:8010';
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE ? pathToFileURL(process.env.PLAYWRIGHT_MODULE).href : 'playwright');
const browser = await chromium.launch({ headless: true, ...(process.env.BROWSER_PATH ? { executablePath: process.env.BROWSER_PATH } : {}) });
// Primera visita sin idioma guardado: la web pide elegir uno. Salvo en la prueba de ese selector, el E2E corre en español.
const contextoNuevo = browser.newContext.bind(browser);
browser.newContext = async opciones => {
  const c = await contextoNuevo(opciones);
  await c.addInitScript(() => { try { localStorage.setItem('ly:idioma', 'es'); } catch { /* sin almacenamiento */ } });
  return c;
};
browser.newPage = async opciones => (await browser.newContext(opciones)).newPage();
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
const errores = []; page.on('pageerror', e => errores.push(e.message));
// Sin red externa en la prueba: fotos y teselas caen al respaldo ilustrado.
await page.route(/wikimedia|openstreetmap|googleusercontent|cartocdn|arcgisonline|opentopomap/, r => r.abort());
const pasos = [];
// Primera visita después de entrar: guía de bienvenida y aviso de cookies.
const cerrarAvisos = async p => {
  const guia = p.locator('dialog.guia');
  await guia.waitFor({ timeout: 5000 }).then(() => guia.getByRole('button', { name: 'Saltar' }).click()).catch(() => {});
  const cookies = p.locator('#aviso-cookies-ok');
  if (await cookies.isVisible()) await cookies.click();
};
// Toda acción que guarda, publica o borra pide confirmación en una ventana propia.
const confirmarEn = async (p, texto) => {
  const d = p.locator('dialog.confirmar');
  await d.waitFor();
  if (texto) await d.locator('.confirmar-campo').fill(texto);
  await d.locator('.confirmar-acciones button').last().click();
  await d.waitFor({ state: 'detached' });
};
const entrarConGoogle = async (p, nombre) => {
  await p.locator('#acceso-bienvenida .acceso-google-form').click();
  await p.locator('#puerta').waitFor({ state: 'hidden' });
  await p.locator('dialog.guia .guia-saludo', { hasText: `¡Hola, ${nombre.split(' ')[0]}!` }).waitFor();
  await cerrarAvisos(p);
};
// Una ventana no puede tener desplazamiento horizontal y sus campos deben caber dentro de ella.
const sinDesplazamientoHorizontal = async d => assert.deepEqual(await d.evaluate(v => {
  const r = v.getBoundingClientRect();
  const cuerpos = [v, ...v.querySelectorAll('.dialogo-cuerpo, .negocio-modal-cuerpo')];
  return {
    desplaza: cuerpos.filter(c => c.scrollWidth > c.clientWidth + 1).length,
    fuera: [...v.querySelectorAll('input:not(.oculto), textarea, select')].filter(c => c.offsetWidth > 0 && !c.closest('.leaflet-container') && (c.getBoundingClientRect().right > r.right + 1 || c.getBoundingClientRect().left < r.left - 1)).length,
  };
}), { desplaza: 0, fuera: 0 });
const paso = async (nombre, fn) => { await fn(); pasos.push(nombre); console.log('✔', nombre); };

// JPEG real de 16×12 px: la web ahora decodifica y reduce cada foto antes de subirla, así que unos bytes con solo la cabecera JPEG ya no sirven.
const foto = path.join(out, 'e2e-foto.jpg');
await fs.writeFile(foto, Buffer.from('/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAoHBwgHBgoICAgLCgoLDhgQDg0NDh0VFhEYIx8lJCIfIiEmKzcvJik0KSEiMEExNDk7Pj4+JS5ESUM8SDc9Pjv/2wBDAQoLCw4NDhwQEBw7KCIoOzs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozv/wAARCAAMABADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwCaiiivlT6Y/9k=', 'base64'));

try {
  await paso('Sin sesión solo se ve la puerta de acceso con fotos del catálogo', async () => {
    await page.goto(BASE + '/#/inicio');
    await page.locator('#puerta').waitFor();
    await page.waitForFunction(() => document.getElementById('dialogo-acceso').open);   // se abre al terminar de confirmar la sesión
    await page.locator('#puerta-fondo img').first().waitFor({ state: 'attached' });
    assert.ok(await page.locator('.puerta-marca img').evaluate(e => e.complete && e.naturalWidth > 0));
    await page.keyboard.press('Escape');                       // la puerta no se puede cerrar
    await page.waitForTimeout(300);                            // el evento «close» de Chrome llega de forma asíncrona
    assert.ok(await page.locator('#dialogo-acceso').evaluate(d => d.open));
    await page.goto(BASE + '/#/explorar');                     // ninguna sección se ve sin cuenta
    assert.ok(await page.locator('#puerta').isVisible());
  });
  await paso('Primera visita: el selector de idioma aparece antes de la puerta y el idioma se recuerda', async () => {
    const ctxEn = await contextoNuevo({ viewport: { width: 1440, height: 1000 }, locale: 'en-US' });
    const pe = await ctxEn.newPage();
    const erroresCsp = []; pe.on('console', m => { if (/Content Security Policy/i.test(m.text())) erroresCsp.push(m.text()); });
    await pe.route(/wikimedia|openstreetmap|googleusercontent|cartocdn|arcgisonline|opentopomap/, r => r.abort());
    await pe.goto(BASE + '/#/inicio');
    const selector = pe.locator('dialog.dialogo-idioma');
    await selector.waitFor();
    assert.deepEqual(await selector.locator('.idioma-opcion-nombre').allTextContents(), ['Español', 'English', '中文', 'Português', 'Runasimi']);
    assert.equal(await selector.locator('[data-idioma="en"]').getAttribute('aria-pressed'), 'true');   // preselección por navigator.language
    assert.equal(await pe.evaluate(() => localStorage.getItem('ly:idioma')), null);
    await selector.locator('[data-idioma="zh"]').click();
    await selector.waitFor({ state: 'detached' });
    await pe.locator('#puerta').waitFor();
    assert.equal(await pe.evaluate(() => document.documentElement.lang), 'zh-Hans');
    assert.equal(await pe.evaluate(() => localStorage.getItem('ly:idioma')), 'zh');
    await pe.reload();
    await pe.locator('#puerta').waitFor();
    assert.equal(await pe.locator('dialog.dialogo-idioma').count(), 0);
    await pe.locator('.dialogo-acceso .puerta-idioma').click();                // cambiar desde la puerta, sin recargar
    await pe.locator('dialog.dialogo-idioma [data-idioma="es"]').click();
    await pe.locator('dialog.dialogo-idioma').waitFor({ state: 'detached' });
    assert.equal(await pe.evaluate(() => document.documentElement.lang), 'es-PE');
    assert.deepEqual(erroresCsp, []);
    await ctxEn.close();
  });
  await paso('Servidor caído: la puerta se muestra con aviso y «Reintentar», nunca la app interna', async () => {
    const caido = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    // Simula el 404 text/plain de Render sin servicio en toda la API.
    await caido.route('**/api/**', r => r.fulfill({ status: 404, contentType: 'text/plain', body: 'Not Found', headers: { 'x-render-routing': 'no-server' } }));
    await caido.goto(BASE + '/#/inicio');
    await caido.locator('#puerta').waitFor();
    const aviso = caido.locator('#acceso-servidor');
    await aviso.waitFor();
    assert.match(await aviso.innerText(), /El servidor se está iniciando o no está disponible\. Espera un minuto y vuelve a intentarlo\./);
    assert.equal(await caido.locator('.marco').isVisible(), false);
    assert.equal(await caido.locator('#puerta-fondo img').count() > 0, true);   // fondo con imágenes locales
    await caido.getByRole('button', { name: 'Reintentar' }).click();
    assert.ok(await caido.locator('#puerta').isVisible());
    await caido.close();
  });
  await paso('Acceso con Google (doble) abre la aplicación', async () => {
    await entrarConGoogle(page, 'Viajera de Prueba');
    await page.locator('.perfil-flotante [data-perfil]').click();
    await page.locator('#perfil-menu', { hasText: 'Viajera de Prueba' }).getByText('Administración').waitFor();
    await page.keyboard.press('Escape');
    await page.mouse.click(700, 20);
  });
  await paso('Explorar filtra por tipo y busca', async () => {
    await page.goto(BASE + '/#/explorar');
    await page.getByRole('button', { name: 'Arqueología' }).click();
    await page.locator('.celda').first().waitFor();
    assert.equal(await page.locator('.celda').count(), 2);
    await page.getByRole('searchbox').fill('millpu');
    await page.waitForTimeout(500);
    assert.equal(await page.locator('.celda').count(), 0);
    await page.getByRole('button', { name: 'Todo' }).click();
    await page.waitForTimeout(400);
    assert.equal(await page.locator('.celda').count(), 1);
  });
  await paso('Publicar experiencia con foto y lugar', async () => {
    await page.locator('.riel-crear').click();
    await page.setInputFiles('#crear-foto', foto);
    await page.fill('#crear-texto', 'Llegamos a Wari temprano. Lleven agua.');
    await sinDesplazamientoHorizontal(page.locator('#dialogo-crear'));
    await page.selectOption('#crear-lugar', 'complejo-arqueologico-wari');
    await page.locator('#form-crear button[type=submit]').click();
    await confirmarEn(page);
    await page.locator('.post:not(.lugar)').first().waitFor();
    assert.match(await page.locator('.post:not(.lugar) .post-texto').first().textContent(), /Llegamos a Wari/);
  });
  await paso('Me gusta optimista y persistente', async () => {
    await page.locator('.post:not(.lugar) .accion[aria-label="Me gusta"]').first().click();
    await page.locator('.post:not(.lugar) .accion[aria-label="1 me gusta"]').first().waitFor();
    await page.reload();
    await page.locator('.post:not(.lugar) .accion[aria-label="1 me gusta"]').first().waitFor();
  });
  await paso('Comentar y responder en hilo', async () => {
    await page.locator('.post:not(.lugar) .accion[aria-label="Comentar"]').first().click();
    await page.fill('#comentario-texto', '¿A qué hora sale el colectivo?');
    await page.locator('#form-comentario button').click();
    await page.locator('.comentario').first().waitFor();
    await page.locator('.comentario-meta button', { hasText: 'Responder' }).first().click();
    await page.fill('#comentario-texto', 'A las 7');
    await page.locator('#form-comentario button').click();
    await page.locator('.comentario.respuesta').waitFor();
    await page.keyboard.press('Escape');
  });
  await paso('Ficha completa con sesión y guardar lugar', async () => {
    await page.goto(BASE + '/#/lugar/complejo-arqueologico-wari');
    await page.getByRole('heading', { name: 'Cómo llegar', exact: true }).waitFor();
    await page.getByRole('button', { name: 'Guardar lugar' }).click();
    await page.getByRole('button', { name: 'Guardado' }).waitFor();
    await page.screenshot({ path: path.join(out, 'web-ficha.png'), fullPage: true });
  });
  await paso('Mi espacio refleja publicaciones y lugares', async () => {
    await page.goto(BASE + '/#/mi-espacio');
    await page.getByRole('tab', { name: 'Mis lugares' }).click();
    await page.locator('.celda').first().waitFor();
  });
  await paso('El autor edita y elimina su propia publicación (muro y Mi espacio)', async () => {
    await page.goto(BASE + '/#/inicio');
    await page.locator('.riel-crear').click();
    await page.fill('#crear-texto', 'Publicación para editar y borrar.');
    await page.locator('#form-crear button[type=submit]').click();
    await confirmarEn(page);
    const original = page.locator('.post', { hasText: 'Publicación para editar y borrar.' });
    await original.first().waitFor();
    await original.first().getByRole('button', { name: 'Editar' }).click();
    const ventanaTexto = page.locator('dialog.confirmar');                  // ventana con el texto actual (multilínea)
    assert.match(await ventanaTexto.locator('textarea.confirmar-campo').inputValue(), /Publicación para editar y borrar/);
    await ventanaTexto.locator('textarea.confirmar-campo').fill('Publicación editada desde el navegador.');
    await ventanaTexto.locator('.confirmar-acciones button').last().click();
    await page.locator('dialog.confirmar .confirmar-campo').waitFor({ state: 'detached' });
    await confirmarEn(page);                                                // confirmación de guardar
    const editada = page.locator('.post', { hasText: 'Publicación editada desde el navegador.' });
    await editada.first().locator('.post-editado').waitFor();
    assert.equal(await original.count(), 0);
    // Tras recargar sigue editada; en Mi espacio también se puede eliminar.
    await page.goto(BASE + '/#/mi-espacio');
    await page.reload();
    const enEspacio = page.locator('.post', { hasText: 'Publicación editada desde el navegador.' });
    await enEspacio.first().locator('.post-editado').waitFor();
    await enEspacio.first().getByRole('button', { name: 'Eliminar' }).click();
    await confirmarEn(page);
    await page.waitForFunction(() => !document.body.textContent.includes('Publicación editada desde el navegador.'));
    await page.goto(BASE + '/#/inicio');
    await page.reload();
    await page.locator('.post:not(.lugar)').first().waitFor();
    assert.equal(await page.locator('.post', { hasText: 'Publicación editada desde el navegador.' }).count(), 0);
  });
  await paso('Calendario: guardar una fecha avisa en la campanita', async () => {
    await page.goto(BASE + '/#/calendario');
    await page.locator('.hoja-calendario .hoja-dias').waitFor();
    await page.locator('.evento-destacado').waitFor();
    await page.getByRole('button', { name: 'Guardar fecha' }).first().click();
    await page.getByRole('button', { name: 'Fecha guardada' }).first().waitFor();
    await page.locator('#aviso', { hasText: 'te avisaremos en la campanita' }).waitFor();
  });
  await paso('Willaq Uma se presenta como sabio guía', async () => {
    await page.locator('#willaq-boton').click();
    await page.locator('.presentacion h3', { hasText: 'Willaq Uma' }).waitFor();
    await page.getByText('Sabio guía de LlegueYa').first().waitFor();
    await page.getByText(/tú decides si lo aceptas/).waitFor();
  });
  await paso('Willaq Uma recomienda según gustos con experiencias reales', async () => {
    await page.getByRole('button', { name: 'Quiero ver ruinas' }).first().click().catch(async () => {
      await page.fill('#willaq-texto', 'Quiero ver ruinas'); await page.keyboard.press('Enter');
    });
    await page.locator('.cita blockquote', { hasText: 'Llegamos a Wari' }).waitFor();
    await page.fill('#willaq-texto', '¿Cómo llego a Quinua?');
    await page.keyboard.press('Enter');
    await page.getByText(/Para llegar: Colectivos/).waitFor();
    await page.screenshot({ path: path.join(out, 'web-escritorio.png') });
  });
  await paso('Cerrar con X deja la burbuja; se arrastra y recuerda su lugar', async () => {
    await page.locator('[data-cerrar-willaq]').click();
    await page.locator('#willaq-panel').waitFor({ state: 'hidden' });
    await page.waitForTimeout(600);   // termina la animación de «vuelta a burbuja»
    const burbuja = page.locator('#willaq-boton');
    assert.ok(await burbuja.isVisible());
    const antes = await burbuja.boundingBox();
    await page.mouse.move(antes.x + 30, antes.y + 30);
    await page.mouse.down();
    await page.mouse.move(200, 300, { steps: 8 });
    await page.mouse.up();
    const despues = await burbuja.boundingBox();
    assert.ok(Math.abs(despues.x + 30 - 200) < 3 && Math.abs(despues.y + 30 - 300) < 3);
    assert.equal(await page.locator('#willaq-panel').isHidden(), true);   // arrastrar no abre
    await page.goto(BASE + '/#/explorar');
    await page.reload();
    const recargada = await page.locator('#willaq-boton').boundingBox();
    assert.ok(Math.abs(recargada.x - despues.x) < 2 && Math.abs(recargada.y - despues.y) < 2);
    await page.locator('#willaq-boton').click();
    const panel = await page.locator('#willaq-panel').boundingBox();
    assert.ok(panel.x >= 0 && panel.x + panel.width <= 1440);
    await page.screenshot({ path: path.join(out, 'web-willaq-arrastrado.png') });
    await page.locator('[data-cerrar-willaq]').click();
  });
  await paso('Willaq Uma arma un viaje y el usuario lo acepta', async () => {
    await page.locator('#willaq-boton').click();
    await page.fill('#willaq-texto', 'Arma mi viaje de 2 días');
    await page.keyboard.press('Enter');
    await page.getByRole('button', { name: 'Aceptar este plan' }).last().click();
    await page.getByText('¡Listo! Guardé tu plan en Mi espacio.').waitFor();
    await page.locator('[data-cerrar-willaq]').click();
    await page.goto(BASE + '/#/mi-espacio?pestana=viaje');
    await page.getByRole('heading', { name: 'Ayacucho en 2 días' }).waitFor();
  });
  await paso('Sin cuenta no se conversa ni se comenta', async () => {
    const anon = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    const p2 = await anon.newPage();
    await p2.route(/wikimedia|openstreetmap|googleusercontent|cartocdn|arcgisonline|opentopomap/, r => r.abort());
    await p2.goto(BASE + '/#/inicio');
    await p2.locator('#puerta').waitFor();
    assert.equal(await p2.locator('#willaq-boton').isVisible(), false);   // Willaq vive detrás de la puerta
    const cabeceras = { Origin: BASE, 'Content-Type': 'application/json' };
    const chat = await p2.request.post(BASE + '/api/v1/asistente/mensajes', { headers: cabeceras, data: { texto: 'Hola' } });
    assert.equal(chat.status(), 401);
    const muro = await (await p2.request.get(BASE + '/api/v1/comunidad/muro')).json();
    const pid = muro.items[0].id;
    const comentario = await p2.request.post(`${BASE}/api/v1/comunidad/publicaciones/${pid}/comentarios`, { headers: cabeceras, data: { texto: 'Hola' } });
    assert.equal(comentario.status(), 401);
    await anon.close();
  });
  await paso('Un negocio pide promoción y administración lo verifica', async () => {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    const neg = await ctx.newPage();
    await neg.route(/wikimedia|openstreetmap|googleusercontent|cartocdn|arcgisonline|opentopomap/, r => r.abort());
    await neg.goto(BASE + '/#/inicio');
    await entrarConGoogle(neg, 'Cuenta Sospechosa');
    await neg.waitForLoadState('networkidle');
    assert.equal(await neg.locator('.solo-admin').isVisible(), false);
    await neg.goto(BASE + '/#/mi-espacio?pestana=negocio');
    await neg.locator('.plan-tarjeta.plan-premium').click();       // Premium: contacto visible para viajeros con sesión
    const ventana = neg.locator('dialog.dialogo-negocio');            // el formulario se abre en una ventana, sin saltar la página
    await ventana.waitFor();
    assert.equal(await neg.evaluate(() => document.body.classList.contains('modal-abierto')), true);
    assert.equal(await ventana.locator('#neg-plan option:checked').innerText().then(x => x.startsWith('Premium')), true);
    await neg.keyboard.press('Escape');                              // vacío: se cierra sin preguntar
    await ventana.waitFor({ state: 'detached' });
    await neg.locator('.plan-tarjeta.plan-premium').click();
    await ventana.waitFor();
    // Cada plan muestra solo sus campos: Premium los suyos; Básico ni campos de otros planes ni textos de bloqueo.
    for (const c of ['#neg-whatsapp', '#neg-horario', '#neg-enlace', '#neg-habitaciones']) assert.equal(await ventana.locator(c).isVisible(), true, c);
    assert.equal(await ventana.getByText(/Disponible desde el plan/).count(), 0);
    await ventana.locator('#neg-plan').selectOption({ label: await ventana.locator('#neg-plan option', { hasText: 'Básico' }).first().innerText() });
    for (const c of ['#neg-whatsapp', '#neg-horario', '#neg-enlace', '#neg-habitaciones', '#neg-capacidad']) assert.equal(await ventana.locator(c).isVisible(), false, c);
    assert.equal(await ventana.getByText(/Disponible desde|Lo que muestran los planes superiores|En Premium/).count(), 0);
    await ventana.locator('#neg-plan').selectOption({ label: await ventana.locator('#neg-plan option', { hasText: 'Premium' }).first().innerText() });
    assert.equal(await ventana.locator('#neg-horario').isVisible(), true);
    await ventana.getByRole('button', { name: 'Enviar solicitud' }).click();   // incompleto: el aviso debe verse ENCIMA de la ventana
    const aviso = neg.locator('#aviso');
    await aviso.getByText('Completa nombre').waitFor({ state: 'visible' });
    // Va en la capa superior (popover), por encima del dialog modal; elementFromPoint no sirve porque lo de fuera del dialog es inerte.
    assert.equal(await aviso.evaluate(n => n.matches(':popover-open') && getComputedStyle(n).display !== 'none'), true);
    await neg.fill('#neg-nombre', 'Hostal Portal de Piedra');
    await neg.selectOption('#neg-rubro', 'hospedaje');
    await neg.getByText('Registro o clasificación ante DIRCETUR').waitFor();
    await neg.fill('#neg-ruc', '20 100 113 610');                   // se pega con espacios y se limpia
    assert.equal(await neg.inputValue('#neg-ruc'), '20100113610');
    await neg.fill('#neg-desc', 'Habitaciones a una cuadra de la Plaza Mayor.');
    await neg.locator('.oferta-fila input[name=oferta_nombre]').fill('Habitación doble');
    await neg.locator('.oferta-fila input[name=oferta_precio]').fill('90');
    await neg.fill('#neg-direccion', 'Jr. 28 de Julio 100, Huamanga');
    await neg.locator('.mapa-selector').click({ position: { x: 200, y: 120 } });
    await neg.getByText('Ubicación marcada').waitFor();
    await neg.fill('#neg-contacto', '966 000 111');
    await neg.getByRole('button', { name: 'Enviar solicitud' }).click();
    await confirmarEn(neg);
    await ventana.waitFor({ state: 'detached' });
    await neg.getByText('En verificación').waitFor();
    await ctx.close();
    await page.goto(BASE + '/#/admin?seccion=negocios');
    await page.getByRole('heading', { name: 'Administración' }).waitFor();
    const tarjeta = page.locator('.admin-fila', { hasText: 'Hostal Portal de Piedra' });
    await tarjeta.getByText('RUC: 20100113610').waitFor();
    assert.match(await tarjeta.getByRole('link', { name: 'Ver ubicación en Google Maps' }).getAttribute('href'), /maps\/search\/\?api=1&query=-?\d/);
    for (const caja of await tarjeta.locator('input[type=checkbox]').all()) { await caja.check(); await page.waitForTimeout(150); }
    await tarjeta.getByRole('button', { name: 'Registrar pago' }).click();
    await confirmarEn(page, 'YAPE-000123');
    await page.locator('.admin-fila', { hasText: 'Hostal Portal de Piedra' }).getByText('Pagado (YAPE-000123)').waitFor();
    await page.locator('.admin-fila', { hasText: 'Hostal Portal de Piedra' }).getByRole('button', { name: 'Aprobar' }).click();
    await confirmarEn(page);
    await page.locator('.admin-fila', { hasText: 'Hostal Portal de Piedra' }).getByText('aprobada').waitFor();
    await page.screenshot({ path: path.join(out, 'web-admin.png') });
    await page.goto(BASE + '/#/inicio');
    await page.locator('.post.patrocinado', { hasText: 'Hostal Portal de Piedra' }).waitFor();
    await page.goto(BASE + '/#/servicios?rubro=hospedaje');
    const ficha = page.locator('.negocio', { hasText: 'Hostal Portal de Piedra' });
    await ficha.getByText('desde S/ 90.00').waitFor();
    await ficha.getByText('966 000 111').waitFor();
    assert.ok(await page.locator('.mapa-servicios .leaflet-marker-icon').count() >= 1);
    await page.goto(BASE + '/#/admin?seccion=cuentas');
    await page.locator('.admin-fila', { hasText: 'Cuenta Sospechosa' }).getByRole('button', { name: 'Suspender' }).click();
    await confirmarEn(page, 'Suplanta a otra persona');
    await page.locator('.admin-fila', { hasText: 'Cuenta Sospechosa' }).getByRole('button', { name: 'Reactivar' }).waitFor();
    await page.locator('.admin-fila', { hasText: 'Cuenta Sospechosa' }).getByRole('button', { name: 'Reactivar' }).click();
    await page.locator('.admin-fila', { hasText: 'Cuenta Sospechosa' }).getByRole('button', { name: 'Suspender' }).waitFor();
  });
  await paso('Pago del plan Plus con el simulador: confirmar, pagar y ver «Pago recibido»', async () => {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    const neg = await ctx.newPage();
    await neg.route(/wikimedia|openstreetmap|googleusercontent|cartocdn|arcgisonline|opentopomap/, r => r.abort());
    await neg.goto(BASE + '/#/inicio');
    await neg.locator('#acceso-bienvenida .acceso-google-form').click();   // misma cuenta de antes: la guía ya no se repite
    await neg.locator('#puerta').waitFor({ state: 'hidden' });
    await cerrarAvisos(neg);
    await neg.goto(BASE + '/#/mi-espacio?pestana=negocio');
    await neg.locator('.plan-tarjeta.plan-plus').click();
    const ventana = neg.locator('dialog.dialogo-negocio');
    await ventana.waitFor();
    await neg.fill('#neg-nombre', 'Café Plus del Valle');
    await neg.selectOption('#neg-rubro', 'restaurante');
    await neg.fill('#neg-ruc', '20131312955');
    await neg.fill('#neg-desc', 'Café de especialidad con desayunos andinos.');
    await neg.locator('.oferta-fila input[name=oferta_nombre]').fill('Desayuno');
    await neg.locator('.oferta-fila input[name=oferta_precio]').fill('15');
    await neg.fill('#neg-direccion', 'Jr. Asamblea 200, Huamanga');
    await neg.locator('.mapa-selector').click({ position: { x: 200, y: 120 } });
    await neg.getByText('Ubicación marcada').waitFor();
    await neg.fill('#neg-contacto', '966 000 222');
    await neg.getByRole('button', { name: 'Enviar solicitud' }).click();
    await confirmarEn(neg);                                          // enviar la solicitud
    const link = neg.locator('dialog.pago-link');
    await link.waitFor();                                            // el plan Plus trae link de Izipay: código de solicitud y «Ya pagué»
    const textoLink = await link.innerText();
    assert.match(textoLink, /Paga con Izipay/); assert.match(textoLink, /Plus/); assert.match(textoLink, /LY-[A-Z0-9]+/); assert.match(textoLink, /Ya pagué/);
    await link.getByRole('button', { name: 'Simular pago (demostración)' }).click();   // el simulador sigue disponible en pruebas
    const pago = neg.locator('dialog.confirmar:not(.pago-link)');
    await pago.waitFor();                                            // confirmación del pago: plan, monto y moneda
    const texto = await pago.innerText();
    assert.match(texto, /Plus/); assert.match(texto, /25.00 PEN/); assert.match(texto, /no se cobra dinero/);
    await pago.locator('.confirmar-acciones button').last().click();
    await neg.getByRole('button', { name: 'Pagar (aprobar)' }).click();   // página del simulador
    await neg.getByText('Pago recibido').waitFor({ timeout: 15000 });
    assert.equal(new URL(neg.url()).hash, "#/mi-espacio?pestana=negocio");   // el parámetro pago se limpia de la URL
    await neg.screenshot({ path: path.join(out, 'web-pago-simulador.png') });
    await ctx.close();
  });
  await paso('Servicios sin sesión: detrás de la puerta y sin contacto en la API', async () => {
    const anon = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    const p2 = await anon.newPage();
    await p2.route(/wikimedia|openstreetmap|googleusercontent|cartocdn|arcgisonline|opentopomap/, r => r.abort());
    await p2.goto(BASE + '/#/servicios');
    await p2.locator('#puerta').waitFor();
    const { items } = await (await p2.request.get(BASE + '/api/v1/publicidad/directorio?rubro=hospedaje')).json();
    const hostal = items.find(n => n.negocio === 'Hostal Portal de Piedra');
    assert.ok(hostal && hostal.requiere_sesion);
    assert.equal(hostal.contacto, null);
    await anon.close();
  });
  await paso('Registro con correo institucional, reporte y recuperación de clave', async () => {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    const p = await ctx.newPage();
    p.on('pageerror', e => errores.push(e.message));
    await p.route(/wikimedia|openstreetmap|googleusercontent|cartocdn|arcgisonline|opentopomap/, r => r.abort());
    await p.goto(BASE + '/#/inicio');
    await p.locator('#puerta').waitFor();
    await p.locator('#acceso-bienvenida').getByRole('button', { name: 'Crear cuenta nueva' }).click();
    // El diálogo enfoca el primer campo al cambiar de pestaña: se espera ese foco antes de escribir.
    await p.waitForFunction(() => document.activeElement && document.activeElement.id === 'registro-nombre');
    await p.fill('#registro-nombre', 'Rosa Estudiante');
    await p.fill('#registro-correo', 'rosa.e@unsch.edu.pe');
    await p.getByText('Correo institucional: perfecto').waitFor();
    await p.fill('#registro-clave', 'corta');
    await p.locator('#form-registro button.boton-principal').click();
    await p.locator('#acceso-estado', { hasText: 'al menos 8' }).waitFor();
    await p.fill('#registro-clave', 'huamanga2026');
    assert.equal(await p.inputValue('#registro-nombre'), 'Rosa Estudiante');
    await p.locator('#form-registro button.boton-principal').click();
    await p.locator('#puerta').waitFor({ state: 'hidden' });
    await cerrarAvisos(p);
    // Reporta una publicación de otra persona.
    await p.locator('.post', { hasText: 'Viajera de Prueba' }).first().locator('.post-reportar').click();
    await p.getByLabel('Spam o publicidad engañosa').check();
    await p.fill('#reporte-detalle', 'Ofrece pagos por adelantado');
    await p.getByRole('button', { name: 'Enviar reporte' }).click();
    await p.getByText('Gracias. El equipo revisará tu reporte.').waitFor();
    // Sale, falla la clave, recupera y entra con la nueva.
    await p.locator('.perfil-flotante [data-salir] button').click();
    await confirmarEn(p);
    await p.locator('#puerta').waitFor();
    await p.locator('#acceso-bienvenida').getByRole('button', { name: 'Iniciar sesión' }).click();
    await p.waitForFunction(() => document.activeElement && document.activeElement.id === 'entrar-correo');
    await p.fill('#entrar-correo', 'rosa.e@unsch.edu.pe');
    await p.fill('#entrar-clave', 'otraclave99');
    await p.locator('#form-entrar button.boton-principal').click();
    await p.locator('#acceso-estado', { hasText: 'Correo o clave incorrectos.' }).waitFor();
    await p.getByRole('button', { name: '¿Olvidaste tu clave?' }).click();
    await p.fill('#recuperar-correo', 'rosa.e@unsch.edu.pe');
    await p.locator('#form-recuperar button[type=submit]').click();
    // Recuperación por código: el doble de pruebas guarda el código fijo 246810 en lugar de enviar el correo.
    await p.getByRole('heading', { name: 'Crea tu nueva clave' }).waitFor();
    await p.locator('#acceso-estado', { hasText: 'código de 6 dígitos' }).waitFor();
    await p.fill('#recuperar-codigo', '246810');
    await p.fill('#recuperar-clave', 'retablos2027');
    await p.fill('#recuperar-clave2', 'retablos2027');
    await p.locator('#form-recuperar-codigo button[type=submit]').click();
    await confirmarEn(p);
    await p.locator('#puerta').waitFor({ state: 'hidden' });
    await cerrarAvisos(p);
    await p.locator('.perfil-flotante [data-salir] button').click();
    await confirmarEn(p);
    await p.locator('#puerta').waitFor();
    await p.locator('#acceso-bienvenida').getByRole('button', { name: 'Iniciar sesión' }).click();
    await p.waitForFunction(() => document.activeElement && document.activeElement.id === 'entrar-correo');
    await p.fill('#entrar-correo', 'rosa.e@unsch.edu.pe');
    await p.fill('#entrar-clave', 'retablos2027');
    await p.locator('#form-entrar button.boton-principal').click();
    await p.locator('#puerta').waitFor({ state: 'hidden' });
    assert.equal((await (await p.request.get(BASE + '/api/v1/auth/me')).json()).nombre, 'Rosa Estudiante');
    await ctx.close();
  });
  await paso('Administración resuelve reportes, quita fotos y da de baja varias cuentas', async () => {
    await page.goto(BASE + '/#/admin?seccion=reportes');
    const rep = page.locator('.admin-fila', { hasText: 'Spam o publicidad engañosa' });
    await rep.getByText('Ofrece pagos por adelantado').waitFor();
    await rep.getByRole('button', { name: 'Desestimar' }).click();
    await confirmarEn(page);
    await page.getByText('Sin reportes pendientes').waitFor();
    await page.goto(BASE + '/#/admin?seccion=contenido');
    await page.locator('.admin-pieza img.admin-foto').first().waitFor();
    const conFoto = page.locator('.admin-pieza', { has: page.locator('img.admin-foto') });
    await conFoto.first().waitFor();
    const antes = await conFoto.count();
    assert.ok(antes >= 1);
    await conFoto.first().getByRole('button', { name: 'Quitar foto' }).click();
    await confirmarEn(page);
    await page.getByText('Foto eliminada').waitFor();
    await page.waitForFunction(n => document.querySelectorAll('.admin-pieza img.admin-foto').length === n - 1, antes);
    await page.goto(BASE + '/#/admin?seccion=cuentas');
    for (const nombre of ['Cuenta Sospechosa', 'Rosa Estudiante']) {
      await page.locator('.admin-fila', { hasText: nombre }).locator('input[type=checkbox]').check();
    }
    await page.getByText('2 seleccionadas').waitFor();
    await page.getByRole('button', { name: 'Suspender seleccionadas' }).click();
    await confirmarEn(page, 'Cuentas falsas creadas en serie');
    await page.getByText('2 cuentas suspendidas').waitFor();
    await page.locator('.admin-fila', { hasText: 'Rosa Estudiante' }).getByRole('button', { name: 'Reactivar' }).waitFor();
    await page.screenshot({ path: path.join(out, 'web-admin-cuentas.png') });
  });
  await paso('Administración agrega, edita y retira un lugar con su ubicación', async () => {
    await page.goto(BASE + '/#/admin?seccion=lugares');
    await page.getByRole('button', { name: 'Agregar lugar' }).click();
    await sinDesplazamientoHorizontal(page.locator('dialog.dialogo-negocio'));
    await page.fill('#lugar-nombre', 'Mirador de Acuchimay');
    await page.selectOption('#lugar-tipo', 'cultural');
    await page.fill('#lugar-destino', 'Huamanga');
    await page.fill('#lugar-zona', 'Barrio de Carmen Alto');
    await page.fill('#lugar-resumen', 'Mirador con la mejor vista de Huamanga al atardecer.');
    await page.fill('#lugar-desc', 'Desde lo alto del cerro se ven el valle y las iglesias del centro histórico.');
    await page.locator('.form-lugar .mapa-selector').click({ position: { x: 220, y: 140 } });
    await page.getByText('Ubicación marcada').waitFor();
    await page.fill('#lugar-recom', 'Ve al atardecer\nLleva abrigo');
    await page.getByRole('button', { name: 'Publicar lugar' }).click();
    await confirmarEn(page);
    await page.getByText('Lugar publicado').waitFor();
    const fila = page.locator('.fila-lugar', { hasText: 'Mirador de Acuchimay' });
    await fila.getByRole('button', { name: 'Editar' }).click();
    await page.fill('#lugar-resumen', 'El mejor atardecer de Huamanga, a diez minutos del centro.');
    await page.getByRole('button', { name: 'Guardar cambios' }).click();
    await confirmarEn(page);
    await page.getByText('Cambios guardados').waitFor();
    await page.goto(BASE + '/#/explorar?q=acuchimay');
    await page.locator('.celda', { hasText: 'Mirador de Acuchimay' }).click();
    await page.getByText('El mejor atardecer de Huamanga').first().waitFor();
    assert.match(await page.locator('#como-llegar a', { hasText: 'Abrir la ruta en Google Maps' }).getAttribute('href'), /google\.com\/maps\/dir/);
    await page.goto(BASE + '/#/admin?seccion=lugares');
    await page.locator('.fila-lugar', { hasText: 'Mirador de Acuchimay' }).getByRole('button', { name: 'Retirar' }).click();
    await confirmarEn(page);
    await page.locator('.fila-lugar', { hasText: 'Mirador de Acuchimay' }).getByRole('button', { name: 'Publicar de nuevo' }).waitFor();
  });
  await paso('Mapa con capas, lugares, terminales y cómo llegar', async () => {
    await page.goto(BASE + '/#/mapa');
    await page.locator('.mapa-grande .pin-etiqueta').first().waitFor();
    assert.equal(await page.locator('.leaflet-control-layers').count(), 1);
    assert.equal(await page.locator('.leaflet-control-scale').count(), 1);
    await page.locator('.mapa-grande .pin-etiqueta.tipo-arqueologico').first().click();
    const ruta = await page.locator('.mapa-tarjeta a', { hasText: 'Google Maps' }).getAttribute('href');
    assert.match(ruta, /^https:\/\/www\.google\.com\/maps\/dir\/\?api=1&destination=/);
    await page.locator('.mapa-tarjeta a', { hasText: 'Abrir ficha' }).waitFor();
    await page.getByRole('tab', { name: 'Terminales' }).click();
    await page.locator('.mapa-grande .pin-etiqueta').first().waitFor();
    await page.screenshot({ path: path.join(out, 'web-mapa.png') });
  });
  await paso('Cómo llegar verifica la ubicación: pide permiso, explica si falla y deja seguir con permiso', async () => {
    const ctx = page.context();
    await ctx.route(/google\.com\/maps/, r => r.abort());
    const abrirTarjeta = async () => {
      await page.goto(BASE + '/#/mapa');
      await page.reload();
      await page.locator('.mapa-grande .pin-etiqueta.tipo-arqueologico').first().click();
      return page.locator('.mapa-tarjeta a', { hasText: 'Google Maps' });
    };
    const dialogo = page.locator('dialog.confirmar [data-ubic-ventana]');
    // 1) Sin permiso concedido: explica para qué se usa y deja decir «Ahora no» sin abrir nada.
    let enlace = await abrirTarjeta();
    let abrio = false; const alAbrir = () => { abrio = true; }; ctx.on('page', alAbrir);
    await enlace.click();
    await dialogo.getByRole('heading', { name: 'Activa tu ubicación para ir a este sitio' }).waitFor();
    await dialogo.getByRole('button', { name: 'Ahora no' }).click();
    await dialogo.waitFor({ state: 'detached' });
    await page.waitForTimeout(300);
    assert.equal(abrio, false);
    // 2) Acepta pero el equipo no da la ubicación: se explica cómo activarla y se ofrece marcar el punto en el mapa.
    await enlace.click();
    await dialogo.getByRole('button', { name: 'Permitir ubicación' }).click();
    await dialogo.getByRole('button', { name: 'Marcar mi punto en el mapa' }).waitFor();
    await dialogo.getByRole('button', { name: 'Abrir Google Maps igual' }).waitFor();
    await dialogo.getByRole('button', { name: 'Marcar mi punto en el mapa' }).click();
    await page.locator('.check-manual input').waitFor();
    assert.equal(await page.locator('.check-manual input').isChecked(), true);
    ctx.off('page', alAbrir);
    // 2b) Acepta en el diálogo y el navegador la concede: como ya hubo espera, aparece «Abrir la ruta» (enlace real) y al pulsarlo se abre la pestaña.
    enlace = await abrirTarjeta();
    await enlace.click();
    await dialogo.getByRole('button', { name: 'Permitir ubicación' }).waitFor();
    await ctx.grantPermissions(['geolocation'], { origin: new URL(BASE).origin });
    await ctx.setGeolocation({ latitude: -13.1588, longitude: -74.2239 });
    await dialogo.getByRole('button', { name: 'Permitir ubicación' }).click();
    const abrirLa = dialogo.getByRole('link', { name: 'Abrir la ruta' });
    await abrirLa.waitFor();
    assert.equal(await abrirLa.getAttribute('target'), '_blank');
    const [pestana] = await Promise.all([ctx.waitForEvent('page'), abrirLa.click()]);
    await pestana.close();
    await ctx.clearPermissions();
    // 3) Con la ubicación concedida el enlace sigue directo, sin diálogo, y el botón del mapa muestra que está activa.
    await ctx.grantPermissions(['geolocation'], { origin: new URL(BASE).origin });
    await ctx.setGeolocation({ latitude: -13.1588, longitude: -74.2239 });
    enlace = await abrirTarjeta();
    await page.locator('.barra-fila .boton[data-ubic="activa"]').waitFor();
    const [abierta] = await Promise.all([ctx.waitForEvent('page'), enlace.click()]);
    assert.equal(await dialogo.count(), 0);
    await abierta.close();
    await ctx.clearPermissions();
  });
  await paso('Guía de turismo: acreditación privada obligatoria, aprobación y propuesta de un lugar', async () => {
    await page.goto(BASE + '/#/mi-espacio?pestana=negocio');
    assert.equal(await page.locator('.planes-negocio .plan-guia, .planes-negocio .plan-guia_prueba').count(), 0);   // el público no ve los planes de guía
    await page.getByRole('button', { name: 'Registrarme como guía' }).click();   // abre el formulario con el rubro «Guía de turismo»
    const ventana = page.locator('dialog.dialogo-negocio');
    await ventana.waitFor();
    const acred = ventana.locator('fieldset', { hasText: 'Acreditación de guía de turismo' });
    await acred.waitFor({ state: 'visible' });
    await page.getByText('Carné o credencial de guía oficial vigente (MINCETUR / DIRCETUR)', { exact: true }).waitFor();
    await ventana.getByText('Pedimos tu certificado para proteger a los viajeros de estafas.').waitFor();
    const opciones = await page.locator('#neg-plan option').allInnerTexts();
    assert.equal(opciones.length, 2);                                                                              // solo los planes de guía
    assert.ok(opciones[0].startsWith('Prueba Guía') && opciones[1].startsWith('Plan Guía'));
    assert.equal(await page.locator('#neg-plan').inputValue(), 'guia_prueba');
    assert.equal(await ventana.getByText(/Disponible con el Plan Guía/).count(), 0);            // la prueba no muestra bloqueos: oculta fotos, local, libro y enlace
    assert.equal(await page.locator('#gf-enlace').isVisible(), false);
    assert.equal(await page.locator('#gf-libro').isVisible(), false);
    await page.fill('#neg-nombre', 'Wilber Quispe, guía oficial');
    await page.fill('#neg-ruc', '20100055237');
    await page.fill('#neg-desc', 'Guía oficial en Huamanga, Wari y Vilcashuamán.');
    await page.fill('#neg-contacto', '966 000 333');
    await ventana.getByRole('button', { name: 'Enviar solicitud' }).click();
    await page.locator('#aviso').getByText('Escribe tu nombre completo tal como figura').waitFor({ state: 'visible' });   // la identificación es obligatoria desde el inicio
    await page.fill('#acred-nombre', 'Wilber Quispe Huamán');
    await ventana.getByRole('button', { name: 'Enviar solicitud' }).click();
    await page.locator('#aviso').getByText('Escribe un número de carné válido').waitFor({ state: 'visible' });
    await page.fill('#acred-carne', 'gt-12345');
    await ventana.getByRole('button', { name: 'Enviar solicitud' }).click();
    await page.locator('#aviso').getByText('Sube tu acreditación de guía').waitFor({ state: 'visible' });   // sin certificado no se envía
    await acred.locator('input[type=file]').setInputFiles(foto);
    await acred.getByText('e2e-foto.jpg').waitFor();
    await ventana.getByRole('button', { name: 'Enviar solicitud' }).click();
    await page.locator('#aviso').getByText('Escribe tu apodo o nombre de guía').waitFor({ state: 'visible' });   // en la prueba todo lo básico es obligatorio
    await page.fill('#gf-apodo', 'Wilber');
    await page.locator('input[name=gf_servicio][value=arqueologia]').check();
    await page.fill('#gf-anios', '8');
    await page.fill('#gf-exp', 'Guío en Wari y Quinua desde hace años.');
    await page.locator('.guia-lugares-lista input').first().check();
    await page.fill('#gf-plus', 'Recorridos al amanecer en quechua y español');
    await page.fill('#gf-numero', '966 000 111');
    await ventana.getByRole('button', { name: 'Enviar solicitud' }).click();
    await confirmarEn(page);
    await ventana.waitFor({ state: 'detached' });
    await page.goto(BASE + '/#/admin?seccion=negocios');
    const tarjeta = page.locator('.admin-fila', { hasText: 'Wilber Quispe, guía oficial' });
    await tarjeta.getByText('Acreditación del guía').waitFor();
    const enlace = await tarjeta.getByRole('link', { name: 'Ver acreditación' }).getAttribute('href');
    assert.match(enlace, /^\/api\/v1\/publicidad\/acreditaciones\/acred-[0-9a-f]{32}\.jpg$/);
    assert.equal((await page.request.get(BASE + enlace)).status(), 200);                  // administración la ve
    const anon = await browser.newContext();
    assert.equal((await anon.request.get(BASE + enlace)).status(), 401);                  // el público no
    await anon.close();
    for (const caja of await tarjeta.locator('input[type=checkbox]').all()) { await caja.check(); await page.waitForTimeout(150); }
    await tarjeta.getByRole('button', { name: 'Aprobar' }).click();
    await confirmarEn(page);
    await page.locator('.admin-fila', { hasText: 'Wilber Quispe, guía oficial' }).getByText('aprobada').waitFor();
    // Ya acreditado: la Prueba Guía empieza al aprobar; «Mi negocio» ofrece proponer un lugar (solo Arqueología o Naturaleza).
    await page.goto(BASE + '/#/mi-espacio?pestana=negocio');
    await page.getByText('Tu Prueba Guía termina en').first().waitFor();
    await page.getByRole('button', { name: 'Proponer un lugar' }).click();
    const propuesta = page.locator('dialog.dialogo-negocio');
    await propuesta.waitFor();
    assert.deepEqual(await propuesta.locator('#prop-tipo option').allInnerTexts(), ['Arqueología', 'Naturaleza']);
    await propuesta.locator('#prop-nombre').fill('Mirador de Pampa Galeras');
    await propuesta.locator('#prop-destino').fill('Lucanas');
    await propuesta.locator('#prop-desc').fill('Llanura alta con vicuñas y vistas amplias del altiplano.');
    await propuesta.locator('.mapa-selector').click({ position: { x: 200, y: 120 } });
    await propuesta.getByText('Ubicación marcada').waitFor();
    await propuesta.getByRole('button', { name: 'Enviar a revisión' }).click();
    await page.locator('#aviso').getByText('Sube al menos una foto del lugar').waitFor({ state: 'visible' });
    await propuesta.locator('input[type=file]').setInputFiles(foto);
    await propuesta.locator('.foto-negocio img').waitFor();
    await propuesta.getByRole('button', { name: 'Enviar a revisión' }).click();
    await confirmarEn(page);
    await page.locator('.propuestas-guia').getByText('En revisión').waitFor();                  // queda en revisión, no se publica sola
    assert.equal((await page.request.get(BASE + '/api/v1/catalogo/lugares/mirador-de-pampa-galeras')).status(), 404);
    await page.goto(BASE + '/#/admin?seccion=lugares');                                           // administración la revisa y la publica
    const propuesto = page.locator('.propuestos-guias .fila-lugar', { hasText: 'Mirador de Pampa Galeras' });
    await propuesto.waitFor();
    await propuesto.getByRole('button', { name: 'Publicar', exact: true }).click();
    await confirmarEn(page);
    await page.locator('.propuestos-guias').waitFor({ state: 'detached' });
    await page.goto(BASE + '/#/lugar/mirador-de-pampa-galeras');
    await page.locator('.aporte-guia', { hasText: 'Aportado por guía acreditado: Wilber Quispe, guía oficial' }).waitFor();
    await page.goto(BASE + '/#/admin?seccion=lugares');
    await page.getByRole('button', { name: 'Aportados por guías (1)' }).click();
    const fila = page.locator('.fila-lugar', { hasText: 'Mirador de Pampa Galeras' });
    await fila.getByText('Aportado por guía: Wilber Quispe, guía oficial').waitFor();
    await page.waitForFunction(() => document.querySelectorAll('.fila-lugar').length === 1);   // el filtro deja solo los de guías
    await page.goto(BASE + '/#/servicios?rubro=guia');
    await page.locator('.ficha-guia').waitFor();
    await page.getByText('Guía verificado').first().waitFor();
    await page.getByText('Recorridos al amanecer en quechua y español').first().waitFor();                       // «Mi plus» destacado
    assert.equal(await page.locator('.ficha-guia a[href^="https://wa.me/51966000111"]').count(), 1);               // un solo número: WhatsApp...
    assert.equal(await page.locator('.ficha-guia a[href="tel:+51966000111"]').count(), 1);                         // ...y Llamar
    await page.goto(BASE + '/#/admin?seccion=guias');
    const guia = page.locator('.admin-fila', { hasText: 'Wilber Quispe, guía oficial' });
    await guia.getByRole('button', { name: 'Editar mi ficha' }).waitFor();
    await guia.getByText('Acreditación del guía').waitFor();
    await page.screenshot({ path: path.join(out, 'web-guia.png') });
  });
  await paso('Móvil sin desbordes y movimiento reducido', async () => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.goto(BASE + '/#/inicio');
    await page.locator('.post').first().waitFor();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert.ok(await page.locator('.riel-lista').isVisible());
    await page.screenshot({ path: path.join(out, 'web-movil.png') });
  });
  assert.deepEqual(errores, []);
  await fs.writeFile(path.join(out, 'web-navegador.json'), JSON.stringify({ fecha: new Date().toISOString(), estado: 'PASS', pasos, googleReal: 'PENDIENTE: requiere proyecto Supabase con Google habilitado' }, null, 2));
  console.log(`E2E: ${pasos.length} pasos aprobados.`);
} catch (error) {
  await page.screenshot({ path: path.join(out, 'e2e-fallo.png'), fullPage: true }).catch(() => {});
  throw error;
} finally {
  await fs.rm(foto, { force: true });
  await browser.close();
}
