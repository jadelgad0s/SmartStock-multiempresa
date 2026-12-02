from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.cache import caches
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.empresa import usar_empresa
from apps.usuarios.models import Rol, Sesion, Usuario
from apps.usuarios.tokens import RenovacionEmpresa
from rest_framework_simplejwt.exceptions import TokenError
from .models import Empresa


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CaducidadSesionTests(TestCase):
    databases = {'central', 'ferreteria', 'repuestos'}
    clave = 'Solo-ensayo-sesiones!'

    @classmethod
    def setUpTestData(cls):
        call_command('registrar_empresas_prueba', stdout=StringIO())
        cls.fragua = Empresa.objects.get(codigo='la-fragua')
        cls.motor = Empresa.objects.get(codigo='punto-motor')
        for empresa in (cls.fragua, cls.motor):
            call_command('seed_empresa', empresa.codigo, sin_admin=True, stdout=StringIO())
            with usar_empresa(empresa):
                Usuario.objects.create_user(
                    pk=90, email='sesiones@example.invalid', password=cls.clave,
                    rol=Rol.objects.get(codigo='administrador'),
                )
        cls.tecnico = Usuario.objects.db_manager('central').create_superuser(
            email='tecnico-sesiones@example.invalid', password=cls.clave,
        )

    def setUp(self):
        caches['accesos'].clear()

    def ingresar(self, empresa=None):
        host = f'{empresa.codigo}.localhost' if empresa else 'localhost'
        cliente = APIClient(enforce_csrf_checks=True, HTTP_HOST=host)
        cliente.get('/')
        correo = 'sesiones@example.invalid' if empresa else self.tecnico.email
        r = cliente.post('/api/v1/auth/login-web/', {'email': correo, 'password': self.clave},
                         format='json', HTTP_X_CSRFTOKEN=cliente.cookies['csrftoken'].value)
        self.assertEqual(r.status_code, 200, r.content)
        return cliente, r.data['data']

    def caducar(self, empresa, sesion_id):
        with usar_empresa(empresa):
            Sesion.objects.filter(token_jti=sesion_id).update(
                fecha_expiracion=timezone.now() - timedelta(seconds=1),
            )

    def test_consultas_y_peticiones_automaticas_no_renuevan(self):
        c, tokens = self.ingresar(self.fragua)
        identificador = tokens['sesion']['id']
        with usar_empresa(self.fragua):
            inicial = Sesion.objects.get(token_jti=identificador).fecha_expiracion
        for ruta in ('/sesion/', '/dashboard/', '/api/v1/auth/me/'):
            c.get(ruta, HTTP_AUTHORIZATION='Bearer ' + tokens['access'])
        with usar_empresa(self.fragua):
            self.assertEqual(Sesion.objects.get(token_jti=identificador).fecha_expiracion, inicial)

    def test_actividad_renueva_con_csrf_sin_cambiar_la_familia(self):
        c, tokens = self.ingresar(self.fragua)
        identificador = tokens['sesion']['id']
        with usar_empresa(self.fragua):
            Sesion.objects.filter(token_jti=identificador).update(
                fecha_expiracion=timezone.now() + timedelta(seconds=10),
            )
        self.assertEqual(c.post('/sesion/').status_code, 403)
        r = c.post('/sesion/', HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['id'], identificador)
        self.assertGreater(r.json()['expira'] - r.json()['ahora'], 1795)
        with usar_empresa(self.fragua):
            self.assertEqual(Sesion.objects.filter(usuario_id=90).count(), 1)

    def test_caducidad_bloquea_pagina_y_ambos_tokens_sin_cookie(self):
        c, tokens = self.ingresar(self.fragua)
        self.caducar(self.fragua, tokens['sesion']['id'])
        c.cookies.clear()
        self.assertEqual(c.get('/api/v1/auth/me/', HTTP_AUTHORIZATION='Bearer ' + tokens['access']).status_code, 401)
        self.assertEqual(c.post('/api/v1/auth/refresh/', {'refresh': tokens['refresh']}, format='json').status_code, 401)

    def test_cookie_no_puede_reactivar_una_sesion_vencida(self):
        c, tokens = self.ingresar(self.fragua)
        self.caducar(self.fragua, tokens['sesion']['id'])
        r = c.post('/sesion/', HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value)
        self.assertEqual(r.status_code, 401)
        self.assertEqual(c.get('/dashboard/').status_code, 302)
        self.assertNotIn('_auth_user_id', c.session)

    def test_renovacion_jwt_conserva_plazo_de_inactividad(self):
        c, tokens = self.ingresar(self.fragua)
        antes = c.get('/sesion/').json()['expira']
        r = c.post('/api/v1/auth/refresh/', {'refresh': tokens['refresh']}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        with usar_empresa(self.fragua):
            self.assertEqual(RenovacionEmpresa(r.data['data']['refresh'])['sesion_id'], tokens['sesion']['id'])
        self.assertEqual(c.get('/sesion/').json()['expira'], antes)

    def test_cierre_revoca_access_y_refresh_de_la_misma_familia(self):
        c, tokens = self.ingresar(self.fragua)
        r = c.post('/cerrar-sesion/', {'refresh': tokens['refresh']},
                   HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value)
        self.assertEqual(r.status_code, 302)
        c.cookies.clear()
        self.assertEqual(c.get('/api/v1/auth/me/', HTTP_AUTHORIZATION='Bearer ' + tokens['access']).status_code, 401)
        self.assertEqual(c.post('/api/v1/auth/refresh/', {'refresh': tokens['refresh']}, format='json').status_code, 401)

    def test_empresa_ajena_no_puede_reutilizar_cookie_ni_token(self):
        c, tokens = self.ingresar(self.fragua)
        ajeno = 'punto-motor.localhost'
        self.assertEqual(c.get('/sesion/', HTTP_HOST=ajeno).status_code, 401)
        c.cookies.clear()
        self.assertEqual(c.get('/api/v1/auth/me/', HTTP_HOST=ajeno,
                               HTTP_AUTHORIZATION='Bearer ' + tokens['access']).status_code, 401)

    def test_dos_ingresos_independientes_no_se_cierran_entre_si(self):
        c1, t1 = self.ingresar(self.fragua)
        c2, t2 = self.ingresar(self.fragua)
        self.caducar(self.fragua, t1['sesion']['id'])
        self.assertEqual(c1.get('/sesion/').status_code, 401)
        self.assertEqual(c2.get('/sesion/').status_code, 200)
        self.assertNotEqual(t1['sesion']['id'], t2['sesion']['id'])

    def test_equipo_central_tambien_caduca(self):
        c, _ = self.ingresar()
        info = c.get('/sesion/').json()
        self.caducar(None, info['id'])
        r = c.get('/sistema/')
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.url, '/?sesion=caducada')

    def test_tokens_heredados_tienen_ventana_acotada(self):
        with usar_empresa(self.fragua):
            token = RenovacionEmpresa.for_user(Usuario.objects.get(pk=90))
            token['iat'] = int((timezone.now() - timedelta(minutes=31)).timestamp())
            with self.assertRaises(TokenError):
                RenovacionEmpresa(str(token))

    def test_reinicio_de_sesion_revoca_la_anterior_del_mismo_navegador(self):
        c, tokens = self.ingresar(self.fragua)
        r = c.post('/api/v1/auth/login-web/', {'email': 'sesiones@example.invalid', 'password': self.clave},
                   format='json', HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value)
        self.assertEqual(r.status_code, 200)
        with usar_empresa(self.fragua):
            self.assertFalse(Sesion.objects.get(token_jti=tokens['sesion']['id']).activa)

    def test_renovacion_tardia_no_reactiva_sesion(self):
        c, tokens = self.ingresar(self.fragua)
        with usar_empresa(self.fragua):
            futuro = timezone.now() + timedelta(minutes=31)
            with patch('apps.usuarios.sesiones.timezone.now', return_value=futuro):
                r = c.post('/sesion/', HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value)
        self.assertEqual(r.status_code, 401)
        with usar_empresa(self.fragua):
            self.assertLess(Sesion.objects.get(token_jti=tokens['sesion']['id']).fecha_expiracion, futuro)



    def test_actividad_de_cliente_api_conserva_su_sesion(self):
        c = APIClient(HTTP_HOST='la-fragua.localhost')
        r = c.post('/api/v1/auth/login/', {'email': 'sesiones@example.invalid', 'password': self.clave}, format='json')
        self.assertEqual(r.status_code, 200)
        tokens = r.data['data']
        with usar_empresa(self.fragua):
            Sesion.objects.filter(token_jti=tokens['sesion']['id']).update(fecha_expiracion=timezone.now() + timedelta(seconds=5))
        r = c.get('/api/v1/auth/me/', HTTP_AUTHORIZATION='Bearer ' + tokens['access'])
        self.assertEqual(r.status_code, 200)
        with usar_empresa(self.fragua):
            sesion = Sesion.objects.get(token_jti=tokens['sesion']['id'])
            self.assertGreater(sesion.fecha_expiracion, timezone.now() + timedelta(minutes=29))
