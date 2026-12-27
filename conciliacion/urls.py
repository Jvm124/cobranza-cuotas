from django.urls import path

from . import views

urlpatterns = [
    path('conciliar/', views.conciliar, name='conciliar'),
    path('conciliaciones/<int:pk>/', views.resultado, name='conciliacion'),
]
