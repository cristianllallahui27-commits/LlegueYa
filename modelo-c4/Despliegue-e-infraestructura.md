# Despliegue e infraestructura de LlegueYa

![LlegueYa · infraestructura y despliegue implementados](diagramas/despliegue.svg)

[Diagramas ampliables en navegador](diagramas/index.html) · [Archivo editable Draw.io](diagramas/LlegueYa-C4.drawio)

Vista complementaria a C4. **Estado: implementado en el Sprint 3.** Muestra dónde corre cada contenedor de C2 en producción. Las mediciones de la primera versión (réplicas, caída de un backend y carga) están en [Sprint 2](../docs/07-sprint2/07-validacion-atributos-calidad.md); la documentación del despliegue, en [Sprint 3](../docs/08-sprint3/README.md). La ubicación física no cambia las responsabilidades de C2. Clean Architecture se mantiene dentro de cada servicio.

```mermaid
flowchart LR
    B["Navegador del usuario<br/>Aplicación WEB (JavaScript ESM)"]
    GH["GitHub<br/>Repositorio y Actions CI/CD"]
    subgraph CF["Cloudflare — plan gratuito"]
      W["Worker llegueya-borde (llegueya.lat)<br/>Activos estáticos de apps/web<br/>Proxy /api/* con X-LlegueYa-Borde"]
    end
    subgraph RN["Render — Web Service Docker, plan free, región Virginia"]
      API["llegueya-api<br/>Gateway FastAPI con los servicios I, C, M, E, P, R y A<br/>Un proceso, puerto $PORT, healthcheck /api/v1/health"]
    end
    subgraph SB["Supabase — plan Free"]
      DB[("PostgreSQL gestionado<br/>Session pooler :5432<br/>Roles svc_* con RLS")]
      AU["Auth y SMTP<br/>Correo con código y Google OAuth"]
      ST[("Storage<br/>Bucket privado de fotos<br/>llegueya-fotos")]
    end
    GM["Google Gemini<br/>API REST generateContent<br/>Solo redacta hechos filtrados"]
    MAP["Teselas OpenStreetMap<br/>Cargadas por el navegador; sin GPS enviado"]
    GEO["Photon, Nominatim, OSRM<br/>Geocodificación y rutas"]
    B -->|"Accede / HTTPS 443"| W
    B -->|"Carga cartografía / HTTPS"| MAP
    W -->|"Reenvía /api con cabecera firmada / HTTPS 443"| API
    API -->|"Cada servicio usa su rol / SQL TLS 5432"| DB
    API -->|"Búsqueda de sitios y rutas / HTTPS 443"| GEO
    API -->|"Cuentas y sesiones / HTTPS 443"| AU
    API -->|"Fotos / HTTPS 443, API REST de Storage"| ST
    API -->|"Redacción opcional / HTTPS 443"| GM
    GH -->|"wrangler deploy / job desplegar"| W
    GH -->|"Checks en verde en main / autoDeploy checksPass"| API
```

**Leyenda:** marco = plataforma de despliegue, no contenedor C4; caja = proceso o recurso operativo; cilindro = almacenamiento. Flechas: quién inicia la comunicación, con protocolo y puerto. La web y el borde son el mismo Worker; los siete servicios corren juntos en un solo proceso. Eventos, negocios, recomendaciones y sesiones viven en la memoria del contenedor; las fotos subidas van a Supabase Storage (bucket privado, accedido solo por el backend).

El Worker solo ejecuta código para `/api/*` y `/__borde/*`; el resto lo sirve Cloudflare como activos estáticos. El backend rechaza con 403 las peticiones a `/api/*` sin la cabecera `X-LlegueYa-Borde` válida (excepto `/api/v1/health`). Las credenciales y claves se gestionan fuera del repositorio y del navegador: variables de Render, secretos de Wrangler y *secrets* de GitHub ([configuración](../docs/08-sprint3/03-configuracion.md)).

## Decisiones que explican esta vista

Render ejecuta la misma imagen Docker del repositorio y redespliega cuando el CI pasa. El Worker da HTTPS y la URL pública (dominio de prueba actual `https://llegueya.lat`; `workers.dev` queda como respaldo técnico) y descarga a Render de servir archivos. Un solo backend reduce operación y coste en esta etapa; el borde ya sabe balancear entre varios orígenes (`ORIGENES`) cuando se agreguen. Supabase concentra PostgreSQL, Auth y Storage (fotos) gestionados. Gemini es opcional: sin clave, Willaq Uma responde con su motor de reglas. Razones y consecuencias: [arquitectura implementada](../docs/08-sprint3/01-arquitectura-implementada.md).

Limitaciones del plan gratuito: Render se duerme tras unos 15 minutos sin tráfico y al despertar pierde el estado en memoria (las fotos no, porque están en Storage); la Cache API del Worker sí funciona (se verificó `X-Cache-Borde: HIT`), también en el dominio propio; Supabase Free se pausa tras 7 días sin actividad; Google OAuth está en modo Prueba.

## Evolución prevista (no implementada)

La propuesta original del Sprint 1 sigue siendo el objetivo de crecimiento y **no** forma parte del despliegue actual: Nginx como entrada API y publicación de archivos (queda `infra/nginx/` como referencia: **no está adoptado en producción**, es una alternativa para Docker o un VPS), siete procesos independientes con réplicas, mensajería durable RabbitMQ con ejecutores en Eventos y Publicidad, evolución de Storage: originales y derivados con retiro de EXIF, evidencias privadas y CDN solo para derivados públicos (hoy hay un único bucket privado de fotos servido por el backend), observabilidad de procesos y solicitudes, y copias de seguridad cifradas con RPO/RTO validados. El SDD detalla topología y controles en sus capítulos [09](../docs/05-sdd/09-despliegue-y-operacion.md) y [10](../docs/05-sdd/10-trazabilidad-y-validacion.md). El archivo Draw.io conserva la vista de despliegue propuesta original hasta que se actualice.

[Diseño operativo y límites de caché](../docs/05-sdd/09-despliegue-y-operacion.md).
