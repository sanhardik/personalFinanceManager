#!/usr/bin/env bash
# Deploy the World Rules chunks (14A-14F) to the Raspberry Pi. Run from the Mac, repo root.
#   ./scripts/deploy_pi.sh                 commit + push branch, update the Pi, restart
#   ./scripts/deploy_pi.sh --load-exposure also load the draft exposure CSVs (needs_review) on the Pi
set -euo pipefail

PI="${PI:-hardik@sanghaviPi.local}"
BRANCH="${BRANCH:-feat/world-rules}"
PI_URL="http://${PI#*@}"

git rev-parse --is-inside-work-tree >/dev/null
echo "==> Branch $BRANCH"
git checkout -B "$BRANCH"

# Explicit paths only: never settings.local.json, never the copyrighted book text,
# never personal holdings CSVs.
git add CLAUDE.md .gitignore \
  backend/requirements.txt backend/app/main.py backend/app/models.py backend/app/schemas.py \
  backend/app/routers/world_rules.py \
  backend/app/services/{world_rules,macro_fetcher,country_tests,portfolio_rollup,digest}.py \
  backend/tests/conftest.py backend/tests/test_{world_rules,country_tests,portfolio_rollup,digest}.py \
  docs/rules-analysis/rules.yaml \
  frontend/src/App.jsx frontend/src/components/Layout/Sidebar.jsx \
  frontend/src/api/worldRules.js frontend/src/pages/WorldRules.jsx \
  scripts/deploy_pi.sh scripts/load_exposure.py
git commit -m "feat: World Rules analysis (10 Rules of Successful Nations) chunks 14A-14F" || echo "(nothing new to commit)"
git push -u origin "$BRANCH"

echo "==> Updating the Pi ($PI)"
ssh "$PI" "set -e
  cd ~/FinancePortfolioManager
  git fetch origin && git checkout $BRANCH && git pull origin $BRANCH
  backend/venv/bin/pip install -q -r backend/requirements.txt
  cd frontend && npm install --silent && npm run build && chmod -R o+rX dist && cd ..
  sudo systemctl restart financeapp-backend
  sleep 4
  curl -sf http://localhost:8000/api/world-rules/definitions | python3 -c 'import sys,json; d=json.load(sys.stdin); print(\"rules.yaml v\"+d[\"version\"], len(d[\"rules\"]), \"rules\")'"

if [[ "${1:-}" == "--load-exposure" ]]; then
  echo "==> Loading draft exposure data (flagged needs_review)"
  python3 scripts/load_exposure.py --base "$PI_URL"
fi
echo "Done. Open $PI_URL/world-rules"
