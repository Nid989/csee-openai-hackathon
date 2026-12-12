---
id: T0019
title: One-command setup for every teammate (./setup.sh)
owner: "@Duysburg"
status: done
priority: high
paths: [setup.sh]  # + the setup sections of README.md and BRIEFING.md
---

## Goal
A teammate runs one command after cloning and is fully set up: packages, handle, hooks, `.env`, smoke test, board.

## Context
Several teammates never ran `uv sync` or `uvx pre-commit install`, so their agents did not see the board or the needs. Six manual steps were too many.

## Needs from others

## For others
- **Everyone, once:** `./setup.sh` in the repo (or `./setup.sh @your-github-username`). Safe to run again at any time.
- It runs `uv sync`, `npm install` in `app/`, sets `git config hackathon.handle` (from the argument, the existing config, `gh`, or it asks), runs `uvx pre-commit install`, creates `.env` from `.env.example` if missing, runs `uv run smoke.py` if a key is set, and prints the board.
- New dependency in `pyproject.toml` or `app/package.json`? Teammates just run `./setup.sh` again.

## Log
- 09:55 created and done: `setup.sh`, tested in a fresh clone (twice, no `.env`). README and BRIEFING setup now point to it.
