from datetime import datetime, timedelta, timezone as dt_timezone
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import logout
from django.http import JsonResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .models import Sesion
from .navegacion import cuenta_habilitada

CLAVE_SESION = 'ss_sesion_id'
MENSAJE_CADUCADA = 'Tu sesión venció por inactividad. Inicia sesión nuevamente para continuar.'


def duracion_inactividad():
    return timedelta(seconds=settings.SS_SESSION_IDLE_SECONDS)


def crear_sesion(usuario, identificador=None):
    return Sesion.objects.create(
        usuario=usuario, token_jti=identificador or uuid4().hex,
        fecha_expiracion=timezone.now() + duracion_inactividad(),
    )


def sesion_vigente(identificador, usuario_id):
    return Sesion.objects.filter(
        token_jti=identificador, usuario_id=usuario_id, activa=True,
        fecha_expiracion__gt=timezone.now(),
    ).first()


def revocar_sesion(identificador):
    if identificador:
        Sesion.objects.filter(token_jti=identificador, activa=True).update(activa=False)


def cerrar_sesion_web(request):
    revocar_sesion(request.session.get(CLAVE_SESION))
    logout(request)


def datos_sesion(sesion):
    return {
        'id': sesion.token_jti,
        'ahora': timezone.now().timestamp(),
        'expira': sesion.fecha_expiracion.timestamp(),
        'aviso_segundos': settings.SS_SESSION_WARNING_SECONDS,
    }


def token_tiene_sesion_vigente(token):
    identificador = token.get('sesion_id')
    if identificador:
        return sesion_vigente(identificador, token.get('user_id')) is not None
    # Los tokens anteriores al cambio solo conservan su ventana inicial de inactividad.
    emitido = token.get('iat')
    if not isinstance(emitido, (int, float)):
        return False
    try:
        inicio = datetime.fromtimestamp(emitido, tz=dt_timezone.utc)
    except (ValueError, OverflowError, OSError):
        return False
    return inicio + duracion_inactividad() > timezone.now()


class InactividadMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            identificador = request.session.get(CLAVE_SESION)
            if identificador:
                vigente = sesion_vigente(identificador, request.user.pk)
                if vigente is None:
                    cerrar_sesion_web(request)
                    if request.path.startswith('/api/') or request.path == '/sesion/':
                        respuesta = JsonResponse({'mensaje': MENSAJE_CADUCADA}, status=401)
                        respuesta['X-SmartStock-Session-Expired'] = '1'
                        respuesta['Cache-Control'] = 'no-store'
                        return respuesta
                    return redirect('/?sesion=caducada')
            else:
                # Sesiones web heredadas reciben una única ventana de transición.
                sesion = crear_sesion(request.user)
                request.session[CLAVE_SESION] = sesion.token_jti
                request.session.set_expiry(duracion_inactividad())
        return self.get_response(request)


@never_cache
@csrf_protect
@require_http_methods(['GET', 'POST'])
def estado_sesion(request):
    if not cuenta_habilitada(request.user):
        return JsonResponse({'mensaje': MENSAJE_CADUCADA}, status=401)
    identificador = request.session.get(CLAVE_SESION)
    sesion = sesion_vigente(identificador, request.user.pk)
    if sesion is None:
        cerrar_sesion_web(request)
        return JsonResponse({'mensaje': MENSAJE_CADUCADA}, status=401)
    if request.method == 'POST':
        ahora = timezone.now()
        # La condición impide que una respuesta atrasada reactive una sesión vencida.
        modificadas = Sesion.objects.filter(
            pk=sesion.pk, activa=True, fecha_expiracion__gt=ahora,
        ).update(fecha_expiracion=ahora + duracion_inactividad())
        if not modificadas:
            cerrar_sesion_web(request)
            return JsonResponse({'mensaje': MENSAJE_CADUCADA}, status=401)
        sesion.refresh_from_db()
        request.session.set_expiry(duracion_inactividad())
    return JsonResponse(datos_sesion(sesion))
