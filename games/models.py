import secrets
from datetime import timedelta
from math import ceil

from django.conf import settings
from django.db import IntegrityError, models
from django.utils import timezone


def montar_snapshot(quiz):
    """Congela o quiz num dicionario, do jeito que ele esta AGORA.

    E o que torna o historico imutavel: a partida guarda esta foto, entao editar
    ou apagar o quiz depois nao muda nem apaga o que ja aconteceu.

    O indice de cada pergunta e de cada alternativa nesta lista e o identificador
    usado por Response — ver o comentario la.
    """
    return {
        'quiz_id': quiz.pk,
        'title': quiz.title,
        'description': quiz.description,
        'questions': [
            {
                'text': pergunta.text,
                'image': pergunta.image.url if pergunta.image else None,
                'time_limit': pergunta.time_limit,
                'options': [
                    {'text': opcao.text, 'is_correct': opcao.is_correct}
                    for opcao in pergunta.options.all()
                ],
            }
            for pergunta in quiz.questions.prefetch_related('options')
        ],
    }


#: Pontos de um acerto instantaneo. Quem responde no ultimo instante leva
#: metade — a formula premia velocidade sem tornar o acerto tardio inutil.
PONTOS_BASE = 1000


def calcular_pontos(acertou, tempo_ms, limite_segundos):
    """Acerto vale de PONTOS_BASE ate a metade dele, conforme a demora.

    Errar vale zero: velocidade so conta para quem acertou, senao chutar rapido
    seria uma estrategia.
    """
    if not acertou:
        return 0
    if not limite_segundos:
        return PONTOS_BASE
    fracao = min(1.0, max(0.0, tempo_ms / (limite_segundos * 1000)))
    return round(PONTOS_BASE * (1 - fracao / 2))


class GameSession(models.Model):
    """Uma partida. Nasce quando o host abre a sala e morre quando ele encerra."""

    class Status(models.TextChoices):
        WAITING = 'waiting', 'Aguardando jogadores'
        ACTIVE = 'active', 'Em andamento'
        FINISHED = 'finished', 'Encerrada'

    # Enquanto a partida esta num destes status, o PIN dela esta "em uso".
    ABERTAS = [Status.WAITING, Status.ACTIVE]

    # SET_NULL, nao CASCADE: apagar o quiz nao pode apagar as partidas que ja
    # aconteceram. O que a partida precisa saber do quiz esta no snapshot.
    quiz = models.ForeignKey(
        'quizzes.Quiz',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sessions',
    )
    host = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='game_sessions',
    )
    pin = models.CharField(max_length=6, db_index=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.WAITING
    )
    quiz_snapshot = models.JSONField()

    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    # Estado da partida em andamento. Fica aqui, e nao no Redis, por decisao
    # registrada no CLAUDE.md: uma fonte de verdade so, igual em desenvolvimento
    # e producao, e a partida sobrevive a um reinicio do servidor.
    # Nulo enquanto ninguem comecou.
    current_question_index = models.PositiveIntegerField(null=True, blank=True)
    # Marco zero do cronometro. E a partir daqui que a velocidade da resposta e
    # medida, no servidor — o relogio do celular do jogador nao e confiavel.
    question_started_at = models.DateTimeField(null=True, blank=True)
    # Indice da pergunta cujo resultado JA foi mostrado. Marca o fim da rodada:
    # depois de revelado, quem ainda nao respondeu perde a vez — senao veria a
    # resposta certa na tela e responderia em seguida.
    revealed_question_index = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            # Indice unico PARCIAL: o PIN so precisa ser unico entre partidas
            # abertas. Seis digitos dao 1 milhao de combinacoes; se fosse unico
            # no historico inteiro, as colisoes cresceriam para sempre e um dia
            # faltaria PIN. Encerrada a partida, o PIN volta a ficar livre.
            models.UniqueConstraint(
                fields=['pin'],
                condition=models.Q(status__in=['waiting', 'active']),
                name='pin_unico_entre_partidas_abertas',
            ),
        ]

    def __str__(self):
        return f'{self.pin} — {self.quiz_snapshot.get("title", "?")}'

    @classmethod
    def gerar_pin(cls, tentativas=20):
        """Sorteia um PIN de 6 digitos que nenhuma partida aberta esteja usando.

        secrets em vez de random: o random do Python e previsivel a partir de
        algumas saidas, e PIN adivinhavel deixaria estranhos entrarem na partida.
        """
        for _ in range(tentativas):
            pin = f'{secrets.randbelow(1_000_000):06d}'
            if not cls.objects.filter(pin=pin, status__in=cls.ABERTAS).exists():
                return pin
        raise RuntimeError('Nao consegui um PIN livre. Ha partidas abertas demais?')

    @classmethod
    def abrir(cls, quiz, host):
        """Cria a partida ja com PIN e com a foto do quiz."""
        return cls.objects.create(
            quiz=quiz,
            host=host,
            pin=cls.gerar_pin(),
            quiz_snapshot=montar_snapshot(quiz),
        )

    def iniciar(self):
        """Sai da sala de espera e coloca a primeira pergunta no ar."""
        agora = timezone.now()
        self.status = self.Status.ACTIVE
        self.started_at = agora
        self.current_question_index = 0
        self.question_started_at = agora
        self.save(update_fields=[
            'status', 'started_at', 'current_question_index', 'question_started_at',
        ])

    @property
    def pergunta_atual(self):
        i = self.current_question_index
        if i is None or i >= len(self.perguntas):
            return None
        return self.perguntas[i]

    @property
    def segundos_restantes(self):
        """Quanto falta da pergunta atual, contado pelo SERVIDOR.

        E o servidor quem sabe quando a pergunta comecou, entao e ele quem
        responde isso. Mandar sempre o time_limit cheio quebraria quem chega no
        meio: recarregar a pagina reiniciaria o cronometro daquela tela, e duas
        telas da mesma partida mostrariam tempos diferentes.
        """
        pergunta = self.pergunta_atual
        if pergunta is None:
            return 0
        if self.question_started_at is None:
            return pergunta['time_limit']
        decorrido = (timezone.now() - self.question_started_at).total_seconds()
        return max(0, ceil(pergunta['time_limit'] - decorrido))

    def payload_pergunta(self):
        """Como a pergunta viaja para os navegadores.

        Repare no que NAO vai junto: o is_correct de cada alternativa. O snapshot
        tem essa informacao, mas ela nao pode sair daqui — o payload chega no
        navegador do jogador, e a resposta certa ficaria visivel na aba de rede.
        Quem sabe qual e a certa e o servidor, na hora de pontuar.
        """
        pergunta = self.pergunta_atual
        if pergunta is None:
            return None
        return {
            'tipo': 'pergunta',
            'indice': self.current_question_index,
            'total': len(self.perguntas),
            'texto': pergunta['text'],
            'imagem': pergunta.get('image'),
            # tempo e o total da pergunta; restante e de onde o cronometro parte.
            # Numa pergunta nova os dois batem; para quem chega no meio, nao.
            'tempo': pergunta['time_limit'],
            'restante': self.segundos_restantes,
            'alternativas': [opcao['text'] for opcao in pergunta['options']],
        }

    def registrar_resposta(self, participante, indice_alternativa):
        """Grava a resposta de um jogador na pergunta atual.

        Devolve (resposta, motivo_da_recusa). Toda validacao mora aqui, no
        servidor: o navegador pode desabilitar botao, mas o socket esta aberto e
        aceita qualquer coisa que o jogador mande pelo console.

        A contagem de pontos NAO acontece aqui — e o 11c. Por ora grava 0.
        """
        pergunta = self.pergunta_atual

        if self.status != self.Status.ACTIVE or pergunta is None:
            return None, 'partida_parada'
        if participante.session_id != self.pk:
            # Jogador de outra partida tentando responder nesta.
            return None, 'outro_jogo'
        if self.revealed_question_index == self.current_question_index:
            # Resultado ja na tela: responder agora seria copiar a resposta.
            return None, 'rodada_encerrada'
        if self.segundos_restantes <= 0:
            return None, 'tempo_esgotado'
        if not isinstance(indice_alternativa, int) or isinstance(indice_alternativa, bool):
            return None, 'alternativa_invalida'
        if not 0 <= indice_alternativa < len(pergunta['options']):
            return None, 'alternativa_invalida'

        decorrido_ms = int(
            (timezone.now() - self.question_started_at).total_seconds() * 1000
        )

        # Quem sabe qual e a certa e o servidor, olhando o snapshot.
        acertou = pergunta['options'][indice_alternativa]['is_correct']
        pontos = calcular_pontos(acertou, decorrido_ms, pergunta['time_limit'])

        try:
            resposta = Response.objects.create(
                participant=participante,
                question_index=self.current_question_index,
                selected_index=indice_alternativa,
                is_correct=acertou,
                response_time_ms=decorrido_ms,
                points=pontos,
            )
        except IntegrityError:
            # A constraint (participant, question_index) e a defesa real contra
            # responder duas vezes: ela vale mesmo com dois envios simultaneos,
            # que uma checagem em Python deixaria passar.
            return None, 'ja_respondeu'

        if pontos:
            # F() em vez de ler-somar-gravar: a soma acontece no banco, entao
            # duas respostas simultaneas nao se sobrescrevem.
            Participant.objects.filter(pk=participante.pk).update(
                score=models.F('score') + pontos
            )

        return resposta, None

    @property
    def jogadores_conectados(self):
        """Quem esta na sala AGORA, na ordem de chegada.

        Existe como propriedade porque template do Django nao sabe filtrar:
        `partida.participants.filter(...)` nao e escrevivel la. Usar sempre isto
        nas telas ao vivo (sala de espera, contadores) e `participants` no
        historico, onde conta todo mundo que jogou.
        """
        return self.participants.filter(connected=True).order_by('joined_at')

    def todos_responderam(self):
        """Todo mundo que ESTA na sala agora ja respondeu a pergunta atual?

        Pergunta por participante, e nao comparando dois numeros, porque com
        desconexao a comparacao mente. Imagine tres jogadores: A e B respondem,
        A fecha o navegador. Sobram 2 conectados (B e C) e existem 2 respostas
        (A e B) — "2 >= 2" diria que acabou, e a rodada fecharia com C ainda
        escolhendo. O que interessa nao e quantas respostas existem, e sim se
        falta alguem PRESENTE para responder.

        Sala vazia devolve False de proposito: se todos cairem, quem decide o
        que fazer e o host (ou o cronometro), nao uma revelacao automatica para
        ninguem.
        """
        if self.current_question_index is None:
            return False
        conectados = self.participants.filter(connected=True)
        if not conectados.exists():
            return False
        return not conectados.exclude(
            responses__question_index=self.current_question_index
        ).exists()

    def revelar_resultado(self):
        """Fecha a rodada e monta o que e comum a todas as telas.

        A parte pessoal (quanto VOCE fez) nao entra aqui: ela e diferente para
        cada jogador, e o consumer acrescenta antes de enviar.
        """
        pergunta = self.pergunta_atual
        if pergunta is None:
            return None

        indice = self.current_question_index
        if self.revealed_question_index != indice:
            self.revealed_question_index = indice
            self.save(update_fields=['revealed_question_index'])

        respostas = list(
            Response.objects.filter(
                participant__session=self, question_index=indice
            ).values_list('selected_index', flat=True)
        )
        # Quantos escolheram cada alternativa. So agora isso pode ser mostrado:
        # durante a pergunta, entregaria a tendencia da sala.
        contagem = [respostas.count(i) for i in range(len(pergunta['options']))]

        correta = next(
            (i for i, o in enumerate(pergunta['options']) if o['is_correct']), None
        )

        ranking = list(
            self.participants.order_by('-score', 'joined_at')
            .values_list('nickname', 'score')[:5]
        )

        return {
            'tipo': 'resultado',
            'indice': indice,
            'total': len(self.perguntas),
            'correta': correta,
            'contagem': contagem,
            'respondidas': len(respostas),
            # Conectados, igual ao contador que corria durante a pergunta. Usar
            # o total daria um salto estranho no fim da rodada ("4 de 5" virando
            # "4 de 6") so porque alguem tinha saido la atras.
            'jogadores': self.jogadores_conectados.count(),
            'ranking': [{'apelido': n, 'pontos': p} for n, p in ranking],
            'ultima': indice >= len(self.perguntas) - 1,
        }

    def resultado_pessoal(self, participante):
        """O pedaco do resultado que so interessa a um jogador."""
        resposta = Response.objects.filter(
            participant=participante, question_index=self.current_question_index
        ).first()
        posicao = (
            self.participants.filter(score__gt=participante.score).count() + 1
        )
        return {
            'respondeu': resposta is not None,
            'acertou': bool(resposta and resposta.is_correct),
            'pontos': resposta.points if resposta else 0,
            'total': participante.score,
            'posicao': posicao,
        }

    def estatisticas(self):
        """Desempenho pergunta a pergunta, montado do snapshot + respostas.

        Tudo vem do que ficou gravado na partida: o snapshot diz quais eram as
        perguntas e alternativas naquele dia, e as respostas dizem o que a sala
        escolheu. Nada aqui consulta o Quiz atual — ele pode ter mudado ou nem
        existir mais.
        """
        respostas = Response.objects.filter(participant__session=self)
        por_pergunta = {}
        for resposta in respostas:
            por_pergunta.setdefault(resposta.question_index, []).append(resposta)

        jogadores = self.participants.count()
        linhas = []
        for indice, pergunta in enumerate(self.perguntas):
            do_indice = por_pergunta.get(indice, [])
            acertos = sum(1 for r in do_indice if r.is_correct)
            correta = next(
                (i for i, o in enumerate(pergunta['options']) if o['is_correct']), None
            )
            linhas.append({
                'numero': indice + 1,
                'texto': pergunta['text'],
                'tempo': pergunta['time_limit'],
                'correta': correta,
                'alternativas': [
                    {
                        'texto': opcao['text'],
                        'correta': i == correta,
                        'escolhas': sum(1 for r in do_indice if r.selected_index == i),
                    }
                    for i, opcao in enumerate(pergunta['options'])
                ],
                'respondidas': len(do_indice),
                'sem_resposta': max(0, jogadores - len(do_indice)),
                'acertos': acertos,
                'percentual': round(100 * acertos / len(do_indice)) if do_indice else 0,
            })
        return linhas

    def resumo(self):
        """Numeros gerais da partida, para o topo da pagina de estatisticas."""
        respostas = Response.objects.filter(participant__session=self)
        total = respostas.count()
        acertos = respostas.filter(is_correct=True).count()
        duracao = None
        if self.started_at and self.finished_at:
            duracao = int((self.finished_at - self.started_at).total_seconds())
        return {
            'jogadores': self.participants.count(),
            'perguntas': len(self.perguntas),
            'respostas': total,
            'acertos': acertos,
            'aproveitamento': round(100 * acertos / total) if total else 0,
            'duracao_segundos': duracao,
        }

    def contagem_respostas(self):
        """Quantos ja responderam a pergunta atual, de quantos estao na sala.

        O denominador conta so quem esta CONECTADO. Quem fechou o navegador nao
        e mais "alguem de quem se espera resposta", e mante-lo no total deixaria
        o contador travado num numero que nunca seria alcancado.

        Por isso o numerador pode passar o denominador: quem respondeu e so
        depois saiu continua no numerador (respondeu de fato) e some do total.
        Quem le isso e um "8 de 7"; e feio, mas e melhor que apagar uma resposta
        real. As telas mostram os dois numeros so enquanto a rodada corre.
        """
        if self.current_question_index is None:
            return 0, 0
        respondidas = Response.objects.filter(
            participant__session=self,
            question_index=self.current_question_index,
        ).count()
        return respondidas, self.participants.filter(connected=True).count()

    def avancar(self):
        """Vai para a proxima pergunta. Devolve o payload dela, ou None no fim.

        As tres coisas mudam JUNTAS de proposito: o indice, o marco do
        cronometro e a marca de revelado. Esquecer qualquer uma faria a pergunta
        nova nascer errada — ja fechada, ou com o tempo da anterior correndo.
        """
        if self.status != self.Status.ACTIVE:
            return None
        proximo = (self.current_question_index or 0) + 1
        if proximo >= len(self.perguntas):
            return None

        self.current_question_index = proximo
        self.question_started_at = timezone.now()
        self.revealed_question_index = None
        self.save(update_fields=[
            'current_question_index', 'question_started_at', 'revealed_question_index',
        ])
        return self.payload_pergunta()

    def finalizar(self):
        """Encerra a partida e congela o ranking."""
        # A posicao final vira coluna gravada, e nao algo recalculado depois:
        # o placar continuaria mudando se um dia houvesse revisao de pontos, e o
        # historico precisa registrar a classificacao daquele dia.
        for posicao, jogador in enumerate(
            self.participants.order_by('-score', 'joined_at'), start=1
        ):
            jogador.final_position = posicao
            jogador.save(update_fields=['final_position'])

        self.encerrar()
        return self.payload_final()

    def payload_final(self):
        ranking = self.participants.order_by('final_position', '-score', 'joined_at')
        return {
            'tipo': 'fim',
            'titulo': self.quiz_snapshot.get('title', ''),
            'perguntas': len(self.perguntas),
            'ranking': [
                {
                    'posicao': j.final_position,
                    'apelido': j.nickname,
                    'pontos': j.score,
                }
                for j in ranking
            ],
        }

    def encerrar(self):
        """Fecha a partida e devolve o PIN para circulacao."""
        self.status = self.Status.FINISHED
        self.finished_at = timezone.now()
        self.save(update_fields=['status', 'finished_at'])

    @classmethod
    def encerrar_abandonadas(cls, host, horas=12):
        """Fecha salas que o host abriu e nunca comecou.

        Uma sala em waiting nao consome processamento — e so uma linha na tabela.
        Mas ela ocupa um PIN, deixa jogadores entrarem numa sala sem dono e suja
        o historico. Como a limpeza roda quando o host abre a proxima partida,
        ela e barata e nao precisa de agendador.

        Limitacao consciente: um host que abandona e nunca mais volta deixa a
        linha la. Resolver isso de vez pede tarefa agendada, que fica pro deploy.
        """
        limite = timezone.now() - timedelta(hours=horas)
        return cls.objects.filter(
            host=host,
            status=cls.Status.WAITING,
            started_at__isnull=True,
            created_at__lt=limite,
        ).update(status=cls.Status.FINISHED, finished_at=timezone.now())

    @property
    def perguntas(self):
        return self.quiz_snapshot.get('questions', [])

    @property
    def chegou_a_comecar(self):
        """Partida que nunca comecou nao e historico, e lixo de tentativa."""
        return self.started_at is not None


class Participant(models.Model):
    """Quem entrou na partida pelo PIN. Nao e usuario do sistema, so um apelido."""

    session = models.ForeignKey(
        GameSession, on_delete=models.CASCADE, related_name='participants'
    )
    nickname = models.CharField(max_length=20)
    score = models.PositiveIntegerField(default=0)
    # Se o socket deste jogador esta aberto agora. Serve so para a partida ao
    # vivo: quem fechou o navegador nao pode segurar a rodada nem aparecer na
    # sala de espera. O historico continua contando TODO mundo que jogou —
    # desconectar no fim nao apaga a participacao.
    #
    # Nasce False porque o jogador entra por HTTP e so vira "conectado" quando o
    # WebSocket abre, um instante depois.
    #
    # Limitacao: se o servidor reiniciar no meio de uma partida, as marcas ficam
    # desatualizadas ate cada jogador reconectar.
    connected = models.BooleanField(default=False)
    # Preenchida so no fim, quando o ranking fecha.
    final_position = models.PositiveIntegerField(null=True, blank=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-score', 'joined_at']
        constraints = [
            # Dois "Joao" na mesma sala tornariam o placar ilegivel. Em partidas
            # diferentes, o mesmo apelido pode se repetir a vontade.
            models.UniqueConstraint(
                fields=['session', 'nickname'],
                name='apelido_unico_por_partida',
            ),
        ]

    def __str__(self):
        return f'{self.nickname} ({self.score} pts)'


class Response(models.Model):
    """O que um participante respondeu numa pergunta."""

    participant = models.ForeignKey(
        Participant, on_delete=models.CASCADE, related_name='responses'
    )
    # Indice dentro de quiz_snapshot['questions'], NAO uma FK para Question.
    # Com FK, apagar uma pergunta levaria as respostas junto por cascade e o
    # historico da partida se desfaria. O preco e abrir mao da integridade
    # referencial do banco; o ganho e o historico nao depender de dados que
    # continuam sendo editados. Para registro historico, e a troca certa.
    question_index = models.PositiveIntegerField()
    # Indice dentro de options daquela pergunta. Nulo = nao respondeu a tempo.
    selected_index = models.PositiveIntegerField(null=True, blank=True)
    is_correct = models.BooleanField(default=False)
    response_time_ms = models.PositiveIntegerField(null=True, blank=True)
    points = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['question_index']
        constraints = [
            models.UniqueConstraint(
                fields=['participant', 'question_index'],
                name='uma_resposta_por_pergunta',
            ),
        ]

    def __str__(self):
        marcador = '✓' if self.is_correct else '✗'
        return f'{marcador} {self.participant.nickname} P{self.question_index}'
