"""Códigos internos idempotentes, etiquetas de lectura y permisos reales."""
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from apps.core.models import Auditoria
from apps.usuarios.models import Permiso, Rol, Usuario
from .models import CodigoBarra, Producto, StockBodega

ROOT = '/api/v1/productos/'


class EtiquetasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        editar = Rol.objects.create(nombre='Catálogo', codigo='encargado_bodega')
        leer = Rol.objects.create(nombre='Lectura', codigo='operador')
        for permiso in ('ver_producto', 'editar_producto', 'crear_producto'):
            p = Permiso.objects.create(codigo=permiso, nombre=permiso, modulo='productos')
            editar.permisos.add(p)
            if permiso == 'ver_producto':
                leer.permisos.add(p)
        cls.editor = Usuario.objects.create_user(email='editor@example.invalid', rol=editar)
        cls.lector = Usuario.objects.create_user(email='lector@example.invalid', rol=leer)
        cls.producto = Producto.objects.create(sku='SIN-CODIGO', nombre='Sin código')
        cls.otro = Producto.objects.create(sku='CON-CODIGO', nombre='Con códigos', activo=False)
        cls.codigo = CodigoBarra.objects.create(producto=cls.otro, codigo='LFD000048', es_principal=True)
        CodigoBarra.objects.create(producto=cls.otro, codigo='https://smartstock.example/p/2', tipo='QR')

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.editor)

    def crear(self, producto=None):
        return self.client.post(ROOT + str((producto or self.producto).pk) + '/codigo-interno/', {}, format='json')

    def test_generacion_repetida_conserva_identidad_y_no_toca_stock(self):
        primero = self.crear()
        segundo = self.crear()
        self.assertEqual(primero.status_code, 200, primero.data)
        self.assertEqual(primero.data['data'], segundo.data['data'])
        self.assertRegex(primero.data['data']['codigo'], r'^SS-[A-F0-9]{12}$')
        self.assertTrue(primero.data['data']['es_principal'])
        self.assertEqual(self.producto.codigos_barra.count(), 1)
        self.assertEqual(StockBodega.objects.count(), 0)
        self.assertEqual(Auditoria.objects.filter(modelo='Producto').count(), 1)

    def test_conserva_todos_los_codigos_existentes(self):
        antes = list(self.otro.codigos_barra.values())
        self.assertEqual(self.crear(self.otro).data['data']['codigo'], 'LFD000048')
        self.assertEqual(list(self.otro.codigos_barra.values()), antes)

    def test_reintenta_colision_sin_modificar_otro_producto(self):
        self.codigo.codigo = 'SS-' + 'A' * 12
        self.codigo.save()
        with patch('apps.productos.codigos_internos.uuid4', side_effect=[SimpleNamespace(hex='a' * 32), SimpleNamespace(hex='b' * 32)]):
            r = self.crear()
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['data']['codigo'], 'SS-' + 'B' * 12)
        self.codigo.refresh_from_db()
        self.assertTrue(self.codigo.es_principal)

    def test_fallo_de_auditoria_revierte_alta(self):
        with patch('apps.productos.views.registrar_auditoria', side_effect=RuntimeError('simulado')):
            with self.assertRaises(RuntimeError):
                self.crear()
        self.assertFalse(self.producto.codigos_barra.exists())

    def test_alta_nueva_genera_solo_si_es_solicitado_y_no_hay_codigos(self):
        for sku, codigos, generar, esperado in [
            ('AUTO', [], True, 1), ('MANUAL', [], False, 0),
            ('FABRICANTE', [{'codigo': '7801234567890', 'tipo': 'BARRA', 'es_principal': True}], True, 1),
        ]:
            r = self.client.post(ROOT, {'sku': sku, 'nombre': sku, 'codigos_barra': codigos, 'generar_codigo_interno': generar}, format='json')
            self.assertEqual(r.status_code, 201, r.data)
            p = Producto.objects.get(sku=sku)
            self.assertEqual(p.codigos_barra.count(), esperado)
            if codigos:
                self.assertEqual(p.codigo_principal, '7801234567890')

    def test_lectura_imprime_pero_no_crea_y_no_envia_sms(self):
        self.client.force_authenticate(self.lector)
        with patch('apps.productos.views.evaluar_alerta_sms') as sms:
            r = self.client.get(ROOT + 'etiquetas/', {'ids': f'{self.otro.pk},{self.producto.pk}'})
            self.assertEqual(r.status_code, 200, r.data)
            self.assertEqual([p['sku'] for p in r.data['data']], ['CON-CODIGO', 'SIN-CODIGO'])
            self.assertEqual(r.data['data'][0]['codigos_barra'][0]['codigo'], 'LFD000048')
            sms.assert_not_called()
        self.assertEqual(self.crear().status_code, 403)
        self.assertFalse(self.producto.codigos_barra.exists())

    def test_ids_invalidos_y_sesion_obligatoria(self):
        for ids in ('', '0', '-1', '1,a', '9' * 5000, ','.join(['1'] * 201), '999999'):
            with self.subTest(ids=ids[:40]):
                self.assertEqual(self.client.get(ROOT + 'etiquetas/', {'ids': ids}).status_code, 400)
        self.client.force_authenticate(None)
        self.assertIn(self.crear().status_code, (401, 403))
        self.assertIn(self.client.get(ROOT + 'etiquetas/', {'ids': self.otro.pk}).status_code, (401, 403))
