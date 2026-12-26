from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from cobranza.models import CALENDARIO_COMPLETO, Ciclo

EN_CUOTAS = ['26/02/2027', '31/03/2027', '30/04/2027', '31/05/2027', '30/06/2027']
AL_CONTADO = ['26/02/2027']


class PanelCicloTests(TestCase):
    def setUp(self):
        usuario = get_user_model().objects.create_superuser(username='Pepe')
        self.client.force_login(usuario)

    def guardar(self, vencimientos):
        """Guarda el ciclo 2027-1 en el panel. Una fecha vacía deja vacía toda la fila."""
        datos = {
            'nombre': '2027-1',
            'mora_por_dia': '0.05',
            'calendario-TOTAL_FORMS': 6,
            'calendario-INITIAL_FORMS': 0,
        }
        for fila, (modalidad, numero) in enumerate(CALENDARIO_COMPLETO):
            datos[f'calendario-{fila}-modalidad'] = modalidad
            datos[f'calendario-{fila}-numero'] = numero
            datos[f'calendario-{fila}-vencimiento'] = vencimientos[fila]
            datos[f'calendario-{fila}-monto'] = '700.50' if vencimientos[fila] else ''
        return self.client.post(reverse('admin:cobranza_ciclo_add'), datos)

    def comprobar_rechazo(self, vencimientos, mensaje):
        respuesta = self.guardar(vencimientos)
        self.assertContains(respuesta, mensaje)
        self.assertFalse(Ciclo.objects.exists())

    def test_rn13_un_ciclo_nuevo_trae_sus_6_cuotas(self):
        respuesta = self.client.get(reverse('admin:cobranza_ciclo_add'))
        calendario = respuesta.context['inline_admin_formsets'][0].formset
        cuotas = [(fila.initial['modalidad'], fila.initial['numero']) for fila in calendario]
        en_cuotas = [('cuotas', 1), ('cuotas', 2), ('cuotas', 3), ('cuotas', 4), ('cuotas', 5)]
        self.assertEqual(cuotas, [*en_cuotas, ('contado', 1)])

    def test_guarda_el_ciclo_con_su_calendario(self):
        respuesta = self.guardar(EN_CUOTAS + AL_CONTADO)
        self.assertRedirects(respuesta, reverse('admin:cobranza_ciclo_changelist'))
        calendario = Ciclo.objects.get(nombre='2027-1').calendario
        self.assertEqual(calendario.count(), 6)
        self.assertEqual(calendario.first().vencimiento, date(2027, 2, 26))
        self.assertEqual(calendario.first().monto, Decimal('700.50'))

    def test_rn13_rechaza_un_calendario_sin_dos_cuotas(self):
        sin_la_4_ni_la_5 = ['26/02/2027', '31/03/2027', '30/04/2027', '', '']
        self.comprobar_rechazo(
            sin_la_4_ni_la_5 + AL_CONTADO,
            'Faltan las cuotas 4 y 5 de la modalidad en cuotas',
        )

    def test_rn13_rechaza_un_calendario_sin_la_cuota_al_contado(self):
        self.comprobar_rechazo([*EN_CUOTAS, ''], 'Falta la cuota 1 de la modalidad al contado')

    def test_rn13_las_cuotas_vencen_en_orden(self):
        anio_mal_escrito = '30/04/2026'
        igual_que_la_cuota_2 = '31/03/2027'
        for cuota_3 in [anio_mal_escrito, igual_que_la_cuota_2]:
            en_desorden = ['26/02/2027', '31/03/2027', cuota_3, '31/05/2027', '30/06/2027']
            with self.subTest(cuota_3=cuota_3):
                self.comprobar_rechazo(
                    en_desorden + AL_CONTADO,
                    'La cuota 3 debe vencer después de la cuota 2',
                )

    def test_la_lista_muestra_la_mora_con_punto(self):
        Ciclo.objects.create(nombre='2027-1')
        respuesta = self.client.get(reverse('admin:cobranza_ciclo_changelist'))
        self.assertContains(respuesta, '0.05')
