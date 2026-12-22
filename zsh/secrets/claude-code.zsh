#!/usr/bin/env zsh
# Read the optional Claude Code export as data, never as shell code.
() {
    emulate -L zsh
    unsetopt xtrace
    [[ -z ${CLAUDE_CODE_OAUTH_TOKEN-} ]] || return 0

    # Owned directory and readable regular file, no links or group/other writes.
    local -a dirs=( "$HOME/.secrets"(N/Uf:go-w:) )
    (( $#dirs )) || return 0
    local -a files=( "$dirs[1]/claude-code-oauth-token.sh"(N.Urf:go-w:) )
    (( $#files )) || return 0

    local line token='' MATCH MBEGIN MEND
    local -a match mbegin mend
    local value='[A-Za-z0-9._~+/=-]+'
    local assignment="^[[:blank:]]*export[[:blank:]]+CLAUDE_CODE_OAUTH_TOKEN=($value|'$value'|\"$value\")([[:blank:]]+#.*)?[[:blank:]]*$"
    while IFS= read -r line || [[ -n $line ]]; do
        line=${line%$'\r'}
        [[ $line =~ '^[[:blank:]]*(#.*)?$' ]] && continue
        [[ -z $token && $line =~ $assignment ]] || return 0
        token=${(Q)match[1]}
    done < "$files[1]"
    [[ -z $token ]] || export CLAUDE_CODE_OAUTH_TOKEN="$token"
}
