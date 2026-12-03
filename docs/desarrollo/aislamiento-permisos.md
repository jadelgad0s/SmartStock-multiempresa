# Empresa, roles y autorizaciones de soporte

La empresa de una petición se resuelve por su host antes de abrir la sesión. El router selecciona su base. Los tokens incorporan la identidad empresarial y las cookies usan una firma de sesión específica del ámbito. Los parámetros `empresa`, `alias_bd`, `database` o un ID recibido del navegador no autorizan a cambiar ese ámbito.

## Descarga de archivos privados

El endpoint `/media/` exige una sesión vigente, una cuenta y un rol habilitados y que la cuenta pertenezca a la base de la empresa del host. Comprueba los permisos antes de abrir el almacenamiento.

| Ruta del archivo | Autorización |
| --- | --- |
| `productos/` | Acceso de administrador de empresa o permiso `ver_producto`, con cuenta y rol habilitados. |
| `reportes/` | Permisos `ver_reportes` y `exportar_reportes`, como la descarga de reportes por API. |
| Otro prefijo | No se publica; responde 404. |

GET y HEAD aplican las mismas restricciones. Las rutas absolutas, los segmentos `..`, los separadores de Windows y los caracteres nulos se rechazan antes de clasificar o abrir el archivo. Así `productos/../reportes/archivo.csv` no permite usar los permisos del catálogo para obtener un reporte.

El backend local almacena por empresa. El backend S3 usa `empresas/<alias>`; las pruebas con respuestas simuladas de S3 comprueban que la misma ruta relativa produce claves distintas. No se publican URLs directas del bucket desde `url()`. La configuración efectiva de acceso público/ACL del proveedor debe comprobarse por separado: esta revisión no consultó buckets reales.

## Reportes y soporte

- Administradores y roles con los permisos correspondientes pueden consultar/exportar; ver reportes no concede exportación. Un operador no accede a reportes por conocer la URL.
- Los reportes consultados, el CSV y el documento para impresión usan la base seleccionada por el host, incluso si la petición incluye parámetros de otra empresa.
- Cada petición de soporte comprueba técnico, empresa, atención abierta, perfil, aprobación, alcances y vencimiento. Exportar exige una autorización adicional a la lectura.
- Revocar o vencer el permiso, cerrar la atención o reasignarla bloquea la reutilización de sus URLs. La autorización de una empresa no sirve para otra atención o empresa.
- El portal central no ofrece `/media/` ni obtiene permisos empresariales por añadir `empresa` o `atencion` a una URL.

Estas comprobaciones afectan a las nuevas solicitudes. No retiran archivos ya descargados ni cancelan una respuesta que ya comenzó a enviarse.

## Validación

Se añadieron 15 pruebas en `esquema_multiempresa.pruebas_aislamiento`, con dos empresas, IDs y nombres de archivo coincidentes, roles reales, cookies y tokens de prueba. Antes de la corrección, cinco comprobaciones fallaban: archivos con cuenta/rol deshabilitado, permiso de catálogo retirado, reportes descargables sin autorización y rutas con traversal.

Después de corregirlo pasaron las pruebas nuevas y las suites de soporte, aislamiento web, archivos S3 simulados, acceso público, reportes y roles: 113 pruebas, una omitida por necesitar PostgreSQL para su escenario concurrente. Una comprobación separada de build con subprocesos no se ejecutó porque el entorno de esta revisión prohíbe crear procesos; queda fuera de este resultado. La revisión es acotada a estas fronteras y no representa una auditoría completa del sistema.

La validación ejecutó el código en un entorno local sin red externa, con fuente y dependencias de solo lectura, entorno vacío salvo valores de prueba y un directorio temporal limitado a 128 MiB. Se impidió crear procesos/hilos y se limitaron CPU (60 s), tiempo real (90 s), memoria (1,5 GiB), archivos (16 MiB) y descriptores (128). Las bases y los archivos usados fueron desechables. No se consultaron identidades, archivos, servicios ni datos de producción.

Para repetir las pruebas funcionales en un entorno aislado equivalente:

```bash
python manage.py test esquema_multiempresa.pruebas_aislamiento esquema_multiempresa.pruebas_soporte esquema_multiempresa.pruebas_web esquema_multiempresa.pruebas_produccion.ArchivosExternosTests esquema_multiempresa.pruebas_produccion.AccesoPublicoTests --settings=esquema_multiempresa.testing --noinput
python manage.py test apps.productos.test_reportes apps.usuarios.test_inicio_por_rol --settings=config.settings.testing --noinput
```

La corrección no cambia tablas ni requiere migraciones o servicios adicionales.
