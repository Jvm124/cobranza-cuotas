"""Las acciones de cobranza. Aquí se cumplen las reglas; las vistas solo las llaman."""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import YA_INSCRITO, EstadoMatricula, Matricula


def inscribir(estudiante, ciclo, modalidad, usuario):
    """RN-01: crea la matrícula y copia sus cuotas del calendario del ciclo."""
    calendario = list(ciclo.calendario.filter(modalidad=modalidad).order_by('numero'))
    vence_la_1 = calendario[0].vencimiento
    if timezone.localdate() > vence_la_1:
        raise ValidationError(
            f'La cuota 1 venció el {vence_la_1:%d/%m/%Y}. Ya no se puede inscribir en este ciclo'
        )

    matricula = Matricula(
        estudiante=estudiante,
        ciclo=ciclo,
        modalidad=modalidad,
        inscrita_por=usuario,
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


@transaction.atomic
def cancelar_inscripcion(matricula, motivo, usuario):
    """RN-14: cancela una inscripción hecha por error. No se deshace."""
    # La fila queda bloqueada: si dos personas cancelan a la vez, la segunda espera.
    matricula = Matricula.objects.select_for_update().get(pk=matricula.pk)
    if matricula.estado != EstadoMatricula.INSCRITA:
        estado = matricula.get_estado_display().lower()
        raise ValidationError(f'Esta inscripción ya está {estado}')

    matricula.estado = EstadoMatricula.CANCELADA
    matricula.motivo_cancelacion = motivo.strip()
    matricula.cancelada_por = usuario
    matricula.cancelada_el = timezone.now()
    matricula.full_clean()
    matricula.save()
    return matricula
