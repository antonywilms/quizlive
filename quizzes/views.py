import json

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db import transaction
from django.db.models import Count, Max
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.views import View
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from .forms import QuestionForm, QuizForm, answer_option_formset
from .models import Question, Quiz


class OwnerQuizMixin(LoginRequiredMixin):
    """Restringe o queryset aos quizzes do usuario logado.

    Isto e a defesa principal das views de detalhe/edicao/exclusao. Sem ela,
    /quizzes/3/editar/ deixaria qualquer host abrir o quiz de outro apenas
    trocando o numero na URL. Filtrar no queryset (em vez de checar depois)
    faz o Django devolver 404, o que tambem evita confirmar que aquele id existe.
    """

    def get_queryset(self):
        return Quiz.objects.filter(created_by=self.request.user)


class QuizListView(OwnerQuizMixin, ListView):
    model = Quiz
    template_name = 'quizzes/quiz_list.html'
    context_object_name = 'quizzes'
    paginate_by = 12

    def get_queryset(self):
        # O annotate faz o COUNT dentro da mesma query da listagem. Sem ele, mostrar
        # a contagem no template chamaria Quiz.question_count() uma vez por card —
        # o problema N+1: 1 query pra lista, mais 1 por quiz.
        #
        # O order_by explicito e necessario por causa da paginacao: o annotate cria
        # um GROUP BY, e nesse caso o QuerySet.ordered do Django passa a devolver
        # False mesmo com Meta.ordering definido. Sem ordem garantida, o paginador
        # avisa que um item pode aparecer em duas paginas.
        return (
            super().get_queryset()
            .annotate(num_questions=Count('questions'))
            .order_by('-created_at')
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Partidas abertas deste host. Sem isto, uma partida em andamento fica
        # invisivel depois que o host sai da tela dela: ele nao tem como saber
        # que existe, nem qual e o PIN, e clicar "Jogar" o levaria de volta para
        # ela sem explicacao.
        from games.models import GameSession

        context['partidas_abertas'] = (
            GameSession.objects
            .filter(host=self.request.user, status__in=GameSession.ABERTAS)
            .order_by('-created_at')
        )
        return context


class QuizCreateView(LoginRequiredMixin, SuccessMessageMixin, CreateView):
    model = Quiz
    form_class = QuizForm
    template_name = 'quizzes/quiz_form.html'
    success_url = reverse_lazy('quizzes:list')
    success_message = 'Quiz "%(title)s" criado.'

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        return super().form_valid(form)


class QuizUpdateView(OwnerQuizMixin, SuccessMessageMixin, UpdateView):
    form_class = QuizForm
    template_name = 'quizzes/quiz_form.html'
    success_url = reverse_lazy('quizzes:list')
    success_message = 'Quiz "%(title)s" atualizado.'


class QuizDeleteView(OwnerQuizMixin, DeleteView):
    success_url = reverse_lazy('quizzes:list')

    def form_valid(self, form):
        # A mensagem e montada antes da exclusao: depois o objeto nao existe mais.
        # Nao uso SuccessMessageMixin aqui porque ele interpola a partir do
        # cleaned_data, que num formulario de exclusao vem vazio.
        messages.success(self.request, f'Quiz "{self.object.title}" excluído.')
        return super().form_valid(form)


# ── Perguntas ────────────────────────────────────────────────────────────────

class OwnerQuestionMixin(LoginRequiredMixin):
    """A mesma defesa do OwnerQuizMixin, um nivel abaixo.

    A pergunta so e alcancavel se o quiz dela pertence ao usuario logado. Como o
    filtro esta no queryset, uma pergunta de outro host devolve 404 — nao 403,
    que confirmaria que aquele id existe.
    """

    def get_queryset(self):
        return Question.objects.filter(quiz__created_by=self.request.user)


class QuizQuestionsView(OwnerQuizMixin, DetailView):
    """Lista as perguntas de um quiz."""

    template_name = 'quizzes/question_list.html'
    context_object_name = 'quiz'

    def get_queryset(self):
        # prefetch_related evita N+1: sem ele, mostrar as alternativas de cada
        # pergunta dispararia uma query por pergunta.
        return super().get_queryset().prefetch_related('questions__options')


class QuestionFormsetMixin:
    """Junta o QuestionForm com o formset de alternativas.

    O Django nao traz isso pronto: CreateView e UpdateView sabem lidar com UM
    formulario. O trabalho aqui e (1) por o formset no contexto para o template
    renderizar e (2) validar os dois ANTES de gravar qualquer coisa — senao a
    pergunta seria salva mesmo com as alternativas invalidas.
    """

    form_class = QuestionForm
    template_name = 'quizzes/question_form.html'
    extra_options = 1

    def get_formset(self):
        FormSet = answer_option_formset(self.extra_options)
        return FormSet(
            data=self._dados_traduzidos(),
            # Na criacao ainda nao existe pergunta; um Question() vazio basta,
            # porque validar alternativa nao depende do pai estar gravado.
            instance=self.object or Question(),
        )

    def _dados_traduzidos(self):
        """Converte o radio unico do template nos is_correct de cada linha.

        O template usa um <input type="radio" name="correta"> compartilhado por
        todas as alternativas — e assim que o navegador garante que so uma fica
        marcada. Mas o formset espera um campo por linha (options-N-is_correct).
        Esta traducao acontece ANTES da validacao, entao a regra "so uma correta"
        vale tambem para um POST forjado: tudo que veio em options-N-is_correct e
        descartado e so a linha escolhida no radio e remarcada.
        """
        if self.request.method != 'POST':
            return None

        dados = self.request.POST.copy()
        escolhida = dados.get('correta')
        try:
            total = int(dados.get('options-TOTAL_FORMS', 0))
        except (TypeError, ValueError):
            # Management form corrompido: deixa o proprio formset acusar o erro.
            return dados

        for i in range(total):
            chave = f'options-{i}-is_correct'
            dados.pop(chave, None)
            if str(i) == escolhida:
                dados[chave] = 'on'
        return dados

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Nao usar setdefault: ele avaliaria get_formset() mesmo quando o formset
        # ja veio de form_valid, criando um segundo formset a toa.
        if 'formset' not in context:
            context['formset'] = self.get_formset()
        context['quiz'] = self.get_quiz()
        return context

    def form_valid(self, form):
        formset = self.get_formset()
        if not formset.is_valid():
            # Form ok mas alternativas invalidas: devolve a tela com os erros,
            # sem gravar nada.
            return self.render_to_response(
                self.get_context_data(form=form, formset=formset)
            )

        # atomic: ou a pergunta e as alternativas entram juntas, ou nada entra.
        with transaction.atomic():
            self.object = form.save()
            formset.instance = self.object
            formset.save()

        messages.success(self.request, self.mensagem_sucesso)
        return redirect(self.get_success_url())

    def get_success_url(self):
        return reverse('quizzes:questions', kwargs={'pk': self.get_quiz().pk})


class QuestionCreateView(QuestionFormsetMixin, LoginRequiredMixin, CreateView):
    extra_options = 4  # formato mais comum; na edicao cai para 1
    mensagem_sucesso = 'Pergunta adicionada.'

    def get_quiz(self):
        # Memorizado porque e chamado varias vezes por request (get_initial,
        # get_context_data, form_valid, get_success_url) e cada chamada seria
        # uma query.
        if not hasattr(self, '_quiz'):
            # O quiz vem da URL e e filtrado por dono: e o que impede adicionar
            # pergunta no quiz de outro host trocando o numero na URL.
            self._quiz = get_object_or_404(
                Quiz, pk=self.kwargs['quiz_pk'], created_by=self.request.user
            )
        return self._quiz

    def form_valid(self, form):
        quiz = self.get_quiz()
        form.instance.quiz = quiz
        # order nao esta no formulario (a posicao se define arrastando na lista),
        # entao a pergunta nova entra no fim.
        ultima = quiz.questions.aggregate(Max('order'))['order__max'] or 0
        form.instance.order = ultima + 1
        return super().form_valid(form)


class QuestionUpdateView(QuestionFormsetMixin, OwnerQuestionMixin, UpdateView):
    mensagem_sucesso = 'Pergunta atualizada.'

    def get_quiz(self):
        return self.object.quiz


class QuestionReorderView(LoginRequiredMixin, View):
    """Grava a nova ordem das perguntas depois de arrastar.

    Recebe JSON com a lista de ids na ordem desejada e regrava o campo order.
    Nao devolve HTML: o navegador ja reposicionou os cards, aqui so persistimos.
    """

    def post(self, request, pk):
        quiz = get_object_or_404(Quiz, pk=pk, created_by=request.user)

        try:
            ids = json.loads(request.body)['ordem']
            ids = [int(i) for i in ids]
        except (ValueError, TypeError, KeyError):
            return HttpResponseBadRequest('payload invalido')

        # So perguntas DESTE quiz entram. Um id de fora e simplesmente ignorado,
        # entao nao da para reordenar (nem tocar) pergunta de outro host.
        perguntas = {p.pk: p for p in quiz.questions.all()}
        atualizar = []
        for posicao, pk_pergunta in enumerate(ids, start=1):
            pergunta = perguntas.get(pk_pergunta)
            if pergunta is not None:
                pergunta.order = posicao
                atualizar.append(pergunta)

        # bulk_update: um UPDATE so, em vez de um por pergunta.
        Question.objects.bulk_update(atualizar, ['order'])
        return JsonResponse({'ok': True, 'atualizadas': len(atualizar)})


class QuestionDeleteView(OwnerQuestionMixin, DeleteView):
    def get_success_url(self):
        return reverse('quizzes:questions', kwargs={'pk': self.object.quiz.pk})

    def form_valid(self, form):
        messages.success(self.request, 'Pergunta excluída.')
        return super().form_valid(form)
