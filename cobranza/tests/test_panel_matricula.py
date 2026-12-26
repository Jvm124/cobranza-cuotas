from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from cobranza import servicios
from cobranza.models import Matricula, Modalidad

from .datos import crear_ciclo, crear_luis, reloj_en


class PanelMatriculaTests(TestCase):
    def setUp(self):
        self.enterContext(reloj_en(2027, 2, 1))
        self.jefe = get_user_model().objects.create_superuser(username='Jefe')
        self.client.force_login(self.jefe)
        self.ciclo = crear_ciclo()
        self.matricula = servicios.inscribir(
            crear_luis(), self.ciclo, Modalidad.CUOTAS, self.jefe
        )

    def test_la_lista_lleva_a_inscribir(self):
        respuesta = self.client.get(reverse('admin:cobranza_matricula_changelist'))
        self.assertContains(respuesta, 'Pérez, Luis')
        self.assertContains(respuesta, reverse('inscribir'))

    def test_ni_el_superusuario_la_cambia_en_el_panel(self):
        for accion, argumentos in [
            ('add', []),
            ('change', [self.matricula.pk]),
            ('delete', [self.matricula.pk]),
        ]:
            url = reverse(f'admin:cobranza_matricula_{accion}', args=argumentos)
            with self.subTest(accion=accion):
                self.assertEqual(self.client.post(url, {'post': 'yes'}).status_code, 403)
        self.assertEqual(Matricula.objects.count(), 1)

    def test_rn13_un_ciclo_con_inscritos_no_se_cambia(self):
        pagina = reverse('admin:cobranza_ciclo_change', args=[self.ciclo.pk])
        self.assertContains(
            self.client.get(pagina),
            'Este ciclo ya tiene inscritos: su calendario y su mora no se pueden cambiar',
        )
        self.assertEqual(self.client.post(pagina, {'mora_por_dia': '0.10'}).status_code, 403)

    def test_rn13_las_canceladas_no_cuentan(self):
        servicios.cancelar_inscripcion(self.matricula, 'Era al contado', self.jefe)
        respuesta = self.client.get(reverse('admin:cobranza_ciclo_change', args=[self.ciclo.pk]))
        self.assertNotContains(respuesta, 'Este ciclo ya tiene inscritos')
        self.assertTrue(respuesta.context['has_change_permission'])
