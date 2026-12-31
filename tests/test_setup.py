import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

spec = importlib.util.spec_from_file_location('setup', Path(__file__).resolve().parents[1] / 'scripts/setup.py')
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


@unittest.skipUnless(shutil.which('stow'), 'GNU Stow required')
class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / 'home'
        self.home.mkdir()
        self.repo = Path(self.temp.name) / 'checkout'
        shutil.copytree(setup.REPO, self.repo, symlinks=True,
                        ignore=shutil.ignore_patterns('.git', '__pycache__'))
        env = patch.object(Path, 'home', return_value=self.home)
        env.start()
        self.addCleanup(env.stop)
        repo_patch = patch.object(setup, 'REPO', self.repo)
        repo_patch.start()
        self.addCleanup(repo_patch.stop)
        self.instance = setup.Setup(SimpleNamespace())

    def test_fresh_checkout_and_repeat(self):
        self.instance.configs()
        config = self.home / '.config/yazi/yazi.toml'
        helper = self.home / '.local/bin/nvim-yazi-editor'
        self.assertEqual(config.resolve(), self.repo / 'vim/.config/nvim/integrations/yazi/yazi.toml')
        self.assertTrue(os.access(helper, os.X_OK))
        self.assertTrue((self.home / '.config/nvim/README.md').exists())
        self.instance.configs()
        self.assertFalse(self.instance.backups.exists())

    def test_conflicts_are_backed_up(self):
        config = self.home / '.config/zellij/config.kdl'
        config.parent.mkdir(parents=True)
        config.write_text('old config')
        unrelated = config.parent / 'other.kdl'
        unrelated.write_text('keep me')
        self.instance.configs()
        self.assertEqual((self.instance.backups / '.config/zellij/config.kdl').read_text(), 'old config')
        self.assertEqual(unrelated.read_text(), 'keep me')

    def test_absolute_links_are_replaced(self):
        config = self.home / '.config/yazi/yazi.toml'
        config.parent.mkdir(parents=True)
        config.symlink_to(self.repo / 'vim/.config/nvim/integrations/yazi/yazi.toml')
        self.instance.configs()
        self.assertFalse(os.path.isabs(os.readlink(config)))
        self.assertTrue((self.instance.backups / '.config/yazi/yazi.toml').is_symlink())

    def test_existing_folded_directory_preserves_source_links(self):
        target = self.home / '.config/yazi'
        target.parent.mkdir()
        target.symlink_to(os.path.relpath(self.repo / 'yazi/.config/yazi', target.parent))
        self.instance.configs()
        self.assertTrue((self.repo / 'yazi/.config/yazi/yazi.toml').is_symlink())
        self.assertTrue((target / 'yazi.toml').is_file())

    def test_failure_restores_original_config(self):
        config = self.home / '.codex/themes/nord-muted.tmTheme'
        config.parent.mkdir(parents=True)
        config.write_text('original')
        with patch.object(setup, 'run', side_effect=subprocess.CalledProcessError(1, 'stow')):
            with self.assertRaises(subprocess.CalledProcessError):
                self.instance.configs()
        self.assertEqual(config.read_text(), 'original')

    def test_codex_config_merges_and_preserves_local_state(self):
        config = self.home / '.codex/config.toml'
        config.parent.mkdir(parents=True)
        config.write_text(
            'model = "old-model"\n\n'
            '[projects."/home/user/private-repo"]\n'
            'trust_level = "trusted"\n\n'
            '[tui]\n'
            'theme = "other"\n'
            'screen_reader_detection_done = true\n\n'
            '[hooks.state."/home/user/private-repo/.codex/hooks.json:post_tool_use:0:0"]\n'
            'enabled = true\n'
        )
        self.instance.configs()
        self.assertFalse(config.is_symlink())
        merged = config.read_text()
        self.assertIn('model = "gpt-6.2-sol"', merged)
        self.assertIn('[projects."/home/user/private-repo"]', merged)
        self.assertIn('screen_reader_detection_done = true', merged)
        self.assertIn('theme = "nord-muted"', merged)
        self.assertIn('[hooks.state."/home/user/private-repo/.codex/hooks.json:post_tool_use:0:0"]', merged)
        self.assertIn('max_concurrent_threads_per_session = 64', merged)
        self.assertTrue((self.instance.backups / '.codex/config.toml').exists())
        try:
            import tomllib
        except ImportError:
            tomllib = None
        if tomllib is not None:
            parsed = tomllib.loads(merged)
            self.assertEqual(parsed['model'], 'gpt-6.2-sol')
            self.assertEqual(parsed['tui']['theme'], 'nord-muted')
            self.assertTrue(parsed['tui']['screen_reader_detection_done'])
            self.assertEqual(parsed['projects']['/home/user/private-repo']['trust_level'], 'trusted')
        # Second run is idempotent and does not create new backups.
        second = setup.Setup(SimpleNamespace())
        second.configs()
        self.assertEqual(config.read_text(), merged)
        self.assertFalse(second.backups.exists())

    def test_codex_config_migrates_repo_symlink(self):
        old_target = self.repo / 'codex/legacy.toml'
        old_target.write_text('[projects."/tmp/demo"]\ntrust_level = "trusted"\n')
        config = self.home / '.codex/config.toml'
        config.parent.mkdir(parents=True)
        config.symlink_to(old_target)
        self.instance.configs()
        self.assertFalse(config.is_symlink())
        merged = config.read_text()
        self.assertIn('model = "gpt-6.2-sol"', merged)
        self.assertIn('[projects."/tmp/demo"]', merged)
        self.assertFalse((self.home / 'config.toml').exists())
        self.assertFalse((self.home / 'THEME.md').exists())
        self.assertFalse((self.home / 'README.md').exists())

    def test_stale_package_doc_symlinks_are_removed(self):
        readme = self.home / 'README.md'
        theme = self.home / 'THEME.md'
        readme.symlink_to(self.repo / 'yazi/README.md')
        theme.symlink_to(self.repo / 'codex/THEME.md')
        self.instance.configs()
        self.assertFalse(readme.exists() or readme.is_symlink())
        self.assertFalse(theme.exists() or theme.is_symlink())
        # Regular user files with the same name are left untouched.
        readme.write_text('personal notes')
        self.instance.configs()
        self.assertEqual(readme.read_text(), 'personal notes')

    def test_zshrc_is_linked_and_existing_one_backed_up(self):
        zshrc = self.home / '.zshrc'
        zshrc.write_text('old zshrc')
        self.instance.configs()
        self.assertEqual(zshrc.resolve(), self.repo / 'zsh/.zshrc')
        self.assertEqual((self.instance.backups / '.zshrc').read_text(), 'old zshrc')

    def test_bashrc_blocks_are_added_once(self):
        rc = self.home / '.bashrc'
        rc.write_text('# mine\n')
        self.instance.bashrc()
        content = rc.read_text()
        self.assertTrue(content.startswith('# mine\n'))
        for name in ('.local/bin', 'gh-completion.bash', 'zellij-completion.bash', 'editor-aliases.sh'):
            self.assertIn(name, content)
        self.assertEqual((self.instance.backups / '.bashrc').read_text(), '# mine\n')
        second = setup.Setup(SimpleNamespace())
        second.bashrc()
        self.assertEqual(rc.read_text(), content)
        self.assertFalse(second.backups.exists())

    def test_external_parent_symlink_is_untouched(self):
        other = Path(self.temp.name) / 'external'
        other.mkdir()
        (self.home / '.config').symlink_to(other)
        with self.assertRaisesRegex(RuntimeError, 'links outside'):
            self.instance.configs()
        self.assertEqual(list(other.iterdir()), [])
        self.assertTrue((self.home / '.config').is_symlink())


class AgentInstallTests(unittest.TestCase):
    def test_install_modes(self):
        cases = (
            ('existing', False, False, False, False, False),
            ('missing', True, False, False, False, True),
            ('update', False, True, False, False, True),
            ('configs_only', True, True, True, False, False),
            ('dry_run', True, True, False, True, False),
        )
        for arch in ('x86_64', 'aarch64'):
            for name, missing, update, configs_only, dry_run, install in cases:
                with self.subTest(arch=arch, mode=name), tempfile.TemporaryDirectory() as temp:
                    args = SimpleNamespace(update=update, configs_only=configs_only,
                                           dry_run=dry_run, skip_plugins=True)
                    def which(command):
                        return None if missing and command in ('codex', 'claude', 'tree-sitter', 'basedpyright-langserver', 'uv') else f'/usr/bin/{command}'
                    with patch.object(Path, 'home', return_value=Path(temp)), \
                            patch.object(setup.platform, 'system', return_value='Linux'), \
                            patch.object(setup.platform, 'machine', return_value=arch), \
                            patch.object(setup.shutil, 'which', side_effect=which), \
                            patch.dict(os.environ), \
                            patch.object(setup.Setup, 'release') as release, \
                            patch.object(setup.Setup, 'claude') as claude, \
                            patch.object(setup.Setup, 'stow'), \
                            patch.object(setup.Setup, 'configs'), \
                            patch.object(setup.Setup, 'zsh') as zsh, \
                            patch.object(setup.Setup, 'git_identity'), \
                            patch.object(setup, 'nvim_version', return_value=(0, 12)), \
                            patch.object(setup, 'run') as run, \
                            patch.object(setup, 'fetch') as fetch:
                        setup.Setup(args).main()
                        codex_calls = [call for call in release.call_args_list if call.args[0] == 'codex']
                        tree_sitter_calls = [call for call in release.call_args_list
                                             if call.args[0] == 'tree-sitter']
                        ripgrep_calls = [call for call in release.call_args_list
                                         if call.args[0] == 'ripgrep']
                        self.assertEqual(len(codex_calls), int(install))
                        self.assertEqual(len(tree_sitter_calls), int(install))
                        self.assertEqual(len(ripgrep_calls), int(not configs_only and not dry_run))
                        self.assertEqual(claude.call_count, int(install))
                        self.assertEqual(zsh.call_count, int(not configs_only and not dry_run))
                        basedpyright_calls = [call for call in run.call_args_list
                                              if call.args[:3] == ('uv', 'tool', 'install')]
                        self.assertEqual(len(basedpyright_calls), int(install))
                        if install:
                            expected = ('uv', 'tool', 'install', '--upgrade', 'basedpyright') if update else ('uv', 'tool', 'install', 'basedpyright')
                            self.assertEqual(basedpyright_calls[0].args, expected)
                        uv_calls = [call for call in release.call_args_list if call.args[0] == 'uv']
                        self.assertEqual(len(uv_calls), int(missing and install))
                        if install:
                            target = f'codex-{arch}-unknown-linux-musl'
                            self.assertEqual(codex_calls[0].args,
                                             ('codex', 'openai/codex', f'{target}.tar.gz', {'codex': target}))
                            tsarch = 'arm64' if arch == 'aarch64' else 'x64'
                            self.assertEqual(tree_sitter_calls[0].args,
                                             ('tree-sitter', 'tree-sitter/tree-sitter',
                                              f'tree-sitter-cli-linux-{tsarch}.zip',
                                             {'tree-sitter': 'tree-sitter'}))
                        if ripgrep_calls:
                            self.assertEqual(ripgrep_calls[0].args,
                                             ('ripgrep', 'BurntSushi/ripgrep',
                                              f'ripgrep-{{version}}-{arch}-unknown-linux-musl.tar.gz',
                                              {'rg': 'rg'}))
                        fetch.assert_not_called()
                        if dry_run:
                            self.assertEqual(list(Path(temp).iterdir()), [])

    def run_main(self, version, update=False, configs_only=False, skip_plugins=True):
        args = SimpleNamespace(update=update, configs_only=configs_only,
                               dry_run=False, skip_plugins=skip_plugins)
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(Path, 'home', return_value=Path(temp)), \
                patch.object(setup.platform, 'system', return_value='Linux'), \
                patch.object(setup.platform, 'machine', return_value='x86_64'), \
                patch.object(setup.shutil, 'which', side_effect=lambda c: f'/usr/bin/{c}'), \
                patch.dict(os.environ), \
                patch.object(setup, 'nvim_version', return_value=version), \
                patch.object(setup, 'nvim_lua') as nvim_lua, \
                patch.object(setup.Setup, 'release') as release, \
                patch.object(setup.Setup, 'claude'), \
                patch.object(setup.Setup, 'stow'), \
                patch.object(setup.Setup, 'zsh'), \
                patch.object(setup.Setup, 'git_identity'), \
                patch.object(setup.Setup, 'configs'):
            setup.Setup(args).main()
            return [c for c in release.call_args_list if c.args[0] == 'nvim'], nvim_lua

    def test_nvim_installed_only_when_missing_or_too_old(self):
        for version, expected in ((None, 1), ((0, 7), 1), ((0, 11), 1), ((0, 12), 0), ((1, 0), 0)):
            with self.subTest(version=version):
                calls, _ = self.run_main(version)
                self.assertEqual(len(calls), expected)
        calls, _ = self.run_main((0, 13), update=True)
        self.assertEqual(len(calls), 1)

    def test_plugins_require_supported_nvim(self):
        with self.assertRaisesRegex(RuntimeError, r'Neovim 0\.12\+ is required.*found: 0\.7'):
            self.run_main((0, 7), configs_only=True, skip_plugins=False)
        _, nvim_lua = self.run_main((0, 12), configs_only=True, skip_plugins=False)
        self.assertEqual(nvim_lua.call_count, 2)
        self.assertIn('Lazy! restore', nvim_lua.call_args_list[0].args[0])
        self.assertIn("require('nvim-treesitter').install", nvim_lua.call_args_list[1].args[0])

    def test_nvim_version_parsing(self):
        outputs = (('NVIM v0.7.2\nBuild type: Release\n', (0, 7)),
                   ('NVIM v0.13.0\n', (0, 13)),
                   ('NVIM v0.12.0-dev-123+gabc\n', (0, 12)),
                   ('garbage', None))
        for output, expected in outputs:
            with self.subTest(output=output), \
                    patch.object(setup.shutil, 'which', return_value='/usr/bin/nvim'), \
                    patch.object(setup.subprocess, 'run',
                                 return_value=subprocess.CompletedProcess([], 0, stdout=output)):
                self.assertEqual(setup.nvim_version(), expected)
        with patch.object(setup.shutil, 'which', return_value=None):
            self.assertIsNone(setup.nvim_version())

    @unittest.skipUnless(shutil.which('nvim'), 'Neovim required')
    def test_nvim_lua_failures_exit_nonzero(self):
        with tempfile.TemporaryDirectory() as temp, \
                patch.dict(os.environ, {'XDG_CONFIG_HOME': temp, 'XDG_DATA_HOME': temp,
                                        'XDG_STATE_HOME': temp, 'XDG_CACHE_HOME': temp}):
            setup.nvim_lua('local x = 1')
            with self.assertRaises(subprocess.CalledProcessError):
                setup.nvim_lua('error("boom")')
            with self.assertRaises(subprocess.CalledProcessError):
                setup.nvim_lua('assert(false, "not installed")')
            nvim = Path(temp) / 'nvim'
            nvim.mkdir(exist_ok=True)
            (nvim / 'init.lua').write_text('error("broken config")')
            with self.assertRaises(subprocess.CalledProcessError):
                setup.nvim_lua('local x = 1')

    def test_claude_installer_and_verification(self):
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(Path, 'home', return_value=Path(temp)), \
                patch.object(setup.shutil, 'which', return_value='/usr/bin/curl'), \
                patch.object(setup, 'fetch') as fetch, patch.object(setup, 'run') as run:
            instance = setup.Setup(SimpleNamespace())
            instance.claude()
            installer = fetch.call_args.args[1]
            self.assertEqual(fetch.call_args.args[0], 'https://claude.ai/install.sh')
            self.assertEqual(run.call_args_list[0].args, ('bash', installer, 'stable'))
            self.assertEqual(run.call_args_list[1].args, (instance.bin / 'claude', '--version'))
            self.assertFalse(installer.exists())

    def test_claude_requires_downloader(self):
        with patch.object(setup.shutil, 'which', return_value=None), \
                patch.object(setup, 'fetch') as fetch:
            with self.assertRaisesRegex(RuntimeError, 'curl or wget'):
                setup.Setup(SimpleNamespace()).claude()
            fetch.assert_not_called()

    def test_claude_install_failure_propagates(self):
        with patch.object(setup.shutil, 'which', return_value='/usr/bin/curl'), \
                patch.object(setup, 'fetch'), \
                patch.object(setup, 'run', side_effect=subprocess.CalledProcessError(1, 'bash')):
            with self.assertRaises(subprocess.CalledProcessError):
                setup.Setup(SimpleNamespace()).claude()


class ZshTests(unittest.TestCase):
    def zsh(self, home, update=False):
        with patch.object(Path, 'home', return_value=home), \
                patch.object(setup, 'fetch') as fetch, \
                patch.object(setup, 'run') as run, \
                patch.object(setup.Setup, 'login_shell') as login_shell:
            setup.Setup(SimpleNamespace(update=update)).zsh()
        return fetch, [tuple(str(a) for a in call.args) for call in run.call_args_list], login_shell

    def test_install_then_repeat_then_update(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            omz = home / '.oh-my-zsh'
            theme = omz / 'custom/themes/powerlevel10k'
            fetch, calls, login_shell = self.zsh(home)
            fetch.assert_called_once()
            self.assertEqual(calls[0][-2:], ('--unattended', '--keep-zshrc'))
            self.assertEqual(calls[1], ('git', 'clone', '--depth=1',
                                        'https://github.com/romkatv/powerlevel10k.git', str(theme)))
            login_shell.assert_called_once()
            theme.mkdir(parents=True)
            (omz / 'oh-my-zsh.sh').touch()
            fetch, calls, _ = self.zsh(home)
            fetch.assert_not_called()
            self.assertEqual(calls, [])
            _, calls, login_shell = self.zsh(home, update=True)
            self.assertEqual(calls, [('git', '-C', str(path), 'pull', '--ff-only') for path in (omz, theme)])
            login_shell.assert_not_called()

    def test_login_shell(self):
        for shell, tty, error, expected in (('/usr/bin/zsh', True, None, 0), ('/bin/bash', False, None, 0),
                                            ('/bin/bash', True, None, 1),
                                            ('/bin/bash', True, subprocess.CalledProcessError(1, 'chsh'), 1)):
            with self.subTest(shell=shell, tty=tty, error=error), \
                    patch.object(setup.pwd, 'getpwuid', return_value=SimpleNamespace(pw_shell=shell)), \
                    patch.object(setup.shutil, 'which', return_value='/usr/bin/zsh'), \
                    patch.object(setup.sys, 'stdin', SimpleNamespace(isatty=lambda: tty)), \
                    patch.object(setup, 'run', side_effect=error) as run:
                setup.Setup(SimpleNamespace()).login_shell()
                self.assertEqual(run.call_count, expected)
                if expected:
                    run.assert_called_with('chsh', '-s', '/usr/bin/zsh')


class GitIdentityTests(unittest.TestCase):
    def test_only_missing_values_are_set(self):
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / 'gitconfig'
            config.write_text('[user]\n\temail = other@example.com\n')
            with patch.dict(os.environ, {'GIT_CONFIG_GLOBAL': str(config)}):
                setup.Setup(SimpleNamespace()).git_identity()
                content = config.read_text()
                self.assertIn(f"name = {setup.GIT_IDENTITY['user.name']}", content)
                self.assertIn('email = other@example.com', content)
                self.assertNotIn(setup.GIT_IDENTITY['user.email'], content)
                setup.Setup(SimpleNamespace()).git_identity()
                self.assertEqual(config.read_text(), content)
