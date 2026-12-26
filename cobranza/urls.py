from django.urls import path

from . import views

urlpatterns = [
    path('estudiantes/', views.lista_estudiantes, name='lista_estudiantes'),
    path('inscribir/', views.inscribir, name='inscribir'),
    path(
        'matriculas/<int:pk>/cancelar/',
        views.cancelar_inscripcion,
        name='cancelar_inscripcion',
    ),
    path('matriculas/<int:pk>/pagar/', views.registrar_pago, name='registrar_pago'),
    path('pagos/<int:pk>/anular/', views.anular_pago, name='anular_pago'),
]