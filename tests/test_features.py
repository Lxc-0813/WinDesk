"""Tests for models/usage/cost, approvals, privacy retention & cache deletion."""
import json
import tempfile
import time
import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _paths  # noqa: F401
import governance


class GovernanceTest(unittest.TestCase):
    def test_usage_with_and_without_pricing(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            u_unknown = governance.normalize_usage(root, {'input_tokens': 1000, 'output_tokens': 500}, 'custom-model')
            self.assertEqual(u_unknown['total_tokens'], 1500)
            self.assertIsNone(u_unknown['estimated_cost_usd'])

            governance.pricing_set(root, {'gpt-5': {'input_per_1m': 2.0, 'output_per_1m': 8.0, 'cached_per_1m': 0.5}})
            u_known = governance.normalize_usage(
                root,
                {'input_tokens': 1000000, 'cached_input_tokens': 200000, 'output_tokens': 500000},
                'gpt-5',
            )
            # 0.8M * 2 + 0.2M * 0.5 + 0.5M * 8 = 1.6 + 0.1 + 4.0 = 5.7
            self.assertAlmostEqual(u_known['estimated_cost_usd'], 5.7, places=5)

    def test_approval_parsing_and_mapping(self):
        req = governance.parse_approval_request(
            'item/commandExecution/requestApproval',
            {'command': 'rm -rf dist', 'reason': 'clean build'},
        )
        self.assertEqual(req['kind'], 'command')
        self.assertEqual(governance.map_approval_decision('approve'), 'accept')
        self.assertEqual(governance.map_approval_decision('approve_session'), 'acceptForSession')
        self.assertEqual(governance.map_approval_decision('decline'), 'decline')

    def test_privacy_prune_and_delete(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            idx = root / 'activity' / 'index'
            runs = root / 'activity' / 'runs'
            idx.mkdir(parents=True)
            runs.mkdir(parents=True)
            old_ts = time.time() - 40 * 86400
            for jid, tid, status, ts in [
                ('old1', 't-old', 'returned', old_ts),
                ('pin1', 't-pin', 'returned', old_ts),
                ('act1', 't-act', 'pending', old_ts),
                ('new1', 't-new', 'returned', time.time()),
            ]:
                meta = {'job_id': jid, 'thread_id': tid, 'status': status, 'updated': ts, 'created': ts}
                (idx / f'{jid}.json').write_text(json.dumps(meta), encoding='utf-8')
                (runs / f'{jid}.json').write_text(json.dumps(meta), encoding='utf-8')

            stats = governance.cache_stats(root)
            self.assertEqual(stats['total_files'], 8)

            res = governance.prune_cache(root, retention_days=30, pinned_ids=['t-pin'])
            self.assertEqual(res['deleted_files'], 2)
            self.assertFalse((idx / 'old1.json').exists())
            self.assertTrue((idx / 'pin1.json').exists())
            self.assertTrue((idx / 'act1.json').exists())
            self.assertTrue((idx / 'new1.json').exists())

            del_res = governance.delete_records(root, scope='all')
            self.assertEqual(del_res['deleted_files'], 4)
            self.assertTrue((idx / 'act1.json').exists())


if __name__ == '__main__':
    unittest.main()
