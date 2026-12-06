# QuizLive

A live quiz platform for sales-team training. Hosts build quizzes; players join by PIN, with no account, and the questions, the remaining time and the leaderboard reach every screen in real time over WebSockets.

**Case study:** [antonywilms.github.io/work/quizlive](https://antonywilms.github.io/work/quizlive/), with the decisions, their trade-offs and a step-by-step replay of a game.

> **Status:** in development, not deployed yet. The Railway configuration is written (`railway.toml`).

## What to read first

- [`games/consumers.py`](games/consumers.py): the WebSocket consumers. The server owns the game: it starts each question, closes it when time runs out and sends the reveal and the leaderboard; the browser's countdown is display only.
- [`games/tests/`](games/tests/): the rules, the scoring, the server's authority and the consumers, including the regression test for a timer that could cancel its own reveal under Redis.
- [`games/models.py`](games/models.py): the game state lives in PostgreSQL, not Redis. Redis is the channel layer only, carrying messages between connections. Why: [`CLAUDE.md`](CLAUDE.md), "Arquitetura em uma olhada".

## Stack

Python · Django 5.2 LTS on ASGI (Daphne) · Django Channels with Redis as the channel layer · PostgreSQL · Django templates with Tailwind CSS v4 and DaisyUI 5 · vanilla JavaScript and SortableJS · Railway (configured).

## Run it locally

Requirements: Python 3.13 (`.python-version`) and PostgreSQL. In development the channel layer is in memory, so Redis is not needed.

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                 # then set SECRET_KEY and the DB_* credentials
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

`dev.sh` does the same on the author's Windows machine (it also starts a local PostgreSQL); its paths are that machine's.

## Tests

```bash
python manage.py test
```

## Project notes

`CLAUDE.md` (project context) and `planning.md` (the steps and the reasons behind them) are the working notes, in Portuguese.
