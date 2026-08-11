from django.urls import path

from . import views

app_name = 'games'

# O prefixo mora aqui, e nao no config/urls.py, porque este app tem rotas em dois
# lugares: /partidas/ e do host (exige login) e /jogar/ e do jogador (publica,
# curta o bastante para ser digitada no celular).
urlpatterns = [
    # Host
    # Estas duas vem ANTES das rotas com <str:pin>: o conversor str casaria com
    # "historico" e engoliria a rota.
    path('partidas/historico/', views.HistoricoView.as_view(), name='historico'),
    path('partidas/<int:pk>/estatisticas/',
         views.EstatisticasView.as_view(), name='estatisticas'),
    path('partidas/<int:pk>/apagar/',
         views.ExcluirPartidaView.as_view(), name='apagar'),

    # Criar e encerrar sao POST de proposito: mudam o estado do sistema.
    path('partidas/nova/<int:quiz_pk>/', views.AbrirPartidaView.as_view(), name='abrir'),
    path('partidas/<str:pin>/encerrar/', views.EncerrarPartidaView.as_view(), name='encerrar'),
    path('partidas/<str:pin>/', views.SalaHostView.as_view(), name='sala_host'),

    # Jogador (publico)
    path('jogar/', views.EntrarView.as_view(), name='entrar'),
    path('jogar/<str:pin>/', views.SalaJogadorView.as_view(), name='sala_jogador'),
]
