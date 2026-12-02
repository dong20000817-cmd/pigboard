#!/usr/bin/env bash
# 把 v2 同步到现有仓库 ~/PigBoard（原项目仍在跑，先备份再覆盖新文件）。
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"
DST="${1:-$HOME/PigBoard}"

echo "从 $SRC 同步到 $DST"
rsync -a --delete \
  --exclude '.git' --exclude '__pycache__' --exclude '*.pyc' \
  --exclude 'deploy/libs' --exclude 'pigboard-scf.zip' --exclude 'data/cache' \
  --exclude 'web/data/latest.json' \
  "$SRC"/ "$DST"/
echo "完成。接下来："
echo "  cd $DST && git status"
echo "  git add -A && git commit -m 'v2: 数据源与界面重构' && git push"
