from django.urls import path

from . import views

urlpatterns = [
    path('estudiantes/', views.lista_estudiantes, name='lista_estudiantes'),
    path('deudas/', views.deudas, name='deudas'),
    path('deudas/excel/', views.deudas_excel, name='deudas_excel'),
    path('inscribir/', views.inscribir, name='inscribir'),
    path('cierre/', views.cerrar_matricula, name='cerrar_matricula'),
    path(
        'matriculas/<int:pk>/cancelar/',
        views.cancelar_inscripcion,
        name='cancelar_inscripcion',
    ),
    path('matriculas/<int:pk>/retirar/', views.retirar, name='retirar'),
    path('matriculas/<int:pk>/pagar/', views.registrar_pago, name='registrar_pago'),
    path('pagos/<int:pk>/anular/', views.anular_pago, name='anular_pago'),
    path('pagos/<int:pk>/devolver/', views.devolver, name='devolver'),
    path('devoluciones/', views.devoluciones, name='devoluciones'),
]