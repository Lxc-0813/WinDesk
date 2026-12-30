"""Tests for 2.1 Skills, 2.2 MCP, 2.3 Automation & 2.4 Local Long-Term Memory."""
import tempfile
import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _paths  # noqa: F401
import automation
import ecosystem
import memory


class EcosystemTest(unittest.TestCase):
    def test_skills_center(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ecosystem.skill_save(root, 'code-review', ecosystem.BUILTIN_SKILLS[0]['content'], enabled=True)
            res = ecosystem.skills_list(root)
            self.assertEqual(len(res['skills']), 1)
            self.assertTrue(res['skills'][0]['enabled'])
            self.assertIn('code-review', ecosystem.build_skills_context(root))
            ecosystem.skill_toggle(root, 'code-review', False)
            self.assertEqual(ecosystem.build_skills_context(root), '')
            ecosystem.skill_delete(root, 'code-review')
            self.assertEqual(ecosystem.skills_list(root)['skills'], [])

    def test_mcp_secret_isolation_and_cli_args(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ecosystem.mcp_save(root, {
                'id': 'github',
                'name': 'GitHub',
                'transport': 'stdio',
                'command': 'npx',
                'args': ['-y', '@modelcontextprotocol/server-github'],
                'secret_keys': ['GITHUB_PERSONAL_ACCESS_TOKEN'],
                'enabled': True,
                'authorized': False,
            })
            # Not authorized -> no CLI override
            self.assertEqual(ecosystem.codex_mcp_args(root), [])
            ecosystem.mcp_authorize(root, 'github', authorized=True, secrets_update={'GITHUB_PERSONAL_ACCESS_TOKEN': 'ghp_supersecret12345'})
            listed = ecosystem.mcp_list(root)
            self.assertNotIn('ghp_supersecret12345', str(listed))
            self.assertTrue(listed['servers'][0]['secrets_status']['GITHUB_PERSONAL_ACCESS_TOKEN'])
            args = ecosystem.codex_mcp_args(root)
            self.assertTrue(any('mcp_servers.github.command' in a for a in args))

    def test_automation_policy_gates(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            with self.assertRaises(ValueError):
                automation.run_actions(root, 'browser', [{'op': 'open_url', 'url': 'https://example.com'}], approved=True)
            automation.set_policy(root, {'browser_enabled': True, 'require_approval': True, 'allowed_domains': ['example.com']})
            with self.assertRaises(ValueError):
                automation.run_actions(root, 'browser', [{'op': 'open_url', 'url': 'https://example.com'}], approved=False)
            with self.assertRaises(ValueError):
                automation.run_actions(root, 'browser', [{'op': 'open_url', 'url': 'https://evil.org'}], approved=True)
            log = automation.run_actions(root, 'browser', [{'op': 'open_url', 'url': 'https://example.com'}], approved=True, driver='mock')
            self.assertEqual(log['status'], 'simulated')
            self.assertEqual(len(automation.list_runs(root)['runs']), 1)

    def test_memory_fts_and_secret_rejection(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            with self.assertRaises(ValueError):
                memory.save_memory(root, 'key', 'sk-1234567890abcdef')
            memory.save_memory(root, 'Build System', 'Use swiftc arm64-apple-macosx15.0 for WinDesk builds', scope='global', tags=['build', 'swift'], pinned=True)
            memory.save_memory(root, 'Windows Note', 'Resident service uses SQLite queue', scope='project', project_id='p1', tags=['windows'])
            hits = memory.search_memories(root, 'swiftc')
            self.assertEqual(len(hits['memories']), 1)
            self.assertEqual(hits['memories'][0]['title'], 'Build System')
            ctx = memory.build_memory_context(root, project_id='p1')
            self.assertIn('Build System', ctx)
            self.assertIn('Windows Note', ctx)


if __name__ == '__main__':
    unittest.main()
