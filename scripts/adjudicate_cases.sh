#!/usr/bin/env bash
# 保险复核一键复跑：跑测试，再对 cases/ 下全部查案目录裁决并生成正式查案页。
# 退出码透传最后一次裁决；各案语义见 records/assurance-cases.md。
set -euo pipefail

cd "$(dirname "$0")/.."
export PYTHONPATH=.

python3 -m unittest discover -s tests

out="records/case-pages"
mkdir -p "$out"
for case_dir in cases/*/; do
  name="$(basename "$case_dir")"
  echo "=== adjudicate $name ==="
  set +e
  python3 -m assurance adjudicate "$case_dir" --out "$out"
  code=$?
  set -e
  echo "($name exit=$code)"
done

echo "查案页已生成于 $out/"
