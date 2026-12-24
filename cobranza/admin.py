from django.contrib import admin

from .models import Estudiante


@admin.register(Estudiante)
class EstudianteAdmin(admin.ModelAdmin):
    list_display = ['documento', 'nombres', 'apellidos']
    search_fields = ['documento', 'nombres', 'apellidos']
    ordering = ['apellidos', 'nombres']