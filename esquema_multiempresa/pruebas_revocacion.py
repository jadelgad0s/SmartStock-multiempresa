"""Revocación efectiva con cookies y tokens conservados antes de cerrar/cambiar clave."""
from io import StringIO
from unittest.mock import patch

from django.core import mail
from django.core.cache import caches
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.core.empresa import usar_empresa
from apps.usuarios.models import Rol, Sesion, Usuario
from apps.usuarios.tokens import RenovacionEmpresa
from .models import Empresa


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class RevocacionTests(TestCase):
    databases = {'central', 'ferreteria', 'repuestos'}
    clave = 'Solo-pruebas-revocacion!'
    nueva = 'Clave-renovada-ensayo-987!'
    correo = 'sesion@example.invalid'

    @classmethod
    def setUpTestData(cls):
        call_command('registrar_empresas_prueba', stdout=StringIO())
        cls.fragua = Empresa.objects.get(codigo='la-fragua')
        cls.motor = Empresa.objects.get(codigo='punto-motor')
        for empresa in (cls.fragua, cls.motor):
            call_command('seed_empresa', empresa.codigo, sin_admin=True, stdout=StringIO())
            with usar_empresa(empresa):
                Usuario.objects.create_user(pk=90, email=cls.correo, password=cls.clave,
                                            rol=Rol.objects.get(codigo='administrador'))
        Usuario.objects.db_manager('central').create_superuser(
            pk=90, email='tecnico@example.invalid', password=cls.clave)

    def setUp(self):
        caches['accesos'].clear()

    def entrar(self, empresa=None, web=True, cliente=None, clave=None):
        host = empresa.codigo + '.localhost' if empresa else 'localhost'
        cliente = cliente or APIClient(enforce_csrf_checks=True, HTTP_HOST=host)
        cliente.get('/')
        ruta = '/api/v1/auth/login-web/' if web else '/api/v1/auth/login/'
        respuesta = cliente.post(ruta, {
            'email': self.correo if empresa else 'tecnico@example.invalid',
            'password': clave or self.clave,
        }, format='json', HTTP_X_CSRFTOKEN=cliente.cookies['csrftoken'].value)
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        return cliente, respuesta.data['data']

    def api(self, empresa, access):
        c = APIClient(HTTP_HOST=empresa.codigo + '.localhost')
        c.credentials(HTTP_AUTHORIZATION='Bearer ' + access)
        return c

    def comprobar_revocada(self, empresa, tokens, cliente=None):
        c = self.api(empresa, tokens['access'])
        self.assertEqual(c.get('/api/v1/auth/me/').status_code, 401)
        c.credentials()
        self.assertEqual(c.post('/api/v1/auth/refresh/', {'refresh': tokens['refresh']}, format='json').status_code, 401)
        if cliente:
            self.assertEqual(cliente.get('/sesion/').status_code, 401)
            self.assertEqual(cliente.get('/dashboard/').status_code, 302)
        with usar_empresa(empresa):
            self.assertFalse(Sesion.objects.get(token_jti=tokens['sesion']['id']).activa)

    def cambiar(self, empresa, tokens):
        return self.api(empresa, tokens['access']).post('/api/v1/auth/cambiar-password/', {
            'password_actual': self.clave, 'password_nueva': self.nueva,
            'password_nueva_confirmacion': self.nueva,
        }, format='json')

    def test_logout_api_sin_refresh_cierra_cookie_y_tokens(self):
        c, tokens = self.entrar(self.fragua)
        r = c.post('/api/v1/auth/logout/', {}, format='json',
                   HTTP_AUTHORIZATION='Bearer ' + tokens['access'])
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('_auth_user_id', c.session)
        self.comprobar_revocada(self.fragua, tokens, c)

    def test_logout_api_con_refresh_rotado_revoca_toda_la_familia(self):
        c, originales = self.entrar(self.fragua)
        r = c.post('/api/v1/auth/refresh/', {'refresh': originales['refresh']}, format='json')
        actualizados = {**originales, **r.data['data']}
        r = self.api(self.fragua, actualizados['access']).post('/api/v1/auth/logout/',
            {'refresh': originales['refresh']}, format='json')
        self.assertEqual(r.status_code, 200)
        self.comprobar_revocada(self.fragua, originales, c)
        self.comprobar_revocada(self.fragua, actualizados)

    def test_logout_no_revoca_otro_dispositivo_al_recibir_su_refresh(self):
        c1, t1 = self.entrar(self.fragua)
        c2, t2 = self.entrar(self.fragua)
        r = self.api(self.fragua, t1['access']).post('/api/v1/auth/logout/',
            {'refresh': t2['refresh']}, format='json')
        self.assertEqual(r.status_code, 200)
        self.comprobar_revocada(self.fragua, t1, c1)
        self.assertEqual(c2.get('/sesion/').status_code, 200)
        self.assertEqual(self.api(self.fragua, t2['access']).get('/api/v1/auth/me/').status_code, 200)

    def test_logout_web_sin_refresh_conserva_otro_dispositivo_y_empresa(self):
        c1, t1 = self.entrar(self.fragua)
        c2, t2 = self.entrar(self.fragua)
        motor, tm = self.entrar(self.motor)
        r = c1.post('/cerrar-sesion/', HTTP_X_CSRFTOKEN=c1.cookies['csrftoken'].value)
        self.assertEqual(r.status_code, 302)
        self.comprobar_revocada(self.fragua, t1, c1)
        self.assertEqual(c2.get('/sesion/').status_code, 200)
        self.assertEqual(motor.get('/sesion/').status_code, 200)

    def test_logout_web_ignora_refresh_de_otra_familia(self):
        c1, t1 = self.entrar(self.fragua)
        c2, t2 = self.entrar(self.fragua)
        r = c1.post('/cerrar-sesion/', {'refresh': t2['refresh']},
                     HTTP_X_CSRFTOKEN=c1.cookies['csrftoken'].value)
        self.assertEqual(r.status_code, 302)
        self.comprobar_revocada(self.fragua, t1)
        self.assertEqual(c2.get('/sesion/').status_code, 200)

    def test_cambio_password_cierra_todos_los_dispositivos_solo_de_esa_empresa(self):
        c1, t1 = self.entrar(self.fragua)
        c2, t2 = self.entrar(self.fragua, web=False)
        motor, tm = self.entrar(self.motor)
        self.assertEqual(self.cambiar(self.fragua, t1).status_code, 200)
        self.comprobar_revocada(self.fragua, t1, c1)
        self.comprobar_revocada(self.fragua, t2)
        self.assertEqual(motor.get('/sesion/').status_code, 200)
        self.entrar(self.fragua, clave=self.nueva)
        r = c2.post('/api/v1/auth/login/', {'email': self.correo, 'password': self.clave}, format='json')
        self.assertEqual(r.status_code, 401)

    def test_cambio_invalido_no_revoca_sesion(self):
        c, tokens = self.entrar(self.fragua)
        r = self.api(self.fragua, tokens['access']).post('/api/v1/auth/cambiar-password/', {
            'password_actual': 'incorrecta', 'password_nueva': self.nueva,
            'password_nueva_confirmacion': self.nueva,
        }, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(c.get('/sesion/').status_code, 200)

    def test_recuperacion_password_tambien_revoca_cookie_access_y_refresh(self):
        c, tokens = self.entrar(self.fragua)
        solicitante = APIClient(HTTP_HOST='la-fragua.localhost')
        solicitante.post('/recuperar-clave/', {'email': self.correo})
        import re
        enlace = re.search(r'http://la-fragua.localhost(/restablecer-clave/[^\s]+/)', mail.outbox[-1].body).group(1)
        ruta = solicitante.get(enlace)['Location']
        r = solicitante.post(ruta, {'new_password1': self.nueva, 'new_password2': self.nueva})
        self.assertEqual(r.status_code, 302)
        self.comprobar_revocada(self.fragua, tokens, c)

    def test_guardado_administrativo_revoca_y_edicion_normal_conserva(self):
        c, tokens = self.entrar(self.fragua)
        with usar_empresa(self.fragua):
            u = Usuario.objects.get(pk=90)
            u.nombres = 'Nombre editado'
            u.save()
            self.assertTrue(Sesion.objects.get(token_jti=tokens['sesion']['id']).activa)
            u.set_password(self.nueva)
            u.save()
        self.comprobar_revocada(self.fragua, tokens, c)

    def test_rollback_no_cambia_password_ni_revoca(self):
        c, tokens = self.entrar(self.fragua)
        with usar_empresa(self.fragua):
            u = Usuario.objects.get(pk=90)
            u.set_password(self.nueva)
            with patch('apps.usuarios.models.Sesion.objects.using') as sesiones:
                sesiones.return_value.filter.return_value.update.side_effect = RuntimeError('sin escritura')
                with self.assertRaises(RuntimeError):
                    u.save(update_fields=['password'])
            u.refresh_from_db()
            self.assertTrue(u.check_password(self.clave))
        self.assertEqual(c.get('/sesion/').status_code, 200)

    def test_password_central_revoca_sesiones_de_equipo_sin_afectar_empresas(self):
        c, _ = self.entrar()
        otro, _ = self.entrar()
        empresa, _ = self.entrar(self.fragua)
        u = Usuario.objects.using('central').get(pk=90)
        u.set_password(self.nueva)
        u.save(using='central', update_fields=['password'])
        self.assertEqual(c.get('/sesion/').status_code, 401)
        self.assertEqual(otro.get('/sistema/').status_code, 302)
        self.assertFalse(Sesion.objects.using('central').filter(usuario_id=90, activa=True).exists())
        self.assertEqual(empresa.get('/sesion/').status_code, 200)

    def test_tokens_sin_familia_no_pueden_evitar_revocacion(self):
        from rest_framework_simplejwt.exceptions import TokenError
        with usar_empresa(self.fragua):
            t = RenovacionEmpresa.for_user(Usuario.objects.get(pk=90))
            with self.assertRaises(TokenError):
                RenovacionEmpresa(str(t))

    def test_cookie_copiada_antes_de_logout_no_recupera_acceso(self):
        from copy import deepcopy
        c, tokens = self.entrar(self.fragua)
        robada = deepcopy(c.cookies)
        c.post('/cerrar-sesion/', HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value)
        atacante = APIClient(HTTP_HOST='la-fragua.localhost')
        atacante.cookies = robada
        self.assertEqual(atacante.get('/sesion/').status_code, 401)
        self.assertEqual(atacante.get('/dashboard/').status_code, 302)
        self.comprobar_revocada(self.fragua, tokens)

    def test_cookie_copiada_antes_de_password_no_recupera_acceso(self):
        from copy import deepcopy
        c, tokens = self.entrar(self.fragua)
        robada = deepcopy(c.cookies)
        self.assertEqual(self.cambiar(self.fragua, tokens).status_code, 200)
        atacante = APIClient(HTTP_HOST='la-fragua.localhost')
        atacante.cookies = robada
        self.assertEqual(atacante.get('/sesion/').status_code, 401)
        self.assertEqual(atacante.get('/dashboard/').status_code, 302)

    def test_refresh_rechaza_password_cambiada_incluso_si_registro_sigue_activo(self):
        from django.contrib.auth.hashers import make_password
        c, tokens = self.entrar(self.fragua)
        with usar_empresa(self.fragua):
            # Simula una carrera: la clave cambió antes de actualizar Sesion.
            Usuario.objects.filter(pk=90).update(password=make_password(self.nueva))
            self.assertTrue(Sesion.objects.get(token_jti=tokens['sesion']['id']).activa)
        r = APIClient(HTTP_HOST='la-fragua.localhost').post('/api/v1/auth/refresh/',
            {'refresh': tokens['refresh']}, format='json')
        self.assertEqual(r.status_code, 401)

    def test_logout_api_refresh_invalido_o_vencido_no_impide_cerrar(self):
        for refresh in ('no-es-un-token', 123, 'vencido'):
            with self.subTest(refresh=refresh):
                c, tokens = self.entrar(self.fragua)
                if refresh == 'vencido':
                    from datetime import timedelta
                    with usar_empresa(self.fragua):
                        expirado = RenovacionEmpresa(tokens['refresh'])
                        expirado.set_exp(lifetime=-timedelta(seconds=1))
                        refresh = str(expirado)
                r = self.api(self.fragua, tokens['access']).post('/api/v1/auth/logout/',
                    {'refresh': refresh}, format='json')
                self.assertEqual(r.status_code, 200)
                self.comprobar_revocada(self.fragua, tokens, c)

    def test_logout_de_django_admin_revoca_familia_central(self):
        c, _ = self.entrar()
        sid = c.get('/sesion/').json()['id']
        r = c.post('/sistema/configuracion/logout/',
                   HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value)
        self.assertIn(r.status_code, (200, 302))
        self.assertFalse(Sesion.objects.using('central').get(token_jti=sid).activa)
        self.assertEqual(c.get('/sistema/').status_code, 302)

    def test_password_desde_django_admin_tambien_revoca_familia(self):
        c, _ = self.entrar()
        sid = c.get('/sesion/').json()['id']
        ruta = '/sistema/configuracion/usuarios/usuario/90/password/'
        self.assertEqual(c.get(ruta).status_code, 200)
        r = c.post(ruta, {'password1': self.nueva, 'password2': self.nueva},
                   HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value)
        self.assertEqual(r.status_code, 302, r.content)
        self.assertFalse(Sesion.objects.using('central').get(token_jti=sid).activa)
        self.assertEqual(c.get('/sesion/').status_code, 401)

    def test_cierre_y_cambio_en_punto_motor_no_afectan_la_fragua(self):
        fragua, _ = self.entrar(self.fragua)
        motor, tokens = self.entrar(self.motor)
        r = self.api(self.motor, tokens['access']).post('/api/v1/auth/logout/', {}, format='json')
        self.assertEqual(r.status_code, 200)
        self.comprobar_revocada(self.motor, tokens, motor)
        motor, tokens = self.entrar(self.motor)
        self.assertEqual(self.cambiar(self.motor, tokens).status_code, 200)
        self.comprobar_revocada(self.motor, tokens, motor)
        self.assertEqual(fragua.get('/sesion/').status_code, 200)
