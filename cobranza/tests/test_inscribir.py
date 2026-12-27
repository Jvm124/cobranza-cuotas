from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from cobranza import servicios
from cobranza.models import Cuota, Estudiante, Matricula, Modalidad

from .datos import crear_ciclo, crear_luis, crear_usuario, pagar, reloj_en

YA_INSCRITO = 'Este estudiante ya está inscrito en este ciclo'


class InscribirTests(TestCase):
    def setUp(self):
        self.enterContext(reloj_en(2027, 2, 1))
        self.usuario = crear_usuario('Pepe')
        self.luis = crear_luis()
        self.ciclo = crear_ciclo()

    def inscribir(self, modalidad=Modalidad.CUOTAS):
        return servicios.inscribir(self.luis, self.ciclo, modalidad, self.usuario)

    def test_rn01_en_cuotas_copia_las_5_del_calendario(self):
        cuotas = self.inscribir().cuotas.order_by('numero')
        self.assertEqual(
            list(cuotas.values_list('numero', 'vencimiento', 'monto')),
            [
                (1, date(2027, 2, 26), Decimal(700)),
                (2, date(2027, 3, 31), Decimal(500)),
                (3, date(2027, 4, 30), Decimal(500)),
                (4, date(2027, 5, 31), Decimal(500)),
                (5, date(2027, 6, 30), Decimal(500)),
            ],
        )

    def test_rn01_al_contado_es_una_sola_cuota(self):
        cuota = self.inscribir(Modalidad.CONTADO).cuotas.get()
        self.assertEqual((cuota.numero, cuota.monto), (1, Decimal(2700)))

    def test_rn01_no_se_inscribe_dos_veces(self):
        self.inscribir()
        with self.assertRaisesMessage(ValidationError, YA_INSCRITO):
            self.inscribir()

    def test_rn01_dos_personas_lo_inscriben_a_la_vez(self):
        """La otra guarda justo después de nuestra revisión, y la base rechaza la segunda."""
        self.inscribir()
        with (
            patch.object(Matricula, 'full_clean'),
            self.assertRaisesMessage(ValidationError, YA_INSCRITO),
        ):
            self.inscribir()

    def test_rn01_se_inscribe_hasta_el_ultimo_minuto_del_vencimiento(self):
        with reloj_en(2027, 2, 26, 23, 59):
            self.inscribir()

    def test_rn01_no_se_inscribe_al_dia_siguiente(self):
        mensaje = 'La cuota 1 venció el 26/02/2027. Ya no se puede inscribir en este ciclo'
        with reloj_en(2027, 2, 27), self.assertRaisesMessage(ValidationError, mensaje):
            self.inscribir()

    def test_rn01_administracion_inscribe_fuera_de_fecha_con_un_motivo(self):
        ana = crear_usuario('Ana', 'inscribir_fuera_de_fecha')
        with reloj_en(2027, 4, 15):
            for motivo in ['', '   ']:
                with (
                    self.subTest(motivo=motivo),
                    self.assertRaisesMessage(ValidationError, 'escribe el motivo'),
                ):
                    servicios.inscribir(self.luis, self.ciclo, Modalidad.CUOTAS, ana, motivo)
            matricula = servicios.inscribir(
                self.luis, self.ciclo, Modalidad.CUOTAS, ana, 'Era en cuotas'
            )
        self.assertEqual(matricula.motivo_fuera_de_fecha, 'Era en cuotas')
        self.assertEqual(matricula.cuotas.count(), 5)

    def test_rn01_un_error_descubierto_tarde_se_corrige(self):
        """Luis pagó a tiempo, pero lo inscribieron al contado y lo notan en abril."""
        ana = crear_usuario('Ana', 'inscribir_fuera_de_fecha')
        a_tiempo = date(2027, 2, 1)
        error = servicios.inscribir(self.luis, self.ciclo, Modalidad.CONTADO, ana)
        pago = pagar(error, 1, '700', fecha=a_tiempo)
        with reloj_en(2027, 4, 15):
            servicios.anular_pago(pago, 'Era en cuotas', ana)
            servicios.cancelar_inscripcion(error, 'Era en cuotas', ana)
            correcta = servicios.inscribir(
                self.luis, self.ciclo, Modalidad.CUOTAS, ana, 'Era en cuotas'
            )
            pago = pagar(correcta, 1, '700', fecha=a_tiempo)
        self.assertEqual(pago.por_devolver, 0)

    def test_rn01_a_tiempo_no_queda_un_motivo(self):
        matricula = servicios.inscribir(
            self.luis, self.ciclo, Modalidad.CUOTAS, self.usuario, 'No hacía falta'
        )
        self.assertEqual(matricula.motivo_fuera_de_fecha, '')

    def test_si_falla_una_cuota_no_queda_la_matricula(self):
        with patch.object(Cuota, 'save', side_effect=RuntimeError), self.assertRaises(RuntimeError):
            self.inscribir()
        self.assertFalse(Matricula.objects.exists())


class DeudaAnteriorTests(TestCase):
    """El 10/07 Luis quiere inscribirse en el 2027-2. Su cuota 5 del 2027-1 venció el 30/06."""

    def setUp(self):
        self.usuario = crear_usuario('Pepe')
        self.luis = crear_luis()
        with reloj_en(2027, 2, 1):
            self.anterior = self.inscribir(crear_ciclo())
        self.nuevo = crear_ciclo('2027-2', dias_despues=184)
        self.enterContext(reloj_en(2027, 7, 10))

    def inscribir(self, ciclo):
        return servicios.inscribir(self.luis, ciclo, Modalidad.CUOTAS, self.usuario)

    def pagar_a_tiempo(self, hasta):
        """Paga desde la cuota 1 hasta esa, todas el 01/02."""
        for cuota in self.anterior.cuotas.filter(numero__lte=hasta).order_by('numero'):
            operacion = f'00{cuota.numero}'
            pagar(self.anterior, cuota.numero, cuota.monto, operacion, date(2027, 2, 1))

    def comprobar_deuda(self, monto):
        mensaje = f'Este estudiante debe S/ {monto} del ciclo 2027-1. Debe pagarlo antes'
        with self.assertRaisesMessage(ValidationError, mensaje):
            self.inscribir(self.nuevo)

    def test_rn11_no_se_inscribe_con_una_cuota_atrasada(self):
        self.pagar_a_tiempo(hasta=4)
        self.comprobar_deuda('500.50')

    def test_rn11_cuenta_tambien_la_cuota_que_no_vencio(self):
        self.pagar_a_tiempo(hasta=4)
        with reloj_en(2027, 6, 20):
            self.comprobar_deuda('500.00')

    def test_rn11_se_inscribe_cuando_paga_tambien_la_mora(self):
        self.pagar_a_tiempo(hasta=4)
        pagar(self.anterior, 5, '500', '005')
        self.comprobar_deuda('0.50')
        pagar(self.anterior, 5, '0.50', '006')
        self.assertEqual(self.inscribir(self.nuevo).ciclo, self.nuevo)

    def test_rn11_no_debe_quien_no_completo_la_cuota_1(self):
        pagar(self.anterior, 1, '300', '001', date(2027, 2, 1))
        self.assertEqual(self.inscribir(self.nuevo).ciclo, self.nuevo)

    def test_rn11_la_deuda_de_otra_persona_no_cuenta(self):
        self.pagar_a_tiempo(hasta=1)
        ana = Estudiante.objects.create(documento='11111111', nombres='Ana', apellidos='Díaz')
        servicios.inscribir(ana, self.nuevo, Modalidad.CUOTAS, self.usuario)
        self.assertTrue(ana.matriculas.exists())

    def test_rn11_la_deuda_de_un_ciclo_posterior_no_cuenta(self):
        self.pagar_a_tiempo(hasta=1)
        jefe = crear_usuario('Jefe', 'inscribir_fuera_de_fecha')
        pasado = crear_ciclo('2026-2')
        servicios.inscribir(self.luis, pasado, Modalidad.CUOTAS, jefe, 'Nadie lo inscribió')
        self.assertTrue(pasado.matriculas.exists())

    def test_rn11_en_el_mismo_ciclo_avisa_que_ya_esta_inscrito(self):
        self.pagar_a_tiempo(hasta=1)
        with reloj_en(2027, 2, 10), self.assertRaisesMessage(ValidationError, YA_INSCRITO):
            self.inscribir(self.anterior.ciclo)


class PantallaInscribirTests(TestCase):
    def setUp(self):
        self.enterContext(reloj_en(2027, 2, 1))
        self.usuario = crear_usuario('Pepe', 'add_matricula', 'view_matricula', 'view_cuota')
        self.client.force_login(self.usuario)
        crear_luis()
        self.ciclo = crear_ciclo()

    def enviar(self, dni='01234567', **otros):
        datos = {'estudiante': dni, 'ciclo': self.ciclo.pk, 'modalidad': Modalidad.CUOTAS}
        return self.client.post(reverse('inscribir'), datos | otros, follow=True)

    def test_inscribe_y_muestra_las_cuotas(self):
        respuesta = self.enviar()
        matricula = Matricula.objects.get()
        self.assertRedirects(
            respuesta, reverse('admin:cobranza_matricula_change', args=[matricula.pk])
        )
        self.assertContains(respuesta, 'Se inscribió a Pérez, Luis, ciclo 2027-1')
        # Cada cuota muestra su monto y, como nadie pagó, el mismo saldo.
        self.assertContains(respuesta, '700.00', count=2)
        self.assertContains(respuesta, '500.00', count=8)

    def test_quien_inscribe_sale_de_la_sesion(self):
        self.enviar()
        self.assertEqual(Matricula.objects.get().inscrita_por, self.usuario)

    def test_rn01_muestra_el_mensaje_de_la_regla(self):
        self.enviar()
        self.assertContains(self.enviar(), YA_INSCRITO)

    def test_rn01_pide_el_motivo_solo_fuera_de_fecha(self):
        permisos = ['add_matricula', 'view_matricula', 'inscribir_fuera_de_fecha']
        self.client.force_login(crear_usuario('Ana', *permisos))
        self.assertNotContains(self.client.get(reverse('inscribir')), 'Motivo:')
        with reloj_en(2027, 2, 27):
            self.client.force_login(get_user_model().objects.get(username='Ana'))
            self.assertContains(self.enviar(), 'Motivo:')
            # Con otro error, el motivo ya escrito sigue a la vista.
            respuesta = self.enviar('99999999', motivo='Era en cuotas')
            self.assertContains(respuesta, 'Motivo:')
            self.assertContains(self.enviar(motivo='Era en cuotas'), 'Era en cuotas')

    def test_avisa_si_el_dni_no_existe(self):
        self.assertContains(self.enviar('99999999'), 'No hay un estudiante con ese DNI')

    def test_avisa_si_no_hay_ciclos(self):
        self.ciclo.delete()
        self.assertContains(self.client.get(reverse('inscribir')), 'Todavía no hay ciclos')

    def test_sin_sesion_lleva_al_login(self):
        self.client.logout()
        respuesta = self.client.get(reverse('inscribir'))
        self.assertRedirects(respuesta, '/admin/login/?next=/inscribir/')

    def test_sin_permiso_no_entra(self):
        self.client.force_login(crear_usuario('Ana'))
        self.assertEqual(self.client.get(reverse('inscribir')).status_code, 403)
