"""Tests for extra agent backends (Claude Code / DeepSeek) and 3.0 orchestrator."""
import json
import tempfile
import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _paths  # noqa: F401
import agents
import orchestrator


class AgentsAndCollabTest(unittest.TestCase):
    def test_agents_probe_and_parsers(self):
        info = agents.probe_agents()
        ids = {a['id'] for a in info['agents']}
        self.assertEqual(ids, {'codex', 'claude_code', 'deepseek'})

        line = json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'hi'}]}})
        evs = agents.parse_claude_stream_line(line)
        self.assertEqual(evs[0]['kind'], 'message')
        self.assertEqual(evs[0]['text'], 'hi')

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'a.txt').write_text('hello', encoding='utf-8')
            self.assertEqual(agents.run_deepseek_tool('list_dir', {}, root, mode='read'), ['a.txt'])
            self.assertEqual(agents.run_deepseek_tool('read_file', {'path': 'a.txt'}, root, mode='read'), 'hello')
            with self.assertRaises(ValueError):
                agents.run_deepseek_tool('write_file', {'path': 'b.txt', 'content': 'x'}, root, mode='read')
            res = agents.run_deepseek_tool('write_file', {'path': 'b.txt', 'content': 'x'}, root, mode='write')
            self.assertTrue(res['ok'])

    def test_orchestrator_dag_and_global_tasks(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            idx = root / 'activity' / 'index'
            idx.mkdir(parents=True)
            (idx / 'j1.json').write_text(json.dumps({
                'job_id': 'j1', 'thread_id': 't1', 'task': 'active write',
                'mode': 'write', 'status': 'pending', 'stage': 'running', 'updated': 100.0,
            }), encoding='utf-8')
            gt = orchestrator.list_global_tasks(root)
            self.assertEqual(len(gt['tasks']), 1)
            self.assertEqual(gt['write_locks']['default:main'], 'j1')

            wf = orchestrator.create_workflow(root, '实现双机协同')
            self.assertEqual(len(wf['nodes']), 3)
            with self.assertRaises(ValueError):
                orchestrator.run_workflow_sync(root, wf['id'])
            done = orchestrator.run_workflow_sync(root, wf['id'], lambda node, results: node['role'])
            self.assertEqual(done['status'], 'completed')
            self.assertTrue(all(n['status'] == 'completed' for n in done['nodes']))


if __name__ == '__main__':
    unittest.main()
