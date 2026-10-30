#!/usr/bin/env bash
set -euo pipefail
release=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$release"
export PYTHONPATH="$release:$release/server"
export PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
case ${1:-} in
    web) exec "$release/.venv/bin/python" -m app serve --host "${GALLERY_BIND_HOST:-127.0.0.1}" --port "${GALLERY_PORT:-8787}" ;;
    all|general|analysis|metadata|local-tags|import|thumbnail|background-removal)
        exec "$release/.venv/bin/python" -m app worker --queue "$1" ;;
    *) echo 'Expected web or a documented worker group.' >&2; exit 1 ;;
esac
