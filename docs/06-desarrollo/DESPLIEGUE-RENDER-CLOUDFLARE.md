# Publicar LlegueYa: Render + Supabase + Cloudflare Workers

Arquitectura: el navegador entra al Worker `llegueya-borde` (`https://llegueya.lat`, dominio de prueba actual; `workers.dev` queda como respaldo técnico), que sirve `apps/web` como estáticos y reenvía `/api/*` al backend Docker en Render (`llegueya-api`). El backend usa PostgreSQL de Supabase. Archivos: `render.yaml`, `Dockerfile`, `infra/cloudflare/borde/`.

## Orden de pasos

### 1. Supabase (base de datos)
1. En Supabase, abre el proyecto y pulsa **Connect**. Copia la cadena del **Session pooler** (host `*.pooler.supabase.com`, puerto 5432; es compatible con IPv4, que Render necesita).
2. Aplica las migraciones pendientes de `supabase/migrations/` en orden (SQL Editor o `supabase db push`) y la semilla de `supabase/seed/` si corresponde.
3. Crea los logins de conexión: abre `supabase/manual/crear-logins-servicios.sql`, reemplaza las contraseñas por otras largas propias y ejecútalo una vez en el SQL Editor (no lo guardes con contraseñas reales ni lo subas a Git). Crea `llegueya_catalogo`, `llegueya_comunidad`, `llegueya_eventos`, `llegueya_publicidad` y `llegueya_notificaciones` (ver la sección «Que nada se pierda al reiniciar» más abajo); los roles `svc_*` de las migraciones son NOLOGIN y el backend hace `set local role svc_*` tras conectarse.
4. Anota: URL del proyecto (Project Settings > API), clave publicable (`sb_publishable_...`) y deja que el script de la sección «Que nada se pierda al reiniciar» arme las cinco cadenas DSN.
5. **Fotos (Storage):** en el SQL Editor ejecuta `supabase/migrations/20261201000100_storage_fotos.sql`; crea el bucket privado `llegueya-fotos` (5 MB, JPEG/PNG/WebP, sin políticas para `anon` ni `authenticated`) y se puede repetir sin riesgo.
6. **Clave secreta nueva:** en Project Settings > API Keys > Secret keys pulsa **New secret key** y cópiala (`sb_secret_...`). Si antes existió otra clave `sb_secret_` (por ejemplo la que estuvo en archivos locales), **revócala** en la misma pantalla. La nueva solo va en Render (paso 3); nunca en Git, en el navegador ni en el chat.

### 2. BORDE_CLAVE
Genera un valor aleatorio largo y guárdalo (lo usarás dos veces: en Render y en GitHub, de donde el CI lo carga como secreto del Worker):
`python -c "import secrets; print(secrets.token_urlsafe(48))"`

### 3. Render
1. Render > **New > Blueprint**, conecta el repositorio `cristianllallahui27-commits/LlegueYa`, rama `main`. Render lee `render.yaml` y crea `llegueya-api` (Docker, plan Free, región Virginia).
2. Completa las variables cuando las pida (las que no tienen valor en el Blueprint):

| Variable | Valor / de dónde sale |
|---|---|
| `APP_ORIGIN` | `https://llegueya.lat` (dominio de prueba actual; sin barra final). |
| `BORDE_CLAVE` | El valor generado en el paso 2. |
| `SUPABASE_PROJECT_URL` | Supabase > Project Settings > API > Project URL. |
| `SUPABASE_PUBLISHABLE_KEY` | Supabase > Project Settings > API Keys > publishable. |
| `SUPABASE_SECRET_KEY` | La clave secreta nueva del paso 1.6. Solo la usa el almacén de fotos del servidor; el login sigue usando la clave publicable. Sin ella, las fotos van al disco efímero y se pierden al reiniciar. |
| `SUPABASE_GOOGLE_ACTIVO` | `true` si el proveedor Google está activo en Supabase; si no, `false`. |
| `ADMIN_CORREOS` | Correos de administradores, separados por comas. |
| `DB_CATALOGO_DSN` | `postgresql://llegueya_catalogo.<ref>:<clave>@aws-0-<región>.pooler.supabase.com:5432/postgres?sslmode=require` (host y formato exactos en Connect > Session pooler; usuario con sufijo `.<ref>`). |
| `DB_COMUNIDAD_DSN` | Igual con el usuario `llegueya_comunidad.<ref>` y su propia clave. |
| `DB_EVENTOS_DSN` | Igual con `llegueya_eventos.<ref>`. Ver «Que nada se pierda al reiniciar». |
| `DB_PUBLICIDAD_DSN` | Igual con `llegueya_publicidad.<ref>`. |
| `DB_NOTIFICACIONES_DSN` | Igual con `llegueya_notificaciones.<ref>`. |
| `GEMINI_API_KEY` | Google AI Studio > Get API key (opcional: sin ella el asistente no usa Gemini). |
| `GEMINI_MODEL` | Nombre del modelo vigente en Google AI Studio. |

   Ya fijadas por el Blueprint: `SUPABASE_STORAGE_BUCKET=llegueya-fotos`, `COMUNIDAD_AUTOPUBLICAR=true`, `ASISTENTE_CACHE_TTL=600`, `ASISTENTE_GEMINI_DIARIO=500`.
3. Espera el primer despliegue. La URL será `https://llegueya-api.onrender.com`; si el nombre estaba ocupado, Render añade un sufijo: en ese caso edita `ORIGENES` en `infra/cloudflare/borde/wrangler.jsonc`.
4. Comprueba: `curl https://llegueya-api.onrender.com/api/v1/health` (debe responder 200; las demás rutas `/api` darán 403 sin el Worker: es el candado de origen).

### 4. Cloudflare (Worker) desde GitHub
El Worker lo publica el CI (job `desplegar` de `.github/workflows/ci.yml`); no hace falta `wrangler` en ninguna PC.
1. **Cloudflare:** My Profile > API Tokens > Create Token, plantilla **«Edit Cloudflare Workers»**. Copia el token y, en el panel de Workers, el **Account ID**.
2. **GitHub:** Settings > Environments > **`produccion`** (créalo si no existe) > Environment secrets. Añade tres secretos:
   - `CLOUDFLARE_API_TOKEN`: el token del punto 1.
   - `CLOUDFLARE_ACCOUNT_ID`: el Account ID.
   - `BORDE_CLAVE`: el mismo valor del paso 2 (el CI lo sube como secreto del Worker).
3. **Render** conectado al repositorio con el Blueprint (paso 3).
4. **Desplegar:** haz push a `main`, o en GitHub abre Actions > CI/CD > **Run workflow** (rama `main`). El CI ejecuta todas las pruebas y, si pasan, publica el Worker (atiende `https://llegueya.lat` y, como respaldo técnico, `https://llegueya-borde.llegueya-borde.workers.dev`); Render despliega el backend cuando los checks quedan en verde (`autoDeployTrigger: checksPass`).

   Aviso: «Run workflow» solo vuelve a publicar el Worker. Render solo despliega con un commit nuevo en `main` cuyos checks pasan. Para redesplegar el backend sin commit nuevo, usa en Render **Manual Deploy > Deploy latest commit** (o haz un push).

Si hay token de Cloudflare pero falta `BORDE_CLAVE` (o el Account ID), el job falla con un mensaje claro en lugar de publicar un Worker sin firma, porque el backend respondería 403 a todo. Sin token de Cloudflare, la publicación del Worker se omite con un aviso. Los secretos nunca se imprimen en el registro. (No configures `DEPLOY_HOOK_URL` en GitHub: `render.yaml` ya redespliega y un hook causaría doble despliegue.)

### 5. Fijar APP_ORIGIN
`APP_ORIGIN` es `https://llegueya.lat` (sin barra final). Si cambias de dominio, actualízalo en Render y deja que redespliegue. Las escrituras exigen que el `Origin` coincida exactamente con este valor; por eso quien entre por `workers.dev` o `www` es redirigido a la dirección oficial.

### 6. Supabase Auth
Authentication > URL Configuration: **Site URL** = `https://llegueya.lat`; en **Redirect URLs** agrega literalmente esta (el comodín `*` de Supabase no cruza `/`; la recuperación de clave usa un código de 6 dígitos y no necesita otra URL):
- `https://llegueya.lat/api/v1/auth/callback`

Authentication > Emails: configura el SMTP propio y las plantillas «Confirmar registro» y «Reset password» con `{{ .Token }}` (código de 6 dígitos), y deja **Email OTP Length** en 6. Detalle en [CORREO-VERIFICACION.md](CORREO-VERIFICACION.md).

### 7. Google (solo si usas el acceso con Google)
Google Cloud Console > Credenciales > cliente OAuth: en **Orígenes JavaScript autorizados** agrega `https://llegueya.lat` (y, para salir del modo Prueba, el dominio autorizado y las URLs de privacidad y términos: ver «Dominio llegueya.lat»). El URI de redirección sigue siendo el de Supabase (`https://<ref>.supabase.co/auth/v1/callback`).

### 8. TAREAS_CLAVE (tarea diaria de vencimientos de planes)
Cada día a las 6:00 (hora de Lima) el workflow **Tareas diarias** (`.github/workflows/tareas.yml`) llama a `POST /api/v1/tareas/vencimientos` a través del Worker: pasa a Básico los negocios cuyo plan venció y avisa a sus dueños 7 días antes, 3 días antes, el día que vence y al vencer. La ruta no usa sesión: exige la cabecera `X-LlegueYa-Tareas` igual a `TAREAS_CLAVE`; sin la variable configurada responde 503.

1. Genera la clave: `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
2. **GitHub:** Settings > Environments > `produccion` > Environment secrets > secreto `TAREAS_CLAVE` con ese valor.
3. **Render:** servicio `llegueya-api` > Environment > variable `TAREAS_CLAVE` con el MISMO valor (el Blueprint la pide por `sync: false`) y guarda para redesplegar.
4. **Probar:** GitHub > Actions > «Tareas diarias» > **Run workflow**. Debe terminar en verde con `HTTP 200` y los conteos (`revisados`, `vencidos`, `cambiados`, `avisos`). Si Render estaba dormido, el workflow espera y reintenta una vez. Un `401` o `403` indica que las claves no coinciden; un `503` que falta `TAREAS_CLAVE` en Render.
5. Nunca pegues la clave en el chat ni en Git. Para probar a mano en local: `TAREAS_CLAVE=prueba` y `curl -X POST -H "X-LlegueYa-Tareas: prueba" http://127.0.0.1:8000/api/v1/tareas/vencimientos`.

### 9. Cobro con Izipay (pasarela de pago de los planes)
Los planes Plus y Premium se cobran en línea. Mientras no haya cuenta de Izipay, la app usa el **simulador** (`PAGOS_PROVEEDOR=simulador`, el valor por defecto): imita a Izipay con el mismo protocolo y la misma firma, pero no cobra dinero y muestra la página «Izipay — modo simulador». En el `/api/v1/health` aparece `pagos: simulador` y, con APP_ORIGIN https, una advertencia.

**Simulador en https:** como activa planes sin cobrar, con APP_ORIGIN https solo funciona si `PAGOS_SIMULADOR_PERMITIDO=true` (explícito, pensado solo para la demostración; en `render.yaml` va con `sync: false`, así que se pone a mano en Render > Environment). Sin él, los pagos quedan «no disponibles por ahora» (422) y el servidor arranca igual. Además, el simulador exige sesión y solo el dueño de la orden puede aprobar o rechazar. Al tener Izipay, **quita esa variable** y pasa a `PAGOS_PROVEEDOR=izipay`. La clave del simulador es `PAGOS_SIMULADOR_CLAVE` o, si falta, se deriva de `BORDE_CLAVE`/`SUPABASE_SECRET_KEY` (estable entre reinicios). Con izipay en https e `IZIPAY_MODO=TEST`, `/health` avisa que el cobro es de prueba.

Pasar a Izipay real es solo configuración (Render > `llegueya-api` > Environment):

| Variable | Valor |
|---|---|
| `PAGOS_PROVEEDOR` | `izipay` |
| `IZIPAY_SITE_ID` | número de tienda (Shop ID) del back office de Izipay |
| `IZIPAY_CLAVE` | clave de **TEST** o de **PRODUCCION** (secreta; solo en Render) |
| `IZIPAY_MODO` | `TEST` o `PRODUCTION`, igual que la clave |
| `IZIPAY_URL_PAGO` | opcional; por defecto `https://secure.micuentaweb.pe/vads-payment/` |

Con `PAGOS_PROVEEDOR=izipay` y sin `IZIPAY_SITE_ID` o `IZIPAY_CLAVE`, el servidor **no arranca** (error claro en el log): no cae en silencio al simulador.

1. **Migración:** aplica `20261207000100_orden_pago` (tabla `publicidad.orden_pago`; ver el paso de migraciones más abajo). Sin ella, el cobro falla con PostgreSQL.
2. **URL de notificación (IPN)** en el back office de Izipay: Configuración > Reglas de notificaciones > «URL de notificación al final del pago» (y la de rechazo) = `https://llegueya-borde.llegueya-borde.workers.dev/api/v1/pagos/izipay/ipn` (por `workers.dev` a propósito: es servidor a servidor y no debe pasar por la seguridad de la zona). Izipay la llama de servidor a servidor con los datos firmados; solo esa ruta queda sin comprobación de origen, porque la acepta la **firma** (HMAC-SHA256 con tu clave). El Worker no limita esa ruta (Izipay reintenta).
3. **Retorno del navegador:** `https://llegueya.lat/api/v1/pagos/retorno` (la app la envía en cada pago). No activa nada: solo lleva a la persona a `#/mi-espacio?pestana=negocio&pago=<orden>` para ver el estado.
4. **Probar** primero con la clave de TEST y las tarjetas de prueba de Izipay; pasa a `PRODUCTION` con la clave de producción solo después.
5. Un cobro que Izipay confirma pero que ya no corresponde al negocio (cambió de plan, ya estaba pagado a mano) queda con la orden en estado `revisar` y un error en el log: administración debe resolverlo o reembolsar.
6. El Worker tiene un límite para el retorno y el simulador (`LIMITE_PAGOS`, binding nuevo en `wrangler.jsonc`): vuelve a desplegar el Worker.

> Los detalles del protocolo (campos `vads_*`, firma, estados, trans_id de 6 dígitos) se tomaron de la documentación de Lyra y de los repositorios oficiales de Izipay (izipay-pe). **Confírmalos con tu asesor de Izipay** al recibir la cuenta, en especial si exigen otra versión de la API o campos adicionales.

#### Cobro con Link de Pago de Izipay (sin claves)

Si tu cuenta de Izipay es de **Link de Pago** (panel.izipay.pe) y no tiene claves de API, los planes se cobran con un link de monto fijo por plan. No hace falta ninguna variable de entorno.

1. **Cómo funciona.** En «Mi negocio», el botón «Pagar con Izipay (Yape, Plin, QR o tarjeta)» muestra un código de solicitud (`LY-` y 6 caracteres, estable por negocio) con botón «Copiar» y abre el link del plan en una pestaña nueva. El comprador pega ese código en el campo obligatorio «Codigo de solicitud LlegueYa» de Izipay, paga, vuelve y toca «Ya pagué» con su número de operación. El negocio queda como «Pago reportado, en verificación» y los administradores reciben un aviso en la campana.
2. **Verificar y activar.** En Administración → Negocios, la tarjeta muestra «Pago reportado: operación, monto, fecha, código». Compara en panel.izipay.pe (monto y código de solicitud) y pulsa «Confirmar pago» (activa el plan, igual que el pago manual) o «Rechazar reporte» (avisa al dueño).
3. **Crear un link nuevo** (cuando venza, **como máximo cada 180 días**, o cuando cambie el precio de un plan): en panel.izipay.pe crea un link general de **monto fijo** con el precio exacto del plan, métodos Tarjeta, QR, Yape y Plin, y el campo obligatorio «Codigo de solicitud LlegueYa». Copia la URL (`https://checkout.izipay.pe/link/…`).
4. **Pegarlo en LlegueYa:** Administración → Planes → en el plan, campo «Link de pago de Izipay» → «Guardar link» (pide confirmación). Solo se aceptan links `https://checkout.izipay.pe/link/…`; vacío quita el link. **El monto del link debe coincidir con el precio del plan**: LlegueYa no lo comprueba.
5. **Vigentes hoy:** Plus S/ 25.00 (30 días) y Premium S/ 59.00 (365 días), con links que vencen el 31/05/2027. La migración `20261211000200` los carga solo en planes que aún no tienen link.
6. El simulador («Simular pago (demostración)») sigue como opción secundaria solo si el servidor lo permite (`PAGOS_SIMULADOR_PERMITIDO`). El cobro con claves (`vads_*`) de arriba no cambia.

## Dominio llegueya.lat (dominio de prueba actual)

La web oficial es **https://llegueya.lat** (comprado por el dueño; es un dominio de prueba y más adelante se cambiará a un `.com`). `www.llegueya.lat` y `*.workers.dev` redirigen a la oficial (301 desde el Worker para `/` e `/index.html`, y `apps/web/js/oficial.js` en el navegador). `/api/*` en `workers.dev` sigue respondiendo y **queda para las llamadas de servidor a servidor**: la tarea diaria de GitHub y la IPN de Izipay entran por ahí (`https://llegueya-borde.llegueya-borde.workers.dev`), sin pasar por la seguridad de la zona (WAF, Bot Fight Mode), que podría bloquearlas. `workers.dev` es además el **respaldo técnico**.

**Ya configurado**
- Cloudflare: la zona `llegueya.lat` con los NS `ali.ns.cloudflare.com` e `ishaan.ns.cloudflare.com`, y el certificado SSL universal.
- Custom domains del Worker `llegueya-borde` para `llegueya.lat` y `www.llegueya.lat` (también declarados en `routes` de `wrangler.jsonc`, para que el despliegue de CD no los pierda). Con dominio propio la Cache API del Worker actúa (se verificó `X-Cache-Borde: HIT`).
- Render: `APP_ORIGIN=https://llegueya.lat`.
- Supabase: Site URL y Redirect URLs con `https://llegueya.lat`. El inicio de sesión con Google ya funciona en el dominio.
- El dominio oficial sale de un solo lugar por capa: `DOMINIO_OFICIAL` en `wrangler.jsonc` (Worker), la constante de `apps/web/js/dominio.js` (navegador) y `APP_ORIGIN` (backend).
- Páginas legales públicas `/privacidad.html` y `/terminos.html` (estáticas, con rutas relativas), para Google OAuth.

**Falta**
- Google OAuth (para salir del modo «Prueba»): agregar `llegueya.lat` como dominio autorizado, y en la pantalla de consentimiento la página principal (`https://llegueya.lat/`), la política de privacidad (`https://llegueya.lat/privacidad.html`) y los términos (`https://llegueya.lat/terminos.html`).
- Email Routing de Cloudflare (opcional): un correo del dominio que reenvíe a tu bandeja.
- WAF gratis en Cloudflare (reglas de límite o reto solo para rutas de la web; no para `/api/v1/tareas/*` ni `/api/v1/pagos/izipay/ipn`). **No actives Bot Fight Mode** sin excepciones: puede bloquear la tarea diaria de GitHub y la IPN de Izipay (por eso estas dos usan `workers.dev`, que queda fuera de la seguridad de la zona).
- Renovación de la `.lat`: US$25,88 al año.

### Cambiar al dominio definitivo (.com)
1. Cloudflare: agrega la zona del nuevo dominio y cambia los NS en el registrador.
2. `infra/cloudflare/borde/wrangler.jsonc`: reemplaza los patrones de `routes` y la var `DOMINIO_OFICIAL`, y despliega.
3. `apps/web/js/dominio.js`: cambia `DOMINIO_OFICIAL` y pon el dominio de prueba en `DOMINIOS_ANTERIORES` (p. ej. `['llegueya.lat']`: redirige al nuevo, en el Worker y en el navegador; mantén sus custom domains en `routes` mientras quieras que redirija, o quítalos si no). Además: `canonical`, `og:*` y JSON-LD de `index.html`, `robots.txt`, `sitemap.xml` y la constante `URL` de `tests/test_seo.py`. `URL_TAREA` de `tareas.yml` y la IPN de Izipay siguen por `workers.dev` (no cambian).
4. Render: `APP_ORIGIN=https://<nuevo-dominio>` (sin barra final).
5. Supabase Auth: Site URL y Redirect URLs (`/api/v1/auth/callback`).
6. Google OAuth: dominio autorizado y las URLs de privacidad y términos.
7. Izipay: la URL de retorno del navegador (`https://<nuevo-dominio>/api/v1/pagos/retorno`; la IPN sigue por `workers.dev`).
8. Pruebas: `tests/test_seo.py` (constante `URL`); `dominio-oficial.test.mjs` ya usa la constante `DOMINIO_OFICIAL`, no cambia.
9. Email Routing en la nueva zona (si lo usas).
10. Qué hacer con la `.lat`: déjala como redirección (`DOMINIOS_ANTERIORES`) mientras haya enlaces compartidos, o deja que venza (renovación US$25,88 al año) y quítala de `routes`.

## Verificación
```
curl -i https://llegueya-api.onrender.com/api/v1/health          # 200
curl -i https://llegueya.lat/api/v1/health   # 200 vía el borde (también en https://llegueya-borde.llegueya-borde.workers.dev)
curl -i https://llegueya.lat/__borde/salud   # {"estado":"ok"}
curl -sI https://llegueya-borde.llegueya-borde.workers.dev/ | findstr /i location   # 301 a https://llegueya.lat/
curl -i https://llegueya-api.onrender.com/api/v1/catalogo/lugares       # 403: el candado funciona (ajusta la ruta a una real)
```
Abre https://llegueya.lat en el navegador e inicia sesión.

## SEO y buscadores

**Qué hay en la web (todo estático, sin scripts ni estilos en línea)**
- `index.html`: `title` y `description` que empiezan por «LlegueYa», `canonical`, Open Graph/Twitter, `theme-color`, `application-name` y JSON-LD (`WebSite`, `Organization`, `TouristInformationCenter`, `TouristDestination` Ayacucho; sin negocios ni reseñas inventadas). La CSP lo permite porque `application/ld+json` es un bloque de datos, no se ejecuta.
- La «puerta» de acceso lleva en el HTML un `<h1>` visible («LlegueYa: turismo en Ayacucho»), una descripción y enlaces a `/privacidad` y `/terminos`. Es el único texto que ve un buscador sin sesión. Sin texto oculto ni cloaking: los usuarios ven lo mismo (en móvil se oculta el párrafo largo por espacio, pero el `h1` y los enlaces siguen visibles).
- `robots.txt` (permite todo salvo `/api/`) y `sitemap.xml` con `/`, `/privacidad` y `/terminos`. Se usan las rutas sin `.html` porque Cloudflare responde 307 de `/privacidad.html` a `/privacidad`.
- `/.well-known/security.txt` (RFC 9116, contacto `contacto@llegueya.lat`). Wrangler sí sube la carpeta `.well-known`. **Renueva `Expires` antes del 13/12/2027.**

**Search Console (ya hecho por DNS)**
1. Propiedad de dominio `llegueya.lat` verificada con el registro TXT en el DNS de Cloudflare (no hace falta ninguna etiqueta `meta` en el HTML).
2. Sitemaps → enviar `https://llegueya.lat/sitemap.xml`.
3. Inspección de URL → `https://llegueya.lat/` → «Solicitar indexación».

**Bing Webmaster Tools**: entra con la cuenta y usa «Importar desde Google Search Console»; hereda la propiedad y el sitemap.

**IndexNow**: Cloudflare lo envía solo con *Crawler Hints* (ya activado en la zona), sin tocar el código. Avisa a Bing, Yandex y otros cuando cambia el contenido.

**Por qué tarda días**
- Google debe descubrir el sitio, rastrearlo y decidir indexarlo; un dominio nuevo sin enlaces externos puede tardar de días a semanas. Buscar «LlegueYa» a secas compite con otras páginas con ese nombre; pruebe también `site:llegueya.lat` (si aparece, ya está indexado).
- Para acelerar: enlaces desde sitios reales (redes sociales, perfil del curso/universidad) y compartir la URL.

**Límite actual**: la app usa rutas por hash (`#/lugar/...`) y exige sesión, y los buscadores ignoran lo que va tras `#`. Solo la portada se puede indexar. Mejora futura: páginas públicas prerenderizadas de lugares y fiestas (por ejemplo `/lugar/<id>` con HTML estático generado desde el catálogo, JSON-LD `TouristAttraction` y entradas en el sitemap).

## Que nada se pierda al reiniciar (Catálogo, Comunidad, Eventos, Negocios y Avisos en Supabase)

Render Free se reinicia seguido. Si Render no tiene las claves de conexión a la base (las variables `DB_..._DSN`), los lugares editados, las publicaciones, el calendario, los negocios (con su plan pagado) y los avisos de la campana viven solo en la memoria del servidor y **se borran en cada reinicio**. Las fotos sí se conservan (van a Supabase Storage). Para comprobar cómo está tu servidor, abre `https://llegueya-api.onrender.com/api/v1/health`: el bloque `persistencia` dice `configurado` (hay cadena de conexión a la base) o `memoria` para cada servicio, y `advertencias` explica qué falta.

### Parte 1: preparar la base (se hace una sola vez; lo ejecuta quien administra el proyecto)
Un script hace todo: aplica las migraciones pendientes, completa el catálogo, crea los cinco logins con contraseñas nuevas y fuertes, y guarda las claves listas para pegar. No muestra ninguna contraseña en pantalla y al servidor las envía ya cifradas (verificador SCRAM), así no quedan en el registro de la base. Primero un simulacro (no toca nada), luego en serio:
```
.venv\Scripts\python scripts\preparar-credenciales-supabase.py --sincronizar-catalogo
.venv\Scripts\python scripts\preparar-credenciales-supabase.py --aplicar --sincronizar-catalogo
```
Sin más opciones aplica, en este orden, las migraciones que a la base real le faltan: `20261120000100_categorias_y_baja`, `20261123000100_entrada_lugar`, `20261124000100_terminales`, `20261203000100_eventos_persistencia`, `20261203000200_publicidad_notificaciones`, `20261206000100_avatar_url_propio` y `20261207000100_orden_pago`. Cada una va en su propia transacción: si una falla, se revierte, se muestra el archivo y el motivo, y el script se detiene. Todas se pueden repetir sin riesgo.

**`--sincronizar-catalogo`**: cuando el catálogo pasa a la base, solo ve lo que hay en ella (hoy 8 lugares, no 11, y sin terminales ni entradas). Esta opción copia desde los datos del proyecto **solo lo que falta**: los lugares nuevos (con sus fotos), las terminales y, donde la entrada (costo y dónde comprarla) esté vacía, la rellena. **Nunca** cambia ni borra nada de lo que ya existe, ni lo que editó el administrador. Va en una sola transacción y se puede repetir.

Usa las variables `PGHOST`, `PGUSER`, `PGPASSWORD`... del `.env` (el usuario de migración de Supabase). Si tu región de Supabase no es `us-east-1`, añade `--host-pooler <host>` con el host que sale en Supabase > Connect > Session pooler. `TAREAS_CLAVE` se genera una vez y se conserva si repites el script (con `--sin-tareas` no se escribe). Si repites el script, las contraseñas de los logins **cambian** y hay que volver a pegar las claves en Render.

### Parte 2: pegar las claves en Render (lo único que haces tú)
1. Abre el archivo `tmp/dsn-render.txt` de este proyecto (lo creó el script; tiene 6 líneas con `NOMBRE=valor`).
2. En Render abre `llegueya-api` > **Environment** y pulsa **Add**. Para cada línea del archivo, escribe lo que está **antes** del `=` en *Key* (por ejemplo `DB_CATALOGO_DSN`) y lo que está **después** en *Value*. Son seis: `DB_CATALOGO_DSN`, `DB_COMUNIDAD_DSN`, `DB_EVENTOS_DSN`, `DB_PUBLICIDAD_DSN`, `DB_NOTIFICACIONES_DSN` y `TAREAS_CLAVE`.
3. Pulsa **Save, rebuild and deploy**. Espera a que termine y abre el enlace de `/api/v1/health`: todo debe decir `configurado` (hay cadena de conexión) y no debe haber `advertencias`.
4. `TAREAS_CLAVE` también va como secreto `TAREAS_CLAVE` en GitHub (Settings > Environments > produccion), con el mismo valor, para la tarea diaria de vencimientos.
5. Borra `tmp/dsn-render.txt` cuando termines: contiene claves.
6. Prueba (sin ensuciar los datos reales): entra como administrador, crea un **evento de prueba** en el calendario, pulsa **Manual Deploy** en Render para reiniciar el servidor y comprueba que el evento sigue ahí; luego bórralo. No crees negocios de prueba en producción.

Notas:
- Si una variable falta, ese servicio sigue funcionando en memoria (cada una es independiente), pero se pierde al reiniciar.
- Las contraseñas solo existen en Supabase, en `tmp/dsn-render.txt` y en Render, nunca en el repositorio.
- Las sesiones de usuario siguen en memoria: tras un reinicio hay que volver a iniciar sesión.

### En Docker local
`docker compose` ya usa PostgreSQL para Catálogo, Comunidad, Eventos, Publicidad y Notificaciones. En `.env.docker` tiene que estar `DB_EVENTOS_PASSWORD`, `DB_PUBLICIDAD_PASSWORD` y `DB_NOTIFICACIONES_PASSWORD` (ver `env.docker.ejemplo`). Si tu volumen de base de datos ya existía (el script de inicio solo corre con el volumen vacío), aplica lo nuevo sin borrar datos con estos tres comandos (sirven igual en PowerShell, CMD y Git Bash):
```
docker compose --env-file .env.docker up -d db
docker compose --env-file .env.docker exec -T db sh /infra/aplicar-persistencia.sh
docker compose --env-file .env.docker up -d --build
```

## Avisos (plan gratuito)
- **Render Free se duerme** tras ~15 min sin tráfico; la primera petición tarda ~1 minuto en despertar. Dormirse equivale a un reinicio: se cierran todas las sesiones (viven en memoria), y lo mismo ocurre en cada redespliegue. Los eventos, los negocios (planes, fotos, pagos) y los avisos de la campana **sí se conservan** si configuraste las cinco DSN de la sección «Que nada se pierda al reiniciar»; sin ellas viven en memoria y se pierden. Las **fotos no se pierden** si `SUPABASE_SECRET_KEY` está puesta (van a Supabase Storage); aun así, las fotos de un negocio o evento perdido quedan huérfanas en el bucket. Con las cinco DSN ya no quedan huérfanas las fotos de los negocios.
- **Consejo para la demo:** abre la URL 1-2 minutos antes y carga los datos de demo justo antes de presentar.
- La Cache API del Worker **sí funciona** (se verificó `X-Cache-Borde: HIT`) y ahora también en el dominio propio `llegueya.lat`.
- **Respaldo en KV (gratis):** el namespace «llegueya-respaldo» ya está enlazado (`kv_namespaces` en `wrangler.jsonc`); el Worker guarda la última respuesta de solo 7 URL exactas que pide la web sin sesión (lugares con `limite=48` y `limite=12`, mapa, destinos, eventos, música y sonido de aviso; como mucho una escritura cada 10 min por clave, solo si cambió, con tope diario por aislamiento) y la sirve con `X-Respaldo-Borde: KV` si Render no responde. Sin el binding todo funciona igual.
- Rate Limiting del Worker: son **4** límites (`LIMITE_ACCESO`, `LIMITE_ASISTENTE`, `LIMITE_SUBIDAS` y `LIMITE_PAGOS`).
- `infra/nginx/` **no está adoptado en producción**: es una alternativa para Docker o un VPS; en producción el borde es el Worker.
- La app OAuth de Google está en modo Prueba: solo entran los usuarios de prueba registrados.
- **Supabase Free pausa el proyecto tras 7 días sin actividad**; se reactiva desde el panel.
- Con un solo backend activo el balanceo no reparte; el failover usa el respaldo de `ORIGENES_RESPALDO` (ver «Balanceo y respaldo gratis»).
- `/__borde/salud` es público y solo informa `ok` o `degradado`.

## Balanceo y respaldo gratis

### Por qué no usamos Cloudflare Load Balancing
El producto de balanceo de Cloudflare cuesta desde **US$5/mes** (verificado en el panel el 13/12/2026) y no hay versión gratuita. El Worker ya hace el trabajo (`infra/cloudflare/borde/src/logica.js`), así que el costo del balanceo es 0.

### Cómo funciona el balanceo del Worker
- **Orígenes activos (`ORIGENES`)**: reparten el tráfico con **afinidad de sesión** (la cookie `ly_session` cae siempre en el mismo origen; sin cookie, al azar), porque las sesiones viven en memoria del proceso.
- **Orígenes de respaldo (`ORIGENES_RESPALDO`)**: **no reciben tráfico normal**. Solo se usan cuando los activos están pausados o acaban de fallar, y **solo para lecturas públicas: GET/HEAD sin cookie `ly_session`** (navegación pública). Escrituras, `/auth/*` (incluido el callback), y cualquier petición con sesión siguen el orden de siempre (activos aunque estén pausados) y **nunca** van al respaldo: las sesiones y el PKCE viven en memoria del activo, y así un 502 pasajero no desloguea a nadie. La afinidad aplica solo entre activos. Vacío o ausente = comportamiento anterior (sin respaldo).
- **Failover**: un origen se considera caído por error de red, timeout, 502/503/504 no JSON o el 404 de Render con `x-render-routing: no-server`. Se **pausa 30 s** y el orden de intento pasa a ser: activos vivos, respaldos vivos, activos pausados, respaldos pausados. Pasados los 30 s, el principal vuelve a probarse. Si el respaldo también falla de inmediato (p. ej. `no-server`), se marca caído y el GET se reintenta una vez sobre el principal tras 5 s, aunque este haya agotado sus 30 s.
- **Tiempos de espera**: un GET público al principal espera 30 s (`TIMEOUT_ACTIVO_CON_RESPALDO_MS`) antes de pasar al respaldo, solo mientras el respaldo no esté marcado caído; el respaldo espera hasta 75 s (`TIMEOUT_RESPALDO_MS`), porque puede estar despertando. Escrituras y peticiones con sesión conservan los 75 s.
- La respuesta lleva `X-LlegueYa-Backend: respaldo` cuando la atendió el respaldo (`1`, `2`... para los activos).
- **El cron de `*/10` calienta SOLO `ORIGENES`.** El respaldo se deja dormir para no gastar las horas gratis.

### Segundo origen tibio en otra región (costo 0)
`render.yaml` define `llegueya-api-respaldo`: mismo Dockerfile, plan Free, región **oregon** (otro dominio de fallo que virginia; Frankfurt queda más lejos de Perú). Es de **solo lecturas públicas**. Sus variables se copian del principal con `fromService` + `envVarKey` (no pide secretos a mano; se actualizan en cada sync del Blueprint). No lleva `PAGOS_*` ni `IZIPAY_*`, porque no recibe escrituras ni pagos.
- **`autoDeployTrigger: off`**: no se redespliega con cada push (despertaría el servicio y gastaría horas). Se despliega **a mano** desde Render > `llegueya-api-respaldo` > **Manual Deploy > Deploy latest commit** después de cambios importantes o migraciones, para que no quede con código viejo. Usa la misma base de datos Supabase, así que Catálogo, Comunidad, Eventos y Negocios son los mismos. La aplicación no tiene planificador interno: las tareas diarias llegan por HTTP desde GitHub Actions a través del Worker y los correos los envía Supabase, así que no se duplican.
- Si añades o cambias una variable en el principal, repítela en el respaldo con `fromService`. Una variable de lectura puesta a mano solo en el panel del principal (no en `render.yaml`) hay que copiarla a mano al respaldo.
- La URL esperada es `https://llegueya-api-respaldo.onrender.com`; si Render añade un sufijo, cámbiala en `ORIGENES_RESPALDO` de `wrangler.jsonc`.

### Limitaciones
- **Arranque en frío de ~50 s** en la primera petición tras un fallo: el respaldo está dormido hasta que lo necesitan.
- **Las sesiones viven en memoria**: el respaldo no atiende sesiones, así que durante una caída del principal los usuarios con sesión ven el aviso de mantenimiento y los anónimos siguen navegando lo público.
- **Horas gratis**: Render Free da 750 h al mes **por workspace, compartidas entre todos los servicios gratuitos**. El principal, mantenido despierto por el cron, consume ~744 h en un mes de 31 días; las horas que el respaldo permanezca despierto pueden agotar el cupo y Render suspende los servicios gratuitos hasta el mes siguiente. **Cualquiera que visite `https://llegueya-api-respaldo.onrender.com` (bots, escáneres) lo despierta** y consume horas; el candado `X-LlegueYa-Borde` rechaza `/api`, pero el contenedor arranca igual. Vigila Render > Billing > Usage; si hace falta, reduce el cron (p. ej. solo de día) o pasa el principal a un plan de pago.
- Cuando atiende el respaldo, también valen las copias de KV (`X-Respaldo-Borde`) si ambos fallan.

### Cómo probar el failover
1. Comprueba cada origen: `curl https://llegueya-api.onrender.com/api/v1/health` y `curl https://llegueya-api-respaldo.onrender.com/api/v1/health` (el segundo tarda ~50 s si dormía).
2. En Render, **Suspend** `llegueya-api` (o cambia `ORIGENES` a una URL inexistente con `wrangler deploy`).
3. `curl -i https://llegueya.lat/api/v1/eventos`: debe responder 200 con `X-LlegueYa-Backend: respaldo` (la primera vez tarda hasta ~30 s + el arranque del respaldo). `https://llegueya.lat/__borde/salud` informa `degradado`.
4. Reanuda `llegueya-api`; tras la pausa de 30 s y su arranque, `X-LlegueYa-Backend` vuelve a `1`.
5. Pruebas automáticas: `npm run test:unidad` (`tests/jest/unidad/borde-respaldo-origen.test.mjs`).

## Alternativa de emergencia: publicar el Worker desde una PC
Solo si GitHub Actions no está disponible. Desde `infra/cloudflare/borde`:
```
npm ci
npx wrangler login
npx wrangler secret put BORDE_CLAVE     # pega el mismo valor del paso 2
npx wrangler deploy
```
