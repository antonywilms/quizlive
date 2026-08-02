from django.urls import path
from . import views

app_name = 'quizzes'

urlpatterns = [
    path('', views.QuizListView.as_view(), name='list'),
    path('novo/', views.QuizCreateView.as_view(), name='create'),
    path('<int:pk>/editar/', views.QuizUpdateView.as_view(), name='update'),
    path('<int:pk>/excluir/', views.QuizDeleteView.as_view(), name='delete'),

    # Perguntas. As rotas que recebem o quiz usam <int:pk> ou <int:quiz_pk>; as
    # que recebem a pergunta comecam pelo literal 'perguntas/', entao nao ha
    # ambiguidade com as rotas de quiz acima.
    path('<int:pk>/perguntas/', views.QuizQuestionsView.as_view(), name='questions'),
    path('<int:quiz_pk>/perguntas/nova/',
         views.QuestionCreateView.as_view(), name='question_create'),
    path('<int:pk>/perguntas/reordenar/',
         views.QuestionReorderView.as_view(), name='question_reorder'),
    path('perguntas/<int:pk>/editar/',
         views.QuestionUpdateView.as_view(), name='question_update'),
    path('perguntas/<int:pk>/excluir/',
         views.QuestionDeleteView.as_view(), name='question_delete'),
]
