"""El reporte de deudas: quién debe, cuánto y en qué estado está."""

from datetime import date
from decimal import Decimal
from io import BytesIO

from django.test import TestCase
from django.utils import timezone
from openpyxl import load_workbook

from cobranza import consultas, servicios
from cobranza.models import Ciclo, EstadoMatricula, Estudiante, Matricula, Modalidad

from .datos import crear_ciclo, crear_luis, crear_usuario, pagar, reloj_en


class DeudasTests(TestCase):
    """Luis completó la cuota 1. La 2 vence el 31/03, la 3 el 30/04 y la mora es de S/ 0.05."""

    def setUp(self):
        self.usuario = crear_usuario('Pepe')
        self.ciclo = crear_ciclo()
        self.matricula = self.matricular(crear_luis(), self.ciclo, '001')
        self.enterContext(reloj_en(2027, 12, 31))

    def matricular(self, estudiante, ciclo, operacion):
        """Lo inscribe en febrero y paga la cuota 1."""
        with reloj_en(2027, 2, 1):
            matricula = servicios.inscribir(estudiante, ciclo, Modalidad.CUOTAS, self.usuario)
            pagar(matricula, 1, '700', operacion)
        return matricula

    def deuda(self, mes, dia):
        """Cuotas atrasadas, monto atrasado, mora y estado de Luis en esa fecha de 2027."""
        [fila] = consultas.deudas(date(2027, mes, dia), todos=True)
        return fila.cuotas_atrasadas, fila.atrasado, fila.mora, fila.estado

    def test_rn02_una_cuota_se_atrasa_al_dia_siguiente_de_vencer(self):
        self.assertEqual(self.deuda(2, 20), (0, 0, 0, 'Al día'))
        self.assertEqual(self.deuda(3, 31), (0, 0, 0, 'Al día'))
        self.assertEqual(self.deuda(4, 1), (1, 500, Decimal('0.05'), 'Con atraso'))

    def test_rn02_con_un_pago_incompleto_sigue_atrasada(self):
        pagar(self.matricula, 2, '300', '002', date(2027, 3, 31))
        self.assertEqual(self.deuda(4, 1), (1, 200, Decimal('0.05'), 'Con atraso'))

    def test_rn02_solo_cuenta_quien_completo_la_cuota_1(self):
        ana = Estudiante.objects.create(documento='11111111', nombres='Ana', apellidos='Díaz')
        with reloj_en(2027, 2, 1):
            matricula = servicios.inscribir(ana, self.ciclo, Modalidad.CUOTAS, self.usuario)
            pagar(matricula, 1, '300', '002')
        filas = consultas.deudas(date(2027, 4, 1), todos=True)
        self.assertEqual([fila.nombres for fila in filas], ['Luis'])

    def test_rn03_lo_que_queda_por_devolver_no_paga_la_cuota(self):
        dia = date(2027, 3, 31)
        pagar(self.matricula, 2, '600', '002', dia, confirmado=Decimal(100))
        self.assertEqual(self.deuda(4, 1), (0, 0, 0, 'Al día'))

    def test_rn05_un_pago_anulado_no_cuenta(self):
        pago = pagar(self.matricula, 2, '500', '002', date(2027, 3, 31))
        self.assertEqual(self.deuda(4, 1), (0, 0, 0, 'Al día'))
        servicios.anular_pago(pago, 'Era de otra persona', self.usuario)
        self.assertEqual(self.deuda(4, 1), (1, 500, Decimal('0.05'), 'Con atraso'))

    def test_rn06_con_dos_cuotas_atrasadas_esta_en_riesgo(self):
        self.assertEqual(self.deuda(4, 30), (1, 500, Decimal('1.50'), 'Con atraso'))
        self.assertEqual(self.deuda(5, 1), (2, 1000, Decimal('1.60'), 'En riesgo'))

    def test_rn06_suma_las_cuotas_de_todos_los_ciclos(self):
        self.matricular(self.matricula.estudiante, crear_ciclo('2026-2'), '002')
        self.assertEqual(self.deuda(4, 1), (2, 1000, Decimal('0.10'), 'En riesgo'))

    def test_rn07_quien_se_retira_sigue_debiendo(self):
        servicios.retirar(self.matricula, date(2027, 3, 1), self.usuario)
        self.assertEqual(self.deuda(4, 1), (1, 500, Decimal('0.05'), 'Con atraso'))

    def test_rn09_una_matricula_cancelada_ya_no_debe(self):
        Matricula.objects.update(
            estado=EstadoMatricula.CANCELADA,
            motivo_cancelacion='Cierre de matrícula',
            cancelada_por=self.usuario,
            cancelada_el=timezone.now(),
        )
        self.assertEqual(consultas.deudas(date(2027, 4, 1), todos=True), [])

    def test_rn10_la_mora_se_detiene_el_dia_en_que_se_completa(self):
        """Es el ejemplo de docs/PLAN.md. Los dos depósitos se anotan en desorden."""
        pagar(self.matricula, 2, '200', '002', date(2027, 4, 10))
        pagar(self.matricula, 2, '300', '003', date(2027, 4, 5))
        self.assertEqual(self.deuda(4, 10), (0, 0, Decimal('0.50'), 'Al día'))
        self.assertEqual(self.deuda(4, 30), (0, 0, Decimal('0.50'), 'Al día'))

    def test_rn10_la_mora_de_una_cuota_incompleta_sigue_creciendo(self):
        pagar(self.matricula, 2, '300', '002', date(2027, 4, 5))
        self.assertEqual(self.deuda(4, 10), (1, 200, Decimal('0.50'), 'Con atraso'))
        self.assertEqual(self.deuda(4, 30), (1, 200, Decimal('1.50'), 'Con atraso'))

    def test_rn10_la_mora_pagada_se_descuenta(self):
        """El segundo depósito solo paga mora: no cambia el día en que se completó la cuota."""
        pagar(self.matricula, 2, '500', '002', date(2027, 4, 10))
        pagar(self.matricula, 2, '0.20', '003', date(2027, 4, 20))
        self.assertEqual(self.deuda(4, 30), (0, 0, Decimal('0.30'), 'Al día'))

    def test_rn10_la_mora_pagada_de_mas_no_baja_la_deuda(self):
        """Pagó S/ 0.50 de mora y después se corrigió la fecha: había pagado a tiempo."""
        pago = pagar(self.matricula, 2, '500', '002', date(2027, 4, 10))
        pagar(self.matricula, 2, '0.50', '003', date(2027, 4, 10))
        servicios.anular_pago(pago, 'La fecha era otra', self.usuario)
        pagar(self.matricula, 2, '500', '002', date(2027, 3, 31))
        self.assertEqual(self.deuda(4, 15), (0, 0, 0, 'Al día'))

    def test_rn10_la_mora_pendiente_es_de_una_sola_matricula(self):
        otra = self.matricular(self.matricula.estudiante, crear_ciclo('2026-2'), '002')
        pagar(otra, 2, '500', '003', date(2027, 3, 31))
        hasta = date(2027, 4, 10)
        self.assertEqual(consultas.mora_pendiente(self.matricula, hasta), Decimal('0.50'))
        self.assertEqual(consultas.mora_pendiente(otra, hasta), 0)

    def test_rn10_cada_ciclo_tiene_su_mora_por_dia(self):
        Ciclo.objects.update(mora_por_dia=Decimal('0.10'))
        self.assertEqual(self.deuda(4, 10), (1, 500, Decimal('1.00'), 'Con atraso'))

    def test_muestra_solo_a_quien_debe_y_primero_a_quien_debe_mas(self):
        for numero, nombre in enumerate(['Ana', 'Eva', 'Rosa'], 1):
            persona = Estudiante.objects.create(
                documento=f'1111111{numero}', nombres=nombre, apellidos='Díaz'
            )
            matricula = self.matricular(persona, self.ciclo, f'1{numero}')
            # Eva paga la cuota 2 tarde y solo le queda la mora. Rosa todavía debe la 3.
            dia = date(2027, 4, 10) if nombre == 'Eva' else date(2027, 3, 1)
            pagar(matricula, 2, '500', f'2{numero}', dia)
            if nombre != 'Rosa':
                pagar(matricula, 3, '500', f'3{numero}', date(2027, 4, 10))
        for todos, nombres in [
            (False, ['Luis', 'Rosa', 'Eva']),
            (True, ['Luis', 'Rosa', 'Eva', 'Ana']),
        ]:
            with self.subTest(todos=todos):
                filas = consultas.deudas(date(2027, 5, 1), todos)
                self.assertEqual([fila.nombres for fila in filas], nombres)


class PantallaDeudasTests(TestCase):
    """El 10/04 Luis debe la cuota 2 y 10 días de mora."""

    def setUp(self):
        self.usuario = crear_usuario('Pepe', 'view_cuota')
        with reloj_en(2027, 2, 1):
            self.matricula = servicios.inscribir(
                crear_luis(), crear_ciclo(), Modalidad.CUOTAS, self.usuario
            )
            pagar(self.matricula, 1, '700', '001')
        self.enterContext(reloj_en(2027, 4, 10))
        self.client.force_login(self.usuario)

    def excel(self, filtro=''):
        respuesta = self.client.get(f'/deudas/excel/{filtro}')
        self.assertIn('filename="deudas-2027-04-10.xlsx"', respuesta['Content-Disposition'])
        return load_workbook(BytesIO(respuesta.content)).active

    def test_muestra_quien_debe_y_cuanto(self):
        respuesta = self.client.get('/deudas/')
        for texto in ['01234567', 'Pérez, Luis', '500.00', '0.50', '500.50', 'Con atraso']:
            with self.subTest(texto=texto):
                self.assertContains(respuesta, texto)

    def test_a_quien_esta_al_dia_solo_si_se_pide(self):
        pagar(self.matricula, 2, '500.50', '002')
        self.assertContains(self.client.get('/deudas/'), 'Hoy nadie debe')
        self.assertEqual(self.excel().max_row, 1)
        respuesta = self.client.get('/deudas/?todos=1')
        self.assertContains(respuesta, 'Pérez, Luis')
        self.assertContains(respuesta, '/deudas/excel/?todos=1')
        self.assertEqual(self.excel('?todos=1').max_row, 2)

    def test_el_excel_conserva_los_ceros_y_los_montos_son_numeros(self):
        self.assertEqual(
            list(self.excel().values),
            [
                ('DNI', 'Apellidos', 'Nombres', 'Cuotas atrasadas', 'Atrasado', 'Mora', 'Total', 'Estado'),
                ('01234567', 'Pérez', 'Luis', 1, 500, 0.5, 500.5, 'Con atraso'),
            ],
        )

    def test_un_nombre_no_se_vuelve_formula_en_el_excel(self):
        Estudiante.objects.update(nombres='=1+1')
        self.assertEqual(self.excel()['C2'].data_type, 's')

    def test_sin_permiso_no_entra(self):
        self.client.force_login(crear_usuario('Ana'))
        for pantalla in ['/deudas/', '/deudas/excel/']:
            with self.subTest(pantalla=pantalla):
                self.assertEqual(self.client.get(pantalla).status_code, 403)
