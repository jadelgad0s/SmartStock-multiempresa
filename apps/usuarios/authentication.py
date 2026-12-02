from rest_framework.exceptions import PermissionDenied
from rest_framework_simplejwt.authentication import JWTAuthentication

from .navegacion import cuenta_habilitada


class JWTConRolActivo(JWTAuthentication):
    def authenticate(self, request):
        resultado = super().authenticate(request)
        if resultado:
            usuario, token = resultado
            # Los clientes de API registran actividad con solicitudes autenticadas.
            # El navegador solo la registra mediante el endpoint con CSRF.
            if token.get('sesion_id') and not token.get('sesion_web'):
                from django.utils import timezone
                from rest_framework.exceptions import AuthenticationFailed
                from .models import Sesion
                from .sesiones import duracion_inactividad
                ahora = timezone.now()
                actualizadas = Sesion.objects.filter(
                    token_jti=token['sesion_id'], usuario=usuario, activa=True,
                    fecha_expiracion__gt=ahora,
                ).update(fecha_expiracion=ahora + duracion_inactividad())
                if not actualizadas:
                    raise AuthenticationFailed('Tu sesión venció por inactividad.')
        return resultado

    def get_user(self, validated_token):
        usuario = super().get_user(validated_token)
        if not cuenta_habilitada(usuario):
            raise PermissionDenied('Tu cuenta necesita estar activa y tener un rol activo.')
        return usuario
