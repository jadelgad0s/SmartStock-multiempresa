#!/usr/bin/env bash
set -euo pipefail
export DJANGO_SETTINGS_MODULE=esquema_multiempresa.production
python -m pip install -r requirements.txt
python manage.py check
python manage.py verificar_configuracion_sms
python manage.py collectstatic --noinput
