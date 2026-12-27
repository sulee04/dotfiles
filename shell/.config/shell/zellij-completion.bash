# Load completions from the installed zellij without helper aliases, adding
# dynamic session-name completion for session-targeting subcommands/flags.
if command -v zellij >/dev/null 2>&1; then
  eval "$(zellij setup --generate-completion bash | awk '/^function zr \(\)/{exit} {print}')"

  _zellij_complete_sessions() {
    local cur="${COMP_WORDS[COMP_CWORD]}"
    local prev="${COMP_WORDS[COMP_CWORD-1]}"
    local subcmd=""
    local subcmd_idx=0
    local i=1

    while (( i < COMP_CWORD )); do
      case "${COMP_WORDS[i]}" in
        -s|--session|-l|--layout|--layout-string|-n|--new-session-with-layout|-c|--config|--config-dir|--data-dir|--max-panes|--server)
          (( i += 2 ))
          continue
          ;;
        -*)
          (( i += 1 ))
          continue
          ;;
        *)
          subcmd="${COMP_WORDS[i]}"
          subcmd_idx=$i
          break
          ;;
      esac
    done

    local want_session=0
    if [[ -z "$subcmd" ]]; then
      case "$prev" in
        -s|--session)
          want_session=1
          ;;
      esac
    else
      case "$subcmd" in
        attach|a|kill-session|k|delete-session|d|watch|w)
          if [[ "$cur" != -* && "$prev" != "--index" ]]; then
            local has_positional=0
            i=$((subcmd_idx + 1))
            while (( i < COMP_CWORD )); do
              case "${COMP_WORDS[i]}" in
                --index)
                  (( i += 2 ))
                  continue
                  ;;
                -*)
                  (( i += 1 ))
                  continue
                  ;;
                *)
                  has_positional=1
                  break
                  ;;
              esac
            done
            if (( ! has_positional )); then
              want_session=1
            fi
          fi
          ;;
      esac
    fi

    if (( want_session )); then
      local sessions
      sessions="$(zellij list-sessions --short --no-formatting 2>/dev/null)" || return 0
      local IFS=$'\n'
      COMPREPLY=( $(compgen -W "$sessions" -- "$cur") )
      return 0
    fi

    _zellij "$@"
  }

  if [[ "${BASH_VERSINFO[0]}" -eq 4 && "${BASH_VERSINFO[1]}" -ge 4 || "${BASH_VERSINFO[0]}" -gt 4 ]]; then
    complete -F _zellij_complete_sessions -o nosort -o bashdefault -o default zellij
  else
    complete -F _zellij_complete_sessions -o bashdefault -o default zellij
  fi
fi
