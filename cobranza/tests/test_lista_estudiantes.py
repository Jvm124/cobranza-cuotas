from django.test import TestCase
from django.urls import reverse

from cobranza.models import Estudiante

from .datos import crear_usuario


class ListaEstudiantesTests(TestCase):
    def setUp(self):
        self.client.force_login(crear_usuario('Pepe', 'view_estudiante'))

    def test_muestra_los_estudiantes(self):
        Estudiante.objects.create(documento='01234567', nombres='Ana', apellidos='Garcia')
        respuesta = self.client.get(reverse('lista_estudiantes'))
        self.assertContains(respuesta, 'Garcia')

    def test_avisa_si_no_hay_estudiantes(self):
        respuesta = self.client.get(reverse('lista_estudiantes'))
        self.assertContains(respuesta, 'Todavía no hay estudiantes')

    def test_sin_sesion_lleva_al_login(self):
        self.client.logout()
        respuesta = self.client.get(reverse('lista_estudiantes'))
        self.assertRedirects(respuesta, '/admin/login/?next=/estudiantes/')

    def test_sin_permiso_no_entra(self):
        self.client.force_login(crear_usuario('Ana'))
        self.assertEqual(self.client.get(reverse('lista_estudiantes')).status_code, 403)
