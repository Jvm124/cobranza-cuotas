from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Event
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from cobranza import servicios
from cobranza.models import EstadoMatricula, Estudiante, Matricula, Modalidad

from .datos import crear_ciclo, crear_luis, crear_usuario, pagar, reloj_en


class CerrarMatriculaTests(TestCase):
    """La cuota 1 vence el 26/02. Luis la completó, Ana pagó S/ 300 y Eva no pagó nada."""

    def setUp(self):
        self.usuario = crear_usuario('Pepe', 'inscribir_fuera_de_fecha')
        self.ciclo = crear_ciclo()
        with reloj_en(2027, 2, 1):
            self.luis = self.inscribir('Luis', '700')
            self.eva = self.inscribir('Eva', modalidad=Modalidad.CONTADO)
            self.ana = self.inscribir('Ana', '300')
        self.enterContext(reloj_en(2027, 3, 1))

    def inscribir(self, nombre, pagado=None, modalidad=Modalidad.CUOTAS, ciclo=None):
        numero = f'{Estudiante.objects.count():08}'
        persona = Estudiante.objects.create(documento=numero, nombres=nombre, apellidos='Díaz')
        matricula = servicios.inscribir(persona, ciclo or self.ciclo, modalidad, self.usuario)
        if pagado:
            pagar(matricula, 1, pagado, numero)
        return matricula

    def cerrar(self, confirmado=''):
        return servicios.cerrar_matricula(self.ciclo, self.usuario, confirmado)

    def ver_lista(self):
        """Lo que muestra la pantalla antes de confirmar."""
        with self.assertRaises(ValidationError) as aviso:
            self.cerrar()
        return aviso.exception.params

    def ver_y_cerrar(self):
        return self.cerrar(self.ver_lista()['valor'])

    def canceladas(self):
        canceladas = Matricula.objects.filter(estado=EstadoMatricula.CANCELADA)
        return sorted(canceladas.values_list('estudiante__nombres', flat=True))

    def por_devolver(self, matricula):
        return [pago.por_devolver for pago in matricula.pagos()]

    def test_rn09_cancela_solo_a_quien_no_completo_la_cuota_1(self):
        self.ver_y_cerrar()
        self.assertEqual(self.canceladas(), ['Ana', 'Eva'])

    def test_rn09_queda_el_motivo_quien_y_cuando(self):
        self.ver_y_cerrar()
        self.eva.refresh_from_db()
        motivo = 'Cierre de matrícula: no completó la cuota 1'
        self.assertEqual(self.eva.motivo_cancelacion, motivo)
        self.assertEqual(self.eva.cancelada_por, self.usuario)
        self.assertEqual(self.eva.cancelada_el, timezone.now())

    def test_rn09_lo_pagado_queda_por_devolver(self):
        self.ver_y_cerrar()
        self.assertEqual(self.por_devolver(self.ana), [300])
        self.assertEqual(self.por_devolver(self.luis), [0])

    def test_rn09_antes_muestra_la_lista(self):
        """Ana también depositó S/ 400 fuera de fecha: no completan la cuota y se devuelven."""
        pagar(self.ana, 1, '400', '900', confirmado=Decimal(400))
        self.assertEqual(
            [
                (matricula.estudiante.nombres, matricula.falta, matricula.por_devolver)
                for matricula in self.ver_lista()['incompletas']
            ],
            [('Ana', 400, 700), ('Eva', 2700, 0)],
        )
        self.assertEqual(self.canceladas(), [])

    def test_rn09_si_la_lista_cambia_vuelve_a_preguntar(self):
        """Mientras alguien la miraba, otra persona anotó el pago que le faltaba a Ana."""
        antes = self.ver_lista()['valor']
        pagar(self.ana, 1, '400', '900', date(2027, 2, 26))
        with self.assertRaisesMessage(ValidationError, 'Inscripciones por cancelar: 1'):
            self.cerrar(antes)
        self.assertEqual(self.canceladas(), [])

    def test_rn09_se_cancelan_todas_o_ninguna(self):
        """Falla al final, cuando los pagos ya cambiaron: la base pide quién cancela."""
        lista = self.ver_lista()['valor']
        with self.assertRaises(IntegrityError):
            servicios.cerrar_matricula(self.ciclo, None, lista)
        self.assertEqual(self.canceladas(), [])
        self.assertEqual(self.por_devolver(self.ana), [0])

    def test_rn09_se_cierra_desde_el_dia_siguiente_al_vencimiento(self):
        mensaje = 'La cuota 1 vence el 26/02/2027. Todavía no se puede cerrar la matrícula'
        with reloj_en(2027, 2, 26, 23, 59), self.assertRaisesMessage(ValidationError, mensaje):
            self.cerrar()
        with reloj_en(2027, 2, 27):
            self.ver_y_cerrar()
        self.assertEqual(self.canceladas(), ['Ana', 'Eva'])

    def test_rn09_espera_a_que_venza_en_las_dos_modalidades(self):
        al_contado = self.ciclo.calendario.filter(modalidad=Modalidad.CONTADO)
        al_contado.update(vencimiento=date(2027, 3, 1))
        with self.assertRaisesMessage(ValidationError, 'La cuota 1 vence el 01/03/2027'):
            self.cerrar()

    def test_rn09_si_todos_completaron_no_cancela_a_nadie(self):
        self.ver_y_cerrar()
        with self.assertRaisesMessage(ValidationError, 'No hay inscripciones por cancelar'):
            self.cerrar()

    def test_rn09_no_toca_otros_ciclos_ni_a_los_retirados(self):
        with reloj_en(2027, 2, 1):
            self.inscribir('Rosa', ciclo=crear_ciclo('2027-2'))
        servicios.retirar(self.luis, date(2027, 3, 1), self.usuario)
        servicios.anular_pago(self.luis.pagos().get(), 'Era de otra persona', self.usuario)
        lista = self.ver_lista()['incompletas']
        self.assertEqual([m.estudiante.nombres for m in lista], ['Ana', 'Eva'])

    def test_rn09_quien_nunca_pago_se_cancela_en_otro_cierre(self):
        """En abril se sabe que el pago de Luis era de otro. Ya había pagado la cuota 2 y mora."""
        self.ver_y_cerrar()
        with reloj_en(2027, 4, 10):
            de_la_2 = pagar(self.luis, 2, '500.50', '900')
            de_la_1 = self.luis.pagos().get(cuota__numero=1)
            servicios.anular_pago(de_la_1, 'Era de otra persona', self.usuario)
            self.ver_y_cerrar()
        self.assertEqual(self.canceladas(), ['Ana', 'Eva', 'Luis'])
        # El anulado no se devuelve. Del otro se devuelve todo, también lo que pagó la mora.
        self.assertEqual(self.por_devolver(self.luis), [0, Decimal('500.50')])
        de_la_2.refresh_from_db()
        self.assertEqual(de_la_2.a_mora, 0)

    def test_rn12_si_ya_se_devolvio_una_parte_solo_falta_el_resto(self):
        """Pagó S/ 300 y S/ 500, y le devolvieron los S/ 100 que sobraban. El primero se anula."""
        with reloj_en(2027, 2, 20):
            rosa = self.inscribir('Rosa', '300')
            segundo = pagar(rosa, 1, '500', '900', confirmado=Decimal(100))
        servicios.devolver(segundo, Decimal(100), self.usuario)
        servicios.anular_pago(rosa.pagos().get(monto=300), 'Era de otra persona', self.usuario)
        de_rosa = self.ver_lista()['incompletas'][-1]
        self.assertEqual((de_rosa.estudiante.nombres, de_rosa.por_devolver), ('Rosa', 400))
        self.ver_y_cerrar()
        segundo.refresh_from_db()
        self.assertEqual(segundo.falta_devolver(), 400)

    def test_rn09_un_cierre_por_error_se_corrige(self):
        """Ana sí completó a tiempo, pero su segundo depósito no se anotó antes del cierre."""
        self.ver_y_cerrar()
        servicios.anular_pago(self.ana.pagos().get(), 'Se cerró por error', self.usuario)
        otra = servicios.inscribir(
            self.ana.estudiante, self.ciclo, Modalidad.CUOTAS, self.usuario, 'Pagó a tiempo'
        )
        pagar(otra, 1, '300', '901', date(2027, 2, 1))
        pagar(otra, 1, '400', '902', date(2027, 2, 26))
        self.assertTrue(otra.esta_matriculado())


class PagoDuranteElCierreTests(TransactionTestCase):
    """Usa dos conexiones de verdad, y por eso no puede ser un TestCase."""

    def test_rn09_el_pago_espera_a_que_termine_el_cierre(self):
        usuario = crear_usuario('Pepe')
        with reloj_en(2027, 2, 1):
            matricula = servicios.inscribir(
                crear_luis(), crear_ciclo(), Modalidad.CUOTAS, usuario
            )
        self.enterContext(reloj_en(2027, 3, 1))
        buscar = servicios.sin_completar_la_1
        hay_lista, hay_pago = Event(), Event()

        def buscar_y_esperar(matriculas):
            incompletas = list(buscar(matriculas))
            hay_lista.set()
            # Sin el bloqueo, el pago se guarda aquí, después de haber decidido a quién cancelar.
            hay_pago.wait(timeout=0.5)
            return incompletas

        def cerrar():
            try:
                servicios.cerrar_matricula(matricula.ciclo, usuario, str(matricula.pk))
            finally:
                connection.close()

        def anotar():
            hay_lista.wait(timeout=5)
            try:
                pago = pagar(
                    matricula, 1, '700', fecha=date(2027, 2, 26), confirmado=Decimal(700)
                )
                hay_pago.set()
                return pago.por_devolver
            finally:
                connection.close()

        with (
            patch.object(servicios, 'sin_completar_la_1', buscar_y_esperar),
            ThreadPoolExecutor(2) as personas,
        ):
            cierre, por_devolver = personas.submit(cerrar), personas.submit(anotar)
        cierre.result()
        self.assertEqual(por_devolver.result(), 700)


class PantallaCierreTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario('Pepe', 'cerrar_matricula', 'view_matricula')
        with reloj_en(2027, 2, 1):
            self.matricula = servicios.inscribir(
                crear_luis(), crear_ciclo(), Modalidad.CUOTAS, self.usuario
            )
            pagar(self.matricula, 1, '300')
        self.enterContext(reloj_en(2027, 3, 1))
        self.client.force_login(self.usuario)

    def enviar(self, **datos):
        datos['ciclo'] = self.matricula.ciclo_id
        return self.client.post('/cierre/', datos, follow=True)

    def test_muestra_la_lista_y_pide_confirmar(self):
        casilla = 'Cancelarlas todas'
        self.assertNotContains(self.client.get('/cierre/'), casilla)
        respuesta = self.enviar()
        for texto in ['01234567', 'Pérez, Luis', '400.00', '300.00', casilla]:
            with self.subTest(texto=texto):
                self.assertContains(respuesta, texto)
        self.matricula.refresh_from_db()
        self.assertEqual(self.matricula.estado, EstadoMatricula.INSCRITA)

    def test_al_confirmar_muestra_las_canceladas(self):
        respuesta = self.enviar(confirmado=self.matricula.pk)
        self.assertContains(
            respuesta, 'Se cerró la matrícula del ciclo 2027-1. Inscripciones canceladas: 1'
        )
        lista = '/admin/cobranza/matricula/'
        filtro = f'ciclo__id__exact={self.matricula.ciclo_id}&estado__exact=cancelada'
        self.assertRedirects(respuesta, f'{lista}?{filtro}')
        self.assertContains(respuesta, 'Pérez, Luis')

    def test_rn09_muestra_el_mensaje_de_la_regla(self):
        with reloj_en(2027, 2, 26):
            self.assertContains(self.enviar(), 'Todavía no se puede cerrar la matrícula')

    def test_sin_sesion_lleva_al_login(self):
        self.client.logout()
        self.assertRedirects(self.client.get('/cierre/'), '/admin/login/?next=/cierre/')

    def test_sin_permiso_no_entra(self):
        self.client.force_login(crear_usuario('Ana', 'change_matricula'))
        self.assertEqual(self.enviar(confirmado=self.matricula.pk).status_code, 403)
