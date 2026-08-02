from django import forms
from django.forms import BaseInlineFormSet, inlineformset_factory

from .models import AnswerOption, Question, Quiz


class QuizForm(forms.ModelForm):
    class Meta:
        model = Quiz
        # created_by fica FORA de propósito: quem cria é sempre o usuário logado,
        # definido na view. Se estivesse aqui, o navegador poderia escolher o dono.
        fields = ['title', 'description', 'cover', 'is_active']
        labels = {
            'title': 'Título',
            'description': 'Descrição',
            'cover': 'Imagem de capa',
            'is_active': 'Quiz ativo',
        }
        help_texts = {
            'description': 'Opcional. Aparece no card do dashboard.',
            'cover': 'Opcional. Se não houver, o card mostra a inicial do título.',
            'is_active': 'Quizzes inativos não aparecem como disponíveis para jogar.',
        }
        widgets = {
            'title': forms.TextInput(attrs={
                'class': 'input input-bordered w-full',
                'placeholder': 'Ex: Argumentos de venda — Torre Aurora',
                'autofocus': 'autofocus',
            }),
            'description': forms.Textarea(attrs={
                'class': 'textarea textarea-bordered w-full',
                'rows': 6,
                'placeholder': 'Do que esse quiz trata?',
            }),
            'cover': forms.ClearableFileInput(attrs={
                'class': 'file-input file-input-bordered w-full',
                'accept': 'image/*',
                'id': 'campo-capa',
            }),
            'is_active': forms.CheckboxInput(attrs={
                'class': 'toggle toggle-primary',
                'id': 'campo-ativo',
            }),
        }


class QuestionForm(forms.ModelForm):
    class Meta:
        model = Question
        # quiz fica FORA pelo mesmo motivo de created_by no QuizForm: a pergunta
        # pertence ao quiz da URL, definido na view, nunca ao que o navegador diz.
        # order fica FORA: a posicao e definida arrastando na lista de perguntas,
        # nao digitando um numero. Campo manual permitiria duas perguntas na
        # mesma posicao e brigaria com o arrastar.
        fields = ['text', 'image', 'time_limit']
        labels = {
            'text': 'Enunciado',
            'image': 'Imagem (opcional)',
            'time_limit': 'Tempo para responder',
        }
        help_texts = {
            'time_limit': 'Em segundos.',
        }
        widgets = {
            'text': forms.Textarea(attrs={
                'class': 'textarea textarea-bordered w-full',
                'rows': 3,
                'placeholder': 'Ex: Qual o prazo de entrega da Torre Aurora?',
                'autofocus': 'autofocus',
            }),
            'image': forms.ClearableFileInput(attrs={
                'class': 'file-input file-input-bordered w-full',
                'accept': 'image/*',
                'id': 'campo-imagem',
            }),
            'time_limit': forms.NumberInput(attrs={
                'class': 'input input-bordered w-full',
                'min': 5,
                'max': 300,
            }),
        }


class BaseAnswerOptionFormSet(BaseInlineFormSet):
    """Valida o CONJUNTO de alternativas, não cada uma isolada.

    "Pelo menos 2 alternativas" e "pelo menos 1 correta" sao impossiveis de
    verificar num formulario sozinho: uma alternativa nao sabe se alguma outra
    foi marcada como certa. Regra que depende do conjunto mora aqui; regra de um
    campo so mora no clean() do proprio form.
    """

    def clean(self):
        super().clean()
        # Se algum formulario individual ja falhou, nao empilhar erro do conjunto.
        if any(self.errors):
            return

        preenchidas = [
            form.cleaned_data
            for form in self.forms
            # Extras nao tocados vem com cleaned_data vazio; sem esta checagem
            # eles contariam como alternativas. E o que esta marcado para
            # exclusao nao pode contar, senao nao daria para apagar nenhuma.
            if form.cleaned_data
            and form.cleaned_data.get('text')
            and not form.cleaned_data.get('DELETE')
        ]

        if len(preenchidas) < 2:
            raise forms.ValidationError('Preencha pelo menos 2 alternativas.')
        if not any(opcao.get('is_correct') for opcao in preenchidas):
            raise forms.ValidationError('Marque qual alternativa é a correta.')


def answer_option_formset(extra):
    """Formset de alternativas ligado a uma pergunta.

    O inlineformset_factory cuida de criar, alterar e apagar AnswerOption numa
    tacada só, controlando tudo pelos campos ocultos do management form
    (TOTAL_FORMS e afins) — que o template PRECISA renderizar, senão o POST
    estoura com erro de dados adulterados.

    O `extra` varia: 4 campos vazios na criação (formato mais comum), 1 na
    edição, para não poluir a tela com espaços em branco.
    """
    return inlineformset_factory(
        Question,
        AnswerOption,
        formset=BaseAnswerOptionFormSet,
        # order entra como campo oculto: quem escreve nele e o JavaScript do
        # arrastar, renumerando as linhas pela posicao no DOM. O host ve so o
        # selo com o numero, que e leitura.
        fields=['text', 'is_correct', 'order'],
        extra=extra,
        max_num=6,
        validate_max=True,  # sem isto o teto seria só visual; um POST forjado passaria
        can_delete=True,
        labels={'text': 'Alternativa', 'is_correct': 'Correta'},
        widgets={
            'text': forms.TextInput(attrs={
                # campo-alternativa e o gancho do CSS que esconde os controles
                # da linha enquanto ela esta vazia; o placeholder e obrigatorio
                # para :placeholder-shown funcionar.
                'class': 'input input-bordered w-full campo-alternativa',
                'placeholder': 'Texto da alternativa',
            }),
            # is_correct NAO tem widget aqui de proposito: o template desenha um
            # <input type="radio"> unico, compartilhado por todas as linhas, que
            # e o que garante UMA correta so. A view traduz esse radio de volta
            # para o campo is_correct de cada linha antes de validar o formset.
            'order': forms.HiddenInput(),
        },
    )
