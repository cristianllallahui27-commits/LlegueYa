// Lógica del borde de LlegueYa (probada en tests/jest/unidad/borde.test.mjs). El punto de entrada es borde.js.
// Borde de LlegueYa en Cloudflare Workers (plan gratuito).
//
//  · La web (apps/web) se sirve como «static assets»: gratis, ilimitado y desde la CDN.
//  · /api/* pasa por este Worker, que:
//      1. Balancea entre varios backends (ORIGENES) con afinidad por sesión: la misma
//         cookie ly_session cae siempre en el mismo backend (las sesiones viven en memoria).
//         ORIGENES_RESPALDO lista backends de respaldo (p. ej. un segundo Render free en otra región): NO reciben tráfico
//         normal, solo cuando todos los activos están pausados o acaban de fallar, y SOLO para GET/HEAD sin cookie ly_session (navegación
//         pública): escrituras, /auth/* y peticiones con sesión nunca van al respaldo (sus sesiones y PKCE viven en memoria del activo).
//      2. Hace failover: si un backend no responde, lo marca caído 30 s y usa el siguiente.
//         «No responde» = error de conexión, timeout, 502/503/504 o el 404 de Render con
//         `x-render-routing: no-server` (servicio inexistente o dormido). Si ninguno responde, el
//         visitante recibe un 503 JSON con `mantenimiento: true` (el front lo muestra como aviso).
//      3. Cachea en el borde las lecturas públicas del catálogo (solo sin sesión y solo si
//         el backend las declara públicas con Cache-Control).
//      4. Firma cada petición con X-LlegueYa-Borde para que el backend rechace accesos directos.
//  · Además actúa como API Gateway (ver gateway.js): tabla de rutas por servicio con 404/405 propios, límite de
//    peticiones por IP en rutas sensibles (429), tope de tamaño del cuerpo (413), X-Request-Id y Server-Timing,
//    caché de fotos públicas del catálogo, cabeceras de seguridad uniformes y un reintento si el backend despierta.

import { rutaParaDecidir, limitarCuerpo, resolverServicio, grupoDeLimite, GRUPOS_LIMITE, crearLimitadorMemoria, limiteDeCuerpo, idDePeticion, esFotoCatalogo, esMusicaCatalogo, aplicarSeguridad } from './gateway.js';
import { destinoOficial, DOMINIO_OFICIAL, DOMINIOS_ANTERIORES } from '../../../../apps/web/js/dominio.js';   // misma función que usa el navegador (js/oficial.js)
export * from './gateway.js';
export { destinoOficial };

export const RUTAS_PUBLICAS = ['/api/v1/catalogo/lugares', '/api/v1/catalogo/mapa', '/api/v1/catalogo/destinos'];
// Respaldo en KV (binding opcional RESPALDO): última respuesta 200 JSON de estas lecturas públicas, para servirla si el origen cae.
// Solo se respaldan estas URL EXACTAS (ruta + query), las que pide la web sin sesión: así un atacante no puede llenar KV con
// variantes de query (q, pagina...) ni con rutas inventadas. Las de administración nunca se respaldan.
export const RESPALDO_URLS = new Set([
  '/api/v1/catalogo/lugares?limite=48', '/api/v1/catalogo/lugares?limite=12',
  '/api/v1/catalogo/mapa', '/api/v1/catalogo/destinos', '/api/v1/catalogo/musica', '/api/v1/catalogo/sonido-aviso', '/api/v1/eventos',
]);
export const RESPALDO_ESCRITURAS_MAX = 100;   // tope de escrituras a KV por aislamiento y por día (el límite gratis de la cuenta es 1000/día)
export const RESPALDO_CLAVES_MAX = 50;        // tamaño máximo del mapa en memoria
const COOKIE_SESION = /(^|;\s*)ly_session=/;   // basta que la cookie exista, aunque venga vacía
export const RESPALDO_INTERVALO_MS = 10 * 60_000;   // como mucho una escritura cada 10 min por clave (límite gratis: 1000 escrituras/día)
const RESPALDO_TTL_S = 30 * 24 * 3600;
export function esRespaldable(request, url) {
  if (request.method !== 'GET' || COOKIE_SESION.test(request.headers.get('cookie') || '')) return false;
  return RESPALDO_URLS.has(url.pathname + url.search);
}
const claveRespaldo = url => 'r:' + url.pathname + url.search;   // corta: la lista blanca limita las URL
export const PAUSA_CAIDO_MS = 30_000;
const IDEMPOTENTES = new Set(['GET', 'HEAD']);
// El callback de OAuth consume el «code»: repetirlo lo invalidaría, así que nunca se reintenta.
const RUTA_SIN_REINTENTO = '/api/v1/auth/callback';
const REINTENTABLES = new Set([502, 503, 504]);
// Render free tarda ~1 min en despertar: el timeout al origen debe cubrir el arranque en frío.
export const TIMEOUT_ORIGEN_MS = 75_000;
// Con respaldo configurado, un GET al activo espera menos antes de pasar al respaldo (que sí puede estar despertando: 75 s).
export const TIMEOUT_ACTIVO_CON_RESPALDO_MS = 30_000;
export const TIMEOUT_RESPALDO_MS = 75_000;
export const MENSAJE_NO_DISPONIBLE = 'El servidor está despertando, intenta en unos segundos';
export const REINTENTO_DESPIERTA_MS = 5_000;   // espera antes del único reintento de un GET cuando el backend no responde
export const RONDA_RAPIDA_MS = 20_000;         // solo se reintenta si el fallo fue rápido (no un timeout de 75 s)
export const TIMEOUT_CALENTAR_MS = 60_000;     // cubre el arranque en frío de Render (~50 s)
export const RETRY_AFTER_DESPIERTA_S = '15';

// Un 404 o 503 JSON del backend (FastAPI, con su detail) NO es una caída: solo el de Render sin servidor o un 502/503/504 no JSON.
export function origenCaido(r) {
  if ((r.headers.get('x-render-routing') || '').toLowerCase() === 'no-server') return true;
  // 502/503/504 de un proxy o de Render (no JSON) = caída; un 503 JSON del propio backend (con su detail) pasa tal cual.
  return REINTENTABLES.has(r.status) && !/json/i.test(r.headers.get('content-type') || '');
}

export function listarOrigenes(texto) {
  return String(texto || '').split(',').map(s => s.trim().replace(/\/+$/, '')).filter(s => /^https?:\/\/[^\s/]+$/.test(s));
}

export function leerCookie(cabecera, nombre) {
  for (const parte of String(cabecera || '').split(';')) {
    const [k, ...v] = parte.trim().split('=');
    if (k === nombre) return v.join('=');
  }
  return null;
}

// FNV-1a de 32 bits: reparte sesiones de forma estable entre backends.
export function hash(texto) {
  let h = 0x811c9dc5;
  for (let i = 0; i < texto.length; i++) { h ^= texto.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
  return h;
}

// Orden de intento: primero el backend «dueño» de la sesión (o uno al azar), luego el resto;
// los marcados como caídos van al final, por si todos lo están.
// Con `respaldo`: activos vivos, respaldos vivos, activos caídos, respaldos caídos. Sin respaldo es idéntico al orden de siempre.
export function ordenDeIntento(origenes, sesion, caidos, ahora, azar = Math.random, respaldo = []) {
  const vivo = o => !(caidos.get(o) > ahora);
  const rotar = (lista) => {
    const n = lista.length;
    if (!n) return [];
    const inicio = sesion ? hash(sesion) % n : Math.floor(azar() * n);
    return lista.map((_, i) => lista[(inicio + i) % n]);
  };
  const activos = rotar(origenes);
  const reservas = rotar(respaldo);
  return [...activos.filter(vivo), ...reservas.filter(vivo), ...activos.filter(o => !vivo(o)), ...reservas.filter(o => !vivo(o))];
}

// Respaldos efectivos: sin repetidos y sin los que ya son activos.
export function listarRespaldos(env) {
  const activos = new Set(listarOrigenes(env.ORIGENES));
  return [...new Set(listarOrigenes(env.ORIGENES_RESPALDO))].filter(o => !activos.has(o));
}

export function esCacheable(request, url) {
  return request.method === 'GET' && !leerCookie(request.headers.get('cookie'), 'ly_session')
    && RUTAS_PUBLICAS.some(r => url.pathname === r || url.pathname.startsWith(r + '/'));
}

export function respuestaGuardable(response) {
  const cc = (response.headers.get('cache-control') || '').toLowerCase();
  return response.status === 200 && !response.headers.has('set-cookie')
    && /(s-maxage|public)/.test(cc) && !/(private|no-store)/.test(cc);
}


export function crearBorde({ fetch: pedir = (...a) => fetch(...a), cache = null, ahora = () => Date.now(), azar = Math.random, timeoutMs = TIMEOUT_ORIGEN_MS,
  esperar = (ms) => new Promise(r => setTimeout(r, ms)), generarId = () => crypto.randomUUID() } = {}) {
  const caidos = new Map();   // memoria del aislamiento: suficiente para un failover pasivo
  const memoria = crearLimitadorMemoria(ahora);
  const respaldados = new Map();   // clave → { h, t }: evita releer KV en cada petición dentro del mismo aislamiento (máx. RESPALDO_CLAVES_MAX)
  const escrituras = [];            // instantes de las escrituras recientes a KV (tope diario por aislamiento)
  const recordar = (clave, dato) => { if (!respaldados.has(clave) && respaldados.size >= RESPALDO_CLAVES_MAX) respaldados.delete(respaldados.keys().next().value); respaldados.set(clave, dato); };

  // Guarda en KV el cuerpo (copia ya clonada) solo si cambió y han pasado 10 min desde la última escritura de esa clave.
  async function guardarRespaldo(kv, clave, copia) {
    try {
      const t = ahora();
      const previo = respaldados.get(clave);
      if (previo && t - previo.t < RESPALDO_INTERVALO_MS) return;
      const texto = await copia.text();
      const h = hash(texto).toString(16) + ':' + texto.length;
      const actual = await kv.getWithMetadata(clave, 'text');
      const meta = (actual && actual.metadata) || {};
      if (meta.h === h) { recordar(clave, { h, t }); return; }
      if (meta.t && t - meta.t < RESPALDO_INTERVALO_MS) { recordar(clave, { h: meta.h, t: meta.t }); return; }   // otro aislamiento escribió hace poco
      while (escrituras.length && t - escrituras[0] > 24 * 3600_000) escrituras.shift();
      if (escrituras.length >= RESPALDO_ESCRITURAS_MAX) return;   // tope global alcanzado
      escrituras.push(t);
      await kv.put(clave, texto, { metadata: { h, t }, expirationTtl: RESPALDO_TTL_S });
      recordar(clave, { h, t });
    } catch { /* el respaldo nunca debe romper la respuesta */ }
  }

  // Si la respuesta es un 200 JSON la guarda; si el origen falló (5xx, timeout o red) sirve la última copia de KV.
  async function conRespaldo(env, request, url, r, ctx) {
    const kv = env.RESPALDO;
    if (!kv || typeof kv.getWithMetadata !== 'function' || !esRespaldable(request, url)) return r;
    const clave = claveRespaldo(url);
    if (r.status === 200 && /json/i.test(r.headers.get('content-type') || '') && !r.headers.has('set-cookie')) {
      const tarea = guardarRespaldo(kv, clave, r.clone());
      if (ctx && ctx.waitUntil) ctx.waitUntil(tarea); else await tarea;
      return r;
    }
    if (r.status < 500) return r;
    try {
      const v = await kv.get(clave, 'text');
      if (v == null) return r;
      try { if (r.body) r.body.cancel(); } catch { /* sin cuerpo */ }
      return new Response(v, { status: 200, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store', 'X-Respaldo-Borde': 'KV' } });
    } catch { return r; }
  }

  // Una ronda por los backends en orden de intento. Devuelve la Response o null si ninguno respondió.
  async function ronda(request, url, env, origenes, respaldo, cuerpo, reintenta, idPeticion, medidas) {
    const sesion = leerCookie(request.headers.get('cookie'), 'ly_session');
    const orden = ordenDeIntento(origenes, sesion, caidos, ahora(), azar, respaldo);
    for (const [i, origen] of orden.entries()) {
      const esRespaldo = respaldo.includes(origen);
      const inicioIntento = ahora();
      const cabeceras = new Headers(request.headers);
      cabeceras.set('X-LlegueYa-Borde', env.BORDE_CLAVE || '');
      // IP real del visitante (set sobrescribe lo que mande el cliente); el backend solo la usa con la firma válida.
      cabeceras.set('X-LlegueYa-IP', request.headers.get('cf-connecting-ip') || '');
      cabeceras.set('X-Request-Id', idPeticion);
      cabeceras.set('X-Forwarded-Host', url.host);
      cabeceras.set('X-Forwarded-Proto', url.protocol.replace(':', ''));
      try {
        const r = await pedir(origen + url.pathname + url.search, {
          method: request.method, headers: cabeceras, body: cuerpo, redirect: 'manual',
          ...(typeof AbortSignal !== 'undefined' && AbortSignal.timeout ? { signal: AbortSignal.timeout(esRespaldo ? TIMEOUT_RESPALDO_MS : (respaldo.some(o => !(caidos.get(o) > ahora())) ? Math.min(timeoutMs, TIMEOUT_ACTIVO_CON_RESPALDO_MS) : timeoutMs)) } : {}),
        });
        if (origenCaido(r)) {
          caidos.set(origen, ahora() + PAUSA_CAIDO_MS);
          if (esRespaldo && ahora() - inicioIntento < RONDA_RAPIDA_MS) medidas.respaldoRapido = true;
          try { if (r.body) r.body.cancel(); } catch { /* cuerpo ya consumido */ }
          if (reintenta && i < orden.length - 1) continue;
          return null;   // escritura (no se repite) o último backend
        }
        caidos.delete(origen);
        const salida = new Response(r.body, r);
        salida.headers.set('X-LlegueYa-Backend', esRespaldo ? 'respaldo' : String(origenes.indexOf(origen) + 1));
        return salida;
      } catch {
        if (medidas.excedido) return null;   // cuerpo demasiado grande: no es culpa del backend
        caidos.set(origen, ahora() + PAUSA_CAIDO_MS);
        if (esRespaldo && ahora() - inicioIntento < RONDA_RAPIDA_MS) medidas.respaldoRapido = true;
        if (!reintenta) return null;   // una escritura no se repite: podría duplicarse
      }
    }
    return null;
  }

  async function alBackend(request, url, env, idPeticion, medidas, ruta, tope) {
    const origenes = listarOrigenes(env.ORIGENES);
    if (!origenes.length) return json({ detail: 'El borde no tiene backends configurados (ORIGENES).' }, 500);
    const reintenta = IDEMPOTENTES.has(request.method) && ruta !== RUTA_SIN_REINTENTO;
    let cuerpo = reintenta ? null : request.body;
    // Sin Content-Length válido (chunked) el tope se aplica contando los bytes que pasan.
    if (cuerpo && !IDEMPOTENTES.has(request.method) && !/^[0-9]+$/.test(request.headers.get('content-length') || '')) cuerpo = limitarCuerpo(cuerpo, tope, medidas);
    const t0 = ahora();
    // El respaldo solo atiende navegación pública: GET/HEAD (no el callback) sin cookie de sesión.
    const respaldo = reintenta && !COOKIE_SESION.test(request.headers.get('cookie') || '') ? listarRespaldos(env) : [];
    let r = await ronda(request, url, env, origenes, respaldo, cuerpo, reintenta, idPeticion, medidas);
    if (medidas.excedido) return json({ detail: `El contenido supera el máximo permitido (${Math.round(tope / 1024)} KB).` }, 413);
    // Render free duerme: un GET que falla rápido se repite UNA vez tras una espera corta (las escrituras nunca).
    if (!r && reintenta && (ahora() - t0 < RONDA_RAPIDA_MS || medidas.respaldoRapido)) {
      await esperar(REINTENTO_DESPIERTA_MS);
      for (const o of [...origenes, ...respaldo]) caidos.delete(o);
      r = await ronda(request, url, env, origenes, respaldo, cuerpo, reintenta, idPeticion, medidas);
    }
    medidas.origenMs = ahora() - t0;
    return r || json({ detail: MENSAJE_NO_DISPONIBLE, mantenimiento: true }, 503, { 'retry-after': RETRY_AFTER_DESPIERTA_S });
  }

  // Devuelve null si pasa, o { esperaS } si la IP superó el límite del grupo.
  async function limitar(request, env, grupo) {
    const g = GRUPOS_LIMITE[grupo];
    const clave = `${grupo}:${request.headers.get('cf-connecting-ip') || 'sin-ip'}`;
    const binding = env[g.binding];
    if (binding && typeof binding.limit === 'function') {
      try { return (await binding.limit({ key: clave })).success ? null : { esperaS: g.ventanaS }; }
      catch { return null; }   // si el servicio de límites falla, no se tumba el acceso
    }
    const r = memoria.revisar(clave, g.limite, g.ventanaS);   // respaldo sin binding
    return r.ok ? null : { esperaS: r.esperaS };
  }

  // Cron Trigger (SOLO los ORIGENES activos; el respaldo se deja dormir para no gastar las 750 h gratis): un GET /api/v1/health por backend para que Render free no se duerma. Sin reintentos; solo registra el estado.
  async function calentar(env) {
    const origenes = listarOrigenes(env.ORIGENES);
    await Promise.all(origenes.map(async (origen, i) => {
      try {
        const r = await pedir(origen + '/api/v1/health', {
          method: 'GET', redirect: 'manual',
          headers: { 'X-LlegueYa-Borde': env.BORDE_CLAVE || '', 'X-Request-Id': generarId() },
          ...(typeof AbortSignal !== 'undefined' && AbortSignal.timeout ? { signal: AbortSignal.timeout(TIMEOUT_CALENTAR_MS) } : {}),
        });
        try { if (r.body) r.body.cancel(); } catch { /* sin cuerpo */ }
        console.log(`calentar backend ${i + 1}: ${r.status}`);
      } catch (e) {
        console.log(`calentar backend ${i + 1}: error (${e && e.name ? e.name : 'desconocido'})`);   // nunca el mensaje ni la clave
      }
    }));
  }

  return {
    async scheduled(_evento, env, ctx) {
      const tarea = calentar(env);
      if (ctx && ctx.waitUntil) ctx.waitUntil(tarea); else await tarea;
    },
    async fetch(request, env, ctx) {
      const url = new URL(request.url);
      const t0 = ahora();
      if (!url.pathname.startsWith('/api/') && url.pathname !== '/__borde/salud') {
        // Portada: quien llega por *.workers.dev o www pasa al dominio oficial (301, con la misma ruta y query; el hash lo conserva el navegador).
        if ((request.method === 'GET' || request.method === 'HEAD') && (url.pathname === '/' || url.pathname === '/index.html')) {
          const anteriores = env.DOMINIOS_ANTERIORES ? String(env.DOMINIOS_ANTERIORES).split(',') : DOMINIOS_ANTERIORES;
          const destino = destinoOficial(url, env.DOMINIO_OFICIAL || DOMINIO_OFICIAL, anteriores);
          if (destino) return new Response(null, { status: 301, headers: { location: destino, 'cache-control': 'public, max-age=3600' } });
        }
        return env.ASSETS.fetch(request);
      }
      const idPeticion = idDePeticion(request.headers.get('x-request-id'), generarId);
      const medidas = {};
      // Todas las respuestas del gateway salen con identificador, tiempos y cabeceras de seguridad uniformes.
      const cerrar = (r, servicio) => {
        const h = r.headers;
        h.set('X-Request-Id', idPeticion);
        if (servicio) h.set('X-LlegueYa-Servicio', servicio.id);
        h.set('Server-Timing', `borde;dur=${Math.max(0, ahora() - t0)}` + (medidas.origenMs !== undefined ? `, origen;dur=${medidas.origenMs}` : ''));
        aplicarSeguridad(h, { csp: true });
        return r;
      };

      if (url.pathname === '/__borde/salud') {
        const origenes = listarOrigenes(env.ORIGENES);
        // Público: solo ok/degradado, sin revelar cuántos backends hay ni cuáles están caídos.
        const hayCaidos = origenes.some((o) => caidos.get(o) > ahora());
        return cerrar(json({ estado: hayCaidos ? 'degradado' : 'ok' }));
      }

      // 1. Enrutamiento explícito (sobre la ruta decodificada; al backend se reenvía url.pathname intacto)
      const ruta = rutaParaDecidir(url.pathname);
      if (ruta === null) return cerrar(json({ detail: 'La ruta está mal codificada.' }, 400));
      const servicio = resolverServicio(ruta);
      if (!servicio) return cerrar(json({ detail: 'Ruta no encontrada en el gateway.', ruta: url.pathname }, 404));
      if (!servicio.metodos.includes(request.method)) {
        return cerrar(json({ detail: 'Método no permitido para esta ruta.' }, 405, { allow: servicio.metodos.join(', ') }), servicio);
      }

      // 3. Tamaño del cuerpo (por Content-Length; el backend vuelve a validar el contenido)
      const longitud = Number(request.headers.get('content-length'));
      const tope = limiteDeCuerpo(request.method, ruta);
      if (Number.isFinite(longitud) && longitud > tope) {
        return cerrar(json({ detail: `El contenido supera el máximo permitido (${Math.round(tope / 1024)} KB).` }, 413), servicio);
      }

      // 2. Límite de peticiones por IP en rutas sensibles
      const grupo = grupoDeLimite(request.method, ruta);
      if (grupo) {
        const exceso = await limitar(request, env, grupo);
        if (exceso) {
          return cerrar(json({ detail: 'Demasiadas solicitudes. Espera un momento e inténtalo de nuevo.' }, 429, { 'retry-after': String(exceso.esperaS) }), servicio);
        }
      }

      // 5. Caché del borde: lecturas públicas del catálogo (sin sesión) y fotos públicas del catálogo
      const almacen = cache || (typeof caches !== 'undefined' ? caches.default : null);
      const foto = esFotoCatalogo(request.method, ruta) && !request.headers.has('range');
      const musica = esMusicaCatalogo(request.method, ruta);
      const rango = musica ? request.headers.get('range') : null;
      if (almacen && (foto || musica || esCacheable(request, url))) {
        const clave = new Request(url.toString(), { method: 'GET' });   // la clave nunca incluye cookies
        // Con Range, cache.match responde el tramo (206) a partir del archivo entero guardado.
        const consulta = rango ? new Request(url.toString(), { method: 'GET', headers: { range: rango } }) : clave;
        const guardada = await almacen.match(consulta);
        if (guardada) {
          const r = new Response(guardada.body, guardada);
          r.headers.set('X-Cache-Borde', 'HIT');
          return cerrar(r, servicio);
        }
        // La música se pide al origen SIN Range para guardar el 200 completo; el tramo lo responde la caché.
        let pedido = request;
        if (rango) { const h = new Headers(request.headers); h.delete('range'); pedido = new Request(request, { headers: h }); }
        const r = await alBackend(pedido, url, env, idPeticion, medidas, ruta, tope);
        let guardado = false;
        if (respuestaGuardable(r)) {
          const copia = r.clone();
          const guardar = almacen.put(clave, copia);
          if (ctx && ctx.waitUntil) ctx.waitUntil(guardar); else await guardar;
          guardado = true;
        }
        if (rango && guardado) {
          const tramo = await almacen.match(consulta);
          if (tramo) { const t = new Response(tramo.body, tramo); t.headers.set('X-Cache-Borde', 'MISS'); return cerrar(t, servicio); }
        }
        r.headers.set('X-Cache-Borde', 'MISS');
        return cerrar(await conRespaldo(env, request, url, r, ctx), servicio);
      }
      return cerrar(await conRespaldo(env, request, url, await alBackend(request, url, env, idPeticion, medidas, ruta, tope), ctx), servicio);
    },
  };
}

function json(datos, estado, extra = {}) {
  return new Response(JSON.stringify(datos), { status: estado, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store', ...extra } });
}
