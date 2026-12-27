from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from cobranza import servicios
from cobranza.models import Modalidad

from .datos import a_la_vez, crear_ciclo, crear_luis, crear_usuario, pagar, reloj_en

YA_DEVUELTO = 'Este dinero ya fue devuelto'


class DevolverTests(TestCase):
    """Luis pagó S/ 799.50 por la cuota 1, que cuesta S/ 700. Quedan S/ 99.50 por devolver."""

    def setUp(self):
        self.enterContext(reloj_en(2027, 2, 20))
        self.usuario = crear_usuario('Pepe')
        self.matricula = servicios.inscribir(
            crear_luis(), crear_ciclo(), Modalidad.CUOTAS, self.usuario
        )
        self.pago = pagar(self.matricula, 1, '799.50', confirmado=Decimal('99.50'))

    def devolver(self, monto='99.50'):
        return servicios.devolver(self.pago, Decimal(monto), self.usuario)

    def comprobar_rechazo(self, mensaje, *datos):
        with self.assertRaisesMessage(ValidationError, mensaje):
            self.devolver(*datos)

    def test_rn12_queda_cuanto_quien_y_cuando(self):
        self.devolver()
        self.pago.refresh_from_db()
        self.assertEqual(self.pago.devuelto, Decimal('99.50'))
        self.assertEqual(self.pago.devuelto_por, self.usuario)
        self.assertEqual(self.pago.devuelto_el, timezone.now())
        self.assertEqual(self.pago.falta_devolver(), 0)

    def test_rn12_se_devuelve_una_sola_vez(self):
        self.devolver()
        self.comprobar_rechazo(YA_DEVUELTO)

    def test_rn12_solo_si_hay_dinero_por_devolver(self):
        mensaje = 'Este pago no tiene dinero por devolver'
        servicios.anular_pago(self.pago, 'El monto era otro', self.usuario)
        self.comprobar_rechazo(mensaje)
        self.pago = pagar(self.matricula, 1, '700')
        self.comprobar_rechazo(mensaje)

    def test_rn12_se_marca_el_monto_que_se_vio(self):
        """La página decía S/ 50. Ahora son S/ 99.50, y nadie entregó esa diferencia."""
        self.comprobar_rechazo('El monto por devolver cambió: vuelve a la lista', '50')

    def test_rn05_un_pago_devuelto_no_se_anula(self):
        self.devolver()
        mensaje = 'El dinero de este pago ya se devolvió: no se puede anular'
        with self.assertRaisesMessage(ValidationError, mensaje):
            servicios.anular_pago(self.pago, 'El monto era otro', self.usuario)


class DosDevolucionesALaVezTests(TransactionTestCase):
    """Usa dos conexiones de verdad, y por eso no puede ser un TestCase."""

    def test_rn12_dos_personas_no_devuelven_lo_mismo(self):
        self.enterContext(reloj_en(2027, 2, 20))
        personas = [crear_usuario('Pepe'), crear_usuario('Ana')]
        matricula = servicios.inscribir(
            crear_luis(), crear_ciclo(), Modalidad.CUOTAS, personas[0]
        )
        pago = pagar(matricula, 1, '800', confirmado=Decimal(100))

        def devolver(persona):
            try:
                return servicios.devolver(pago, Decimal(100), persona).devuelto
            except ValidationError as error:
                return error.message

        self.assertCountEqual(a_la_vez(devolver, personas), [100, YA_DEVUELTO])


class PantallaDevolucionesTests(TestCase):
    """Luis tiene S/ 99.50 por devolver."""

    def setUp(self):
        self.enterContext(reloj_en(2027, 2, 20))
        self.usuario = crear_usuario('Pepe', 'devolver', 'view_pago', 'change_pago')
        self.client.force_login(self.usuario)
        self.matricula = servicios.inscribir(
            crear_luis(), crear_ciclo(), Modalidad.CUOTAS, self.usuario
        )
        self.pago = pagar(self.matricula, 1, '799.50', confirmado=Decimal('99.50'))
        self.pantalla = reverse('devolver', args=[self.pago.pk])
        self.pagina = reverse('admin:cobranza_pago_change', args=[self.pago.pk])

    def enviar(self, monto='99.50'):
        return self.client.post(self.pantalla, {'monto': monto}, follow=True)

    def test_la_lista_muestra_a_quien_cuanto_y_de_que_pago(self):
        respuesta = self.client.get('/devoluciones/')
        for texto in ['01234567', 'Pérez, Luis', '2027-1', '00123456', '99.50', self.pantalla]:
            with self.subTest(texto=texto):
                self.assertContains(respuesta, texto)

    def test_la_lista_no_muestra_un_pago_anulado(self):
        servicios.anular_pago(self.pago, 'Era de otra persona', self.usuario)
        self.assertContains(self.client.get('/devoluciones/'), 'No hay dinero por devolver')

    def test_se_llega_desde_el_pago(self):
        self.assertContains(self.client.get(self.pagina), self.pantalla)

    def test_abrir_la_pantalla_no_lo_marca(self):
        respuesta = self.client.get(self.pantalla)
        self.assertContains(respuesta, '<input type="hidden" name="monto" value="99.50"')
        self.pago.refresh_from_db()
        self.assertEqual(self.pago.devuelto, 0)

    def test_lo_marca_y_sale_de_la_lista(self):
        respuesta = self.enviar()
        self.assertRedirects(respuesta, '/devoluciones/')
        self.assertContains(respuesta, 'Se marcaron S/ 99.50 como devueltos a Pérez, Luis')
        self.assertContains(respuesta, 'No hay dinero por devolver')

    def test_despues_el_pago_no_se_anula_ni_se_devuelve_otra_vez(self):
        self.enviar()
        respuesta = self.client.get(self.pagina)
        self.assertContains(respuesta, 'Devuelto por')
        self.assertNotContains(respuesta, self.pantalla)
        self.assertNotContains(respuesta, reverse('anular_pago', args=[self.pago.pk]))

    def test_rn12_muestra_el_mensaje_de_la_regla(self):
        self.enviar()
        self.assertContains(self.enviar(), YA_DEVUELTO)

    def test_sin_sesion_lleva_al_login(self):
        self.client.logout()
        for pantalla in ['/devoluciones/', self.pantalla]:
            with self.subTest(pantalla=pantalla):
                respuesta = self.client.get(pantalla)
                self.assertRedirects(respuesta, f'/admin/login/?next={pantalla}')

    def test_sin_permiso_no_entra(self):
        self.client.force_login(crear_usuario('Ana', 'change_pago', 'view_pago'))
        self.assertNotContains(self.client.get(self.pagina), self.pantalla)
        self.assertEqual(self.client.get('/devoluciones/').status_code, 403)
        self.assertEqual(self.enviar().status_code, 403)
