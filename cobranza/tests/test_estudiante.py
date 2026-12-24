from django.core.exceptions import ValidationError
from django.test import TestCase

from cobranza.models import Estudiante


class EstudianteTests(TestCase):
    def test_documento_de_8_digitos_es_valido(self):
        estudiante = Estudiante(documento='01234567', nombres='Ramirez', apellidos='Barrera')
        estudiante.full_clean()

    def test_documento_de_7_digitos_no_es_valido(self):
        estudiante = Estudiante(documento='0123456', nombres='Ramirez', apellidos='Barrera')
        with self.assertRaises(ValidationError):
            estudiante.full_clean()