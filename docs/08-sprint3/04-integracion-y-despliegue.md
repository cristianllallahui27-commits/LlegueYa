# 4. Integración y despliegue

## 4.1 Flujo CI/CD paso a paso

El flujo está en `.github/workflows/ci.yml` («CI/CD») y se ejecuta en cada *push* a `main` y en cada *pull request*. El despliegue solo corre en `main` y solo si todo pasó.

```mermaid
flowchart LR
    P["push / pull request"] --> B["backend<br/>pytest + PostgreSQL 16<br/>cobertura ≥ 90 %<br/>OpenAPI al día"]
    P --> J["jest<br/>umbral 90 % en util.js y borde"]
    P --> W["web<br/>Playwright E2E"]
    B --> K["carga<br/>k6 perfil humo"]
    J --> K
    B --> I["imagen<br/>docker build + compose<br/>comprueba /api/v1/health"]
    J --> I
    W --> I
    K --> D["desplegar<br/>(solo main + push)"]
    I --> D
    D --> CFW["wrangler deploy<br/>Worker llegueya-borde"]
    P -.->|"checks en verde en main"| RN["Render<br/>autoDeploy checksPass"]
```

| Job | Qué hace | Puerta de calidad |
|---|---|---|
| `backend` | PostgreSQL 16 como servicio; instala `requirements-dev.txt`; `coverage run -m pytest tests`; `coverage report` y `coverage json` | `scripts/comprobar-cobertura.py`: ≥ 90 % de líneas y de ramas **por servicio**; `scripts/exportar-openapi.py --check`: el contrato OpenAPI exportado coincide con el código |
| `jest` | Node 22; `npm ci`; `npm run test:cobertura` (lógica web, borde de Cloudflare y reglas de negocio de la API) | Umbral de 90 % de líneas, ramas y funciones en `apps/web/js/util.js` y en la lógica del borde (`infra/cloudflare/borde/src/logica.js`); publica el reporte como artefacto |
| `web` | Levanta el servidor de pruebas (`tests.servidor_e2e`, puerto 8010) y ejecuta `tests/web-navegador.mjs` con Playwright en Chromium | Todos los recorridos deben pasar; guarda capturas como artefacto |
| `carga` | Necesita `backend` y `jest`; k6 con perfil `humo` contra el servidor de pruebas | Umbrales definidos en `tests/carga/k6-plataforma.js` |
| `imagen` | Necesita `backend`, `jest` y `web`; valida `compose.yaml`, construye la imagen, levanta aplicación y PostgreSQL y espera `GET /api/v1/health` | Si la salud no responde, falla y muestra los registros |
| `desplegar` | Necesita todos los anteriores; solo en `main` con evento `push` o ejecución manual (`workflow_dispatch`, «Run workflow» en Actions); entorno `produccion`. Si existe `DEPLOY_HOOK_URL` lo invoca (no se usa); si existe `CLOUDFLARE_API_TOKEN` comprueba `BORDE_CLAVE` y `CLOUDFLARE_ACCOUNT_ID`, instala el Worker (`npm ci`) y lo publica con `cloudflare/wrangler-action`, que sube `BORDE_CLAVE` como secreto del Worker (entrada `secrets`) | Con token pero sin `BORDE_CLAVE` el job **falla** con `::error::` (un Worker sin firma recibiría 403 del backend); sin token, la publicación se omite con `::notice::`. Los secretos nunca se imprimen |

**Render:** `render.yaml` declara `autoDeployTrigger: checksPass`. Render espera a que los *checks* del commit en `main` terminen en verde y entonces reconstruye la imagen con el `Dockerfile` y reemplaza el servicio; comprueba `GET /api/v1/health` antes de enrutar tráfico. Por eso no se configura `DEPLOY_HOOK_URL`: causaría un segundo despliegue.

Los resultados de pruebas y cobertura del Sprint 2 están en [Sprint 2, Doc. 6](../07-sprint2/06-pruebas-automatizadas-y-ci.md) y [Doc. 7](../07-sprint2/07-validacion-atributos-calidad.md).

## 4.2 Comunicación entre componentes

Secuencia de una petición autenticada que pasa por el borde y llega a la base de datos y, si aplica, a Gemini:

```mermaid
sequenceDiagram
    autonumber
    participant N as Navegador
    participant W as Worker llegueya-borde
    participant R as Render · gateway FastAPI
    participant S as Supabase (PostgreSQL / Auth)
    participant G as Google Gemini
    N->>W: HTTPS GET /index.html, JS, CSS
    W-->>N: Activos estáticos (sin tocar el backend)
    N->>W: HTTPS POST /api/v1/... (Cookie ly_session, Origin)
    W->>W: Añade X-LlegueYa-Borde = BORDE_CLAVE y X-LlegueYa-IP
    W->>R: HTTPS al origen de ORIGENES (reintenta solo GET/HEAD)
    R->>R: Valida cabecera firmada, Origin (CSRF) y sesión
    R->>S: SQL TLS :5432 (login llegueya_*, set local role svc_*, app.usuario_id)
    S-->>R: Filas permitidas por RLS
    opt Pregunta a Willaq Uma
        R->>R: Motor de reglas elige los hechos y filtra
        R->>G: HTTPS generateContent (x-goog-api-key, pregunta delimitada + hechos)
        G-->>R: Texto redactado
        R->>R: Filtro de salida y caché
    end
    R-->>W: Respuesta con cabeceras de seguridad
    W-->>N: Respuesta (X-LlegueYa-Backend)
```

### Cabeceras y controles en cada salto

| Salto | Qué viaja o qué se comprueba |
|---|---|
| Navegador → Worker | HTTPS. La cookie de sesión `ly_session` es HttpOnly. Toda escritura lleva `Origin` igual a `APP_ORIGIN` |
| Worker → Render | `X-LlegueYa-Borde` (secreto `BORDE_CLAVE`), `X-LlegueYa-IP` (IP real tomada de `CF-Connecting-IP`; sobrescribe lo que mande el cliente), `X-Forwarded-Host` y `X-Forwarded-Proto`. Los GET/HEAD se reintentan ante 502/503/504 si hay otro origen; las escrituras no se repiten para no duplicarlas |
| Render (gateway) | Compara `X-LlegueYa-Borde` en tiempo constante: sin ella, `/api/*` responde 403 (salvo `/api/v1/health`). Solo con firma válida confía en `X-LlegueYa-IP` para los límites por IP. Rechaza escrituras con `Origin` distinto. Añade CSP (`connect-src 'self'`), `X-Frame-Options: DENY`, `X-Content-Type-Options`, `Referrer-Policy`, `Cross-Origin-Opener-Policy`, `Cross-Origin-Resource-Policy`, `Permissions-Policy: geolocation=(self)` y HSTS cuando el origen es `https` |
| Render → Supabase PostgreSQL | TLS por Session pooler; login `llegueya_*` sin privilegios por sí solo; `set local role svc_*` y `app.usuario_id` / `app.es_admin` por transacción |
| Render → Supabase Auth | HTTPS con la clave publicable; el navegador es redirigido a Supabase/Google solo en el flujo OAuth (`form-action` de la CSP lo permite) |
| Render → Gemini | HTTPS; la clave va en la cabecera `x-goog-api-key` (nunca en la URL); se envían la pregunta delimitada y los hechos (el texto escrito por la persona sí llega a Google, sin su nombre ni datos de contacto); el navegador jamás habla con Google AI |
| Worker | `/__borde/salud` responde `{"estado":"ok"}` o `degradado` sin revelar cuántos backends hay |

## 4.3 Procedimiento de publicación

La guía operativa, con todos los comandos y valores a copiar, es [DESPLIEGUE-RENDER-CLOUDFLARE.md](../06-desarrollo/DESPLIEGUE-RENDER-CLOUDFLARE.md); aquí solo se resume el orden y por qué:

1. **Supabase:** aplicar migraciones, crear los logins `llegueya_*` y anotar URL, clave publicable y cadenas del Session pooler.
2. **Generar `BORDE_CLAVE`** una vez; se usará en Render y como secreto de GitHub (el CI la carga en el Worker).
3. **Render:** crear el Blueprint desde `render.yaml` (rama `main`) y completar las variables ([Doc. 3 §3.1](03-configuracion.md#31-variables-de-entorno-por-entorno)). Comprobar `<URL_RENDER>/api/v1/health`.
4. **Cloudflare desde GitHub:** crear un API token con la plantilla «Edit Cloudflare Workers» y guardar en GitHub (Settings > Environments > `produccion`) los secretos `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` y `BORDE_CLAVE`. El CI publica el Worker en `<URL_PUBLICA>` = `https://llegueya-borde.llegueya-borde.workers.dev`. Alternativa de emergencia: `wrangler login`, `wrangler secret put BORDE_CLAVE` y `wrangler deploy` desde una PC.
5. **Fijar `APP_ORIGIN`** en Render con la URL real del Worker (sin barra final).
6. **Supabase Auth:** Site URL y las dos Redirect URLs ([Doc. 3 §3.2](03-configuracion.md#32-supabase)).
7. **Google** (si se usa): origen JavaScript autorizado.
8. **Desplegar:** push a `main` o «Run workflow» en Actions; el CI prueba y publica el Worker, y Render despliega al pasar los checks de un commit nuevo en `main`. «Run workflow» solo republica el Worker; para redesplegar el backend sin commit nuevo, en Render usar **Manual Deploy > Deploy latest commit** (o hacer un push).

A partir de ahí, cada cambio en `main` que pase el CI se despliega solo en ambos lados.

## 4.4 Reversión

| Componente | Cómo revertir |
|---|---|
| Backend en Render | En el panel del servicio `llegueya-api`, pestaña de despliegues: elegir un despliegue anterior y usar la opción de redesplegar esa versión (*rollback*). Alternativa por Git: revertir el commit en `main`; al pasar el CI, Render redespliega. Un reinicio o redespliegue borra el estado en memoria |
| Worker de Cloudflare | `npx wrangler rollback` desde `infra/cloudflare/borde` (vuelve a la versión anterior del Worker; acepta un identificador de versión; `npx wrangler deployments list` muestra las disponibles). También se puede revertir el commit y dejar que el CI vuelva a publicar |
| Base de datos | Las migraciones son compatibles hacia atrás: no se eliminan columnas como primer paso. Antes de migrar, comprobar que la versión anterior de la aplicación sigue funcionando con el esquema nuevo (compatibilidad hacia atrás) |
| Configuración | Las variables de Render y el secreto del Worker se cambian sin reconstruir; si se rota `BORDE_CLAVE`, hay que actualizarlo en ambos a la vez para no recibir 403 |

## 4.5 Verificación posterior al despliegue

```bash
curl -i <URL_RENDER>/api/v1/health                 # 200: el contenedor está vivo
curl -i <URL_PUBLICA>/api/v1/health                # 200 vía el borde
curl -i <URL_PUBLICA>/__borde/salud                # {"estado":"ok"}
curl -i <URL_RENDER>/api/v1/catalogo/lugares       # 403: el candado de origen funciona
curl -i <URL_PUBLICA>/api/v1/catalogo/lugares      # 200 con datos del catálogo
```

Después, en el navegador: abrir `<URL_PUBLICA>`, iniciar sesión, ver el muro, preguntar algo a Willaq Uma y revisar en el panel de Render que el despliegue figura como activo y sin errores. La primera petición tras una pausa tarda cerca de 1 minuto (Render free). Lista de capturas a conservar: [`evidencias/`](evidencias/README.md).
