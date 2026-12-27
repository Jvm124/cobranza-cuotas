from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from cobranza import servicios
from cobranza.models import EstadoPago, Modalidad, Pago

from .datos import crear_ciclo, crear_luis, crear_usuario, reloj_en


class PagoTests(TestCase):
    """Lo que impide la base de datos, aunque alguien no pase por servicios.py."""

    def setUp(self):
        self.enterContext(reloj_en(2027, 2, 1))
        self.usuario = crear_usuario('Pepe')
        matricula = servicios.inscribir(
            crear_luis(), crear_ciclo(), Modalidad.CUOTAS, self.usuario
        )
        self.cuota = matricula.cuotas.get(numero=1)

    def crear_pago(self, **cambios):
        datos = {
            'cuota': self.cuota,
            'operacion': '00123456',
            'fecha': date(2027, 2, 1),
            'monto': Decimal(300),
            'registrado_por': self.usuario,
        }
        return Pago.objects.create(**(datos | cambios))

    def crear_anulado(self, **cambios):
        datos = {
            'estado': EstadoPago.ANULADO,
            'motivo_anulacion': 'El monto era otro',
            'anulado_por': self.usuario,
            'anulado_el': timezone.now(),
        }
        return self.crear_pago(**(datos | cambios))

    def comprobar_rechazo(self, restriccion, crear, *casos):
        for cambios in casos:
            with (
                self.subTest(cambios=cambios),
                self.assertRaisesMessage(IntegrityError, restriccion),
                transaction.atomic(),
            ):
                crear(**cambios)

    def test_rn04_no_se_repite_la_operacion(self):
        self.crear_pago()
        self.comprobar_rechazo('pago_operacion_sin_repetir', self.crear_pago, {})

    def test_rn04_se_repite_si_el_anterior_esta_anulado(self):
        self.crear_anulado()
        self.crear_pago()
        self.assertEqual(Pago.objects.filter(operacion='00123456').count(), 2)

    def test_rn03_el_monto_es_mayor_que_cero(self):
        self.comprobar_rechazo(
            'pago_monto_mayor_que_cero', self.crear_pago, {'monto': 0}, {'monto': -5}
        )

    def test_rn03_las_partes_no_superan_el_monto(self):
        self.comprobar_rechazo(
            'pago_partes_dentro_del_monto',
            self.crear_pago,
            {'a_mora': -1},
            {'por_devolver': -1},
            {'a_mora': 200, 'por_devolver': 101},
        )

    def test_rn05_un_anulado_dice_por_que_quien_y_cuando(self):
        self.comprobar_rechazo(
            'pago_anulado_con_motivo',
            self.crear_anulado,
            {'motivo_anulacion': ''},
            {'anulado_por': None},
            {'anulado_el': None},
        )

    def test_rn12_lo_devuelto_dice_quien_y_cuando_y_no_se_anula(self):
        devuelto = {
            'por_devolver': 100,
            'devuelto': 100,
            'devuelto_por': self.usuario,
            'devuelto_el': timezone.now(),
        }
        self.crear_pago(operacion='001', **devuelto)
        self.comprobar_rechazo(
            'pago_devuelto_con_registro',
            self.crear_anulado,
            devuelto,
        )
        self.comprobar_rechazo(
            'pago_devuelto_con_registro',
            self.crear_pago,
            devuelto | {'devuelto_por': None},
            devuelto | {'devuelto_el': None},
            devuelto | {'devuelto': 101},
            devuelto | {'devuelto': -1},
        )
