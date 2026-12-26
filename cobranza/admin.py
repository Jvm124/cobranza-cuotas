from django.contrib import admin

from .forms import CalendarioFormSet
from .models import CALENDARIO_COMPLETO, Ciclo, CuotaCiclo, Estudiante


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
