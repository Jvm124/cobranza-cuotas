from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import Client, TestCase

from cobranza.tests.datos import claves_rapidas, crear_con_rol
from usuarios.models import Usuario

CLAVE = 'solo-para-pruebas'
CUENTAS = '/admin/usuarios/usuario/'


@claves_rapidas
class CuentasTests(TestCase):
    """Lo que hace Ana, de administración, con las cuentas de los demás."""

    def setUp(self):
        self.ana = crear_con_rol('ana', 'Administración')
        self.pepe = crear_con_rol('pepe', 'Analista')
        self.jefe = get_user_model().objects.create_superuser(username='jefe', password=CLAVE)
        self.client.force_login(self.ana)

    def crear(self, **cambios):
        datos = {
            'username': 'rosa',
            'rol': Group.objects.get(name='Analista').pk,
            'password1': CLAVE,
            'password2': CLAVE,
        }
        return self.client.post(f'{CUENTAS}add/', datos | cambios)

    def cambiar(self, usuario, rol='Analista', **cambios):
        datos = {'username': usuario.username, 'rol': Group.objects.get(name=rol).pk}
        self.client.post(f'{CUENTAS}{usuario.pk}/change/', datos | cambios)
        usuario.refresh_from_db()

    def test_crea_una_cuenta_que_puede_entrar(self):
        self.crear()
        rosa = Usuario.objects.get(username='rosa')
        self.assertEqual(rosa.groups.get().name, 'Analista')
        otra_computadora = Client()
        otra_computadora.post('/admin/login/', {'username': 'rosa', 'password': CLAVE})
        self.assertContains(otra_computadora.get('/admin/'), 'Inscribir a un estudiante')

    def test_toda_cuenta_lleva_un_rol(self):
        self.assertContains(self.crear(rol=''), 'Este campo es obligatorio')
        self.assertFalse(Usuario.objects.filter(username='rosa').exists())

    def test_no_convierte_a_nadie_en_superusuario(self):
        permiso = Permission.objects.get(codename='delete_usuario')
        trampa = {'is_superuser': 'on', 'user_permissions': permiso.pk}
        self.crear(**trampa)
        self.cambiar(self.pepe, is_active='on', **trampa)
        self.cambiar(self.ana, **trampa)
        for usuario in Usuario.objects.exclude(pk=self.jefe.pk):
            with self.subTest(usuario=usuario.username):
                self.assertFalse(usuario.is_superuser)
                self.assertFalse(usuario.user_permissions.exists())

    def test_no_ve_ni_toca_al_superusuario(self):
        self.assertNotContains(self.client.get(CUENTAS), 'jefe')
        self.cambiar(self.jefe, username='otro')
        self.assertEqual(self.jefe.username, 'jefe')
        nueva = {'password1': 'otra-clave-larga', 'password2': 'otra-clave-larga'}
        respuesta = self.client.post(f'{CUENTAS}{self.jefe.pk}/password/', nueva)
        self.assertEqual(respuesta.status_code, 404)
        self.jefe.refresh_from_db()
        self.assertTrue(self.jefe.check_password(CLAVE))

    def test_cambia_el_rol_de_otra_persona(self):
        self.cambiar(self.pepe, rol='Administración', is_active='on')
        self.assertEqual(self.pepe.groups.get().name, 'Administración')

    def test_una_cuenta_suspendida_sale_en_el_momento_y_no_vuelve_a_entrar(self):
        self.pepe.set_password(CLAVE)
        self.pepe.save()
        su_navegador = Client()
        login = '/admin/login/?next=/estudiantes/'
        su_navegador.post(login, {'username': 'pepe', 'password': CLAVE})
        self.assertEqual(su_navegador.get('/estudiantes/').status_code, 200)
        self.cambiar(self.pepe)  # sin marcar «Activo»
        self.assertRedirects(su_navegador.get('/estudiantes/'), login)
        su_navegador.post(login, {'username': 'pepe', 'password': CLAVE})
        self.assertRedirects(su_navegador.get('/estudiantes/'), login)

    def test_nadie_se_suspende_ni_se_cambia_el_rol(self):
        self.cambiar(self.ana, first_name='Ana')
        self.assertEqual(self.ana.first_name, 'Ana')
        self.assertTrue(self.ana.is_active)
        self.assertEqual(self.ana.groups.get().name, 'Administración')

    def test_pone_una_clave_nueva_a_quien_la_olvido(self):
        nueva = {'password1': CLAVE, 'password2': CLAVE}
        self.client.post(f'{CUENTAS}{self.pepe.pk}/password/', nueva)
        self.pepe.refresh_from_db()
        self.assertTrue(self.pepe.check_password(CLAVE))

    def test_un_superusuario_suspende_a_otro(self):
        otro = get_user_model().objects.create_superuser(username='otro')
        self.client.force_login(self.jefe)
        self.cambiar(otro)
        self.assertFalse(otro.is_active)
        self.assertFalse(otro.groups.exists())

    def test_ni_el_superusuario_borra_una_cuenta(self):
        self.client.force_login(self.jefe)
        respuesta = self.client.post(f'{CUENTAS}{self.pepe.pk}/delete/', {'post': 'yes'})
        self.assertEqual(respuesta.status_code, 403)
