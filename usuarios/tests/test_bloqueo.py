import logging
from datetime import timedelta

from axes.models import AccessAttempt
from django.contrib.auth import get_user_model
from django.db.models import F
from django.test import TestCase

from cobranza.tests.datos import claves_rapidas

CLAVE = 'solo-para-pruebas'


@claves_rapidas
class BloqueoTests(TestCase):
    def setUp(self):
        logging.disable()  # django-axes escribe cada fallo en la consola
        self.addCleanup(logging.disable, logging.NOTSET)
        for nombre in ['ana', 'pepe']:
            get_user_model().objects.create_user(nombre, password=CLAVE, is_staff=True)

    def entrar(self, nombre='ana', clave=CLAVE, computadora=1):
        datos = {'username': nombre, 'password': clave, 'next': '/admin/'}
        return self.client.post(
            '/admin/login/',
            datos,
            REMOTE_ADDR=f'10.0.0.{computadora}',
            HTTP_USER_AGENT=f'Navegador {computadora}',
        )

    def fallar(self, veces):
        for _ in range(veces):
            respuesta = self.entrar(clave='equivocada')
        return respuesta

    def pasan(self, minutos):
        atras = timedelta(minutes=minutos)
        AccessAttempt.objects.update(attempt_time=F('attempt_time') - atras)

    def comprobar_bloqueo(self, respuesta):
        self.assertContains(respuesta, 'Esta cuenta está bloqueada', status_code=429)

    def comprobar_entrada(self, respuesta):
        self.assertRedirects(respuesta, '/admin/', fetch_redirect_response=False)

    def test_al_quinto_fallo_bloquea_aunque_la_clave_sea_correcta(self):
        self.assertEqual(self.fallar(4).status_code, 200)
        self.comprobar_bloqueo(self.fallar(1))
        self.comprobar_bloqueo(self.entrar())

    def test_bloquea_aunque_cambie_de_computadora(self):
        for computadora in range(5):
            self.entrar(clave='equivocada', computadora=computadora)
        self.comprobar_bloqueo(self.entrar(computadora=9))

    def test_las_demas_cuentas_siguen_entrando(self):
        self.fallar(5)
        self.comprobar_entrada(self.entrar('pepe'))

    def test_se_desbloquea_a_los_15_minutos(self):
        self.fallar(5)
        self.pasan(14)
        self.comprobar_bloqueo(self.entrar())
        self.pasan(1)
        self.comprobar_entrada(self.entrar())

    def test_insistir_no_alarga_el_bloqueo(self):
        self.fallar(5)
        self.pasan(10)
        self.comprobar_bloqueo(self.fallar(1))
        self.pasan(5)
        self.comprobar_entrada(self.entrar())

    def test_al_entrar_se_borran_los_fallos(self):
        self.fallar(4)
        self.comprobar_entrada(self.entrar())
        self.assertEqual(self.fallar(4).status_code, 200)
