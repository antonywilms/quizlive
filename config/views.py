"""Páginas do site que não pertencem a nenhum app.

Hoje é só a landing. Ela não vive em accounts nem em quizzes porque não é sobre
conta nem sobre quiz — é sobre o produto inteiro.
"""

from django.views.generic import TemplateView


class LandingView(TemplateView):
    template_name = 'landing.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # O conteúdo vem daqui e não escrito no template porque são listas
        # repetidas em laço: no template, cada item viraria um bloco de HTML
        # copiado, e mudar o desenho exigiria mexer em todos.
        context['passos'] = [
            ('1', 'Monte o quiz',
             'Escreva as perguntas, defina as alternativas e quanto tempo cada '
             'uma vale. Arraste para reordenar.'),
            ('2', 'Projete o PIN',
             'Abra a partida e mostre a tela. Quem quiser participar entra pelo '
             'celular com o PIN e um apelido — sem instalar nada, sem criar conta.'),
            ('3', 'Jogue e analise',
             'As perguntas aparecem para todos ao mesmo tempo. No fim, você vê o '
             'pódio e o desempenho pergunta a pergunta.'),
        ]

        context['recursos'] = [
            ('⚡', 'Tempo real de verdade',
             'As telas conversam por WebSocket. Ninguém precisa atualizar a '
             'página para ver quem entrou ou quem já respondeu.'),
            ('🏆', 'Pontuação por velocidade',
             'Acertar vale mais quando se responde rápido. O ranking sai na hora, '
             'a cada rodada.'),
            ('📊', 'Onde a equipe tropeça',
             'O relatório mostra o percentual de acerto de cada pergunta e como '
             'os votos se distribuíram entre as alternativas.'),
            ('📱', 'O celular é o controle',
             'O participante usa o aparelho que já tem no bolso. Você usa a tela '
             'grande que já está na sala.'),
            ('🗂️', 'Histórico que não muda',
             'Cada partida guarda uma fotografia do quiz. Editar as perguntas '
             'depois não reescreve o que já aconteceu.'),
            ('🔒', 'Cada host no seu canto',
             'Seus quizzes e suas partidas são seus. O PIN só funciona enquanto '
             'a sala está aberta.'),
        ]

        context['aplicacoes'] = [
            ('Equipes de vendas',
             'Fixe argumentos, condições de pagamento e respostas para as '
             'objeções mais comuns — e descubra quem ainda erra o essencial.'),
            ('Integração de novatos',
             'Transforme o material de onboarding em partida. Aprende-se mais '
             'competindo do que lendo um PDF.'),
            ('Reuniões e eventos',
             'Quebre o gelo, revise o que foi apresentado e mantenha a sala '
             'acordada depois do almoço.'),
        ]
        return context
