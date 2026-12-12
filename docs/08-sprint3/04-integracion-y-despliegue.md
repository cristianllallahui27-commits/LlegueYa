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
| Worker → Render | `X-LlegueYa-Borde` (secreto `BORDE_CLAVE`), `X-LlegueYa-IP` (IP real tomada de `CF-Connecting-IP`; sobrescribe lo que mande el cliente), `X-Forwarded-Host` y `X-Forwarded-Proto`. Los GET/HEAD se reintentan ante 502/503/504 si hay otro origen y una vez más tras 5 s si ninguno responde; las escrituras no se repiten para no duplicarlas. Antes de reenviar, el borde aplica el [API Gateway](#46-cloudflare-como-api-gateway): rutas, límites, tamaño y `X-Request-Id` |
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
4. **Cloudflare desde GitHub:** crear un API token con la plantilla «Edit Cloudflare Workers» y guardar en GitHub (Settings > Environments > `produccion`) los secretos `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` y `BORDE_CLAVE`. El CI publica el Worker en `<URL_PUBLICA>` = `https://llegueya.lat` (dominio de prueba actual; `https://llegueya-borde.llegueya-borde.workers.dev` queda como respaldo técnico). Alternativa de emergencia: `wrangler login`, `wrangler secret put BORDE_CLAVE` y `wrangler deploy` desde una PC.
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

## 4.6 Cloudflare como API Gateway

El Worker `llegueya-borde` es la **única puerta de entrada** a la API: el navegador nunca habla con Render. Un API Gateway es justamente eso, un portero que recibe todas las peticiones, decide si pasan y las manda al servicio correcto. El código está en `infra/cloudflare/borde/src/` (`gateway.js` con las reglas, `logica.js` con el flujo) y sus pruebas en `tests/jest/unidad/borde.test.mjs` y `borde-gateway.test.mjs`.

### Qué hace cada función y por qué

| Función | Qué hace | Por qué |
|---|---|---|
| **Enrutamiento por servicio** | Una tabla asigna cada prefijo `/api/v1/<servicio>/...` a su servicio (identidad, catálogo, comunidad, eventos, publicidad, recomendaciones, asistente, notificaciones, administración, tareas, sistema). Una ruta `/api` que no está en la tabla recibe un `404` JSON del propio borde, y un método no permitido (p. ej. `PATCH`, o `POST` a `/health`) un `405` con la cabecera `Allow`. Se devuelve `X-LlegueYa-Servicio` | Lo inútil o malicioso se corta en el borde, sin despertar ni cargar el backend; la tabla es la «arquitectura» visible en un solo archivo |
| **Límite de peticiones (rate limiting)** | Por IP y por minuto: 10 en acceso (entrar, registro, recuperar, verificar, reenviar, Google), 20 en el asistente Willaq Uma y 10 en subidas de fotos. Al pasarse: `429` JSON con `Retry-After` | Frena fuerza bruta de claves, spam de códigos al correo, abuso de la IA (que cuesta) y de las subidas |
| **Tamaño del cuerpo** | Máximo 64 KB en peticiones JSON y 6 MB en subidas de foto (el backend acepta 5 MB de foto más el sobrecoste del formulario). Si `Content-Length` lo supera: `413` | Evita que se envíen cuerpos enormes al backend gratuito. El backend sigue validando el contenido |
| **Identificador de petición** | `X-Request-Id`: se conserva el del cliente si es válido o se genera uno; se reenvía al backend y vuelve en la respuesta. Además `Server-Timing: borde;dur=…, origen;dur=…` en milisegundos | El identificador llega al backend, pero hoy el backend no lo registra en sus logs (corre sin registro de accesos); sirve para correlacionar en el Worker y se podría registrar en el futuro. `Server-Timing` permite medir cuánto aporta el borde frente al backend (se ve en la pestaña Red del navegador) |
| **Caché** | Se mantiene la del catálogo público (`/catalogo/lugares`, `/mapa`, `/destinos`, solo sin sesión). Se añaden las **fotos públicas del catálogo** (`/api/v1/catalogo/fotos/<nombre>`): el backend las sirve con `public, max-age=86400` y nombre aleatorio inmutable, así que se guardan con la Cache API. Nunca se guarda una respuesta con `Set-Cookie`, `private` o `no-store`, ni peticiones parciales (`Range`); la clave de caché es solo la URL. Cabecera `X-Cache-Borde: HIT/MISS` | Las imágenes son lo más pesado; servirlas desde Cloudflare ahorra ancho de banda y evita despertar Render |
| **Cabeceras de seguridad** | Se añaden solo si el backend no las trae (así no se duplican ni se debilita un valor más estricto, como `Referrer-Policy: no-referrer` en el callback de OAuth o un HSTS con `includeSubDomains`): `X-Content-Type-Options`, `Referrer-Policy`, `Strict-Transport-Security`, `Permissions-Policy: geolocation=(self)`, `X-Frame-Options`, `Cross-Origin-Opener-Policy`. La CSP de la web sigue en `apps/web/_headers` y la del backend en `seguridad.py`; solo las respuestas propias del borde (404, 429, 503…) llevan una CSP mínima | Mismas protecciones en toda respuesta, venga de donde venga |
| **Backend dormido** | Render gratuito tarda ~50 s en despertar. Si un `GET`/`HEAD` falla pronto, el borde espera 5 s y reintenta **una vez**; si sigue sin respuesta, `503` JSON «El servidor está despertando, intenta en unos segundos» con `Retry-After: 15` y `mantenimiento: true` (la web lo muestra como aviso). Las escrituras nunca se repiten, para no duplicar publicaciones o pagos, ni tampoco `GET /auth/callback`, que consume el código de OAuth | Mejor experiencia en el arranque en frío sin riesgo de duplicados |

Sin cambios: balanceo con afinidad por sesión, failover entre backends, la firma `X-LlegueYa-Borde` y la IP real en `X-LlegueYa-IP`.

### Limitaciones que conviene conocer (honestidad técnica)

- **Rate Limiting de Workers** (`ratelimits` en `wrangler.jsonc`, requiere wrangler 4.36 o superior; el repositorio usa 4.164): los contadores son **por ubicación** de Cloudflare y eventualmente consistentes, es decir, un atacante repartido en varias regiones puede pasar más peticiones de las indicadas. Es una protección práctica, no un límite exacto. Si el binding no existe o falla, el código usa un respaldo en memoria del aislamiento con los mismos números. La documentación oficial no confirma el plan gratuito de forma explícita: si el despliegue lo rechazara, hay que quitar el bloque `ratelimits` y quedaría solo el respaldo en memoria. Los límites de IP de Render (`X-LlegueYa-IP`) siguen siendo la segunda barrera.
- **La Cache API del Worker sí funciona** (se verificó `X-Cache-Borde: HIT`) y ahora también en el dominio propio `llegueya.lat`, con lo que fotos y catálogo se sirven desde la caché del borde.
- El tope de tamaño se verifica con `Content-Length`; si la petición viaja sin esa cabecera (*chunked*), el borde cuenta los bytes mientras pasan y corta con `413` al superar el tope. El backend vuelve a validar el contenido.
- Para decidir ruta, límite y tamaño, el borde usa la ruta **decodificada** (`/auth/%65ntrar` cuenta como `/auth/entrar`), porque el backend también la decodifica; al backend se reenvía la ruta tal como llegó. Una ruta mal codificada recibe `400`.
- Los números de `namespace_id` (4101 a 4103) deben ser únicos en la cuenta de Cloudflare.

### Mantener despierto el backend (Cron Trigger)

- **Por qué:** Render gratuito duerme el servicio tras 15 minutos sin tráfico y despertarlo tarda cerca de 50 segundos; la primera persona que entra después de una pausa esperaría ese tiempo.
- **Cómo:** el Worker tiene un Cron Trigger (`"triggers": { "crons": ["*/10 * * * *"] }` en `wrangler.jsonc`) que cada 10 minutos ejecuta la función `scheduled`. Esta hace un `GET /api/v1/health` a cada backend de `ORIGENES` con la misma firma `X-LlegueYa-Borde` de las peticiones normales, con un máximo de espera de 60 s (cubre un arranque en frío), un solo intento por backend y sin tocar el `fetch` de los visitantes. Solo escribe en el registro el estado (por ejemplo `calentar backend 1: 200`), nunca la clave ni mensajes de error. Los Cron Triggers están disponibles en el plan gratuito de Workers (hasta 5 por cuenta, según la página de límites de Cloudflare); este usa uno.
- **Cálculo de horas:** Render free incluye 750 horas de instancia al mes; un mes de 31 días tiene 744 horas (31 × 24). Con el servicio siempre despierto se consumen unas 744 h, así que **alcanza para un solo servicio**; un segundo servicio gratuito encendido todo el mes superaría las 750 h. Por eso no conviene agregar más backends al plan free mientras el cron esté activo.
- **Cómo desactivarlo:** en `wrangler.jsonc` poner `"triggers": { "crons": [] }` y volver a desplegar (un arreglo vacío elimina el cron; si se borra el bloque, el cron ya desplegado se queda). También se puede borrar desde el panel: Workers y Pages, llegueya-borde, Triggers, tres puntos, Delete. Los cambios pueden tardar hasta 15 minutos en aplicarse. Con el cron apagado, el backend vuelve a dormirse y la web muestra el aviso «El servidor está despertando».

### Pasos manuales en Cloudflare

No hay pasos nuevos para el despliegue: el job `desplegar` de `ci.yml` ya ejecuta `wrangler deploy`, que crea los cuatro límites a partir de `wrangler.jsonc`. Los límites no aparecen en el panel; para ver los `429` se usa **Workers y Pages → llegueya-borde → Observabilidad (Logs)**. Para ver los tiempos, `Server-Timing` y `X-Request-Id` aparecen en las cabeceras de respuesta.

### DNS: dominio de prueba actual y dominio definitivo

Hoy la aplicación se sirve en **`https://llegueya.lat`** (dominio de prueba comprado por el dueño, con la zona en Cloudflare y los custom domains del Worker ya configurados; más adelante será un `.com`). `https://llegueya-borde.llegueya-borde.workers.dev` queda como respaldo técnico y redirige a la dirección oficial. Para pasar al dominio definitivo (la lista corta está en [DESPLIEGUE-RENDER-CLOUDFLARE.md](../06-desarrollo/DESPLIEGUE-RENDER-CLOUDFLARE.md)):

1. Añadir el dominio a Cloudflare y cambiar los *nameservers* en el registrador.
2. Asociar el Worker al dominio: en `wrangler.jsonc` cambiar `routes` (hoy `llegueya.lat` y `www.llegueya.lat`, con `"custom_domain": true`) y la var `DOMINIO_OFICIAL`. Cloudflare crea el registro DNS solo; queda con **proxy activado (nube naranja)**, imprescindible para que el tráfico pase por el Worker. (Alternativa: una ruta `app.llegueya.pe/*` con un registro `A` ficticio proxied.)
3. SSL/TLS → modo **Full (strict)** (el origen Render ya tiene certificado válido) y activar «Always Use HTTPS». La Cache API funciona.
4. Cambiar variables y paneles externos para que apunten al dominio nuevo:
   - Render: `APP_ORIGIN=https://<dominio-nuevo>` (cabecera `Origin`, redirecciones y HSTS).
   - Supabase → Authentication → URL Configuration: *Site URL* y *Redirect URLs* (`/api/v1/auth/callback` y `/recuperacion`).
   - Google Cloud → cliente OAuth «LlegueYa web»: orígenes y URI de redirección autorizados, y la página principal y política de privacidad de la pantalla de consentimiento.
   - Documentación y evidencias que citen `<URL_PUBLICA>`.
