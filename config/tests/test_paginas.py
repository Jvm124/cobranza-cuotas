from unittest.mock import patch

from django.test import Client, TestCase

from cobranza.models import Estudiante
from cobranza.tests.datos import crear_usuario


class PaginasTests(TestCase):
    def test_la_raiz_lleva_al_inicio(self):
        self.client.force_login(crear_usuario('Pepe'))
        self.assertRedirects(self.client.get('/'), '/admin/')

    def test_403_sin_permiso(self):
        self.client.force_login(crear_usuario('Pepe'))
        respuesta = self.client.get('/inscribir/')
        self.assertContains(respuesta, 'No tienes permiso para esto', status_code=403)

    def test_403_con_un_formulario_viejo(self):
        """El navegador manda un formulario sin el código CSRF de la sesión actual."""
        respuesta = Client(enforce_csrf_checks=True).post('/admin/login/')
        self.assertContains(respuesta, 'Esta página caducó', status_code=403)

    def test_404(self):
        respuesta = self.client.get('/no-existe/')
        self.assertContains(respuesta, 'Esta página no existe', status_code=404)

    def test_500(self):
        self.client.force_login(crear_usuario('Pepe', 'view_estudiante'))
        self.client.raise_request_exception = False
        with patch.object(Estudiante.objects, 'order_by', side_effect=RuntimeError):
            respuesta = self.client.get('/estudiantes/')
        self.assertContains(respuesta, 'Algo falló', status_code=500)
