from django.contrib import admin, messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render

from . import servicios
from .forms import CancelarInscripcionForm, InscribirForm
from .models import Ciclo, Estudiante, Matricula


def mostrar(request, plantilla, titulo, **datos):
    """Dibuja una pantalla propia con el marco del panel."""
    contexto = {**admin.site.each_context(request), 'title': titulo, **datos}
    return render(request, plantilla, contexto)


def lista_estudiantes(request):
    estudiantes = Estudiante.objects.order_by('apellidos', 'nombres')
    return mostrar(request, 'cobranza/estudiantes.html', 'Estudiantes', estudiantes=estudiantes)


@permission_required('cobranza.add_matricula', raise_exception=True)
def inscribir(request):
    # Al abrir la página (GET) no llega nada y el formulario sale en blanco.
    formulario = InscribirForm(request.POST or None)
    if formulario.is_valid():
        try:
            matricula = servicios.inscribir(**formulario.cleaned_data, usuario=request.user)
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            messages.success(request, f'Se inscribió a {matricula}')
            return redirect('admin:cobranza_matricula_change', matricula.pk)
    return mostrar(
        request,
        'cobranza/inscribir.html',
        'Inscribir',
        formulario=formulario,
        hay_ciclos=Ciclo.objects.exists(),
    )


@permission_required('cobranza.change_matricula', raise_exception=True)
def cancelar_inscripcion(request, pk):
    matricula = get_object_or_404(Matricula, pk=pk)
    formulario = CancelarInscripcionForm(request.POST or None)
    if formulario.is_valid():
        try:
            servicios.cancelar_inscripcion(
                matricula, **formulario.cleaned_data, usuario=request.user
            )
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            messages.success(request, f'Se canceló la inscripción de {matricula}')
            return redirect('admin:cobranza_matricula_change', pk)
    return mostrar(
        request,
        'cobranza/cancelar_inscripcion.html',
        'Cancelar inscripción',
        formulario=formulario,
        matricula=matricula,
    )
