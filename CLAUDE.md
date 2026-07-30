# QuizLive — Contexto do projeto

## O que é
Plataforma de quiz ao vivo (estilo Kahoot) para treinamento de equipes de
vendas, foco inicial em corretores/construtoras. O host cria o quiz; os
participantes entram por PIN e jogam em tempo real.

## Objetivo e contexto
- Projeto principalmente de aprendizado e portfólio.
- Deve nascer com fundação profissional, pronta pra virar um SaaS no futuro sem
  refazer o essencial — mas SEM construir agora cobrança, organizações, papéis
  ou landing de vendas (isso é fácil de adicionar depois).
- Dev solo, ~20h/semana, aprendendo desenvolvimento web a fundo.

## Como o Claude deve trabalhar aqui
- Explicar o PORQUÊ de cada decisão e cada passo. O objetivo é eu aprender, não
  só receber código pronto. Prefiro entender antes de aplicar.
- Avançar em passos pequenos e verificáveis; esperar eu confirmar antes de seguir.
- Não introduzir complexidade prematura; preferir o caminho simples que não
  fecha portas.

## Stack
- Python + Django 5.2 LTS, servido por ASGI.
- Tempo real: Django Channels + Redis (push por WebSocket, nada de polling).
- Banco: PostgreSQL (produção e local).
- UI de gestão: templates Django + Tailwind + HTMX/Alpine.
- Jogo ao vivo: JS leve no front (abordagem híbrida).
- Deploy: Railway, publicação automática via git push.

## Arquitetura em uma olhada
- Permanente no Postgres: usuários, quizzes, perguntas, histórico das partidas.
- Estado ao vivo no Redis durante a partida (quem entrou, pergunta atual,
  placar). O banco só é tocado no início e no fim da partida.

## Estrutura
- config/ — settings, urls, asgi, wsgi (a "fiação"; ASGI por causa do Channels).
- accounts/ — modelo de usuário customizado (accounts.User).
- quizzes/ — modelos Quiz/Question/AnswerOption, views, URLs, templates de gestão.
- games/ — partidas, participantes, respostas + consumers WebSocket (em construção).
- templates/ — base.html (sidebar), base_login.html (centrado), registration/login.html.

## Convenções e decisões firmes
- Usuário customizado desde o dia 1: accounts.User (AbstractUser) + AUTH_USER_MODEL.
  Isso foi feito ANTES do primeiro migrate, e é por isso que não existe tabela
  auth_user no banco — só accounts_user. Trocar o modelo de usuário depois do
  primeiro migrate é uma das dores mais caras do Django; essa porta está fechada
  do jeito certo e não precisa ser revisitada.
  - A garantia mora em accounts/migrations/0001_initial.py (initial = True,
    depende de auth.0012, faz CreateModel(name='User')). NUNCA apagar esse
    arquivo: é ele que reconstrói a estrutura correta em qualquer máquina nova.
  - accounts deve ter só essa migration inicial criando o User. Migrations extras
    de "conserto" no accounts seriam sinal de que algo deu errado.
  - Ao referenciar o usuário em modelos novos (ex: games/), usar SEMPRE
    settings.AUTH_USER_MODEL, nunca `from accounts.models import User`. É o que
    quizzes.Quiz.created_by faz.
  - Como conferir que continua íntegro, num banco recém-migrado:
    `\dt` não deve listar auth_user; todas as FKs de usuário apontam para
    accounts_user (inclusive django_admin_log.user_id); e django_content_type
    tem exatamente um model='user', com app_label='accounts'.
  - Campos novos no usuário (empresa, cargo, telefone) são makemigrations comum,
    sem dor, porque accounts_user já é tabela própria.
- Configuração em camadas (base/desenvolvimento/produção) + variáveis de
  ambiente. Nunca editar DEBUG na mão; segredos só em .env, nunca versionados.
- Django fixado em 5.2.* (LTS).

## Comandos
- Ativar ambiente (Windows): `C:\venvs\quizlive\Scripts\Activate.ps1`
  O venv fica FORA do repo de propósito: o projeto vive numa pasta sincronizada com a nuvem, e
  sincronizar as ~20 mil arquivos de um venv deixa o pip lento e pode travar
  arquivos no meio da instalação.
- Python do projeto: 3.13 (igual ao `.python-version` / Railway).
- Subir o Postgres: `C:\pgsql\bin\pg_ctl -D C:\pgdata -l C:\pgdata\server.log start`
  Parar: `C:\pgsql\bin\pg_ctl -D C:\pgdata stop`
  NAO é serviço do Windows — não sobe sozinho no boot, precisa desse comando a
  cada sessão. Foi instalado pelos binários .zip do EDB sem o instalador (que registraria um serviço do Windows). Binários em C:\pgsql, dados em C:\pgdata.
- Rodar: `python manage.py runserver`
- Migrar: `python manage.py makemigrations` e `python manage.py migrate`

## Restrições desta máquina
- Nada de instalador nem de serviço do Windows neste ambiente. Preferir binários portáteis / instalação por usuário.
- Redis ainda não instalado (Memurai e WSL dependem de instalador). Enquanto
  os consumers não existirem, `CHANNEL_LAYERS` pode usar
  `channels.layers.InMemoryChannelLayer` em desenvolvimento. Produção segue Redis.
- PowerShell 5.1 escreve UTF-8 COM BOM por padrão, e BOM quebra arquivos de
  config lidos por outras ferramentas (já quebrou o pg_hba.conf; é a causa do
  requirements.txt ter virado UTF-16). Ao gerar arquivos, forçar UTF-8 sem BOM.

## Estado atual e próximos passos
Ver planning.md — o roteiro e o que já foi feito vivem lá, não aqui.