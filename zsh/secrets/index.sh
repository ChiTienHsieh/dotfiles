#!/usr/bin/env zsh
# Load the private index (or legacy file) before any optional readers.
if [ -f "$HOME/.secrets/index.sh" ]; then
    source "$HOME/.secrets/index.sh"
elif [ -f "$HOME/.secrets" ]; then
    source "$HOME/.secrets"
fi

# Older indexes omit the list. An explicit empty list disables all readers.
# Only load fixed paths in this checkout, never a script named by the list.
if [[ " ${DOTFILES_ZSH_PROVIDERS-claude-code} " == *" claude-code "* ]]; then
    source "${${(%):-%x}:A:h}/claude-code.zsh"
fi
