"""Límites de acceso compartidos por el portal central y las empresas.

Los contadores usan ventanas fijas y add/incr del backend, sin leer y reescribir
listas. LocMem sirve al despliegue actual de un worker; varias instancias requieren
un backend compartido con incrementos atómicos. No sustituye el bloqueo de cuenta.
"""
import ipaddress
import json
import math
import time

from django.conf import settings
from django.core.cache import caches
from django.http import JsonResponse
from django.shortcuts import render
from django.utils.crypto import salted_hmac


def cache_accesos():
    return caches['accesos']


def huella(valor):
    return salted_hmac('smartstock-limites-acceso', valor, algorithm='sha256').hexdigest()


def ip_cliente(request):
    """Ignora encabezados del cliente salvo detrás de proxies configurados.

    Se cuenta desde la derecha: anteponer una IP falsa a X-Forwarded-For no
    permite cambiar la identidad. El número debe coincidir con la infraestructura.
    """
    ip = request.META.get('REMOTE_ADDR', '')
    proxies = settings.SS_AUTH_TRUSTED_PROXY_COUNT
    if proxies:
        cadena = request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')
        if len(cadena) >= proxies:
            ip = cadena[-proxies].strip()
    try:
        direccion = ipaddress.ip_address(ip)
        if isinstance(direccion, ipaddress.IPv6Address) and direccion.ipv4_mapped:
            direccion = direccion.ipv4_mapped
        return str(direccion)
    except ValueError:
        return 'desconocida'


def consumir(grupo, identidad, limite, segundos):
    """Devuelve la espera pendiente; cero significa que se permite el intento."""
    ahora = time.time()
    ventana = int(ahora // segundos)
    llave = f'acceso:{grupo}:{huella(identidad)}:{ventana}'
    cache = cache_accesos()
    # La vida extra evita que la clave caduque entre add e incr al cambiar ventana.
    if cache.add(llave, 1, timeout=segundos + 1):
        cuenta = 1
    else:
        try:
            cuenta = cache.incr(llave)
        except ValueError:  # Una clave pudo ser expulsada por el backend.
            cache.add(llave, limite + 1, timeout=segundos + 1)
            cuenta = limite + 1
    return max(1, math.ceil((ventana + 1) * segundos - ahora)) if cuenta > limite else 0


def correo_solicitado(request):
    try:
        datos = json.loads(request.body) if request.content_type == 'application/json' else request.POST
        return str(datos.get('email', datos.get('username', ''))).strip().casefold()[:254]
    except (ValueError, AttributeError, UnicodeDecodeError):
        return ''  # La vista conserva la validación y respuesta para JSON inválido.


class LimitesAccesoMiddleware:
    rutas = {
        'login': 'login', 'login_web': 'login',
        'token_refresh': 'refresh', 'recuperar_clave': 'recuperacion',
        'establecer_nueva_clave': 'restablecer', 'cambiar_password': 'restablecer',
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if request.method != 'POST' or not request.resolver_match:
            return None
        grupo = self.rutas.get(request.resolver_match.url_name)
        if grupo is None:
            return None
        ip = ip_cliente(request)
        limite, segundos = settings.SS_AUTH_LIMITS[grupo]
        espera = consumir(grupo, ip, limite, segundos)
        # API, formulario web y hosts comparten el contador: cambiar de ruta,
        # empresa o dirección de correo no evade el límite por IP.
        if not espera and grupo == 'login':
            correo = correo_solicitado(request)
            if correo:
                limite, segundos = settings.SS_AUTH_LIMITS['login_identidad']
                espera = consumir('login_identidad', f'{ip}:{correo}', limite, segundos)
        if not espera:
            return None
        minutos = math.ceil(espera / 60)
        unidad = 'minuto' if minutos == 1 else 'minutos'
        mensaje = f'Demasiados intentos. Vuelve a intentarlo en {minutos} {unidad}.'
        if request.path.startswith('/api/'):
            respuesta = JsonResponse({
                'success': False, 'mensaje': mensaje, 'errores': None,
                'retry_after': espera,
            }, status=429)
        else:
            respuesta = render(request, 'usuarios/limite_acceso.html', {
                'mensaje_limite': mensaje,
            }, status=429)
        respuesta['Retry-After'] = str(espera)
        respuesta['Cache-Control'] = 'no-store'
        return respuesta
