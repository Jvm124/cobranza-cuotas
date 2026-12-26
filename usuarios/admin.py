from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import Group

from .forms import CuentaForm, CuentaNuevaForm
from .models import Usuario

# Los roles se definen en roles.py: en el panel solo se elige uno para cada cuenta.
admin.site.unregister(Group)


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    """Una cuenta se crea o se suspende, pero no se borra. Así queda quién hizo cada cosa."""

    form = CuentaForm
    fieldsets = [
        (
            None,
            {
                'fields': [
                    'username',
                    'password',
                    'first_name',
                    'last_name',
                    'rol',
                    'is_active',
                    'last_login',
                ]
            },
        ),
    ]
    add_form = CuentaNuevaForm
    add_form_template = None
    add_fieldsets = [
        (
            None,
            {
                'fields': [
                    'username',
                    'first_name',
                    'last_name',
                    'rol',
                    'password1',
                    'password2',
                ]
            },
        ),
    ]
    list_display = ['username', 'first_name', 'last_name', 'rol', 'is_active']
    list_filter = ['is_active']
    search_fields = ['username', 'first_name', 'last_name']

    @admin.display(description='Rol')
    def rol(self, usuario):
        if usuario.is_superuser:
            return 'Superusuario'
        return ', '.join(rol.name for rol in usuario.groups.all())

    def get_queryset(self, request):
        """Administración no ve a los superusuarios, y por eso tampoco les cambia la clave."""
        usuarios = super().get_queryset(request).prefetch_related('groups')
        if request.user.is_superuser:
            return usuarios
        return usuarios.filter(is_superuser=False)

    def get_readonly_fields(self, request, obj=None):
        """Nadie se suspende ni se cambia el rol a sí mismo. Un superusuario no tiene rol."""
        if obj == request.user:
            return ['last_login', 'rol', 'is_active']
        if obj and obj.is_superuser:
            return ['last_login', 'rol']
        return ['last_login']

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        obj.is_staff = True  # sin esto, la cuenta no entra al panel
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        if 'rol' in form.cleaned_data:
            form.instance.groups.set([form.cleaned_data['rol']])
