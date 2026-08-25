from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('criar-conta/', views.CadastroView.as_view(), name='cadastro'),
]
