"""La comparación con el banco: qué resultado sale en cada caso de la RN-08."""

from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from cobranza import servicios
from cobranza.models import Modalidad, Pago
from cobranza.tests.datos import crear_ciclo, crear_luis, crear_usuario, reloj_en
from conciliacion import consultas

from .datos import conciliar


class ConPagosAnotados(TestCase):
    """Se comparan los pagos del 01/04 al 30/04 de 2027."""

    def setUp(self):
        self.usuario = crear_usuario('Pepe', 'view_conciliacion', 'view_pago')
        with reloj_en(2027, 2, 1):
            matricula = servicios.inscribir(
                crear_luis(), crear_ciclo(), Modalidad.CUOTAS, self.usuario
            )
        self.cuota = matricula.cuotas.get(numero=2)

    def anotar(self, operacion, fecha, monto=500):
        """Lo guarda sin repartirlo: aquí solo importan la operación, la fecha y el monto."""
        return Pago.objects.create(
            cuota=self.cuota,
            operacion=operacion,
            fecha=fecha,
            monto=monto,
            registrado_por=self.usuario,
        )


class CompararTests(ConPagosAnotados):
    def comparar(self, *filas):
        """Sube un archivo con esas filas y devuelve cada operación con su resultado."""
        conciliacion = conciliar(self.usuario, *filas)
        return [(fila.operacion, fila.resultado) for fila in consultas.comparar(conciliacion)]

    def test_rn08_con_la_misma_operacion_monto_y_fecha_coincide(self):
        self.anotar('001', date(2027, 4, 5))
        self.assertEqual(self.comparar('05/04/2027,001,500.00'), [('001', 'Coincide')])

    def test_rn08_con_otro_monto(self):
        self.anotar('001', date(2027, 4, 5))
        self.assertEqual(self.comparar('05/04/2027,001,500.10'), [('001', 'Monto distinto')])

    def test_rn08_con_otra_fecha(self):
        self.anotar('001', date(2027, 4, 5))
        self.assertEqual(self.comparar('06/04/2027,001,500'), [('001', 'Fecha distinta')])

    def test_rn08_con_otro_monto_y_otra_fecha_vale_el_monto(self):
        self.anotar('001', date(2027, 4, 5))
        self.assertEqual(self.comparar('06/04/2027,001,400'), [('001', 'Monto distinto')])

    def test_rn08_solo_en_el_archivo(self):
        self.assertEqual(self.comparar('05/04/2027,001,500'), [('001', 'Falta en el sistema')])

    def test_rn08_solo_en_la_aplicacion(self):
        self.anotar('001', date(2027, 4, 5))
        self.assertEqual(self.comparar(), [('001', 'Falta en el banco')])

    def test_rn08_dos_o_mas_veces_en_el_archivo(self):
        """No importa si está anotado o si cada fila trae otro monto."""
        self.anotar('001', date(2027, 4, 5))
        self.assertEqual(
            self.comparar(
                '05/04/2027,001,500',
                '05/04/2027,001,500',
                '06/04/2027,002,500',
                '07/04/2027,002,300',
                '08/04/2027,002,500',
            ),
            [('001', 'Repetido')] * 2 + [('002', 'Repetido')] * 3,
        )

    def test_rn08_un_pago_anulado_no_se_compara(self):
        pago = self.anotar('001', date(2027, 4, 5))
        servicios.anular_pago(pago, 'Era de otra persona', self.usuario)
        self.assertEqual(self.comparar(), [])
        self.assertEqual(self.comparar('05/04/2027,001,500'), [('001', 'Falta en el sistema')])

    def test_rn08_solo_faltan_en_el_banco_los_pagos_de_esas_fechas(self):
        self.anotar('001', date(2027, 3, 31))
        self.anotar('002', date(2027, 4, 1))
        self.anotar('003', date(2027, 4, 30))
        self.anotar('004', date(2027, 5, 1))
        self.assertEqual(
            self.comparar(), [('002', 'Falta en el banco'), ('003', 'Falta en el banco')]
        )

    def test_rn08_un_pago_anotado_en_otro_mes_no_falta_en_el_sistema(self):
        """Es el ejemplo de docs/PLAN.md: depositó el 30/04 y se anotó con fecha del 01/05."""
        self.anotar('001', date(2027, 5, 1))
        self.assertEqual(self.comparar('30/04/2027,001,500'), [('001', 'Fecha distinta')])

    def test_rn08_cada_archivo_se_compara_aparte(self):
        self.anotar('001', date(2027, 4, 5))
        for _ in range(2):
            self.assertEqual(self.comparar('05/04/2027,001,500'), [('001', 'Coincide')])

    def test_rn08_los_ceros_de_adelante_cuentan(self):
        self.anotar('00123456', date(2027, 4, 5))
        self.assertEqual(
            self.comparar('05/04/2027,123456,500'),
            [('00123456', 'Falta en el banco'), ('123456', 'Falta en el sistema')],
        )

    def test_rn08_al_corregir_el_pago_cambia_el_resultado(self):
        pago = self.anotar('001', date(2027, 4, 5), 400)
        conciliacion = conciliar(self.usuario, '05/04/2027,001,500')
        self.assertEqual(consultas.comparar(conciliacion)[0].resultado, 'Monto distinto')
        servicios.anular_pago(pago, 'El monto era otro', self.usuario)
        self.anotar('001', date(2027, 4, 5))
        self.assertEqual(consultas.comparar(conciliacion)[0].resultado, 'Coincide')

    def test_salen_en_orden_de_fecha(self):
        self.anotar('003', date(2027, 4, 1))
        self.assertEqual(
            self.comparar('20/04/2027,001,500', '10/04/2027,002,500'),
            [
                ('003', 'Falta en el banco'),
                ('002', 'Falta en el sistema'),
                ('001', 'Falta en el sistema'),
            ],
        )

    def test_cada_lado_trae_sus_datos(self):
        pago = self.anotar('001', date(2027, 4, 5), Decimal('300.50'))
        del_banco = (2, date(2027, 4, 6), Decimal('80.10'))
        del_pago = (pago.pk, date(2027, 4, 5), Decimal('300.50'))
        for caso, archivo, esperado in [
            ('en los dos', ['06/04/2027,001,80.10'], del_banco + del_pago),
            ('solo anotado', [], (None, None, None, *del_pago)),
            ('solo en el archivo', ['06/04/2027,002,80.10'], (*del_banco, None, None, None)),
        ]:
            with self.subTest(caso):
                fila = consultas.comparar(conciliar(self.usuario, *archivo))[-1]
                self.assertEqual(
                    (fila.fila, fila.fecha_banco, fila.monto_banco)
                    + (fila.pago, fila.fecha_anotada, fila.monto_anotado),
                    esperado,
                )


class PantallaResultadoTests(ConPagosAnotados):
    """El pago 00100001 coincide, el 00100002 tiene otro monto y el 00100003 no está anotado."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.usuario)
        self.anotar('00100001', date(2027, 4, 5))
        self.distinto = self.anotar('00100002', date(2027, 4, 6))
        self.conciliacion = conciliar(
            self.usuario,
            '05/04/2027,00100001,500',
            '06/04/2027,00100002,450',
            '07/04/2027,00100003,320',
        )
        self.pantalla = reverse('conciliacion', args=[self.conciliacion.pk])

    def test_muestra_solo_las_diferencias(self):
        respuesta = self.client.get(self.pantalla)
        for texto in ['abril.csv', '01/04/2027', '30/04/2027', 'Pepe', '00100002', '00100003']:
            with self.subTest(texto=texto):
                self.assertContains(respuesta, texto)
        self.assertNotContains(respuesta, '00100001')

    def test_lo_que_coincide_sale_si_se_pide(self):
        self.assertContains(self.client.get(f'{self.pantalla}?todos=1'), '00100001')

    def test_cuenta_cuantos_hay_de_cada_resultado(self):
        self.anotar('00100004', date(2027, 4, 8))
        self.anotar('00100005', date(2027, 4, 9))
        self.assertEqual(
            self.client.get(self.pantalla).context['resumen'],
            [
                ('Coincide', 1),
                ('Falta en el banco', 2),
                ('Falta en el sistema', 1),
                ('Monto distinto', 1),
            ],
        )

    def test_desde_la_diferencia_se_llega_al_pago(self):
        pago = reverse('admin:cobranza_pago_change', args=[self.distinto.pk])
        self.assertContains(self.client.get(self.pantalla), pago)

    def test_sin_diferencias_lo_dice(self):
        conciliacion = conciliar(
            self.usuario, '05/04/2027,00100001,500', '06/04/2027,00100002,500'
        )
        respuesta = self.client.get(reverse('conciliacion', args=[conciliacion.pk]))
        self.assertContains(respuesta, 'No hay diferencias')

    def test_sin_sesion_lleva_al_login(self):
        self.client.logout()
        respuesta = self.client.get(self.pantalla)
        self.assertRedirects(respuesta, f'/admin/login/?next={self.pantalla}')

    def test_sin_permiso_no_entra(self):
        self.client.force_login(crear_usuario('Ana', 'add_conciliacion'))
        self.assertEqual(self.client.get(self.pantalla).status_code, 403)
