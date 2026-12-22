#!/usr/bin/env bash
# Run a command in the Linux test container, with the repo mounted at /repo.
#   tools/run-in-docker.sh pytest pdf-to-azw3/tests -q
set -euo pipefail
cd "$(dirname "$0")/.."
IMAGE=claude-skills-test
docker image inspect "$IMAGE" >/dev/null 2>&1 || docker build -t "$IMAGE" tools/docker
MSYS_NO_PATHCONV=1 docker run --rm -v "$(pwd -W 2>/dev/null || pwd):/repo" -w /repo "$IMAGE" "$@"
