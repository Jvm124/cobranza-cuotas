"""Datos inventados y reloj fijo que comparten las pruebas."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from threading import Barrier, BrokenBarrierError
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import connection
from django.test import override_settings
from django.utils import timezone

from cobranza import servicios
from cobranza.models import Ciclo, Estudiante, Modalidad, Pago

# El calendario de ejemplo de docs/PLAN.md.
CALENDARIO = [
    (Modalidad.CUOTAS, 1, date(2027, 2, 26), Decimal(700)),
    (Modalidad.CUOTAS, 2, date(2027, 3, 31), Decimal(500)),
    (Modalidad.CUOTAS, 3, date(2027, 4, 30), Decimal(500)),
    (Modalidad.CUOTAS, 4, date(2027, 5, 31), Decimal(500)),
    (Modalidad.CUOTAS, 5, date(2027, 6, 30), Decimal(500)),
    (Modalidad.CONTADO, 1, date(2027, 2, 26), Decimal(2700)),
]


# Cifrar una clave es lento a propósito. Las pruebas con muchas claves usan un método rápido.
claves_rapidas = override_settings(
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher']
)


def crear_ciclo(nombre='2027-1', dias_despues=0):
    ciclo = Ciclo.objects.create(nombre=nombre)
    for modalidad, numero, vencimiento, monto in CALENDARIO:
        ciclo.calendario.create(
            modalidad=modalidad,
            numero=numero,
            vencimiento=vencimiento + timedelta(days=dias_despues),
            monto=monto,
        )
    return ciclo


def crear_luis():
    return Estudiante.objects.create(documento='01234567', nombres='Luis', apellidos='Pérez')


def crear_usuario(nombre, *permisos):
    usuario = get_user_model().objects.create_user(username=nombre, is_staff=True)
    usuario.user_permissions.set(Permission.objects.filter(codename__in=permisos))
    return usuario


def crear_con_rol(nombre, rol):
    usuario = crear_usuario(nombre)
    usuario.groups.add(Group.objects.get(name=rol))
    return usuario


def pagar(matricula, numero, monto, operacion='00123456', fecha=None, confirmado=None):
    return servicios.registrar_pago(
        cuota=matricula.cuotas.get(numero=numero),
        operacion=operacion,
        fecha=fecha or timezone.localdate(),
        monto=Decimal(monto),
        usuario=matricula.inscrita_por,
        confirmado=confirmado,
    )


def reloj_en(*momento):
    """Fija la fecha y la hora de Lima. Sin esto, las pruebas fallarían al pasar esa fecha."""
    ahora = datetime(*momento, tzinfo=ZoneInfo('America/Lima'))
    # Django guarda y devuelve la hora en UTC, como lo hace timezone.now().
    return patch('django.utils.timezone.now', return_value=ahora.astimezone(UTC))


def a_la_vez(accion, argumentos):
    """Corre la acción en dos conexiones y devuelve lo que dio cada una.

    Las hace coincidir justo antes de guardar el pago: sin un bloqueo, las dos llegan ahí
    con los mismos datos.
    """
    los_dos = Barrier(2)
    guardar = Pago.save

    def esperar_y_guardar(pago, *args, **kwargs):
        # Con el bloqueo, la segunda no llega y esta espera se agota.
        with suppress(BrokenBarrierError):
            los_dos.wait(timeout=0.5)
        guardar(pago, *args, **kwargs)

    def correr(argumento):
        try:
            return accion(argumento)
        finally:
            connection.close()

    with patch.object(Pago, 'save', esperar_y_guardar), ThreadPoolExecutor(2) as personas:
        return list(personas.map(correr, argumentos))
