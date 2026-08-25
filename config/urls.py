from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

from . import views

urlpatterns = [
    path('', views.LandingView.as_view(), name='landing'),
    path('admin/', admin.site.urls),
    path('', include('django.contrib.auth.urls')),
    path('', include('accounts.urls', namespace='accounts')),
    path('quizzes/', include('quizzes.urls', namespace='quizzes')),
    # Sem prefixo aqui: o games declara os proprios caminhos, porque tem rotas em
    # dois lugares — /partidas/ (host, com login) e /jogar/ (jogador, publica).
    path('', include('games.urls', namespace='games')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
