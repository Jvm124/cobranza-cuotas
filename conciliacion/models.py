from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from cobranza.models import MAYOR_QUE_CERO, SOLO_NUMEROS


class Conciliacion(models.Model):
    """Un archivo del banco y las fechas que se comparan. El resultado no se guarda."""

    archivo = models.CharField('nombre del archivo', max_length=255)
    desde = models.DateField()
    hasta = models.DateField()
    hecha_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='conciliaciones_hechas',
    )
    hecha_el = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(desde__lte=models.F('hasta')),
                name='conciliacion_fechas_en_orden',
                violation_error_message='Las fechas están al revés: revisa desde y hasta',
            ),
        ]

    def __str__(self):
        return self.archivo


class LineaBanco(models.Model):
    """Un depósito del archivo del banco."""

    conciliacion = models.ForeignKey(
        Conciliacion,
        on_delete=models.CASCADE,
        related_name='lineas',
    )
    # El número de la fila en el archivo, para encontrarla al abrirlo.
    fila = models.PositiveIntegerField()
    operacion = models.CharField(max_length=20, validators=[SOLO_NUMEROS])
    fecha = models.DateField()
    monto = models.DecimalField(max_digits=12, decimal_places=2, validators=[MAYOR_QUE_CERO])

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['conciliacion', 'fila'],
                name='linea_banco_sin_repetir',
            ),
        ]

    def __str__(self):
        return f'Fila {self.fila}, operación {self.operacion}'

    def clean(self):
        """RN-08: todos los depósitos del archivo son de las fechas que se comparan."""
        desde, hasta = self.conciliacion.desde, self.conciliacion.hasta
        if self.fecha and not desde <= self.fecha <= hasta:
            mensaje = f'El {self.fecha:%d/%m/%Y} está fuera de las fechas elegidas'
            raise ValidationError({'fecha': mensaje})
