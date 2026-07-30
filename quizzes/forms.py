from django import forms

from .models import Quiz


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
