from dataclasses import asdict
from datetime import datetime, timezone
import os
from typing import Optional
from fastapi import APIRouter, BackgroundTasks, FastAPI, File, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from services.compartido.limite import LimiteSimple
from services.compartido.seguridad import aplicar_seguridad, ip_cliente
from services.compartido.sesion import UsuarioSesion
from .dominio import FOTO_MAX_BYTES, AuthError, DatosInvalidos, LimiteAlias


class RegistroEntrada(BaseModel):
    nombre: str = Field(max_length=120)
    correo: str = Field(max_length=254)
    clave: str = Field(max_length=100)


class EntradaCorreo(BaseModel):
    correo: str = Field(max_length=254)
    clave: str = Field(max_length=100)


class RecuperarEntrada(BaseModel):
    correo: str = Field(max_length=254)


class RecuperarConfirmarEntrada(BaseModel):
    correo: str = Field(max_length=254)
    codigo: str = Field(max_length=20)
    clave: str = Field(max_length=100)


class AliasEntrada(BaseModel):
    alias: Optional[str] = Field(default=None, max_length=120)   # vacío o null = volver a usar el nombre real


class CodigoEntrada(BaseModel):
    correo: str = Field(max_length=254)
    codigo: str = Field(max_length=20)

# La cookie de sesión se envía a toda la API para que Comunidad, Catálogo y
# Eventos puedan pedir a Identidad quién es el usuario. Sigue siendo HttpOnly.
RUTA_COOKIE = '/api'


def crear_router(acceso, origin, es_admin=lambda correo: False, google_activo=True, limite=None, limite_foto=None, limite_imagenes=None):
    router = APIRouter()
    secure = origin.startswith('https://')
    # Contra fuerza bruta: pocos intentos de clave por IP y minuto.
    limite = limite or LimiteSimple(maximo=int(os.getenv('AUTH_LIMITE_MINUTO', '10')), ventana=60)
    # Foto de perfil, por PERSONA (no por IP): cambiarla es poco frecuente; verla ocurre una vez por imagen del muro.
    limite_foto = limite_foto or LimiteSimple(maximo=10, ventana=60)
    limite_imagenes = limite_imagenes or LimiteSimple(maximo=600, ventana=60)
    limite_alias = LimiteSimple(maximo=10, ventana=60)

    def poner_sesion(response, session):
        response.set_cookie('ly_session', session, max_age=7 * 24 * 3600, httponly=True, secure=secure, samesite='lax', path=RUTA_COOKIE)

    def poner_flujo(response, flow, segundos):
        response.set_cookie('ly_flow', flow, max_age=segundos, httponly=True, secure=secure, samesite='lax', path='/api/v1/auth')

    def bloqueado(request):
        ip = ip_cliente(request)
        if not limite.permitir(ip):
            return JSONResponse({'detail': 'Demasiados intentos. Espera un minuto y vuelve a intentarlo.'}, status_code=429)
        if acceso is None:
            return JSONResponse({'detail': 'Las cuentas aún no están configuradas en este servidor.'}, status_code=503)
        return None

    def error(e):
        return JSONResponse({'detail': e.mensaje if isinstance(e, AuthError) else str(e)}, status_code=422 if isinstance(e, DatosInvalidos) else e.estado_http)

    @router.get('/api/v1/health')
    def health():
        return {'status': 'ok', 'google_configurado': acceso is not None and google_activo,
                'cuentas_configuradas': acceso is not None,
                'metodos': {'google': acceso is not None and google_activo, 'correo': acceso is not None},
                'etapa': 'plataforma-local'}

    @router.post('/api/v1/auth/registro')
    async def registro(request: Request, e: RegistroEntrada):
        r = bloqueado(request)
        if r:
            return r
        try:
            estado, valor = await acceso.registrar(e.correo, e.clave, e.nombre)
        except (AuthError, DatosInvalidos) as ex:
            return error(ex)
        if estado == 'sesion':
            response = JSONResponse({'estado': 'sesion'})
            poner_sesion(response, valor)
            return response
        response = JSONResponse({'estado': 'confirmar', 'detail': 'Te enviamos un código de verificación a tu correo. Escríbelo aquí para activar tu cuenta (revisa también spam).'})
        poner_flujo(response, valor, 24 * 3600)
        return response

    @router.post('/api/v1/auth/verificar')
    async def verificar(request: Request, e: CodigoEntrada):
        r = bloqueado(request)
        if r:
            return r
        try:
            session = await acceso.verificar_correo(e.correo, e.codigo)
        except (AuthError, DatosInvalidos) as ex:
            return error(ex)
        acceso.salir(request.cookies.get('ly_session'))
        response = JSONResponse({'estado': 'sesion'})
        poner_sesion(response, session)
        response.delete_cookie('ly_flow', path='/api/v1/auth')
        return response

    @router.post('/api/v1/auth/reenviar')
    async def reenviar(request: Request, e: RecuperarEntrada):
        r = bloqueado(request)
        if r:
            return r
        try:
            await acceso.reenviar_codigo(e.correo)
        except DatosInvalidos as ex:
            return error(ex)
        except AuthError as ex:
            # Límites de envío sí se informan; si la cuenta existe o no, no.
            if ex.mensaje != AuthError().mensaje:
                return error(ex)
        return {'detail': 'Si el correo está pendiente de confirmar, te llegará un código nuevo.'}

    @router.post('/api/v1/auth/entrar')
    async def entrar(request: Request, e: EntradaCorreo):
        r = bloqueado(request)
        if r:
            return r
        try:
            session = await acceso.entrar(e.correo, e.clave)
        except (AuthError, DatosInvalidos) as ex:
            return error(ex)
        acceso.salir(request.cookies.get('ly_session'))
        response = JSONResponse({'estado': 'sesion'})
        poner_sesion(response, session)
        return response

    @router.post('/api/v1/auth/recuperar')
    async def recuperar(request: Request, e: RecuperarEntrada, segundo_plano: BackgroundTasks):
        r = bloqueado(request)
        if r:
            return r
        try:
            enviar = acceso.reservar_recuperacion(e.correo)
        except DatosInvalidos as ex:
            return error(ex)
        # Siempre la misma respuesta al instante: ni la existencia de la cuenta, ni el enfriamiento, ni los
        # límites de envío de Supabase se pueden deducir de ella. El envío ocurre después de responder.
        if enviar:
            segundo_plano.add_task(acceso.enviar_recuperacion, e.correo.strip().lower())
        return {'detail': 'Si el correo tiene una cuenta, te llegará un código de 6 dígitos. Revisa también Spam.'}

    @router.post('/api/v1/auth/recuperar/confirmar')
    async def recuperar_confirmar(request: Request, e: RecuperarConfirmarEntrada):
        r = bloqueado(request)
        if r:
            return r
        try:
            session = await acceso.confirmar_recuperacion(e.correo, e.codigo, e.clave)
        except (AuthError, DatosInvalidos) as ex:
            return error(ex)
        acceso.salir(request.cookies.get('ly_session'))
        response = JSONResponse({'estado': 'sesion'})
        poner_sesion(response, session)
        return response

    @router.post('/api/v1/auth/google')
    def google():
        if acceso is None or not google_activo:
            return RedirectResponse('/?estado=configuracion', status_code=303)
        try:
            flow, url = acceso.iniciar()
        except AuthError:
            return RedirectResponse('/?estado=error', status_code=303)
        response = RedirectResponse(url, status_code=303)
        response.set_cookie('ly_flow', flow, max_age=600, httponly=True, secure=secure, samesite='lax', path='/api/v1/auth')
        return response

    @router.get('/api/v1/auth/callback')
    async def callback(request: Request):
        response = RedirectResponse('/?estado=error', status_code=303)
        if acceso is not None:
            try:
                session = await acceso.completar(request.cookies.get('ly_flow'), request.query_params.get('code'))
                acceso.salir(request.cookies.get('ly_session'))
                response = RedirectResponse('/?estado=bienvenido', status_code=303)
                poner_sesion(response, session)
            except AuthError as ex:
                if 'suspendida' in ex.mensaje:
                    response = RedirectResponse('/?estado=suspendida', status_code=303)
        response.delete_cookie('ly_flow', path='/api/v1/auth')
        return response

    @router.get('/api/v1/auth/me')
    async def me(request: Request):
        try:
            if acceso is None:
                raise AuthError()
            usuario = await acceso.actual(request.cookies.get('ly_session'))
            return {**asdict(usuario), 'admin': es_admin(usuario.correo)}
        except AuthError:
            return JSONResponse({'detail': 'Inicia sesión para continuar.'}, status_code=401)

    @router.put('/api/v1/auth/me/alias')
    async def cambiar_alias(request: Request, e: AliasEntrada):
        usuario, r = await usuario_o_401(request, limite_alias)
        if r:
            return r
        try:
            nuevo = await acceso.cambiar_alias(usuario, e.alias)
        except LimiteAlias as ex:
            cuerpo = {'detail': ex.mensaje}
            if ex.disponible:
                cuerpo['disponible_desde'] = datetime.fromtimestamp(ex.disponible, timezone.utc).isoformat()
            return JSONResponse(cuerpo, status_code=429)
        except (AuthError, DatosInvalidos) as ex:
            return error(ex)
        return {**asdict(nuevo), 'admin': es_admin(nuevo.correo)}

    async def usuario_o_401(request, topes=None, reciente=False):
        try:
            if acceso is None:
                raise AuthError()
            sesion = request.cookies.get('ly_session')
            usuario = await (acceso.actual_reciente(sesion) if reciente else acceso.actual(sesion))
        except AuthError:
            return None, JSONResponse({'detail': 'Inicia sesión para continuar.'}, status_code=401)
        if topes is not None and not topes.permitir(usuario.id):
            return None, JSONResponse({'detail': 'Demasiadas solicitudes. Espera un minuto.'}, status_code=429)
        return usuario, None

    @router.put('/api/v1/perfil/foto')
    async def subir_foto_perfil(request: Request, foto: UploadFile = File(...)):
        usuario, r = await usuario_o_401(request, limite_foto)
        if r:
            return r
        try:
            url = await acceso.subir_foto(usuario, await foto.read(FOTO_MAX_BYTES + 1))
        except DatosInvalidos as ex:
            return JSONResponse({'detail': str(ex)}, status_code=413 if 'supera' in str(ex) else 422)
        except AuthError as ex:
            return error(ex)
        return {'avatar': url}

    @router.delete('/api/v1/perfil/foto')
    async def quitar_foto_perfil(request: Request):
        usuario, r = await usuario_o_401(request, limite_foto)
        if r:
            return r
        try:
            await acceso.quitar_foto(usuario)
        except AuthError as ex:
            return error(ex)
        return Response(status_code=204)

    @router.get('/api/v1/perfil/{usuario_id}/foto')
    async def ver_foto_perfil(usuario_id: str, request: Request):
        # `v` (la clave vigente) no se lee: solo rompe la caché del navegador. Siempre se sirve la foto actual.
        _, r = await usuario_o_401(request, limite_imagenes, reciente=True)
        if r:
            return r
        encontrada = await acceso.foto_vigente(usuario_id)
        if encontrada is None:
            return JSONResponse({'detail': 'Foto no disponible.'}, status_code=404)
        # Privada (solo con sesión) y de corta vida, para que una foto cambiada se vea pronto aunque la URL tenga otro `v`.
        return Response(encontrada[0], media_type=encontrada[1], headers={'Cache-Control': 'private, max-age=300', 'Vary': 'Cookie'})

    @router.post('/api/v1/auth/logout')
    def logout(request: Request):
        if acceso is not None:
            acceso.salir(request.cookies.get('ly_session'))
        response = RedirectResponse('/', status_code=303)
        response.delete_cookie('ly_session', path=RUTA_COOKIE)
        return response

    return router


def verificador_local(acceso, es_admin=lambda correo: False):
    """Adaptador en proceso del puerto VerificadorSesion (composición de desarrollo)."""
    async def verificar(request: Request) -> Optional[UsuarioSesion]:
        if acceso is None:
            return None
        try:
            u = await acceso.actual(request.cookies.get('ly_session'))
        except AuthError:
            return None
        return UsuarioSesion(u.id, u.nombre, u.avatar, es_admin(u.correo))
    return verificar


def crear_api(acceso, origin, web):
    """Identidad desplegada sola (con la web estática para desarrollo)."""
    app = FastAPI(title='LlegueYa · Identidad', docs_url=None, redoc_url=None, openapi_url=None)
    aplicar_seguridad(app, origin)
    app.include_router(crear_router(acceso, origin))
    if web is not None:
        app.mount('/', StaticFiles(directory=web, html=True), name='web-local')
    return app
