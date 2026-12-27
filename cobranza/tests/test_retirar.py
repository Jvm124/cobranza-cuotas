from datetime import date

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from cobranza import servicios
from cobranza.models import EstadoMatricula, Matricula, Modalidad

from .datos import crear_ciclo, crear_luis, crear_usuario, pagar, reloj_en


class RetirarTests(TestCase):
    """Luis se inscribió el 01/02 de noche. Avisa el 14/05 que se retira y se anota el 17/05."""

    def setUp(self):
        self.usuario = crear_usuario('Pepe')
        with reloj_en(2027, 2, 1, 20):
            self.matricula = servicios.inscribir(
                crear_luis(), crear_ciclo(), Modalidad.CUOTAS, self.usuario
            )
            self.pago = pagar(self.matricula, 1, '700')
        self.enterContext(reloj_en(2027, 5, 17))

    def retirar(self, fecha=date(2027, 5, 14)):
        return servicios.retirar(self.matricula, fecha, self.usuario)

    def comprobar_rechazo(self, mensaje, *datos):
        with self.assertRaisesMessage(ValidationError, mensaje):
            self.retirar(*datos)

    def test_rn07_guarda_el_dia_en_que_aviso_y_quien_lo_anoto(self):
        self.retirar()
        self.matricula.refresh_from_db()
        self.assertEqual(self.matricula.estado, EstadoMatricula.RETIRADA)
        self.assertEqual(self.matricula.fecha_retiro, date(2027, 5, 14))
        self.assertEqual(self.matricula.retiro_anotado_por, self.usuario)
        self.assertEqual(self.matricula.retiro_anotado_el, timezone.now())

    def test_rn07_solo_se_retira_un_matriculado(self):
        """Le falta un céntimo de la cuota 1."""
        servicios.anular_pago(self.pago, 'El monto era otro', self.usuario)
        pagar(self.matricula, 1, '699.99', fecha=date(2027, 2, 1))
        self.comprobar_rechazo('Solo se puede retirar a un estudiante matriculado')

    def test_rn07_no_se_retira_dos_veces(self):
        self.retirar()
        self.comprobar_rechazo('Esta matrícula ya está retirada')

    def test_rn07_la_fecha_va_desde_la_inscripcion_hasta_hoy(self):
        for fecha, mensaje in [
            (date(2027, 1, 31), 'El retiro no puede ser anterior a la inscripción, del 01/02/2027'),
            (date(2027, 5, 18), 'La fecha del retiro no puede ser futura'),
        ]:
            with self.subTest(fecha=fecha):
                self.comprobar_rechazo(mensaje, fecha)
        for fecha in [date(2027, 2, 1), date(2027, 5, 17)]:
            with self.subTest(fecha=fecha):
                self.assertEqual(self.retirar(fecha).fecha_retiro, fecha)
                Matricula.objects.update(estado=EstadoMatricula.INSCRITA)

    def test_rn07_despues_sigue_pagando(self):
        self.retirar()
        pagar(self.matricula, 2, '500', '002', date(2027, 3, 31))
        self.assertEqual(self.matricula.cuotas.con_saldo().get(numero=2).saldo, 0)

    def test_rn14_una_retirada_no_se_cancela(self):
        self.retirar()
        with self.assertRaisesMessage(ValidationError, 'Esta inscripción ya está retirada'):
            servicios.cancelar_inscripcion(self.matricula, 'Se retiró', self.usuario)


class PantallaRetirarTests(TestCase):
    def setUp(self):
        self.enterContext(reloj_en(2027, 2, 20))
        self.usuario = crear_usuario('Pepe', 'change_matricula', 'view_matricula')
        self.client.force_login(self.usuario)
        self.matricula = servicios.inscribir(
            crear_luis(), crear_ciclo(), Modalidad.CUOTAS, self.usuario
        )
        self.pago = pagar(self.matricula, 1, '700')
        self.pantalla = reverse('retirar', args=[self.matricula.pk])
        self.pagina = reverse('admin:cobranza_matricula_change', args=[self.matricula.pk])

    def test_se_llega_desde_la_matricula_solo_si_esta_matriculado(self):
        self.assertContains(self.client.get(self.pagina), self.pantalla)
        servicios.anular_pago(self.pago, 'Era de otra persona', self.usuario)
        self.assertNotContains(self.client.get(self.pagina), self.pantalla)

    def test_abrir_la_pantalla_no_retira(self):
        self.assertContains(self.client.get(self.pantalla), 'Seguirá debiendo todas sus cuotas')
        self.matricula.refresh_from_db()
        self.assertEqual(self.matricula.estado, EstadoMatricula.INSCRITA)

    def test_retira_y_muestra_la_fecha(self):
        respuesta = self.client.post(self.pantalla, {'fecha': '2027-02-20'}, follow=True)
        self.assertRedirects(respuesta, self.pagina)
        self.assertContains(respuesta, 'Se retiró a Pérez, Luis, ciclo 2027-1')
        self.assertContains(respuesta, '20 de febrero de 2027')
        self.assertNotContains(respuesta, self.pantalla)

    def test_rn07_muestra_el_mensaje_de_la_regla(self):
        respuesta = self.client.post(self.pantalla, {'fecha': '2027-02-21'})
        self.assertContains(respuesta, 'La fecha del retiro no puede ser futura')

    def test_sin_sesion_lleva_al_login(self):
        self.client.logout()
        respuesta = self.client.get(self.pantalla)
        self.assertRedirects(respuesta, f'/admin/login/?next={self.pantalla}')

    def test_sin_permiso_no_entra(self):
        self.client.force_login(crear_usuario('Ana', 'view_matricula'))
        respuesta = self.client.post(self.pantalla, {'fecha': '2027-02-20'})
        self.assertEqual(respuesta.status_code, 403)
