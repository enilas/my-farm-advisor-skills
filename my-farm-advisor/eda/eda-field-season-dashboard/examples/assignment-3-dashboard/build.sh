#!/usr/bin/env bash
# Rebuild the committed field-season dashboard from a live runtime.
#
# Runs the workflow into a throwaway directory, then copies only the PNG here.
# The manifest and aligned daily table stay out of Git: they carry timestamps and
# absolute runtime paths. ASSET_POLICY.md permits tracked generated output at
# examples/**/output/ and nowhere else.
#
# Usage: ./build.sh <runtime-root>
#   The root may be the data root (…/my-farm-advisor-runtime) or its
#   data-pipeline directory; DATA_PIPELINE_DATA_ROOT is used when omitted.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
SKILL_ROOT="$(cd "${HERE}/../.." && pwd -P)"
ROOT="${1:-${DATA_PIPELINE_DATA_ROOT:-}}"

if [[ -z "${ROOT}" ]]; then
  echo "usage: ./build.sh <runtime-root>" >&2
  echo "  or export DATA_PIPELINE_DATA_ROOT" >&2
  exit 2
fi

if [[ -x "${ROOT}/data-pipeline/.venv/bin/python" ]]; then
  PYTHON="${ROOT}/data-pipeline/.venv/bin/python"
elif [[ -x "${ROOT}/.venv/bin/python" ]]; then
  PYTHON="${ROOT}/.venv/bin/python"
else
  echo "error: no data-pipeline virtualenv found under ${ROOT}" >&2
  exit 2
fi

FIELD="${FIELD_ID:-il-f1}"
YEAR="${FIELD_YEAR:-2023}"
STEM="field-season-dashboard_${FIELD}_${YEAR}"

TMP="$(mktemp -d)"
trap 'rm -rf "${TMP}"' EXIT

"${PYTHON}" "${SKILL_ROOT}/src/run.py" \
  --field "${FIELD}" \
  --year "${YEAR}" \
  --data-root "${ROOT}" \
  --out-dir "${TMP}"

mkdir -p "${HERE}/output"
cp "${TMP}/${STEM}.png" "${HERE}/output/${STEM}.png"

SIZE_BYTES="$(wc -c < "${HERE}/output/${STEM}.png" | tr -d ' ')"
if (( SIZE_BYTES > 1048576 )); then
  echo "error: ${STEM}.png is ${SIZE_BYTES} bytes, over the 1 MB asset cap" >&2
  echo "       lower --dpi or drop a panel; do not add Git LFS without review" >&2
  exit 3
fi

echo
echo "wrote ${HERE}/output/${STEM}.png (${SIZE_BYTES} bytes)"
