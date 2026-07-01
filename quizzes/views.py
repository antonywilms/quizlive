from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import ListView

from .models import Quiz


class QuizListView(LoginRequiredMixin, ListView):
    model = Quiz
    template_name = 'quizzes/quiz_list.html'
    context_object_name = 'quizzes'

    def get_queryset(self):
        return Quiz.objects.filter(created_by=self.request.user)
