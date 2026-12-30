"""Cross-platform multi-host & Linux foundation tests."""
import json
import os
import tempfile
import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _paths  # noqa: F401
import common
import hosts


BUNDLE_HOST = {
    'name': 'WIN-DEV',
    'user': 'developer',
    'address': '10.0.0.42',
    'known_host': '10.0.0.42',
    'host_fingerprint': 'SHA256:' + 'A' * 43,
    'mac_fingerprint': 'SHA256:' + 'B' * 43,
    'project': r'C:\Projects\AI-Worker',
    'codex': r'C:\Tools\codex.cmd',
}


class HostsTest(unittest.TestCase):
    def test_common_paths_and_scrub(self):
        self.assertEqual(common.validate_windows_path(r'C:\Projects\Demo'), r'C:\Projects\Demo')
        with self.assertRaises(ValueError):
            common.validate_windows_path(r'C:\\')
        self.assertEqual(common.validate_posix_path('/home/dev/project'), '/home/dev/project')
        with self.assertRaises(ValueError):
            common.validate_posix_path('/')
        with self.assertRaises(ValueError):
            common.validate_relative_subpath('../etc/passwd', 'posix')
        self.assertIn('[redacted]', common.scrub('Authorization: Bearer sk-1234567890abcdef'))
        self.assertTrue(common.has_secret('api_key="supersecretvalue123"'))

    def test_file_lock_cross_platform(self):
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / 'test.lock'
            with common.file_lock(lp):
                self.assertTrue(lp.exists())

    def test_multi_host_crud_and_isolation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            all_hosts = hosts.list_hosts(root, BUNDLE_HOST)
            self.assertEqual(len(all_hosts), 1)
            self.assertEqual(all_hosts[0]['id'], 'default')

            linux = hosts.save_host(root, BUNDLE_HOST, {
                'id': 'linux-lab',
                'name': 'Ubuntu Lab',
                'os_type': 'linux',
                'user': 'dev',
                'address': '192.168.1.50',
                'port': 2222,
                'known_host': '192.168.1.50',
                'host_fingerprint': 'SHA256:' + 'C' * 43,
                'mac_fingerprint': 'SHA256:' + 'D' * 43,
                'project': '/home/dev/work',
                'codex': '/usr/local/bin/codex',
                'agent_backend': 'claude_code',
            })
            self.assertEqual(linux['os_type'], 'linux')
            self.assertEqual(linux['port'], 2222)
            self.assertEqual(len(hosts.list_hosts(root, BUNDLE_HOST)), 2)

            got = hosts.get_host(root, BUNDLE_HOST, 'linux-lab')
            self.assertEqual(got['name'], 'Ubuntu Lab')

            # Storage isolation
            self.assertEqual(hosts.project_storage_dir(root, 'default', 'main'), root / 'activity')
            self.assertEqual(
                hosts.project_storage_dir(root, 'linux-lab', 'p1'),
                root / 'hosts' / 'linux-lab' / 'p1',
            )

            # Reject deleting default
            with self.assertRaises(ValueError):
                hosts.delete_host(root, BUNDLE_HOST, 'default')

            # Reject invalid public IP or traversal
            with self.assertRaises(ValueError):
                hosts.save_host(root, BUNDLE_HOST, {
                    'name': 'Bad',
                    'os_type': 'linux',
                    'user': 'dev',
                    'address': '8.8.8.8',
                    'host_fingerprint': 'SHA256:' + 'C' * 43,
                    'mac_fingerprint': 'SHA256:' + 'D' * 43,
                    'project': '/home/dev/work',
                    'codex': '/usr/local/bin/codex',
                })

            hosts.delete_host(root, BUNDLE_HOST, 'linux-lab')
            self.assertEqual(len(hosts.list_hosts(root, BUNDLE_HOST)), 1)


if __name__ == '__main__':
    unittest.main()
