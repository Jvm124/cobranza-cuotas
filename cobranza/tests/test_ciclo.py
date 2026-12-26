from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase

from cobranza.models import Ciclo, CuotaCiclo, Modalidad


class CicloTests(TestCase):
    def test_rn13_acepta_los_ciclos_1_y_2(self):
        for nombre in ['2027-1', '2027-2']:
            with self.subTest(nombre=nombre):
                Ciclo(nombre=nombre).full_clean()

    def test_rn13_rechaza_otro_formato(self):
        mensaje = 'Escribe el ciclo así: 2027-1'
        for nombre in ['2027-3', '27-1', '2027/1']:
            with self.subTest(nombre=nombre), self.assertRaisesMessage(ValidationError, mensaje):
                Ciclo(nombre=nombre).full_clean()

    def test_rn10_la_mora_normal_es_0_05(self):
        self.assertEqual(Ciclo(nombre='2027-1').mora_por_dia, Decimal('0.05'))


class CuotaCicloTests(TestCase):
    def setUp(self):
        self.ciclo = Ciclo.objects.create(nombre='2027-1')

    def nueva_cuota(self, modalidad=Modalidad.CUOTAS, monto='700'):
        return CuotaCiclo(
            ciclo=self.ciclo,
            modalidad=modalidad,
            numero=1,
            vencimiento=date(2027, 2, 26),
            monto=Decimal(monto),
        )

    def test_cada_modalidad_tiene_su_cuota_1(self):
        self.nueva_cuota(Modalidad.CUOTAS).save()
        self.nueva_cuota(Modalidad.CONTADO).save()
        self.assertEqual(self.ciclo.calendario.count(), 2)

    def test_la_base_rechaza_una_cuota_repetida(self):
        self.nueva_cuota().save()
        with self.assertRaises(IntegrityError):
            self.nueva_cuota().save()

    def test_el_monto_no_puede_ser_cero(self):
        with self.assertRaises(ValidationError) as error:
            self.nueva_cuota(monto='0').full_clean()
        self.assertEqual(list(error.exception.message_dict), ['monto'])
