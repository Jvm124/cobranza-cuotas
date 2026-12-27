from collections import Counter

from django.contrib.auth.decorators import permission_required
from django.shortcuts import get_object_or_404, redirect

from cobranza.views import ejecutar, mostrar

from . import consultas, servicios
from .forms import ConciliarForm
from .models import Conciliacion


@permission_required('conciliacion.add_conciliacion', raise_exception=True)
def conciliar(request):
    formulario = ConciliarForm(request.POST or None, request.FILES or None)
    conciliacion = ejecutar(formulario, servicios.conciliar, usuario=request.user)
    if conciliacion:
        return redirect('conciliacion', conciliacion.pk)
    return mostrar(
        request,
        'conciliacion/conciliar.html',
        'Conciliar con el banco',
        formulario=formulario,
        anteriores=Conciliacion.objects.select_related('hecha_por').order_by('-pk'),
    )


@permission_required('conciliacion.view_conciliacion', raise_exception=True)
def resultado(request, pk):
    conciliacion = get_object_or_404(Conciliacion, pk=pk)
    todos = 'todos' in request.GET
    filas = consultas.comparar(conciliacion)
    return mostrar(
        request,
        'conciliacion/resultado.html',
        'Resultado de la conciliación',
        conciliacion=conciliacion,
        resumen=sorted(Counter(fila.resultado for fila in filas).items()),
        filas=[fila for fila in filas if todos or fila.resultado != 'Coincide'],
        todos=todos,
    )
