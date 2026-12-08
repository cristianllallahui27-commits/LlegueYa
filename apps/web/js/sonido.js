// Sonido suave al navegar: una nota corta tipo quena, generada en el navegador con Web Audio
// (sin archivos ni servicios externos). Cada sección suena con una nota de la escala pentatónica
// andina. Muy bajo volumen, solo tras un toque de la persona, y se puede apagar en Mi cuenta.
const CLAVE = 'ly:sonido';
// Escala pentatónica menor en La (La, Do, Re, Mi, Sol), la de muchos huaynos.
const NOTAS = [440.0, 523.25, 587.33, 659.25, 783.99, 880.0, 1046.5];
let ctx = null;

export function sonidoActivo() {
  try { return localStorage.getItem(CLAVE) !== '0'; } catch { return true; }
}

export function cambiarSonido(activo) {
  try { localStorage.setItem(CLAVE, activo ? '1' : '0'); } catch { /* sin almacenamiento */ }
  if (!activo) detenerChaski();
}

export function sonar(indice = 0) {
  if (!sonidoActivo() || document.hidden) return;
  const Contexto = window.AudioContext || window.webkitAudioContext;
  if (!Contexto) return;
  try {
    ctx = ctx || new Contexto();
    if (ctx.state === 'suspended') ctx.resume();
    const t = ctx.currentTime;
    const f = NOTAS[Math.abs(indice) % NOTAS.length];
    const volumen = ctx.createGain();
    volumen.gain.setValueAtTime(0.0001, t);
    volumen.gain.exponentialRampToValueAtTime(0.05, t + 0.02);   // ataque suave, como un soplo
    volumen.gain.exponentialRampToValueAtTime(0.0001, t + 0.32);
    const filtro = ctx.createBiquadFilter();
    filtro.type = 'lowpass';
    filtro.frequency.value = 2400;
    // Cuerpo de la nota (triangular, cálida) con un leve vibrato.
    const nota = ctx.createOscillator();
    nota.type = 'triangle';
    nota.frequency.setValueAtTime(f * 0.97, t);
    nota.frequency.exponentialRampToValueAtTime(f, t + 0.05);
    const vibrato = ctx.createOscillator(), hondo = ctx.createGain();
    vibrato.frequency.value = 6;
    hondo.gain.value = f * 0.008;
    vibrato.connect(hondo).connect(nota.frequency);
    // Aire de la quena: un armónico muy bajo.
    const aire = ctx.createOscillator(), aireVol = ctx.createGain();
    aire.type = 'sine';
    aire.frequency.value = f * 2;
    aireVol.gain.value = 0.18;
    aire.connect(aireVol).connect(filtro);
    nota.connect(filtro).connect(volumen).connect(ctx.destination);
    [nota, vibrato, aire].forEach(o => { o.start(t); o.stop(t + 0.34); });
  } catch { /* el audio es un adorno: si falla, no pasa nada */ }
}

// ---------------------------------------------------------------- Chaski: música «Breath of the Andes»
// Dos tramos de la misma pista (recortados en apps/web/sonidos): al iniciar sesión suena 0:01 → 0:18 y, en cada aviso nuevo, 0:15 → 0:52.
// Si llega un aviso mientras suena el de inicio de sesión, no se corta ni se superpone: sigue la misma pista hasta 0:52.
const ENTRADA = { archivo: 'sonidos/chaski-entrada.mp3', desde: 1 };   // segundo de la pista donde empieza cada archivo
const AVISO = { archivo: 'sonidos/chaski-aviso.mp3', desde: 15 };
const FIN_ENTRADA = 18;

// ¿Se puede pasar ya del archivo de entrada al de aviso? `pos` = segundos reproducidos del archivo de entrada.
// ya: sí, y `offset` es el segundo del archivo de aviso que corresponde a ese mismo punto de la pista; si no, `falta` segundos.
export function traspasoAviso(pos) {
  const t = ENTRADA.desde + pos;
  return t >= AVISO.desde ? { ya: true, offset: t - AVISO.desde } : { ya: false, falta: AVISO.desde - t };
}

// ¿Esta carga de la app es un inicio de sesión real? Las marcas («ly_saludo» al entrar por la puerta, «?estado=bienvenido» al volver de
// Google) se consumen una sola vez, así que recargar o cambiar de vista no vuelve a sonar; renovar la sesión en silencio no deja marca.
export const esInicioDeSesion = ({ saludo, estadoUrl, hayUsuario }) => Boolean(hayUsuario) && (Boolean(saludo) || estadoUrl === 'bienvenido');

const pistas = {};
const pista = (clave, def) => {
  if (!pistas[clave]) { const a = new Audio(def.archivo); a.preload = 'none'; a.volume = 0.85; pistas[clave] = a; }   // se descarga al primer uso
  return pistas[clave];
};
let extender = false;       // llegó un aviso cuando la entrada aún no pasaba de 0:15
let esperando = [];         // peticiones que el navegador rechazó por falta de gesto
let oyenteGesto = false;

const jugar = (a, desde = 0) => { try { a.currentTime = desde; } catch { /* aún sin metadatos: empieza desde el inicio */ } return Promise.resolve(a.play()).then(() => true, () => false); };

function traspasar(offset) {
  extender = false;
  pista('entrada', ENTRADA).pause();
  return jugar(pista('aviso', AVISO), Math.max(0, offset));
}

function reproducir(tipo) {
  const entrada = pista('entrada', ENTRADA), aviso = pista('aviso', AVISO);
    if (tipo === 'aviso') {
    if (!aviso.paused) return Promise.resolve(true);        // ya suena
    if (!entrada.paused) {                                  // suena la entrada: la misma pista continúa hasta 0:52
      const p = traspasoAviso(entrada.currentTime);
      if (p.ya) return traspasar(p.offset);
      extender = true;                                      // se traspasa al llegar a 0:15
      return Promise.resolve(true);
    }
    return jugar(aviso);
  }
  if (!entrada.paused || !aviso.paused) return Promise.resolve(true);
  return jugar(entrada);
}

let enlazado = false;
function enlazarEntrada() {
  if (enlazado) return; enlazado = true;
  const entrada = pista('entrada', ENTRADA);
  entrada.addEventListener('timeupdate', () => { if (extender && !entrada.paused) { const p = traspasoAviso(entrada.currentTime); if (p.ya) traspasar(p.offset); } });
  entrada.addEventListener('ended', () => { if (extender) traspasar(FIN_ENTRADA - AVISO.desde); });
}

// El navegador solo permite audio tras un clic o una tecla: lo rechazado queda pendiente con un único oyente.
function pedirGesto() {
  if (oyenteGesto || typeof document === 'undefined') return;
  oyenteGesto = true;
  const ir = () => {
    document.removeEventListener('click', ir); document.removeEventListener('keydown', ir);
    oyenteGesto = false;
    const todas = esperando; esperando = [];
    const lista = todas.filter(x => x.forzar || sonidoActivo());   // si mientras tanto se apagó el sonido, lo pendiente no suena
    todas.filter(x => !lista.includes(x)).forEach(x => x.resolver(false));
    if (!lista.length) return;
    const tipo = lista.some(x => x.tipo === 'aviso') ? 'aviso' : 'entrada';   // el aviso cubre a la entrada: nunca dos audios
    reproducir(tipo).then(ok => lista.forEach(x => x.resolver(ok)));
  };
  document.addEventListener('click', ir, { once: true });
  document.addEventListener('keydown', ir, { once: true });
}

function solicitar(tipo, forzar) {
  if ((!forzar && !sonidoActivo()) || typeof document === 'undefined' || document.hidden || typeof Audio === 'undefined') return Promise.resolve(false);
  enlazarEntrada();
  const previa = esperando.find(x => x.tipo === tipo);   // ya hay una petición igual pendiente: se comparte, no se acumulan
  if (previa) { previa.forzar = previa.forzar || forzar; return previa.promesa; }
  const pendiente = { tipo, forzar };
  pendiente.promesa = new Promise(resolver => {
    pendiente.resolver = resolver;
    reproducir(tipo).then(ok => { if (ok) resolver(true); else { esperando.push(pendiente); pedirGesto(); } });
  });
  return pendiente.promesa;
}

// Música de un aviso nuevo (0:15 → 0:52). Devuelve una promesa: true cuando suena (si el navegador la bloqueó, espera al primer clic o tecla).
// El texto ya no se usa (antes lo decía una voz); se conserva la firma. `forzar` (botón «Probar») ignora la preferencia de sonido apagado.
export function sonarChaski(texto, { forzar = false } = {}) { return solicitar('aviso', forzar); }

// Música al iniciar sesión (0:01 → 0:18).
export function sonarEntrada() { return solicitar('entrada', false); }

// Apagar el sonido detiene la música que esté sonando y descarta lo que esperaba un gesto.
export function detenerChaski() {
  extender = false;
  Object.values(pistas).forEach(a => a.pause());
  const l = esperando; esperando = [];
  l.forEach(x => x.resolver(false));
}
