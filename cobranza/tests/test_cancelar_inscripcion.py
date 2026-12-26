from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from cobranza import servicios
from cobranza.models import EstadoMatricula, Modalidad

from .datos import crear_ciclo, crear_luis, crear_usuario, reloj_en


class CancelarInscripcionTests(TestCase):
    def setUp(self):
        self.enterContext(reloj_en(2027, 2, 1))
        self.usuario = crear_usuario('Pepe')
        self.luis = crear_luis()
        self.ciclo = crear_ciclo()
        self.matricula = self.inscribir(Modalidad.CONTADO)

    def inscribir(self, modalidad):
        return servicios.inscribir(self.luis, self.ciclo, modalidad, self.usuario)

    def cancelar(self, motivo='Era en cuotas'):
        return servicios.cancelar_inscripcion(self.matricula, motivo, self.usuario)

    def test_rn14_guarda_el_motivo_quien_y_cuando(self):
        self.cancelar()
        self.matricula.refresh_from_db()
        self.assertEqual(self.matricula.estado, EstadoMatricula.CANCELADA)
        self.assertEqual(self.matricula.motivo_cancelacion, 'Era en cuotas')
        self.assertEqual(self.matricula.cancelada_por, self.usuario)
        self.assertEqual(self.matricula.cancelada_el, timezone.now())

    def test_rn14_pide_un_motivo(self):
        for motivo in ['', '   ']:
            with (
                self.subTest(motivo=motivo),
                self.assertRaisesMessage(ValidationError, 'Escribe el motivo de la cancelación'),
            ):
                self.cancelar(motivo)

    def test_rn14_no_se_cancela_dos_veces(self):
        self.cancelar()
        with self.assertRaisesMessage(ValidationError, 'Esta inscripción ya está cancelada'):
            self.cancelar('Otro motivo')

    def test_rn14_despues_se_inscribe_en_la_modalidad_correcta(self):
        self.cancelar()
        self.assertEqual(self.inscribir(Modalidad.CUOTAS).cuotas.count(), 5)


class PantallaCancelarTests(TestCase):
    def setUp(self):
        self.enterContext(reloj_en(2027, 2, 1))
        self.usuario = crear_usuario('Pepe', 'change_matricula', 'view_matricula')
        self.client.force_login(self.usuario)
        self.matricula = servicios.inscribir(
            crear_luis(), crear_ciclo(), Modalidad.CONTADO, self.usuario
        )
        self.pantalla = reverse('cancelar_inscripcion', args=[self.matricula.pk])
        self.pagina = reverse('admin:cobranza_matricula_change', args=[self.matricula.pk])

    def test_se_llega_desde_la_matricula(self):
        self.assertContains(self.client.get(self.pagina), self.pantalla)

    def test_abrir_la_pantalla_no_cancela(self):
        self.assertContains(self.client.get(self.pantalla), 'No se puede deshacer')
        self.matricula.refresh_from_db()
        self.assertEqual(self.matricula.estado, EstadoMatricula.INSCRITA)

    def test_cancela_y_muestra_el_motivo(self):
        respuesta = self.client.post(self.pantalla, {'motivo': 'Era en cuotas'}, follow=True)
        self.assertRedirects(respuesta, self.pagina)
        self.assertContains(respuesta, 'Se canceló la inscripción de Pérez, Luis, ciclo 2027-1')
        self.assertContains(respuesta, 'Era en cuotas')
        self.assertNotContains(respuesta, self.pantalla)

    def test_rn14_muestra_el_mensaje_de_la_regla(self):
        servicios.cancelar_inscripcion(self.matricula, 'Era en cuotas', self.usuario)
        for motivo, mensaje in [
            ('', 'Escribe el motivo de la cancelación'),
            ('Otro motivo', 'Esta inscripción ya está cancelada'),
        ]:
            with self.subTest(motivo=motivo):
                self.assertContains(self.client.post(self.pantalla, {'motivo': motivo}), mensaje)

    def test_sin_sesion_lleva_al_login(self):
        self.client.logout()
        respuesta = self.client.get(self.pantalla)
        self.assertRedirects(respuesta, f'/admin/login/?next={self.pantalla}')

    def test_sin_permiso_no_entra(self):
        self.client.force_login(crear_usuario('Ana', 'view_matricula'))
        self.assertEqual(self.client.post(self.pantalla, {'motivo': 'x'}).status_code, 403)
