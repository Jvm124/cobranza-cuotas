from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet
from django.utils.text import get_text_list

from .models import CALENDARIO_COMPLETO, Modalidad


class CalendarioFormSet(BaseInlineFormSet):
    """RN-13: el calendario está completo y sus cuotas vencen en orden."""

    def clean(self):
        super().clean()
        if any(self.errors):
            return

        vencimientos = {}
        for fila in self.forms:
            if fila.cleaned_data:
                cuota = (fila.cleaned_data['modalidad'], fila.cleaned_data['numero'])
                vencimientos[cuota] = fila.cleaned_data['vencimiento']

        errores = cuotas_que_faltan(vencimientos) or cuotas_en_desorden(vencimientos)
        if errores:
            raise ValidationError(errores)


def cuotas_que_faltan(vencimientos):
    errores = []
    for modalidad in Modalidad:
        faltan = [
            str(numero)
            for pedida, numero in CALENDARIO_COMPLETO
            if pedida == modalidad and (pedida, numero) not in vencimientos
        ]
        if faltan:
            inicio = 'Falta la cuota' if len(faltan) == 1 else 'Faltan las cuotas'
            numeros = get_text_list(faltan, 'y')
            errores.append(f'{inicio} {numeros} de la modalidad {modalidad.label.lower()}')
    return errores


def cuotas_en_desorden(vencimientos):
    errores = []
    for modalidad, numero in CALENDARIO_COMPLETO:
        if numero > 1 and vencimientos[modalidad, numero] <= vencimientos[modalidad, numero - 1]:
            errores.append(f'La cuota {numero} debe vencer después de la cuota {numero - 1}')
    return errores
