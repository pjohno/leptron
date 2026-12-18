# LEPTRON_COMPLETION=1
_leptron_complete() {
    local item i prefix=""
    local -a request=()
    for ((i=1; i<=COMP_CWORD; i++)); do
        if [[ ${COMP_WORDS[i]} == = && ${COMP_WORDS[i-1]} == --* ]]; then
            ((i==COMP_CWORD)) && request+=("")
            continue
        fi
        # Bash splits KIND=FILE at '='. Ask for the full value, but
        # Readline replaces only the filename after the separator.
        if (( ${#request[@]} >= 2 )) && [[ ${COMP_WORDS[i]} == = && ${request[-2]} == --artwork ]]; then
            prefix="${request[-1]}="
            if ((i < COMP_CWORD)); then
                ((++i))
                request[-1]="$prefix${COMP_WORDS[i]}"
            else
                request[-1]=$prefix
            fi
            continue
        fi
        prefix=""
        request+=("${COMP_WORDS[i]}")
    done
    COMPREPLY=()
    while IFS= read -r item; do COMPREPLY+=("${item#"$prefix"}"); done < <(command leptron __complete --shell=bash "${request[@]}" 2>/dev/null)
    if (( ${#request[@]} >= 2 )) && [[ ${request[-2]} == --artwork && ${request[-1]} != *=* ]]; then
        compopt -o nospace 2>/dev/null || :
    else
        compopt -o filenames 2>/dev/null || :
    fi
}
complete -F _leptron_complete leptron
