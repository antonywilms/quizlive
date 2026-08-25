from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm

User = get_user_model()

CLASSE_INPUT = 'input input-bordered w-full'


class CadastroForm(UserCreationForm):
    """Criacao de conta de host.

    Herda de UserCreationForm para nao reimplementar o que o Django ja faz bem:
    conferir as duas senhas, rodar os validadores de senha do settings e gravar
    o hash — nunca a senha em texto.

    Usa get_user_model() e nao accounts.User direto, pela mesma disciplina do
    settings.AUTH_USER_MODEL no resto do projeto.
    """

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('first_name', 'last_name', 'username', 'email')
        labels = {
            'first_name': 'Nome',
            'last_name': 'Sobrenome',
            'username': 'Nome de usuário',
            'email': 'E-mail',
        }
        help_texts = {
            'username': 'Letras, números e @/./+/-/_ apenas.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # O e-mail e opcional no AbstractUser. Aqui ele e obrigatorio: sem ele
        # nao ha como recuperar a senha, e a conta ficaria perdida.
        self.fields['email'].required = True
        self.fields['email'].label = 'E-mail'

        # O nome tambem e opcional no AbstractUser, mas e o que aparece na barra
        # lateral: sem ele a conta ficaria sem identidade na propria interface.
        # O sobrenome continua opcional — nem todo mundo usa um.
        self.fields['first_name'].required = True
        self.fields['last_name'].required = False
        self.fields['last_name'].help_text = 'Opcional.'

        self.fields['password1'].label = 'Senha'
        self.fields['password2'].label = 'Confirme a senha'

        # O texto padrao do Django lista as quatro regras dos validadores, o que
        # ocupa mais espaco que o proprio formulario. Uma linha resume; quando a
        # senha e recusada, a mensagem de erro diz exatamente o que faltou.
        self.fields['password1'].help_text = (
            'Pelo menos 8 caracteres. Evite senhas óbvias ou só números.'
        )
        self.fields['password2'].help_text = ''

        # As classes visuais sao aplicadas em laco porque password1 e password2
        # vem da classe pai e nao aparecem no Meta.widgets.
        for nome, campo in self.fields.items():
            campo.widget.attrs['class'] = CLASSE_INPUT
            campo.widget.attrs.setdefault('autocomplete', 'off')

        self.fields['first_name'].widget.attrs['autofocus'] = 'autofocus'
        self.fields['first_name'].widget.attrs['placeholder'] = 'como a equipe te chama'
        self.fields['username'].widget.attrs['placeholder'] = 'como você vai entrar'
        self.fields['email'].widget.attrs['placeholder'] = 'seu@email.com'
        self.fields['password1'].widget.attrs['autocomplete'] = 'new-password'
        self.fields['password2'].widget.attrs['autocomplete'] = 'new-password'

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        # O AbstractUser nao poe unique no email. Sem esta checagem, duas contas
        # com o mesmo endereco tornariam a recuperacao de senha ambigua.
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('Já existe uma conta com esse e-mail.')
        return email
