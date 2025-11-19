#!/bin/bash

# link-shared-files.sh - Setup shared development files for worktree
# Copies shared development files that should be consistent across worktrees

if [ $# -ne 2 ]; then
    echo "Usage: link-shared-files.sh <source-dir> <target-dir>"
    echo "  source-dir: Directory containing the original files"
    echo "  target-dir: Directory where files should be copied (usually worktree)"
    echo ""
    echo "Example:"
    echo "  link-shared-files.sh /path/to/source /path/to/worktree"
    exit 1
fi

SOURCE_DIR="$1"
TARGET_DIR="$2"

# Check if directories exist
if [ ! -d "$SOURCE_DIR" ]; then
    echo "Error: Source directory '$SOURCE_DIR' does not exist"
    exit 1
fi

if [ ! -d "$TARGET_DIR" ]; then
    echo "Error: Target directory '$TARGET_DIR' does not exist"
    exit 1
fi

# Get absolute paths
SOURCE_DIR=$(cd "$SOURCE_DIR" && pwd)
TARGET_DIR=$(cd "$TARGET_DIR" && pwd)

echo "Copying shared files from '$SOURCE_DIR' to '$TARGET_DIR'"

# Change to target directory
cd "$TARGET_DIR" || {
    echo "Error: Failed to change to target directory '$TARGET_DIR'"
    exit 1
}

# Safety check: don't copy if we're somehow in the source directory
if [ "$(pwd)" = "$SOURCE_DIR" ]; then
    echo "Error: Target directory cannot be the same as source directory"
    exit 1
fi

# Setup directory structure
mkdir -p .cursor/commands .cursor/rules

# Copy .infisical.json (only if it exists)
if [ -f "$SOURCE_DIR/.infisical.json" ]; then
    cp -f "$SOURCE_DIR/.infisical.json" ./.infisical.json
    echo "Copied .infisical.json"
fi

# # Link scratch folder (only if we're not already in a subdirectory of scratch)
# if [[ "$(pwd)" != *"/scratch"* ]] && [ -d "$SOURCE_DIR/scratch" ]; then
#     ln -sf "$SOURCE_DIR/scratch" ./scratch
#     echo "Linked scratch/ folder"
# else
#     echo "Skipping scratch link (would create cycle or source doesn't exist)"
# fi

mkdir -p .cursor/commands .cursor/rules

# Copy plan directory if it exists
if [ -d "$SOURCE_DIR/.cursor/plan" ]; then
    cp -a "$SOURCE_DIR/.cursor/plan" ./.cursor/plan
    echo "Copied .cursor/plan/"
fi

# Copy research directory if it exists
if [ -d "$SOURCE_DIR/.cursor/research" ]; then
    cp -a "$SOURCE_DIR/.cursor/research" ./.cursor/research
    echo "Copied .cursor/research/"
fi

# Copy personal rules if they exist
if [ -d "$SOURCE_DIR/.cursor/rules/personal" ]; then
    cp -a "$SOURCE_DIR/.cursor/rules/personal" ./.cursor/rules/personal
    echo "Copied .cursor/rules/personal/"
fi

# Copy any task-* files from .cursor/commands (these are ignored by git)
for task_file in "$SOURCE_DIR/.cursor/commands"/task-*; do
    if [ -f "$task_file" ]; then
        cp -f "$task_file" "./.cursor/commands/$(basename "$task_file")"
        echo "Copied .cursor/commands/$(basename "$task_file")"
    fi
done

# Copy local.settings.json files from all positronic-* projects
for positronic_dir in "$SOURCE_DIR"/positronic-*; do
    if [ -d "$positronic_dir" ] && [ -f "$positronic_dir/local.settings.json" ]; then
        project_name=$(basename "$positronic_dir")
        mkdir -p "$project_name"
        if cp -f "$positronic_dir/local.settings.json" "./$project_name/local.settings.json"; then
            echo "Copied $project_name/local.settings.json"
        else
            echo "Warning: Failed to copy $project_name/local.settings.json"
        fi
    fi
done

# Copy .localConfigs from apps/comms-teams
if [ -f "$SOURCE_DIR/apps/comms-teams/.localConfigs" ]; then
    if cp -f "$SOURCE_DIR/apps/comms-teams/.localConfigs" "./apps/comms-teams/.localConfigs"; then
        echo "Copied apps/comms-teams/.localConfigs"
    else
        echo "Warning: Failed to copy apps/comms-teams/.localConfigs"
    fi
fi

# Copy env files from apps/comms-teams/env
# Copy .env.dev.user
if [ -f "$SOURCE_DIR/apps/comms-teams/env/.env.dev.user" ]; then
    if cp -f "$SOURCE_DIR/apps/comms-teams/env/.env.dev.user" "./apps/comms-teams/env/.env.dev.user"; then
        echo "Copied apps/comms-teams/env/.env.dev.user"
    else
        echo "Warning: Failed to copy apps/comms-teams/env/.env.dev.user"
    fi
fi

# Copy .env.local
if [ -f "$SOURCE_DIR/apps/comms-teams/env/.env.local" ]; then
    if cp -f "$SOURCE_DIR/apps/comms-teams/env/.env.local" "./apps/comms-teams/env/.env.local"; then
        echo "Copied apps/comms-teams/env/.env.local"
    else
        echo "Warning: Failed to copy apps/comms-teams/env/.env.local"
    fi
fi

# Copy .env.local.user
if [ -f "$SOURCE_DIR/apps/comms-teams/env/.env.local.user" ]; then
    if cp -f "$SOURCE_DIR/apps/comms-teams/env/.env.local.user" "./apps/comms-teams/env/.env.local.user"; then
        echo "Copied apps/comms-teams/env/.env.local.user"
    else
        echo "Warning: Failed to copy apps/comms-teams/env/.env.local.user"
    fi
fi

# Link AGENTS.md to CLAUDE.md within the worktree (relative link)
if [ -f "./AGENTS.md" ]; then
    ln -sf ./AGENTS.md ./CLAUDE.md
    echo "Linked CLAUDE.md -> AGENTS.md"
fi

# Run npm install
if [ -f "package.json" ]; then
    echo "Running npm install..."
    npm install
else
    echo "Warning: package.json not found, skipping npm install"
fi

# Verify files are copied correctly
echo ""
echo "=== Copy Verification ==="
echo "Checking that files were copied successfully..."

# Check copied files from source
copied_files=0
missing_files=0

# Check .infisical.json
if [ -f ".infisical.json" ]; then
    echo "✓ .infisical.json copied"
    copied_files=$((copied_files + 1))
elif [ -f "$SOURCE_DIR/.infisical.json" ]; then
    echo "✗ .infisical.json not copied (exists in source)"
    missing_files=$((missing_files + 1))
fi

# Check .cursor directories
if [ -d ".cursor/plan" ]; then
    echo "✓ .cursor/plan/ copied"
    copied_files=$((copied_files + 1))
elif [ -d "$SOURCE_DIR/.cursor/plan" ]; then
    echo "✗ .cursor/plan/ not copied (exists in source)"
    missing_files=$((missing_files + 1))
fi

if [ -d ".cursor/research" ]; then
    echo "✓ .cursor/research/ copied"
    copied_files=$((copied_files + 1))
elif [ -d "$SOURCE_DIR/.cursor/research" ]; then
    echo "✗ .cursor/research/ not copied (exists in source)"
    missing_files=$((missing_files + 1))
fi

if [ -d ".cursor/rules/personal" ]; then
    echo "✓ .cursor/rules/personal/ copied"
    copied_files=$((copied_files + 1))
elif [ -d "$SOURCE_DIR/.cursor/rules/personal" ]; then
    echo "✗ .cursor/rules/personal/ not copied (exists in source)"
    missing_files=$((missing_files + 1))
fi

# Check task files
task_count=$(find .cursor/commands -name "task-*" -type f 2>/dev/null | wc -l)
if [ "$task_count" -gt 0 ]; then
    echo "✓ $task_count task file(s) copied to .cursor/commands/"
    copied_files=$((copied_files + 1))
fi

# Check positronic local.settings.json files
positronic_count=0
for dir in positronic-*; do
    if [ -f "$dir/local.settings.json" ]; then
        echo "✓ $dir/local.settings.json copied"
        positronic_count=$((positronic_count + 1))
    fi
done
if [ "$positronic_count" -gt 0 ]; then
    copied_files=$((copied_files + 1))
fi

# Check apps/comms-teams/.localConfigs
if [ -f "apps/comms-teams/.localConfigs" ]; then
    echo "✓ apps/comms-teams/.localConfigs copied"
    copied_files=$((copied_files + 1))
elif [ -f "$SOURCE_DIR/apps/comms-teams/.localConfigs" ]; then
    echo "✗ apps/comms-teams/.localConfigs not copied (exists in source)"
    missing_files=$((missing_files + 1))
fi

# Check apps/comms-teams/env files
comms_env_count=0
if [ -f "apps/comms-teams/env/.env.dev.user" ]; then
    echo "✓ apps/comms-teams/env/.env.dev.user copied"
    comms_env_count=$((comms_env_count + 1))
elif [ -f "$SOURCE_DIR/apps/comms-teams/env/.env.dev.user" ]; then
    echo "✗ apps/comms-teams/env/.env.dev.user not copied (exists in source)"
    missing_files=$((missing_files + 1))
fi

if [ -f "apps/comms-teams/env/.env.local" ]; then
    echo "✓ apps/comms-teams/env/.env.local copied"
    comms_env_count=$((comms_env_count + 1))
elif [ -f "$SOURCE_DIR/apps/comms-teams/env/.env.local" ]; then
    echo "✗ apps/comms-teams/env/.env.local not copied (exists in source)"
    missing_files=$((missing_files + 1))
fi

if [ -f "apps/comms-teams/env/.env.local.user" ]; then
    echo "✓ apps/comms-teams/env/.env.local.user copied"
    comms_env_count=$((comms_env_count + 1))
elif [ -f "$SOURCE_DIR/apps/comms-teams/env/.env.local.user" ]; then
    echo "✗ apps/comms-teams/env/.env.local.user not copied (exists in source)"
    missing_files=$((missing_files + 1))
fi

if [ "$comms_env_count" -gt 0 ]; then
    copied_files=$((copied_files + 1))
fi

# Check for CLAUDE.md symlink if AGENTS.md exists
if [ -f "./AGENTS.md" ]; then
    if [ -L "./CLAUDE.md" ]; then
        echo "✓ CLAUDE.md -> AGENTS.md symlink created"
    else
        echo "! CLAUDE.md symlink not created (AGENTS.md exists but CLAUDE.md missing)"
    fi
else
    echo "- AGENTS.md not found, CLAUDE.md symlink not applicable"
fi

# Check node_modules installation
if [ -d "./node_modules" ]; then
    echo "✓ node_modules installed"
    copied_files=$((copied_files + 1))
else
    echo "✗ node_modules not found (npm install failed?)"
    missing_files=$((missing_files + 1))
fi

echo ""
if [ $missing_files -eq 0 ]; then
    echo "✅ All available files copied successfully!"
else
    echo "⚠️  Some files were not copied ($missing_files missing)"
fi

echo ""
echo "=== Worktree Management ==="
echo "This worktree now has independent copies of shared files."
echo "Use: git worktree remove $TARGET_DIR  (if it's a worktree)"
echo "Or:   rm -rf $TARGET_DIR  (safe deletion, files are independent copies)"
