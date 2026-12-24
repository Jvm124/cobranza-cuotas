from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from cobranza.models import Estudiante


class ListaEstudiantesTests(TestCase):
    def setUp(self):
        usuario = get_user_model().objects.create_user(username='Pepe', is_staff=True)
        self.client.force_login(usuario)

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