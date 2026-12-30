#!/usr/bin/env bash
set -euo pipefail
# documents は日付単位の増分取得で、公開済みカタログの取り込みが前提になる
# (未取得日だけを取る)。build-fdl.sh は公開中のバージョンの fdl checkout から始まる
# XBRL の ZIP は EDINET_XBRL_DIR に置き、main.py が FDL_ASSETS に <SHA-256>.zip の名前でリンクを作る。
# 渡されないとき (GitHub Actions) はリポジトリの .xbrl に置く。置かないと ZIP がアセットに残らない
export EDINET_XBRL_DIR="${EDINET_XBRL_DIR:-$PWD/.xbrl}"
export FDL_ASSETS="${FDL_ASSETS:-$PWD/data/assets}"
# 公開ビルドだけ、取得直後に配布先への保存を確認する。
export EDINET_UPLOAD_ZIPS=1
exec "$(dirname "$0")/../shared/scripts/build-fdl.sh" "$@"
