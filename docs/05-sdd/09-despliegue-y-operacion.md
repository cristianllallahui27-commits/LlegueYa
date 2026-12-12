# 09 · Despliegue y operación

[Índice](README.md) · [Anterior](08-seguridad.md) · [Siguiente](10-trazabilidad-y-validacion.md)

> **Estado:** este capítulo se actualizó en el Sprint 3 con el despliegue implementado (§9.1 a §9.6). La topología propuesta originalmente (Nginx, siete procesos, RabbitMQ, Storage) se conserva en §9.7 como evolución prevista. Documentación del sprint: [Sprint 3](../08-sprint3/README.md).

## 9.1 Topología implementada

El navegador entra por un **Worker de Cloudflare** (`llegueya-borde`, en `https://llegueya.lat`, dominio de prueba actual; `*.workers.dev` queda como respaldo técnico y redirige a la dirección oficial) que sirve `apps/web` como activos estáticos y reenvía `/api/*` con una cabecera firmada (`X-LlegueYa-Borde`, más `X-LlegueYa-IP` con la IP real) al **backend Docker en Render** (servicio `llegueya-api`, plan free, región Virginia): un gateway FastAPI que ejecuta los siete servicios en un solo proceso. Los datos y la autenticación están en **Supabase** (PostgreSQL por *Session pooler* y Auth con correo, código y Google). **Google Gemini** es externo y opcional: solo redacta, y únicamente desde el backend. El proveedor de teselas es externo y lo consulta el navegador.

[Vista de despliegue canónica](../../modelo-c4/Despliegue-e-infraestructura.md). La distribución física no cambia la propiedad por esquema ni la regla de dependencia interior. Arquitectura as-built y decisiones: [Sprint 3, Doc. 1](../08-sprint3/01-arquitectura-implementada.md).

## 9.2 Unidades de despliegue y configuración

| Unidad | Proveedor y exposición |
|---|---|
| Worker `llegueya-borde` | Cloudflare Workers; único punto público. Solo `/api/*` y `/__borde/*` ejecutan código; lo demás son activos estáticos. Config: `infra/cloudflare/borde/wrangler.jsonc` |
| `llegueya-api` | Render Web Service Docker. Escucha en el puerto de `PORT`; usuario sin root; *healthcheck* `/api/v1/health`. Rechaza con 403 las peticiones a `/api/*` sin la cabecera firmada del Worker (candado de origen, `BORDE_CLAVE`). Config: `Dockerfile`, `render.yaml` |
| PostgreSQL y Auth | Supabase. El backend usa los logins `llegueya_catalogo` y `llegueya_comunidad`, que hacen `set local role svc_*`; nunca `postgres` ni `service_role` |
| Gemini | Google AI, API REST `generateContent`; clave solo en el entorno del backend |
| CI/CD | GitHub Actions (`.github/workflows/ci.yml`) |
| Local con contenedores | `compose.yaml`: aplicación más PostgreSQL 16 con volumen y *healthcheck*; la imagen de la aplicación es la misma que en producción (la base local es `postgres:16-alpine`, en producción es Supabase) |

Los secretos se inyectan al iniciar (variables de Render, secretos de Wrangler, *secrets* de GitHub), no al construir la imagen; `.env.example` y `env.docker.ejemplo` son inventarios vacíos. Tabla completa de variables y su origen: [Sprint 3, Doc. 3](../08-sprint3/03-configuracion.md). Imagen: `python:3.12-slim`; la fijación de versiones por *digest* sigue pendiente (DP05).

Para desarrollo se usa el repositorio en memoria o Docker Compose con datos ficticios; no se comparte la base productiva con pruebas. Docker reduce diferencias de entorno y no elimina errores, fallos de red ni la necesidad de restauración.

## 9.3 Cloudflare, caché y almacenamiento de imágenes

| Tipo de tráfico | Política implementada |
|---|---|
| HTML/CSS/JS públicos | Activos estáticos del Worker, servidos desde Cloudflare sin tocar el backend |
| Lecturas públicas del catálogo (`/api/v1/catalogo/lugares`, `/mapa`, `/destinos`) | Cacheables en el borde solo sin sesión y si el backend declara `Cache-Control` público. La Cache API del Worker funciona (se verificó `X-Cache-Borde: HIT`), también en el dominio propio. Si Render falla, un respaldo opcional en KV sirve la última copia (`X-Respaldo-Borde: KV`). Más en [DESPLIEGUE-RENDER-CLOUDFLARE.md](../06-desarrollo/DESPLIEGUE-RENDER-CLOUDFLARE.md), sección «Dominio llegueya.lat» |
| API privada, sesiones, perfil y asistente | Sin caché compartida: `Cache-Control: no-store` por defecto |
| Fotos subidas | Implementado: un bucket privado de Supabase Storage (`llegueya-fotos`) al que solo accede el backend con la clave secreta; las fotos se sirven desde el backend con las mismas URLs. Sin la clave (local, Docker, pruebas) se usa el disco. Quedan como evolución los originales y derivados, el retiro de EXIF y la CDN para derivados públicos |
| Teselas | Petición directa del navegador al proveedor permitido, con atribución; no se hace *proxy* masivo |

TLS cubre navegador-Worker, Worker-Render, Render-Supabase y Render-Gemini. La CSP fija `connect-src 'self'`: el navegador no habla con terceros salvo teselas e imágenes permitidas y las redirecciones OAuth.

## 9.4 Presupuestos operativos

| Operación | Valor |
|---|---|
| API de consulta normal | Meta p95 ≤ 2 s en el escenario de carga acordado (medida en [Sprint 2](../07-sprint2/07-validacion-atributos-calidad.md) contra el servidor de pruebas, no contra el plan gratuito de producción) |
| Generación Gemini | Tiempo de espera corto y respuesta alternativa por reglas si falla; tope por usuario y por día |
| Carga de foto/evidencia | Límites del capítulo 05; nunca registrar binario o credencial en logs |
| Pool PostgreSQL | Conexión por *Session pooler* de Supabase; comprobar el límite del plan antes de aumentar tráfico |
| Disponibilidad | Medir por capacidad de negocio; un fallo de Gemini no cuenta como caída del asistente porque responde con reglas |
| Arranque en frío | Render free se duerme tras unos 15 minutos sin tráfico y la primera petición tarda cerca de 1 minuto |

Los valores de esta tabla son metas o límites de configuración, no garantías. El dimensionamiento real requiere prueba representativa en un plan de pago.

## 9.5 Observabilidad y recuperación

Implementado: *healthchecks* (`/api/v1/health` y `/__borde/salud`, este último público y sin detalle), registro de peticiones del Worker (`observability` activado), registros del servicio en Render y mensajes de error genéricos sin credenciales ni contenido de conversaciones. Pendiente: `request_id` y correlación entre servicios, métricas y alertas.

Los respaldos de PostgreSQL dependen del plan de Supabase y **no se afirma** ninguna copia ni restauración verificada. Las fotos subidas viven en Supabase Storage, cuyo respaldo depende del plan y tampoco se afirma verificado. RPO 24 h y RTO 8 h siguen siendo metas propuestas para un piloto y deben validarse con un ensayo de restauración documentado después de ejecutarlo.

Un reinicio o redespliegue del backend borra el estado en memoria (sesiones, eventos, negocios, recomendaciones); las fotos subidas se conservan en Storage, aunque queden sin su negocio o evento; las personas deben volver a iniciar sesión.

## 9.6 Liberación, reversión y verificación

Secuencia implementada: *push* o *pull request* en GitHub → Actions ejecuta pytest con PostgreSQL, cobertura por servicio, contrato OpenAPI, Jest, Playwright, k6 (perfil humo) y construcción de la imagen con Compose → en `main`, si todo pasa, Render redespliega solo (`autoDeployTrigger: checksPass`) y el job `desplegar` publica el Worker con `wrangler`. Detalle: [Sprint 3, Doc. 4](../08-sprint3/04-integracion-y-despliegue.md).

- **Reversión:** en Render, redesplegar una versión anterior desde el panel; en Cloudflare, `wrangler rollback`. El *rollback* de aplicación exige compatibilidad del esquema: no se elimina una columna como primer paso.
- **Verificación posterior:** `/api/v1/health` en Render y por el Worker, `/__borde/salud`, 403 en `/api/*` directo a Render y flujo de inicio de sesión.
- **Incidente:** se revocan los accesos afectados (rotación de `BORDE_CLAVE`, claves de Supabase o de Gemini) manteniendo trazabilidad y sin publicar secretos.

## 9.7 Evolución prevista (propuesta original, no implementada)

La propuesta del Sprint 1 sigue siendo el objetivo de crecimiento: Nginx como entrada API y publicación de la web en el origen (`infra/nginx/` **no está adoptado en producción**: es una alternativa para Docker o un VPS); siete procesos independientes con Docker y réplicas; mensajería durable (RabbitMQ) con ejecutores de tareas persistidas en Eventos y Publicidad (lease propuesto de 60 s); Supabase Storage con derivados públicos tras CDN y evidencia privada servida por la API dueña; WAF y reglas de abuso según plan; `request_id`, métricas y alertas; respaldo de base y archivos por separado con restauración ensayada y conciliación de *outbox/inbox*. Antes de cada paso se revisan contratos, permisos de datos y compatibilidad del esquema. La evolución inicial priorizó identidad, catálogo, mapa y lectura social; después calendario, publicidad y planificación asistida, conservando los contratos.
