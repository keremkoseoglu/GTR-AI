#!/bin/bash
# Builds dist/kk-gtr.skill for upload to claude.ai (Settings → Capabilities → Skills; a .skill is a zip).
set -euo pipefail
cd "$(dirname "$0")"
python3 -c "import json; json.load(open('config.json'))"
python3 scripts/gtr.py --seed 1 > /dev/null
rm -rf dist && mkdir -p dist/stage/kk-gtr
cp -R SKILL.md README.md config.json scripts dist/stage/kk-gtr/
find dist/stage -name '__pycache__' -prune -exec rm -rf {} + -o -name '.DS_Store' -delete
(cd dist/stage && zip -qr ../kk-gtr.skill kk-gtr)
rm -rf dist/stage
echo "Built $(pwd)/dist/kk-gtr.skill"
