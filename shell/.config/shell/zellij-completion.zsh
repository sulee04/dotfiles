# Load completions from the installed zellij without helper aliases, adding
# dynamic session-name completion for session-targeting subcommands/flags.
if command -v zellij >/dev/null 2>&1; then
  if (( ! $+functions[compdef] )); then
    autoload -Uz compinit
    compinit
  fi
  source <(zellij setup --generate-completion zsh | awk '/^function zr \(\)/{exit} {print}')

  _zellij_complete_sessions() {
    local cur="${words[CURRENT]}"
    local prev="${words[CURRENT-1]}"
    local subcmd=""
    local subcmd_idx=0
    local i=2

    while (( i < CURRENT )); do
      case "${words[i]}" in
        -s|--session|-l|--layout|--layout-string|-n|--new-session-with-layout|-c|--config|--config-dir|--data-dir|--max-panes|--server)
          (( i += 2 ))
          continue
          ;;
        -*)
          (( i += 1 ))
          continue
          ;;
        *)
          subcmd="${words[i]}"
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
            while (( i < CURRENT )); do
              case "${words[i]}" in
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
      local -a sessions
      sessions=(${(f)"$(zellij list-sessions --short --no-formatting 2>/dev/null)"})
      if (( ${#sessions} )); then
        _describe -t sessions 'zellij sessions' sessions
      fi
      return 0
    fi

    _zellij "$@"
  }

  compdef _zellij_complete_sessions zellij
fi
