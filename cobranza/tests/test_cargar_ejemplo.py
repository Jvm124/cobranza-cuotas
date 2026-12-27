from collections import Counter
from datetime import date
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import TestCase

from cobranza import consultas
from cobranza.models import Ciclo, Estudiante, Pago
from conciliacion.consultas import comparar
from conciliacion.servicios import conciliar

from .datos import crear_ciclo, crear_usuario, reloj_en

HOY = date(2027, 5, 20)


class CargarEjemploTests(TestCase):
    def setUp(self):
        self.jefe = get_user_model().objects.create_superuser('jefe')
        self.carpeta = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(self.settings(DEBUG=True, BASE_DIR=self.carpeta))
        self.enterContext(reloj_en(2027, 5, 20))

    def cargar(self):
        salida = StringIO()
        call_command('cargar_ejemplo', stdout=salida)
        return salida.getvalue()

    def comprobar_rechazo(self, mensaje, error=CommandError):
        antes = [modelo.objects.count() for modelo in (Ciclo, Estudiante, Pago)]
        with self.assertRaisesMessage(error, mensaje):
            self.cargar()
        despues = [modelo.objects.count() for modelo in (Ciclo, Estudiante, Pago)]
        self.assertEqual(antes, despues)

    def test_hay_estudiantes_en_los_tres_estados(self):
        self.cargar()
        deudas = consultas.deudas(HOY, todos=True)
        self.assertEqual(
            [(fila.nombres, str(fila.total), fila.estado) for fila in deudas],
            [
                ('Diego', '1002.50', 'En riesgo'),
                ('Gina', '501.75', 'Con atraso'),
                ('Carla', '200.50', 'Con atraso'),
                ('Fabio', '0.00', 'Al día'),
                ('Ana', '0.00', 'Al día'),
                ('Bruno', '0.00', 'Al día'),
            ],
        )

    def test_el_archivo_del_banco_tiene_todos_los_resultados(self):
        salida = self.cargar()
        self.assertIn('sube ejemplo_banco.csv con las fechas del 05/04/2027 al 20/05/2027', salida)
        archivo = BytesIO((self.carpeta / 'ejemplo_banco.csv').read_bytes())
        archivo.name = 'ejemplo_banco.csv'
        conciliacion = conciliar(archivo, date(2027, 4, 5), HOY, self.jefe)
        self.assertEqual(
            Counter(fila.resultado for fila in comparar(conciliacion)),
            {
                'Coincide': 3,
                'Repetido': 2,
                'Falta en el sistema': 1,
                'Falta en el banco': 1,
                'Monto distinto': 1,
                'Fecha distinta': 1,
            },
        )

    def test_hay_un_pago_anulado_y_dinero_por_devolver(self):
        self.cargar()
        self.assertEqual(Pago.objects.get(estado='anulado').operacion, '00010005')
        self.assertEqual(Pago.objects.sin_devolver().get().por_devolver, 49)

    def test_se_carga_una_sola_vez(self):
        self.cargar()
        self.comprobar_rechazo('El ejemplo ya está cargado')

    def test_no_se_carga_si_ese_ciclo_ya_existe(self):
        crear_ciclo('2027-1')
        self.comprobar_rechazo('El ejemplo crea el ciclo 2027-1, pero ese ciclo ya existe')

    def test_no_se_carga_en_un_servidor(self):
        with self.settings(DEBUG=False):
            self.comprobar_rechazo('El ejemplo solo se carga con COBRANZA_DEBUG=True')

    def test_si_no_puede_crear_el_archivo_no_guarda_nada(self):
        with self.settings(BASE_DIR=self.carpeta / 'no-existe'):
            self.comprobar_rechazo('No such file', FileNotFoundError)

    def test_pide_crear_antes_la_cuenta(self):
        """No sirve una cuenta suspendida ni una que no sea superusuario."""
        self.jefe.is_active = False
        self.jefe.save()
        crear_usuario('Pepe')
        self.comprobar_rechazo('Primero crea tu cuenta con manage.py createsuperuser')
