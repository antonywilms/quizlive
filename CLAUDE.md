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
- UI de gestão: templates Django + Tailwind v4 + DaisyUI 5, com JS puro e
  SortableJS nas interações. HTMX e Alpine estavam previstos e ainda não
  entraram (ver passo 8.4c no planning.md).
- Jogo ao vivo: JS puro no front, falando com o servidor por WebSocket.
- Deploy: Railway, publicação automática via git push.

## Arquitetura em uma olhada
- Permanente no Postgres: usuários, quizzes, perguntas, histórico das partidas.
- O estado da partida em andamento também vive no Postgres — pergunta atual,
  quando ela começou, respostas e placar. Isto MUDOU em 03/08/2026; o plano
  original era Redis, e a mudança tem razão de ser:
  - A ideia de "Redis para o estado ao vivo" nasceu contra o projeto antigo, que
    consultava o banco uma vez por segundo POR JOGADOR. Com WebSocket a escrita
    passa a ser proporcional às respostas reais: 30 jogadores × 10 perguntas =
    300 gravações numa partida inteira. É menos do que o dashboard faz ao abrir.
  - Manter no Redis criaria uma segunda fonte de verdade para sincronizar no
    fim, e o estado evaporaria se o processo reiniciasse no meio da partida.
  - Fecha a diferença entre desenvolvimento e produção: esta máquina não roda
    Redis, então o estado no Redis seria construído e testado às cegas.
  Se um dia a escrita virar gargalo de verdade (medido, não suposto), dá para
  mover o placar corrente para o Redis sem mexer no resto.
- Redis segue indispensável como CHANNEL LAYER, entregando mensagem entre
  conexões WebSocket. Isso não mudou — só o armazenamento do estado mudou.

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
- Comentário em template: a forma curta com cerquilha só funciona em UMA linha.
  O tokenizer do Django usa `({%.*?%}|{{.*?}}|{#.*?#})` sem DOTALL, então em
  várias linhas ela não é reconhecida e VAZA como texto na página. Para
  multi-linha, usar sempre `{% comment %}` / `{% endcomment %}`.
  Isso já causou um bug real: um comentário multi-linha continha a palavra
  `<dialog>`, o navegador leu como tag de verdade, e os modais de exclusão
  ficaram aninhados num dialog fantasma sem `open` (display:none) — o modal não
  aparecia e a página ficava inerte, parecendo travada.
  Toda verificação de template deve checar que `{#`, `{%` e `{{` NÃO aparecem no
  HTML renderizado, não só que o conteúdo esperado aparece.
- CSS: Tailwind v4 (build de navegador, `@tailwindcss/browser@4`) + DaisyUI 5.
  A ordem no base.html importa: o `daisyui.css` vem antes do script do Tailwind,
  para as layers dele serem declaradas primeiro. Config do v4 é por CSS
  (`<style type="text/tailwindcss">` com `@theme`), não pelo objeto
  `tailwind.config`, que era do v3 e é ignorado.
  Estivemos no v3 e ele causou um bug que vale conhecer, porque explica o
  desenho atual: o DaisyUI 5 embrulha tudo em `@layer daisyui` e o v3 emitia CSS
  SEM layer — e pela spec de cascade layers, CSS sem layer sempre vence CSS em
  layer, independente de especificidade. O preflight do Tailwind define
  `border-width: 0` no `*` e `background-color: transparent` em `button`, e
  portanto apagava a borda e o fundo de TODO componente do DaisyUI
  (`btn-outline` sem contorno, toggle invisível — a forma dele vem só de
  `border: var(--border) solid currentColor`). No v3 a saída era desligar o
  preflight; no v4 tudo sai em layer, a ordem se resolve e o preflight fica
  ligado. Se algum dia voltar a aparecer componente do DaisyUI sem borda ou sem
  fundo, é aqui que se olha.
  O que o v4 NÃO resolve: variantes responsivas de classes do DaisyUI
  (`lg:drawer-open`) continuam não existindo, porque o build de navegador não
  suporta `@plugin` e o DaisyUI entra como CSS estático — o Tailwind não sabe
  que a classe existe e não gera a variante. `lg:drawer-open` está declarada à
  mão no base.html; qualquer outra variante responsiva de classe DaisyUI também
  precisará ser escrita à mão.
  Cuidado ao diagnosticar cor: o tema light do DaisyUI é declarado em `:root`, e
  como `<html>` É o `:root`, todos os tokens existem mesmo com
  `data-theme="quizlive"`. Por isso o bloco em base.html declara SÓ o que é da
  paleta Monday, não os 29 tokens. Os pares `-content` de secondary e accent são
  obrigatórios ali: foram remapeados para verde e vermelho, e o padrão do
  DaisyUI é rosa/teal — sem eles o badge "Ativo" sai com texto rosa sobre verde.
- Verificação de UI: existe Edge nesta máquina, então dá para renderizar a página
  com o test Client, salvar o HTML e tirar screenshot headless
  (`msedge --headless --disable-gpu --no-sandbox --screenshot=x.png
  --window-size=L,A --virtual-time-budget=9000 file:///...`). Usar isso para
  conferir CSS de verdade em vez de raciocinar no abstrato. Atenção: o headless
  renderiza numa largura um pouco maior que a pedida e corta a imagem, então
  "conteúdo cortado" no screenshot não é overflow — medir com
  `scrollWidth` vs `clientWidth` antes de afirmar.
  - LIMITE IMPORTANTE: `--window-size` não desce abaixo de ~481px nesta máquina,
    nem com `--headless=new`. É um mínimo de janela do Windows. Ou seja, NÃO dá
    para testar largura de celular (360–414px) direto.
    Contorno que funciona: uma página-moldura com
    `<iframe src="pagina.html" width="360">` numa janela grande, mais
    `--allow-file-access-from-files` para o script de fora conseguir ler o
    `contentDocument`. Aí dá para medir e tirar screenshot na largura real.
  - O sondador por JS precisa ser leve. Percorrer todos os elementos chamando
    `getBoundingClientRect()` estoura o `--virtual-time-budget` e o `--dump-dom`
    devolve a página com o valor ainda por preencher. Se a saída vier
    "pendente", é isso — não é erro de seletor.
  - Dado que dependa de sorteio (PIN) tem que ser FIXADO no pior caso ao medir.
    A Inter usa algarismos de largura proporcional: um PIN 111111 cabe e um
    888888 estoura. Sem fixar, o teste passa ou falha por sorte, e o defeito
    aparece só em algumas partidas.
- Layout: item de CSS Grid nasce com `min-width: auto` e se RECUSA a encolher
  abaixo da largura mínima do conteúdo. É a causa mais comum de rolagem lateral
  aqui, e `truncate` no filho não resolve — ele corta o texto dentro da caixa,
  mas quem decide a largura da caixa é o grid. A correção é `min-w-0` no ITEM do
  grid. Já aconteceu na tela de estatísticas.
  Em flex com botões ao lado de texto, o remédio é `flex-wrap` + uma largura
  base declarada no texto (`basis-40`) + `ml-auto` nos botões: assim os botões
  descem no celular e voltam para a linha no desktop, sem precisar de variante
  responsiva escrita à mão (que o build de navegador do DaisyUI não geraria).
- Formset com linhas dinâmicas (alternativas): o índice do formset é POSICIONAL
  — `options-0-text`, `options-1-text`. Esse número é o que diz ao Django a qual
  formulário o dado pertence. Depois de arrastar ou inserir uma linha, TODOS os
  `name`/`id` precisam ser reescritos pela posição no DOM, senão o servidor lê
  os dados nas posições antigas e a edição corrompe em silêncio. É o que a
  função `reindexar()` do question_form.html faz.
  Três armadilhas já encontradas ali:
  1. O molde da linha nova vive num `<template>`, não numa div escondida: o
     navegador não envia campos dentro de `<template>`. Numa div, o `__prefix__`
     do `formset.empty_form` seria submetido e quebraria a validação.
  2. O rádio de "correta" é a exceção da reindexação: ele é um controle único
     compartilhado por todas as linhas (`name="correta"`), e o que identifica a
     escolha é o `value`. Renomeá-lo viraria um rádio por linha e voltaria a
     permitir várias corretas.
  3. NÃO escrever `order` na linha vazia do fim. Mexer nela faz o `has_changed()`
     do Django virar verdadeiro, o formulário deixa de ser "extra não tocado" e
     passa a exigir o texto — a linha automática quebraria a validação.
- Sair da conta é FORM com POST, nunca link. O `LogoutView` do Django 5 não
  aceita mais GET: sair muda o estado do servidor, e como link bastaria um
  pré-carregamento do navegador — ou uma `<img>` apontando para a URL numa
  página qualquer — para deslogar a pessoa sem clique nenhum. Com `<a>` o
  resultado é `405 Method Not Allowed`. A mesma regra vale para qualquer ação
  que muda estado: criar partida, encerrar, apagar.
- Botão com rótulo de texto nunca usa `btn-ghost` — vira texto solto e não parece
  clicável. Ghost só para botão de ícone dentro de barra (hambúrguer, sair).
  Ação primária: `btn-primary`. Secundária: `btn-outline`. Destrutiva:
  `btn-error` (cheio) ou `btn-outline btn-error`.

## Comandos

O terminal usado é o **Git Bash**, não o PowerShell. Isso muda a sintaxe de todo
comando com caminho: `/c/pgsql/bin/...`, com barra normal. No bash a `\` é
caractere de escape, então `C:\pgsql\bin\pg_ctl` vira `C:pgslbinpg_ctl` e dá
"command not found". Cmdlets do PowerShell (`Start-Process`, `Get-ChildItem`)
também não existem lá; para segundo plano é `&` no fim da linha. Ao sugerir
comando para o usuário, escrever na forma do Git Bash.
Comandos que escondem digitação (`createsuperuser`, `changepassword`) travam no
MinTTY; prefixar com `winpty`.

- Ativar ambiente: `source /c/venvs/quizlive/Scripts/activate`
  (sem `.ps1` — aquele é o ativador do PowerShell)
- Equivalente no PowerShell: `C:\venvs\quizlive\Scripts\Activate.ps1`
  O venv fica FORA do repo de propósito: o projeto vive numa pasta sincronizada
  com a nuvem, e sincronizar os ~20 mil arquivos de um venv deixa o pip lento e
  pode travar arquivos no meio da instalação.
- Python do projeto: 3.13 (igual ao `.python-version` / Railway).
- Subir o Postgres: `/c/pgsql/bin/pg_ctl -D /c/pgdata -l /c/pgdata/server.log start`
  Parar: `/c/pgsql/bin/pg_ctl -D /c/pgdata stop`
  NAO é serviço do Windows — não sobe sozinho no boot, precisa desse comando a
  cada sessão. Foi instalado pelos binários .zip do EDB, sem o instalador (que
  registraria um serviço do Windows). Binários em C:\pgsql, dados em C:\pgdata.
- Atalho para tudo: `bash dev.sh` — sobe o Postgres se preciso, ativa o venv,
  confere o channel layer e roda o servidor. Criado porque esquecer de subir o
  Postgres dá um `connection timeout expired` no runserver que parece erro de
  código e não é.
- Rodar (manualmente): `python manage.py runserver`
- Migrar: `python manage.py makemigrations` e `python manage.py migrate`

## Restrições desta máquina
- Nada de instalador nem de serviço do Windows neste ambiente. Preferir binários
  portáteis / instalação por usuário.
- Redis local está DESCARTADO nesta máquina. Memurai e WSL dependem de
  instalador, e os binários portáteis do Redis 7.4 (build msys2) não rodam a
  partir do Git Bash aqui: o sintoma é
  `child_info::sync: wait failed, pid 0, Win32 error 6`.
  A pista de que não é firewall: o `redis-cli` falha do mesmo jeito, e ele não
  abre porta nenhuma.
  Então `development.py` usa `channels.layers.InMemoryChannelLayer` e
  `production.py` mantém `RedisChannelLayer` com o REDIS_URL do Railway.
  `base.py` NÃO declara CHANNEL_LAYERS de propósito: sem padrão, esquecer de
  configurar dá erro explícito em vez de cair na camada em memória, que quebra
  em produção (vários processos, cada um com seu próprio mural).
  Conferir a qualquer momento: `python manage.py checar_canal`.
  Risco a lembrar: como o Redis não está no caminho em desenvolvimento, um erro
  de configuração dele só apareceria no primeiro deploy.
- PowerShell 5.1 escreve UTF-8 COM BOM por padrão, e BOM quebra arquivos de
  config lidos por outras ferramentas (já quebrou o pg_hba.conf, e foi o que fez
  o requirements.txt virar UTF-16 — reconvertido para UTF-8 sem BOM no passo
  13c). Ao gerar arquivos, forçar UTF-8 sem BOM.

## Produção: armadilhas que só apareceriam no deploy
Encontradas e corrigidas no passo 13c, testando com as settings de produção.
Todas tinham a mesma forma: o arquivo `production.py` não é carregado em
desenvolvimento, então erro nele fica invisível até o primeiro deploy.
- `STORAGES` SUBSTITUI o dicionário inteiro, não mescla com o padrão do Django.
  Declarar só `staticfiles` apagava o `default`, e sem ele qualquer coisa que
  toque em arquivo enviado (`Quiz.cover`, `Question.image`) estoura com
  `InvalidStorageError`. Os dois precisam estar escritos ali.
- `SECURE_SSL_REDIRECT` sem `SECURE_PROXY_SSL_HEADER` é laço infinito atrás de
  proxy. O Railway termina o TLS no proxy e repassa em HTTP puro, avisando o
  esquema no `X-Forwarded-Proto`. O `request.is_secure()` só consulta esse
  cabeçalho se o ajuste existir; sem ele toda requisição parece HTTP, o Django
  manda para HTTPS, e o site nunca abre.
- Como testar tudo isso local, sem banco nem Redis de verdade:
  `SECRET_KEY=x ALLOWED_HOSTS=exemplo.com REDIS_URL=redis://localhost:6379
  DATABASE_URL=postgres://u:p@localhost:5432/x
  DJANGO_SETTINGS_MODULE=config.settings.production python manage.py check --deploy`
  e o mesmo prefixo com `collectstatic --noinput`.
- `SECURE_HSTS_SECONDS` está em 3600 de propósito, não no ano que se vê por aí:
  o prazo fica GRAVADO no navegador de quem visitou e não há como voltar atrás
  remotamente. Subir só depois do deploy funcionando.
- PENDÊNCIA conhecida para o deploy: o whitenoise serve `static`, não `media`, e
  o disco do Railway é efêmero. Capas de quiz e imagens de pergunta enviadas hoje
  não seriam servidas nem sobreviveriam a um redeploy. Decidir no Passo 15 entre
  armazenamento de objetos (S3/R2) ou volume do Railway.

## Estado atual e próximos passos
Ver planning.md — o roteiro e o que já foi feito vivem lá, não aqui.