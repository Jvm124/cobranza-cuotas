from django.apps import AppConfig
from django.db.models.signals import post_migrate


class UsuariosConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'usuarios'

    def ready(self):
        # Se importa aquí porque los modelos todavía no están listos al leer este archivo.
        from .roles import aplicar_roles

        post_migrate.connect(aplicar_roles, sender=self)
