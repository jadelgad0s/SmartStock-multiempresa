import mimetypes

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, SuspiciousFileOperation
from django.core.files.storage import default_storage
from django.core.files.utils import validate_file_name
from django.http import FileResponse, Http404
from django.urls import include, path, re_path
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.usuarios.navegacion import cuenta_habilitada, es_administrador
from apps.productos.views_reportes import capacidades as capacidades_reportes

from .login import completar_acceso
from .soporte_empresa import soporte_empresa


@login_required(login_url='/')
@never_cache
@require_safe
def archivo_empresa(request, path):
    empresa = getattr(request, 'empresa', None)
    if (not empresa or request.user._state.db != empresa.alias_bd
            or not cuenta_habilitada(request.user)):
        raise PermissionDenied('Tu cuenta no tiene acceso vigente a estos archivos.')
    try:
        # Validar antes de clasificar evita tratar productos/../reportes como
        # una imagen del catálogo. También se rechazan separadores de Windows.
        validate_file_name(path, allow_relative_path=True)
        if '\\' in path or '\x00' in path:
            raise SuspiciousFileOperation('Ruta de archivo inválida.')
    except SuspiciousFileOperation:
        raise Http404('Archivo no disponible.') from None
    if path.startswith('productos/'):
        permitido = es_administrador(request.user) or request.user.tiene_permiso('ver_producto')
    elif path.startswith('reportes/'):
        permitido = capacidades_reportes(request.user)['exportar']
    else:
        raise Http404('Archivo no disponible.')
    if not permitido:
        raise PermissionDenied('No tienes permiso para descargar este archivo.')
    try:
        archivo = default_storage.open(path, 'rb')
    except (FileNotFoundError, IsADirectoryError, NotADirectoryError, SuspiciousFileOperation):
        raise Http404('Archivo no disponible.') from None
    tipo = mimetypes.guess_type(path)[0] or 'application/octet-stream'
    return FileResponse(archivo, content_type=tipo,
                        as_attachment=not tipo.startswith('image/'), filename=path.rsplit('/', 1)[-1])


urlpatterns = [
    path('soporte/', soporte_empresa, name='soporte_empresa'),
    path('acceder/', completar_acceso, name='completar_acceso'),
    re_path(r'^media/(?P<path>.*)$', archivo_empresa),
    path('', include('config.urls')),
]
