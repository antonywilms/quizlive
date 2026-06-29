from django.contrib import admin
from .models import Quiz, Question, AnswerOption


class AnswerOptionInline(admin.TabularInline):
    model = AnswerOption
    extra = 4
    fields = ('text', 'is_correct')


class QuestionInline(admin.StackedInline):
    model = Question
    extra = 1
    fields = ('order', 'text', 'image', 'time_limit')
    show_change_link = True  # link para editar a pergunta individualmente (com as respostas)


@admin.register(Quiz)
class QuizAdmin(admin.ModelAdmin):
    list_display = ('title', 'created_by', 'question_count', 'is_active', 'created_at')
    list_filter = ('is_active', 'created_by')
    search_fields = ('title',)
    inlines = [QuestionInline]


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'quiz', 'time_limit', 'order')
    list_filter = ('quiz',)
    inlines = [AnswerOptionInline]
