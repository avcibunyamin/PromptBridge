"""The Windows port: process groups as job objects, link-safe opens, one lock owner, one agy account."""
import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from app import accounts, platform_io, preview, project_instructions, provider_policy
from app.adapters import agy, process

WINDOWS = os.name == 'nt'
CHILD = 'import subprocess,sys,time; subprocess.Popen([sys.executable,"-c","import time; time.sleep(60)"]); '


def wait_for(check, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return False


class OneAgyAccount(unittest.TestCase):
    def load(self, *reviewer):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'providers.yaml'
            path.write_text(json.dumps({'roles': {
                'author': [{'provider': 'agy@one/gemini-x', 'profile': 'WRITE'}],
                'reviewer': [{'provider': p, 'profile': 'READ_ONLY'} for p in reviewer]}}), encoding='utf-8')
            with patch('app.provider_policy.WINDOWS', True):
                return provider_policy.load_config(path)

    def test_second_account_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'one agy account'):
            self.load('agy@two/gemini-x')

    def test_one_account_with_another_provider_is_fine(self):
        self.assertIn('roles', self.load('claude', 'agy@one/gemini-y'))


class RealProgram(unittest.TestCase):
    def test_a_shim_is_never_started(self):
        with tempfile.TemporaryDirectory() as d:
            shim = Path(d) / 'codex.cmd'
            shim.touch()
            self.assertIsNone(process._real_program(shim))
            real = Path(d) / 'node_modules/@openai/codex/vendor/x/codex.exe'
            real.parent.mkdir(parents=True)
            real.touch()
            self.assertEqual(process._real_program(shim), real)
            self.assertIsNone(process._real_program(Path(d) / 'agy.bat'))


@unittest.skipUnless(WINDOWS, 'Windows only')
class Groups(unittest.TestCase):
    def test_the_whole_group_ends_and_only_then_counts_as_gone(self):
        proc = process.popen_group([sys.executable, '-c', CHILD + 'time.sleep(60)'])
        self.assertTrue(wait_for(lambda: len(process.group_members(proc.pid)) >= 2))
        self.assertEqual({m['pgid'] for m in process.group_members(proc.pid)}, {proc.pid})
        process.kill_group(proc.pid)
        proc.wait(5)
        self.assertTrue(wait_for(lambda: not process.group_exists(proc.pid)))
        with self.assertRaises(ProcessLookupError):
            process.kill_group(proc.pid)

    def test_a_child_that_outlives_its_leader_stays_in_the_group(self):
        proc = process.popen_group([sys.executable, '-c', CHILD])
        proc.wait(20)
        self.assertTrue(process.group_exists(proc.pid))
        process.kill_group(proc.pid)
        self.assertTrue(wait_for(lambda: not process.group_exists(proc.pid)))

    def test_nothing_runs_before_the_gate_opens(self):
        async def go(folder):
            mark = Path(folder) / 'ran'
            args = [sys.executable, '-c', f'open({str(mark)!r}, "w").close(); print("çıktı".encode())']
            proc, owner, gate = await process.spawn_owned(args, folder)
            await asyncio.sleep(1)
            self.assertFalse(mark.exists())
            self.assertEqual(owner['pid'], owner['pgid'])
            process.release_gate(gate)
            out = await proc.stdout.read()
            await proc.wait()
            await process.stop_process(proc, owner)
            self.assertTrue(mark.exists())
            self.assertTrue(out)
        with tempfile.TemporaryDirectory() as d:
            asyncio.run(go(d))

    def test_stop_process_ends_a_tree(self):
        async def go():
            proc, owner, gate = await process.spawn_owned([sys.executable, '-c', CHILD + 'time.sleep(60)'], None)
            process.release_gate(gate)
            for _ in range(200):
                if len(process.group_members(proc.pid)) >= 2:
                    break
                await asyncio.sleep(0.05)
            await process.stop_process(proc, owner)
            self.assertFalse(process.group_exists(proc.pid))
        asyncio.run(go())

    def test_a_dead_server_takes_its_group_with_it(self):
        code = ('import sys; from app.adapters import process; '
                'p = process.popen_group([sys.executable, "-c", "import time; time.sleep(60)"]); '
                'import json; print(json.dumps(process.identity(p.pid)), flush=True); import os; os._exit(1)')
        out = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=30,
                             cwd=Path(__file__).parents[1])
        owner = json.loads(out.stdout)
        self.assertTrue(wait_for(lambda: not process.same_identity(owner, process.identity(owner['pid']))))
        proof = asyncio.run(process.reap_owned(owner))
        self.assertEqual((proof['ok'], proof['result']), (True, 'dead'))


@unittest.skipUnless(WINDOWS, 'Windows only')
class Files(unittest.TestCase):
    def test_links_and_junctions_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            real, junction = Path(d) / 'real', Path(d) / 'junction'
            real.mkdir()
            (real / 'a.txt').write_bytes(b'a\r\n')
            subprocess.run(['cmd', '/c', 'mklink', '/J', str(junction), str(real)], check=True, capture_output=True)
            fd = platform_io.open_nofollow(real / 'a.txt')
            try:
                self.assertEqual(os.read(fd, 10), b'a\r\n')
            finally:
                os.close(fd)
            with self.assertRaises(OSError):
                platform_io.open_nofollow(junction)
            os.rmdir(junction)

    def test_project_instructions_follow_folders_but_not_junctions(self):
        with tempfile.TemporaryDirectory() as d:
            root, outside = Path(d) / 'proje ş', Path(d) / 'outside'
            (root / 'docs').mkdir(parents=True)
            outside.mkdir()
            (outside / 'secret.md').write_bytes(b'secret')
            (root / 'docs' / 'a.md').write_bytes(b'imported')
            (root / 'CLAUDE.md').write_bytes(b'@docs/a.md\n')
            good = project_instructions.resolve(str(root))
            self.assertEqual(good['status'], 'included')
            self.assertIn('imported', good['section'])
            subprocess.run(['cmd', '/c', 'mklink', '/J', str(root / 'link'), str(outside)], check=True, capture_output=True)
            (root / 'CLAUDE.md').write_bytes(b'@link/secret.md\n')
            bad = project_instructions.resolve(str(root))
            self.assertEqual((bad['status'], bad['reason']), ('rejected', 'symlink'))
            os.rmdir(root / 'link')

    @unittest.skipUnless(shutil.which('npm'), 'npm not installed')
    def test_npm_runs_without_its_cmd_shim(self):
        npm = preview._npm()
        self.assertTrue(npm[0].lower().endswith('node.exe'))
        self.assertEqual(subprocess.run([*npm, '--version'], capture_output=True, timeout=60).returncode, 0)

    def test_a_lock_has_one_owner(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'x.lock'
            with open(path, 'a') as one, open(path, 'a') as two:
                platform_io.lock_exclusive(one)
                with self.assertRaises(BlockingIOError):
                    platform_io.lock_exclusive(two)
            with open(path, 'a') as three:
                platform_io.lock_exclusive(three)


@unittest.skipUnless(WINDOWS, 'Windows only')
class Agy(unittest.TestCase):
    def test_home_is_separate_and_allows_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            home = os.path.join(d, 'agy-home-one')
            env = agy.prepare_home(home)
            self.assertEqual((env['USERPROFILE'], env['HOME']), (home, home))
            settings = Path(home, '.gemini', 'antigravity-cli', 'settings.json')
            self.assertEqual(json.loads(settings.read_text())['permissions']['allow'], [])
            with self.assertRaises(ValueError):
                agy.prepare_home(str(Path.home()))

    def test_sign_in_opens_the_cli_itself(self):
        with tempfile.TemporaryDirectory() as d, patch('app.accounts.subprocess.Popen') as popen, \
                patch('app.accounts.agy_binary', return_value='agy.exe'):
            accounts._open_login_console(Path(d) / 'state.db', 'agy', 'one')
            args, kwargs = popen.call_args
            self.assertEqual(args[0], ['agy.exe'])
            self.assertEqual(kwargs['env']['USERPROFILE'], str(Path(d) / 'agy-home-one'))

    def test_a_long_prompt_goes_through_stdin(self):
        fake = ('import json,sys\n'
                'm = json.loads(sys.stdin.readline())\n'
                'print(json.dumps({"event":"init","conversation_id":"c","init":{"model":"m","tools":[]}}))\n'
                'print(json.dumps({"event":"result","result":{"status":"SUCCESS",'
                '"response":str(len(m["message"]["content"]))}}))\n')
        real = process.spawn_owned

        async def spawn(args, cwd, env=None):
            self.assertTrue(all(len(a) < 1000 for a in args))
            return await real([sys.executable, '-c', fake], cwd, env)

        async def go(folder):
            adapter = agy.AgyAdapter(os.path.join(folder, 'home'), 'm')
            return [e async for e in adapter.run('ş' * 50000, folder, profile='READ_ONLY')]
        with tempfile.TemporaryDirectory() as d, patch('app.adapters.agy.spawn_owned', spawn), \
                patch('app.adapters.agy.agy_binary', return_value='agy.exe'):
            last = asyncio.run(go(d))[-1]
        self.assertEqual(last['type'], 'completed')
        self.assertGreater(int(last['result'].final_text), 50000)
