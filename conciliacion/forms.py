from django import forms
from django.core.exceptions import ValidationError

from cobranza.forms import FechaInput

from .models import LineaBanco

PESO_MAXIMO = 1024 * 1024  # 1 MB: más de 30 mil depósitos


class ConciliarForm(forms.Form):
    archivo = forms.FileField(
        label='Archivo del banco',
        max_length=255,
        widget=forms.FileInput(attrs={'accept': '.csv'}),
    )
    desde = forms.DateField(widget=FechaInput)
    hasta = forms.DateField(widget=FechaInput)

    def clean_archivo(self):
        """El archivo se lee completo en memoria, y por eso tiene un límite."""
        archivo = self.cleaned_data['archivo']
        if archivo.size > PESO_MAXIMO:
            raise ValidationError('El archivo pesa más de 1 MB: revisa si es el del banco')
        return archivo


class LineaForm(forms.ModelForm):
    """Revisa una fila del archivo igual que si alguien la escribiera en una pantalla."""

    class Meta:
        model = LineaBanco
        fields = ['fecha', 'operacion', 'monto']
        error_messages = {
            'fecha': {
                'required': 'Falta la fecha',
                'invalid': 'La fecha no es válida. Debe ser como 31/03/2027',
            },
            'operacion': {'required': 'Falta la operación'},
            'monto': {
                'required': 'Falta el monto',
                'invalid': 'El monto no es válido. Debe ser como 1200.50',
            },
        }
