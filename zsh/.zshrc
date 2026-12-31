# Managed by dotfiles (zsh/.zshrc). Put machine-specific settings in ~/.zshrc.local.

# Powerlevel10k instant prompt. Anything that prints or reads input must go above this.
if [[ -r "${XDG_CACHE_HOME:-$HOME/.cache}/p10k-instant-prompt-${(%):-%n}.zsh" ]]; then
  source "${XDG_CACHE_HOME:-$HOME/.cache}/p10k-instant-prompt-${(%):-%n}.zsh"
fi

typeset -U path
path=("$HOME/.local/bin" $path)

export ZSH="$HOME/.oh-my-zsh"
ZSH_THEME="powerlevel10k/powerlevel10k"
zstyle ':omz:update' mode disabled  # update.sh updates Oh My Zsh and the theme.
plugins=(git)
[[ ! -r "$ZSH/oh-my-zsh.sh" ]] || source "$ZSH/oh-my-zsh.sh"

# gh/zellij completions and the nvim-server/yazi-nvim functions.
for file in gh-completion.zsh zellij-completion.zsh editor-aliases.sh; do
  [[ ! -r "$HOME/.config/shell/$file" ]] || source "$HOME/.config/shell/$file"
done
unset file

# Prompt style, created by `p10k configure`.
[[ ! -f ~/.p10k.zsh ]] || source ~/.p10k.zsh

[[ ! -r ~/.zshrc.local ]] || source ~/.zshrc.local
