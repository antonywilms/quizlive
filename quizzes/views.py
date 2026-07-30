from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import Count
from django.urls import reverse_lazy
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from .forms import QuizForm
from .models import Quiz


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
