#!/usr/bin/env python3
"""Install Linux release binaries and apply this repository with GNU Stow."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import pwd
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request

REPO = Path(__file__).resolve().parents[1]
PACKAGES = ('vim', 'zellij', 'codex', 'yazi', 'lazygit', 'shell', 'zsh')
GIT_IDENTITY = {'user.name': 'Seunguk Lee', 'user.email': 'sulee04@kaist.ac.kr'}
NON_STOW = {
    'codex': frozenset({'config.toml', 'THEME.md'}),
    'yazi': frozenset({'README.md'}),
}
# The pinned nvim-treesitter main branch requires Neovim 0.12 or later.
NVIM_MIN = (0, 12)
TREESITTER_PARSERS = ('ocaml', 'ocaml_interface', 'python', 'rust', 'javascript', 'html', 'css')
_TOML_SECTION_RE = re.compile(r'^\s*(\[[^\]]+\])\s*(?:#.*)?$')
_TOML_KEY_RE = re.compile(r'^\s*("(?:[^"\\]|\\.)*"|\'[^\']*\'|[A-Za-z0-9_.-]+)\s*=')


def _parse_toml_sections(text):
    """Split a TOML document into an ordered list of [header, lines] sections."""
    sections = []
    current_header = None
    current_lines = []
    for line in text.splitlines():
        match = _TOML_SECTION_RE.match(line)
        if match:
            if current_header is not None or current_lines:
                sections.append([current_header, current_lines])
            current_header = match.group(1)
            current_lines = []
        else:
            current_lines.append(line)
    if current_header is not None or current_lines:
        sections.append([current_header, current_lines])
    return sections


def merge_toml(existing_text, template_text):
    """Merge shared keys/sections from template_text into existing_text.

    Preserves machine-local sections (e.g. [projects.*], [hooks.state.*]) and
    unrelated keys in shared sections while upserting keys from template_text.
    """
    existing = _parse_toml_sections(existing_text)
    template = _parse_toml_sections(template_text)
    if not existing:
        return template_text if template_text.endswith('\n') else template_text + '\n'

    by_header = {header: lines for header, lines in existing}
    for header, tmpl_lines in template:
        entries = []
        for line in tmpl_lines:
            match = _TOML_KEY_RE.match(line)
            if match:
                entries.append((match.group(1), line))
        if not entries:
            continue
        if header in by_header:
            lines = by_header[header]
            for key, raw_line in entries:
                replaced = False
                for idx, line in enumerate(lines):
                    match = _TOML_KEY_RE.match(line)
                    if match and match.group(1) == key:
                        lines[idx] = raw_line
                        replaced = True
                        break
                if not replaced:
                    insert_at = len(lines)
                    while insert_at > 0 and not lines[insert_at - 1].strip():
                        insert_at -= 1
                    lines.insert(insert_at, raw_line)
        else:
            new_lines = [raw_line for _, raw_line in entries]
            if header is None:
                existing.insert(0, [None, new_lines])
            else:
                existing.append([header, new_lines])
            by_header[header] = new_lines

    out = []
    for idx, (header, lines) in enumerate(existing):
        trimmed = list(lines)
        while trimmed and not trimmed[0].strip():
            trimmed.pop(0)
        while trimmed and not trimmed[-1].strip():
            trimmed.pop()
        if idx > 0 and out and out[-1] != '':
            out.append('')
        if header is not None:
            out.append(header)
        out.extend(trimmed)
    return '\n'.join(out) + '\n'


def run(*args, cwd=None):
    subprocess.run([str(a) for a in args], cwd=cwd, check=True)


def nvim_version():
    """Return the (major, minor) version of the nvim on PATH, or None."""
    nvim = shutil.which('nvim')
    if not nvim:
        return None
    try:
        output = subprocess.run([nvim, '--version'], capture_output=True, text=True,
                                timeout=30, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.match(r'NVIM v(\d+)\.(\d+)', output)
    return (int(match[1]), int(match[2])) if match else None


def nvim_lua(code):
    """Run Lua in headless Neovim, exiting non-zero on startup or command errors.

    Headless Neovim exits 0 even when init.lua or a +command fails, so failures
    are detected through v:errmsg and pcall and reported with :cquit.
    """
    script = (
        'local function fail(message) io.stderr:write(tostring(message), "\\n") vim.cmd("cquit 1") end '
        'if vim.v.errmsg ~= "" then fail("Neovim startup failed: " .. vim.v.errmsg) end '
        f'local ok, err = pcall(function() {code} end) '
        'if not ok then fail(err) end'
    )
    run('nvim', '--headless', f'+lua {script}', '+qa')


def fetch(url, output=None):
    request = urllib.request.Request(url, headers={'User-Agent': 'personal-dotfiles-setup'})
    with urllib.request.urlopen(request, timeout=120) as response:
        if output:
            with output.open('wb') as stream:
                shutil.copyfileobj(response, stream)
        else:
            return response.read()


class Setup:
    def __init__(self, args):
        self.args = args
        self.home = Path.home()
        self.local = self.home / '.local'
        self.bin = self.local / 'bin'
        self.backups = self.local / 'share/dotfiles-backups' / datetime.datetime.now(
            datetime.timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
        self.replaced = []

    def backup(self, path):
        if path.exists() or path.is_symlink():
            target = self.backups / path.relative_to(self.home)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(path), str(target))
            self.replaced.append((path, target))
            print(f'Backed up {path} to {target}', flush=True)

    def link(self, target, source):
        if target.is_symlink() and target.resolve() == source.resolve():
            return
        self.backup(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(source)

    def release(self, name, repository, asset, binaries):
        data = json.loads(fetch(f'https://api.github.com/repos/{repository}/releases/latest'))
        tag = data['tag_name']
        if not re.fullmatch(r'[\w.\-]+', tag):
            raise RuntimeError(f'Unexpected release tag: {tag}')
        asset = asset.format(version=tag.removeprefix('v'))
        entry = next((a for a in data['assets'] if a['name'] == asset), None)
        if not entry:
            raise RuntimeError(f'{repository} {tag} has no asset {asset}')
        dest = self.local / 'opt/dotfiles' / f'{name}-{tag}-{platform.machine()}'
        marker = dest / '.complete'
        if not marker.exists():
            with tempfile.TemporaryDirectory(prefix='dotfiles-download-') as temp:
                temp = Path(temp)
                archive = temp / asset
                print(f'Downloading {name} {tag}', flush=True)
                fetch(entry['browser_download_url'], archive)
                digest = entry.get('digest')
                if digest and digest.startswith('sha256:'):
                    with archive.open('rb') as stream:
                        checksum = hashlib.sha256()
                        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                            checksum.update(chunk)
                    if checksum.hexdigest() != digest.split(':', 1)[1]:
                        raise RuntimeError(f'Checksum mismatch: {asset}')
                extract = temp / 'extract'
                extract.mkdir()
                if asset.endswith('.zip'):
                    run('unzip', '-q', archive, '-d', extract)
                else:
                    run('tar', '-xzf', archive, '-C', extract)
                roots = list(extract.iterdir())
                source = roots[0] if len(roots) == 1 and roots[0].is_dir() else extract
                for executable, relative in binaries.items():
                    run(source / relative, '--version')
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists():
                    self.backup(dest)
                shutil.move(str(source), str(dest))
                marker.touch()
        for executable, relative in binaries.items():
            self.link(self.bin / executable, dest / relative)

    def claude(self):
        if not (shutil.which('curl') or shutil.which('wget')):
            raise RuntimeError('Claude Code installation requires curl or wget')
        with tempfile.TemporaryDirectory(prefix='dotfiles-claude-') as temp:
            installer = Path(temp) / 'install.sh'
            fetch('https://claude.ai/install.sh', installer)
            run('bash', installer, 'stable')
        run(self.bin / 'claude', '--version')

    def stow(self):
        # GNU publishes its current stable source as stow-latest.tar.gz.
        with tempfile.TemporaryDirectory(prefix='dotfiles-stow-') as temp:
            temp = Path(temp)
            archive = temp / 'stow.tar.gz'
            fetch('https://ftp.gnu.org/gnu/stow/stow-latest.tar.gz', archive)
            run('tar', '-xzf', archive, '-C', temp)
            sources = list(temp.glob('stow-*/configure'))
            if len(sources) != 1:
                raise RuntimeError('Unexpected GNU Stow archive layout')
            source = sources[0].parent
            dest = self.local / 'opt/dotfiles' / source.name
            if not (dest / '.complete').exists():
                if dest.exists():
                    self.backup(dest)
                dest.parent.mkdir(parents=True, exist_ok=True)
                run(source / 'configure', f'--prefix={dest}', cwd=source)
                run('make', cwd=source)
                run('make', 'install', cwd=source)
                run(dest / 'bin/stow', '--version')
                (dest / '.complete').touch()
            self.link(self.bin / 'stow', dest / 'bin/stow')

    def configs(self):
        stow = shutil.which('stow')
        if not stow:
            raise RuntimeError('GNU Stow is required; run install.sh without --configs-only')
        # Back up only conflicting package leaves, retaining unrelated config files.
        saved = len(self.replaced)
        created = []
        try:
            for package in PACKAGES:
                root = REPO / package
                for source in list(root.rglob('*')):
                    if '.git' in source.relative_to(root).parts or source.name == '.stow-local-ignore':
                        continue
                    rel = source.relative_to(root).as_posix()
                    if rel in NON_STOW.get(package, ()):
                        stale = self.home / rel
                        if stale.is_symlink() and stale.resolve() == source.resolve():
                            stale.unlink()
                        continue
                    if source.is_dir() and not source.is_symlink():
                        continue
                    target = self.home / source.relative_to(root)
                    # Refuse a parent symlink into an unrelated directory.
                    for parent in reversed(target.parents):
                        if parent == self.home or self.home not in parent.parents:
                            continue
                        if parent.is_symlink() and not parent.resolve().is_relative_to(REPO):
                            raise RuntimeError(f'Config parent {parent} links outside this repository; relocate it before setup')
                    if target.exists() or target.is_symlink():
                        if target.resolve() == source.resolve():
                            if target.parent.resolve() == source.parent.resolve() or not target.is_symlink() or os.readlink(target) == os.path.relpath(source, target.parent):
                                continue
                        self.backup(target)
                    created.append(target)
            run(stow, '--dir', REPO, '--target', self.home, '--no-folding', '--simulate', '--restow', *PACKAGES, cwd=REPO)
            run(stow, '--dir', REPO, '--target', self.home, '--no-folding', '--restow', *PACKAGES, cwd=REPO)
        except Exception:
            for target in reversed(created):
                if target.is_symlink():
                    target.unlink()
            for original, backup in reversed(self.replaced[saved:]):
                if original.is_dir() and not original.is_symlink():
                    original.rmdir()
                original.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(backup), str(original))
            raise
        self.sync_codex_config()

    def sync_codex_config(self):
        template_path = REPO / 'codex/config.toml'
        if not template_path.exists():
            return
        template = template_path.read_text()
        target = self.home / '.codex/config.toml'
        was_symlink = target.is_symlink()
        existing = target.read_text() if target.exists() else ''
        merged = merge_toml(existing, template)
        if not was_symlink and target.exists() and merged == existing:
            return
        if was_symlink:
            if target.exists() and target.resolve().is_relative_to(REPO):
                target.unlink()
            else:
                self.backup(target)
        elif target.exists():
            backup = self.backups / target.relative_to(self.home)
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(merged)

    def bashrc(self):
        """Append missing dotfiles blocks to ~/.bashrc. Zsh uses the tracked zsh/.zshrc."""
        rc = self.home / '.bashrc'
        original = content = rc.read_text() if rc.exists() else ''
        marker = '# Dotfiles: user-local tools'
        if marker not in content and '"$HOME/.local/bin:$PATH"' not in content:
            content += f'\n{marker}\nexport PATH="$HOME/.local/bin:$PATH"\n'
        for marker, name in (('# Dotfiles: gh completion', 'gh-completion.bash'),
                             ('# Dotfiles: zellij completion', 'zellij-completion.bash'),
                             ('# Dotfiles: shared Neovim/Yazi aliases', 'editor-aliases.sh')):
            if marker not in content:
                script = f'"$HOME/.config/shell/{name}"'
                content += f'\n{marker}\n[ ! -r {script} ] || . {script}\n'
        if content == original:
            return
        if rc.exists():
            backup = self.backups / rc.relative_to(self.home)
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(rc, backup)
        with rc.open('a') as stream:
            stream.write(content[len(original):])

    def git_identity(self):
        """Set the global Git author, keeping any value this machine already has."""
        for key, value in GIT_IDENTITY.items():
            current = subprocess.run(['git', 'config', '--global', '--get', key], capture_output=True)
            if current.returncode == 1:  # 1 means unset; other failures should not trigger a write.
                run('git', 'config', '--global', key, value)
                print(f'Set Git {key} to {value}', flush=True)

    def zsh(self):
        """Install Oh My Zsh and Powerlevel10k, then make Zsh the login shell."""
        omz = self.home / '.oh-my-zsh'
        theme = omz / 'custom/themes/powerlevel10k'
        if not (omz / 'oh-my-zsh.sh').exists():
            with tempfile.TemporaryDirectory(prefix='dotfiles-omz-') as temp:
                installer = Path(temp) / 'install.sh'
                fetch('https://raw.githubusercontent.com/ohmyzsh/ohmyzsh/master/tools/install.sh', installer)
                # --keep-zshrc: ~/.zshrc is already the Stow link to this repository.
                run('env', '-u', 'ZDOTDIR', f'ZSH={omz}', 'sh', installer, '--unattended', '--keep-zshrc')
        elif self.args.update:
            run('git', '-C', omz, 'pull', '--ff-only')
        if not theme.exists():
            run('git', 'clone', '--depth=1', 'https://github.com/romkatv/powerlevel10k.git', theme)
        elif self.args.update:
            run('git', '-C', theme, 'pull', '--ff-only')
        if not self.args.update:
            self.login_shell()

    def login_shell(self):
        user = pwd.getpwuid(os.getuid())
        if Path(user.pw_shell).name == 'zsh':
            return
        command = ('chsh', '-s', shutil.which('zsh') or '/bin/zsh')
        if sys.stdin.isatty():
            print('Changing your login shell to Zsh (may ask for your password).', flush=True)
            try:
                run(*command)
                return
            except (OSError, subprocess.CalledProcessError):
                pass
        print(f'Login shell is still {user.pw_shell}. To change it, run: {" ".join(command)}', flush=True)

    def main(self):
        if platform.system() != 'Linux':
            raise RuntimeError('This installer supports Linux; see README for prerequisites')
        arch = {'x86_64': 'x86_64', 'aarch64': 'aarch64', 'arm64': 'aarch64'}.get(platform.machine())
        if not arch:
            raise RuntimeError(f'Unsupported architecture: {platform.machine()}')
        if self.args.dry_run:
            print(f'Repository: {REPO}\nTarget: {self.home}\nArchitecture: {arch}')
            print('Would install stable Neovim, Yazi + ya, Zellij, Lazygit, GitHub CLI (gh), ripgrep (rg), Codex, Claude Code, Tree-sitter CLI, GNU Stow (unless --configs-only).')
            print('Would install Ruff and BasedPyright for Python support (unless --configs-only).')
            print('Would back up config conflicts, Stow: ' + ', '.join(PACKAGES))
            print('Would merge shared Codex settings into ~/.codex/config.toml while preserving local state.')
            print('Would enable gh and zellij completions in Bash and Zsh.')
            print('Would set the global Git user.name and user.email if unset.')
            print('Would install Oh My Zsh and Powerlevel10k, and make Zsh the login shell (unless --configs-only).')
            print('Would enable nvim-server and yazi-nvim shell aliases.')
            print('Would restore locked Neovim plugins' if not self.args.skip_plugins else 'Plugin restore skipped')
            return
        self.bin.mkdir(parents=True, exist_ok=True)
        os.environ['PATH'] = str(self.bin) + os.pathsep + os.environ.get('PATH', '')
        if not self.args.configs_only:
            # Install preserves existing tools. Update resolves current stable releases.
            current = nvim_version()
            if self.args.update or current is None or current < NVIM_MIN:
                if current is not None and current < NVIM_MIN:
                    print(f'Found Neovim {current[0]}.{current[1]} on PATH; installing a newer stable release '
                          f'(requires {NVIM_MIN[0]}.{NVIM_MIN[1]}+).')
                nvarch = 'arm64' if arch == 'aarch64' else arch
                self.release('nvim', 'neovim/neovim', f'nvim-linux-{nvarch}.tar.gz', {'nvim': 'bin/nvim'})
            if self.args.update or not all(shutil.which(x) for x in ('yazi', 'ya')):
                self.release('yazi', 'sxyazi/yazi', f'yazi-{arch}-unknown-linux-musl.zip', {'yazi': 'yazi', 'ya': 'ya'})
            if self.args.update or not shutil.which('zellij'):
                self.release('zellij', 'zellij-org/zellij', f'zellij-{arch}-unknown-linux-musl.tar.gz', {'zellij': 'zellij'})
            if self.args.update or not shutil.which('lazygit'):
                lgarch = 'arm64' if arch == 'aarch64' else arch
                self.release('lazygit', 'jesseduffield/lazygit', f'lazygit_{{version}}_linux_{lgarch}.tar.gz', {'lazygit': 'lazygit'})
            if self.args.update or not shutil.which('gh'):
                gharch = 'amd64' if arch == 'x86_64' else 'arm64'
                self.release('gh', 'cli/cli', f'gh_{{version}}_linux_{gharch}.tar.gz', {'gh': 'bin/gh'})
            if self.args.update or not (self.bin / 'rg').exists():
                self.release('ripgrep', 'BurntSushi/ripgrep',
                             f'ripgrep-{{version}}-{arch}-unknown-linux-musl.tar.gz', {'rg': 'rg'})
            if self.args.update or not shutil.which('ruff'):
                self.release('ruff', 'astral-sh/ruff', f'ruff-{arch}-unknown-linux-musl.tar.gz', {'ruff': 'ruff'})
            if self.args.update or not shutil.which('basedpyright-langserver'):
                if not shutil.which('uv'):
                    target = f'uv-{arch}-unknown-linux-musl'
                    self.release('uv', 'astral-sh/uv', f'{target}.tar.gz', {'uv': 'uv'})
                command = ['uv', 'tool', 'install']
                if self.args.update:
                    command.append('--upgrade')
                run(*command, 'basedpyright')
            if self.args.update or not shutil.which('tree-sitter'):
                tsarch = 'arm64' if arch == 'aarch64' else 'x64'
                self.release('tree-sitter', 'tree-sitter/tree-sitter',
                             f'tree-sitter-cli-linux-{tsarch}.zip', {'tree-sitter': 'tree-sitter'})
            if self.args.update or not shutil.which('codex'):
                target = f'codex-{arch}-unknown-linux-musl'
                self.release('codex', 'openai/codex', f'{target}.tar.gz', {'codex': target})
            if self.args.update or not shutil.which('claude'):
                self.claude()
            if self.args.update or not shutil.which('stow'):
                self.stow()
        self.configs()
        self.bashrc()
        self.git_identity()
        if not self.args.configs_only:
            self.zsh()
        if not self.args.skip_plugins:
            current = nvim_version()
            if current is None or current < NVIM_MIN:
                found = 'not found' if current is None else f'{current[0]}.{current[1]}'
                raise RuntimeError(f'Neovim {NVIM_MIN[0]}.{NVIM_MIN[1]}+ is required to restore plugins '
                                   f'(found: {found}); run install.sh without --configs-only')
            nvim_lua('vim.cmd("Lazy! restore") '
                     'local missing = {} '
                     'for _, plugin in ipairs(require("lazy").plugins()) do '
                     'if not plugin._.installed then missing[#missing + 1] = plugin.name end end '
                     'assert(#missing == 0, "Plugins failed to restore: " .. table.concat(missing, ", "))')
            parsers = ', '.join(f"'{name}'" for name in TREESITTER_PARSERS)
            nvim_lua(f"assert(require('nvim-treesitter').install({{{parsers}}}):wait(300000), "
                     "'Tree-sitter parser installation failed')")
        print('Setup complete. Open a new shell, or run: export PATH="$HOME/.local/bin:$PATH"')
        if self.backups.exists():
            print(f'Backups: {self.backups}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--update', action='store_true', help='update tools to latest stable releases')
    parser.add_argument('--no-pull', action='store_true', help='update.sh: skip Git pull')
    parser.add_argument('--configs-only', action='store_true', help='apply configs using installed Stow')
    parser.add_argument('--skip-plugins', action='store_true', help='skip restoring locked Neovim plugins')
    parser.add_argument('--dry-run', action='store_true', help='print plan without network or filesystem changes')
    args = parser.parse_args()
    try:
        Setup(args).main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f'Setup failed: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
