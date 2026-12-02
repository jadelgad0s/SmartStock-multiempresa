# Cierre de sesiones y cambio de contraseña

SmartStock vincula cada inicio de sesión con un registro `Sesion` en la base de la empresa correspondiente. La cookie del navegador y los tokens `access`/`refresh` usan la misma familia (`sesion_id`). El servidor comprueba su vigencia; borrar el almacenamiento del navegador por sí solo no concede ni revoca permisos.

| Acción | Resultado |
| --- | --- |
| Cerrar sesión en la web | Revoca la familia actual y elimina la sesión Django. No exige un refresh vigente. |
| POST `/api/v1/auth/logout/` | El access autenticado identifica la familia que se revoca. El refresh es opcional; uno rotado, inválido o de otra familia no impide cerrar ni permite revocar otro dispositivo. |
| Cambiar o restablecer contraseña | Revoca todas las familias de esa cuenta en su base, incluidas las de otros dispositivos. Exige iniciar sesión otra vez. |
| Editar nombre, teléfono u otros datos sin cambiar la clave | Conserva las sesiones. |
| Misma cuenta/ID en otra empresa | Permanece independiente. No se modifican sus credenciales ni sus sesiones. |

El cambio persistido de contraseña y la revocación se ejecutan en una transacción de la misma base desde `Usuario.save()`. Esto cubre API, recuperación por correo, restablecimiento administrativo, formularios del equipo/contacto y Django admin. Si la revocación falla, la contraseña tampoco se confirma. Las modificaciones directas por SQL o `QuerySet.update()` eluden `save()` y no deben usarse para gestionar contraseñas.

Además del sello de contraseña que SimpleJWT comprueba para el access, se comprueba ese sello al validar el refresh. Así un refresh antiguo no emite nuevas credenciales si la contraseña cambió durante una solicitud simultánea. Los refresh rotados conservan la familia: revocarla invalida todas sus variantes. Los tokens sin una familia revocable ya no se aceptan; la ventana de transición del despliegue anterior terminó.

El cierre estándar de Django (incluido el administrador técnico) comparte la revocación mediante `user_logged_out`. La cookie de Django también queda invalidada por el cambio de contraseña. Los formularios propios del equipo y contacto llevan al inicio con una confirmación de cambio. El cliente elimina las credenciales locales cuando el servidor muestra el formulario sin sesión autenticada; conserva el tema de visualización. Las otras pestañas/dispositivos detectan la revocación al volver a consultar el servidor, al recuperar el foco o durante su comprobación periódica. Una página que ya estaba abierta puede conservar su contenido hasta esa comprobación, pero no puede efectuar nuevas operaciones autenticadas.

El cierre explícito desde el aviso utiliza el formulario con CSRF y espera la navegación de la respuesta. En una desconexión no es posible confirmar un cierre remoto; la caducidad por inactividad continúa aplicándose en el servidor. No se requieren migraciones ni servicios adicionales.

## Verificación aislada

`esquema_multiempresa.pruebas_revocacion` prueba cierres con refresh ausente, rotado o inválido; reutilización de cookies y tokens; preservación de otro dispositivo al cerrar una familia; cambio y recuperación de contraseña; independencia de empresas; reversión transaccional y tokens heredados. `pruebas_sesiones` conserva las comprobaciones de inactividad.

```bash
python manage.py test esquema_multiempresa.pruebas_revocacion esquema_multiempresa.pruebas_sesiones --settings=esquema_multiempresa.testing --noinput
```

Los escenarios usan cuentas y bases desechables. No requieren contraseñas reales ni cambiar cuentas de producción.
