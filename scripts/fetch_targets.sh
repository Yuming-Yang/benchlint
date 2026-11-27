#!/usr/bin/env bash
# Fetch the pinned benchmark checkouts that benchlint is evaluated on.
# Both repositories are MIT-licensed. They are cloned, not vendored, and
# benchlint only reads their files: no target code is installed or run.
set -euo pipefail

dest="${1:-targets}"
mkdir -p "$dest"

fetch() {  # name url ref
  local name="$1" url="$2" ref="$3" dir="$dest/$1"
  if [ -d "$dir/.git" ] && [ "$(git -C "$dir" rev-parse HEAD)" = "$(git -C "$dir" rev-parse "$ref^{commit}" 2>/dev/null || true)" ]; then
    echo "$name: up to date"
    return
  fi
  rm -rf "$dir"
  git init -q "$dir"
  git -C "$dir" fetch -q --depth 1 "$url" "$ref"
  git -C "$dir" -c advice.detachedHead=false checkout -q FETCH_HEAD
  echo "$name: $(git -C "$dir" rev-parse HEAD)"
}

fetch tau-bench https://github.com/sierra-research/tau-bench.git 59a200c6d575d595120f1cb70fea53cef0632f6b
fetch tau2-v0.2.0 https://github.com/sierra-research/tau2-bench.git f8de30c298689cbe0117d76a378e7315a17e5bd8
fetch tau2-v1.0.0 https://github.com/sierra-research/tau2-bench.git 17e07b1da2bbc0cadfddeea36412686e0604127b
fetch tau2-head https://github.com/sierra-research/tau2-bench.git 768f3d8fe8528b4f32a5096f9ed008ae50f48ead
