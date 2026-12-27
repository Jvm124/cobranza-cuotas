"""Las acciones de cobranza. Aquí se cumplen las reglas; las vistas solo las llaman."""

from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F, OuterRef, Q, Subquery, Sum
from django.utils import timezone

from . import consultas
from .models import (
    OPERACION_REPETIDA,
    YA_INSCRITO,
    Cuota,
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


@transaction.atomic
def retirar(matricula, fecha, usuario):
    """RN-07: marca el retiro con el día en que avisó. Sigue debiendo todas sus cuotas."""
    matricula = Matricula.objects.select_for_update().get(pk=matricula.pk)
    if matricula.estado == EstadoMatricula.RETIRADA:
        raise ValidationError('Esta matrícula ya está retirada')
    if not matricula.esta_matriculado():
        raise ValidationError('Solo se puede retirar a un estudiante matriculado')
    if fecha > timezone.localdate():
        raise ValidationError({'fecha': 'La fecha del retiro no puede ser futura'})
    inscrita = timezone.localdate(matricula.inscrita_el)
    if fecha < inscrita:
        mensaje = f'El retiro no puede ser anterior a la inscripción, del {inscrita:%d/%m/%Y}'
        raise ValidationError({'fecha': mensaje})

    matricula.estado = EstadoMatricula.RETIRADA
    matricula.fecha_retiro = fecha
    matricula.retiro_anotado_por = usuario
    matricula.retiro_anotado_el = timezone.now()
    matricula.full_clean()
    matricula.save()
    return matricula


@transaction.atomic
def cerrar_matricula(ciclo, usuario, confirmado=''):
    """RN-09: cancela las inscripciones que no completaron la cuota 1. Todas o ninguna.

    `confirmado` dice qué inscripciones vio la persona en la lista.
    """
    vence = ciclo.calendario.filter(numero=1).latest('vencimiento').vencimiento
    if timezone.localdate() <= vence:
        raise ValidationError(
            f'La cuota 1 vence el {vence:%d/%m/%Y}. Todavía no se puede cerrar la matrícula'
        )

    inscritas = Matricula.objects.filter(ciclo=ciclo, estado=EstadoMatricula.INSCRITA)
    # Quedan bloqueadas: un pago que llega mientras tanto espera a que termine el cierre.
    # Una consulta corre recién cuando se usa, y por eso va dentro de list().
    list(inscritas.select_for_update().order_by('pk'))
    incompletas = list(sin_completar_la_1(inscritas))
    if not incompletas:
        raise ValidationError('No hay inscripciones por cancelar en este ciclo')

    lista = ','.join(str(matricula.pk) for matricula in incompletas)
    if lista != confirmado:
        raise ValidationError(
            f'Inscripciones por cancelar: {len(incompletas)}. Lo pagado quedará por devolver',
            code='confirmar',
            params={'valor': lista, 'incompletas': incompletas},
        )

    pagos = Pago.objects.filter(cuota__matricula__in=incompletas, estado=EstadoPago.VIGENTE)
    pagos.update(a_mora=0, por_devolver=F('monto'))
    inscritas.filter(pk__in=[matricula.pk for matricula in incompletas]).update(
        estado=EstadoMatricula.CANCELADA,
        motivo_cancelacion='Cierre de matrícula: no completó la cuota 1',
        cancelada_por=usuario,
        cancelada_el=timezone.now(),
    )
    return incompletas


def sin_completar_la_1(matriculas):
    """Deja las que tienen saldo en la cuota 1: cuánto les falta y cuánto se devolverá."""
    # OuterRef es la fila de afuera, como en «WHERE cuota.matricula_id = matricula.id».
    cuota_1 = Cuota.objects.con_saldo().filter(matricula=OuterRef('pk'), numero=1)
    por_devolver = Sum(
        F('cuotas__pagos__monto') - F('cuotas__pagos__devuelto'),
        filter=Q(cuotas__pagos__estado=EstadoPago.VIGENTE),
        default=Decimal(0),
    )
    return (
        matriculas.annotate(falta=Subquery(cuota_1.values('saldo')), por_devolver=por_devolver)
        .filter(falta__gt=0)
        .select_related('estudiante')
        .order_by('estudiante__apellidos', 'estudiante__nombres', 'pk')
    )


def registrar_pago(cuota, operacion, fecha, monto, usuario, confirmado=None):
    """RN-03: anota un depósito y lo reparte: la cuota, la mora y lo que queda por devolver.

    `confirmado` es el monto por devolver que la persona ya vio y aceptó.
    """
    revisar_fecha(fecha)
    try:
        with transaction.atomic():
            # La matrícula queda bloqueada: dos pagos a la vez no usan el mismo saldo.
            matricula = Matricula.objects.select_for_update().get(pk=cuota.matricula_id)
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
                raise ValidationError(aviso, code='confirmar', params={'valor': sobra})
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
    if cuota.matricula.estado == EstadoMatricula.CANCELADA:
        aviso = 'Esta inscripción está cancelada: este pago quedará por devolver'
        return Decimal(0), monto, aviso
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
    if pago.devuelto:
        raise ValidationError('El dinero de este pago ya se devolvió: no se puede anular')

    pago.estado = EstadoPago.ANULADO
    pago.motivo_anulacion = motivo.strip()
    pago.anulado_por = usuario
    pago.anulado_el = timezone.now()
    pago.full_clean()
    pago.save()
    return pago


@transaction.atomic
def devolver(pago, monto, usuario):
    """RN-12: marca como devuelto el dinero por devolver de un pago. No se deshace.

    `monto` es el que la persona vio y entregó.
    """
    pago = Pago.objects.select_for_update().get(pk=pago.pk)
    if pago.estado == EstadoPago.ANULADO or not pago.por_devolver:
        raise ValidationError('Este pago no tiene dinero por devolver')
    if not pago.falta_devolver():
        raise ValidationError('Este dinero ya fue devuelto')
    if monto != pago.falta_devolver():
        raise ValidationError('El monto por devolver cambió: vuelve a la lista')

    pago.devuelto = pago.por_devolver
    pago.devuelto_por = usuario
    pago.devuelto_el = timezone.now()
    pago.full_clean()
    pago.save()
    return pago
