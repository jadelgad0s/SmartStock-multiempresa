from django.contrib.auth.tokens import PasswordResetTokenGenerator
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.core.empresa import identidad_empresa


class TokenConEmpresa:
    def __init__(self, token=None, verify=True):
        super().__init__(token, verify)
        empresa = identidad_empresa()
        if token is None and empresa is not None:
            self['empresa'] = empresa

    def verify(self):
        if self.get('empresa') != identidad_empresa():
            raise TokenError('El token no es válido para esta empresa.')
        super().verify()
        from .sesiones import token_tiene_sesion_vigente
        if not token_tiene_sesion_vigente(self):
            raise TokenError('La sesión venció por inactividad o fue cerrada.')


class AccesoEmpresa(TokenConEmpresa, AccessToken):
    pass


class RenovacionEmpresa(TokenConEmpresa, RefreshToken):
    access_token_class = AccesoEmpresa

    def verify(self):
        super().verify()
        from .models import Usuario
        from django.utils.crypto import constant_time_compare
        from rest_framework_simplejwt.settings import api_settings
        from rest_framework_simplejwt.utils import get_md5_hash_password
        # SimpleJWT comprueba este sello al usar un access, pero no al renovar.
        # También se valida aquí para cerrar carreras con cambios de contraseña.
        if api_settings.CHECK_REVOKE_TOKEN:
            password = Usuario.objects.filter(pk=self.get(api_settings.USER_ID_CLAIM)).values_list(
                'password', flat=True).first()
            if password is None or not constant_time_compare(
                    self.get(api_settings.REVOKE_TOKEN_CLAIM, ''), get_md5_hash_password(password)):
                raise TokenError('La contraseña cambió. Inicia sesión nuevamente.')


class RecuperacionEmpresa(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        valor = super()._make_hash_value(user, timestamp)
        empresa = identidad_empresa()
        return f'{empresa}|{valor}' if empresa is not None else valor


token_recuperacion = RecuperacionEmpresa()
