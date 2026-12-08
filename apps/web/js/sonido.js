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

// ---------------------------------------------------------------- Chaski: sonido de un aviso nuevo
// El navegador solo permite audio tras un toque o una tecla de la persona: hasta entonces, silencio.
let hayGesto = false;
if (typeof document !== 'undefined') {
  const marcar = () => { hayGesto = true; };
  ['pointerdown', 'keydown', 'touchstart'].forEach(e => document.addEventListener(e, marcar, { capture: true, once: true, passive: true }));
}

let sonando = false;

// Pututo (caracola) sintetizado: grave, soplado, con formante y un leve vibrato.
function sonarPututo() {
  const Contexto = window.AudioContext || window.webkitAudioContext;
  if (!Contexto) return 0;
  try {
    ctx = ctx || new Contexto();
    if (ctx.state === 'suspended') ctx.resume();
    const t0 = ctx.currentTime, dur = 0.95;
    const salida = ctx.createGain();
    salida.gain.setValueAtTime(0.0001, t0);
    salida.gain.exponentialRampToValueAtTime(0.16, t0 + 0.08);          // ataque suave
    salida.gain.setValueAtTime(0.16, t0 + dur - 0.35);
    salida.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);         // caída suave
    const formante = ctx.createBiquadFilter();
    formante.type = 'bandpass'; formante.frequency.value = 700; formante.Q.value = 1.4;
    const voz = ctx.createOscillator(), armonico = ctx.createOscillator(), armVol = ctx.createGain();
    voz.type = 'sawtooth'; armonico.type = 'triangle'; armVol.gain.value = 0.35;
    voz.frequency.setValueAtTime(175, t0);
    voz.frequency.exponentialRampToValueAtTime(201, t0 + 0.18);         // sube ~15 % al inicio
    armonico.frequency.setValueAtTime(350, t0);
    armonico.frequency.exponentialRampToValueAtTime(402, t0 + 0.18);
    const vib = ctx.createOscillator(), vibVol = ctx.createGain();
    vib.frequency.value = 5; vibVol.gain.value = 2.5;
    vib.connect(vibVol); vibVol.connect(voz.frequency); vibVol.connect(armonico.frequency);
    // Soplido: ruido filtrado muy bajo.
    const n = Math.floor(ctx.sampleRate * dur), buf = ctx.createBuffer(1, n, ctx.sampleRate), d = buf.getChannelData(0);
    for (let k = 0; k < n; k++) d[k] = Math.random() * 2 - 1;
    const ruido = ctx.createBufferSource(), ruidoF = ctx.createBiquadFilter(), ruidoV = ctx.createGain();
    ruido.buffer = buf; ruidoF.type = 'bandpass'; ruidoF.frequency.value = 900; ruidoF.Q.value = 0.8; ruidoV.gain.value = 0.10;
    ruido.connect(ruidoF).connect(ruidoV).connect(formante);
    voz.connect(formante); armonico.connect(armVol).connect(formante);
    formante.connect(salida).connect(ctx.destination);
    [voz, armonico, vib, ruido].forEach(o => { o.start(t0); o.stop(t0 + dur + 0.02); });
    return dur;
  } catch { return 0; }
}

// Elige la voz más natural: es-PE, luego es-*; entre ellas «Natural/Online/Neural/Google» y, si se distingue, masculina.
export function elegirVoz(voces) {
  const puntaje = v => {
    const l = String(v.lang || '').toLowerCase().replace('_', '-');
    if (!l.startsWith('es')) return -1;
    let p = l === 'es-pe' ? 100 : 50;
    if (/natural|online|neural|google/i.test(v.name || '')) p += 20;
    if (/alex|jorge|diego|pablo|juan|carlos|male|masculin/i.test(v.name || '')) p += 5;
    return p;
  };
  let mejor = null, mp = -1;
  for (const v of voces || []) { const p = puntaje(v); if (p > mp) { mejor = v; mp = p; } }
  return mejor;
}

function hablarChaski(texto) {
  try {
    if (!('speechSynthesis' in window) || typeof SpeechSynthesisUtterance === 'undefined') { sonando = false; return; }
    const frase = new SpeechSynthesisUtterance(texto);
    frase.lang = 'es-PE'; frase.rate = 0.9; frase.pitch = 0.85; frase.volume = 0.8;
    const voz = elegirVoz(window.speechSynthesis.getVoices());
    if (voz) { frase.voice = voz; frase.lang = voz.lang; }
    frase.onend = frase.onerror = () => { sonando = false; };
    window.speechSynthesis.speak(frase);
  } catch { sonando = false; }
}

// Pututo, pausa de 0,10 s y «¡Chaskiii!». `forzar` (botón «Probar») ignora la preferencia de sonido apagado.
export function sonarChaski(texto = '¡Chaskiii!', { forzar = false } = {}) {
  if ((!forzar && !sonidoActivo()) || document.hidden || sonando) return;
  const activo = hayGesto || (navigator.userActivation && navigator.userActivation.hasBeenActive);
  if (!activo) return;
  sonando = true;
  const dur = sonarPututo();
  setTimeout(() => hablarChaski(texto), (dur + 0.10) * 1000);
  setTimeout(() => { sonando = false; }, (dur + 0.10) * 1000 + 4000);   // por si la voz no avisa que terminó
}
