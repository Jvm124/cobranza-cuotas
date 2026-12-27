from decimal import Decimal

from django.conf import settings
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

    def tiene_inscritos(self):
        """RN-13: las inscripciones canceladas no cuentan."""
        return self.matriculas.exclude(estado=EstadoMatricula.CANCELADA).exists()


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


YA_INSCRITO = 'Este estudiante ya está inscrito en este ciclo'


class EstadoMatricula(models.TextChoices):
    INSCRITA = 'inscrita', 'Inscrita'
    CANCELADA = 'cancelada', 'Cancelada'
    RETIRADA = 'retirada', 'Retirada'


class Matricula(models.Model):
    estudiante = models.ForeignKey(Estudiante, on_delete=models.PROTECT, related_name='matriculas')
    ciclo = models.ForeignKey(Ciclo, on_delete=models.PROTECT, related_name='matriculas')
    modalidad = models.CharField(max_length=10, choices=Modalidad)
    estado = models.CharField(
        max_length=10,
        choices=EstadoMatricula,
        default=EstadoMatricula.INSCRITA,
    )
    inscrita_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='inscripciones_hechas',
    )
    inscrita_el = models.DateTimeField(auto_now_add=True)
    motivo_fuera_de_fecha = models.CharField(
        'motivo de inscribir fuera de fecha',
        max_length=200,
        blank=True,
    )
    cancelada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='cancelaciones_hechas',
    )
    cancelada_el = models.DateTimeField(null=True, blank=True)
    motivo_cancelacion = models.CharField(
        'motivo de la cancelación',
        max_length=200,
        blank=True,
    )

    class Meta:
        verbose_name = 'matrícula'
        permissions = [('inscribir_fuera_de_fecha', 'Puede inscribir fuera de fecha')]
        constraints = [
            # RN-01: una inscripción cancelada no impide inscribirse otra vez.
            models.UniqueConstraint(
                fields=['estudiante', 'ciclo'],
                condition=~models.Q(estado=EstadoMatricula.CANCELADA),
                name='matricula_sin_repetir',
                violation_error_message=YA_INSCRITO,
            ),
            # RN-14: una cancelada siempre dice por qué, quién y cuándo.
            models.CheckConstraint(
                condition=~models.Q(estado=EstadoMatricula.CANCELADA)
                | (
                    ~models.Q(motivo_cancelacion='')
                    & models.Q(cancelada_por__isnull=False, cancelada_el__isnull=False)
                ),
                name='matricula_cancelada_con_motivo',
                violation_error_message='Escribe el motivo de la cancelación',
            ),
        ]

    def __str__(self):
        return f'{self.estudiante}, ciclo {self.ciclo}'

    def pagos(self):
        pagos = Pago.objects.filter(cuota__matricula=self)
        return pagos.select_related('cuota').order_by('fecha', 'pk')


class CuotaQuerySet(models.QuerySet):
    def con_saldo(self):
        """Agrega a cada cuota lo pagado y lo que falta. Los pagos anulados no cuentan."""
        pagado = models.Sum(
            models.F('pagos__monto') - models.F('pagos__a_mora') - models.F('pagos__por_devolver'),
            filter=models.Q(pagos__estado=EstadoPago.VIGENTE),
            default=Decimal('0.00'),
        )
        return self.annotate(pagado=pagado, saldo=models.F('monto') - models.F('pagado'))


class Cuota(models.Model):
    matricula = models.ForeignKey(
        Matricula,
        on_delete=models.PROTECT,
        related_name='cuotas',
        verbose_name='matrícula',
    )
    numero = models.PositiveSmallIntegerField('número')
    vencimiento = models.DateField()
    monto = models.DecimalField(
        max_digits=7,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )

    objects = CuotaQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['matricula', 'numero'], name='cuota_sin_repetir'),
        ]

    def __str__(self):
        return f'{self.matricula}, cuota {self.numero}'


OPERACION_REPETIDA = 'Ese número de operación ya está registrado'
MONTO_CERO = 'El monto debe ser mayor que cero'


class EstadoPago(models.TextChoices):
    VIGENTE = 'vigente', 'Vigente'
    ANULADO = 'anulado', 'Anulado'


class Pago(models.Model):
    cuota = models.ForeignKey(Cuota, on_delete=models.PROTECT, related_name='pagos')
    # Texto, para no perder los ceros de adelante.
    operacion = models.CharField(
        'número de operación',
        max_length=20,
        validators=[RegexValidator(r'^[0-9]+$', 'El número de operación solo lleva números')],
    )
    fecha = models.DateField('fecha del pago')
    monto = models.DecimalField(
        max_digits=7,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'), MONTO_CERO)],
    )
    a_mora = models.DecimalField('parte a la mora', max_digits=7, decimal_places=2, default=0)
    por_devolver = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    estado = models.CharField(max_length=10, choices=EstadoPago, default=EstadoPago.VIGENTE)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='pagos_registrados',
    )
    registrado_el = models.DateTimeField(auto_now_add=True)
    anulado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='pagos_anulados',
    )
    anulado_el = models.DateTimeField(null=True, blank=True)
    motivo_anulacion = models.CharField('motivo de la anulación', max_length=200, blank=True)

    class Meta:
        constraints = [
            # RN-04: el número de un pago anulado se puede volver a usar.
            models.UniqueConstraint(
                fields=['operacion'],
                condition=models.Q(estado=EstadoPago.VIGENTE),
                name='pago_operacion_sin_repetir',
                violation_error_message=OPERACION_REPETIDA,
            ),
            models.CheckConstraint(
                condition=models.Q(monto__gt=0),
                name='pago_monto_mayor_que_cero',
                violation_error_message=MONTO_CERO,
            ),
            models.CheckConstraint(
                condition=models.Q(
                    a_mora__gte=0,
                    por_devolver__gte=0,
                    monto__gte=models.F('a_mora') + models.F('por_devolver'),
                ),
                name='pago_partes_dentro_del_monto',
            ),
            # RN-05: un anulado siempre dice por qué, quién y cuándo.
            models.CheckConstraint(
                condition=~models.Q(estado=EstadoPago.ANULADO)
                | (
                    ~models.Q(motivo_anulacion='')
                    & models.Q(anulado_por__isnull=False, anulado_el__isnull=False)
                ),
                name='pago_anulado_con_motivo',
                violation_error_message='Escribe el motivo de la anulación',
            ),
        ]

    def __str__(self):
        return f'Operación {self.operacion}'
