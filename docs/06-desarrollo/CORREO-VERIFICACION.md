# Registro con código de verificación por correo

Al crear una cuenta, LlegueYa pide a Supabase Auth que envíe un
correo con un **código de 6 dígitos**; la persona lo escribe en la pantalla de acceso y su
cuenta queda activa con la sesión abierta.

- `POST /api/v1/auth/registro` → `{"estado": "confirmar"}` cuando falta verificar el correo.
- `POST /api/v1/auth/verificar` `{correo, codigo}` → abre la sesión (Supabase `POST /auth/v1/verify`, `type: email`).
- `POST /api/v1/auth/reenviar` `{correo}` → nuevo código (Supabase `POST /auth/v1/resend`, `type: signup`). La web espera 60 s entre envíos.
- Tras 5 códigos inválidos o vencidos para el mismo correo se bloquea 10 minutos (además de los límites de Supabase). Los errores de límite de Supabase (`over_request_rate_limit`) y de red o 5xx no cuentan como intento fallido.
- El código tiene siempre **6 dígitos exactos** (registro y recuperación): en Supabase, **Email OTP Length** debe ser 6.

## Configuración en el panel de Supabase (la hace el dueño del proyecto)

1. **Authentication → Sign In / Providers → Email**: activar *Confirm email*.
2. **Authentication → Emails → SMTP Settings**: activar *Custom SMTP*. El SMTP de prueba de
   Supabase solo escribe a los miembros del equipo del proyecto y unas pocas veces por hora;
   para usuarios reales hace falta un proveedor propio (Brevo, Resend, Amazon SES, o Gmail con
   contraseña de aplicación). Usa un remitente del dominio del proyecto si lo tienes.
3. **Authentication → Emails → Templates → Confirm signup**: poner el código en el correo, por ejemplo:

   ```html
   <h2>Tu código de LlegueYa</h2>
   <p>Escribe este código en la pantalla de registro:</p>
   <p style="font-size:28px;letter-spacing:6px"><strong>{{ .Token }}</strong></p>
   <p>Vence en 1 hora. Si no creaste una cuenta, ignora este correo.</p>
   ```

   (`{{ .Token }}` es el código de 6 dígitos. Puedes dejar también `{{ .ConfirmationURL }}`;
   el enlace sigue funcionando por `/api/v1/auth/callback`.)
4. **Authentication → Rate Limits**: revisar el límite de correos por hora según el proveedor SMTP.

Las credenciales SMTP se guardan solo en el panel de Supabase; nunca en este repositorio.

## Recuperar la clave con código

La clave se recupera igual que se verifica el registro: con un código de 6 dígitos, sin enlaces.

- `POST /api/v1/auth/recuperar` `{correo}` → responde **siempre lo mismo y al instante** (200), exista o no la cuenta, y después de responder pide a Supabase (`POST /auth/v1/recover`) el correo «Reset password». Hay un enfriamiento silencioso de 65 s por correo (5 s más que el límite de 60 s de Supabase): si se repite antes, no se vuelve a llamar a Supabase y la respuesta es la misma. Los errores del envío (por ejemplo, límite de correos del SMTP) no se muestran a la persona: se registran en el log del servidor solo con su código de error, sin correos ni tokens.
- `POST /api/v1/auth/recuperar/confirmar` `{correo, codigo, clave}` → valida el formato, verifica el código (Supabase `POST /auth/v1/verify`, `type: recovery`), cambia la clave (`PUT /auth/v1/user`) y abre la sesión con la cookie `ly_session`. Los tokens nunca llegan al navegador. Si Supabase rechaza la clave (por ejemplo, igual a la anterior), el código ya se gastó: se revoca esa sesión (`POST /auth/v1/logout?scope=local`), no queda sesión abierta, no cuenta como código inválido y se pide un código nuevo (la web limpia el campo y deja correr la cuenta atrás de 65 s de «Reenviar código»: hasta que se active, ni el servidor ni Supabase enviarían otro correo).
- Tras 5 códigos inválidos o vencidos para el mismo correo se bloquea 10 minutos. Este contador es independiente del de registro, para que nadie pueda bloquear el registro de otra persona (ni al revés). Los intentos se reservan antes de llamar a Supabase, así que peticiones simultáneas no superan el límite.
- «Cambiar clave» en Mi espacio usa el mismo flujo: envía el código al correo de la sesión.

### Plantilla «Reset password» (código de recuperación)

Dónde: Supabase → **Authentication → Emails → Templates → Reset password**.

Asunto: `Tu código para recuperar la clave de LlegueYa`

```html
<h2>Recupera tu clave de LlegueYa</h2>
<p>Escribe este código en la pantalla de LlegueYa para crear tu clave nueva:</p>
<p style="font-size:32px;letter-spacing:8px;font-weight:bold;margin:16px 0">{{ .Token }}</p>
<p>El código vence en 1 hora y solo sirve una vez.</p>
<p>Si no lo pediste, ignora este correo: tu clave actual sigue igual.</p>
```

- Usa `{{ .Token }}` y **no** pongas `{{ .ConfirmationURL }}`: el flujo por enlace ya no existe en LlegueYa.
- El correo sí puede llevar estilos en línea (es un correo, no la web, así que la CSP no aplica).
- Vigencia: **Authentication → Sign In / Providers → Email → Email OTP Expiration** (por defecto 3600 s = 1 hora; que coincida con lo que dice el correo). **Email OTP Length** debe quedar en 6 (la web y el servidor aceptan exactamente 6 dígitos).
- Requiere el SMTP propio del paso 2 para escribir a cualquier correo.

## Probar sin enviar correos

`tests/servidor_e2e.py` usa un proveedor de identidad doble (código fijo en pruebas) y
`tests/test_planes_negocio.py` cubre registro, código incorrecto, bloqueo y reenvío. En la recuperación el doble usa el código fijo `246810` (`tests/test_cuentas.py`).

## Activar «Continuar con Google»

El botón ya está en la bienvenida, en «Iniciar sesión» y en «Crear cuenta»; solo aparece cuando Google está activo.

1. Google Cloud Console → APIs y servicios → Credenciales → *ID de cliente OAuth* (aplicación web).
   URI de redirección autorizada: `https://<tu-proyecto>.supabase.co/auth/v1/callback`.
2. Supabase → Authentication → Sign In / Providers → **Google**: activar y pegar el Client ID y el Client Secret.
3. Supabase → Authentication → URL Configuration → *Redirect URLs*: agregar `http://127.0.0.1:8000/api/v1/auth/callback`
   (y la URL pública cuando la app esté en línea).
4. En `.env`: `SUPABASE_GOOGLE_ACTIVO=true` y reiniciar el servidor.
