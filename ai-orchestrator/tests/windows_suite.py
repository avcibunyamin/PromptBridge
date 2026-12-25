"""The part of the suite that runs on Windows: `python -m tests.windows_suite`.

A module is left out when its fixtures are POSIX-only (shell-script CLIs, `os.killpg`, FIFOs, file modes, macOS
paths, two agy accounts); tests/test_windows.py covers those boundaries. New modules run here by default."""
from pathlib import Path
import sys
import unittest

POSIX_FIXTURES = set('''
test_adapters test_claude_binary test_codex_isolation test_context test_f303_team test_fallback 
test_folder_picker test_loop_api test_loop_runner test_project_instructions test_project_instructions_flows 
test_quota test_recovery test_release_public test_subfolder_tests test_tb06_identity test_tb08_agy 
test_tb10_catalog test_tb13_preview test_tb14_ollama test_tb19_settings test_tb21_env test_tb21_github 
test_tb22_sandbox test_tb23_git_guard test_tb26_isolation test_tb29_push test_tb39_accounts 
test_tb43_transient test_tb77_presets test_watcher test_works
'''.split())

if __name__ == '__main__':
    names = [p.stem for p in sorted(Path(__file__).parent.glob('test_*.py')) if p.stem not in POSIX_FIXTURES]
    suite = unittest.defaultTestLoader.loadTestsFromNames(['tests.' + n for n in names])
    print(f'{len(names)} modules; left out on Windows: {len(POSIX_FIXTURES)}', flush=True)
    sys.exit(not unittest.TextTestRunner().run(suite).wasSuccessful())
