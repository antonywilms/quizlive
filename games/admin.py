from django.contrib import admin

from .models import GameSession, Participant, Response


class ResponseInline(admin.TabularInline):
    model = Response
    extra = 0
    fields = ('question_index', 'selected_index', 'is_correct', 'response_time_ms', 'points')


class ParticipantInline(admin.TabularInline):
    model = Participant
    extra = 0
    fields = ('nickname', 'score', 'final_position', 'joined_at')
    readonly_fields = ('joined_at',)
    show_change_link = True  # abre o participante para ver as respostas dele


@admin.register(GameSession)
class GameSessionAdmin(admin.ModelAdmin):
    list_display = ('pin', 'titulo_do_snapshot', 'status', 'host', 'created_at')
    list_filter = ('status', 'host')
    search_fields = ('pin',)
    # O snapshot e historico: nao deve ser editado pela interface, so lido.
    readonly_fields = ('quiz_snapshot', 'created_at')
    inlines = [ParticipantInline]

    @admin.display(description='Quiz')
    def titulo_do_snapshot(self, obj):
        return obj.quiz_snapshot.get('title', '—')


@admin.register(Participant)
class ParticipantAdmin(admin.ModelAdmin):
    list_display = ('nickname', 'session', 'score', 'final_position')
    list_filter = ('session',)
    inlines = [ResponseInline]
