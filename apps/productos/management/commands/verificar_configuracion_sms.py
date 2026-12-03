"""Validación local de SMS: no consulta bases ni abre conexiones a Twilio."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.productos.alertas_sms import configuracion_sms


class Command(BaseCommand):
    help = 'Valida la configuración SMS sin enviar mensajes ni mostrar credenciales.'
    requires_system_checks = []

    def handle(self, *args, **options):
        configuracion = configuracion_sms()
        if not configuracion['activa']:
            self.stdout.write('SMS pausados. No se habilitan envíos con esta configuración.')
            return
        if not configuracion['lista']:
            raise CommandError('SMS activos con configuración inválida: ' + ' '.join(configuracion['errores']))

        alcance = 'empresa' if getattr(settings, 'BASES_EMPRESA', ()) else 'instalación'
        self.stdout.write(self.style.SUCCESS('Configuración SMS válida; no se enviaron mensajes.'))
        self.stdout.write(
            f'Límite: {settings.SMS_ALERTAS_LIMITE_DIARIO} intentos diarios por {alcance}; '
            f'zona horaria: {settings.TIME_ZONE}.'
        )
        self.stdout.write(
            f'Destinatarios autorizados: {len(configuracion["destinatarios"])}. '
            f'Tiempo de espera: {settings.SMS_ALERTAS_TIMEOUT} segundos.'
        )
        self.stdout.write('La cuota cuenta intentos, incluidos errores; no es un límite de facturación de Twilio.')
        self.stdout.write('Esta comprobación valida formatos y límites; no confirma saldo, permisos ni entrega del proveedor.')
