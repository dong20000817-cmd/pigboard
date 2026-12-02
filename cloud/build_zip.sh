#!/usr/bin/env bash
# 打包腾讯云 SCF 部署包：纯 Python 依赖，直接 pip 装进目录再压缩。
set -euo pipefail
cd "$(dirname "$0")/.."

OUT=pigboard-scf.zip
BUILD=$(mktemp -d)

cp -R collectors config.py job.py seed "$BUILD"/
cp cloud/handler.py cloud/publish.py "$BUILD"/
cp -R __init__.py "$BUILD"/ 2>/dev/null || true

if grep -q "^[a-zA-Z]" cloud/requirements.txt; then python3 -m pip install -q --upgrade --target "$BUILD" -r cloud/requirements.txt; fi

( cd "$BUILD" && zip -qr "$OLDPWD/$OUT" . -x '*.DS_Store' )
rm -rf "$BUILD"
echo "built $OUT ($(du -h "$OUT" | cut -f1))"
