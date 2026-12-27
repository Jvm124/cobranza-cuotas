"""Los dos roles y lo que puede hacer cada uno. Se aplican solos al terminar migrate."""

from django.contrib.auth.models import Group, Permission
from django.db.models import Q

ANALISTA = [
    'cobranza.view_estudiante',
    'cobranza.add_estudiante',
    'cobranza.change_estudiante',
    'cobranza.view_ciclo',
    'cobranza.view_cuotaciclo',
    'cobranza.view_matricula',
    'cobranza.add_matricula',  # inscribir
    'cobranza.change_matricula',  # cancelar una inscripción y retirar
    'cobranza.view_cuota',
    'cobranza.view_pago',
    'cobranza.add_pago',
    'cobranza.change_pago',  # anular
    'conciliacion.add_conciliacion',
    'conciliacion.view_conciliacion',
]

ADMINISTRACION = [
    *ANALISTA,
    'cobranza.delete_estudiante',
    'cobranza.add_ciclo',
    'cobranza.change_ciclo',
    'cobranza.delete_ciclo',
    'cobranza.add_cuotaciclo',
    'cobranza.change_cuotaciclo',
    'cobranza.inscribir_fuera_de_fecha',
    'cobranza.cerrar_matricula',
    'cobranza.devolver',
    'usuarios.view_usuario',
    'usuarios.add_usuario',
    'usuarios.change_usuario',
]

ROLES = {'Administración': ADMINISTRACION, 'Analista': ANALISTA}


def aplicar_roles(**kwargs):
    """Crea los roles que falten y deja a cada uno con los permisos de su lista."""
    for nombre, permisos in ROLES.items():
        de_la_lista = Q()
        for permiso in permisos:
            app, codigo = permiso.split('.')
            de_la_lista |= Q(content_type__app_label=app, codename=codigo)
        rol, _ = Group.objects.get_or_create(name=nombre)
        rol.permissions.set(Permission.objects.filter(de_la_lista))
