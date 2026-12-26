from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from cobranza import servicios
from cobranza.models import EstadoPago, Modalidad, Pago

from .datos import crear_ciclo, crear_luis, crear_usuario, pagar, reloj_en


class AnularPagoTests(TestCase):
    def setUp(self):
        self.enterContext(reloj_en(2027, 2, 20))
        self.usuario = crear_usuario('Pepe')
        self.luis = crear_luis()
        self.ciclo = crear_ciclo()
        self.matricula = self.inscribir(Modalidad.CONTADO)
        self.pago = pagar(self.matricula, 1, '700')

    def inscribir(self, modalidad):
        return servicios.inscribir(self.luis, self.ciclo, modalidad, self.usuario)

    def anular(self, motivo='El monto era otro'):
        return servicios.anular_pago(self.pago, motivo, self.usuario)

    def cancelar(self):
        return servicios.cancelar_inscripcion(self.matricula, 'Era en cuotas', self.usuario)

    def test_rn05_guarda_el_motivo_quien_y_cuando(self):
        self.anular()
        self.pago.refresh_from_db()
        self.assertEqual(self.pago.estado, EstadoPago.ANULADO)
        self.assertEqual(self.pago.motivo_anulacion, 'El monto era otro')
        self.assertEqual(self.pago.anulado_por, self.usuario)
        self.assertEqual(self.pago.anulado_el, timezone.now())

    def test_rn05_un_pago_anulado_no_cuenta_en_el_saldo(self):
        self.assertEqual(self.matricula.cuotas.con_saldo().get().saldo, Decimal(2000))
        self.anular()
        self.assertEqual(self.matricula.cuotas.con_saldo().get().saldo, Decimal(2700))

    def test_rn05_pide_un_motivo(self):
        for motivo in ['', '   ']:
            with (
                self.subTest(motivo=motivo),
                self.assertRaisesMessage(ValidationError, 'Escribe el motivo de la anulación'),
            ):
                self.anular(motivo)

    def test_rn05_no_se_anula_dos_veces(self):
        self.anular()
        with self.assertRaisesMessage(ValidationError, 'Este pago ya está anulado'):
            self.anular('Otro motivo')

    def test_rn14_no_se_cancela_una_inscripcion_con_pagos(self):
        mensaje = 'Esta inscripción tiene pagos: anúlalos primero'
        with self.assertRaisesMessage(ValidationError, mensaje):
            self.cancelar()

    def test_rn14_el_pago_pasa_a_la_inscripcion_correcta(self):
        """El ejemplo del plan: era en cuotas y ya pagó S/ 700 al contado."""
        self.anular()
        self.cancelar()
        en_cuotas = self.inscribir(Modalidad.CUOTAS)
        pagar(en_cuotas, 1, '700', self.pago.operacion)
        self.assertEqual(en_cuotas.cuotas.con_saldo().get(numero=1).saldo, 0)


class PantallaAnularTests(TestCase):
    def setUp(self):
        self.enterContext(reloj_en(2027, 2, 20))
        permisos = ['change_pago', 'view_pago', 'view_matricula', 'view_cuota']
        self.usuario = crear_usuario('Pepe', *permisos)
        self.client.force_login(self.usuario)
        matricula = servicios.inscribir(
            crear_luis(), crear_ciclo(), Modalidad.CUOTAS, self.usuario
        )
        self.pago = pagar(matricula, 1, '300')
        self.pantalla = reverse('anular_pago', args=[self.pago.pk])
        self.pagina = reverse('admin:cobranza_pago_change', args=[self.pago.pk])

    def test_se_llega_desde_el_pago(self):
        self.assertContains(self.client.get(self.pagina), self.pantalla)

    def test_abrir_la_pantalla_no_anula(self):
        self.assertContains(self.client.get(self.pantalla), 'No se puede deshacer')
        self.pago.refresh_from_db()
        self.assertEqual(self.pago.estado, EstadoPago.VIGENTE)

    def test_anula_y_muestra_el_motivo(self):
        respuesta = self.client.post(self.pantalla, {'motivo': 'El monto era otro'}, follow=True)
        self.assertContains(respuesta, 'Se anuló el pago con la operación 00123456')
        respuesta = self.client.get(self.pagina)
        self.assertContains(respuesta, 'El monto era otro')
        self.assertNotContains(respuesta, self.pantalla)

    def test_rn05_muestra_el_mensaje_de_la_regla(self):
        respuesta = self.client.post(self.pantalla, {'motivo': ''})
        self.assertContains(respuesta, 'Escribe el motivo de la anulación')

    def test_sin_sesion_lleva_al_login(self):
        self.client.logout()
        respuesta = self.client.get(self.pantalla)
        self.assertRedirects(respuesta, f'/admin/login/?next={self.pantalla}')

    def test_sin_permiso_no_entra(self):
        self.client.force_login(crear_usuario('Ana', 'view_pago'))
        self.assertEqual(self.client.post(self.pantalla, {'motivo': 'x'}).status_code, 403)

    def test_rn05_ni_el_superusuario_lo_cambia_en_el_panel(self):
        self.client.force_login(get_user_model().objects.create_superuser(username='Jefe'))
        for accion, argumentos in [
            ('add', []),
            ('change', [self.pago.pk]),
            ('delete', [self.pago.pk]),
        ]:
            url = reverse(f'admin:cobranza_pago_{accion}', args=argumentos)
            with self.subTest(accion=accion):
                self.assertEqual(self.client.post(url, {'post': 'yes'}).status_code, 403)
        self.assertEqual(Pago.objects.count(), 1)
