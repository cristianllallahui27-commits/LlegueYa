# 1. Arquitectura implementada

## 1.1 Qué se implementó

La arquitectura del [SDD](../05-sdd/README.md) (servicios de negocio detrás de una entrada única, Clean Architecture dentro de cada servicio, datos en Supabase y borde en Cloudflare) quedó desplegada así:

| Capa | Implementación en producción | Dónde está en el repositorio |
|---|---|---|
| Cliente | Aplicación web en JavaScript puro (módulos ESM) sin compilación | `apps/web/` |
| Borde y estáticos | Worker `llegueya-borde` en `https://llegueya.lat` (dominio de prueba actual; `*.workers.dev` es respaldo técnico): sirve `apps/web` como *static assets* y reenvía `/api/*` al backend con cabecera firmada | `infra/cloudflare/borde/` |
| Entrada API y servicios | Un gateway FastAPI que compone los siete servicios (Identidad, Catálogo, Comunidad, Eventos, Publicidad, Recomendaciones, Asistente) en **un solo proceso**, empaquetado en Docker | `services/gateway/composicion.py`, `Dockerfile` |
| Datos | Supabase PostgreSQL por *Session pooler* con los logins `llegueya_catalogo` y `llegueya_comunidad`, que hacen `set local role svc_*` (RLS activo) | `supabase/migrations/`, `supabase/manual/` |
| Identidad | Supabase Auth (correo y clave, con código de 6 dígitos para verificar la cuenta y para recuperar la clave, y Google OAuth con PKCE); sesión HttpOnly propia del backend | `services/identidad/` |
| IA | Google Gemini por API REST `generateContent`, llamada solo desde el backend y solo para redactar | `services/asistente/` |
| Integración y entrega | GitHub Actions: pruebas, imagen Docker y despliegue; Render redespliega con `autoDeployTrigger: checksPass` | `.github/workflows/ci.yml`, `render.yaml` |

Cada servicio conserva su estructura `dominio.py` → `aplicacion.py` → `infraestructura.py` / `presentacion.py`, y la regla de dependencias se sigue vigilando con `tests/test_arquitectura.py` ([Sprint 2, Doc. 1](../07-sprint2/01-estilo-y-patron-arquitectonico.md)).

### Qué servicio usa qué almacén

| Servicio | Almacén en producción |
|---|---|
| Identidad | Supabase Auth; las sesiones de la aplicación viven en la memoria del proceso |
| Catálogo | PostgreSQL (`DB_CATALOGO_DSN`); caché en proceso con TTL; fotos del catálogo en disco del contenedor |
| Comunidad | PostgreSQL (`DB_COMUNIDAD_DSN`); fotos subidas en disco del contenedor |
| Eventos, Publicidad, Recomendaciones | Memoria del proceso (los puertos de repositorio permiten añadir el adaptador PostgreSQL sin tocar el dominio) |
| Asistente | Sin base propia: lee Catálogo, Eventos, Comunidad y Publicidad; caché de respuestas en memoria |

## 1.2 Frente al SDD: implementado y propuesto

| Elemento del SDD | Estado al cierre del Sprint 3 | Detalle |
|---|---|---|
| Siete servicios con Clean Architecture | Implementado | Código por servicio y prueba de arquitectura |
| Entrada API única | Implementado de otra forma | La entrada es el Worker de Cloudflare más el gateway FastAPI; **no** se usa Nginx |
| Nginx como gateway y publicación de la web | **Propuesta no adoptada en producción** | `infra/nginx/llegueya.conf` quedó en el repositorio como referencia del Sprint 2 (medición con réplicas), pero no forma parte del despliegue ni de `compose.yaml`; lo sustituyen los *static assets* del Worker |
| Siete procesos independientes | **Propuesta conservada, no desplegada** | Solo Identidad, Catálogo y Comunidad tienen `composicion.py` propio y pueden arrancar solos (con verificador de sesión por HTTP mediante `IDENTIDAD_URL`); Eventos, Publicidad, Recomendaciones y Asistente solo corren dentro del gateway. En producción corren todos juntos |
| Dos o más réplicas con *failover* | Implementado en el borde, **inactivo en producción** | El Worker balancea y hace *failover* entre los `ORIGENES` configurados; hoy hay uno solo. Se midió con dos réplicas locales en [Sprint 2, Doc. 7](../07-sprint2/07-validacion-atributos-calidad.md) |
| RabbitMQ y mensajería durable | **Propuesta, no implementada** | No hay *broker*. Los avisos y eventos se resuelven dentro del proceso; `RABBITMQ_CREDENTIAL_FILE` solo figura como inventario en `.env.example` |
| Supabase Storage para fotos | **Implementado (as-built)** | Un bucket **privado** `llegueya-fotos` (prefijos `catalogo/`, `comunidad/`, `negocios/`) al que solo accede el backend con la clave secreta (`services/compartido/almacen.py`, adaptador `AlmacenSupabase`). Se activa si existen `SUPABASE_PROJECT_URL` y `SUPABASE_SECRET_KEY`; sin ellas se usa el disco, como en local, Docker y pruebas. Las fotos se siguen sirviendo desde el backend con las mismas URLs. Aún no hay originales/derivados ni retiro de EXIF |
| Supabase PostgreSQL con un esquema por servicio y RLS | Implementado | 67 tablas, 33 políticas; conexión con roles `svc_*` |
| Adaptadores PostgreSQL de todos los servicios | Parcial | Solo Catálogo y Comunidad; los demás usan memoria |
| Supabase Auth con Google | Implementado | La app OAuth de Google está en modo Prueba |
| Cloudflare CDN y caché del borde | Implementado | Los activos estáticos se sirven desde Cloudflare. La Cache API del Worker funciona (se verificó `X-Cache-Borde: HIT`), también en el dominio propio `llegueya.lat` |
| Gemini como asistente | Implementado como **redactor opcional** | Ver §1.3 y [Doc. 5](05-seguridad-ia-y-cache.md) |
| Observabilidad (logs, métricas, trazas) | Mínima | Registro de peticiones del Worker (`observability` activado), registros del servicio en Render y *healthchecks* |
| Copias de seguridad y RPO/RTO | Dependen del plan de Supabase | No se verificó una restauración; no se afirma |

## 1.3 Decisiones del Sprint 3

| # | Decisión | Por qué | Consecuencia |
|---|---|---|---|
| D1 | **Render** (Web Service Docker, plan free, región Virginia) para el backend | Ejecuta la misma imagen Docker del repositorio sin cambios, tiene plan gratuito y redespliega solo desde `main` cuando el CI pasa (`checksPass`); Virginia es la región más cercana a Perú | El plan free se duerme tras unos 15 minutos sin tráfico; al despertar se pierde el estado en memoria |
| D2 | **Worker de Cloudflare** como única entrada pública (`llegueya.lat`; `*.workers.dev` como respaldo técnico) | Sirve la web como activos estáticos gratuitos desde la CDN y deja a Render solo lo dinámico; da HTTPS; permite firmar cada petición a la API | El backend no es accesible directamente: responde 403 a `/api/*` sin la cabecera `X-LlegueYa-Borde`, salvo `/api/v1/health` |
| D3 | **Un solo backend** (gateway con los siete servicios en un proceso) en lugar de siete despliegues | El plan gratuito ofrece un servicio; un proceso reduce latencia, coste y operación para esta etapa. Las fronteras entre servicios siguen en el código | Se pierde el despliegue y escalado independientes por servicio hasta que se necesite |
| D4 | **Supabase** como base gestionada y proveedor de identidad | Ya estaba en la línea base; el *Session pooler* es compatible con IPv4, que Render necesita; los logins `llegueya_*` mantienen RLS y mínimo privilegio | Supabase Free pausa el proyecto tras 7 días sin actividad |
| D5 | **Gemini solo redacta**: el motor de reglas elige los hechos que recibe el modelo (qué lugares, eventos y negocios se mencionan), y el modelo reescribe los párrafos con esos hechos ya filtrados | Mantiene la regla de producto de que Willaq Uma solo recomienda lo publicado y verificado; limita el daño de una inyección o una alucinación; permite funcionar sin IA | La corrección de cifras, enlaces y contactos no depende del modelo; que no nombre lugares ajenos depende de las instrucciones (riesgo residual, [Doc. 5](05-seguridad-ia-y-cache.md)) |
| D6 | Candado de origen con secreto compartido `BORDE_CLAVE` y confianza en `X-LlegueYa-IP` solo si la firma es válida | Evita saltarse el borde y falsear la IP usada por los límites de intentos | El secreto debe ser idéntico en Render y en el Worker |
| D7 | Despliegue de Render por `autoDeployTrigger: checksPass`, sin *deploy hook* | Un solo mecanismo de redespliegue; un hook adicional causaría doble despliegue | El Worker se publica desde el job `desplegar` del CI |
| D8 | `COMUNIDAD_AUTOPUBLICAR=true` (por defecto y en producción) | Publicar sin revisión previa; administración retira lo que incumpla y atiende reportes | En la demo, una publicación nueva aparece al instante en el muro |
| D9 | Fotos en **Supabase Storage** (bucket privado, servidas por el backend) en lugar del disco del contenedor | El disco de Render free es efímero y borraba las fotos al reiniciar o redesplegar; Storage ya forma parte del proyecto Supabase. Servirlas por el backend conserva las URLs, la CSP (`img-src` sin `supabase.co`) y las reglas de visibilidad de Comunidad (el administrador ve las fotos en revisión) | El backend necesita una clave `sb_secret_` nueva, solo del servidor; si Storage falla, responde 503 genérico (`AlmacenNoDisponible`) |

**Seguridad de las fotos.** El bucket es privado y no tiene políticas para `anon` ni `authenticated`: el navegador nunca habla con Storage. La clave `sb_secret_` existe solo como variable del servidor (Render), nunca en el navegador ni en el repositorio. El backend valida cada imagen por su firma (JPEG, PNG o WebP) y limita el tamaño a 5 MB (el bucket también lo exige). Las fotos de Comunidad respetan la visibilidad de la publicación.

## 1.4 Limitaciones conocidas

| Limitación | Efecto | Salida prevista |
|---|---|---|
| Eventos, negocios (Publicidad), recomendaciones y sesiones viven en memoria | Se pierden al reiniciar, al redesplegar o cuando Render free se duerme (~15 min sin tráfico); se cierran las sesiones. Las **fotos** ya **no se pierden** (están en Storage), pero los registros de negocios y eventos sí, así que sus fotos quedan huérfanas en el bucket | Adaptadores PostgreSQL para esos servicios; sesiones compartidas |
| Render free tarda cerca de 1 minuto en despertar | La primera petición tras una pausa es lenta | Abrir la URL antes de la demostración; plan de pago |
| (resuelto) La Cache API del Worker sí funciona | Se verificó `X-Cache-Borde: HIT`, y ahora también en el dominio propio | Ninguna |
| Un solo backend | El *failover* del borde está inactivo; un fallo del servicio deja la API caída | Segundo origen en `ORIGENES` y sesiones compartidas |
| Google OAuth en modo Prueba | Solo entran los usuarios de prueba registrados | Publicar la pantalla de consentimiento |
| Supabase Free se pausa tras 7 días sin actividad | La base deja de responder hasta reactivarla desde el panel | Mantener actividad o plan de pago |
| Gemini sujeto a cuota | Si se agota o falla, el asistente responde solo con reglas | El respaldo ya está implementado |

## 1.5 Evolución prevista

Se conserva como propuesta, sin comprometer fecha: adaptadores PostgreSQL para Eventos, Publicidad y Recomendaciones; originales y derivados de fotos con retiro de EXIF; sesiones compartidas; un segundo origen para activar el *failover*; dominio propio para la caché del borde; despliegue independiente por servicio y mensajería durable cuando la carga lo justifique. El diseño objetivo sigue descrito en el [SDD](../05-sdd/README.md) y en la [vista de despliegue](../../modelo-c4/Despliegue-e-infraestructura.md).
