# Límites de acceso de SmartStock

Los POST de autenticación se controlan en el servidor antes de ejecutar la vista. El contador por IP es común al portal central, los subdominios empresariales y los accesos web/API, incluido el login del administrador técnico. Estar autenticado no elimina estos límites.

| Operación | Límite |
| --- | --- |
| Inicio de sesión, cualquier cuenta | 20 solicitudes por minuto e IP |
| Inicio de sesión, mismo correo e IP | 10 solicitudes por 5 minutos |
| Solicitud de recuperación | 5 solicitudes por 15 minutos e IP |
| Restablecer o cambiar contraseña | 10 solicitudes por 15 minutos e IP, compartidas entre ambas operaciones |
| Renovación de tokens | 60 solicitudes por minuto e IP |

Se cuentan las solicitudes permitidas, tanto válidas como inválidas. Las ventanas son fijas: al comenzar la siguiente ventana se renueva el cupo. Las operaciones tienen contadores independientes. Visitar formularios, consultar inventario o comprobar la sesión no consume estos cupos.

Se conserva el bloqueo de cuenta existente tras 5 contraseñas incorrectas durante 15 minutos, aunque cambie la IP. Además, una misma dirección de correo puede solicitar un envío de recuperación cada 120 segundos, compartido entre central y empresas. La confirmación de recuperación es igual para cuentas existentes, desconocidas o en espera; el límite general por IP responde 429 en todos los casos.

## Respuesta al superar el límite

La API devuelve HTTP 429, `Retry-After` en segundos y el formato habitual `success`, `mensaje`, `errores`, más `retry_after`. Los formularios muestran una página de espera. Las respuestas no se almacenan en caché del navegador. Un 429 al renovar credenciales no revoca los tokens ni borra la sesión del navegador.

## IP y proxies

`SS_AUTH_TRUSTED_PROXY_COUNT` indica cuántos proxies confiables hay delante de Django. Vale 0 en ejecución local y 1 en el perfil de Render. Con 0 se ignoran `X-Forwarded-For` y `CF-Connecting-IP`; con proxies se cuenta desde la derecha de `X-Forwarded-For`. No se toma la primera IP enviada por el cliente. IPv6 se normaliza y las direcciones IPv4 mapeadas a IPv6 comparten contador con su IPv4.

Al cambiar de proveedor o añadir proxies se debe comprobar la cadena real antes de modificar este valor; una configuración incorrecta puede agrupar usuarios tras una IP o permitir suplantar la identidad del contador. No se confía en `CF-Connecting-IP` sin verificar el proxy de origen.

## Almacenamiento y alcance

El alias de caché `accesos` es independiente de la caché empresarial. Las claves contienen huellas HMAC de las identidades; no almacenan correos, contraseñas o tokens en texto claro. `add` e `incr` evitan perder incrementos por solicitudes simultáneas en el backend actual.

El despliegue actual usa un worker Gunicorn con cuatro hilos y caché LocMem, sin nuevos servicios ni cargos. Los contadores temporales se reinician al reiniciar/desplegar el proceso y pueden perderse si se expulsan de la caché. No son una protección distribuida contra DDoS. Antes de aumentar workers, réplicas o instancias, hay que sustituir `accesos` por un backend compartido con incrementos atómicos y comprobar sus garantías. El bloqueo de cuenta existente permanece en PostgreSQL.

Las IP compartidas (por ejemplo, una oficina) comparten cupo. Si se ajustan valores de `SS_AUTH_LIMITS`, se debe validar el uso normal de varias personas y pestañas. No se requieren migraciones de base de datos.
