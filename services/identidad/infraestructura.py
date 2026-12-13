from urllib.parse import urlencode
import httpx
from .dominio import (ALIAS_HISTORIAL_MAX, CLAVE_INCORRECTA, CODIGO_INVALIDO, CORREO_REGISTRADO, NOMBRE_FOTO, UUID, AuthError, Credencial, Usuario,
                      alias_guardado, url_foto)

# Códigos de error de Supabase Auth → mensaje claro para el usuario.
MENSAJES = {
    'user_already_exists': CORREO_REGISTRADO,
    'email_exists': CORREO_REGISTRADO,
    'weak_password': 'La clave es muy débil. Usa al menos 8 caracteres con letras y números.',
    'invalid_credentials': CLAVE_INCORRECTA,
    'email_not_confirmed': 'Primero confirma tu correo: revisa tu bandeja de entrada o spam.',
    'over_email_send_rate_limit': 'Se enviaron muchos correos seguidos. Espera unos minutos y vuelve a intentarlo.',
    'over_request_rate_limit': 'Demasiados intentos. Espera unos minutos.',
    'email_address_not_authorized': 'El servidor de correo del proyecto aún no puede escribir a ese correo. Administración debe configurar el envío de correos (SMTP).',
    'email_address_invalid': 'Ese correo no es válido.',
    'signup_disabled': 'El registro con correo está desactivado por ahora.',
    'same_password': 'La nueva clave debe ser distinta de la anterior.',
    'otp_expired': CODIGO_INVALIDO,
    'otp_disabled': CODIGO_INVALIDO,
    'over_email_send_rate_limit_resend': 'Ya te enviamos un código hace poco. Espera un minuto y vuelve a pedirlo.',
}


class Supabase:
    def __init__(self, url, key, origin, transport=None, secreta=None):
        self.url, self.key, self.origin = url, key, origin
        self.transport = transport
        self.secreta = secreta   # sb_secret_ (solo del servidor): permite guardar la foto de perfil en app_metadata

    @property
    def fotos_persistentes(self):
        return bool(self.secreta)

    def autorizar(self, challenge):
        return self.url + '/auth/v1/authorize?' + urlencode({
            'provider': 'google', 'redirect_to': self.origin + '/api/v1/auth/callback',
            'code_challenge': challenge, 'code_challenge_method': 's256',
            'scopes': 'openid email profile',
        })

    async def request(self, method, path, token=None, body=None, admin=False):
        headers = {'apikey': self.secreta if admin else self.key}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        try:
            async with httpx.AsyncClient(timeout=10, transport=self.transport, follow_redirects=False) as client:
                response = await client.request(method, self.url + '/auth/v1/' + path, headers=headers, json=body)
        except httpx.HTTPError as exc:
            raise AuthError('No pudimos conectar con el servicio de cuentas. Vuelve a intentarlo.') from exc
        try:
            data = response.json() if response.content else {}
        except ValueError:
            data = None
        if response.status_code >= 400 or not isinstance(data, dict):
            codigo = data.get('error_code') or data.get('code') if isinstance(data, dict) else None
            raise AuthError(MENSAJES.get(codigo, AuthError().mensaje) if isinstance(codigo, str) else AuthError().mensaje)
        return data

    @staticmethod
    def _credencial(data):
        token, seconds = data.get('access_token'), data.get('expires_in')
        if not isinstance(token, str) or not token or type(seconds) is not int:
            raise AuthError()
        refresco = data.get('refresh_token')
        return Credencial(token, seconds, refresco if isinstance(refresco, str) and 0 < len(refresco) < 512 else None)

    async def registrar(self, correo, clave, nombre, challenge):
        destino = urlencode({'redirect_to': self.origin + '/api/v1/auth/callback'})
        data = await self.request('POST', 'signup?' + destino, body={
            'email': correo, 'password': clave, 'data': {'full_name': nombre},
            'code_challenge': challenge, 'code_challenge_method': 's256'})
        # Con «Confirm email» activo Supabase no devuelve sesión: llega un correo con el enlace.
        return self._credencial(data) if data.get('access_token') else None

    async def verificar_codigo(self, correo, codigo):
        """Código de 6 dígitos del correo de confirmación (plantilla con {{ .Token }}). Devuelve la sesión."""
        return self._credencial(await self.request('POST', 'verify', body={'type': 'email', 'email': correo, 'token': codigo}))

    async def reenviar_codigo(self, correo):
        await self.request('POST', 'resend', body={'type': 'signup', 'email': correo})

    async def entrar_con_clave(self, correo, clave):
        return self._credencial(await self.request('POST', 'token?grant_type=password', body={'email': correo, 'password': clave}))

    async def recuperar(self, correo):
        """Pide el correo «Reset password»; con {{ .Token }} en la plantilla lleva el código de 6 dígitos."""
        await self.request('POST', 'recover', body={'email': correo})

    async def verificar_recuperacion(self, correo, codigo):
        return self._credencial(await self.request('POST', 'verify', body={'type': 'recovery', 'email': correo, 'token': codigo}))

    async def cerrar_sesion(self, token):
        """Revoca solo esta sesión (scope=local); se usa para no dejar viva la sesión de una recuperación fallida."""
        await self.request('POST', 'logout?scope=local', token=token)

    async def refrescar(self, refresco):
        return self._credencial(await self.request('POST', 'token?grant_type=refresh_token', body={'refresh_token': refresco}))

    async def cambiar_clave(self, token, clave):
        await self.request('PUT', 'user', token=token, body={'password': clave})

    async def intercambiar(self, code, verifier):
        # No persistimos refresh ni tokens Google en esta etapa local.
        return self._credencial(await self.request('POST', 'token?grant_type=pkce', body={'auth_code': code, 'code_verifier': verifier}))

    async def fijar_foto(self, usuario_id, clave):
        """Guarda (o quita, con None) la clave de la foto en app_metadata: el usuario no puede editarla."""
        if not self.secreta or not UUID.match(usuario_id or ''):
            raise AuthError()
        await self.request('PUT', f'admin/users/{usuario_id}', body={'app_metadata': {'foto_perfil': clave}}, admin=True)

    async def foto_de(self, usuario_id):
        """Clave de la foto vigente de cualquier persona (None si no tiene), leída de app_metadata con la clave secreta."""
        if not self.secreta or not UUID.match(usuario_id or ''):
            raise AuthError()
        data = await self.request('GET', f'admin/users/{usuario_id}', admin=True)
        meta = data.get('app_metadata')
        foto = meta.get('foto_perfil') if isinstance(meta, dict) else None
        return foto if isinstance(foto, str) and NOMBRE_FOTO.match(foto) else None

    async def fijar_alias(self, usuario_id, alias, historial, neutro=False):
        """Guarda (o quita, con None) el seudónimo y su historial en app_metadata: la persona no puede editarlos desde el navegador."""
        if not self.secreta or not UUID.match(usuario_id or ''):
            raise AuthError()
        await self.request('PUT', f'admin/users/{usuario_id}', body={'app_metadata': {
            'alias': alias, 'alias_neutro': bool(neutro), 'alias_historial': list(historial)[-ALIAS_HISTORIAL_MAX:]}}, admin=True)

    async def ficha_admin(self, usuario_id):
        """Quién es la persona detrás de una cuenta (nombre real, correo, seudónimo e historial), leído con la clave secreta."""
        if not self.secreta or not UUID.match(usuario_id or ''):
            raise AuthError()
        data = await self.request('GET', f'admin/users/{usuario_id}', admin=True)
        metadata = data.get('user_metadata') if isinstance(data.get('user_metadata'), dict) else {}
        meta = data.get('app_metadata') if isinstance(data.get('app_metadata'), dict) else {}
        correo = data.get('email') if isinstance(data.get('email'), str) else None
        historial = []
        for h in meta.get('alias_historial') if isinstance(meta.get('alias_historial'), list) else []:
            if isinstance(h, dict) and type(h.get('ts')) is int and h['ts'] > 0 and h.get('por') in ('usuario', 'administracion'):
                historial.append({'alias': h['alias'] if isinstance(h.get('alias'), str) else None, 'ts': h['ts'], 'por': h['por'],
                                  'retirado': h['retirado'] if isinstance(h.get('retirado'), str) else None})
        proveedor = meta.get('provider')
        return {'nombre_real': str(metadata.get('full_name') or metadata.get('name') or 'Viajero')[:100],
                'correo': correo.lower()[:254] if correo else None, 'alias': alias_guardado(meta.get('alias')), 'neutro': meta.get('alias_neutro') is True, 'historial': historial,
                'metodo': proveedor if isinstance(proveedor, str) else None,
                'creado': data.get('created_at') if isinstance(data.get('created_at'), str) else None,
                'ultimo_acceso': data.get('last_sign_in_at') if isinstance(data.get('last_sign_in_at'), str) else None}

    async def usuario(self, token):
        data = await self.request('GET', 'user', token=token)
        if not isinstance(data.get('id'), str) or not data['id'] or data.get('is_anonymous'):
            raise AuthError()
        metadata = data.get('user_metadata') or {}
        if not isinstance(metadata, dict):
            raise AuthError()
        name = metadata.get('full_name') or metadata.get('name') or 'Viajero'
        avatar = metadata.get('avatar_url') or metadata.get('picture')
        # Solo aceptamos avatares HTTPS de Google; cualquier otro valor se descarta.
        if not (isinstance(avatar, str) and avatar.startswith('https://lh3.googleusercontent.com/') and len(avatar) < 500):
            avatar = None
        meta = data.get('app_metadata')
        foto = meta.get('foto_perfil') if isinstance(meta, dict) else None
        if isinstance(foto, str) and NOMBRE_FOTO.match(foto):   # la foto subida tiene prioridad sobre la de Google
            avatar = url_foto(data['id'], foto)
        correo = data.get('email') if isinstance(data.get('email'), str) else None
        return Usuario(data['id'], str(name)[:100], avatar, correo.lower()[:254] if correo else None,
                       alias_guardado(meta.get('alias') if isinstance(meta, dict) else None), isinstance(meta, dict) and meta.get('alias_neutro') is True)
