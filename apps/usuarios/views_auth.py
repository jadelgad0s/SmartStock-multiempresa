"""
Views de autenticación: login, logout, refresh, cambio de contraseña.
"""
from django.contrib.auth import login as django_login
from django.shortcuts import redirect
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings

from apps.core.responses import success_response, error_response
from apps.core.utils import registrar_auditoria
from .tokens import RenovacionEmpresa
from .navegacion import cuenta_habilitada, datos_navegacion, inicio_usuario, modulos_usuario
from .serializers import (
    CustomTokenObtainPairSerializer,
    RenovarTokenSerializer,
    CambioPasswordSerializer,
    UsuarioDetailSerializer,
)


def abrir_sesion_web(request, usuario, sesion_id=None):
    from .sesiones import CLAVE_SESION, crear_sesion, duracion_inactividad, revocar_sesion
    anterior = request.session.get(CLAVE_SESION)
    django_login(request, usuario, backend='django.contrib.auth.backends.ModelBackend')
    if anterior and anterior != sesion_id:
        revocar_sesion(anterior)
    request.session[CLAVE_SESION] = sesion_id or crear_sesion(usuario).token_jti
    request.session.set_expiry(duracion_inactividad())


def auditar_login(usuario):
    registrar_auditoria(
        accion='LOGIN', modelo='Usuario', objeto_id=usuario.pk,
        descripcion=f'Inicio de sesión: {usuario.email}', usuario_override=usuario,
    )


class LoginView(TokenObtainPairView):
    """
    Endpoint de inicio de sesión.

    POST /api/v1/auth/login/
    Body: {"email": "user@example.com", "password": "..."}

    Retorna: access token, refresh token e info del usuario.
    """
    serializer_class = CustomTokenObtainPairSerializer
    permission_classes = [AllowAny]
    abrir_sesion_web = False

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)

        try:
            serializer.is_valid(raise_exception=True)
        except Exception as e:
            # Auditar intento fallido
            email = request.data.get('email', '')
            from .models import Usuario
            usuario_fallido = Usuario.objects.filter(email=email).first()
            registrar_auditoria(
                accion='LOGIN_FAILED',
                modelo='Usuario',
                descripcion=f'Intento fallido de login para: {email}',
                usuario_override=usuario_fallido
            )
            return error_response(
                mensaje='Credenciales incorrectas o cuenta con problemas.',
                errores=serializer.errors if hasattr(serializer, 'errors') else str(e),
                status_code=status.HTTP_401_UNAUTHORIZED
            )

        data = serializer.validated_data
        usuario_login = serializer.user

        if self.abrir_sesion_web:
            abrir_sesion_web(request._request, usuario_login, data['sesion']['id'])

        auditar_login(usuario_login)

        return success_response(
            data=data,
            mensaje='Inicio de sesión exitoso.'
        )


@method_decorator([never_cache, csrf_protect], name='dispatch')
class LoginWebView(LoginView):
    abrir_sesion_web = True


def invalidar_refresh(usuario, refresh, sesion_id):
    token = RenovacionEmpresa(refresh)
    if str(token.get(api_settings.USER_ID_CLAIM)) != str(usuario.pk):
        raise TokenError('El token pertenece a otra cuenta.')
    if not sesion_id or token.get('sesion_id') != sesion_id:
        raise TokenError('El token pertenece a otra sesión.')
    token.blacklist()


def auditar_logout(usuario):
    registrar_auditoria(
        accion='LOGOUT',
        modelo='Usuario',
        objeto_id=usuario.pk,
        descripcion=f'Cierre de sesión: {usuario.email}',
        usuario_override=usuario,
    )


@never_cache
@require_POST
@csrf_protect
def logout_web(request):
    if request.user.is_authenticated:
        refresh = request.POST.get('refresh')
        if refresh:
            try:
                invalidar_refresh(request.user, refresh, request.session.get('ss_sesion_id'))
            except TokenError:
                pass
        auditar_logout(request.user)
    from .sesiones import cerrar_sesion_web
    cerrar_sesion_web(request)
    return redirect('login_page')


@never_cache
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def logout_view(request):
    """Cierra la familia acreditada por el access, aunque falte el refresh.

    El refresh es opcional y nunca autoriza cerrar otra sesión o cuenta.
    """
    from .sesiones import CLAVE_SESION, cerrar_sesion_web, revocar_sesion
    sesion_id = request.auth.get('sesion_id')
    refresh = request.data.get('refresh')
    if isinstance(refresh, str) and refresh:
        try:
            invalidar_refresh(request.user, refresh, sesion_id)
        except TokenError:
            # Puede estar vencido, rotado o ser ajeno. El access autenticado
            # sigue siendo suficiente para revocar exclusivamente su familia.
            pass
    revocar_sesion(sesion_id, request.user.pk)
    if request.session.get(CLAVE_SESION) == sesion_id:
        cerrar_sesion_web(request._request)
    auditar_logout(request.user)
    return success_response(mensaje='Sesión cerrada exitosamente.')


@never_cache
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def navegacion_view(request):
    usuario = request.user
    if not cuenta_habilitada(usuario):
        return error_response('Tu cuenta necesita un rol activo. Contacta al administrador.', status_code=403)
    return success_response(data=datos_navegacion(usuario))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def me_view(request):
    """
    Retorna los datos del usuario autenticado.

    GET /api/v1/auth/me/
    """
    serializer = UsuarioDetailSerializer(request.user)
    return success_response(data=serializer.data)


@never_cache
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def cambiar_password_view(request):
    """
    Endpoint para cambiar la contraseña del usuario autenticado.

    POST /api/v1/auth/cambiar-password/
    Body: {
        "password_actual": "...",
        "password_nueva": "...",
        "password_nueva_confirmacion": "..."
    }
    """
    serializer = CambioPasswordSerializer(data=request.data)
    if not serializer.is_valid():
        return error_response(
            mensaje='Datos inválidos.',
            errores=serializer.errors
        )

    usuario = request.user

    if not usuario.check_password(serializer.validated_data['password_actual']):
        return error_response(
            mensaje='La contraseña actual es incorrecta.',
            status_code=status.HTTP_400_BAD_REQUEST
        )

    usuario.set_password(serializer.validated_data['password_nueva'])
    usuario.save(update_fields=['password'])
    if request.session.get('_auth_user_id') == str(usuario.pk):
        from .sesiones import cerrar_sesion_web
        cerrar_sesion_web(request._request)

    registrar_auditoria(
        accion='UPDATE',
        modelo='Usuario',
        objeto_id=usuario.id,
        descripcion=f'Cambio de contraseña: {usuario.email}', usuario_override=usuario
    )

    return success_response(data={'reauth_required': True},
                            mensaje='Contraseña actualizada. Inicia sesión nuevamente.')


class CustomTokenRefreshView(TokenRefreshView):
    """Refresh de token JWT con respuesta estandarizada."""
    serializer_class = RenovarTokenSerializer

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == 200:
            return success_response(
                data=response.data,
                mensaje='Token renovado.'
            )
        return error_response(
            mensaje='No se pudo renovar el token.',
            status_code=response.status_code
        )
