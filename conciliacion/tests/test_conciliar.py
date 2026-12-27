"""Subir el archivo del banco: qué se guarda y qué se rechaza."""

from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from cobranza.tests.datos import crear_usuario, reloj_en
from conciliacion import servicios
from conciliacion.models import Conciliacion, LineaBanco

from .datos import DESDE, HASTA, conciliar, crear_archivo

SIN_COLUMNAS = 'El archivo debe tener las columnas fecha, operacion y monto'
ILEGIBLE = 'No se pudo leer el archivo: súbelo como lo entrega el banco'


class ArchivoTests(TestCase):
    def setUp(self):
        self.enterContext(reloj_en(2027, 5, 3))
        self.usuario = crear_usuario('Pepe')

    def subir(self, contenido):
        archivo = SimpleUploadedFile('abril.csv', contenido)
        return servicios.conciliar(archivo, DESDE, HASTA, self.usuario)

    def comprobar_rechazo(self, mensajes, contenido):
        """Muestra esos mensajes en el campo del archivo y no guarda nada."""
        with self.assertRaises(ValidationError) as rechazo:
            self.subir(contenido)
        self.assertEqual(rechazo.exception.message_dict, {'archivo': mensajes})
        self.assertFalse(Conciliacion.objects.exists())

    def test_rn08_guarda_cada_deposito_y_quien_lo_subio(self):
        conciliacion = conciliar(
            self.usuario, '01/04/2027,00123456,500.00', '30/04/2027,00123457,1200.5'
        )
        self.assertEqual(conciliacion.archivo, 'abril.csv')
        self.assertEqual((conciliacion.desde, conciliacion.hasta), (DESDE, HASTA))
        self.assertEqual(conciliacion.hecha_por, self.usuario)
        self.assertEqual(conciliacion.hecha_el, timezone.now())
        lineas = conciliacion.lineas.order_by('fila')
        self.assertEqual(
            list(lineas.values_list('fila', 'fecha', 'operacion', 'monto')),
            [
                # La fila 1 es la de los títulos.
                (2, date(2027, 4, 1), '00123456', Decimal('500.00')),
                (3, date(2027, 4, 30), '00123457', Decimal('1200.50')),
            ],
        )

    def test_rn08_lee_el_mismo_deposito_escrito_de_varias_formas(self):
        for caso, contenido in {
            'con punto y coma': b'fecha;operacion;monto\n05/04/2027;00123456;500\n',
            'con la marca de Excel': (
                b'\xef\xbb\xbffecha,operacion,monto\n05/04/2027,00123456,500\n'
            ),
            'con los saltos de Windows': b'fecha,operacion,monto\r\n05/04/2027,00123456,500\r\n',
            'con comillas': b'"fecha","operacion","monto"\n"05/04/2027","00123456","500"\n',
            'con otro orden y mayusculas': b'MONTO, Operacion ,Fecha\n500,00123456,05/04/2027\n',
            'con una columna de mas y una tilde de Windows': (
                b'fecha,operacion,descripci\xf3n,monto\n05/04/2027,00123456,Dep\xf3sito,500\n'
            ),
            'con filas vacias': b'fecha,operacion,monto\n\n,,\n05/04/2027,00123456,500\n,,\n',
        }.items():
            with self.subTest(caso):
                linea = self.subir(contenido).lineas.get()
                self.assertEqual(
                    (linea.fecha, linea.operacion, linea.monto),
                    (date(2027, 4, 5), '00123456', 500),
                )

    def test_rn08_rechaza_un_archivo_sin_sus_columnas(self):
        for caso, contenido in {
            'falta el monto': b'fecha,operacion\n05/04/2027,00123456\n',
            'sin titulos': b'05/04/2027,00123456,500\n',
            'solo una linea vacia': b'\n',
            'es un Excel': b'PK\x03\x04\x14\x00\x06\x00\x08\x00\x00\x00!\x00b\xee\x9dh^\x01',
        }.items():
            with self.subTest(caso):
                self.comprobar_rechazo([SIN_COLUMNAS], contenido)

    def test_rn08_rechaza_un_archivo_danado(self):
        """Falta cerrar una comilla: la fila 3 se perdería dentro de la 2 sin que nadie lo note."""
        self.comprobar_rechazo(
            [ILEGIBLE],
            b'fecha,operacion,monto,detalle\n05/04/2027,001,500,"Luis\n06/04/2027,002,500,Ana\n',
        )

    def test_rn08_una_fila_mal_rechaza_todo_el_archivo(self):
        self.comprobar_rechazo(
            [
                'Fila 3: La fecha no es válida. Debe ser como 31/03/2027',
                'Fila 4: El número de operación solo lleva números',
                'Fila 5: El monto debe ser mayor que cero',
                'Fila 6: El monto no es válido. Debe ser como 1200.50',
                'Fila 7: Falta la fecha. Falta la operación. Falta el monto',
            ],
            b'fecha,operacion,monto,detalle\n'
            b'05/04/2027,001,500,bien\n'
            b'31/04/2027,002,500,abril tiene 30\n'
            b'05/04/2027,1.23E+11,500,asi lo deja Excel\n'
            b'05/04/2027,004,-10,una comision\n'
            b'05/04/2027,005,"1,200.50",con coma\n'
            b',,,total\n',
        )

    def test_rn08_si_falla_al_guardar_no_queda_a_medias(self):
        with (
            patch.object(LineaBanco.objects, 'bulk_create', side_effect=DatabaseError),
            self.assertRaises(DatabaseError),
        ):
            conciliar(self.usuario, '05/04/2027,001,500')
        self.assertFalse(Conciliacion.objects.exists())

    def test_rn08_solo_acepta_depositos_de_las_fechas_elegidas(self):
        self.comprobar_rechazo(
            [
                'Fila 2: El 31/03/2027 está fuera de las fechas elegidas',
                'Fila 5: El 01/05/2027 está fuera de las fechas elegidas',
            ],
            b'fecha,operacion,monto\n'
            b'31/03/2027,001,500\n'
            b'01/04/2027,002,500\n'
            b'30/04/2027,003,500\n'
            b'01/05/2027,004,500\n',
        )

    def test_rn08_con_muchos_errores_muestra_los_primeros(self):
        filas = '\n'.join(f'mal,00{numero},500' for numero in range(8))
        mensaje = 'La fecha no es válida. Debe ser como 31/03/2027'
        self.comprobar_rechazo(
            [f'Fila {fila}: {mensaje}' for fila in range(2, 7)] + ['Otras filas con errores: 3'],
            f'fecha,operacion,monto\n{filas}\n'.encode(),
        )

    def test_rn08_las_fechas_van_en_orden(self):
        mensaje = 'Las fechas están al revés: revisa desde y hasta'
        with self.assertRaisesMessage(ValidationError, mensaje):
            conciliar(self.usuario, '05/04/2027,001,500', desde=HASTA, hasta=DESDE)

    def test_rn08_se_puede_comparar_un_solo_dia(self):
        conciliacion = conciliar(self.usuario, '01/04/2027,001,500', desde=DESDE, hasta=DESDE)
        self.assertEqual(conciliacion.lineas.count(), 1)


class PantallaConciliarTests(TestCase):
    def setUp(self):
        self.enterContext(reloj_en(2027, 5, 3))
        self.usuario = crear_usuario('Pepe', 'add_conciliacion')
        self.client.force_login(self.usuario)

    def enviar(self, archivo, desde='2027-04-01', hasta='2027-04-30'):
        datos = {'archivo': archivo, 'desde': desde, 'hasta': hasta}
        return self.client.post('/conciliar/', datos)

    def test_el_formulario_puede_enviar_archivos(self):
        """Sin este enctype, el navegador manda solo el nombre del archivo."""
        self.assertContains(self.client.get('/conciliar/'), 'enctype="multipart/form-data"')

    def test_al_subir_un_archivo_lleva_al_resultado(self):
        respuesta = self.enviar(crear_archivo('05/04/2027,00123456,500'))
        resultado = reverse('conciliacion', args=[Conciliacion.objects.get().pk])
        self.assertRedirects(respuesta, resultado, fetch_redirect_response=False)

    def test_muestra_el_error_y_conserva_las_fechas(self):
        respuesta = self.enviar(crear_archivo('05/04/2027,00123456,0'))
        self.assertContains(respuesta, 'Fila 2: El monto debe ser mayor que cero')
        self.assertContains(respuesta, 'value="2027-04-01"')
        self.assertFalse(Conciliacion.objects.exists())

    def test_sin_archivo_lo_pide(self):
        self.assertContains(self.enviar(''), 'Este campo es obligatorio')

    def test_rechaza_un_archivo_muy_grande(self):
        archivo = SimpleUploadedFile('video.csv', b'x' * (1024 * 1024 + 1))
        self.assertContains(self.enviar(archivo), 'El archivo pesa más de 1 MB')

    def test_muestra_las_anteriores_y_primero_la_ultima(self):
        self.assertNotContains(self.client.get('/conciliar/'), 'Conciliaciones anteriores')
        for mes in ['marzo', 'abril']:
            archivo = crear_archivo('05/04/2027,00123456,500', nombre=f'{mes}.csv')
            servicios.conciliar(archivo, DESDE, HASTA, self.usuario)
        respuesta = self.client.get('/conciliar/')
        self.assertContains(respuesta, 'Conciliaciones anteriores')
        self.assertContains(respuesta, 'Pepe')
        texto = respuesta.content.decode()
        self.assertLess(texto.index('abril.csv'), texto.index('marzo.csv'))

    def test_sin_sesion_lleva_al_login(self):
        self.client.logout()
        respuesta = self.client.get('/conciliar/')
        self.assertRedirects(respuesta, '/admin/login/?next=/conciliar/')

    def test_sin_permiso_no_entra(self):
        self.client.force_login(crear_usuario('Ana', 'view_conciliacion'))
        self.assertEqual(self.client.get('/conciliar/').status_code, 403)
        respuesta = self.enviar(crear_archivo('05/04/2027,00123456,500'))
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(Conciliacion.objects.exists())
