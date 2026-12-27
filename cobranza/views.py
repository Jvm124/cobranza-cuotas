from django.contrib import admin, messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from . import consultas, servicios
from .excel import libro_de_deudas
from .forms import (
    CerrarMatriculaForm,
    DevolverForm,
    InscribirForm,
    MotivoForm,
    RegistrarPagoForm,
    RetirarForm,
)
from .models import Ciclo, EstadoMatricula, Estudiante, Matricula, Pago


def mostrar(request, plantilla, titulo, **datos):
    """Dibuja una pantalla propia con el marco del panel."""
    contexto = {**admin.site.each_context(request), 'title': titulo, **datos}
    return render(request, plantilla, contexto)


def ejecutar(formulario, accion, **datos):
    """Corre la acción si el formulario está bien. Si falla una regla, muestra su mensaje."""
    if not formulario.is_valid():
        return None
    try:
        return accion(**formulario.cleaned_data, **datos)
    except ValidationError as error:
        formulario.add_error(None, error)
        return None


@permission_required('cobranza.view_estudiante', raise_exception=True)
def lista_estudiantes(request):
    estudiantes = Estudiante.objects.order_by('apellidos', 'nombres')
    return mostrar(request, 'cobranza/estudiantes.html', 'Estudiantes', estudiantes=estudiantes)


@permission_required('cobranza.add_matricula', raise_exception=True)
def inscribir(request):
    # Al abrir la página (GET) no llega nada y el formulario sale en blanco.
    formulario = InscribirForm(request.POST or None)
    matricula = ejecutar(formulario, servicios.inscribir, usuario=request.user)
    if matricula:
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
    formulario = MotivoForm(request.POST or None)
    if ejecutar(
        formulario, servicios.cancelar_inscripcion, matricula=matricula, usuario=request.user
    ):
        messages.success(request, f'Se canceló la inscripción de {matricula}')
        return redirect('admin:cobranza_matricula_change', pk)
    return mostrar(
        request,
        'cobranza/cancelar_inscripcion.html',
        'Cancelar inscripción',
        formulario=formulario,
        matricula=matricula,
    )


@permission_required('cobranza.change_matricula', raise_exception=True)
def retirar(request, pk):
    matricula = get_object_or_404(Matricula, pk=pk)
    formulario = RetirarForm(request.POST or None)
    if ejecutar(formulario, servicios.retirar, matricula=matricula, usuario=request.user):
        messages.success(request, f'Se retiró a {matricula}')
        return redirect('admin:cobranza_matricula_change', pk)
    return mostrar(
        request,
        'cobranza/retirar.html',
        'Retirar',
        formulario=formulario,
        matricula=matricula,
    )


@permission_required('cobranza.cerrar_matricula', raise_exception=True)
def cerrar_matricula(request):
    formulario = CerrarMatriculaForm(request.POST or None)
    canceladas = ejecutar(formulario, servicios.cerrar_matricula, usuario=request.user)
    if canceladas:
        ciclo = formulario.cleaned_data['ciclo']
        messages.success(
            request,
            f'Se cerró la matrícula del ciclo {ciclo}. '
            f'Inscripciones canceladas: {len(canceladas)}',
        )
        filtro = {'ciclo__id__exact': ciclo.pk, 'estado__exact': EstadoMatricula.CANCELADA}
        return redirect(reverse('admin:cobranza_matricula_changelist', query=filtro))
    return mostrar(
        request, 'cobranza/cerrar_matricula.html', 'Cerrar la matrícula', formulario=formulario
    )


@permission_required('cobranza.add_pago', raise_exception=True)
def registrar_pago(request, pk):
    matricula = get_object_or_404(Matricula, pk=pk)
    formulario = RegistrarPagoForm(matricula, request.POST or None)
    pago = ejecutar(formulario, servicios.registrar_pago, usuario=request.user)
    if pago:
        mensaje = f'Se anotó el pago de S/ {pago.monto:.2f} en la cuota {pago.cuota.numero}'
        if pago.a_mora:
            mensaje += f'. S/ {pago.a_mora:.2f} fueron a la mora'
        if pago.por_devolver:
            mensaje += f'. Quedan S/ {pago.por_devolver:.2f} por devolver'
        messages.success(request, mensaje)
        return redirect('admin:cobranza_matricula_change', pk)
    return mostrar(
        request,
        'cobranza/registrar_pago.html',
        'Registrar pago',
        formulario=formulario,
        matricula=matricula,
        mora=consultas.mora_pendiente(matricula, timezone.localdate()),
    )


@permission_required('cobranza.change_pago', raise_exception=True)
def anular_pago(request, pk):
    pago = get_object_or_404(Pago, pk=pk)
    formulario = MotivoForm(request.POST or None)
    if ejecutar(formulario, servicios.anular_pago, pago=pago, usuario=request.user):
        messages.success(request, f'Se anuló el pago con la operación {pago.operacion}')
        return redirect('admin:cobranza_matricula_change', pago.cuota.matricula_id)
    return mostrar(
        request,
        'cobranza/anular_pago.html',
        'Anular pago',
        formulario=formulario,
        pago=pago,
    )


@permission_required('cobranza.devolver', raise_exception=True)
def devoluciones(request):
    pagos = Pago.objects.sin_devolver().order_by('fecha', 'pk')
    pagos = pagos.select_related('cuota__matricula__estudiante', 'cuota__matricula__ciclo')
    return mostrar(request, 'cobranza/devoluciones.html', 'Dinero por devolver', pagos=pagos)


@permission_required('cobranza.devolver', raise_exception=True)
def devolver(request, pk):
    pago = get_object_or_404(Pago, pk=pk)
    estudiante = pago.cuota.matricula.estudiante
    formulario = DevolverForm(request.POST or None, initial={'monto': pago.falta_devolver()})
    if ejecutar(formulario, servicios.devolver, pago=pago, usuario=request.user):
        monto = formulario.cleaned_data['monto']
        messages.success(request, f'Se marcaron S/ {monto:.2f} como devueltos a {estudiante}')
        return redirect('devoluciones')
    return mostrar(
        request,
        'cobranza/devolver.html',
        'Marcar como devuelto',
        formulario=formulario,
        pago=pago,
        estudiante=estudiante,
    )


@permission_required('cobranza.view_cuota', raise_exception=True)
def deudas(request):
    todos = 'todos' in request.GET
    filas = consultas.deudas(timezone.localdate(), todos)
    return mostrar(request, 'cobranza/deudas.html', 'Deudas', filas=filas, todos=todos)


@permission_required('cobranza.view_cuota', raise_exception=True)
def deudas_excel(request):
    hoy = timezone.localdate()
    libro = libro_de_deudas(consultas.deudas(hoy, 'todos' in request.GET))
    respuesta = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': f'attachment; filename="deudas-{hoy}.xlsx"'},
    )
    libro.save(respuesta)
    return respuesta
