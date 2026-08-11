from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import IntegrityError
from django.db.models import Count
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from django.views.generic import DetailView, FormView, ListView

from quizzes.models import Quiz

from .consumers import avisar_partida_encerrada
from .forms import EntrarPartidaForm
from .models import GameSession, Participant

# Chave da sessao do navegador que guarda quem o jogador e. Ele nao tem conta,
# entao e isso que o identifica entre uma requisicao e outra.
CHAVE_JOGADOR = 'participant_id'


class AbrirPartidaView(LoginRequiredMixin, View):
    """Cria a partida a partir de um quiz e manda o host para a sala.

    So aceita POST: criar partida muda o estado do sistema, entao nao pode ser um
    GET — um link visitado duas vezes, ou pre-carregado pelo navegador, criaria
    partidas fantasma.
    """

    def post(self, request, quiz_pk):
        quiz = get_object_or_404(Quiz, pk=quiz_pk, created_by=request.user)

        # Fecha salas velhas que este host abriu e nunca comecou. Cobre o caso
        # que a regra de "nao duplicar" abaixo nao pega: abrir a sala do quiz A,
        # desistir, e ir abrir a do quiz B — a do A ficaria aberta pra sempre.
        GameSession.encerrar_abandonadas(request.user)

        if not quiz.questions.exists():
            messages.error(
                request,
                f'"{quiz.title}" ainda não tem perguntas. Adicione pelo menos uma '
                'antes de iniciar uma partida.',
            )
            return redirect('quizzes:questions', pk=quiz.pk)

        # Se ja existe uma partida aberta deste quiz, volta para ela em vez de
        # criar outra. Sem isso, cada clique no botao deixaria uma sala orfa
        # ocupando um PIN.
        aberta = GameSession.objects.filter(
            quiz=quiz, host=request.user, status__in=GameSession.ABERTAS
        ).first()
        if aberta:
            messages.info(request, f'Você já tinha uma partida aberta (PIN {aberta.pin}).')
            return redirect('games:sala_host', pin=aberta.pin)

        partida = GameSession.abrir(quiz, request.user)
        return redirect('games:sala_host', pin=partida.pin)


class EncerrarPartidaView(LoginRequiredMixin, View):
    """Fecha a sala de propósito, devolvendo o PIN para circulação."""

    def post(self, request, pin):
        partida = (
            GameSession.objects.filter(
                host=request.user, pin=pin, status__in=GameSession.ABERTAS
            )
            .order_by('-created_at')
            .first()
        )
        if partida is None:
            raise Http404('Partida aberta não encontrada.')

        partida.encerrar()
        # Avisa quem estava na sala. Sem isto, os jogadores ficariam com a tela
        # parada em "aguardando o inicio" para sempre.
        avisar_partida_encerrada(partida.pin)
        messages.success(request, f'Partida {partida.pin} encerrada.')
        return redirect('quizzes:list')


class HistoricoView(LoginRequiredMixin, ListView):
    """Partidas que este host ja realizou."""

    template_name = 'games/historico.html'
    context_object_name = 'partidas'
    paginate_by = 15

    def get_queryset(self):
        return (
            GameSession.objects
            .filter(host=self.request.user, status=GameSession.Status.FINISHED)
            # started_at nulo = sala aberta que nunca virou jogo. Isso e lixo de
            # tentativa, nao historico: mostrar so encheria a lista de ruido.
            .exclude(started_at__isnull=True)
            .annotate(n_jogadores=Count('participants', distinct=True))
            .order_by('-started_at')
        )


class ExcluirPartidaView(LoginRequiredMixin, View):
    """Apaga uma partida do historico.

    So POST: apagar muda o estado do sistema, e um link GET seria seguido por
    pre-carregamento do navegador. So partidas ENCERRADAS podem ser apagadas —
    para uma em andamento a acao correta e encerrar, que e outra coisa.
    """

    def post(self, request, pk):
        partida = get_object_or_404(
            GameSession,
            pk=pk,
            host=request.user,
            status=GameSession.Status.FINISHED,
        )
        titulo = partida.quiz_snapshot.get('title', 'Partida')
        # O cascade leva participantes e respostas junto: a partida e a unidade
        # do historico, nao faria sentido guardar as respostas sem ela.
        partida.delete()
        messages.success(request, f'Partida de "{titulo}" removida do histórico.')
        return redirect('games:historico')


class EstatisticasView(LoginRequiredMixin, DetailView):
    """Desempenho de uma partida, pergunta a pergunta."""

    template_name = 'games/estatisticas.html'
    context_object_name = 'partida'

    def get_queryset(self):
        return GameSession.objects.filter(host=self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        resumo = self.object.resumo()

        # Os cartoes do topo saem prontos daqui, ja formatados. Fazer isso no
        # template exigiria filtro para cada caso e espalharia a formatacao.
        segundos = resumo['duracao_segundos']
        if segundos is None:
            duracao = '—'
        elif segundos < 60:
            duracao = f'{segundos}s'
        else:
            duracao = f'{segundos // 60}min {segundos % 60}s'

        context['resumo'] = resumo
        context['resumo_cards'] = [
            ('Jogadores', resumo['jogadores']),
            ('Perguntas', resumo['perguntas']),
            ('Aproveitamento', f"{resumo['aproveitamento']}%"),
            ('Duração', duracao),
        ]
        context['perguntas'] = self.object.estatisticas()
        context['ranking'] = self.object.participants.order_by(
            'final_position', '-score', 'joined_at'
        )
        return context


class SalaHostView(LoginRequiredMixin, DetailView):
    """A sala de espera vista pelo host: PIN grande e lista de quem entrou."""

    template_name = 'games/sala_host.html'
    context_object_name = 'partida'
    slug_field = 'pin'
    slug_url_kwarg = 'pin'

    def get_queryset(self):
        # Mesma defesa das outras telas: a partida so e alcancavel pelo host dela.
        return GameSession.objects.filter(host=self.request.user)

    def get_object(self, queryset=None):
        queryset = queryset if queryset is not None else self.get_queryset()
        # O PIN so e unico entre partidas ABERTAS; entre encerradas ele se repete.
        # Por isso filter().first() e nao get(): com get, um host que ja rodou
        # duas partidas com o mesmo PIN receberia MultipleObjectsReturned. O
        # Meta.ordering e -created_at, entao first() traz a mais recente.
        partida = queryset.filter(pin=self.kwargs['pin']).first()
        if partida is None:
            raise Http404('Partida não encontrada.')
        return partida


# ── Lado do jogador ──────────────────────────────────────────────────────────
# Estas duas views sao PUBLICAS: o jogador nao tem conta. Quem ele e fica na
# sessao do navegador, gravada quando ele entra com PIN e apelido.

class EntrarView(FormView):
    """Tela publica de entrada: PIN + apelido."""

    template_name = 'games/entrar.html'
    form_class = EntrarPartidaForm

    def get_initial(self):
        # Permite chegar por /jogar/?pin=123456, util para link ou QR code.
        return {'pin': self.request.GET.get('pin', '')}

    def form_valid(self, form):
        partida = form.cleaned_data['partida']
        try:
            jogador = Participant.objects.create(
                session=partida, nickname=form.cleaned_data['nickname']
            )
        except IntegrityError:
            # Dois jogadores enviaram o mesmo apelido ao mesmo tempo e passaram
            # os dois pela checagem do formulario. A constraint do banco barrou
            # o segundo — e aqui isso vira mensagem em vez de erro 500.
            form.add_error('nickname', 'Esse apelido acabou de ser usado. Escolha outro.')
            return self.form_invalid(form)

        self.request.session[CHAVE_JOGADOR] = jogador.pk
        return redirect('games:sala_jogador', pin=partida.pin)


class SalaJogadorView(View):
    """Onde o jogador espera o host iniciar."""

    def get(self, request, pin):
        jogador_id = request.session.get(CHAVE_JOGADOR)
        jogador = (
            Participant.objects.filter(pk=jogador_id, session__pin=pin)
            .select_related('session')
            .first()
            if jogador_id
            else None
        )

        # Sem identificacao valida para esta sala, volta para a entrada com o
        # PIN ja preenchido — assim quem limpou os cookies so redigita o apelido.
        if jogador is None:
            messages.info(request, 'Entre com seu apelido para participar.')
            return redirect(f"{reverse('games:entrar')}?pin={pin}")

        partida = jogador.session
        if partida.status == GameSession.Status.FINISHED:
            messages.info(request, 'Essa partida foi encerrada.')
            return redirect('games:entrar')

        return render(request, 'games/sala_jogador.html', {
            'partida': partida,
            'jogador': jogador,
        })
