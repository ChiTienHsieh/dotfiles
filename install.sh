#!/usr/bin/env bash
# =============================================================================
# Dotfiles Installation Script
# =============================================================================
# Usage: ./install.sh
#
# This script creates symlinks from your home directory to the dotfiles repo.
# Run this after cloning the repo on a new machine.
# =============================================================================

set -e  # Exit on error

DOTFILES_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_DIR=""  # Allocate a unique private directory only when a backup is needed.
DOTFILES_PYTHON="$(command -v python3 || true)"

if [ -z "$DOTFILES_PYTHON" ] || ! "$DOTFILES_PYTHON" -c 'import tomllib' >/dev/null 2>&1; then
    echo "ERROR: install.sh requires Python 3.11 or newer on PATH." >&2
    exit 1
fi

echo "=========================================="
echo "  Dotfiles Installation"
echo "=========================================="
echo ""
echo "Dotfiles directory: $DOTFILES_DIR"
echo ""

# -----------------------------------------------------------------------------
# Helper functions
# -----------------------------------------------------------------------------
# Move an existing HOME path into $BACKUP_DIR while preserving the path
# relative to HOME. Refuse to overwrite an existing backup target.
backup_existing() {
    local dest="$1"
    local relative backup

    case "$dest" in
        "$HOME"/*) relative="${dest#"$HOME"/}" ;;
        "$GIT_COMMON_DIR/hooks/pre-commit") relative=".repo-hooks/pre-commit" ;;
        *)
            echo "  ERROR: refusing to back up path outside HOME: $dest" >&2
            return 1
            ;;
    esac

    if [ -z "$BACKUP_DIR" ]; then
        mkdir -p "$HOME/.dotfiles_backup"
        BACKUP_DIR="$(mktemp -d "$HOME/.dotfiles_backup/$(date +%Y%m%d_%H%M%S).XXXXXX")"
    fi
    backup="$BACKUP_DIR/$relative"
    if [ -e "$backup" ] || [ -L "$backup" ]; then
        echo "  ERROR: backup destination already exists: $backup" >&2
        return 1
    fi
    mkdir -p "$(dirname "$backup")"
    mv "$dest" "$backup"
    echo "  Backed up: $dest -> $backup"
}

backup_and_link() {
    local src="$1"
    local dest="$2"

    # Guard: never create a symlink to a nonexistent source. A silent ln -sf
    # here is how ~/.claude/skills once became a dangling link after a repo
    # dir rename — fail loudly instead.
    if [ ! -e "$src" ]; then
        echo "  ERROR: link source missing, refusing to create dangling link: $src" >&2
        return 1
    fi

    # Create parent directory if needed
    mkdir -p "$(dirname "$dest")"

    # Backup existing file if it's not a symlink
    if [ -e "$dest" ] && [ ! -L "$dest" ]; then
        backup_existing "$dest"
    fi

    # Remove existing symlink
    if [ -L "$dest" ]; then
        rm "$dest"
    fi

    # Create symlink
    ln -sf "$src" "$dest"
    echo "  Linked: $dest -> $src"
}

backup_and_copy() {
    local src="$1"
    local dest="$2"

    # Guard against backing up a good destination and then failing the copy
    # (set -e would abort mid-install, leaving the file gone but "backed up").
    if [ ! -e "$src" ]; then
        echo "  ERROR: copy source missing: $src" >&2
        return 1
    fi

    mkdir -p "$(dirname "$dest")"

    # `cp` writes through an existing symlink into whatever it points at
    # (here, back into the dotfiles source file itself) rather than replacing
    # it, so a leftover backup_and_link symlink must be removed first — no
    # backup for it, it was dotfiles' own link, not independent content.
    # A real file is backed up only when its content actually differs, so a
    # repeat install with no source changes stays a no-op.
    if [ -L "$dest" ]; then
        rm "$dest"
    elif [ -e "$dest" ] && ! cmp -s "$src" "$dest"; then
        backup_existing "$dest"
    fi

    cp "$src" "$dest"
    echo "  Copied: $dest"
}

seed_copy() {
    local src="$1"
    local dest="$2"

    # For configs an app rewrites from its own UI (e.g. Zed): copy the repo
    # version once as a starting point, then leave the live file alone so UI
    # edits never dirty the dotfiles checkout. A leftover dotfiles symlink is
    # turned into a real file holding whatever it currently points at, so the
    # live settings survive the migration. Snapshots back into the repo are a
    # deliberate PR, not a side effect.
    if [ ! -e "$src" ]; then
        echo "  ERROR: seed source missing: $src" >&2
        return 1
    fi

    mkdir -p "$(dirname "$dest")"

    # A dangling link holds no content; drop it and seed fresh.
    if [ -L "$dest" ] && [ ! -e "$dest" ]; then
        rm "$dest"
    fi

    if [ -L "$dest" ]; then
        cp -L "$dest" "$dest.tmp"
        mv -f "$dest.tmp" "$dest"
        echo "  Unlinked (kept live content): $dest"
    elif [ -e "$dest" ]; then
        echo "  Kept existing: $dest"
    else
        cp "$src" "$dest"
        echo "  Seeded: $dest"
    fi
}

is_real_machine_notes() {
    local path="$1"
    [ -f "$path" ] && [ ! -L "$path" ] && ! grep -q '<!-- machine-md-redirect -->' "$path"
}

ensure_machine_notes() {
    local machine_dir="$HOME/.local/share/machine"
    local canonical="$machine_dir/machine.md"
    local stub="$HOME/.config/machine.md"
    local seed="$DOTFILES_DIR/templates/machine.md.template"
    local redirect_src="$DOTFILES_DIR/templates/machine.md.redirect"
    local dir_agents_src="$DOTFILES_DIR/templates/machine-dir-AGENTS.md"

    mkdir -p "$machine_dir" "$HOME/.config"

    if [ ! -f "$canonical" ]; then
        # Prefer an existing REAL notes file (not a redirect stub, not a
        # symlink) so hand-written notes survive. Only the first match is
        # migrated — if both agent paths are real files with diverging
        # content, merge them by hand afterwards (the other is in $BACKUP_DIR).
        for existing in "$stub" "$HOME/.codex/machine.md" "$HOME/.claude/machine.md"; do
            if is_real_machine_notes "$existing"; then
                seed="$existing"
                break
            fi
        done
        cp "$seed" "$canonical"
        echo "  Seeded: $canonical (from ${seed##*/})"
    fi

    if is_real_machine_notes "$stub"; then
        backup_existing "$stub"
    elif [ -L "$stub" ]; then
        rm "$stub"
    fi
    cp "$redirect_src" "$stub"
    echo "  Wrote redirect: $stub -> $canonical"

    cp "$dir_agents_src" "$machine_dir/AGENTS.md"
    echo "  Wrote: $machine_dir/AGENTS.md"
}

configure_codex_local_permissions() {
    local config="$1"

    "$DOTFILES_PYTHON" - "$config" <<'PY'
from pathlib import Path
import re
import sys

path = Path(sys.argv[1])
text = path.read_text()

lines = text.splitlines()
filtered = []
skip = False
for line in lines:
    if re.match(r"^\[permissions\.workspace-local-vm(?:\.network)?\]$", line):
        skip = True
        continue
    if skip and re.match(r"^\[.*\]$", line):
        skip = False
    if not skip:
        filtered.append(line)
text = "\n".join(filtered).rstrip() + "\n"

if re.search(r"^default_permissions\s*=", text, flags=re.MULTILINE):
    text = re.sub(
        r"^default_permissions\s*=.*$",
        'default_permissions = "workspace-local-vm"',
        text,
        count=1,
        flags=re.MULTILINE,
    )
else:
    marker = re.search(r"^approvals_reviewer\s*=.*$", text, flags=re.MULTILINE)
    if marker:
        insert_at = marker.end()
        text = text[:insert_at] + '\ndefault_permissions = "workspace-local-vm"' + text[insert_at:]
    else:
        text = 'default_permissions = "workspace-local-vm"\n' + text

features = re.search(r"^\[features\]\n(?P<body>(?:^[^\[].*\n?)*)", text, flags=re.MULTILINE)
if features:
    body = features.group("body")
    if not re.search(r"^network_proxy\s*=", body, flags=re.MULTILINE):
        insert_at = features.start("body")
        text = text[:insert_at] + "network_proxy = true\n" + text[insert_at:]
else:
    text = text.rstrip() + "\n\n[features]\nnetwork_proxy = true\n"

block = f"""
[permissions.workspace-local-vm]
description = "Workspace-write with clawd-vm SSH access."
extends = ":workspace"

[permissions.workspace-local-vm.network]
enabled = true
mode = "limited"
domains = {{ "clawd-vm" = "allow" }}
"""

path.write_text(text.rstrip() + "\n" + block)
PY

    echo "  Configured Codex workspace permissions"
}

prune_stale_dotfiles_links() {
    local dir="$1"
    local link target

    [ -d "$dir" ] || return 0

    for link in "$dir"/*; do
        [ -L "$link" ] || continue
        target="$(readlink "$link")"
        case "$target" in
            "$DOTFILES_DIR"/*)
                if [ ! -e "$target" ]; then
                    rm "$link"
                    echo "  Removed stale dotfiles symlink: $link"
                fi
                ;;
        esac
    done
}

# -----------------------------------------------------------------------------
# Initialize submodules (for nvim config)
# -----------------------------------------------------------------------------
echo "[1/11] Initializing git submodules..."
if [ -f "$DOTFILES_DIR/.gitmodules" ]; then
    git -C "$DOTFILES_DIR" submodule update --init --recursive
    echo "  Done!"
else
    echo "  No submodules found, skipping."
fi
echo ""

# -----------------------------------------------------------------------------
# Bash configuration
# -----------------------------------------------------------------------------
echo "[2/11] Installing bash configuration..."
backup_and_link "$DOTFILES_DIR/bash/.bash_profile" "$HOME/.bash_profile"
backup_and_link "$DOTFILES_DIR/bash/.bashrc" "$HOME/.bashrc"
backup_and_link "$DOTFILES_DIR/bash/.bash_prompt" "$HOME/.bash_prompt"
backup_and_link "$DOTFILES_DIR/bash/.aliases" "$HOME/.aliases"
echo ""

# -----------------------------------------------------------------------------
# Zsh configuration
# -----------------------------------------------------------------------------
echo "[3/11] Installing zsh configuration..."
backup_and_link "$DOTFILES_DIR/zsh/.zshenv" "$HOME/.zshenv"
backup_and_link "$DOTFILES_DIR/zsh/.zshrc" "$HOME/.zshrc"
echo ""

# -----------------------------------------------------------------------------
# Git configuration
# -----------------------------------------------------------------------------
echo "[4/11] Installing git configuration..."
backup_and_link "$DOTFILES_DIR/git/.gitconfig" "$HOME/.gitconfig"
backup_and_link "$DOTFILES_DIR/git/.config/git/ignore" "$HOME/.config/git/ignore"
backup_and_link "$DOTFILES_DIR/git/.config/git/hooks" "$HOME/.config/git/hooks"
echo ""

# -----------------------------------------------------------------------------
# Vim configuration
# -----------------------------------------------------------------------------
echo "[5/11] Installing vim configuration..."
backup_and_link "$DOTFILES_DIR/vim/.vimrc" "$HOME/.vimrc"
echo ""

# -----------------------------------------------------------------------------
# Tmux configuration
# -----------------------------------------------------------------------------
echo "[6/11] Installing tmux configuration..."
backup_and_link "$DOTFILES_DIR/tmux/.tmux.conf" "$HOME/.tmux.conf"
echo ""

# -----------------------------------------------------------------------------
# Other configurations
# -----------------------------------------------------------------------------
echo "[7/11] Installing other configurations..."
"$DOTFILES_PYTHON" "$DOTFILES_DIR/scripts/configure_package_policies.py" \
    --home "$HOME" --repo-root "$DOTFILES_DIR"
backup_and_link "$DOTFILES_DIR/gh/.config/gh/config.yml" "$HOME/.config/gh/config.yml"
backup_and_link "$DOTFILES_DIR/ghostty/config" "$HOME/Library/Application Support/com.mitchellh.ghostty/config"
seed_copy "$DOTFILES_DIR/zed/settings.json" "$HOME/.config/zed/settings.json"
seed_copy "$DOTFILES_DIR/zed/keymap.json" "$HOME/.config/zed/keymap.json"

# Nvim (if submodule exists)
if [ -d "$DOTFILES_DIR/nvim" ] && [ "$(ls -A "$DOTFILES_DIR/nvim" 2>/dev/null)" ]; then
    backup_and_link "$DOTFILES_DIR/nvim" "$HOME/.config/nvim"
fi
echo ""

# -----------------------------------------------------------------------------
# Claude Code configuration
# -----------------------------------------------------------------------------
echo "[8/11] Installing Claude Code configuration..."

# Main config files
backup_and_link "$DOTFILES_DIR/claude/CLAUDE.md" "$HOME/.claude/CLAUDE.md"
# settings.json is intentionally NOT linked: ~/.claude/settings.json stays an
# independent file the user edits freely; the repo copy is just a seed/reference.
# (Hard links break silently on atomic writes; symlinks hit a CC bug.)
if [ ! -e "$HOME/.claude/settings.json" ]; then
    cp "$DOTFILES_DIR/claude/settings.json" "$HOME/.claude/settings.json"
    echo "  Seeded: $HOME/.claude/settings.json"
fi
# machine.md: one machine-local canonical (~/.local/share/machine/machine.md)
# shared by Claude Code + Codex via symlink, so both agents always read
# identical machine notes. Seeded once from a secret-free template, then owned
# locally (machine-specific, non-syncable content — never committed). ~/.config
# is not the home: it holds live credentials, and Claude Code may refuse
# reads that follow a symlink into it. ~/.config/machine.md is a short
# redirect stub. Editing a symlink is refused by the agent write-guard, which
# is what keeps the views from diverging: edits are forced back to the
# canonical file.
ensure_machine_notes
backup_and_link "$HOME/.local/share/machine/machine.md" "$HOME/.claude/machine.md"
backup_and_link "$DOTFILES_DIR/claude/statusline.sh" "$HOME/.claude/statusline.sh"

# Directories
backup_and_link "$DOTFILES_DIR/claude/agents" "$HOME/.claude/agents"
backup_and_link "$DOTFILES_DIR/claude/hooks" "$HOME/.claude/hooks"

# Legacy command shims were removed (skills are directly user-invocable as
# /skill-name); prune any leftover shim links from earlier installs.
prune_stale_dotfiles_links "$HOME/.claude/commands"

# Prune retired CLI links that pointed into this repo.
prune_stale_dotfiles_links "$HOME/.local/bin"

# -----------------------------------------------------------------------------
# Codex CLI configuration
# -----------------------------------------------------------------------------
echo "[9/11] Installing Codex CLI configuration..."
mkdir -p "$HOME/.codex"
build_codex_agents_md() {
    local dest="$HOME/.codex/AGENTS.md"
    local tmp
    tmp="$(mktemp "$HOME/.codex/AGENTS.md.XXXXXX")"
    {
        echo "<!-- Generated by dotfiles/install.sh from agents/AGENTS.md + codex/AGENTS.md. Edit those, then rerun ./install.sh. -->"
        echo
        cat "$DOTFILES_DIR/agents/AGENTS.md"
        echo
        cat "$DOTFILES_DIR/codex/AGENTS.md"
    } > "$tmp"
    if [ -L "$dest" ]; then
        rm "$dest"
    elif [ -f "$dest" ] && ! cmp -s "$dest" "$tmp"; then
        backup_existing "$dest"
    fi
    mv "$tmp" "$dest"
    chmod 644 "$dest"
    echo "  Generated: $dest"
}
build_codex_agents_md
# config.toml is seeded once, then owned by the live Codex runtime (it appends
# projects/hooks/desktop state). The portable overlay below upserts only the
# explicitly tracked keys, so the rest of that live state remains untouched.
if [ ! -e "$HOME/.codex/config.toml" ]; then
    backup_and_copy "$DOTFILES_DIR/codex/config.toml" "$HOME/.codex/config.toml"
    configure_codex_local_permissions "$HOME/.codex/config.toml"
else
    echo "  ~/.codex/config.toml already exists, skipping config seed"
fi
if command -v codex >/dev/null 2>&1; then
    "$DOTFILES_PYTHON" "$DOTFILES_DIR/scripts/merge_codex_config.py" \
        --portable "$DOTFILES_DIR/codex/config.portable.toml" \
        --destination "$HOME/.codex/config.toml"
else
    echo "  Warning: codex CLI not found; portable config sync skipped" >&2
fi
# machine.md symlinks to the shared canonical (~/.local/share/machine/machine.md)
# seeded in the Claude Code step above — same file both agents read, no divergence.
backup_and_link "$HOME/.local/share/machine/machine.md" "$HOME/.codex/machine.md"
backup_and_link "$DOTFILES_DIR/codex/bin" "$HOME/.codex/bin"
# Layered permissions profile for sandboxed headless workers (`codex -p cc-worker`)
backup_and_link "$DOTFILES_DIR/codex/cc-worker.config.toml" "$HOME/.codex/cc-worker.config.toml"
backup_and_link "$DOTFILES_DIR/codex/cc-worker-ro.config.toml" "$HOME/.codex/cc-worker-ro.config.toml"
backup_and_link "$DOTFILES_DIR/codex/agents" "$HOME/.codex/agents"
# Codex TUI pet sprites (pet.json + spritesheet per pet dir)
backup_and_link "$DOTFILES_DIR/codex/pets" "$HOME/.codex/pets"
backup_and_link "$DOTFILES_DIR/codex/hooks" "$HOME/.codex/hooks"
if ! "$DOTFILES_PYTHON" "$DOTFILES_DIR/codex/hooks/install_hooks.py" \
    "$DOTFILES_DIR/codex/hooks.json" "$HOME/.codex/hooks.json"; then
    echo "  Warning: Codex hooks were not updated; continuing installation" >&2
fi
mkdir -p "$HOME/.codex/rules"
for rule in "$DOTFILES_DIR"/codex/rules/*.rules; do
    [ -f "$rule" ] || continue
    dest="$HOME/.codex/rules/$(basename "$rule")"
    if [[ "$rule" == */clawd-vm.rules ]]; then
        # Keep exact command paths: Codex rules do not expand shell variables.
        rendered="$(mktemp "$HOME/.codex/rules/.render.XXXXXX")"
        "$DOTFILES_PYTHON" - "$rule" "$rendered" <<'PYCODE'
import json
from pathlib import Path
import sys

source, target = map(Path, sys.argv[1:])
home = json.dumps(str(Path.home()), ensure_ascii=False)[1:-1]
target.write_text(source.read_text().replace("@HOME@", home))
PYCODE
        backup_and_copy "$rendered" "$dest"
        rm "$rendered"
    else
        backup_and_link "$rule" "$dest"
    fi
done
# NOTE: codex/skills/.system was removed from the repo — codex-cli manages and
# updates its own system skills under ~/.codex/skills/.system; vendoring a
# snapshot here only re-installs stale copies over the live ones.
# Grok discovers shared skills through ~/.claude/skills. Current Codex releases
# use ~/.agents/skills, while ~/.codex/skills remains a compatibility path.
DOTFILES_BACKUP_DIR="$BACKUP_DIR" "$DOTFILES_DIR/scripts/sync-skills.sh"
echo ""

# -----------------------------------------------------------------------------
# Grok CLI sandbox profiles
# -----------------------------------------------------------------------------
echo "[10/11] Installing Grok CLI sandbox profiles..."
mkdir -p "$HOME/.grok"
# Copy, not symlink: Grok CLI's bwrap-based sandbox on Linux refuses a
# symlinked sandbox.toml ("hook source path contains a symlink component
# (retargetable)") and hard-fails startup — discovered 2026-09-22 when this
# broke clawd-vm's gu-log Tribunal loop for ~22h after a fresh install.sh run
# turned a pre-existing real file into a symlink. Re-run ./install.sh after
# editing dotfiles/grok/sandbox.toml to pick up changes.
backup_and_copy "$DOTFILES_DIR/grok/sandbox.toml" "$HOME/.grok/sandbox.toml"
echo ""

# -----------------------------------------------------------------------------
# Git hooks (for dotfiles repo itself)
# -----------------------------------------------------------------------------
echo "[11/11] Installing git hooks..."
GIT_COMMON_DIR="$(git -C "$DOTFILES_DIR" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
if [ -e "$DOTFILES_DIR/.git" ] && [ -n "$GIT_COMMON_DIR" ] && [ -d "$GIT_COMMON_DIR" ]; then
    mkdir -p "$GIT_COMMON_DIR/hooks"
    backup_and_link "$DOTFILES_DIR/hooks/pre-commit" "$GIT_COMMON_DIR/hooks/pre-commit"
else
    echo "  Not a git repo, skipping hooks."
fi
echo ""

# -----------------------------------------------------------------------------
# Copy templates (these are NOT symlinked, they're starting points)
# -----------------------------------------------------------------------------
echo "=========================================="
echo "  Templates"
echo "=========================================="
echo ""
ensure_secrets() {
    local secrets_path="$HOME/.secrets"
    local index="$secrets_path/index.sh"

    if [ -L "$secrets_path" ] || [ -f "$secrets_path" ]; then
        echo "~/.secrets file or symlink already exists, leaving untouched."
        return 0
    fi
    if [ ! -d "$secrets_path" ]; then
        mkdir -m 700 "$secrets_path"
    fi
    # An existing index (including a broken symlink) belongs to the user.
    if [ -L "$index" ] || [ -f "$index" ]; then
        echo "~/.secrets/index.sh already exists, leaving untouched."
        return 0
    fi
    if [ -e "$index" ]; then
        echo "Warning: ~/.secrets/index.sh is not a file; skipping secrets setup and leaving it untouched." >&2
        return 0
    fi
    (umask 077; cp "$DOTFILES_DIR/templates/.secrets.template" "$index")
    chmod 600 "$index"
    echo "Created ~/.secrets/index.sh from template"
    echo "  -> Edit ~/.secrets/index.sh to add your API keys."
}
ensure_secrets

# .aliases.local is symlinked (but gitignored) so CC can edit it in sandbox mode
if [ ! -f "$DOTFILES_DIR/bash/.aliases.local" ]; then
    cp "$DOTFILES_DIR/templates/.aliases.local.template" "$DOTFILES_DIR/bash/.aliases.local"
    echo "Created bash/.aliases.local from template"
fi
backup_and_link "$DOTFILES_DIR/bash/.aliases.local" "$HOME/.aliases.local"
echo "  -> Add your machine-specific aliases here!"
echo ""

# -----------------------------------------------------------------------------
# Postcondition: no dangling agent/skill links may survive an install run
# -----------------------------------------------------------------------------
DANGLING=0
for dir in "$HOME/.claude/skills" "$HOME/.claude/commands" "$HOME/.codex/skills" "$HOME/.agents/skills"; do
    [ -d "$dir" ] || continue
    while IFS= read -r link; do
        echo "  WARNING: dangling symlink: $link -> $(readlink "$link")" >&2
        DANGLING=$((DANGLING + 1))
    done < <(find "$dir" -maxdepth 1 -type l ! -exec test -e {} \; -print)
done
if [ "$DANGLING" -gt 0 ]; then
    echo "  [!] $DANGLING dangling link(s) found — fix before relying on skills." >&2
    echo "  Installation FAILED the postcondition check." >&2
    exit 1
fi

# -----------------------------------------------------------------------------
# Done!
# -----------------------------------------------------------------------------
echo "=========================================="
echo "  Installation Complete!"
echo "=========================================="
echo ""
if [ -d "$BACKUP_DIR" ]; then
    echo "Backups saved to: $BACKUP_DIR"
    echo ""
fi
echo "Next steps:"
echo "  1. Edit ~/.secrets/ (index.sh and provider files) to add your API keys"
echo "  2. Edit ~/.aliases.local for machine-specific shortcuts"
echo "  3. Run: source ~/.zshrc (or source ~/.bash_profile for bash)"
echo "  4. New Mac: ./macos/defaults.sh (Rectangle + macOS keyboard shortcuts)"
echo ""
echo "Enjoy your new setup! (◕‿◕)"
echo ""
