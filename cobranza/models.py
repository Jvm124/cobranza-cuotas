from decimal import Decimal

from django.core.validators import MinValueValidator, RegexValidator
from django.db import models


class Estudiante(models.Model):
    documento = models.CharField(
        max_length=8,
        unique=True,
        validators=[RegexValidator(r'^[0-9]{8}$', 'El DNI debe tener 8 dígitos')],
    )
    nombres = models.CharField(max_length=50)
    apellidos = models.CharField(max_length=50)

    def __str__(self):
        return f'{self.apellidos}, {self.nombres}'


class Ciclo(models.Model):
    nombre = models.CharField(
        max_length=6,
        unique=True,
        validators=[RegexValidator(r'^[0-9]{4}-[12]$', 'Escribe el ciclo así: 2027-1')],
    )
    mora_por_dia = models.DecimalField(
        'mora por día',
        max_digits=4,
        decimal_places=2,
        default=Decimal('0.05'),
        validators=[MinValueValidator(0)],
    )

    def __str__(self):
        return self.nombre


class Modalidad(models.TextChoices):
    CUOTAS = 'cuotas', 'En cuotas'
    CONTADO = 'contado', 'Al contado'


# RN-13: las cuotas que debe tener el calendario de cada ciclo.
CALENDARIO_COMPLETO = [
    (Modalidad.CUOTAS, 1),
    (Modalidad.CUOTAS, 2),
    (Modalidad.CUOTAS, 3),
    (Modalidad.CUOTAS, 4),
    (Modalidad.CUOTAS, 5),
    (Modalidad.CONTADO, 1),
]


class CuotaCiclo(models.Model):
    ciclo = models.ForeignKey(Ciclo, on_delete=models.CASCADE, related_name='calendario')
    modalidad = models.CharField(max_length=10, choices=Modalidad)
    numero = models.PositiveSmallIntegerField('número')
    vencimiento = models.DateField()
    monto = models.DecimalField(
        max_digits=7,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )

    class Meta:
        verbose_name = 'cuota del ciclo'
        verbose_name_plural = 'cuotas del ciclo'
        constraints = [
            models.UniqueConstraint(
                fields=['ciclo', 'modalidad', 'numero'],
                name='cuota_ciclo_sin_repetir',
            ),
        ]

    def __str__(self):
        return f'{self.ciclo}, {self.get_modalidad_display()}, cuota {self.numero}'
