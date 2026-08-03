from django import forms

from .models import GameSession


class EntrarPartidaForm(forms.Form):
    """PIN + apelido. E o unico formulario publico do projeto."""

    pin = forms.CharField(
        label='PIN da partida',
        max_length=6,
        widget=forms.TextInput(attrs={
            'class': 'input input-bordered w-full text-center text-2xl tracking-[0.3em] font-semibold',
            'placeholder': '000000',
            # inputmode numeric faz o celular abrir o teclado de numeros, que e
            # o aparelho onde o jogador vai estar.
            'inputmode': 'numeric',
            'autocomplete': 'off',
            'autofocus': 'autofocus',
        }),
    )
    nickname = forms.CharField(
        label='Seu apelido',
        max_length=20,
        widget=forms.TextInput(attrs={
            'class': 'input input-bordered w-full',
            'placeholder': 'Como você aparece no placar',
            'autocomplete': 'off',
        }),
    )

    def clean_pin(self):
        pin = self.cleaned_data['pin'].strip()
        if not pin.isdigit() or len(pin) != 6:
            raise forms.ValidationError('O PIN tem 6 dígitos.')
        return pin

    def clean_nickname(self):
        return self.cleaned_data['nickname'].strip()

    def clean(self):
        cleaned = super().clean()
        pin = cleaned.get('pin')
        apelido = cleaned.get('nickname')
        if not pin or not apelido:
            return cleaned

        # Entre encerradas o PIN se repete, entao filtro pelas ABERTAS e pego a
        # mais recente.
        partida = (
            GameSession.objects.filter(pin=pin, status__in=GameSession.ABERTAS)
            .order_by('-created_at')
            .first()
        )
        if partida is None:
            raise forms.ValidationError(
                'Não encontramos uma partida aberta com esse PIN. '
                'Confira com quem está apresentando.'
            )
        if partida.status == GameSession.Status.ACTIVE:
            raise forms.ValidationError(
                'Essa partida já começou. Não dá para entrar no meio.'
            )

        # iexact e mais amigavel que a constraint do banco, que e exata: dois
        # "Ana" e "ana" no mesmo placar so confundiriam. A constraint continua
        # sendo a ultima linha de defesa contra corrida entre dois envios.
        if partida.participants.filter(nickname__iexact=apelido).exists():
            self.add_error('nickname', 'Esse apelido já está em uso nessa sala.')

        cleaned['partida'] = partida
        return cleaned
