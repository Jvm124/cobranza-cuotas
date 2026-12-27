from django.contrib.auth.models import Group, Permission
from django.test import TestCase

from cobranza import servicios
from cobranza.models import Ciclo, Estudiante, Modalidad
from cobranza.tests.datos import (
    crear_ciclo,
    crear_con_rol,
    crear_luis,
    crear_usuario,
    pagar,
    reloj_en,
)
from conciliacion.tests.datos import conciliar
from usuarios.roles import ROLES, aplicar_roles


class RolesTests(TestCase):
    def setUp(self):
        self.enterContext(reloj_en(2027, 2, 1))
        self.cuentas = {rol: crear_con_rol(rol, rol) for rol in ROLES}
        self.luis = crear_luis()
        self.ciclo = crear_ciclo()

    def entrar_como(self, rol):
        self.client.force_login(self.cuentas[rol])

    def test_migrate_deja_a_cada_rol_con_los_permisos_de_su_lista(self):
        for nombre, permisos in ROLES.items():
            with self.subTest(rol=nombre):
                rol = Group.objects.get(name=nombre)
                reales = rol.permissions.values_list('content_type__app_label', 'codename')
                self.assertEqual({'.'.join(permiso) for permiso in reales}, set(permisos))

    def test_migrate_quita_lo_que_no_esta_en_la_lista(self):
        analista = Group.objects.get(name='Analista')
        analista.permissions.add(Permission.objects.get(codename='add_ciclo'))
        aplicar_roles()
        self.assertFalse(analista.permissions.filter(codename='add_ciclo').exists())

    def test_cada_rol_entra_solo_a_lo_suyo(self):
        """Es la tabla de acciones de docs/PLAN.md."""
        matricula = servicios.inscribir(
            self.luis, self.ciclo, Modalidad.CUOTAS, self.cuentas['Analista']
        )
        pago = pagar(matricula, 1, '300')
        conciliacion = conciliar(self.cuentas['Analista'], '05/04/2027,00123456,300')
        for pantalla, analista, administracion in [
            ('/admin/cobranza/estudiante/add/', 200, 200),
            (f'/admin/cobranza/estudiante/{self.luis.pk}/change/', 200, 200),
            (f'/admin/cobranza/estudiante/{self.luis.pk}/delete/', 403, 200),
            (f'/admin/cobranza/ciclo/{self.ciclo.pk}/change/', 200, 200),
            (f'/admin/cobranza/ciclo/{self.ciclo.pk}/delete/', 403, 200),
            ('/admin/cobranza/ciclo/add/', 403, 200),
            ('/admin/cobranza/matricula/', 200, 200),
            ('/admin/cobranza/pago/', 200, 200),
            ('/estudiantes/', 200, 200),
            ('/deudas/', 200, 200),
            ('/deudas/excel/', 200, 200),
            ('/inscribir/', 200, 200),
            (f'/matriculas/{matricula.pk}/cancelar/', 200, 200),
            (f'/matriculas/{matricula.pk}/pagar/', 200, 200),
            (f'/matriculas/{matricula.pk}/retirar/', 200, 200),
            (f'/pagos/{pago.pk}/anular/', 200, 200),
            (f'/pagos/{pago.pk}/devolver/', 403, 200),
            ('/devoluciones/', 403, 200),
            ('/cierre/', 403, 200),
            ('/conciliar/', 200, 200),
            (f'/conciliaciones/{conciliacion.pk}/', 200, 200),
            ('/admin/usuarios/usuario/', 403, 200),
            ('/admin/usuarios/usuario/add/', 403, 200),
            # Los roles no se editan en el panel.
            ('/admin/auth/group/', 404, 404),
        ]:
            for rol, codigo in [('Analista', analista), ('Administración', administracion)]:
                with self.subTest(pantalla=pantalla, rol=rol):
                    self.entrar_como(rol)
                    self.assertEqual(self.client.get(pantalla).status_code, codigo)

    def test_el_analista_no_cambia_un_ciclo(self):
        self.entrar_como('Analista')
        respuesta = self.client.post(f'/admin/cobranza/ciclo/{self.ciclo.pk}/change/')
        self.assertEqual(respuesta.status_code, 403)

    def test_el_inicio_muestra_a_cada_rol_solo_lo_suyo(self):
        for rol, comprobar in [
            ('Analista', self.assertNotContains),
            ('Administración', self.assertContains),
        ]:
            self.entrar_como(rol)
            inicio = self.client.get('/admin/')
            for enlace in ['/inscribir/', '/deudas/', '/conciliar/']:
                with self.subTest(rol=rol, enlace=enlace):
                    self.assertContains(inicio, enlace)
            for enlace in ['/cierre/', '/devoluciones/', '/admin/usuarios/']:
                with self.subTest(rol=rol, enlace=enlace):
                    comprobar(inicio, enlace)

    def test_sin_rol_el_inicio_no_muestra_acciones(self):
        self.client.force_login(crear_usuario('Ana'))
        self.assertNotContains(self.client.get('/admin/'), '<caption>Acciones</caption>')

    def test_el_analista_ve_quien_lo_hizo_sin_enlace_a_la_cuenta(self):
        matricula = servicios.inscribir(
            self.luis, self.ciclo, Modalidad.CUOTAS, self.cuentas['Administración']
        )
        pago = pagar(matricula, 1, '300')
        self.entrar_como('Analista')
        for registro in [f'matricula/{matricula.pk}', f'pago/{pago.pk}']:
            with self.subTest(registro=registro):
                respuesta = self.client.get(f'/admin/cobranza/{registro}/change/')
                self.assertContains(respuesta, 'Administración')
                self.assertNotContains(respuesta, '/admin/usuarios/')

    def test_rn01_solo_administracion_inscribe_fuera_de_fecha(self):
        permiso = 'cobranza.inscribir_fuera_de_fecha'
        self.assertFalse(self.cuentas['Analista'].has_perm(permiso))
        self.assertTrue(self.cuentas['Administración'].has_perm(permiso))

    def test_administracion_borra_solo_lo_que_no_tiene_inscripciones(self):
        servicios.inscribir(
            self.luis, self.ciclo, Modalidad.CUOTAS, self.cuentas['Analista']
        )
        repetido = Estudiante.objects.create(
            documento='11111111', nombres='Luis', apellidos='Pérez'
        )
        self.entrar_como('Administración')
        for registro in [self.luis, repetido, self.ciclo, crear_ciclo('2027-2')]:
            tabla = registro._meta.model_name
            self.client.post(f'/admin/cobranza/{tabla}/{registro.pk}/delete/', {'post': 'yes'})
        self.assertEqual(Estudiante.objects.get(), self.luis)
        self.assertEqual(Ciclo.objects.get(), self.ciclo)
