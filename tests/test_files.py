"""Tests for file round-trip (upload/download), read-only browser & Git Diff."""
import hashlib
import subprocess
import tempfile
import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _paths  # noqa: F401
import files_git


class FilesGitTest(unittest.TestCase):
    def test_upload_conflicts_and_download_sha256(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'state'
            proj = Path(td) / 'proj'
            src_dir = Path(td) / 'src'
            dst_dir = Path(td) / 'dst'
            proj.mkdir()
            src_dir.mkdir()
            dst_dir.mkdir()
            src = src_dir / 'report.txt'
            src.write_text('hello windesk', encoding='utf-8')
            expected_sha = hashlib.sha256(b'hello windesk').hexdigest()

            r1 = files_git.upload_local(root, proj, src, conflict='ask')
            self.assertTrue(r1['ok'])
            self.assertEqual(r1['sha256'], expected_sha)

            # Conflict ask
            r2 = files_git.upload_local(root, proj, src, conflict='ask')
            self.assertTrue(r2['conflict'])
            self.assertEqual(r2['suggested_name'], 'report-1.txt')

            # Conflict skip
            r3 = files_git.upload_local(root, proj, src, conflict='skip')
            self.assertTrue(r3['skipped'])

            # Conflict rename
            r4 = files_git.upload_local(root, proj, src, conflict='rename')
            self.assertTrue(r4['ok'])
            self.assertTrue(Path(r4['path']).name.startswith('report-1'))

            # Download + verify SHA-256
            out = dst_dir / 'report.txt'
            dl = files_git.download_local(root, proj, r1['path'], out, expected_sha256=expected_sha)
            self.assertTrue(dl['ok'])
            self.assertEqual(out.read_text(encoding='utf-8'), 'hello windesk')

            # Reject mismatched SHA-256
            with self.assertRaises(ValueError):
                files_git.download_local(root, proj, r1['path'], dst_dir / 'bad.txt', expected_sha256='0' * 64)

            # Reject traversal outside project
            with self.assertRaises(ValueError):
                files_git.download_local(root, proj, str(src), dst_dir / 'escape.txt')

    def test_fs_list_and_preview_scrub(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            (proj / 'sub').mkdir()
            secret_file = proj / 'note.txt'
            secret_file.write_text('token api_key="sk-1234567890abcdef"', encoding='utf-8')
            listing = files_git.fs_list_local(proj)
            self.assertEqual([e['name'] for e in listing['entries']], ['sub', 'note.txt'])
            preview = files_git.fs_preview_local(proj, secret_file)
            self.assertEqual(preview['kind'], 'text')
            self.assertNotIn('sk-1234567890abcdef', preview['content'])

    def test_git_status_and_diff(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            subprocess.run(['git', 'init'], cwd=repo, check=True, capture_output=True)
            subprocess.run(['git', 'config', 'user.email', 'test@example.com'], cwd=repo, check=True)
            subprocess.run(['git', 'config', 'user.name', 'Test'], cwd=repo, check=True)
            subprocess.run(['git', 'config', 'commit.gpgsign', 'false'], cwd=repo, check=True)
            f = repo / 'app.py'
            f.write_text('print("v1")\n', encoding='utf-8')
            subprocess.run(['git', 'add', 'app.py'], cwd=repo, check=True)
            subprocess.run(['git', 'commit', '--no-gpg-sign', '-m', 'init'], cwd=repo, check=True, capture_output=True)

            f.write_text('print("v2")\napi_key="sk-abcdefghijklm"\n', encoding='utf-8')
            (repo / 'new.txt').write_text('untracked line\n', encoding='utf-8')

            st = files_git.git_status_local(repo)
            self.assertTrue(st['is_repo'])
            paths = {x['path'] for x in st['files']}
            self.assertIn('app.py', paths)
            self.assertIn('new.txt', paths)

            d = files_git.git_diff_local(repo, 'app.py', staged=False)
            self.assertIn('+print("v2")', d['diff'])
            self.assertNotIn('sk-abcdefghijklm', d['diff'])

            du = files_git.git_diff_local(repo, 'new.txt', staged=False)
            self.assertIn('+untracked line', du['diff'])


if __name__ == '__main__':
    unittest.main()
