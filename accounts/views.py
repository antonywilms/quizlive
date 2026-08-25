from django.conf import settings
from django.contrib.auth import login
from django.shortcuts import redirect
from django.views.generic import CreateView

from .forms import CadastroForm


class CadastroView(CreateView):
    """Cria a conta e ja deixa a pessoa dentro.

    Pedir para entrar logo depois de criar a conta seria repetir a senha que ela
    acabou de digitar duas vezes.
    """

    form_class = CadastroForm
    template_name = 'registration/cadastro.html'
    # LOGIN_REDIRECT_URL e um caminho ('/quizzes/'), nao um nome de rota — por
    # isso vai direto, sem reverse.
    success_url = settings.LOGIN_REDIRECT_URL

    def dispatch(self, request, *args, **kwargs):
        # Quem ja tem conta e esta logado nao tem o que fazer aqui.
        if request.user.is_authenticated:
            return redirect(settings.LOGIN_REDIRECT_URL)
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        resposta = super().form_valid(form)
        login(self.request, self.object)
        return resposta
