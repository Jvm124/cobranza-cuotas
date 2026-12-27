from django.contrib import admin
from django.utils import timezone

from . import consultas
from .forms import CalendarioFormSet
from .models import (
    CALENDARIO_COMPLETO,
    Ciclo,
    Cuota,
    CuotaCiclo,
    EstadoMatricula,
    EstadoPago,
    Estudiante,
    Matricula,
    Pago,
)


@admin.register(Estudiante)
class EstudianteAdmin(admin.ModelAdmin):
    list_display = ['documento', 'nombres', 'apellidos']
    search_fields = ['documento', 'nombres', 'apellidos']
    ordering = ['apellidos', 'nombres']


class CuotaCicloInline(admin.TabularInline):
    model = CuotaCiclo
    formset = CalendarioFormSet
    extra = len(CALENDARIO_COMPLETO)
    max_num = len(CALENDARIO_COMPLETO)
    can_delete = False
    ordering = ['-modalidad', 'numero']


@admin.register(Ciclo)
class CicloAdmin(admin.ModelAdmin):
    list_display = ['nombre', 'mora_por_dia']
    ordering = ['-nombre']
    inlines = [CuotaCicloInline]

    def get_formset_kwargs(self, request, obj, inline, prefix):
        argumentos = super().get_formset_kwargs(request, obj, inline, prefix)
        argumentos['initial'] = [
            {'modalidad': modalidad, 'numero': numero} for modalidad, numero in CALENDARIO_COMPLETO
        ]
        return argumentos

    def has_change_permission(self, request, obj=None):
        """RN-13: un ciclo con inscritos solo se puede ver."""
        if obj and obj.tiene_inscritos():
            return False
        return super().has_change_permission(request, obj)

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if obj and obj.tiene_inscritos():
            fieldsets[0][1]['description'] = (
                'Este ciclo ya tiene inscritos: su calendario y su mora no se pueden cambiar'
            )
        return fieldsets


def quien(campo):
    """Muestra a la persona sin enlace a su cuenta, que el analista no puede abrir."""

    @admin.display(description=campo.replace('_', ' '))
    def nombre(registro):
        return getattr(registro, campo)

    return nombre


class SoloLecturaAdmin(admin.ModelAdmin):
    """Para lo que solo cambia con servicios.py. Ni el superusuario lo edita en el panel."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class CuotaInline(admin.TabularInline):
    model = Cuota
    ordering = ['numero']
    fields = ['numero', 'vencimiento', 'monto', 'pagado', 'saldo']
    readonly_fields = ['pagado', 'saldo']

    def get_queryset(self, request):
        return super().get_queryset(request).con_saldo()

    def pagado(self, cuota):
        return cuota.pagado

    def saldo(self, cuota):
        return cuota.saldo


@admin.register(Matricula)
class MatriculaAdmin(SoloLecturaAdmin):
    list_display = ['estudiante', 'ciclo', 'modalidad', 'estado', 'inscrita_el']
    list_filter = ['ciclo', 'modalidad', 'estado']
    list_select_related = ['estudiante', 'ciclo']
    search_fields = ['estudiante__documento', 'estudiante__nombres', 'estudiante__apellidos']
    ordering = ['-inscrita_el']
    inlines = [CuotaInline]

    def get_fields(self, request, obj=None):
        campos = ['estudiante', 'ciclo', 'modalidad', 'estado']
        campos += ['mora_pendiente', quien('inscrita_por'), 'inscrita_el']
        if obj and obj.motivo_fuera_de_fecha:
            campos += ['motivo_fuera_de_fecha']
        if obj and obj.estado == EstadoMatricula.CANCELADA:
            campos += [quien('cancelada_por'), 'cancelada_el', 'motivo_cancelacion']
        if obj and obj.estado == EstadoMatricula.RETIRADA:
            campos += ['fecha_retiro', quien('retiro_anotado_por'), 'retiro_anotado_el']
        return campos

    def mora_pendiente(self, matricula):
        mora = consultas.mora_pendiente(matricula, timezone.localdate())
        return f'S/ {mora:.2f}'


@admin.register(Pago)
class PagoAdmin(SoloLecturaAdmin):
    list_display = [
        'operacion',
        'cuota',
        'fecha',
        'monto',
        'a_mora',
        'por_devolver',
        'devuelto',
        'estado',
    ]
    list_filter = ['estado', 'fecha']
    list_select_related = ['cuota__matricula__estudiante', 'cuota__matricula__ciclo']
    search_fields = [
        'operacion',
        'cuota__matricula__estudiante__documento',
        'cuota__matricula__estudiante__nombres',
        'cuota__matricula__estudiante__apellidos',
    ]
    ordering = ['-fecha', '-pk']

    def get_fields(self, request, obj=None):
        campos = ['cuota', 'operacion', 'fecha', 'monto', 'a_mora', 'por_devolver', 'devuelto']
        campos += ['estado', quien('registrado_por'), 'registrado_el']
        if obj and obj.devuelto:
            campos += [quien('devuelto_por'), 'devuelto_el']
        if obj and obj.estado == EstadoPago.ANULADO:
            campos += [quien('anulado_por'), 'anulado_el', 'motivo_anulacion']
        return campos
