#!/bin/bash

# link-shared-files.sh - Setup shared development files for worktree

set -e

if [ $# -ne 2 ]; then
    echo "Usage: link-shared-files.sh <source-dir> <target-dir>"
    exit 1
fi

SOURCE_DIR="$1"
TARGET_DIR="$2"

# Validate directories
[ -d "$SOURCE_DIR" ] || { echo "Error: Source '$SOURCE_DIR' not found"; exit 1; }
[ -d "$TARGET_DIR" ] || { echo "Error: Target '$TARGET_DIR' not found"; exit 1; }

SOURCE_DIR=$(cd "$SOURCE_DIR" && pwd)
TARGET_DIR=$(cd "$TARGET_DIR" && pwd)
[ "$SOURCE_DIR" != "$TARGET_DIR" ] || { echo "Error: Source and target cannot be the same"; exit 1; }

cd "$TARGET_DIR"
echo "Copying shared files from '$SOURCE_DIR' to '$TARGET_DIR'"

# Helper: copy file if exists
copy_file() {
    local src="$SOURCE_DIR/$1"
    [ -f "$src" ] && cp -f "$src" "./$1" && echo "Copied $1"
}

# Helper: copy directory if exists
copy_dir() {
    local src="$SOURCE_DIR/$1"
    [ -d "$src" ] && cp -a "$src" "./$1" && echo "Copied $1/"
}

# Setup directory structure
mkdir -p .cursor/commands .cursor/rules apps/comms-teams/env

# Copy config files
copy_file ".infisical.json"
copy_file "apps/comms-teams/.localConfigs"
copy_file "apps/comms-teams/env/.env.dev.user"
copy_file "apps/comms-teams/env/.env.local"
copy_file "apps/comms-teams/env/.env.local.user"

# Copy .cursor directories
copy_dir ".cursor/rules/personal"

# Copy positronic-*/local.settings.json files
for dir in "$SOURCE_DIR"/positronic-*; do
    if [ -f "$dir/local.settings.json" ]; then
        name=$(basename "$dir")
        mkdir -p "$name"
        cp -f "$dir/local.settings.json" "./$name/" && echo "Copied $name/local.settings.json"
    fi
done

# Link CLAUDE.md -> AGENTS.md
[ -f "./AGENTS.md" ] && ln -sf ./AGENTS.md ./CLAUDE.md && echo "Linked CLAUDE.md -> AGENTS.md"

# Install dependencies and build
[ -f "package.json" ] && echo "Running npm install..." && npm install
[ -f "turbo.json" ] && echo "Running turbo build..." && turbo run build

echo ""
echo "Done. Worktree ready at $TARGET_DIR"
