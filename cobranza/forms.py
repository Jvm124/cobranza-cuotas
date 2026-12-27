from django import forms
from django.core.exceptions import ValidationError
from django.utils.text import get_text_list

from .models import CALENDARIO_COMPLETO, Ciclo, Cuota, Estudiante, Modalidad


class FechaInput(forms.DateInput):
    """El calendario del navegador. Solo entiende fechas escritas así: 2027-03-31."""

    input_type = 'date'

    def __init__(self):
        super().__init__(format='%Y-%m-%d')


class InscribirForm(forms.Form):
    # Se escribe el DNI y to_field_name busca al estudiante que lo tiene.
    estudiante = forms.ModelChoiceField(
        Estudiante.objects.all(),
        to_field_name='documento',
        label='DNI del estudiante',
        widget=forms.TextInput(attrs={'maxlength': 8, 'inputmode': 'numeric'}),
        error_messages={
            'invalid_choice': 'No hay un estudiante con ese DNI. Regístralo primero en el panel',
        },
    )
    ciclo = forms.ModelChoiceField(
        Ciclo.objects.order_by('-nombre'),
        empty_label='Elige un ciclo',
    )
    modalidad = forms.ChoiceField(
        choices=Modalidad,
        widget=forms.RadioSelect(attrs={'class': 'radiolist'}),
    )
    motivo = forms.CharField(max_length=200, required=False, widget=forms.HiddenInput)

    def add_error(self, field, error):
        """El motivo solo se muestra cuando hace falta: al inscribir fuera de fecha."""
        super().add_error(field, error)
        if getattr(error, 'code', None) == 'motivo' or self.data.get('motivo'):
            self.fields['motivo'].widget = forms.TextInput({'class': 'vTextField'})


class MotivoForm(forms.Form):
    """Para cancelar una inscripción o anular un pago."""

    # No es obligatorio aquí: si falta, el mensaje lo da la regla de cada modelo.
    motivo = forms.CharField(
        max_length=200,
        required=False,
        widget=forms.TextInput(attrs={'class': 'vTextField', 'required': True}),
    )


class ConfirmarForm(forms.Form):
    """Muestra la casilla `confirmado` cuando el servicio pide confirmar.

    Su valor es lo que la persona vio, y no un «sí»: si eso cambia, vuelve a preguntar.
    """

    def add_error(self, field, error):
        super().add_error(field, error)
        if getattr(error, 'code', None) == 'confirmar':
            self.por_confirmar = error.params
            self.data = self.data.copy()
            self.data.pop('confirmado', None)
            casilla = forms.CheckboxInput({'value': error.params['valor']})
            self.fields['confirmado'].widget = casilla


class CerrarMatriculaForm(ConfirmarForm):
    ciclo = forms.ModelChoiceField(
        Ciclo.objects.order_by('-nombre'),
        empty_label='Elige un ciclo',
    )
    confirmado = forms.CharField(
        label='Cancelarlas todas',
        required=False,
        widget=forms.HiddenInput,
    )


class RetirarForm(forms.Form):
    fecha = forms.DateField(label='Día en que avisó', widget=FechaInput)


class CuotaField(forms.ModelChoiceField):
    def label_from_instance(self, cuota):
        falta = f'faltan S/ {cuota.saldo}' if cuota.saldo else 'completa'
        return f'Cuota {cuota.numero}, vence el {cuota.vencimiento:%d/%m/%Y}: {falta}'


class RegistrarPagoForm(ConfirmarForm):
    cuota = CuotaField(Cuota.objects.none(), empty_label=None)
    operacion = forms.CharField(
        label='Número de operación',
        max_length=20,
        widget=forms.TextInput(attrs={'inputmode': 'numeric'}),
    )
    fecha = forms.DateField(label='Fecha del pago', widget=FechaInput)
    monto = forms.DecimalField(label='Monto en soles', max_digits=7, decimal_places=2)
    confirmado = forms.DecimalField(
        label='Registrar de todos modos',
        required=False,
        widget=forms.HiddenInput,
    )

    def __init__(self, matricula, *args, **kwargs):
        super().__init__(*args, **kwargs)
        cuotas = matricula.cuotas.con_saldo().order_by('numero')
        self.fields['cuota'].queryset = cuotas
        # Si ya no falta ninguna, propone la última: ahí se anota un pago que solo es de mora.
        self.fields['cuota'].initial = cuotas.filter(saldo__gt=0).first() or cuotas.last()


class DevolverForm(forms.Form):
    # El monto que la persona ve en la página. Si cambió, el servicio avisa.
    monto = forms.DecimalField(widget=forms.HiddenInput)


class CalendarioFormSet(forms.BaseInlineFormSet):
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
