// Se carga antes que el resto: quien entra por workers.dev o por www pasa a la dirección oficial con la misma ruta, query y hash.
import { destinoOficial } from './dominio.js';

const destino = destinoOficial(location.href);
if (destino) location.replace(destino);
