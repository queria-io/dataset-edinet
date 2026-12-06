#!/usr/bin/env bash
set -euo pipefail
# documents は日付単位の増分取得で、公開済みカタログの取り込みが前提になる
# (未取得日だけを取る)。build-fdl.sh は公開中のバージョンの fdl checkout から始まる
# 説明 (テーブルの tabledoc.yml) の無いテーブル (取り込んだままの _source と dbt の中間テーブル) は掲載しない
export FDL_UNDESCRIBED="${FDL_UNDESCRIBED:-hidden}"
# 古い作業環境に残った ZIP も共通ビルドのアセット収集に渡さない。
unset FDL_ASSETS
exec "$(dirname "$0")/../shared/scripts/build-fdl.sh" "$@"
