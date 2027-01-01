#!/usr/bin/env bash
set -euo pipefail

# The Linux blueprint uses this in initialize and maintenance. Maintenance is
# shared with macOS, where this pinned Linux toolchain is not applicable.
if [[ "$(uname -s)" != "Linux" ]]; then
  exit 0
fi

ENVRC=${ENVRC:?ENVRC must be set by the Devin session harness}
NODE_VERSION="v22.24.0"

case "$(uname -m)" in
  x86_64|amd64)
    NODE_ARCH="x64"
    NODE_SHA256="d97f6cf3dcda8aac8401ffc168b0e6b6debb387a10816752e40e4bc88de33fa2"
    ;;
  aarch64|arm64)
    NODE_ARCH="arm64"
    NODE_SHA256="2c80687029b236cb3db838be270e061391b6cee0bf32ac9aa303a3f15c405152"
    ;;
  *)
    echo "Unsupported Linux architecture for Node.js: $(uname -m)" >&2
    exit 1
    ;;
esac

NODE_DIST="node-${NODE_VERSION}-linux-${NODE_ARCH}"
NODE_DIR="$HOME/.local/${NODE_DIST}"
NODE_INSTALL_COMPLETE="$NODE_DIR/.install-complete"

node_cache_valid() {
  [[ -f "$NODE_INSTALL_COMPLETE" ]] || return 1
  [[ "$("$NODE_DIR/bin/node" --version 2>/dev/null || true)" = "$NODE_VERSION" ]] || return 1
  PATH="$NODE_DIR/bin:$PATH" "$NODE_DIR/bin/npm" --version >/dev/null 2>&1 || return 1
  PATH="$NODE_DIR/bin:$PATH" "$NODE_DIR/bin/npx" --version >/dev/null 2>&1 || return 1
}

if ! node_cache_valid; then
  rm -rf -- "$NODE_DIR"
  mkdir -p "$NODE_DIR"
  NODE_TMP="$(mktemp -d)"
  trap 'rm -rf "$NODE_TMP"' EXIT
  NODE_ARCHIVE="$NODE_TMP/${NODE_DIST}.tar.xz"
  curl -fsSL --proto '=https' --proto-redir '=https' "https://nodejs.org/dist/${NODE_VERSION}/${NODE_DIST}.tar.xz" -o "$NODE_ARCHIVE"
  printf '%s  %s\n' "$NODE_SHA256" "$NODE_ARCHIVE" | sha256sum -c -
  tar -xJf "$NODE_ARCHIVE" -C "$NODE_DIR" --strip-components=1
fi

mkdir -p "$HOME/.local/bin"
ln -sf "$NODE_DIR/bin/node" "$HOME/.local/bin/node"
ln -sf "$NODE_DIR/bin/npm" "$HOME/.local/bin/npm"
ln -sf "$NODE_DIR/bin/npx" "$HOME/.local/bin/npx"
export PATH="$HOME/.local/bin:$PATH"

[[ "$("$HOME/.local/bin/node" --version)" = "$NODE_VERSION" ]]
"$HOME/.local/bin/npm" --version >/dev/null
"$HOME/.local/bin/npx" --version >/dev/null
touch "$NODE_INSTALL_COMPLETE"

python3 - "$ENVRC" "$HOME/.local/bin" "$PATH" <<'PY'
import shlex
import sys
from pathlib import Path

envrc = Path(sys.argv[1])
bin_dir, inherited_path = sys.argv[2:]
entries = [entry for entry in inherited_path.split(":") if entry and entry != bin_dir]
required_path = "PATH=" + shlex.quote(":".join([bin_dir, *entries]))
existing = envrc.read_text() if envrc.exists() else ""
lines = []
for line in existing.splitlines(keepends=True):
    if line.startswith("PATH="):
        value = line[5:].rstrip("\n")
        try:
            parts = shlex.split(value, comments=True)
            if len(parts) == 1:
                value = parts[0]
        except ValueError:
            pass
        if bin_dir in value.split(":"):
            continue
    lines.append(line)
updated = "".join(lines)
if updated and not updated.endswith("\n"):
    updated += "\n"
updated += required_path + "\n"
if updated != existing:
    envrc.write_text(updated)
PY
