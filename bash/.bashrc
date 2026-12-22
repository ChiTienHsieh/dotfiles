# =============================================================================
# .bashrc - Non-login shell configuration
# =============================================================================
# This file is sourced by .bash_profile, so it runs for both login and
# non-login shells. Keep it lightweight!

# Source aliases (enables subshells to use aliases - critical for AI tools!)
[ -f ~/.aliases ] && source ~/.aliases

# fzf - fuzzy finder (Ctrl+R for history, Ctrl+T for files, **<TAB> for completion)
[ -f ~/.fzf.bash ] && source ~/.fzf.bash

# zoxide - smarter cd command
# Don't use --cmd cd; define our own cd with fallback for CC sandbox compatibility
if command -v zoxide &>/dev/null; then
    eval "$(zoxide init bash)"  # Creates __zoxide_z, z, zi (but not cd)
fi

# Never fuzzy-match an explicit path, option or local entry, even if cd fails.
cd() {
    if [[ -z ${1-} || $1 == -* || "$*" == */* ]] ||
       [[ $# == 1 && ( -e $1 || -L $1 ) ]] ||
       ! declare -F __zoxide_z >/dev/null; then
        builtin cd "$@"
    elif (( $# > 1 )); then
        __zoxide_z "$@"
    else
        # A bare name can be a keyword. On a miss, report the missing name.
        __zoxide_z "$1" 2>/dev/null || builtin cd "$1"
    fi
}

# Default editor
export EDITOR="nvim"

# Suppress Node.js experimental warnings (CommonJS/ESM compat noise)
export NODE_NO_WARNINGS=1

# Bun - fast JavaScript runtime
export BUN_INSTALL="$HOME/.bun"
export PATH="$BUN_INSTALL/bin:$PATH"

# rustup (only if installed)
[ -f "$HOME/.cargo/env" ] && . "$HOME/.cargo/env"
