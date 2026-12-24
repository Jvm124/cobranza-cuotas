from django.contrib import admin
from django.shortcuts import render

from .models import Estudiante


def lista_estudiantes(request):
    contexto = admin.site.each_context(request)
    contexto['title'] = 'Estudiantes'
    contexto['estudiantes'] = Estudiante.objects.order_by('apellidos', 'nombres')
    return render(request, 'cobranza/estudiantes.html', contexto)