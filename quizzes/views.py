from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count
from django.views.generic import ListView

from .models import Quiz


class QuizListView(LoginRequiredMixin, ListView):
    model = Quiz
    template_name = 'quizzes/quiz_list.html'
    context_object_name = 'quizzes'
    paginate_by = 12

    def get_queryset(self):
        # O annotate faz o COUNT dentro da mesma query da listagem. Sem ele, mostrar
        # a contagem no template chamaria Quiz.question_count() uma vez por card —
        # o problema N+1: 1 query pra lista, mais 1 por quiz.
        # O order_by explicito e necessario por causa da paginacao: o annotate cria
        # um GROUP BY, e nesse caso o QuerySet.ordered do Django passa a devolver
        # False mesmo com Meta.ordering definido. Sem ordem garantida, o paginador
        # avisa que um item pode aparecer em duas paginas.
        return (
            Quiz.objects
            .filter(created_by=self.request.user)
            .annotate(num_questions=Count('questions'))
            .order_by('-created_at')
        )
