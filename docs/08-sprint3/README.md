# Sprint 3 · Integración y despliegue

**Qué contiene esta carpeta:** la documentación técnica del Sprint 3 del curso Arquitectura de Software (IS-488). Muestra cómo la arquitectura del [Sprint 1](../05-sdd/README.md) y la primera versión del [Sprint 2](../07-sprint2/README.md) quedaron **integradas y desplegadas** en una plataforma accesible por URL pública, con el repositorio listo para reproducir la solución.

**URL pública:** `<URL_PUBLICA>` (será `https://llegueya-borde.<subdominio>.workers.dev`; se completa tras el primer `wrangler deploy`).
**Backend (solo para operación, el acceso directo a `/api` está bloqueado):** `<URL_RENDER>` (será `https://llegueya-api.onrender.com`).

| Documento | Contenido |
|---|---|
| [1. Arquitectura implementada](01-arquitectura-implementada.md) | Lo implementado frente al SDD, lo que quedó como propuesta y las decisiones tomadas en el Sprint 3 |
| [2. Diagramas C4 y despliegue](02-diagramas-c4-y-despliegue.md) | Vistas C1–C4 actualizadas y diagrama de despliegue real con nodos, protocolos y puertos |
| [3. Configuración](03-configuracion.md) | Variables de entorno por entorno (sin valores), Supabase, Google y Cloudflare |
| [4. Integración y despliegue](04-integracion-y-despliegue.md) | Flujo CI/CD, comunicación entre componentes, procedimiento de publicación, reversión y verificación |
| [5. Seguridad de IA y caché](05-seguridad-ia-y-cache.md) | Willaq Uma con Gemini: amenazas y controles; caché del asistente |
| [6. Reproducibilidad](06-reproducibilidad.md) | Desde un clon limpio: local, Docker, pruebas, scripts y publicación |
| [`evidencias/`](evidencias/README.md) | Lista de evidencias por capturar tras el despliegue |

## Cumplimiento del Sprint 3

### Entregables del enunciado

| Entregable pedido | Cómo se cumple | Evidencia |
|---|---|---|
| 1. Proyecto integrado y desplegado, accesible por URL pública | Web estática y borde en un Worker de Cloudflare; backend Docker en Render; datos y autenticación en Supabase; redacción opcional con Google Gemini | `<URL_PUBLICA>` · [Doc. 2 §2.2](02-diagramas-c4-y-despliegue.md#22-diagrama-de-despliegue-real) · [evidencias](evidencias/README.md) |
| 2. Plataforma de despliegue: proveedor, servicio y componentes | Cloudflare Workers (borde y estáticos), Render Web Service (plan free, región Virginia), Supabase (PostgreSQL y Auth), Google AI (Gemini), GitHub Actions (CI/CD) | [Doc. 2 §2.3](02-diagramas-c4-y-despliegue.md#23-plataformas-y-componentes-desplegados) · `render.yaml` · `infra/cloudflare/borde/wrangler.jsonc` |
| 3. Documentación técnica actualizada: arquitectura, C4, configuración y procedimiento | Este conjunto de documentos, el [modelo C4](../../modelo-c4/README.md), el [SDD cap. 09](../05-sdd/09-despliegue-y-operacion.md) y la [guía operativa](../06-desarrollo/DESPLIEGUE-RENDER-CLOUDFLARE.md) | Docs 1 a 5 de esta carpeta |
| 4. Repositorio Git con código, documentación, configuración y scripts para reproducir | `Dockerfile`, `compose.yaml`, `render.yaml`, `.github/workflows/ci.yml`, `infra/`, `scripts/`, `supabase/migrations/`, `iniciar-llegueya.bat` | [Doc. 6](06-reproducibilidad.md) |

### Actividades del sprint

| Actividad | Cómo se cumple | Evidencia |
|---|---|---|
| Integrar los componentes en un solo sistema | La composición `services/gateway/composicion.py` une los siete servicios y sirve la web en un proceso; el Worker los publica detrás de una URL única | [Doc. 1 §1.3](01-arquitectura-implementada.md#13-decisiones-del-sprint-3) · [Doc. 4 §4.2](04-integracion-y-despliegue.md#42-comunicación-entre-componentes) |
| Elegir y configurar la plataforma de despliegue | Render para el backend, Cloudflare Workers para el borde, Supabase como base gestionada | [Doc. 1 §1.3](01-arquitectura-implementada.md#13-decisiones-del-sprint-3) · [Doc. 3](03-configuracion.md) |
| Automatizar integración y despliegue | GitHub Actions ejecuta pytest, Jest, Playwright, k6 y Docker; si todo pasa, Render redespliega (`checksPass`) y `wrangler` publica el Worker | [Doc. 4 §4.1](04-integracion-y-despliegue.md#41-flujo-cicd-paso-a-paso) |
| Proteger la integración con IA | Willaq Uma: motor de reglas decide el contenido; Gemini solo redacta con hechos filtrados; prefiltro, filtro de salida, límites y respaldo | [Doc. 5](05-seguridad-ia-y-cache.md) |
| Documentar y poder reproducir | Guías de local, Docker y publicación; lista de scripts | [Doc. 6](06-reproducibilidad.md) |

## Guion de la demostración (5 minutos)

Preparación (antes de la clase): abrir `<URL_PUBLICA>` 2 minutos antes para despertar el backend (Render free tarda cerca de 1 minuto en responder tras dormirse), tener una cuenta de prueba lista (correo con código, o Google si la cuenta figura entre los usuarios de prueba) y las pestañas de los paneles abiertas.

| Min | Paso | Qué se muestra | Componente que se evidencia |
|---|---|---|---|
| 0:00 | Presentar el proyecto y la URL | Abrir `<URL_PUBLICA>`: puerta de acceso con fotos del catálogo | Worker sirviendo la web como activos estáticos |
| 0:30 | Iniciar sesión | Acceso con correo y código de 6 dígitos (o Google) | Navegador → Worker → Render → Supabase Auth |
| 1:15 | Flujo funcional: feed y publicación | Ver el muro de Inicio; crear una publicación con foto (pide confirmación). Queda «En revisión» porque en producción `COMUNIDAD_AUTOPUBLICAR=false`; mostrarla en `#/admin` y aprobarla con la cuenta administradora, y verla aparecer en el muro | Comunidad leyendo y escribiendo en PostgreSQL de Supabase con RLS |
| 2:15 | Preguntar a Willaq Uma | Abrir la burbuja y pedir «Arma mi viaje de 2 días»; señalar la marca «Redactado con IA» y que solo cita lugares publicados | Asistente → Gemini (solo redacción) con motor de reglas y filtros |
| 3:00 | Comunicación entre componentes | Abrir `<URL_PUBLICA>/api/v1/health` (responde vía el Worker) y `<URL_PUBLICA>/__borde/salud` (`{"estado":"ok"}`). Mostrar que `<URL_RENDER>/api/v1/catalogo/lugares` responde 403: el candado de origen funciona | Cabecera firmada `X-LlegueYa-Borde` y candado de origen |
| 3:30 | Plataforma de despliegue | Panel de Render (servicio `llegueya-api`, último despliegue, estado de salud) y panel de Cloudflare (Worker `llegueya-borde`, registros de observabilidad) | Proveedores y servicios desplegados |
| 4:15 | Repositorio y CI/CD | Repositorio en GitHub: `Dockerfile`, `render.yaml`, `compose.yaml`, `infra/`, `scripts/`; pestaña Actions con la última ejecución en verde y sus jobs | Reproducibilidad e integración continua |
| 4:50 | Cierre | Limitaciones honestas: datos en memoria, plan gratuito que se duerme, Google en modo Prueba ([Doc. 1 §1.4](01-arquitectura-implementada.md#14-limitaciones-conocidas)) | — |

Si Gemini no responde (clave ausente, cuota o red), Willaq Uma contesta igual con su motor de reglas, pero sin la marca «Redactado con IA»: es el comportamiento de respaldo previsto, no un fallo.

## Ejecutar y comprobar

```bash
# Local (Windows): crea .venv, instala dependencias y abre http://127.0.0.1:8000
iniciar-llegueya.bat

# Pruebas
python -m pytest -q tests        # backend
npm install && npm test          # Jest

# Producción (reemplazar <URL_PUBLICA> y <URL_RENDER>)
curl -i <URL_RENDER>/api/v1/health            # 200
curl -i <URL_PUBLICA>/api/v1/health           # 200 vía el borde
curl -i <URL_PUBLICA>/__borde/salud           # {"estado":"ok"}
```

Procedimiento completo de publicación: [guía operativa](../06-desarrollo/DESPLIEGUE-RENDER-CLOUDFLARE.md) y [Doc. 4](04-integracion-y-despliegue.md).

## Datos que faltan por completar

| Marcador | Dónde aparece | Cuándo se rellena |
|---|---|---|
| `<URL_PUBLICA>` | Este README, Doc. 2, 4, 6, evidencias, README raíz | Tras el primer `wrangler deploy` |
| `<URL_RENDER>` | Este README, Doc. 2, 4, evidencias | Tras el primer despliegue en Render |
| Resultados y capturas | [`evidencias/`](evidencias/README.md) | Tras desplegar y ejecutar las pruebas |
