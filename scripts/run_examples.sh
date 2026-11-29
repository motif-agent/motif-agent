#!/usr/bin/env bash
# 통합 시험: motif-agent/examples의 시험을 이 체크아웃의 motif-agent로 돌린다.
#
#   scripts/run_examples.sh [EXAMPLES_DIR]     (기본: ../examples)
#
# examples의 잠금 파일은 motif-agent를 git main에서 받는다. 여기서는 그 항목만 빼고
# 나머지 의존성을 잠금 그대로 설치한 뒤, 이 체크아웃을 편집 가능 모드로 얹는다.
# 그래서 아직 병합하지 않은 motif-agent 변경이 examples를 깨는지 병합 전에 보인다.
set -euo pipefail

here="$(cd "$(dirname "$0")/.." && pwd)"
examples="$(cd "${1:-$here/../examples}" && pwd)"
venv="${EXAMPLES_VENV:-$here/.venv-examples}"
requirements="$(mktemp)"
trap 'rm -f "$requirements"' EXIT

cd "$examples"
uv export --frozen --quiet --no-hashes --no-emit-project --no-emit-package motif-agent \
    --output-file "$requirements"
uv venv --quiet --allow-existing --python "${PYTHON:-3.12}" "$venv"
uv pip install --quiet --python "$venv/bin/python" -r "$requirements"
uv pip install --quiet --python "$venv/bin/python" --no-deps --editable "$here"
uv pip check --python "$venv/bin/python"

echo "examples: $(git -C "$examples" rev-parse --abbrev-ref HEAD)@$(git -C "$examples" rev-parse --short HEAD)"
echo "motif-agent: $(git -C "$here" rev-parse --short HEAD) ($here)"
"$venv/bin/python" -m mypy
"$venv/bin/python" -m pytest -q -p no:cacheprovider
