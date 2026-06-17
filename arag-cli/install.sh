#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
BINARY_NAME="arag-cli"

detect_platform() {
    case "$(uname -s)" in
        Linux*)     echo "linux";;
        Darwin*)    echo "macos";;
        *)          echo "unsupported";;
    esac
}

install_rust() {
    echo "Installing Rust..."
    if [ "$PLATFORM" = "macos" ] && command -v brew &> /dev/null; then
        brew install rustup
        rustup_init="$HOME/.cargo/bin/rustup-init"
    else
        curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs -o /tmp/rustup-init
        rustup_init="/tmp/rustup-init"
    fi
    chmod +x "$rustup_init"
    "$rustup_init" -y
    source "$HOME/.cargo/env"
}

cd "$SCRIPT_DIR"

VERSION=$(grep '^version' Cargo.toml | head -1 | sed 's/.*"\(.*\)"/\1/')

echo "=========================================="
echo "  Arag CLI Installation Script v${VERSION}"
echo "=========================================="
echo ""

PLATFORM=$(detect_platform)

if [ "$PLATFORM" = "unsupported" ]; then
    echo "Unsupported platform. Please use Linux or macOS"
    exit 1
fi

echo "Detected platform: $PLATFORM"
echo "Source directory: $SCRIPT_DIR"

if [ -d "$SCRIPT_DIR/.git" ] && command -v git &> /dev/null; then
    echo ""
    echo "Pulling latest source..."
    git -C "$SCRIPT_DIR" pull || echo "  git pull failed, continuing with current source"
fi

if ! command -v cargo &> /dev/null; then
    install_rust
else
    echo "Rust is already installed: $(rustc --version)"
fi

source "$HOME/.cargo/env" 2>/dev/null || true

if command -v pip3 &> /dev/null; then
    echo ""
    echo "Installing markitdown (file format conversion dependency)..."
    pip3 install 'markitdown[all]' -q || echo "  markitdown installation failed (optional, only needed for build-index --input-dir)"
elif command -v pip &> /dev/null; then
    echo ""
    echo "Installing markitdown (file format conversion dependency)..."
    pip install 'markitdown[all]' -q || echo "  markitdown installation failed (optional, only needed for build-index --input-dir)"
else
    echo ""
    echo "  pip not detected, skipping markitdown installation (optional, only needed for build-index --input-dir)"
fi

echo ""
echo "Pre-fetching dependencies..."
cargo fetch 2>/dev/null || true

echo ""
echo "Building (may take a few minutes the first time)..."
cargo build --release

TARGET_PATH="$SCRIPT_DIR/target/release/${BINARY_NAME}"

if [ ! -f "$TARGET_PATH" ]; then
    echo "Build failed"
    exit 1
fi

echo ""
echo "Installing to ~/.cargo/bin/"
mkdir -p "$HOME/.cargo/bin"
cp "$TARGET_PATH" "$HOME/.cargo/bin/${BINARY_NAME}"
chmod +x "$HOME/.cargo/bin/${BINARY_NAME}"

INDEX_SRC="$SCRIPT_DIR/index"
INDEX_DST="$HOME/.arag/kb/default"

if [ -d "$INDEX_SRC" ] && [ -f "$INDEX_SRC/arag_index.json" ]; then
    if [ -f "$INDEX_DST/arag_index.json" ]; then
        echo ""
        echo "Existing knowledge base detected, skipping overwrite (delete ~/.arag/kb/default/ manually to update)"
    else
        echo ""
        echo "Installing pre-built knowledge base to ~/.arag/kb/default/ ..."
        mkdir -p "$INDEX_DST"
        cp -r "$INDEX_SRC/." "$INDEX_DST/"
        echo "Knowledge base installation complete"
    fi
fi

SKILL_SRC="$SCRIPT_DIR/skill/arag-cli"
SKILL_DST="$HOME/.agents/skills/arag-cli"

if [ -d "$SKILL_SRC" ] && [ -f "$SKILL_SRC/SKILL.md" ]; then
    echo ""
    echo "Installing Skill to ~/.agents/skills/arag-cli/ ..."
    mkdir -p "$(dirname "$SKILL_DST")"
    cp -r "$SKILL_SRC" "$SKILL_DST"
    echo "Skill installation complete"
fi

echo ""
echo "=========================================="
echo "  Installation complete!"
echo "=========================================="
echo ""
echo "Please add the following path to your PATH (if not already):"
echo "  ~/.cargo/bin"
echo ""
echo "You can then use arag-cli from any directory:"
echo "  arag-cli health"
echo ""