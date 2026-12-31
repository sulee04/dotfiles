# Personal dotfiles

Linux x86-64 and ARM64 setup for Neovim, Yazi (`yazi` and `ya`), Zellij, Lazygit, GitHub CLI (`gh`), ripgrep (`rg`), Codex (`codex`), Claude Code (`claude`), Zsh with Oh My Zsh and Powerlevel10k, and GNU Stow. Stow manages your Neovim, Yazi, Zellij, Codex, and Zsh settings.

## Set up a machine

```sh
git clone <your-dotfiles-repository-url> ~/dotfiles
cd ~/dotfiles
./install.sh
```

Open a new shell afterward. The script works from any directory; you can clone somewhere other than `~/dotfiles`.

Requires Python 3.9+, Git, Perl, make, tar, unzip, curl, Zsh, bash-completion, and CA certificates. Missing prerequisites are installed automatically through apt/sudo on Debian and Ubuntu (sudo may request your password). Other Linux distributions need these prerequisites installed first. Git is needed to clone. Neovim's official binary also needs a compatible glibc; Ubuntu 24.04 is suitable.

Missing tools are downloaded from official stable releases into `~/.local/opt/dotfiles` and linked from `~/.local/bin`. Stow is built from its official source release. Existing installed tools are retained by `install.sh`, except Neovim older than 0.12 (required by the pinned nvim-treesitter), which gets a newer release in `~/.local/bin` while the system copy is left in place. Setup stops with an error if Neovim fails to restore plugins or install parsers. GitHub asset SHA-256 digests are verified when provided; downloads use HTTPS. Internet access is needed for downloads and plugin restoration.

Ruff is installed for Python formatting in Neovim (`Space c f`). BasedPyright is
installed once per user with `uv tool install basedpyright`, so projects do not
need their own language-server installation. The installer adds uv when needed;
`update.sh` upgrades BasedPyright. Formatting is manual; Ruff linting is disabled.

Conflicting config files, directories, and symlinks are backed up under `~/.local/share/dotfiles-backups/<timestamp>/`. Unrelated config files stay in place. A config parent directory linking outside this repository must be relocated before setup. Repeating setup is safe. `~/.bashrc` gains `~/.local/bin` on PATH, with a backup before editing. `~/.zshrc` is replaced by a link to this repository's version; an existing one is backed up. The global Git `user.name` and `user.email` are set from `GIT_IDENTITY` in `scripts/setup.py` if unset; change those values if you fork this repository.

Neovim plugins are restored using the tracked `lazy-lock.json`. Codex is installed from its official GitHub release using the same download and checksum handling as the other release tools. Claude Code uses its official native installer with the stable channel and manages its own files under `~/.local/share/claude` and launcher in `~/.local/bin`. Neither requires Node.js. Existing commands on PATH are skipped during installation; `update.sh` refreshes both. Claude Code also supports automatic updates through its native installer. Run `codex` and `claude` after setup to sign in; authentication remains local to each machine. Credentials, sessions, databases, caches, and editor data are excluded. Optional preview tools, clipboard providers, fonts, language servers, and terminal colors are configured separately.

## Update

```sh
./update.sh                     # fast-forward Git, update stable tools, restore plugins
./update.sh --no-pull           # use this checkout without pulling
```

Pulling requires a clean checkout and uses `git pull --ff-only`. Without an upstream, the script updates tools and applies local configs. Binary launchers are backed up before replacement; older version directories remain available.

Plugins remain pinned to the lockfile. To deliberately upgrade plugins, run `:Lazy update` in Neovim and commit the changed lockfile.

```sh
./install.sh --dry-run                        # plan without downloads or changes
./install.sh --configs-only --skip-plugins    # configs only, requires Stow
./install.sh --skip-plugins                   # skip restoring plugins
./update.sh --dry-run                         # preview without Git pull
```

## Stow packages

| Package | Home paths |
| --- | --- |
| `vim` | `.config/nvim/` (Neovim, rather than traditional Vim) |
| `yazi` | `.config/yazi/yazi.toml`, `.local/bin/nvim-yazi-editor` |
| `zellij` | `.config/zellij/config.kdl` |
| `codex` | `.codex/themes/nord-muted.tmTheme` (Stow); `.codex/config.toml` (merged from `codex/config.toml` to keep local `[projects.*]` and `[hooks.state.*]` out of Git) |
| `lazygit` | `.config/lazygit/config.yml` |
| `shell` | `.config/shell/gh-completion.{bash,zsh}`, `.config/shell/zellij-completion.{bash,zsh}`, `.config/shell/editor-aliases.sh` |
| `zsh` | `.zshrc` |

Yazi's package uses relative links to the integration files in the Neovim package, keeping one source that survives cloning.

```sh
cd ~/dotfiles
stow --target="$HOME" --simulate --restow vim yazi zellij codex lazygit shell zsh
stow --target="$HOME" --restow vim yazi zellij codex lazygit shell zsh
stow --target="$HOME" --delete vim yazi zellij codex lazygit shell zsh
```

Deleting links retains repository files. To restore an original config, remove its Stow link and move the corresponding backup to its original path. `.stowrc` defaults to the repository's parent; scripts always pass the home target explicitly.

## Repository

This is one Git repository. Neovim's previous Git history was preserved at `~/.local/share/dotfiles-backups/20261008T183339Z/nvim-git-history`. Its config files, lockfile, and uncommitted work are included here. No remote has been created or published. Create a repository on your Git host, then:

```sh
git remote add origin <your-dotfiles-repository-url>
git push -u origin main
```

## Checks and sources

```sh
python3 -m unittest discover -s tests -v
bash -n install.sh update.sh
```

Official sources: [Neovim installation](https://github.com/neovim/neovim/blob/master/INSTALL.md), [Yazi releases](https://github.com/sxyazi/yazi/releases), [Zellij releases](https://github.com/zellij-org/zellij/releases), [GNU Stow](https://www.gnu.org/software/stow/).

Yazi includes Git status indicators and **g, then i** to open Lazygit; **q** returns
to Yazi. Both use Nord. The Git plugin is bundled at a fixed revision. See
[yazi/README.md](yazi/README.md) for markers and controls.

GitHub CLI (`gh`) is installed when missing and updated to the latest stable
release by `update.sh`, on Linux x86-64 and ARM64. After setup, run
`gh auth login` to connect your GitHub account. Authentication stays on each
machine and is not included in dotfiles.

`gh` and `zellij` Tab completions (including dynamic Zellij session-name completion) are enabled for Bash and Zsh.
Open a new shell, or source `~/.config/shell/gh-completion.bash` and `~/.config/shell/zellij-completion.bash` in Bash
to enable them immediately. Completions are loaded from the installed binaries and
stay current after updates. Bash requires the `bash-completion` package,
installed automatically through apt on Debian/Ubuntu when missing.

## Zsh

`install.sh` installs [Oh My Zsh](https://github.com/ohmyzsh/ohmyzsh) into `~/.oh-my-zsh`
with the [Powerlevel10k](https://github.com/romkatv/powerlevel10k) theme, links
`~/.zshrc`, and runs `chsh` to make Zsh the login shell (this may ask for your
password; log out and back in afterward). `update.sh` updates both, so Oh My Zsh's
own update prompt is disabled. `--configs-only` only links `~/.zshrc`.

The first interactive Zsh starts the Powerlevel10k wizard, which saves the prompt
style to `~/.p10k.zsh`; rerun it with `p10k configure`. Its icons need a
[Nerd Font](https://github.com/romkatv/powerlevel10k#fonts) in your terminal.
Put machine-specific settings in `~/.zshrc.local`, which is not tracked.

## Neovim/Yazi shell functions (Bash and Zsh)

```sh
nvim-server                 # Prints the socket path for the current directory
# In a second terminal or Zellij pane, cd to the same directory:
yazi-nvim                   # Connects to that directory's Neovim
```

Both accept normal command arguments, e.g. `nvim-server file.txt` or
`yazi-nvim ~/projects`. Both compute the same fixed socket under
`/tmp/nvim-<uid>/` from the current physical directory path, using a sanitized,
shortened path and its checksum. Symlink paths to the same directory share a
socket. Start one server per directory before using `yazi-nvim` in that directory.
Yazi arguments control its browsing location; the socket is always selected from
the shell's current directory. Normal Neovim exit removes the socket; a crash may
leave it behind. Normal `nvim` and
`yazi` commands still work. Open a new shell, or source
`~/.config/shell/editor-aliases.sh`, to load the functions immediately.
