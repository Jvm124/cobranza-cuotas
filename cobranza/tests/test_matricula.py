from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import timezone

from cobranza.models import Ciclo, Cuota, EstadoMatricula, Matricula, Modalidad

from .datos import crear_luis, crear_usuario


class MatriculaTests(TestCase):
    """Lo que impide la base de datos, aunque alguien no pase por servicios.py."""

    def setUp(self):
        self.usuario = crear_usuario('Pepe')
        self.luis = crear_luis()
        self.ciclo = Ciclo.objects.create(nombre='2027-1')

    def crear_matricula(self, ciclo=None):
        return Matricula.objects.create(
            estudiante=self.luis,
            ciclo=ciclo or self.ciclo,
            modalidad=Modalidad.CUOTAS,
            inscrita_por=self.usuario,
        )

    def cancelar(self, matricula, **cambios):
        datos = {
            'estado': EstadoMatricula.CANCELADA,
            'motivo_cancelacion': 'Era al contado',
            'cancelada_por': self.usuario,
            'cancelada_el': timezone.now(),
        }
        Matricula.objects.filter(pk=matricula.pk).update(**(datos | cambios))

    def test_rn01_no_se_repite_en_el_mismo_ciclo(self):
        self.crear_matricula()
        with self.assertRaises(IntegrityError):
            self.crear_matricula()

    def test_rn01_una_cancelada_no_impide_otra(self):
        self.cancelar(self.crear_matricula())
        self.crear_matricula()
        self.assertEqual(self.luis.matriculas.count(), 2)

    def test_rn01_puede_estar_en_dos_ciclos(self):
        self.crear_matricula()
        self.crear_matricula(Ciclo.objects.create(nombre='2027-2'))
        self.assertEqual(self.luis.matriculas.count(), 2)

    def test_rn14_una_cancelada_dice_por_que_quien_y_cuando(self):
        matricula = self.crear_matricula()
        for falta in [{'motivo_cancelacion': ''}, {'cancelada_por': None}, {'cancelada_el': None}]:
            with (
                self.subTest(falta=falta),
                self.assertRaises(IntegrityError),
                transaction.atomic(),
            ):
                self.cancelar(matricula, **falta)

    def test_rn07_una_retirada_dice_que_dia_quien_y_cuando(self):
        matricula = Matricula.objects.filter(pk=self.crear_matricula().pk)
        retiro = {
            'estado': EstadoMatricula.RETIRADA,
            'fecha_retiro': date(2027, 5, 14),
            'retiro_anotado_por': self.usuario,
            'retiro_anotado_el': timezone.now(),
        }
        for falta in ['fecha_retiro', 'retiro_anotado_por', 'retiro_anotado_el']:
            with (
                self.subTest(falta=falta),
                self.assertRaises(IntegrityError),
                transaction.atomic(),
            ):
                matricula.update(**(retiro | {falta: None}))
        matricula.update(**retiro)

    def test_no_se_borra_un_ciclo_ni_un_estudiante_con_matriculas(self):
        self.crear_matricula()
        for registro in [self.ciclo, self.luis]:
            with self.subTest(registro=str(registro)), self.assertRaises(ProtectedError):
                registro.delete()

    def test_la_base_rechaza_una_cuota_repetida(self):
        matricula = self.crear_matricula()
        datos = {'numero': 1, 'vencimiento': date(2027, 2, 26), 'monto': Decimal('700.50')}
        Cuota.objects.create(matricula=matricula, **datos)
        with self.assertRaises(IntegrityError):
            Cuota.objects.create(matricula=matricula, **datos)
