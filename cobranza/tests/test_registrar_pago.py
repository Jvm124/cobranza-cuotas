from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import date
from decimal import Decimal
from threading import Barrier, BrokenBarrierError
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from cobranza import consultas, servicios
from cobranza.models import Modalidad, Pago

from .datos import crear_ciclo, crear_luis, crear_usuario, pagar, reloj_en

REPETIDA = 'Ese número de operación ya está registrado'


class RegistrarPagoTests(TestCase):
    def setUp(self):
        self.enterContext(reloj_en(2027, 2, 20))
        self.usuario = crear_usuario('Pepe')
        self.matricula = servicios.inscribir(
            crear_luis(), crear_ciclo(), Modalidad.CUOTAS, self.usuario
        )

    def saldo(self, numero):
        return self.matricula.cuotas.con_saldo().get(numero=numero).saldo

    def comprobar_rechazo(self, mensaje, numero=1, monto='300', **datos):
        antes = Pago.objects.count()
        with self.assertRaisesMessage(ValidationError, mensaje):
            pagar(self.matricula, numero, monto, **datos)
        self.assertEqual(Pago.objects.count(), antes)

    def test_rn03_acepta_un_pago_incompleto(self):
        pagar(self.matricula, 1, '300')
        self.assertEqual(self.saldo(1), Decimal(400))

    def test_rn03_varios_pagos_completan_la_cuota(self):
        pagar(self.matricula, 1, '300', '001')
        pagar(self.matricula, 1, '400', '002')
        self.assertEqual(self.saldo(1), 0)

    def test_rn03_avisa_que_sobra_antes_de_guardar(self):
        self.comprobar_rechazo('Sobran S/ 99.50: quedarán por devolver', monto='799.50')

    def test_rn03_al_confirmar_lo_que_sobra_queda_por_devolver(self):
        pago = pagar(self.matricula, 1, '799.50', confirmado=Decimal('99.50'))
        self.assertEqual(pago.por_devolver, Decimal('99.50'))
        self.assertEqual(self.saldo(1), 0)

    def test_rn03_se_confirma_el_monto_que_se_vio(self):
        """Vio S/ 99.50. Si ahora sobra otro monto, vuelve a preguntar."""
        vio = Decimal('99.50')
        self.comprobar_rechazo('Sobran S/ 199.50', monto='899.50', confirmado=vio)

    def test_rn03_el_monto_es_mayor_que_cero(self):
        for monto in ['0', '-5']:
            with self.subTest(monto=monto):
                self.comprobar_rechazo('El monto debe ser mayor que cero', monto=monto)

    def test_rn03_la_fecha_es_de_menos_de_un_anio_y_hasta_hoy(self):
        pagar(self.matricula, 1, '1', '001', fecha=date(2027, 2, 20))
        pagar(self.matricula, 1, '1', '002', fecha=date(2026, 2, 21))
        for fecha, mensaje in [
            (date(2027, 2, 21), 'La fecha del pago no puede ser futura'),
            (date(2026, 2, 20), 'Ese pago es de hace un año o más: revisa el año'),
        ]:
            with self.subTest(fecha=fecha):
                self.comprobar_rechazo(mensaje, fecha=fecha)

    def test_rn03_primero_se_completa_la_cuota_anterior(self):
        mensaje = 'La cuota 1 todavía tiene saldo: anota primero ese pago'
        self.comprobar_rechazo(mensaje, numero=2)
        pagar(self.matricula, 1, '700', '001')
        pagar(self.matricula, 2, '500', '002')
        self.assertEqual(self.saldo(2), 0)

    def test_rn04_no_repite_la_operacion(self):
        pagar(self.matricula, 1, '300')
        self.comprobar_rechazo(REPETIDA)

    def test_rn04_dos_personas_anotan_la_misma_a_la_vez(self):
        """La otra guarda justo después de nuestra revisión, y la base rechaza la segunda."""
        pagar(self.matricula, 1, '300')
        with patch.object(Pago, 'full_clean'):
            self.comprobar_rechazo(REPETIDA)

    def test_rn04_conserva_los_ceros_y_solo_lleva_numeros(self):
        pagar(self.matricula, 1, '300', '00123456')
        self.assertTrue(Pago.objects.filter(operacion='00123456').exists())
        for operacion in ['0012 3456', 'OP-123']:
            with self.subTest(operacion=operacion):
                self.comprobar_rechazo(
                    'El número de operación solo lleva números', operacion=operacion
                )

    def test_rn09_la_cuota_1_se_completa_hasta_su_vencimiento(self):
        with reloj_en(2027, 3, 1):
            pagar(self.matricula, 1, '300', '001', fecha=date(2027, 2, 26))
            self.assertEqual(self.saldo(1), Decimal(400))

            tarde = {'monto': '400', 'operacion': '002', 'fecha': date(2027, 2, 27)}
            mensaje = 'La cuota 1 ya venció: este pago quedará por devolver'
            self.comprobar_rechazo(mensaje, **tarde)
            pago = pagar(self.matricula, 1, confirmado=Decimal(400), **tarde)
        self.assertEqual(pago.por_devolver, Decimal(400))
        self.assertEqual(self.saldo(1), Decimal(400))

    def test_una_inscripcion_cancelada_no_recibe_pagos(self):
        servicios.cancelar_inscripcion(self.matricula, 'Era al contado', self.usuario)
        self.comprobar_rechazo('Esta inscripción está cancelada: no recibe pagos')


class PagarMoraTests(TestCase):
    """La cuota 2 vence el 31/03. Cada día de atraso suma S/ 0.05."""

    def setUp(self):
        self.usuario = crear_usuario('Pepe')
        with reloj_en(2027, 2, 20):
            self.matricula = servicios.inscribir(
                crear_luis(), crear_ciclo(), Modalidad.CUOTAS, self.usuario
            )
            pagar(self.matricula, 1, '700', '001')
        self.enterContext(reloj_en(2027, 4, 20))

    def pagar(self, numero, monto, operacion, dia, confirmado=None):
        """Anota un depósito hecho ese día de abril."""
        return pagar(
            self.matricula, numero, monto, operacion, date(2027, 4, dia), confirmado
        )

    def mora(self):
        return consultas.mora_pendiente(self.matricula, date(2027, 4, 20))

    def test_rn03_reparte_en_la_cuota_la_mora_y_por_devolver(self):
        """Es el ejemplo de docs/PLAN.md."""
        self.pagar(2, '500', '002', dia=10)
        self.assertEqual(self.mora(), Decimal('0.50'))
        pago = self.pagar(3, '600', '003', dia=20, confirmado=Decimal('99.50'))
        self.assertEqual((pago.a_mora, pago.por_devolver), (Decimal('0.50'), Decimal('99.50')))
        self.assertEqual(self.matricula.cuotas.con_saldo().get(numero=3).saldo, 0)
        self.assertEqual(self.mora(), 0)

    def test_rn03_un_deposito_paga_la_cuota_y_su_propia_mora(self):
        pago = self.pagar(2, '500.50', '002', dia=10)
        self.assertEqual((pago.a_mora, pago.por_devolver), (Decimal('0.50'), 0))

    def test_rn03_un_pago_incompleto_no_paga_mora(self):
        pago = self.pagar(2, '300', '002', dia=10)
        self.assertEqual((pago.a_mora, pago.por_devolver), (0, 0))

    def test_rn10_la_mora_se_puede_pagar_sola_y_en_partes(self):
        self.pagar(2, '500', '002', dia=10)
        pago = self.pagar(2, '0.20', '003', dia=15)
        self.assertEqual((pago.a_mora, pago.por_devolver), (Decimal('0.20'), 0))
        self.assertEqual(self.mora(), Decimal('0.30'))

    def test_rn10_se_puede_pagar_antes_de_completar_la_cuota_atrasada(self):
        """Debe toda la cuota 2. El depósito es solo por la mora y se anota en la cuota 1."""
        pago = self.pagar(1, '0.50', '002', dia=10)
        self.assertEqual((pago.a_mora, pago.por_devolver), (Decimal('0.50'), 0))
        self.assertEqual(self.mora(), Decimal('0.50'))

    def test_rn10_la_mora_se_cuenta_hasta_el_dia_del_deposito(self):
        """Depositó el 10/04 y se anota el 20/04: son 10 días y no 20."""
        pago = self.pagar(2, '501', '002', dia=10, confirmado=Decimal('0.50'))
        self.assertEqual((pago.a_mora, pago.por_devolver), (Decimal('0.50'), Decimal('0.50')))

    def test_rn05_al_anular_el_pago_vuelve_la_mora(self):
        self.pagar(2, '500', '002', dia=10)
        pago = self.pagar(2, '0.50', '003', dia=15)
        self.assertEqual(self.mora(), 0)
        servicios.anular_pago(pago, 'Era de otra persona', self.usuario)
        self.assertEqual(self.mora(), Decimal('0.50'))


class DosPagosALaVezTests(TransactionTestCase):
    """Usa dos conexiones de verdad, y por eso no puede ser un TestCase."""

    def test_rn03_dos_pagos_no_usan_el_mismo_saldo(self):
        self.enterContext(reloj_en(2027, 2, 20))
        matricula = servicios.inscribir(
            crear_luis(), crear_ciclo(), Modalidad.CUOTAS, crear_usuario('Pepe')
        )
        los_dos = Barrier(2)
        guardar = Pago.save

        def esperar_y_guardar(pago, *args, **kwargs):
            # Sin el bloqueo, los dos se encuentran aquí con el mismo saldo de S/ 700.
            with suppress(BrokenBarrierError):
                los_dos.wait(timeout=0.5)
            guardar(pago, *args, **kwargs)

        def anotar(operacion):
            try:
                pago = pagar(matricula, 1, '700', operacion, confirmado=Decimal(700))
                return pago.por_devolver
            finally:
                connection.close()

        with patch.object(Pago, 'save', esperar_y_guardar), ThreadPoolExecutor(2) as personas:
            por_devolver = sorted(personas.map(anotar, ['001', '002']))
        self.assertEqual(por_devolver, [0, 700])


class PantallaPagarTests(TestCase):
    def setUp(self):
        self.enterContext(reloj_en(2027, 2, 20))
        permisos = ['add_pago', 'view_matricula', 'view_cuota', 'view_pago']
        self.usuario = crear_usuario('Pepe', *permisos)
        self.client.force_login(self.usuario)
        self.matricula = servicios.inscribir(
            crear_luis(), crear_ciclo(), Modalidad.CUOTAS, self.usuario
        )
        self.pantalla = reverse('registrar_pago', args=[self.matricula.pk])
        self.pagina = reverse('admin:cobranza_matricula_change', args=[self.matricula.pk])

    def enviar(self, monto, **cambios):
        datos = {
            'cuota': self.matricula.cuotas.get(numero=1).pk,
            'operacion': '00123456',
            'fecha': '2027-02-20',
            'monto': monto,
        }
        return self.client.post(self.pantalla, datos | cambios, follow=True)

    def test_se_llega_desde_la_matricula(self):
        self.assertContains(self.client.get(self.pagina), self.pantalla)

    def test_propone_la_primera_cuota_con_saldo(self):
        pagar(self.matricula, 1, '700', '001')
        respuesta = self.client.get(self.pantalla)
        self.assertContains(respuesta, 'Cuota 1, vence el 26/02/2027: completa')
        cuota_2 = self.matricula.cuotas.get(numero=2)
        self.assertContains(
            respuesta,
            f'<option value="{cuota_2.pk}" selected>'
            'Cuota 2, vence el 31/03/2027: faltan S/ 500.00</option>',
            html=True,
        )

    def test_anota_el_pago_y_muestra_lo_que_falta(self):
        respuesta = self.enviar('300.50')
        self.assertRedirects(respuesta, self.pagina)
        self.assertContains(respuesta, 'Se anotó el pago de S/ 300.50 en la cuota 1')
        self.assertContains(respuesta, '399.50')
        self.assertContains(respuesta, '00123456')
        self.assertEqual(Pago.objects.get().registrado_por, self.usuario)

    def test_rn03_pide_confirmar_solo_si_sobra(self):
        casilla = 'Registrar de todos modos'
        self.assertNotContains(self.client.get(self.pantalla), casilla)
        respuesta = self.enviar('799.50')
        self.assertContains(respuesta, 'Sobran S/ 99.50: quedarán por devolver')
        self.assertContains(respuesta, casilla)
        respuesta = self.enviar('799.50', confirmado='99.50')
        self.assertContains(respuesta, 'Quedan S/ 99.50 por devolver')

    def test_rn03_si_cambia_el_monto_la_casilla_sale_sin_marcar(self):
        respuesta = self.enviar('899.50', confirmado='99.50')
        self.assertContains(
            respuesta,
            '<input type="checkbox" name="confirmado" value="199.50" id="id_confirmado">',
            html=True,
        )

    def test_rn10_muestra_la_mora_y_cuanto_se_pago(self):
        pagar(self.matricula, 1, '700', '001')
        self.assertNotContains(self.client.get(self.pantalla), 'Mora pendiente')
        with reloj_en(2027, 4, 10):
            self.client.force_login(self.usuario)
            pagar(self.matricula, 2, '500', '002')
            self.assertContains(self.client.get(self.pagina), 'S/ 0.50')
            self.assertContains(self.client.get(self.pantalla), 'Mora pendiente hoy: S/ 0.50')
            cuota_2 = self.matricula.cuotas.get(numero=2).pk
            respuesta = self.enviar('0.50', cuota=cuota_2, fecha='2027-04-10')
        self.assertContains(respuesta, 'S/ 0.50 fueron a la mora')

    def test_si_no_falta_nada_propone_la_ultima_cuota(self):
        """Ahí se anota un depósito que es solo por la mora."""
        for numero in range(1, 6):
            pagar(self.matricula, numero, '700' if numero == 1 else '500', f'00{numero}')
        cuota_5 = self.matricula.cuotas.get(numero=5)
        self.assertContains(self.client.get(self.pantalla), f'value="{cuota_5.pk}" selected')

    def test_rn04_muestra_el_mensaje_de_la_regla(self):
        self.enviar('300')
        self.assertContains(self.enviar('300'), REPETIDA)

    def test_sin_sesion_lleva_al_login(self):
        self.client.logout()
        respuesta = self.client.get(self.pantalla)
        self.assertRedirects(respuesta, f'/admin/login/?next={self.pantalla}')

    def test_sin_permiso_no_entra(self):
        self.client.force_login(crear_usuario('Ana', 'view_pago', 'view_matricula'))
        self.assertEqual(self.client.get(self.pantalla).status_code, 403)
        self.enviar('300')
        self.assertFalse(Pago.objects.exists())
