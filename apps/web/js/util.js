// Lógica pura de la interfaz (sin DOM): se prueba con node --test.

export const TIPOS = {
  arqueologico: 'Arqueología', natural: 'Naturaleza', cultural: 'Historia y cultura',
  gastronomia: 'Dónde comer', artesania: 'Artesanía',
  camping: 'Camping', aventura: 'Aventura', otro: 'Otros',
};
const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
const MESES_CORTOS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];

export function etiquetaTipo(tipo) {
  return TIPOS[tipo] || 'Otros';
}

export function iniciales(nombre) {
  const partes = String(nombre || '').trim().split(/\s+/).filter(Boolean);
  if (!partes.length) return 'V';
  return (partes[0][0] + (partes.length > 1 ? partes[partes.length - 1][0] : '')).toUpperCase();
}

export function tiempoRelativo(iso, ahora = new Date()) {
  const segundos = Math.max(0, Math.round((ahora - new Date(iso)) / 1000));
  if (segundos < 60) return 'ahora';
  const minutos = Math.floor(segundos / 60);
  if (minutos < 60) return `hace ${minutos} min`;
  const horas = Math.floor(minutos / 60);
  if (horas < 24) return `hace ${horas} h`;
  const dias = Math.floor(horas / 24);
  if (dias < 7) return dias === 1 ? 'ayer' : `hace ${dias} días`;
  const f = new Date(iso);
  return `${f.getUTCDate()} ${MESES_CORTOS[f.getUTCMonth()]}`;
}

// Fechas de eventos llegan como AAAA-MM-DD (sin hora): se leen sin zona horaria.
export function partesFecha(iso) {
  const [a, m, d] = iso.split('-').map(Number);
  return { anio: a, mes: m - 1, dia: d, mesCorto: MESES_CORTOS[m - 1], mesLargo: MESES[m - 1] };
}

export function rangoFechas(inicio, fin) {
  const a = partesFecha(inicio), b = partesFecha(fin);
  if (inicio === fin) return `${a.dia} de ${a.mesLargo} de ${a.anio}`;
  if (a.mes === b.mes && a.anio === b.anio) return `${a.dia} al ${b.dia} de ${a.mesLargo} de ${a.anio}`;
  return `${a.dia} de ${a.mesLargo} al ${b.dia} de ${b.mesLargo} de ${b.anio}`;
}

export function agruparPorMes(eventos) {
  const grupos = [];
  for (const e of eventos) {
    const p = partesFecha(e.inicio);
    const clave = `${p.mesLargo} ${p.anio}`;
    const ultimo = grupos[grupos.length - 1];
    if (ultimo && ultimo.mes === clave) ultimo.eventos.push(e);
    else grupos.push({ mes: clave, eventos: [e] });
  }
  return grupos;
}

// El muro mezcla experiencias de viajeros con lugares del catálogo, sin repetir
// lugares y sin inventar actividad: si no hay publicaciones, se ven solo lugares.
export function intercalar(publicaciones, lugares, cada = 2) {
  const salida = [];
  let i = 0;
  const pendientes = [...lugares];
  for (const p of publicaciones) {
    salida.push({ tipo: 'publicacion', dato: p });
    i += 1;
    if (i % cada === 0 && pendientes.length) salida.push({ tipo: 'lugar', dato: pendientes.shift() });
  }
  for (const l of pendientes) salida.push({ tipo: 'lugar', dato: l });
  return salida;
}

export function leerRuta(hash) {
  const [ruta, consulta = ''] = String(hash || '').replace(/^#\/?/, '').split('?');
  const [vista, ...resto] = ruta.split('/');
  const filtros = Object.fromEntries(new URLSearchParams(consulta));
  const validas = ['inicio', 'explorar', 'mapa', 'terminales', 'calendario', 'servicios', 'willaq-uma', 'mi-espacio', 'lugar', 'admin', 'legal'];
  if (!validas.includes(vista)) return { vista: 'inicio', parametro: null, filtros: {} };
  const parametro = resto.join('/') || null;
  if (vista === 'lugar' && !/^[a-z0-9-]{1,80}$/.test(parametro || '')) return { vista: 'inicio', parametro: null, filtros: {} };
  return { vista, parametro, filtros };
}

export const FOTO_MAXIMA = 5 * 1024 * 1024;
export const FOTO_ENTRADA_MAXIMA = 40 * 1024 * 1024;   // tope de lo que se intenta procesar en el teléfono
const TIPOS_FOTO = ['image/jpeg', 'image/png', 'image/webp'];

// Antes de preparar: solo mira el tipo (JPG, PNG, WebP y HEIC/HEIF, que el navegador intentará leer).
// El tamaño real se comprueba con validarFoto sobre la foto ya comprimida.
export function validarFotoEntrada(archivo) {
  if (!archivo) return null;
  const heic = /^image\/hei[cf]$/.test(archivo.type);
  // type vacío u octet-stream (algunas galerías de Android): se acepta salvo que la extensión diga otra cosa; imagen.js mira los bytes.
  const ambiguo = !archivo.type || archivo.type === 'application/octet-stream';
  const ext = ((archivo.name || '').match(/\.([a-z0-9]+)$/i) || [])[1];
  if (ambiguo ? ext && !/^(jpe?g|png|webp|hei[cf])$/i.test(ext) : (!TIPOS_FOTO.includes(archivo.type) && !heic)) return 'Solo se aceptan fotos JPG, PNG, WebP o HEIC.';
  if (archivo.size > FOTO_ENTRADA_MAXIMA) return 'La foto es demasiado grande (más de 40 MB).';
  return null;
}

// Después de preparar: lo que se envía al servidor.
export function validarFoto(archivo) {
  if (!archivo) return null;
  if (!TIPOS_FOTO.includes(archivo.type)) return 'Solo se aceptan fotos JPG, PNG o WebP.';
  if (archivo.size > FOTO_MAXIMA) return 'La foto supera los 5 MB.';
  return null;
}

export function textoLikes(n) {
  if (!n) return 'Sé el primero en darle me gusta';
  return n === 1 ? '1 me gusta' : `${n.toLocaleString('es-PE')} me gusta`;
}

export function textoComentarios(n) {
  if (!n) return 'Comentar';
  return n === 1 ? 'Ver 1 comentario' : `Ver los ${n} comentarios`;
}

export const MENSAJE_SERVIDOR_NO_DISPONIBLE = 'El servidor se está iniciando o no está disponible. Espera un minuto y vuelve a intentarlo.';
export const MENSAJE_SERVIDOR_FALLO = 'Algo falló en el servidor. Vuelve a intentarlo.';

// ¿La respuesta de una ruta /api indica que el servidor no está disponible (arrancando, caído o sin desplegar)?
// `estado` 0 = error de red o timeout. Los errores normales del backend traen JSON con `detail` y NO cuentan.
export function servidorNoDisponible({ estado, tipoContenido = '', datos = null } = {}) {
  const json = /json/i.test(String(tipoContenido));
  if (estado === 0) return true;
  if (datos && datos.mantenimiento === true) return true;              // JSON de mantenimiento del Worker
  // Un 502/503/504 con JSON y detail de texto es un error normal del backend: se muestra ese detail.
  if ([502, 503, 504].includes(estado)) return !(json && datos && typeof datos.detail === 'string');
  if ((estado === 404 || estado >= 500) && !json) return true;         // p. ej. el 404 text/plain de Render sin servidor
  if (estado >= 200 && estado < 300 && /html/i.test(String(tipoContenido))) return true;   // un proxy devolvió una página, no la API
  return false;
}

// Una sesión solo está confirmada con un objeto de usuario válido (la respuesta 200 de /me).
export function sesionConfirmada(datos) {
  return Boolean(datos) && typeof datos === 'object' && !Array.isArray(datos)
    && ['id', 'correo', 'nombre'].some(k => typeof datos[k] === 'string' || typeof datos[k] === 'number');
}

export function mensajeEstadoAcceso(estado, configurado) {
  if (estado === 'suspendida') return 'Esta cuenta está suspendida por incumplir las normas de la comunidad. Si crees que es un error, escribe al equipo de LlegueYa.';
  if (!configurado) return 'Las cuentas se activan cuando el proyecto Supabase está configurado.';
  if (estado === 'error') return 'No pudimos completar el acceso. Vuelve a intentarlo.';
  if (estado === 'configuracion') return 'Falta configurar Google en Supabase. Mientras tanto, entra con tu correo.';
  return null;
}

// Misma regla que el servidor (identidad/dominio.py): 8 a 72 caracteres, con letras y números.
export function problemaClave(clave) {
  const c = String(clave || '');
  if (c.length < 8) return 'La clave necesita al menos 8 caracteres.';
  if (c.length > 72) return 'La clave admite como máximo 72 caracteres.';
  if (!/[A-Za-zÁÉÍÓÚáéíóúÑñ]/.test(c) || !/\d/.test(c)) return 'Combina letras y números en tu clave.';
  return null;
}

export function esCorreoInstitucional(correo) {
  return /@([a-z0-9-]+\.)*(edu(\.[a-z]{2})?|unsch\.edu\.pe)$/i.test(String(correo || '').trim());
}

// Ofertas de un negocio: descarta filas vacías y normaliza el precio (vacío = «consultar»).
export function limpiarOfertas(filas, maximo = 8) {
  return (filas || []).map(f => ({ nombre: String(f.nombre || '').trim(), precio_desde: String(f.precio_desde ?? '').trim(), detalle: String(f.detalle || '').trim() }))
    .filter(f => f.nombre).slice(0, maximo);
}

// ---------------------------------------------------------------- Burbuja de Willaq Uma
// Mantiene la burbuja dentro de la pantalla (margenInferior deja libre la barra móvil).
export function limitarPosicion(x, y, ancho, alto, vw, vh, margenInferior = 12) {
  const m = 8;
  return {
    x: Math.round(Math.min(Math.max(m, x), Math.max(m, vw - ancho - m))),
    y: Math.round(Math.min(Math.max(m, y), Math.max(m, vh - alto - margenInferior))),
  };
}

// Abre la conversación junto a la burbuja: hacia el lado con más espacio.
export function colocarPanel(burbuja, vw, vh) {
  const m = 12;
  const movil = vw < 720;
  const ancho = movil ? vw - 16 : Math.min(400, vw - 2 * m);
  const alto = Math.min(movil ? Math.round(vh * 0.72) : 600, vh - 2 * m);
  const centroX = burbuja.left + burbuja.width / 2;
  let left = movil ? 8 : (centroX > vw / 2 ? burbuja.right - ancho : burbuja.left);
  let top = burbuja.top + burbuja.height / 2 > vh / 2 ? burbuja.top - m - alto : burbuja.bottom + m;
  left = Math.min(Math.max(m / 2, left), vw - ancho - m / 2);
  top = Math.min(Math.max(m, top), vh - alto - m);
  return { left: Math.round(left), top: Math.round(top), ancho: Math.round(ancho), alto: Math.round(alto) };
}

// ---------------------------------------------------------------- Saludo de Willaq Uma
// Primera vez: se presenta completo. Vuelve después de un rato: saluda según la hora.
// Conversación seguida (menos de 3 horas): no repite el saludo.
export const PAUSA_PARA_SALUDAR_MS = 3 * 60 * 60 * 1000;

export function saludoPorHora(fecha) {
  const h = fecha.getHours();
  if (h >= 5 && h < 12) return 'Buenos días';
  if (h >= 12 && h < 19) return 'Buenas tardes';
  return 'Buenas noches';
}

export function tipoDeSaludo(registro, ahora) {
  if (!registro || !Number.isFinite(registro.ultima)) return 'presentacion';
  return ahora.getTime() - registro.ultima >= PAUSA_PARA_SALUDAR_MS ? 'regreso' : 'ninguno';
}

export function precioSoles(monto) {
  const n = Number(monto);
  return n === 0 ? 'Gratis' : `S/ ${n.toFixed(2)}`;
}

// Ruta en Google Maps hasta un punto (la abre el visitante; LlegueYa no conoce su ubicación).
// Con el nombre de un lugar turístico, Google encuentra el sitio exacto (si solo recibe coordenadas,
// muestra la dirección de la calle más cercana, que confunde). Los negocios van con coordenadas.
export function enlaceComoLlegar(lat, lon, nombre = '') {
  const n = v => Number(v).toFixed(6);
  const destino = nombre ? encodeURIComponent(`${nombre}, Ayacucho, Perú`) : `${n(lat)},${n(lon)}`;
  return `https://www.google.com/maps/dir/?api=1&destination=${destino}`;
}

// Evita decir dos veces lo mismo: quita de la descripción las frases cuyas palabras clave ya están en el resumen.
export function sinRepetir(texto, resumen) {
  const claves = frase => (String(frase).toLowerCase().match(/[a-záéíóúñü]{5,}/g) || []);
  const conocidas = new Set(claves(resumen));
  const frases = String(texto || '').match(/[^.!?]+[.!?]+/g) || [String(texto || '')];
  const utiles = frases.map(f => f.trim()).filter(f => {
    const k = claves(f);
    return !k.length || k.filter(w => conocidas.has(w)).length / k.length < .5;
  });
  return utiles.length ? utiles : frases.map(f => f.trim());
}

// Precio de un plan en soles o dólares, con su periodo ("/ mes", "/ año").
export function precioPlan(plan) {
  const n = Number(plan.precio);
  if (n === 0) return 'Gratis';
  const simbolo = plan.moneda === 'USD' ? 'US$' : 'S/';
  const periodo = { 30: 'mes', 31: 'mes', 365: 'año', 366: 'año' }[plan.duracion_dias] || `${plan.duracion_dias} días`;
  return `${simbolo} ${n.toFixed(2).replace(/\.00$/, '')} / ${periodo}`;
}

// Solo se pintan como enlace direcciones http(s) o rutas internas «#/»; cualquier otro esquema (javascript:, data:…) se descarta.
export function hrefSeguro(url) {
  const u = String(url ?? '').trim();
  return /^https?:\/\/[^\s]+$/i.test(u) || /^#\/[^\s]*$/.test(u) ? u : null;
}

// RUC peruano: 11 dígitos, prefijo 10/15/17/20 y dígito verificador de SUNAT (módulo 11). No consulta a SUNAT.
export function rucValido(ruc) {
  const r = String(ruc ?? '');
  if (!/^\d{11}$/.test(r) || !['10', '15', '17', '20'].includes(r.slice(0, 2))) return false;
  const pesos = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2];
  const suma = pesos.reduce((a, p, i) => a + p * Number(r[i]), 0);
  return Number(r[10]) === (11 - (suma % 11)) % 10;
}

// ---- Programa por día de las fiestas de varios días (lógica pura, sin DOM) ----
export const MAX_DIAS_PROGRAMA = 31;
const DIAS_SEMANA = ['dom', 'lun', 'mar', 'mié', 'jue', 'vie', 'sáb'];
const aIso = f => `${f.getUTCFullYear()}-${String(f.getUTCMonth() + 1).padStart(2, '0')}-${String(f.getUTCDate()).padStart(2, '0')}`;

// Todos los días entre dos fechas AAAA-MM-DD (incluidas), sin zona horaria. Vacío si faltan o están al revés.
export function diasEntre(inicio, fin) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(inicio || '') || !/^\d{4}-\d{2}-\d{2}$/.test(fin || '') || fin < inicio) return [];
  const [a, m, d] = inicio.split('-').map(Number);
  const dias = [];
  for (let i = 0; i < 400; i++) {
    const iso = aIso(new Date(Date.UTC(a, m - 1, d + i)));
    dias.push(iso);
    if (iso === fin) break;
  }
  return dias;
}

// «sáb 14 mar»
export function etiquetaDia(iso) {
  const [a, m, d] = iso.split('-').map(Number);
  return `${DIAS_SEMANA[new Date(Date.UTC(a, m - 1, d)).getUTCDay()]} ${d} ${MESES_CORTOS[m - 1]}`;
}

// Una fila por día del rango, conservando lo escrito en los días que siguen dentro. Máximo MAX_DIAS_PROGRAMA.
export function sincronizarPrograma(inicio, fin, previas = []) {
  const escritas = new Map(previas.map(f => [f.dia, f]));
  return diasEntre(inicio, fin).slice(0, MAX_DIAS_PROGRAMA)
    .map(dia => ({ dia, titulo: escritas.get(dia)?.titulo || '', detalle: escritas.get(dia)?.detalle || '' }));
}

// Cuántos días con texto escrito quedan fuera del rango de fechas actual (no se pierden: vuelven al regresar a esas fechas).
export function diasConTextoFuera(escritos, inicio, fin) {
  const dentro = new Set(diasEntre(inicio, fin).slice(0, MAX_DIAS_PROGRAMA));
  return escritos.filter(p => ((p.titulo || '').trim() || (p.detalle || '').trim()) && !dentro.has(p.dia)).length;
}

// El título «Día N» lo pone la web cuando solo hay detalle: no debe repetirse al mostrarlo.
export const esTituloAutomatico = (titulo, numero) => titulo === `Día ${numero}`;

// Solo las filas con algo escrito se envían; el título es obligatorio si hay detalle (se completa con «Día N»).
export function programaParaEnviar(filas, inicio) {
  return filas.map(f => ({ dia: f.dia, titulo: (f.titulo || '').trim(), detalle: (f.detalle || '').trim() }))
    .filter(f => f.titulo || f.detalle)
    .map(f => ({ ...f, titulo: f.titulo || `Día ${diasEntre(inicio, f.dia).length}` }));
}

// «4 días · 12–15 abr» / «Un día · 12 abr» / «8 días · 28 abr–5 may»
export function duracionEvento(inicio, fin) {
  const n = diasEntre(inicio, fin).length || 1;
  const a = partesFecha(inicio), b = partesFecha(fin);
  if (inicio === fin) return `Un día · ${a.dia} ${a.mesCorto}`;
  const rango = a.mes === b.mes && a.anio === b.anio ? `${a.dia}–${b.dia} ${a.mesCorto}` : `${a.dia} ${a.mesCorto}–${b.dia} ${b.mesCorto}`;
  return `${n} días · ${rango}`;
}

// Entrada del programa de un día concreto, con su número de día («Día 2»); null si ese día no tiene entrada.
export function entradaDelDia(evento, iso) {
  const entrada = (evento.programa || []).find(p => p.dia === iso);
  return entrada ? { numero: diasEntre(evento.inicio, iso).length, ...entrada } : null;
}

// Fecha larga en hora de Lima («3 de diciembre de 2027»), la misma que usa el servidor para los vencimientos.
export function fechaLima(iso) {
  return new Date(iso).toLocaleDateString('es-PE', { timeZone: 'America/Lima', day: 'numeric', month: 'long', year: 'numeric' });
}
