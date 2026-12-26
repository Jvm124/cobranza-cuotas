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
]