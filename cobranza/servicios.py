"""Las acciones de cobranza. Aquí se cumplen las reglas; las vistas solo las llaman."""

from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from . import consultas
from .models import (
    OPERACION_REPETIDA,
    YA_INSCRITO,
    EstadoMatricula,
    EstadoPago,
    Matricula,
    Pago,
)


def inscribir(estudiante, ciclo, modalidad, usuario, motivo=''):
    """RN-01 y RN-11: crea la matrícula y copia sus cuotas del calendario del ciclo."""
    hoy = timezone.localdate()
    deuda = consultas.deuda_anterior(estudiante, ciclo, hoy)
    if deuda:
        raise ValidationError(
            f'Este estudiante debe S/ {deuda.total:.2f} del ciclo {deuda.ciclo}. '
            'Debe pagarlo antes de inscribirse'
        )

    calendario = list(ciclo.calendario.filter(modalidad=modalidad).order_by('numero'))
    vence_la_1 = calendario[0].vencimiento
    if hoy > vence_la_1:
        motivo = revisar_fuera_de_fecha(vence_la_1, motivo.strip(), usuario)
    else:
        motivo = ''

    matricula = Matricula(
        estudiante=estudiante,
        ciclo=ciclo,
        modalidad=modalidad,
        inscrita_por=usuario,
        motivo_fuera_de_fecha=motivo,
    )
    matricula.full_clean()
    try:
        with transaction.atomic():
            matricula.save()
            for cuota in calendario:
                matricula.cuotas.create(
                    numero=cuota.numero,
                    vencimiento=cuota.vencimiento,
                    monto=cuota.monto,
                )
    except IntegrityError as error:
        # Otra persona lo inscribió en el mismo segundo, después de full_clean.
        raise ValidationError(YA_INSCRITO) from error
    return matricula


def revisar_fuera_de_fecha(vencimiento, motivo, usuario):
    """Vencida la cuota 1, solo inscribe administración, y con un motivo."""
    vencio = f'La cuota 1 venció el {vencimiento:%d/%m/%Y}.'
    if not usuario.has_perm('cobranza.inscribir_fuera_de_fecha'):
        raise ValidationError(f'{vencio} Ya no se puede inscribir en este ciclo')
    if not motivo:
        raise ValidationError(
            f'{vencio} Para inscribir fuera de fecha, escribe el motivo', code='motivo'
        )
    return motivo


@transaction.atomic
def cancelar_inscripcion(matricula, motivo, usuario):
    """RN-14: cancela una inscripción hecha por error. No se deshace."""
    # La fila queda bloqueada: si dos personas cancelan a la vez, la segunda espera.
    matricula = Matricula.objects.select_for_update().get(pk=matricula.pk)
    if matricula.estado != EstadoMatricula.INSCRITA:
        estado = matricula.get_estado_display().lower()
        raise ValidationError(f'Esta inscripción ya está {estado}')
    if matricula.pagos().filter(estado=EstadoPago.VIGENTE).exists():
        raise ValidationError('Esta inscripción tiene pagos: anúlalos primero')

    matricula.estado = EstadoMatricula.CANCELADA
    matricula.motivo_cancelacion = motivo.strip()
    matricula.cancelada_por = usuario
    matricula.cancelada_el = timezone.now()
    matricula.full_clean()
    matricula.save()
    return matricula


def registrar_pago(cuota, operacion, fecha, monto, usuario, confirmado=None):
    """RN-03: anota un depósito y lo reparte: la cuota, la mora y lo que queda por devolver.

    `confirmado` es el monto por devolver que la persona ya vio y aceptó.
    """
    revisar_fecha(fecha)
    try:
        with transaction.atomic():
            # La matrícula queda bloqueada: dos pagos a la vez no usan el mismo saldo.
            matricula = Matricula.objects.select_for_update().get(pk=cuota.matricula_id)
            if matricula.estado == EstadoMatricula.CANCELADA:
                raise ValidationError('Esta inscripción está cancelada: no recibe pagos')

            cuotas = matricula.cuotas.con_saldo().order_by('numero')
            anterior = cuotas.filter(numero__lt=cuota.numero, saldo__gt=0).first()
            if anterior:
                mensaje = f'La cuota {anterior.numero} todavía tiene saldo: anota primero ese pago'
                raise ValidationError({'cuota': mensaje})

            cuota = cuotas.get(pk=cuota.pk)
            a_mora, sobra, aviso = repartir(cuota, fecha, monto)
            pago = Pago(
                cuota=cuota,
                operacion=operacion,
                fecha=fecha,
                monto=monto,
                a_mora=a_mora,
                por_devolver=sobra,
                registrado_por=usuario,
            )
            pago.full_clean()
            if sobra and sobra != confirmado:
                raise ValidationError(aviso, code='confirmar', params={'sobra': sobra})
            pago.save()
    except IntegrityError as error:
        # Otra persona anotó la misma operación en el mismo segundo.
        raise ValidationError(OPERACION_REPETIDA) from error
    return pago


def revisar_fecha(fecha):
    hoy = timezone.localdate()
    if fecha > hoy:
        raise ValidationError({'fecha': 'La fecha del pago no puede ser futura'})
    if fecha <= hoy - timedelta(days=365):
        raise ValidationError({'fecha': 'Ese pago es de hace un año o más: revisa el año'})


def repartir(cuota, fecha, monto):
    """Devuelve la parte que paga mora, la que queda por devolver y el aviso que se muestra."""
    if cuota.numero == 1 and cuota.saldo and fecha > cuota.vencimiento:
        return Decimal(0), monto, 'La cuota 1 ya venció: este pago quedará por devolver'
    resto = max(monto - cuota.saldo, Decimal(0))
    # La mora se cuenta hasta el día del depósito, aunque se anote después.
    a_mora = min(resto, consultas.mora_pendiente(cuota.matricula, fecha))
    sobra = resto - a_mora
    return a_mora, sobra, f'Sobran S/ {sobra:.2f}: quedarán por devolver'


@transaction.atomic
def anular_pago(pago, motivo, usuario):
    """RN-05: un pago no se edita ni se borra. Se anula con un motivo y no se deshace."""
    pago = Pago.objects.select_for_update().get(pk=pago.pk)
    if pago.estado == EstadoPago.ANULADO:
        raise ValidationError('Este pago ya está anulado')

    pago.estado = EstadoPago.ANULADO
    pago.motivo_anulacion = motivo.strip()
    pago.anulado_por = usuario
    pago.anulado_el = timezone.now()
    pago.full_clean()
    pago.save()
    return pago
