"""Integración central y dos empresas, sin servicios ni credenciales reales."""
from io import StringIO
from unittest.mock import patch

from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.core.empresa import usar_empresa
from apps.usuarios.limites_acceso import cache_accesos
from apps.usuarios.models import Rol, Usuario
from .models import Empresa


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class LimitesMultiempresaTests(TestCase):
    databases = {'central', 'ferreteria', 'repuestos'}
    clave = 'Solo-pruebas-limites!'
    correo = 'limites@example.invalid'

    @classmethod
    def setUpTestData(cls):
        call_command('registrar_empresas_prueba', stdout=StringIO())
        for empresa in Empresa.objects.all():
            call_command('seed_empresa', empresa.codigo, sin_admin=True, stdout=StringIO())
            with usar_empresa(empresa):
                Usuario.objects.create_user(email=cls.correo, password=cls.clave,
                                            rol=Rol.objects.get(codigo='administrador'))

    def setUp(self):
        cache_accesos().clear()
        self.c = APIClient(enforce_csrf_checks=True, HTTP_HOST='la-fragua.localhost')
        self.c.get('/')

    def post(self, path, datos, host='la-fragua.localhost', ip='192.0.2.10'):
        return self.c.post(path, datos, format='json', HTTP_HOST=host, REMOTE_ADDR=ip,
                           HTTP_X_CSRFTOKEN=self.c.cookies['csrftoken'].value)

    @override_settings(SS_AUTH_LIMITS={'login': (2, 60), 'login_identidad': (10, 300)})
    def test_login_directo_api_web_y_otra_empresa_comparten_contador(self):
        datos = {'email': self.correo, 'password': self.clave}
        self.assertEqual(self.post('/api/v1/auth/login/', datos).status_code, 200)
        self.assertEqual(self.post('/api/v1/auth/login-web/', datos).status_code, 200)
        r = self.post('/api/v1/auth/login/', datos, host='punto-motor.localhost')
        self.assertEqual(r.status_code, 429)
        self.assertIn('Retry-After', r)
        self.assertEqual(self.post('/api/v1/auth/login/', datos, host='punto-motor.localhost',
                                   ip='192.0.2.11').status_code, 200)

    @override_settings(SS_AUTH_LIMITS={'login': (1, 60), 'login_identidad': (10, 300)})
    def test_central_y_directo_comparten_contador(self):
        self.c = APIClient(enforce_csrf_checks=True, HTTP_HOST='localhost')
        self.c.get('/')
        datos = {'email': self.correo, 'password': self.clave}
        self.assertEqual(self.post('/api/v1/auth/login-web/', datos, host='localhost').status_code, 200)
        self.assertEqual(self.post('/api/v1/auth/login/', datos).status_code, 429)

    def test_bloqueo_de_cuenta_se_mantiene_al_rotar_ip(self):
        for n in range(5):
            r = self.post('/api/v1/auth/login/', {'email': self.correo, 'password': 'incorrecta'},
                          ip=f'192.0.2.{n + 1}')
            self.assertEqual(r.status_code, 401)
        r = self.post('/api/v1/auth/login/', {'email': self.correo, 'password': self.clave}, ip='192.0.2.100')
        self.assertEqual(r.status_code, 401)
        with usar_empresa(Empresa.objects.get(codigo='la-fragua')):
            self.assertTrue(Usuario.objects.get(email=self.correo).esta_bloqueado())

    @override_settings(SS_AUTH_LIMITS={'refresh': (2, 60)})
    def test_renovacion_valida_y_malformada_consumen_limite_sin_revocar_sesion(self):
        # Abrir sesión antes de reducir los límites de este endpoint.
        with override_settings(SS_AUTH_LIMITS={'login': (20, 60), 'login_identidad': (10, 300)}):
            r = self.post('/api/v1/auth/login/', {'email': self.correo, 'password': self.clave})
        refresh = r.data['data']['refresh']
        r = self.post('/api/v1/auth/refresh/', {'refresh': refresh})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.post('/api/v1/auth/refresh/', {'refresh': 'invalido'}).status_code, 401)
        self.assertEqual(self.post('/api/v1/auth/refresh/', {'refresh': r.data['data']['refresh']}).status_code, 429)
        self.assertEqual(self.c.get('/api/v1/auth/me/', HTTP_AUTHORIZATION='Bearer ' + r.data['data']['access'],
                                    HTTP_HOST='la-fragua.localhost').status_code, 200)

    @override_settings(SS_AUTH_LIMITS={'recuperacion': (1, 900)})
    def test_recuperacion_limita_antes_de_enviar_y_no_revela_cuenta(self):
        for correo in (self.correo, 'desconocido@example.invalid'):
            cache_accesos().clear()
            with patch('apps.usuarios.views_recuperacion.RecuperacionClaveForm.save') as enviar:
                r = self.c.post('/recuperar-clave/', {'email': correo},
                                HTTP_X_CSRFTOKEN=self.c.cookies['csrftoken'].value)
                self.assertEqual(r.status_code, 302)
                r = self.c.post('/recuperar-clave/', {'email': correo},
                                HTTP_X_CSRFTOKEN=self.c.cookies['csrftoken'].value)
                self.assertEqual(r.status_code, 429)
                self.assertEqual(enviar.call_count, 1)

    def test_cooldown_correo_compartido_con_central(self):
        mail.outbox.clear()
        self.c.post('/recuperar-clave/', {'email': self.correo},
                    HTTP_X_CSRFTOKEN=self.c.cookies['csrftoken'].value)
        self.assertEqual(len(mail.outbox), 1)
        central = APIClient(enforce_csrf_checks=True, HTTP_HOST='localhost')
        central.get('/')
        r = central.post('/recuperar-clave/', {'email': self.correo},
                         HTTP_X_CSRFTOKEN=central.cookies['csrftoken'].value)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)

    def test_csrf_sigue_obligatorio_para_acceso_web_y_recuperacion(self):
        self.assertEqual(self.c.post('/api/v1/auth/login-web/', {}, format='json').status_code, 403)
        self.assertEqual(self.c.post('/recuperar-clave/', {'email': self.correo}).status_code, 403)

    def test_instancias_concurrentes_no_pierden_intentos_de_cuenta(self):
        with usar_empresa(Empresa.objects.get(codigo='la-fragua')):
            originales = [Usuario.objects.get(email=self.correo) for _ in range(5)]
            for usuario in originales:
                usuario.registrar_intento_fallido()
            actual = Usuario.objects.get(email=self.correo)
            self.assertEqual(actual.intentos_fallidos, 5)
            self.assertTrue(actual.esta_bloqueado())
        with usar_empresa(Empresa.objects.get(codigo='punto-motor')):
            self.assertEqual(Usuario.objects.get(email=self.correo).intentos_fallidos, 0)
