"""Todos los cierres Django (incluido admin) revocan su familia de tokens."""
from django.contrib.auth.signals import user_logged_out
from django.dispatch import receiver

from .sesiones import CLAVE_SESION, revocar_sesion


@receiver(user_logged_out, dispatch_uid='smartstock-revocar-familia-logout')
def revocar_familia_al_salir(sender, request, user, **kwargs):
    if request is not None:
        revocar_sesion(request.session.get(CLAVE_SESION), getattr(user, 'pk', None))
