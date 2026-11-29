# Configuración y dependencias

SmartStock utiliza un único archivo privado `.env` por instalación y un único `requirements.txt` para las dependencias Python. `.env.example` es la plantilla pública y no contiene credenciales reales.

## Primera instalación

Desde CMD, junto a `manage.py`, crea la configuración solo si todavía no existe.

```bat
if not exist .env copy .env.example .env
```

Para Docker, la plantilla permite iniciar la demostración local. Compose lee `.env` automáticamente.

```bash
docker compose up --build -d --wait
```

Para ejecutar desde Python, activa el entorno virtual y utiliza siempre el mismo archivo de dependencias.

```bat
python -m pip install -r requirements.txt
```

| Entorno | Configuración utilizada |
| --- | --- |
| Docker local | SECRET_KEY, POSTGRES_PASSWORD, SS_DOCKER_DEMO_PASSWORD y SMARTSTOCK_PORT. |
| Python con Neon de pruebas | SECRET_KEY y SS_PRUEBAS_CENTRAL_URL. El perfil sigue validando la rama autorizada. |
| Render multiempresa | Las tres SS_*_DATABASE_URL, la configuración S3 y las demás variables de producción. Se gestionan en Environment. |

Las variables del sistema tienen prioridad sobre `.env`. Los perfiles Django continúan indicando qué entorno se ejecuta. Las claves de Neon presentes en el archivo no se entregan al contenedor de demostración: Compose pasa al servicio web solamente las variables declaradas en su configuración.

## Actualizar una configuración anterior

Si ya existe `.env`, conserva sus valores y edítalo; copiar la plantilla encima reemplazaría tu configuración. Agrega solo las variables que faltan para la forma de ejecución que utilizas.

| Archivo privado anterior | Valores que se trasladan al `.env` de esa instalación |
| --- | --- |
| .env.multiempresa.local | SS_PRUEBAS_CENTRAL_URL. |
| .env.docker.local | SECRET_KEY, POSTGRES_PASSWORD, SS_DOCKER_DEMO_PASSWORD y SMARTSTOCK_PORT del entorno Docker existente. |

Conserva la clave y la contraseña de la instalación que estás actualizando. Si dos instalaciones anteriores utilizan claves diferentes, mantén un clon y un `.env` para cada instalación. Comprueba accesos y datos antes de retirar los archivos privados anteriores. No se requiere volver a crear las bases ni los volúmenes.

En GitHub quedan únicamente `.env.example` y `requirements.txt`. `.env` y las demás variantes privadas están excluidas de Git y de la imagen Docker. En Render se mantienen las variables privadas del servicio; esta organización no requiere copiarlas al repositorio.

## Dependencias por sistema

`requirements.txt` reúne el servidor, las integraciones y las pruebas Python. `gunicorn` se instala fuera de Windows. `pywebview` y `pyinstaller` se instalan solamente en Windows, donde se ejecuta y compila la aplicación de escritorio. Los scripts de Render, Docker y escritorio utilizan el mismo archivo.

Los requisitos propios de Node para pruebas JavaScript se gestionan en `tests/js/package.json`. No son dependencias Python.

Las guías de [Docker](docker.md), [Python y Neon](multiempresa.md), [Render](produccion-render.md) y [escritorio](escritorio.md) detallan los pasos de cada entorno.
