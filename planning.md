# QuizLive — Roteiro e decisões

## Status
- [x] Passo 1 — Esqueleto + ambiente virtual (Django 5.2, config/, git, .gitignore)
- [x] Passo 2 — Usuário customizado (accounts.User, AUTH_USER_MODEL, 1ª migração, superuser)
- [x] Passo 3 — Configurações em camadas (base/dev/prod) + variáveis de ambiente
      - config/settings/{base,development,production}.py
      - Secrets via python-decouple (.env local, nunca versionado)
      - .env.example como documentação das variáveis necessárias
      - git identity configurada; repositório privado criado em github.com/antonywilms/quizlive
- [x] Passo 4 — PostgreSQL local
      - PostgreSQL 17 instalado localmente (porta 5432)
      - Banco quizlive + usuário quizlive_user criados
      - psycopg[binary] 3.x como driver Python
      - development.py lendo credenciais do .env (mesmo padrão do production.py)
      - Migrações aplicadas; superusuário admin criado
- [x] Passo 5 — Channels + Redis + ASGI (tempo real)
      - Memurai (Redis-compatível) instalado localmente na porta 6379
      - channels[daphne] + channels-redis instalados
      - ASGI_APPLICATION configurado; runserver agora usa Daphne
      - asgi.py roteia HTTP → Django e WebSocket → Channels
      - App games/ criado com EchoConsumer e routing WebSocket (/ws/echo/)
      - Teste de WebSocket no browser confirmou comunicação ponta a ponta
- [~] Passo 6 — Deploy no Railway com publicação automática (configurado, deploy adiado)
      - railway.toml: build (collectstatic) + start (migrate + daphne) configurados
      - production.py usa DATABASE_URL e REDIS_URL injetados pelo Railway
      - whitenoise para arquivos estáticos; dj-database-url para URL do banco
      - .python-version: 3.13 (Python 3.14 ainda não suportado pelo Railway)
      - Para ativar: criar projeto no Railway, adicionar PostgreSQL + Redis,
        setar DJANGO_SETTINGS_MODULE, SECRET_KEY e ALLOWED_HOSTS no painel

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

## Deixado para depois (de propósito)
Cobrança/assinaturas, organizações/times, papéis e permissões, landing de vendas.
Fácil de adicionar quando (e se) o projeto for comercial.