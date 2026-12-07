import asyncio
import base64
import dataclasses
import hashlib
import logging
import secrets
import time
from typing import Protocol
from .dominio import (FOTO_MAX_BYTES, MIME_FOTO, NOMBRE_FOTO, UUID, DatosInvalidos, url_foto, clave_de_avatar, detectar_formato_foto,
                      CLAVE_INCORRECTA, CODIGO_BLOQUEADO, CODIGO_INVALIDO, CODIGO_USADO_MISMA_CLAVE, CUENTA_BLOQUEADA, CUENTA_SUSPENDIDA,
                      MENSAJE_GENERICO, AuthError, Credencial, Usuario, validar_clave, validar_codigo, validar_correo, validar_nombre)

log = logging.getLogger('llegueya.identidad')


class ProveedorIdentidad(Protocol):
    def autorizar(self, challenge: str) -> str: ...
    async def intercambiar(self, code: str, verifier: str) -> Credencial: ...
    async def usuario(self, token: str) -> Usuario: ...
    # Correo y clave (Supabase Auth). Devuelven Credencial o None si falta confirmar el correo.
    async def registrar(self, correo: str, clave: str, nombre: str, challenge: str): ...
    async def entrar_con_clave(self, correo: str, clave: str) -> Credencial: ...
    async def recuperar(self, correo: str) -> None: ...
    async def verificar_recuperacion(self, correo: str, codigo: str) -> Credencial: ...
    async def verificar_codigo(self, correo: str, codigo: str) -> Credencial: ...
    async def reenviar_codigo(self, correo: str) -> None: ...
    async def cambiar_clave(self, token: str, clave: str) -> None: ...
    async def cerrar_sesion(self, token: str) -> None: ...
    async def refrescar(self, refresco: str) -> Credencial: ...


def par_pkce():
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    return verifier, challenge


DURACION_SESION = 7 * 24 * 3600   # con refresh token la sesión dura una semana; sin él, lo que dure el token (máx. 1 h)


class AlmacenFotosMemoria:
    """Almacén de fotos de perfil por defecto (pruebas y cuentas simuladas); en la composición real se inyecta disco o Supabase Storage."""
    def __init__(self):
        self._datos = {}

    def guardar(self, clave, datos, mime=None):
        self._datos[clave] = (bytes(datos), mime)

    def leer(self, clave):
        return self._datos.get(clave)

    def eliminar(self, clave):
        self._datos.pop(clave, None)


class Acceso:
    """Casos de uso. Almacenamiento efímero para un único proceso local."""
    def __init__(self, proveedor: ProveedorIdentidad, reloj=time.time, almacen=None):
        self.proveedor = proveedor
        self.reloj = reloj
        self.almacen = almacen if almacen is not None else AlmacenFotosMemoria()   # fotos de perfil
        self.recientes = {}     # sesión -> (Usuario, vence): validación de sesión reutilizable para servir imágenes
        self.generacion_fotos = 0   # sube con cada cambio de foto: una lectura iniciada antes no puede cachear lo viejo
        self.cache_fotos = {}   # usuario_id -> (clave | None, vence): foto vigente de otras personas leída del proveedor
        self.fotos = {}         # usuario_id -> clave: respaldo en memoria si el proveedor no guarda la foto (cuentas simuladas)
        self.flujos = {}
        self.sesiones = {}
        self.suspendidos = {}   # usuario_id -> motivo (decisión administrativa)
        self.conocidos = {}     # usuario_id -> Usuario (cuentas que ya entraron; para el panel admin)
        self.fallos_codigo = {}  # correo -> (fallos, hasta) de códigos de verificación
        self.fallos_clave = {}   # correo -> (fallos, hasta): bloqueo por cuenta contra adivinar claves
        self.recuperaciones = {}  # correo -> hasta: enfriamiento silencioso entre envíos de códigos de recuperación

    def limpiar(self):
        now = self.reloj()
        self.flujos = {k: v for k, v in self.flujos.items() if v[1] > now}
        self.sesiones = {k: v for k, v in self.sesiones.items() if v[1] > now}
        self.recuperaciones = {k: v for k, v in self.recuperaciones.items() if v > now}

    def _nuevo_flujo(self, vigencia=600):
        self.limpiar()
        if len(self.flujos) >= 1000:
            raise AuthError()
        verifier, challenge = par_pkce()
        flow = secrets.token_urlsafe(32)
        self.flujos[flow] = (verifier, self.reloj() + vigencia)
        return flow, challenge

    def iniciar(self):
        flow, challenge = self._nuevo_flujo()
        return flow, self.proveedor.autorizar(challenge)

    async def completar(self, flow, code):
        self.limpiar()
        item = self.flujos.pop(flow, None)
        if not item or not code or len(code) > 2048:
            raise AuthError()
        credencial = await self.proveedor.intercambiar(code, item[0])
        return await self._abrir(credencial)

    async def _abrir(self, credencial):
        usuario = await self.proveedor.usuario(credencial.token)
        self.conocidos[usuario.id] = usuario
        if usuario.id in self.suspendidos:
            raise AuthError(CUENTA_SUSPENDIDA)
        if credencial.segundos <= 0 or len(self.sesiones) >= 1000:
            raise AuthError()
        session = secrets.token_urlsafe(32)
        self._guardar(session, credencial)
        return session

    def _guardar(self, session, credencial, expira=None):
        """sesiones[id] = (token, fin de la sesión, refresh token, vencimiento del token)."""
        ahora = self.reloj()
        if expira is None:
            expira = ahora + (DURACION_SESION if credencial.refresco else min(credencial.segundos, 3600))
        self.sesiones[session] = (credencial.token, expira, credencial.refresco, ahora + max(credencial.segundos - 60, 30))

    async def _renovar(self, session, item):
        """Pide un token nuevo con el refresh token. Devuelve el token o None si no se pudo."""
        refrescar = getattr(self.proveedor, 'refrescar', None)
        if len(item) < 3 or not item[2] or refrescar is None:
            return None
        try:
            credencial = await refrescar(item[2])
        except AuthError:
            return None
        if not credencial.refresco:
            credencial = type(credencial)(credencial.token, credencial.segundos, item[2])
        self._guardar(session, credencial, expira=item[1])
        return credencial.token

    # --- correo y clave ----------------------------------------------------
    async def registrar(self, correo, clave, nombre):
        """Crea la cuenta. Devuelve ('sesion', id) o ('confirmar', flujo) si Supabase pide confirmar el correo."""
        correo, clave, nombre = validar_correo(correo), validar_clave(clave), validar_nombre(nombre)
        flow, challenge = self._nuevo_flujo(vigencia=24 * 3600)
        credencial = await self.proveedor.registrar(correo, clave, nombre, challenge)
        if credencial is None:
            return 'confirmar', flow
        self.flujos.pop(flow, None)
        return 'sesion', await self._abrir(credencial)

    def _reservar(self, tabla, llave, maximo, bloqueo, bloqueado):
        """Reserva un intento ANTES de esperar a Supabase (así peticiones simultáneas no se cuelan por encima del límite)."""
        ahora = self.reloj()
        fallos, hasta = tabla.get(llave, (0, 0))
        if hasta <= ahora:
            fallos = 0
        if fallos >= maximo:
            raise AuthError(bloqueado)
        previo = tabla.get(llave)
        reservado = (fallos + 1, ahora + bloqueo)
        tabla[llave] = reservado
        return previo, reservado

    def _descontar(self, tabla, llave, reserva):
        """Devuelve el intento reservado (el error no fue culpa de quien escribió el código/clave).

        Si nadie tocó el contador entretanto, restaura exactamente el estado anterior (sin alargar la ventana de bloqueo);
        si hubo intentos simultáneos, solo resta uno y conserva la ventana.
        """
        previo, reservado = reserva
        actual = tabla.get(llave)
        if actual == reservado:
            if previo is None or previo[1] <= self.reloj():
                tabla.pop(llave, None)
            else:
                tabla[llave] = previo
        elif actual is not None:
            fallos, hasta = actual
            if fallos <= 1:
                tabla.pop(llave, None)
            else:
                tabla[llave] = (fallos - 1, hasta)

    async def _con_intentos(self, tabla, llave, llamada, cuenta):
        """Ejecuta `llamada` con un intento reservado. Solo los errores para los que `cuenta(mensaje)` es verdadero
        gastan el intento; límites de Supabase, caídas de red y errores 5xx lo devuelven."""
        reserva = self._reservar(tabla, llave, 5, 600, CODIGO_BLOQUEADO)
        try:
            resultado = await llamada()
        except AuthError as ex:
            if not cuenta(ex.mensaje):
                self._descontar(tabla, llave, reserva)
            raise
        except BaseException:
            self._descontar(tabla, llave, reserva)
            raise
        tabla.pop(llave, None)
        return resultado

    async def verificar_correo(self, correo, codigo):
        """Activa la cuenta con el código que llegó al correo y abre la sesión.

        Supabase ya limita los intentos; además cortamos a los 5 códigos inválidos por correo durante 10 minutos.
        """
        correo, codigo = validar_correo(correo), validar_codigo(codigo)
        credencial = await self._con_intentos(self.fallos_codigo, correo, lambda: self.proveedor.verificar_codigo(correo, codigo),
                                              lambda m: m == CODIGO_INVALIDO)
        return await self._abrir(credencial)

    async def reenviar_codigo(self, correo):
        await self.proveedor.reenviar_codigo(validar_correo(correo))

    INTENTOS_CLAVE = 5
    BLOQUEO_CLAVE = 15 * 60

    async def entrar(self, correo, clave):
        """Correo y clave. Tras 5 claves incorrectas la cuenta se bloquea 15 minutos (aunque cambie la IP)."""
        correo = validar_correo(correo)
        if not isinstance(clave, str) or not clave or len(clave) > 72:
            ahora = self.reloj()
            fallos, hasta = self.fallos_clave.get(correo, (0, 0))
            if hasta > ahora and fallos >= self.INTENTOS_CLAVE:
                raise AuthError(CUENTA_BLOQUEADA)
            raise AuthError(CLAVE_INCORRECTA)
        reserva = self._reservar(self.fallos_clave, correo, self.INTENTOS_CLAVE, self.BLOQUEO_CLAVE, CUENTA_BLOQUEADA)
        try:
            credencial = await self.proveedor.entrar_con_clave(correo, clave)
        except AuthError as ex:
            if ex.mensaje != CLAVE_INCORRECTA:
                self._descontar(self.fallos_clave, correo, reserva)
            elif self.fallos_clave.get(correo, (0, 0))[0] >= self.INTENTOS_CLAVE:
                raise AuthError(CUENTA_BLOQUEADA) from ex
            raise
        except BaseException:
            self._descontar(self.fallos_clave, correo, reserva)
            raise
        self.fallos_clave.pop(correo, None)
        return await self._abrir(credencial)

    ESPERA_RECUPERACION = 65   # 5 s más que el límite de 60 s entre correos de Supabase, para no chocar con él

    def reservar_recuperacion(self, correo):
        """Valida el correo y decide si hay que enviar el código. Devuelve False durante el enfriamiento de 60 s por correo.

        La respuesta HTTP es idéntica en ambos casos y no depende de que la cuenta exista.
        """
        correo = validar_correo(correo)
        self.limpiar()
        ahora = self.reloj()
        if self.recuperaciones.get(correo, 0) > ahora or len(self.recuperaciones) >= 5000:
            return False
        self.recuperaciones[correo] = ahora + self.ESPERA_RECUPERACION
        return True

    async def enviar_recuperacion(self, correo):
        """Pide a Supabase el correo con el código. Corre en segundo plano: nunca lanza ni cambia la respuesta al usuario."""
        try:
            await self.proveedor.recuperar(correo)
        except AuthError as ex:
            log.warning('recuperación: no se pudo enviar el código (%s)', ex.mensaje)
        except Exception as ex:  # noqa: BLE001 - el envío es de mejor esfuerzo
            log.warning('recuperación: error inesperado al enviar el código (%s)', type(ex).__name__)

    async def confirmar_recuperacion(self, correo, codigo, clave):
        """Cambia la clave con el código recibido y abre la sesión. Devuelve el id de sesión.

        Valida todo antes de tocar a Supabase (así un error de formato no gasta el código). Los códigos inválidos
        se cuentan por correo en un contador propio de recuperación (no el del registro, para que nadie pueda
        bloquear el registro ajeno ni al revés): 5 fallos bloquean 10 minutos. Los límites de Supabase y las
        caídas no cuentan.
        """
        correo, codigo, clave = validar_correo(correo), validar_codigo(codigo), validar_clave(clave)
        credencial = await self._con_intentos(self.fallos_codigo, ('recuperar', correo),
                                              lambda: self.proveedor.verificar_recuperacion(correo, codigo), lambda m: m == CODIGO_INVALIDO)
        try:
            await self.proveedor.cambiar_clave(credencial.token, clave)
        except AuthError as ex:
            # El código ya se consumió: se revoca la sesión de recuperación y se pide uno nuevo. No cuenta como fallo.
            try:
                await self.proveedor.cerrar_sesion(credencial.token)
            except Exception:  # noqa: BLE001
                pass
            if 'distinta de la anterior' in ex.mensaje:
                raise AuthError(CODIGO_USADO_MISMA_CLAVE) from ex
            motivo = '' if ex.mensaje == MENSAJE_GENERICO else ex.mensaje + ' '
            raise AuthError(f'El código ya se usó. {motivo}Pide uno nuevo e inténtalo otra vez.') from ex
        return await self._abrir(credencial)

    async def actual(self, session):
        self.limpiar()
        item = self.sesiones.get(session)
        if not item:
            raise AuthError()
        token = item[0]
        if len(item) > 3 and self.reloj() >= item[3]:
            token = await self._renovar(session, item) or token   # el token de Supabase vence cada hora
        try:
            usuario = await self.proveedor.usuario(token)
        except AuthError:
            nuevo = await self._renovar(session, self.sesiones.get(session, item))
            if nuevo is None:
                self.salir(session)
                raise
            usuario = await self.proveedor.usuario(nuevo)
        if usuario.id in self.suspendidos:
            self.salir(session)
            raise AuthError()
        return self._con_foto(usuario)

    def _con_foto(self, usuario):
        clave = self.fotos.get(usuario.id)
        return dataclasses.replace(usuario, avatar=url_foto(usuario.id, clave)) if clave else usuario

    # --- foto de perfil ------------------------------------------------------
    @property
    def _foto_en_proveedor(self):
        return getattr(self.proveedor, 'fotos_persistentes', False)

    TTL_FOTOS = 300         # foto vigente en caché
    TTL_SIN_FOTO = 60       # «no tiene foto»: se recuerda poco, para no repetir consultas admin por cada imagen del muro
    TTL_SESION_IMAGEN = 60  # sesión ya validada: cada imagen del muro no consulta a Supabase
    MAX_CACHE_FOTOS = 2000

    def _invalidar_foto(self, usuario_id):
        self.generacion_fotos += 1
        self.cache_fotos.pop(usuario_id, None)

    async def _fijar_foto(self, usuario_id, clave):
        self._invalidar_foto(usuario_id)
        try:
            if self._foto_en_proveedor:
                await self.proveedor.fijar_foto(usuario_id, clave)
            elif clave:
                self.fotos[usuario_id] = clave
            else:
                self.fotos.pop(usuario_id, None)
        finally:
            self._invalidar_foto(usuario_id)   # otra vez: una lectura concurrente pudo cachear la clave vieja durante el await

    async def _borrar_foto(self, clave):
        """Mejor esfuerzo: un archivo huérfano no debe romper el cambio de foto."""
        try:
            await asyncio.to_thread(self.almacen.eliminar, clave)
        except Exception as ex:  # noqa: BLE001
            log.warning('foto de perfil: no se pudo borrar el archivo anterior (%s)', type(ex).__name__)

    async def subir_foto(self, usuario, datos: bytes) -> str:
        """Guarda la foto nueva, la deja como avatar de la cuenta y borra la anterior. Devuelve la URL."""
        if len(datos) > FOTO_MAX_BYTES:
            raise DatosInvalidos('La foto supera los 2 MB.')
        formato = detectar_formato_foto(datos)
        if formato is None:
            raise DatosInvalidos('Solo se aceptan fotos JPG, PNG o WebP.')
        clave = f'{secrets.token_hex(16)}.{formato[0]}'
        await asyncio.to_thread(self.almacen.guardar, clave, datos, formato[1])
        try:
            await self._fijar_foto(usuario.id, clave)
        except BaseException:
            await self._borrar_foto(clave)
            raise
        anterior = clave_de_avatar(usuario.avatar)
        if anterior:
            await self._borrar_foto(anterior)
        return url_foto(usuario.id, clave)

    async def quitar_foto(self, usuario) -> None:
        """Quita la foto subida (si hay); vuelve la de Google o las iniciales."""
        anterior = clave_de_avatar(usuario.avatar)
        if anterior is None:
            return
        await self._fijar_foto(usuario.id, None)
        await self._borrar_foto(anterior)

    async def foto_vigente(self, usuario_id):
        """(bytes, mime) de la foto ACTUAL de una persona, o None. Por eso las publicaciones viejas siempre muestran la foto vigente."""
        if not UUID.match(usuario_id or ''):
            return None
        if not self._foto_en_proveedor:
            return await self.leer_foto(self.fotos.get(usuario_id))
        ahora = self.reloj()
        vigente = self.cache_fotos.get(usuario_id)
        if vigente is None or vigente[1] <= ahora:
            generacion = self.generacion_fotos
            try:
                clave = await self.proveedor.foto_de(usuario_id)
            except AuthError:
                return None   # sin poder confirmarla no se sirve nada, y no se guarda en caché
            vigente = (clave, ahora + (self.TTL_FOTOS if clave else self.TTL_SIN_FOTO))
            if generacion == self.generacion_fotos:   # si la foto cambió mientras se leía, se sirve pero no se guarda
                if len(self.cache_fotos) >= self.MAX_CACHE_FOTOS:
                    self.cache_fotos = {k: v for k, v in self.cache_fotos.items() if v[1] > ahora}
                    if len(self.cache_fotos) >= self.MAX_CACHE_FOTOS:
                        self.cache_fotos.clear()
                self.cache_fotos[usuario_id] = vigente
        return await self.leer_foto(vigente[0])

    async def leer_foto(self, clave):
        """(bytes, mime) o None si la clave no es válida o no existe."""
        if not NOMBRE_FOTO.match(clave or ''):
            return None
        encontrada = await asyncio.to_thread(self.almacen.leer, clave)
        return None if encontrada is None else (encontrada[0], MIME_FOTO[clave.rsplit('.', 1)[1]])

    def suspender(self, usuario_id: str, motivo: str = '') -> None:
        """Bloquea nuevos ingresos; las sesiones abiertas caen en su siguiente consulta."""
        self.suspendidos[usuario_id] = motivo[:300]

    def reactivar(self, usuario_id: str) -> None:
        self.suspendidos.pop(usuario_id, None)

    async def actual_reciente(self, session):
        """Como `actual`, pero reutiliza una validación de hace menos de un minuto (para servir imágenes sin consultar al proveedor cada vez)."""
        self.limpiar()
        if session not in self.sesiones:
            self.recientes.pop(session, None)
            raise AuthError()
        guardado = self.recientes.get(session)
        if guardado and guardado[1] > self.reloj():
            if guardado[0].id in self.suspendidos:
                self.salir(session)
                raise AuthError()
            return guardado[0]
        usuario = await self.actual(session)
        if len(self.recientes) >= 2000:
            self.recientes.clear()
        self.recientes[session] = (usuario, self.reloj() + self.TTL_SESION_IMAGEN)
        return usuario

    def salir(self, session):
        self.sesiones.pop(session, None)
        self.recientes.pop(session, None)
