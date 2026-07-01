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
- Usuário customizado desde o dia 1: accounts.User + AUTH_USER_MODEL.
- Configuração em camadas (base/desenvolvimento/produção) + variáveis de
  ambiente. Nunca editar DEBUG na mão; segredos só em .env, nunca versionados.
- Django fixado em 5.2.* (LTS).

## Comandos
- Ativar ambiente: `source .venv/bin/activate`
  (Windows: `.venv\Scripts\Activate.ps1`)
- Rodar: `python manage.py runserver`
- Migrar: `python manage.py makemigrations` e `python manage.py migrate`

## Estado atual e próximos passos
Ver planning.md — o roteiro e o que já foi feito vivem lá, não aqui.