# QuizLive — Roteiro e decisões

## Status — Fundação (concluída)
- [x] Passo 1 — Esqueleto + ambiente virtual (Django 5.2, config/, git, .gitignore)
- [x] Passo 2 — Usuário customizado (accounts.User, AUTH_USER_MODEL, 1ª migração, superuser)
- [x] Passo 3 — Configurações em camadas (base/dev/prod) + variáveis de ambiente
      - config/settings/{base,development,production}.py
      - Secrets via python-decouple (.env local, nunca versionado)
      - .env.example como documentação das variáveis necessárias
      - git identity configurada; repositório privado criado em github.com/antonywilms/quizlive
- [x] Passo 4 — PostgreSQL local
      - PostgreSQL 18.4 rodando localmente (porta 5432) — ver "Máquina atual"
      - Banco quizlive + usuário quizlive_user criados
      - psycopg[binary] 3.x como driver Python
      - development.py lendo credenciais do .env (mesmo padrão do production.py)
      - Migrações aplicadas; superusuário criado
- [x] Passo 5 — Channels + Redis + ASGI (tempo real)
      - channels[daphne] + channels-redis instalados
      - ASGI_APPLICATION configurado; runserver agora usa Daphne
      - asgi.py roteia HTTP → Django e WebSocket → Channels
      - App games/ criado com EchoConsumer e routing WebSocket (/ws/echo/)
      - Teste de WebSocket no browser confirmou comunicação ponta a ponta
      - NOTA: o EchoConsumer não usa channel layer (não faz group_add), então
        funciona sem Redis. A dependência real de Redis começa no Passo 10.
- [~] Passo 6 — Deploy no Railway (configurado, deploy adiado até produto funcionar)
      - railway.toml: build (collectstatic) + start (migrate + daphne) configurados
      - production.py usa DATABASE_URL e REDIS_URL injetados pelo Railway
      - whitenoise para arquivos estáticos; dj-database-url para URL do banco
      - .python-version: 3.13 (Python 3.14 ainda não suportado pelo Railway)
      - Para ativar: criar projeto no Railway, adicionar PostgreSQL + Redis,
        setar DJANGO_SETTINGS_MODULE, SECRET_KEY e ALLOWED_HOSTS no painel

## Máquina atual (migração em 29/07/2026)

Troca de computador. Nada de dados foi migrado (não havia nada importante — sem
partidas nem usuários reais). O ambiente foi reconstruído do zero a partir do
repositório.

Regra deste ambiente: **nada que dependa de instalador ou de serviço do
Windows**. Isso descartou o instalador do PostgreSQL e o Memurai.

- Python 3.13 + venv em `C:\venvs\quizlive` (fora da pasta sincronizada, ver CLAUDE.md).
- PostgreSQL 18.4 pelos binários .zip do EDB, sem instalador: binários em
  `C:\pgsql`, cluster em `C:\pgdata`. Não é serviço — precisa `pg_ctl start`
  a cada sessão. Autenticação trocada de trust para scram-sha-256.
- Cluster criado com encoding UTF8, locale ICU pt-BR, timezone America/Sao_Paulo.
- Banco recriado com `migrate` (a estrutura vive nas migrations versionadas, então
  voltou idêntica — inclusive o accounts.User correto, sem tabela auth_user).
- `.env` recriado com SECRET_KEY nova; superusuário novo criado.
- **Redis/Memurai: NÃO instalado** (pendência, ver Passo 10).

## Status — Produto (a construir)

- [x] Passo 7 — App `quizzes`: modelos de autoria
      - Quiz: título, descrição, criado_por (FK User), criado_em, is_active
      - Question: enunciado, imagem (opcional), ordem, time_limit (inteiro livre em segundos)
      - AnswerOption: texto, is_correct
      - Admin com inlines (perguntas dentro do quiz, opções dentro da pergunta)
      - Pillow instalado para ImageField; MEDIA_URL/MEDIA_ROOT configurados
      - Migração aplicada

- [ ] Passo 8 — Interface de gestão de quizzes (UI do host)
      - [x] 8.1 — Template base + login/logout
            - templates/base.html: layout drawer com sidebar (DaisyUI, paleta Monday)
            - templates/base_login.html: layout centralizado para tela de login
            - templates/registration/login.html: formulário de login
            - config/settings/base.py: DIRS, LOGIN_URL, LOGIN/LOGOUT_REDIRECT_URL
            - config/urls.py: django.contrib.auth.urls + quizzes.urls (namespace)
            - quizzes/urls.py e views.py: QuizListView com LoginRequiredMixin
      - [x] 8.2 — Dashboard: lista de quizzes do host
            - Quiz.cover (ImageField opcional, upload_to='quizzes/covers/') +
              migração 0002_quiz_cover
            - QuizListView: annotate(num_questions=Count('questions')) para evitar
              N+1 na contagem; paginate_by = 12; order_by('-created_at') explícito
              (o annotate cria GROUP BY, e aí QuerySet.ordered devolve False mesmo
              com Meta.ordering — o paginador avisa se a ordem não é garantida)
            - quiz_list.html: grid responsivo de cards com capa (ou a inicial do
              título quando não há imagem), badge ativo/inativo, contagem de
              perguntas, data, estado vazio e paginação
            - Botão "Novo quiz" desabilitado até o 8.3
            - Verificado: 200 na listagem, 4 queries na request (sem N+1),
              paginação e 404 de página inexistente
      - [x] 8.3 — Criar/editar/excluir quiz
            - quizzes/forms.py: QuizForm (ModelForm) com title, description, cover,
              is_active. created_by fica FORA do form de propósito — quem cria é
              sempre o usuário logado, definido na view
            - QuizCreateView / QuizUpdateView / QuizDeleteView + rotas novo/,
              <pk>/editar/, <pk>/excluir/
            - OwnerQuizMixin: get_queryset filtra por created_by. É a defesa
              central — sem ela, trocar o id na URL editaria o quiz de outro host.
              Filtrar no queryset devolve 404 em vez de 403, e assim não confirma
              que aquele id existe
            - Página cheia (não modal) para o formulário: o 8.4 vai crescer dentro
              dela, o form ainda vai ganhar campos, e URL própria mantém o botão
              voltar do navegador funcionando
            - Modal só para confirmar exclusão, com <dialog> nativo (o navegador
              cuida de overlay, foco e Esc; único JS é o showModal()).
              quiz_confirm_delete.html existe como fallback para GET direto e para
              o caso de JavaScript desligado
            - base.html ganhou o bloco extra_body (scripts no fim do body)
            - Preview local da capa antes do envio, via URL.createObjectURL
            - Verificado: 32 checks de CRUD, validação, anônimo e isolamento entre
              hosts (intruso recebe 404 em GET/POST de editar e excluir), mais 11
              checks de upload — inclusive arquivo falso sendo rejeitado pelo Pillow
      - [x] 8.4a — Gerenciar perguntas e alternativas (páginas normais)
            - Página dedicada /quizzes/<pk>/perguntas/, não dentro da edição do
              quiz: cada página com um trabalho, sem dois "salvar" na mesma tela
            - QuestionForm + formset de alternativas via inlineformset_factory,
              flexível de 2 a 6 (permite verdadeiro/falso depois sem mudar modelo).
              extra=4 na criação, extra=1 na edição
            - BaseAnswerOptionFormSet.clean(): "pelo menos 2 alternativas" e
              "pelo menos 1 correta" são regras do CONJUNTO, impossíveis de
              validar num form isolado
            - QuestionFormsetMixin: valida form e formset ANTES de gravar, e
              grava dentro de transaction.atomic — pergunta e alternativas
              entram juntas ou nada entra
            - OwnerQuestionMixin: filtra por quiz__created_by, a mesma defesa do
              OwnerQuizMixin um nível abaixo
            - Ordem auto-sugerida (max+1) e editável no formulário
            - Verificado: 44 checks, incluindo o ciclo completo de edição do
              formset (alterar + adicionar + excluir alternativa numa só
              submissão, sem duplicar) e isolamento entre hosts
      - [x] 8.4b — Reordenar arrastando e linha de alternativa automática
            - AnswerOption ganhou `order` (migração 0003). Sem ele a ordem das
              alternativas era o que o banco devolvesse, sem garantia — e na
              partida ao vivo elas precisam aparecer sempre na mesma posição
            - SortableJS por CDN: arrastar perguntas na lista e alternativas
              dentro do formulário
            - Perguntas: grava na hora via fetch para QuestionReorderView, que
              só aceita ids do próprio quiz (id de fora é ignorado)
            - Alternativas: a ordem vai num campo oculto e é salva junto com o
              formulário, sem requisição extra
            - Número da posição virou selo só de leitura, que se renumera ao
              arrastar. "Posição" saiu do formulário de pergunta: com arrastar,
              digitar número seria uma segunda fonte de verdade e permitiria
              empate
            - Linha de alternativa vazia aparece sozinha ao digitar na última,
              clonada de formset.empty_form dentro de <template>
            - Verificado: 70 checks, incluindo reordenação, id de outro quiz
              ignorado, payload inválido (400) e a simulação de digitação
              criando a linha nova
      - [ ] 8.4c — HTMX na edição inline (adiado; a autoria já funciona)
            - Excluir pergunta sem recarregar: simples, é só um POST e o card sai.
            - Excluir alternativa: DECIDIDO fazer sumir da tela na hora e gravar
              ao salvar, NÃO apagar no servidor imediatamente. Apagar de verdade
              com o formset aberto deixaria INITIAL_FORMS desatualizado e o
              Django acusaria dados adulterados ao salvar; daria para acertar na
              mão, mas é estado duplicado entre tela e servidor à toa. Assim o
              retorno é imediato e ainda dá para desistir antes de salvar.
      - [ ] 8.4 — Gerenciar perguntas e alternativas inline

- [x] Passo 9 — Modelos de sessão de jogo (games/)
      - GameSession, Participant, Response + migração 0001 do games
      - `montar_snapshot(quiz)` congela o quiz em JSON no início da partida.
        É o que torna o histórico imutável: editar ou apagar o quiz depois não
        muda nem apaga o que já aconteceu
      - Response aponta por ÍNDICE no snapshot, não por FK para Question. Com FK,
        apagar uma pergunta levaria as respostas junto por cascade. Abre-se mão
        da integridade referencial em troca de histórico que não depende de dados
        ainda em edição — para registro histórico, é a troca certa
      - GameSession.quiz usa SET_NULL pelo mesmo motivo
      - PIN: índice único PARCIAL, só entre partidas em waiting/active. Único no
        histórico inteiro esgotaria as 1 milhão de combinações com o tempo;
        encerrada a partida, o PIN volta a ficar livre
      - gerar_pin usa secrets, não random: PIN previsível deixaria estranhos
        entrarem na partida
      - Constraints: apelido único por partida, uma resposta por pergunta
      - Admin com inlines para inspecionar partidas; snapshot é readonly
      - Verificado: 27 checks, incluindo o snapshot sobrevivendo à edição e à
        exclusão das perguntas e do quiz inteiro
      (descrição original do passo, mantida para referência)
      Modelos que registram o histórico das partidas:
      - GameSession: quiz (FK), host (FK), pin (único, 6 dígitos), status
        (waiting/active/finished), quiz_snapshot (JSONField — foto do quiz
        no início da partida), iniciada_em, encerrada_em
      - Participant: session (FK), apelido, pontuação, posição_final
      - Response: participant (FK), índice_pergunta, índice_resposta,
        is_correct, tempo_resposta_ms, pontos
      - Geração de PIN único (6 dígitos, verificar colisão no banco)
      - Migração

- [ ] Passo 10 — Sala de espera via WebSocket (substituir EchoConsumer)
      DECIDIDO em 02/08/2026: InMemoryChannelLayer em development.py,
      RedisChannelLayer em production.py. A opção (b), Redis portátil, foi
      testada e descartada: os binários do Redis 7.4 não rodam a partir do Git
      Bash nesta máquina.
      Ver CLAUDE.md para os sintomas, que enganam (parecem firewall e não são).
      Verificar com `python manage.py checar_canal`.

      - [x] 10a — Abrir partida e sala do host
            - AbrirPartidaView (POST, nunca GET: criar partida muda estado, e um
              link visitado duas vezes ou pré-carregado criaria sala fantasma)
            - Recusa quiz sem perguntas, com mensagem, e devolve para a tela de
              perguntas
            - Se já existe partida aberta do mesmo quiz, volta para ela em vez de
              criar outra — senão cada clique deixaria uma sala órfã ocupando PIN
            - SalaHostView: PIN grande, título, contagem e lista de jogadores.
              Botão "Iniciar jogo" desabilitado enquanto ninguém entrou
            - get_object usa filter().first(), não get(): o PIN só é único entre
              partidas ABERTAS, então get() estouraria MultipleObjectsReturned
              para um host com duas encerradas de mesmo PIN
            - Card do dashboard: "Jogar" virou a ação principal e "Editar" saiu
              (segue acessível pelo "Dados do quiz" na tela de perguntas)
            - Botão "Encerrar partida", com modal de confirmação. Uma sala em
              waiting não consome processamento (é só uma linha na tabela), mas
              ocupa um PIN, deixa jogadores entrarem numa sala sem dono e sujaria
              o histórico do Passo 12
            - GameSession.encerrar_abandonadas(): ao abrir uma partida nova,
              fecha as salas do mesmo host que passaram de 12h sem começar. Cobre
              o caso que a regra de "não duplicar" não pega — abrir a sala do
              quiz A, desistir, e ir abrir a do quiz B. Roda junto com uma ação
              do usuário, então não precisa de agendador; a limitação é que um
              host que nunca mais volta deixa a linha lá (resolver de vez pede
              tarefa agendada, fica pro deploy)
            - Verificado: 49 checks, incluindo GET recusado com 405, quiz vazio
              barrado, não duplicar sala aberta, isolamento entre hosts, PIN
              voltando a circular após encerrar, e a varredura não tocando em
              sala recente nem em partida que já começou
      - [x] 10b — Tela do jogador: entrar com PIN + apelido
            - Primeiras páginas PÚBLICAS do projeto: /jogar/ e /jogar/<pin>/.
              O jogador não tem conta; quem ele é fica na sessão do navegador
            - As rotas do games passaram a declarar o próprio prefixo (o app tem
              rotas em dois lugares: /partidas/ do host e /jogar/ do jogador)
            - Recusa PIN inexistente, partida já começada e partida encerrada
            - Apelido repetido checado com iexact (mais amigável que a constraint
              exata do banco); a constraint segue como defesa contra corrida
              entre dois envios simultâneos, e o IntegrityError vira mensagem
            - /jogar/?pin=123456 pré-preenche, útil para link ou QR code
            - A contagem de jogadores foi deliberadamente OMITIDA desta tela:
              seria calculada uma vez na renderização e congelaria. Quem entrasse
              cedo leria "1 jogador" para sempre. Volta no 10c, ao vivo
            - BUG ENCONTRADO E CORRIGIDO no caminho: base_login.html nunca tinha
              sido migrado para o Tailwind v4 — a tela de login estava com os
              botões sem fundo e inputs sem borda. Causa: o <head> estava
              duplicado nos dois bases. Extraído para templates/_head_css.html,
              o que impede a divergência de voltar
            - Verificado: 35 checks
      - [x] 10c — GameConsumer: lista de jogadores ao vivo, sem recarregar
            - GameConsumer substitui o EchoConsumer. Grupo por PIN (game_<pin>),
              então cada sala tem seu mural isolado
            - Rota ws/partida/<pin>/, com o PIN validado na própria regex
            - Consumer é async, então nada de ORM direto: cada consulta vai em
              database_sync_to_async, senão travaria o loop de eventos e
              congelaria as outras conexões da sala
            - O despacho do Channels é pelo campo `type`, trocando ponto por
              underscore: group_send com type='lobby.update' chama lobby_update
            - Transmite para o GRUPO no connect, não só para quem chegou — é
              assim que a tela do host descobre que entrou gente
            - close() antes de accept() quando o PIN não existe ou a partida foi
              encerrada: o navegador recebe a recusa em vez de ficar com socket
              inútil
            - A contagem voltou para a tela do jogador, agora ao vivo
            - Listas nascem renderizadas pelo servidor e passam a ser atualizadas
              pelo socket: sem isso a tela ficaria vazia até a primeira mensagem,
              e para sempre se o JavaScript falhasse
            - Reconexão com espera crescente nos dois lados; sem ela uma queda de
              rede deixaria a tela parada sem avisar
            - textContent e não innerHTML ao pintar apelido: o nome vem de quem
              entrou na sala e seria caminho de injeção
            - Encerrar a partida AVISA a sala: avisar_partida_encerrada() faz a
              ponte da view HTTP (síncrona) para o mural, via async_to_sync. O
              consumer entrega o aviso e fecha o socket. Sem isso, quem estava
              esperando ficava com a tela parada em "aguardando o início" para
              sempre, sem saber que o host desistiu
            - O JS do jogador só recarrega a página ao receber o aviso: a
              SalaJogadorView já sabe tratar partida encerrada, com a mensagem e
              o destino certos. Repetir isso no JavaScript seria uma segunda
              fonte de verdade
            - Verificado: 28 checks com WebsocketCommunicator, exercitando o
              consumer de verdade — push sem pedir, isolamento entre salas,
              conexão recusada por PIN inexistente e por partida encerrada, quem
              sai do grupo parando de receber, e o encerramento alcançando todos
              os jogadores e fechando os sockets

      Primeira parte do jogo ao vivo:
      - Host cria partida → GameSession gravada → PIN exibido na tela
      - Tela do jogador: campo PIN + apelido → entra na sala
      - GameConsumer substitui EchoConsumer:
        - grupo Redis por PIN (ex: game_XXXXXX)
        - host e jogadores na mesma sala
      - Ao entrar, host recebe push com lista atualizada de jogadores
      - Botão "Iniciar jogo" liberado quando há pelo menos 1 jogador

- [x] Passo 11 — Loop do jogo (WebSocket) — CONCLUÍDO
      A rodada fecha de três formas: todos responderam, o cronômetro zerou, ou o
      host clicou em "Mostrar resposta".

      Sobre o temporizador (11d): cada conexão agenda o SEU próprio, em vez de
      eleger um dono — o dono poderia desconectar e a sala travaria. O que impede
      revelação repetida não é coordenação, é IDEMPOTÊNCIA: o disparo só
      transmite se a rodada ainda estiver aberta, e quem chega depois encontra o
      trabalho feito e desiste. O temporizador é cancelado ao revelar, ao
      avançar, ao finalizar e ao desconectar; e rearmado quando alguém conecta no
      meio de uma pergunta aberta, o que cobre o host que recarrega a página.
      A folga de 0,5s antes de disparar evita a corrida com quem responde no
      último instante.

      Pódio: 1º com troféu, caixa dourada e texto grande; 2º e 3º com medalhas;
      demais com o número. Nas duas telas, e o jogador ainda vê a própria linha
      destacada.
      DECIDIDO em 03/08/2026: o estado da partida fica no POSTGRES, não no Redis.
      Ver CLAUDE.md para o raciocínio. Em resumo: com WebSocket a escrita é
      proporcional às respostas (~300 por partida), o Redis criaria uma segunda
      fonte de verdade que evapora num reinício, e esta máquina não roda Redis —
      seria construído às cegas. O Redis segue como channel layer.

      Sub-passos:
      - [x] 11a — Host inicia e a pergunta chega em todas as telas
            - GameSession ganhou current_question_index e question_started_at
              (migração 0002 do games). O segundo é o marco zero do cronômetro:
              a velocidade é medida no SERVIDOR, porque o relógio do celular do
              jogador não é confiável
            - payload_pergunta() monta o que viaja para os navegadores e OMITE o
              is_correct de cada alternativa. O snapshot tem essa informação, mas
              ela não pode sair: o payload chega no navegador do jogador e a
              resposta certa ficaria visível na aba de rede
            - O consumer passou a RECEBER mensagens. Só o host inicia, e a
              autorização vem de scope['user'] (preenchido pelo
              AuthMiddlewareStack a partir do cookie), guardado no connect. Sem
              essa checagem, um jogador iniciaria a partida mandando uma linha
              pelo socket — o botão não aparece na tela dele, mas o socket está
              aberto do mesmo jeito
            - Iniciar duas vezes ou com a sala vazia é ignorado
            - Quem conecta com a partida já rolando recebe a pergunta atual só
              para si, sem incomodar os outros — cobre recarregar a página
            - Espera e pergunta no mesmo documento, alternando qual está
              escondida: telas separadas obrigariam a reabrir o WebSocket
            - Cronômetro na tela é só visual; o que vale é o do servidor.
              O payload leva `tempo` (total da pergunta) e `restante`, calculado
              a partir de question_started_at. Mandar só o total dava um bug real
              encontrado em teste com dois navegadores: o host que voltava para
              o dashboard e reentrava via o cronômetro reiniciar do zero,
              enquanto o do jogador seguia certo. É a demonstração prática de
              por que o relógio pertence ao servidor
            - Verificado: 30 checks, incluindo jogador tentando iniciar sendo
              ignorado e a resposta certa não vazando no payload
      - [x] 11b — Jogador responde e o servidor valida
            - Identidade do jogador no socket vem de scope['session'], que o
              SessionMiddleware do Channels preenche a partir do cookie. É
              resolvida UMA vez, no connect: assim não dá para se declarar outro
              mandando um id pela mensagem. O host é identificado por
              scope['user']; jogador e host são coisas distintas aqui
            - GameSession.registrar_resposta() concentra a validação no servidor:
              partida ativa, jogador desta partida, dentro do tempo, alternativa
              existente. O navegador desabilita botão, mas o socket aceita
              qualquer coisa vinda do console
            - Responder duas vezes é barrado pela constraint
              (participant, question_index), não por checagem em Python — ela
              vale mesmo com dois envios simultâneos
            - A confirmação NÃO diz se acertou. Revelar na hora entregaria a
              resposta certa para quem ainda está pensando: bastaria um jogador
              responder e contar. O resultado sai para todos juntos no 11c
            - O host vê quantos responderam, nunca O QUE responderam — a tela
              dele costuma estar projetada para a sala
            - Quem recarrega depois de responder volta com a tela travada
              (ja_respondeu no payload), senão a interface ofereceria uma segunda
              chance que o servidor recusaria
            - A contagem é enviada só a quem conecta, e transmitida ao grupo
              apenas quando alguém responde: conectar não muda a contagem
            - Pontos ficam zerados; a pontuação é o 11c
            - Verificado: 33 checks, incluindo tempo esgotado, alternativa fora
              da faixa, host tentando responder e visitante sem apelido
      - [x] 11c — Pontuação por acerto e velocidade, resultado da rodada
            - calcular_pontos(): acerto vale de 1000 até a metade disso conforme
              a demora; erro vale 0 por mais rápido que seja, senão chutar rápido
              seria estratégia. Calculado ao responder, com F() somando o score
              no banco — duas respostas simultâneas não se sobrescrevem
            - GameSession.revealed_question_index (migração 0003) marca o fim da
              rodada. Depois de revelado, quem não respondeu perde a vez: senão
              veria a resposta certa na tela e responderia em seguida
            - Revela sozinho quando todos responderam; botão no host cobre o caso
              de alguém não responder. Revelação por tempo esgotado precisa de
              temporizador no servidor e fica para o 11d
            - O payload do grupo carrega só o que é igual para todos (qual era a
              certa, quantos escolheram cada uma, ranking). A parte pessoal é
              acrescentada por cada consumer na entrega, já sabendo de quem é a
              conexão — mandar o resultado de todos para todos vazaria dado
              alheio à toa
            - A distribuição por alternativa só aparece agora: durante a pergunta
              entregaria a tendência da sala
            - Quem conecta com a rodada já revelada recebe o resultado, não uma
              pergunta que parece aberta
            - Verificado: 40 checks, incluindo a curva da fórmula, a revelação
              não acontecendo com gente faltando, jogador tentando revelar sendo
              ignorado, e resposta após a revelação sendo recusada
      - [x] 11d — Avançar entre perguntas até o fim
            - avancar() muda índice, marco do cronômetro e marca de revelado
              JUNTOS: esquecer qualquer um faria a pergunta nova nascer errada,
              já fechada ou com o tempo da anterior correndo
            - Só avança com a rodada revelada — pular sem revelar deixaria o
              jogador sem saber se acertou a anterior
            - Na última, o mesmo botão vira "Ver resultado final" e finaliza. Um
              botão só, porque dois parecidos lado a lado convidam ao clique errado
            - finalizar() grava final_position em cada participante: a posição
              vira coluna, não algo recalculado depois, porque o histórico
              precisa registrar a classificação daquele dia
            - O ranking final lista TODOS os jogadores, não só os primeiros —
              quem ficou em nono também quer se encontrar. Com rolagem no celular
            - O apelido chega ao JavaScript por json_script: interpolar direto no
              meio do script seria injeção, já que o nome é digitado por quem entra
            - BUG CORRIGIDO: "Encerrar partida" tinha nascido DENTRO da tela-lobby,
              e como o JavaScript esconde o lobby ao iniciar o jogo, o botão sumia
              exatamente quando passava a ser necessário. Não havia como abandonar
              uma partida em andamento
            - Dashboard passou a mostrar partidas abertas, com PIN, contagem de
              jogadores, "Voltar à sala" e "Encerrar". Sem isso, uma partida ficava
              invisível depois que o host fechava a aba, e clicar "Jogar" o levava
              de volta a ela sem explicação
            - Verificado: 40 checks, incluindo o ciclo completo de 3 perguntas até
              o ranking final, e uma checagem no DOM real (headless) provando que
              o botão de encerrar sobrevive ao lobby ser escondido

      O coração do tempo real:
      - Estado da partida: pergunta atual, quem respondeu, placar, cronômetro
      - Host clica "Iniciar" → servidor empurra pergunta 1 para todos
      - Jogador responde → servidor valida, calcula pontos (acerto × velocidade),
        atualiza placar no Redis, registra que esse jogador já respondeu
      - Quando todos responderam (ou tempo esgotou) → servidor empurra
        resultado (resposta certa + placar parcial) para todos
      - Host clica "Próxima" → repete o loop
      - Última pergunta → servidor encerra a sessão (ver Passo 12)

- [x] Passo 12 — Fim de jogo e histórico
      Boa parte já vinha pronta: as respostas são gravadas ao vivo desde o 11b e
      o ranking final foi empurrado por WebSocket no 11d. Faltava a consulta.
      - /partidas/historico/ lista as partidas jogadas, com data, PIN, número de
        jogadores e o campeão. Exclui salas que nunca começaram (started_at
        nulo): são lixo de tentativa, não histórico
      - /partidas/<pk>/estatisticas/ mostra jogadores, perguntas, aproveitamento
        e duração no topo; depois o desempenho pergunta a pergunta, com a
        distribuição das escolhas em barras, e a classificação final
      - A cor do percentual sinaliza dificuldade (verde ≥70%, âmbar ≥40%,
        vermelho abaixo) — é o que interessa a quem treina equipe de vendas
      - Tudo sai do snapshot e das respostas gravadas. Nada consulta o Quiz
        atual, que pode ter mudado ou nem existir: testado apagando o quiz e
        confirmando que as estatísticas seguem calculáveis
      - As rotas /partidas/historico/ e /partidas/<pk>/estatisticas/ vêm ANTES
        das rotas com <str:pin>, senão o conversor str engoliria "historico"
      - Sidebar: "Histórico" virou link. "Estatísticas" saiu do menu — elas são
        de uma partida específica, alcançadas clicando nela no histórico
      - Apagar do histórico: botão na lista e na página de estatísticas, com
        modal de confirmação. Só POST, e só partidas ENCERRADAS — para uma em
        andamento a ação correta é encerrar, que é outra coisa. O cascade leva
        participantes e respostas; o quiz não é afetado, e o modal diz isso
      - Na lista, o botão fica FORA do <a> do item: botão dentro de link é HTML
        inválido e o clique ficaria ambíguo
      - Verificado: 39 + 25 checks, incluindo isolamento entre hosts, o
        histórico sobrevivendo à exclusão do quiz, e partida em andamento não
        sendo apagável
      Encerramento limpo da partida:
      - Ao encerrar: gravar GameSession/Participant/Response no Postgres
      - Limpar estado do Redis para aquele PIN
      - Tela de ranking final empurrada via WebSocket para todos
      - Página de histórico do host: lista de partidas passadas com ranking
      - Página de estatísticas por partida: acertos por pergunta, pontuação

- [x] Passo 13 — Polimento e UX (concluído)
      Fechar as pontas antes do deploy. Sub-passos:
      - [x] 13a — Desconexão do jogador (concluído)
            `Participant.connected`, escrito quando o socket abre e fecha.
            Quem sai some da sala de espera e para de contar em "X de Y
            responderam"; se era o último que faltava responder, a rodada fecha
            na hora em vez de esperar o cronômetro.
            `todos_responderam()` passou a perguntar POR PARTICIPANTE e não a
            comparar dois números: com desconexão a comparação dá falso
            positivo (A e B respondem, A sai — sobram 2 respostas e 2 presentes,
            e a conta antiga fecharia a rodada com C ainda escolhendo).
            Histórico e estatísticas continuam contando todo mundo que jogou;
            `connected` só vale para a partida ao vivo.
            Limitação aceita: reinício do servidor no meio da partida deixa as
            marcas desatualizadas até cada jogador reconectar.
      - [x] 13b — Páginas de erro (404/500) e mensagens amigáveis (concluído)
            400, 403, 403_csrf, 404 e 500, todas herdando de `erro.html`.
            O Django as encontra pelo nome quando DEBUG=False; não precisou de
            handler no urls.py.
            A decisão que manda no desenho: a view de erro 500 do Django chama
            `template.render()` SEM argumento — sem request, sem user, sem
            processadores de contexto. Por isso `erro.html` estende
            base_login.html e não base.html: com a sidebar, a página de erro
            quebraria justamente quando algo já quebrou (o `{% csrf_token %}`
            do botão de sair sairia vazio e `user.is_staff` seria testado num
            usuário inexistente).
            Regra para mexer nelas: nada de `{% csrf_token %}`, nada que dependa
            de `request`, e `user` só dentro de `{% if %}`.
            As mensagens do lado do jogador (PIN errado, apelido repetido,
            partida encerrada) já eram amigáveis desde os passos 10 e 11.
      - [x] 13c — Auditoria de responsividade + collectstatic (concluído)
            collectstatic roda limpo com as settings de PRODUÇÃO (127 arquivos,
            381 pós-processados) e `staticfiles/` entrou no .gitignore.
            `check --deploy` limpo, fora dois avisos que são escolha declarada.
            requirements.txt reconvertido de UTF-16 para UTF-8 sem BOM; confere
            exatamente com o `pip freeze`.

            Três bugs que só apareceriam no deploy, achados testando de verdade:
            1. `STORAGES` substituía o dicionário inteiro e apagava o `default`.
               Qualquer upload (Quiz.cover, Question.image) estouraria.
            2. `SECURE_SSL_REDIRECT` sem `SECURE_PROXY_SSL_HEADER` = laço
               infinito atrás do proxy do Railway. Demonstrado com teste, não
               suposto.
            3. HSTS ausente. Posto em 3600s, para subir depois do deploy.

            Responsividade medida em 12 telas com scrollWidth vs clientWidth.
            Quatro problemas reais, todos corrigidos e remedidos:
            - estatísticas: +121px a 360. Item de grid com `min-width: auto` se
              recusando a encolher. `min-w-0` nos dois filhos.
            - lista de perguntas: o +3px escondia o pior — texto colapsado em
              uma palavra por linha, porque os botões dividiam a linha.
              `flex-wrap` + `basis-40` + `ml-auto`.
            - landing: +46px. A barra de topo cortava justamente o "Criar
              conta". "Tenho um PIN" escondido no celular (o herói já tem a
              mesma ação) e convertido de `btn-ghost` para link, seguindo a
              convenção de botões.
            - sala do host: PIN gigante estourando — e só com certos dígitos,
              porque a Inter usa algarismos proporcionais. `tabular-nums` +
              tamanho menor no celular. Reverificado com o PIN 888888 fixo.

            O que NÃO foi feito: o Tailwind continua sendo build de navegador
            (CDN). Trocar por build de verdade é decisão maior, para depois.

- [ ] Passo 13d — Testes automatizados (pedido em 18/11/2026, antes do Passo 14)
      Até aqui cada passo foi conferido à mão, e nada disso ficava guardado. Os
      testes guardam essas conferências e rodam a cada push. Ferramentas: o
      executor de testes do próprio Django e o `WebsocketCommunicator` do
      Channels, que já vêm instalados; nenhuma dependência nova no app.
      Rodar: `python manage.py test` (precisa do Postgres no ar; o usuário do
      banco precisa de CREATEDB para criar o banco de testes).
      - [x] 1 — Pontuação e regras da partida (`games/tests/`, 59 testes)
            Um arquivo por assunto: `test_pontuacao.py`, `test_regras.py` e
            `test_autoridade.py`; os dados de teste saem de funções pequenas em
            `fabricas.py`, sem fixtures JSON.
            O relógio é controlado: `aos(segundos)` troca o `timezone.now` por
            um instante fixo, então "responder aos 15 s" é exato e nenhum teste
            dorme. O PIN segue a mesma ideia: o teste fixa o sorteio e força a
            colisão em vez de contar com a sorte.
            A autoridade do servidor tem três travas: a lista fechada de chaves
            do payload da pergunta, uma varredura do JSON como ele sai na rede,
            e duas partidas que só diferem em qual alternativa é a certa e
            precisam gerar payloads idênticos.
            A resposta duplicada é testada com `TransactionTestCase`: a defesa é
            a constraint do banco, e dentro da transação do `TestCase` o
            `IntegrityError` deixaria a transação inutilizável (ver item 5).
            Achados, sem correção neste sub-passo (os testes não mudam o
            comportamento do app):
            - pergunta com `time_limit=0` nunca aceita resposta: a pontuação
              trata 0 como "sem limite", mas `segundos_restantes` devolve 0 e
              `registrar_resposta` recusa como tempo esgotado. O mínimo de 5 s
              só existe no HTML do formulário;
            - a checagem de resposta duplicada não tem savepoint: dentro de um
              `transaction.atomic()` o `IntegrityError` capturado quebra a
              transação. Hoje funciona porque o consumer roda em autocommit;
            - docstrings desatualizadas: `registrar_resposta` ainda diz que grava
              0 ponto, e a de `fim_partida` vem depois de uma linha de código.
      - [x] 2 — WebSocket (`games/tests/test_consumer.py`, 39 testes; 98 no total)
            Mensagens reais pela aplicação ASGI (`config.asgi.application`): o
            cookie de sessão e a rota do PIN funcionam como em produção. O host
            entra com uma sessão de `force_login`; o jogador, com a mesma sessão
            que a `EntrarView` grava. Cobre conexão e recusa, quem pode comandar,
            sala de espera, a pergunta como chega no socket (sem a certa, e
            idêntica entre partidas que só diferem na certa), resposta pontuada no
            servidor, revelação, cronômetro, avanço até o fim, desconexão e
            reconexão.
            `TransactionTestCase`: o consumer usa o banco por
            `database_sync_to_async`, que fecha conexões fora do autocommit; com
            `TestCase` a primeira consulta falha. O cronômetro é falso: o teste
            troca o `asyncio.sleep` do consumer e decide quando o tempo acaba, então
            nenhum teste espera 30 s. Leva uns 20 s, quase tudo no esvaziamento das
            tabelas entre os testes.
            Achados (para o item 5):
            - quando o tempo acaba, o resultado pode se perder em produção:
              `_revelar` chama `_cancelar_timer`, que cancela a própria tarefa que
              está revelando; com o Redis, o `group_send` cede a vez antes de
              entregar e é interrompido. A rodada fica marcada como revelada no
              banco, ninguém recebe o resultado e as respostas são recusadas. Em
              desenvolvimento não aparece, porque a camada em memória entrega antes
              de ceder a vez. Corrigido primeiro, a pedido do Antony (item 5a);
            - depois que alguém reconecta no meio da pergunta, o host continua com
              o total antigo ("1 de 1" em vez de "1 de 2") até a próxima resposta.
            Visitante com o PIN e sem apelido assiste sem jogar: intencional pelos
            comentários "Host ou visitante" do consumer.
      - [ ] 3 — Telas e permissões: login obrigatório; um host não abre o quiz
            de outro
      - [ ] 4 — CI no GitHub Actions, com um serviço de Postgres
      - [ ] 5 — Corrigir os achados dos itens 1 e 2, cada um com o seu teste
            - [x] 5a — Cronômetro (feito antes dos itens 3 e 4, a pedido do Antony):
                  `_cancelar_timer` não cancela mais a tarefa que está rodando
                  (`asyncio.current_task()`), então o temporizador que revela não
                  interrompe o próprio envio do resultado. O teste de regressão faz
                  o `group_send` esperar uma volta do loop antes de entregar, como o
                  Redis; sem a correção, nenhuma tela recebe o resultado.
            - [ ] 5b — Os demais: pergunta com tempo 0, savepoint na resposta
                  duplicada, total desatualizado depois de reconexão, docstrings

- [ ] Passo 14 — Login social e confirmação de e-mail
      Pedido em 11/08/2026. Entra ANTES do deploy, que fica por último.

      Ferramenta provável: **django-allauth**. Ela resolve as duas coisas de uma
      vez (provedores sociais e verificação de e-mail) e é a biblioteca padrão do
      ecossistema — o projeto antigo já a usava.

      ATENÇÃO, e é o ponto a decidir antes de começar: o allauth traz as PRÓPRIAS
      telas de login, cadastro, logout e recuperação de senha. Adotá-lo significa
      **substituir o cadastro construído em 11/08**, não somar a ele. O que foi
      aprendido e as decisões de modelo continuam valendo (e-mail único, nome
      obrigatório), mas o CadastroForm/CadastroView provavelmente saem. Vale
      saber disso antes de investir mais naquelas telas.

      Decisões pendentes:
      - Quais provedores? Google é o óbvio para equipe corporativa; GitHub faria
        sentido se o objetivo for portfólio.
      - Serviço de e-mail. Em desenvolvimento dá para usar o backend de console
        do Django, que imprime a mensagem no terminal e não custa nada. Em
        produção precisa de um serviço de verdade; opções com camada gratuita:
        Brevo (~300/dia), Resend (~100/dia) ou o SMTP do próprio Gmail com senha
        de aplicativo (~500/dia).
      - RISCO CONHECIDO, o mesmo do Redis: a configuração de e-mail de produção
        não será exercitada aqui, então um erro nela só apareceria no deploy.
      - OAuth exige registrar o aplicativo no provedor e configurar a URL de
        retorno. Funciona com localhost em desenvolvimento, mas a URL de
        produção só existirá depois do deploy — parte da configuração fica
        pendente até lá.

- [ ] Passo 15 — Deploy no Railway
      Ativar a configuração já preparada no Passo 6:
      - Criar projeto Railway, adicionar PostgreSQL + Redis
      - Configurar variáveis de ambiente no painel
      - Primeiro push → verificar que funciona end-to-end em produção

## Design e UI

### Referência visual
Monday.com — interface limpa e profissional, fundo claro, tipografia forte,
cor primária roxa/violeta, cards com sombra suave, muito espaço em branco.

### Stack de UI
- **Tailwind CSS v4** via build de navegador (`@tailwindcss/browser@4`), sem
  build step por enquanto. Estivemos no v3 (Play CDN) até 02/08/2026; ele emite
  CSS sem cascade layer e por isso o preflight dele sobrescrevia os componentes
  do DaisyUI 5, que vivem em `@layer daisyui`. Ver CLAUDE.md.
- **DaisyUI 5** por cima do Tailwind — tema customizado com a paleta Monday
- **JS puro** para a tela do jogo ao vivo (WebSocket, cronômetro) e para as
  interações da gestão (fetch, `<dialog>` nativo); **SortableJS** para arrastar
- **HTMX** e **Alpine.js** estavam previstos e ainda não entraram: o passo 8.4c
  (HTMX na edição inline) foi adiado

### Paleta de cores (tema DaisyUI customizado)
- Primary: #6C5FC7 (roxo Monday)
- Primary-focus: #5B4DB5
- Base-100: #FFFFFF (fundo)
- Base-200: #F5F6F8 (fundo de cards/sidebar)
- Base-300: #E6E9EF (bordas)
- Neutral: #323338 (texto principal)
- Accent: #00C875 (verde — acerto/sucesso)
- Error: #E2445C (vermelho — erro/errado)

### Tipografia
- **Inter** (Google Fonts) — mesma fonte do Monday.com
- Headings em font-bold, texto em font-medium

### Duas "faces" da UI
1. **Gestão (host logado)**: Monday-style puro — sidebar, cards, tabelas,
   formulários em página própria. Parece um SaaS profissional.
2. **Jogo ao vivo (host projetando + jogadores no celular)**: mesma paleta,
   mas elementos maiores, contraste elevado, animações de entrada para as
   opções de resposta. Legível em projetor e em tela pequena.

### Ícones
- **Heroicons** (via CDN) — mesmos ícones usados pelo Tailwind UI, estilo
  outline, combinam com a estética Monday.

---

## Modelo de dados (planejado)
Três naturezas:
1. Autoria (permanente): User, Quiz, Question, AnswerOption.
2. Histórico (gravado no fim da partida): GameSession (guarda um JSON do quiz
   "congelado" no início — substitui as tabelas de snapshot do projeto antigo),
   Participant, Response.
3. Estado ao vivo (Redis, não é tabela): conectados, pergunta atual, quem já
   respondeu, placar corrente, cronômetro.

## Fluxo do jogo ao vivo
1. Host abre o quiz → cria GameSession → recebe um PIN → entra na "sala" do PIN.
2. Participantes entram com PIN + apelido → WebSocket na mesma sala → lobby do
   host atualiza na hora (sem polling).
3. Host inicia → servidor empurra a pergunta 1 pra todos e dispara o cronômetro.
4. Cada um responde pelo socket → servidor pontua (acerto mais rápido vale mais)
   → atualiza placar no Redis.
5. Tempo acaba → servidor empurra resposta certa + placar pra todos.
6. Host avança → repete.
7. Última pergunta → grava GameSession/Participant/Response no Postgres → empurra
   ranking final.

## Vindas do projeto antigo (a avaliar)

Levantadas a partir do README do quiz anterior (feito à mão, sem Django genérico
nem WebSocket). São features que o produto já teve, então já se provaram úteis —
mas não estão encaixadas como passos porque ainda não foram decididas.

- **Tags + busca por tag** nos quizzes. O antigo usava django-taggit e tinha busca
  no dashboard e no histórico.
- **Quiz privado/público.** Diferente do `is_active` que já existe.
- **Tipo de pergunta explícito** (múltipla escolha vs. verdadeiro/falso). O
  AnswerOption atual já expressa os dois, mas sem um campo de tipo a UI de autoria
  não sabe qual formulário mostrar.
- **Exportar resultados da partida em Excel.** Para treinamento de equipe de vendas
  isso provavelmente é requisito de negócio (o gestor quer a planilha), não extra.
- **Captura de contato do participante** (e-mail/telefone ao entrar no jogo). No
  antigo era `TemporaryUser.email` e `phone_number`. Decisão de produto: num
  contexto de corretores, é geração de lead.
- **Comando `cleanup_media`** para apagar imagens órfãs. Já relevante: `Question.image`
  e `Quiz.cover` acumulam arquivos que nada mais referencia.
- **Página de perfil** e exclusão de conta.

Descartado de propósito (era do antigo e não deve voltar):
- Endpoint de backup que zipava o `db.sqlite3` e servia por HTTP ao superusuário —
  entregava o banco inteiro por URL, e não faz sentido com Postgres gerenciado.
- Atualizar produção copiando arquivos na mão. O `git push` → Railway substitui.

## Landing e cadastro — CONCLUÍDO em 07/08/2026
A landing saiu de "deixado para depois": a raiz `/` devolvia 404, que era a
primeira coisa que qualquer visitante encontrava.
- `/` com apresentação, "como funciona", recursos, aplicações e chamada final.
  Não estende base.html: aquele traz a sidebar, que só faz sentido para quem já
  está dentro do produto. O conteúdo em laço vem da view, não escrito no
  template, senão mudar o desenho exigiria mexer em cada bloco copiado.
- O mock da tela do jogo é HTML de verdade, não imagem: mostra o produto, não
  envelhece quando a interface muda e não pesa no carregamento. O placar ficou
  DENTRO do card — a primeira versão flutuava por cima e cobria uma alternativa
  em telas médias.
- Quem está logado vê a landing normalmente, com o botão virando "Ir para meus
  quizzes" e sem oferta de criar conta.
- CADASTRO em `/criar-conta/`, herdando de UserCreationForm: confere as duas
  senhas, roda os validadores do settings e grava o hash. E-mail obrigatório e
  único (o AbstractUser não põe unique nele, e sem isso a recuperação de senha
  ficaria ambígua). Entra logado direto — pedir para entrar depois seria repetir
  a senha recém-digitada. Quem já está logado é redirecionado.
- Verificado: 36 checks, incluindo senha fraca, senhas diferentes, usuário e
  e-mail repetidos, e a senha nunca sendo gravada em texto.

## Deixado para depois (de propósito)
Cobrança/assinaturas, organizações/times, papéis e permissões.
Fácil de adicionar quando (e se) o projeto for comercial.