#!/usr/bin/env bash
#
# Sobe tudo que o projeto precisa e deixa o servidor rodando.
#
#   bash dev.sh
#
# Existe porque o PostgreSQL aqui NAO e servico do Windows: ele foi instalado
# pelos binarios .zip do EDB, sem o instalador que registraria o servico.
# Consequencia: nao sobe sozinho no boot, e esquecer disso da um
# "connection timeout expired" no runserver que parece erro de codigo e nao e.
#
# Escrito para Git Bash, que e o terminal usado aqui. Por isso os caminhos vao
# na forma /c/... — no bash a barra invertida e caractere de escape.

set -e

PGBIN=/c/pgsql/bin
PGDATA=/c/pgdata
VENV=/c/venvs/quizlive

# --- Postgres ---------------------------------------------------------------
if "$PGBIN/pg_ctl" -D "$PGDATA" status >/dev/null 2>&1; then
  echo "Postgres: ja estava rodando."
else
  echo "Postgres: subindo..."
  "$PGBIN/pg_ctl" -D "$PGDATA" -l "$PGDATA/server.log" start
fi

# --- Ambiente virtual -------------------------------------------------------
# shellcheck disable=SC1091
source "$VENV/Scripts/activate"
echo "Python:   $(python -c 'import sys; print(sys.executable)')"

# --- Channel layer ----------------------------------------------------------
# Nao interrompe se falhar: em desenvolvimento a camada e em memoria e nao
# depende de nada externo. O aviso serve para o dia em que isso mudar.
python manage.py checar_canal || echo "AVISO: channel layer com problema."

# --- Servidor ---------------------------------------------------------------
echo
python manage.py runserver
