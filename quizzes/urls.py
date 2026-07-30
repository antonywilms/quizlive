from django.urls import path
from . import views

app_name = 'quizzes'

urlpatterns = [
    path('', views.QuizListView.as_view(), name='list'),
    path('novo/', views.QuizCreateView.as_view(), name='create'),
    path('<int:pk>/editar/', views.QuizUpdateView.as_view(), name='update'),
    path('<int:pk>/excluir/', views.QuizDeleteView.as_view(), name='delete'),
]
