# 2. Diagramas C4 y despliegue

## 2.1 Vistas C1 a C4 actualizadas

Las vistas completas están en el [modelo C4](../../modelo-c4/README.md). Esta tabla resume qué cambia en cada una respecto del diseño del Sprint 1.

| Vista | Qué muestra | Ajuste del Sprint 3 |
|---|---|---|
| [C1: contexto](../../modelo-c4/Nivel1-DiagramadeContextodelSistema.md) | Personas (turista, proveedor, administración) y sistemas externos | Sin cambio de alcance. Supabase Auth, Google (acceso) y Gemini (redacción opcional) son los externos con integración real; OpenStreetMap sirve las teselas del mapa, que pide el navegador; Photon, Nominatim y OSRM resuelven la geocodificación y las rutas a través del backend |
| [C2: contenedores](../../modelo-c4/Nivel2-DiagramadeContenedores.md) | Aplicaciones y almacenes de LlegueYa | La entrada API es el Worker de Cloudflare (borde) más el gateway FastAPI. Los siete servicios se ejecutan en un solo proceso. Gemini es un redactor opcional del Asistente. El BUS queda como propuesta; el almacén de objetos es Supabase Storage (bucket privado de fotos, accedido solo por el backend) |
| [C3: componentes](../../modelo-c4/Nivel3-DiagramadeComponentes.md) | Interior de Publicidad y planes | Sin cambio estructural; el servicio mantiene sus puertos y adaptadores |
| [C4: clases conceptuales](../../modelo-c4/Nivel4-DiagramadeCodigo.md) | Selección de anuncios | Sin cambio; sigue siendo diseño conceptual |
| [Despliegue](../../modelo-c4/Despliegue-e-infraestructura.md) | Nodos de ejecución, red y persistencia | Pasa de «propuesto» a **implementado** (§2.2) |

### C2 tal como quedó implementado

```mermaid
flowchart TB
    U["Turista / Proveedor / Administrador<br/>[Personas de C1]"]
    subgraph LY["LlegueYa — límite del sistema de software"]
      WEB["WEB · Aplicación web<br/>[Contenedor: JavaScript ESM sin compilación]<br/>Servida como activos estáticos del Worker"]
      BORDE["Borde · Worker llegueya-borde<br/>[Contenedor: Cloudflare Workers]<br/>Estáticos, firma X-LlegueYa-Borde y reenvío de /api"]
      GW["GW · Gateway FastAPI<br/>[Contenedor: Python/FastAPI, Docker en Render]<br/>Compone los siete servicios en un proceso"]
      SRV["I, C, M, E, P, R y A<br/>[Siete servicios con Clean Architecture]<br/>Dominio, aplicación, infraestructura y presentación"]
      DB[("DB · Supabase PostgreSQL<br/>[Datos gestionados]<br/>Catálogo y Comunidad con RLS vía roles svc_*")]
      MEM[("Memoria del contenedor<br/>Eventos, negocios, recomendaciones, sesiones")]
      OBJ[("OBJ · Supabase Storage<br/>[Bucket privado llegueya-fotos]<br/>Fotos de lugares, eventos, comunidad y negocios")]
    end
    AUTH["Supabase Auth y Google<br/>[Sistemas externos]<br/>Correo con código y OAuth"]
    IA["Google Gemini<br/>[Sistema externo opcional]<br/>Solo redacta hechos ya filtrados"]
    U -->|"Usa / HTTPS"| BORDE
    BORDE -->|"Entrega la interfaz / activos estáticos"| WEB
    BORDE -->|"Reenvía /api/* con cabecera firmada / HTTPS"| GW
    GW -->|"Delega en el servicio dueño / llamada en proceso"| SRV
    SRV -->|"Lee y escribe / SQL TLS, Session pooler 5432"| DB
    SRV -->|"Estado efímero / memoria"| MEM
    SRV -->|"Guarda y lee fotos / HTTPS, API REST de Storage"| OBJ
    SRV -->|"Registra y verifica cuentas / HTTPS"| AUTH
    SRV -->|"Pide redacción / HTTPS REST"| IA
```

## 2.2 Diagrama de despliegue real

```mermaid
flowchart LR
    NAV["Navegador del usuario<br/>apps/web (JS ESM)"]
    GH["GitHub<br/>Repositorio + Actions CI/CD"]
    subgraph CF["Cloudflare — plan gratuito"]
      W["Worker llegueya-borde<br/>llegueya.lat<br/>Static assets + proxy /api/* y /__borde/*"]
    end
    subgraph RN["Render — Web Service, plan free, región Virginia"]
      API["llegueya-api<br/>Docker: Python 3.12 + uvicorn<br/>Gateway FastAPI, 7 servicios, usuario sin root<br/>healthcheck /api/v1/health"]
    end
    subgraph SB["Supabase — plan Free"]
      PG[("PostgreSQL<br/>Session pooler :5432<br/>RLS, logins llegueya_* con set role svc_*")]
      AU["Auth + SMTP<br/>Correo con código y Google OAuth"]
      ST[("Storage<br/>Bucket privado llegueya-fotos<br/>5 MB, jpeg/png/webp")]
    end
    GM["Google Gemini<br/>generativelanguage.googleapis.com<br/>generateContent"]
    GG["Google OAuth<br/>accounts.google.com"]
    OSM["Teselas OpenStreetMap<br/>tile.openstreetmap.org y otras capas"]
    GEO["Geocodificación y rutas<br/>Photon, Nominatim, OSRM/FOSSGIS"]
    NAV -->|"HTTPS :443<br/>HTML, JS, CSS, /api"| W
    W -->|"HTTPS :443 → puerto $PORT del contenedor<br/>X-LlegueYa-Borde y X-LlegueYa-IP"| API
    API -->|"PostgreSQL TLS :5432<br/>DB_CATALOGO_DSN, DB_COMUNIDAD_DSN"| PG
    API -->|"HTTPS :443<br/>clave publicable"| AU
    API -->|"HTTPS :443<br/>API REST de Storage, clave secreta solo del servidor"| ST
    API -->|"HTTPS :443<br/>x-goog-api-key, solo desde el servidor"| GM
    AU -.->|"OAuth (redirecciones del navegador)"| GG
    NAV -.->|"Redirección OAuth / HTTPS"| AU
    NAV -->|"Teselas del mapa / HTTPS 443"| OSM
    API -->|"Búsqueda de sitios y rutas / HTTPS 443"| GEO
    GH -->|"Job desplegar: wrangler deploy"| W
    GH -->|"Checks en verde en main → autoDeploy"| API
```

Notas del diagrama:

- La política CSP fija `connect-src 'self'`: el navegador no habla con terceros salvo las teselas de OpenStreetMap y las imágenes permitidas (`img-src`) y las redirecciones OAuth a Supabase y Google. La geocodificación y las rutas (Photon, Nominatim, OSRM/FOSSGIS) las pide el backend.
- Las fotos suben y se leen por el backend; el navegador nunca habla con Storage (la CSP no permite `supabase.co` en `img-src`). Sin `SUPABASE_SECRET_KEY` el backend usa el disco.
- Render escucha en el puerto que inyecta en `PORT` (8000 si no existe, como en Docker Compose).
- El backend rechaza con 403 cualquier petición a `/api/*` que no traiga la cabecera `X-LlegueYa-Borde` válida, salvo `/api/v1/health`, que Render usa para comprobar la salud.
- Si se agrega más de un backend en `ORIGENES`, el Worker reparte por afinidad de sesión y hace *failover*; hoy hay uno.

## 2.3 Plataformas y componentes desplegados

| Proveedor | Servicio y plan | Componente | Protocolo y puerto | Configuración en el repositorio |
|---|---|---|---|---|
| Cloudflare | Workers (gratuito) | Worker `llegueya-borde` y activos de `apps/web` | HTTPS 443 | `infra/cloudflare/borde/wrangler.jsonc` |
| Render | Web Service Docker, plan free, región `virginia` | `llegueya-api` (gateway FastAPI) | HTTPS 443 (recibe del Worker); el contenedor escucha en `$PORT` | `Dockerfile`, `render.yaml` |
| Supabase | Proyecto gratuito | PostgreSQL (Session pooler), Auth y SMTP | PostgreSQL TLS 5432; HTTPS 443 | `supabase/migrations/`, `supabase/manual/` |
| Google | Google AI (Gemini API) | Modelo de redacción (por defecto `gemini-3.6-flash`, configurable con `GEMINI_MODEL`) | HTTPS 443 | Variables `GEMINI_*` |
| Google | Google Cloud, OAuth | Cliente OAuth del acceso con Google (modo Prueba) | HTTPS 443 | [Guía de Google](../06-desarrollo/GOOGLE-SUPABASE.md) |
| GitHub | Repositorio y Actions | CI/CD | HTTPS 443 | `.github/workflows/ci.yml` |

Respaldo: `render.yaml` define también `llegueya-api-respaldo` (Render free, región `oregon`), un origen tibio que el Worker usa solo si `llegueya-api` falla (`ORIGENES_RESPALDO`); ver «Balanceo y respaldo gratis» en `docs/06-desarrollo/DESPLIEGUE-RENDER-CLOUDFLARE.md`.

El despliegue local con Docker Compose (aplicación más PostgreSQL 16 con volumen y *healthcheck*) usa los mismos artefactos y se describe en el [Doc. 6](06-reproducibilidad.md).
