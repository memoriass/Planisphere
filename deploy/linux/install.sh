#!/usr/bin/env bash
# Run as the release owner, not root. Dependencies and source are installed here;
# instance creation, schema changes and service activation are explicit steps.
set -euo pipefail
release=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$release"
command -v uv >/dev/null || { echo 'Install uv first.' >&2; exit 1; }
export UV_PROJECT_ENVIRONMENT="$release/.venv"
export UV_PYTHON_INSTALL_DIR="$release/.python"
export UV_PYTHON_BIN_DIR="$release/.python/bin"
# Keep the interpreter outside /home so ProtectHome=true does not block it.
uv python install 3.12
python=$(uv python find --managed-python 3.12)
uv sync --locked --no-dev --python "$python"
if [[ ${1:-} == --build-frontend ]]; then
    command -v npm >/dev/null || { echo 'Node 22.12+ and npm are required to build.' >&2; exit 1; }
    (cd frontend && npm ci && npm run build)
elif [[ $# -gt 0 ]]; then
    echo 'Usage: install.sh [--build-frontend]' >&2; exit 1
fi
test -f frontend/dist/index.html || { echo 'Missing frontend build; use --build-frontend.' >&2; exit 1; }
echo 'Dependencies ready. Follow docs/LINUX_DEPLOYMENT.md to configure a NEW instance.'
