# Desarrollo de LlegueYa

El SDD describe el producto objetivo; esta carpeta registra lo que funciona en la primera versión y cómo ejecutarlo. Las mediciones de calidad están en [Sprint 2](../07-sprint2/README.md).

## Servicios implementados

| Servicio | Qué hace | Datos |
|---|---|---|
| Identidad (I) | Registro con correo y código de verificación de 6 dígitos, acceso con correo y clave o con Google (Supabase, PKCE), recuperación de clave, sesión HttpOnly renovada con *refresh token* (7 días). Límite de intentos por IP y bloqueo de 15 min por cuenta tras 5 claves incorrectas. | Supabase Auth; sesiones en memoria del proceso. |
| Catálogo (C) | Lugares con fotos y atribución, vista previa sin cuenta y ficha completa con sesión, entrada (costo y dónde comprarla), mapa con capas, destinos, favoritos, terminales y paraderos, transporte público por destino, búsqueda de sitios y rutas a pie o en auto. **Música de bienvenida**: la puerta de acceso suena con «Stone of the Sun» (`apps/web/sonidos/fondo-stone-of-the-sun-v1.mp3`) hasta que alguien inicia sesión, con un botón para silenciarla (se recuerda en el dispositivo). Administración → «Sonidos» cambia (audio MP3, M4A, OGG, WebM o video MP4, del que solo suena el audio) o restablece dos sonidos: la música de bienvenida (hasta 20 MB) y el sonido de las notificaciones Chaski (hasta 5 MB, corto); los ajustes viven en `catalogo.ajuste` (`musica_puerta`, `sonido_aviso`). Cada persona solo puede silenciar el sonido de avisos y apagar la vibración (Mi cuenta o el icono de altavoz de la campana). Caché TTL + ETag + `Cache-Control` para CDN. | PostgreSQL (`DB_CATALOGO_DSN`) o datos de demostración en memoria. |
| Comunidad (M) | Muro tipo red social ordenado por interés, publicaciones con foto, me gusta, comentarios y respuestas en hilo, guardados, reportes, destacados y reputación de autores. Moderación previa por defecto. | PostgreSQL (`DB_COMUNIDAD_DSN`) o memoria. Fotos en disco local detrás del puerto `AlmacenFotos`. |
| Eventos (E) | Calendario de fiestas con foto y «Avísame»; administración crea, edita y elimina eventos. Las fechas tradicionales se marcan como referenciales. | Memoria. |
| Publicidad (P) | Negocios turísticos (hospedaje, restaurante, movilidad, agencias/paquetes, artesanía) eligen un plan **Básico**, **Plus** o **Premium**; administración verifica requisitos por rubro, registra el pago manual y aprueba. Cada nivel define cuántas fotos, videos y datos de contacto se muestran. | Memoria; fotos de negocios en `data/fotos/negocios`. |
| Recomendaciones (R) | Planes de viaje por días que propone Willaq Uma; el viajero los acepta y quedan en Mi espacio. Se revalidan contra el Catálogo. | Memoria. |
| Administración | Panel `#/admin` (correos en `ADMIN_CORREOS`): moderar publicaciones y comentarios, resolver reportes, suspender cuentas, gestionar lugares, terminales y eventos, verificar negocios y definir planes. | Coordina Identidad, Catálogo, Comunidad, Eventos y Publicidad. |
| Asistente (A) | **Willaq Uma**, el sabio guía (solo con cuenta): se presenta la primera vez y luego saluda según la hora; recomienda por gustos, arma viajes por días e informa entradas y terminales. Responde solo con lugares, fiestas, experiencias y negocios publicados y verificados en LlegueYa: si algo no está publicado, lo dice. Con `GEMINI_API_KEY`, Google Gemini solo redacta los párrafos con hechos ya elegidos y filtrados por el motor de reglas, con respaldo a reglas si falla ([diseño y seguridad](../08-sprint3/05-seguridad-ia-y-cache.md)). | Lee Catálogo, Eventos, Comunidad y Publicidad. |

La web (`apps/web/`) es HTML, CSS y módulos JavaScript sin compilación.

## Ejecutar en Windows (Python 3.12)

La forma más simple es `iniciar-llegueya.bat`: crea `.venv`, instala dependencias y arranca el servidor en <http://127.0.0.1:8000>. A mano, desde la raíz del repositorio:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn services.gateway.composicion:crear_app --factory --host 127.0.0.1 --port 8000 --no-access-log
```

Abrir **http://127.0.0.1:8000** (no `file://`). Para entrar con Google: [Google y Supabase](GOOGLE-SUPABASE.md). Correos y cuentas en local: [Correos en local](CORREOS-EN-LOCAL.md) y [Código de verificación](CORREO-VERIFICACION.md). Con Docker (aplicación + PostgreSQL): [Docker y laboratorios](DOCKER-Y-LABS.md).

Variables útiles en `.env`:

| Variable | Para qué |
|---|---|
| `SUPABASE_PROJECT_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_GOOGLE_ACTIVO` | Activan las cuentas con correo y el botón de Google. |
| `DB_CATALOGO_DSN`, `DB_COMUNIDAD_DSN` | Leen y escriben en PostgreSQL con los logins `llegueya_*` (ver `supabase/manual/`). Vacías = memoria. |
| `COMUNIDAD_AUTOPUBLICAR` | Por defecto `true`: se publica al instante y el administrador retira lo que no sea turístico o falte el respeto. Con `false` vuelve la revisión previa («En revisión»). |
| `CATALOGO_CACHE_TTL` | Segundos de caché del catálogo (60 por defecto). |
| `ADMIN_CORREOS` | Correos con acceso al panel de administración, separados por comas. |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Opcionales: con clave, Willaq Uma usa Gemini solo para redactar; sin ella responde con su motor de reglas. |
| `BORDE_CLAVE` | Candado de origen compartido con el Worker de Cloudflare; vacía en local. |

### Probar la sesión sin cuentas reales

`tests/servidor_e2e.py` arranca la misma composición con un proveedor de identidad **doble** que simula el regreso de Google. Sirve para las pruebas End to End y de carga; no está en Docker ni en el gateway. `demo-admin.bat` lo abre en el puerto 8010 (la primera cuenta es la administradora de prueba).

```powershell
$env:APP_ORIGIN="http://127.0.0.1:8010"; .\.venv\Scripts\python.exe -m uvicorn tests.servidor_e2e:app --port 8010
```

## Pruebas y calidad

| Tipo | Comando | Resultado |
|---|---|---|
| Unitarias, integración HTTP y arquitectura (pytest) | `python -m coverage run -m pytest tests -q` | 384 pruebas correctas y 6 omitidas; las 6 de PostgreSQL real se ejecutan con `TEST_DATABASE_URL` (en CI, PostgreSQL 16) |
| Puerta de cobertura | `python -m coverage json` y `python scripts/comprobar-cobertura.py` | Los 9 paquetes de `services/` ≥ 90 % de líneas y de ramas |
| Lógica web, borde y API (Jest) | `npm run test:cobertura` | 30 pruebas unitarias y 59 de API; 100 % de líneas en `util.js` y `logica.js` |
| Contrato OpenAPI | `python scripts/exportar-openapi.py --check` | 107 operaciones, al día con el código |
| End to End (Playwright) | servidor de pruebas en 8010 + `node tests/web-navegador.mjs` | 21 recorridos en Chromium, incluida la vista móvil |
| Carga (k6) | `k6 run -e BASE_URL=http://127.0.0.1:8010 -e PERFIL=escalabilidad tests/carga/k6-plataforma.js` | Hasta 2 000 usuarios sin errores ([resultados](../07-sprint2/07-validacion-atributos-calidad.md)) |
| Base de datos | `node supabase/tests/validar-base.mjs` | Migraciones, RLS y permisos validados |

Todo corre en GitHub Actions (`.github/workflows/ci.yml`) en cada *push* y *pull request*: [detalle del flujo](../07-sprint2/06-pruebas-automatizadas-y-ci.md#64-flujo-cicd-en-github-actions).

## Arquitectura del código

Cada servicio tiene `dominio.py` (reglas, sin frameworks), `aplicacion.py` (casos de uso y puertos), `infraestructura.py` (memoria, PostgreSQL, almacén, caché), `presentacion.py` (FastAPI) y, cuando se despliega solo, `composicion.py` con su `crear_app()`. `services/compartido/` tiene las cabeceras de seguridad, el límite de intentos, la documentación OpenAPI y el puerto `VerificadorSesion` (en proceso o por HTTP a Identidad). `services/gateway/` reúne los servicios en un solo proceso; `infra/nginx/` y el Worker de `infra/cloudflare/borde/` enrutan y balancean cuando se despliegan por separado. Estructura completa y colección de Postman: [Estructura y Postman](ESTRUCTURA-Y-POSTMAN.md).

## Configuración del entorno de despliegue

La primera versión se publica con **Cloudflare Workers** (entrada pública y web estática), **Render** (backend Docker, plan free) y **Supabase** (PostgreSQL y Auth), con **Google Gemini** como redactor opcional de Willaq Uma. Resumen de lo que se configura:

- **Supabase:** aplicar las migraciones en orden, el seed y los logins `llegueya_*` (`supabase/manual/crear-logins-servicios.sql`); en Auth, Site URL y dos Redirect URLs con la URL pública. Capacidad y conexión: [Base de datos y capacidad](BASE-DATOS-Y-CAPACIDAD.md).
- **Render:** Blueprint `render.yaml` con las variables de entorno (`APP_ORIGIN`, `BORDE_CLAVE`, Supabase, DSN, Gemini).
- **Cloudflare:** `wrangler deploy` desde `infra/cloudflare/borde` y el secreto `BORDE_CLAVE` (el mismo valor que en Render).
- **Google:** origen JavaScript autorizado con la URL pública; la pantalla de consentimiento sigue en modo Prueba.

Paso a paso: [Publicar en Render y Cloudflare](DESPLIEGUE-RENDER-CLOUDFLARE.md). Variables por entorno, arquitectura implementada y flujo CI/CD: [Sprint 3](../08-sprint3/README.md). La alternativa con dominio propio está en [DNS, CDN y despliegue](DESPLIEGUE-DNS-CDN.md).

## App móvil (Play Store / App Store)

Todo lo que depende del dispositivo en los avisos (sonar y vibrar) está aislado en `apps/web/js/avisos-dispositivo.js` (`sonar(url)`, `vibrar(patron)`, `soportaVibracion()`). Hoy usa HTMLAudio y `navigator.vibrate` (iOS Safari no lo tiene; se protege con `if`). Al publicar en tiendas, ese archivo se reemplaza por Capacitor (`Haptics` para vibrar y `LocalNotifications` o un plugin de audio para el sonido) sin tocar `notificaciones.js` ni `sonido.js`. Para llegar a las tiendas habría que: (1) empaquetar la web como PWA con TWA en Android o con Capacitor en Android e iOS (el manifiesto `site.webmanifest` ya existe; hay que servir los íconos y registrar un service worker); (2) pedir permiso de notificaciones y configurar notificaciones push (Firebase Cloud Messaging en Android y APNs en iOS) para avisar con la app cerrada; (3) crear el cliente OAuth tipo Android (con el SHA-1 de la firma) en Google Cloud y sumar su ID en Supabase, como ya anota `CLAUDE.md`; y (4) revisar que `APP_ORIGIN`, la CSP (`connect-src 'self'`) y las URLs de retorno de OAuth acepten el esquema de la app.

## Siguiente iteración

- Adaptadores PostgreSQL para Eventos, Publicidad y Recomendaciones (los puertos ya los aíslan; solo cambia la infraestructura).
- Sesiones compartidas entre réplicas (las fotos ya van a Supabase Storage); a futuro, originales/derivados con retiro de EXIF o CDN.
- Activar Izipay real en producción (la integración y el simulador ya están hechos: solo faltan las credenciales) y mayor variedad de redacción en Willaq Uma.
