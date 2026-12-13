#!/usr/bin/env bash
# One-command setup for every teammate. Safe to run again at any time.
#   ./setup.sh              handle from git config, else from `gh`, else asks
#   ./setup.sh @your-handle
set -euo pipefail
cd "$(dirname "$0")"

step() { printf '\n\033[1m==> %s\033[0m\n' "$1"; }

if ! command -v uv >/dev/null; then
  echo "uv is missing. Install it, open a new terminal, run ./setup.sh again:"
  echo "  curl -LsSf https://astral.sh/uv/install.sh | sh"
  exit 1
fi

step "Python packages (uv sync)"
uv sync

if [[ -f app/package.json ]]; then
  step "Pet app packages (npm install in app/)"
  if command -v npm >/dev/null; then
    npm install --prefix app --no-fund --no-audit
    npm install --prefix demo/erp --no-fund --no-audit  # the ERP the demo scripts start
  else
    echo "npm is missing: install Node.js (brew install node) if you run the pet app."
  fi
fi

step "Your handle (git config hackathon.handle)"
handle="${1:-$(git config hackathon.handle || true)}"
if [[ -z "$handle" ]] && command -v gh >/dev/null; then
  handle="@$(gh api user --jq .login 2>/dev/null || true)"
  [[ "$handle" == "@" ]] && handle=""
fi
if [[ -z "$handle" ]]; then
  read -rp "Your GitHub username: " handle
fi
handle="@${handle#@}"
git config hackathon.handle "$handle"
echo "handle: $handle"

step "Git hooks (gitleaks + ruff before each commit, board after each pull)"
uvx pre-commit install

step "Keys (.env)"
if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env from .env.example. Put your keys in it, never commit it."
fi
if grep -Eq '^(OPENAI|ANTHROPIC)_API_KEY=.+' .env; then
  uv run smoke.py || echo "Smoke test failed: check the keys in .env."
else
  echo "No API key in .env yet: smoke test skipped. Add a key, then run: uv run smoke.py"
fi

step "Task board"
uv run board.py "$handle"

printf '\nDone. Before each work session: /sync %s in Claude Code, or: git pull --rebase\n' "$handle"
