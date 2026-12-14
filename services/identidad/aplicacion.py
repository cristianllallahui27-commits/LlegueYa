import asyncio
import base64
import dataclasses
import hashlib
import logging
import secrets
import time
from typing import Protocol
from datetime import datetime, timezone
from .dominio import (ALIAS_ESPERA, ALIAS_HISTORIAL_MAX, FOTO_MAX_BYTES, MIME_FOTO, NOMBRE_FOTO, UUID, DatosInvalidos, LimiteAlias, normalizar_alias,
                      NOMBRE_NEUTRO, nombre_publico_de, validar_alias, url_foto, clave_de_avatar, detectar_formato_foto,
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
        self.aliases = {}       # usuario_id -> seudónimo: respaldo en memoria si el proveedor no lo guarda (cuentas simuladas)
        self.historiales = {}   # usuario_id -> cambios de seudónimo (mismo respaldo)
        self.neutros = set()    # usuarios a quienes administración retiró el seudónimo (mismo respaldo)
        self.alias_en_curso = set()   # un solo cambio de seudónimo a la vez por persona
        self.es_admin = lambda correo: False   # puerto: ¿este correo VERIFICADO es de administración? (lo fija la composición con ADMIN_CORREOS)
        self.al_cambiar_nombre = None   # puerto opcional: callable(usuario_id, nombre_publico) que actualiza las copias del nombre (Comunidad)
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
        correo, clave = validar_correo(correo), validar_clave(clave)
        # Un nombre reservado solo se admite si el correo es de administración: esa cuenta no puede abrirse sin confirmar ese correo.
        nombre = validar_nombre(nombre, reservado_ok=bool(self.es_admin(correo)))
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
        return self._con_perfil(usuario)

    def _con_perfil(self, usuario):
        """Foto vigente y nombre público: `nombre` pasa a ser el seudónimo (si existe) y el nombre real queda en `nombre_real`."""
        clave = self.fotos.get(usuario.id)
        real = usuario.nombre_real or usuario.nombre
        alias = usuario.alias or self.aliases.get(usuario.id)
        neutro = not alias and (usuario.neutro or usuario.id in self.neutros)
        return dataclasses.replace(usuario, nombre=alias or (NOMBRE_NEUTRO if neutro else nombre_publico_de(real, bool(self.es_admin(usuario.correo)))), alias=alias,
                                   neutro=neutro, nombre_real=real, **({'avatar': url_foto(usuario.id, clave)} if clave else {}))

    def publico(self, usuario):
        """Usuario tal como lo ven los demás (nombre público resuelto) más sus datos propios; para la capa HTTP y el panel admin."""
        return self._con_perfil(usuario)

    # --- seudónimo (nombre público) ------------------------------------------
    @property
    def _alias_en_proveedor(self):
        return getattr(self.proveedor, 'fotos_persistentes', False)

    async def _historial(self, usuario_id):
        if self._alias_en_proveedor:
            return list((await self.proveedor.ficha_admin(usuario_id))['historial'])
        return list(self.historiales.get(usuario_id, []))

    async def _guardar_alias(self, usuario_id, alias, historial, neutro=False):
        historial = historial[-ALIAS_HISTORIAL_MAX:]
        if self._alias_en_proveedor:
            await self.proveedor.fijar_alias(usuario_id, alias, historial, neutro)
        self.historiales[usuario_id] = historial
        if alias and not self._alias_en_proveedor:
            self.aliases[usuario_id] = alias
        else:
            self.aliases.pop(usuario_id, None)
        (self.neutros.add if neutro else self.neutros.discard)(usuario_id)
        conocido = self.conocidos.get(usuario_id)
        if conocido is not None:   # el panel admin y la próxima lectura ven el cambio sin esperar a otro inicio de sesión
            self.conocidos[usuario_id] = dataclasses.replace(conocido, alias=alias, neutro=neutro)

    async def _avisar_nombre(self, usuario_id, nombre):
        """Actualiza las copias del nombre público (p. ej. el autor en Comunidad). Mejor esfuerzo: al publicar de nuevo se corrige solo."""
        if self.al_cambiar_nombre is None:
            return
        try:
            await asyncio.to_thread(self.al_cambiar_nombre, usuario_id, nombre)
        except Exception as ex:  # noqa: BLE001
            log.warning('seudónimo: no se pudo actualizar el nombre público en las copias (%s)', type(ex).__name__)

    async def cambiar_alias(self, usuario, alias):
        """Fija, cambia o quita (`alias` vacío o None) el seudónimo de quien tiene la sesión. Devuelve el Usuario ya actualizado.

        Poner o cambiar: 3 a 30 caracteres permitidos, sin imitar a la plataforma y como máximo una vez cada 7 días.
        Quitarlo (volver al nombre real) no tiene espera ni la reinicia.
        """
        quitar = alias is None or (isinstance(alias, str) and not alias.strip())
        nuevo = None if quitar else validar_alias(alias)
        if nuevo == usuario.alias and not (quitar and usuario.neutro):
            return usuario
        if usuario.id in self.alias_en_curso:
            raise LimiteAlias('Estamos guardando tu seudónimo. Espera un momento.')
        self.alias_en_curso.add(usuario.id)
        try:
            historial = await self._historial(usuario.id)
            ahora = int(self.reloj())
            if nuevo is not None:
                for h in historial:
                    if h.get('por') == 'administracion' and h.get('retirado') and normalizar_alias(h['retirado']) == normalizar_alias(nuevo):
                        raise DatosInvalidos('Administración retiró ese seudónimo. Elige otro.')
                # Tras un retiro de administración la persona puede elegir otro enseguida: cuentan solo los cambios posteriores.
                desde = max((i + 1 for i, h in enumerate(historial) if h.get('por') == 'administracion'), default=0)
                ultimo = max((h['ts'] for h in historial[desde:] if h.get('por') == 'usuario' and h.get('alias')), default=0)
                if ultimo and ahora < ultimo + ALIAS_ESPERA:
                    hasta = ultimo + ALIAS_ESPERA
                    fecha = datetime.fromtimestamp(hasta, timezone.utc).strftime('%d/%m/%Y')
                    raise LimiteAlias(f'Solo puedes cambiar tu seudónimo una vez cada 7 días. Podrás hacerlo de nuevo el {fecha}.', hasta)
            historial.append({'alias': nuevo, 'ts': ahora, 'por': 'usuario'})
            await self._guardar_alias(usuario.id, nuevo, historial)
        finally:
            self.alias_en_curso.discard(usuario.id)
        publico = nuevo or nombre_publico_de(usuario.nombre_real or usuario.nombre, bool(self.es_admin(usuario.correo)))
        await self._avisar_nombre(usuario.id, publico)
        self.recientes = {k: v for k, v in self.recientes.items() if v[0].id != usuario.id}
        return dataclasses.replace(usuario, nombre=publico, alias=nuevo, neutro=False)

    async def quitar_alias_admin(self, usuario_id):
        """Administración retira el seudónimo de una cuenta. Devuelve (alias retirado, nombre público ahora) o None si no tenía.

        No se publica el nombre real: se muestra «Viajero» hasta que la persona elija otro seudónimo o pida usar su nombre real.
        """
        if usuario_id in self.alias_en_curso:
            raise LimiteAlias('La persona está cambiando su seudónimo en este momento. Inténtalo de nuevo.')
        self.alias_en_curso.add(usuario_id)
        try:
            ficha = await self.identidad_admin(usuario_id)
            if ficha is None or not ficha['alias']:
                return None
            historial = await self._historial(usuario_id)
            historial.append({'alias': None, 'ts': int(self.reloj()), 'por': 'administracion', 'retirado': ficha['alias']})
            await self._guardar_alias(usuario_id, None, historial, neutro=True)
        finally:
            self.alias_en_curso.discard(usuario_id)
        await self._avisar_nombre(usuario_id, NOMBRE_NEUTRO)
        self.recientes = {k: v for k, v in self.recientes.items() if v[0].id != usuario_id}
        return ficha['alias'], NOMBRE_NEUTRO

    async def identidad_admin(self, usuario_id):
        """Quién está detrás de un perfil: nombre real, correo, seudónimo e historial. Solo para administración (lo exige la capa HTTP)."""
        if not UUID.match(usuario_id or ''):
            return None
        conocido = self.conocidos.get(usuario_id)
        datos = None
        if self._alias_en_proveedor:
            try:
                datos = await self.proveedor.ficha_admin(usuario_id)
            except AuthError:
                datos = None
        if datos is None and conocido is None:
            return None
        base = datos or {'nombre_real': conocido.nombre_real or conocido.nombre, 'correo': conocido.correo, 'alias': conocido.alias,
                         'neutro': conocido.neutro, 'historial': self.historiales.get(usuario_id, []), 'metodo': None, 'creado': None, 'ultimo_acceso': None}
        alias = base['alias'] or self.aliases.get(usuario_id)
        historial = [{'alias': h.get('alias'), 'retirado': h.get('retirado'), 'por': h.get('por'),
                      'fecha': datetime.fromtimestamp(h['ts'], timezone.utc).isoformat()} for h in base['historial']]
        neutro = not alias and (base.get('neutro') or usuario_id in self.neutros)
        return {'id': usuario_id, 'nombre_real': base['nombre_real'], 'correo': base['correo'], 'alias': alias,
                'nombre_publico': alias or (NOMBRE_NEUTRO if neutro else nombre_publico_de(base['nombre_real'], bool(self.es_admin(base['correo'])))), 'metodo': base['metodo'], 'creado_en': base['creado'],
                'ultimo_acceso': base['ultimo_acceso'], 'suspendida': usuario_id in self.suspendidos,
                'motivo_suspension': self.suspendidos.get(usuario_id, ''), 'historial': historial}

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
