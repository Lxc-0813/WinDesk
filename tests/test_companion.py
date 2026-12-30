"""Tests for mobile companion pairing, auth, tasks & stop endpoint."""
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _paths  # noqa: F401
import companion


class CompanionTest(unittest.TestCase):
    def test_pair_auth_tasks_and_stop(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            stopped = []
            srv = companion.make_server(
                root,
                bind='127.0.0.1',
                port=0,
                tasks_fn=lambda: {'tasks': [{'job_id': 'j1', 'host_id': 'default', 'project_id': 'main', 'task': 'demo', 'status': 'pending', 'stage': 'running'}]},
                stop_fn=lambda jid: (stopped.append(jid) or {'ok': True, 'id': jid}),
            )
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                base = f'http://127.0.0.1:{port}'
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                # Unauthenticated /tasks -> 401
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    opener.open(base + '/api/v1/tasks')
                self.assertEqual(ctx.exception.code, 401)

                # Create pair code & exchange
                code = companion.create_pair_code(root)['code']
                req = urllib.request.Request(
                    base + '/api/v1/pair',
                    data=json.dumps({'code': code, 'device_name': 'Test iPhone'}).encode(),
                    headers={'Content-Type': 'application/json'},
                    method='POST',
                )
                pair_res = json.loads(opener.open(req).read())
                token = pair_res['token']

                # Fetch tasks
                req_t = urllib.request.Request(base + '/api/v1/tasks', headers={'Authorization': 'Bearer ' + token})
                tasks = json.loads(opener.open(req_t).read())
                self.assertEqual(tasks['tasks'][0]['job_id'], 'j1')

                # Stop task
                req_s = urllib.request.Request(
                    base + '/api/v1/tasks/j1/stop',
                    data=b'{}',
                    headers={'Authorization': 'Bearer ' + token},
                    method='POST',
                )
                opener.open(req_s)
                self.assertEqual(stopped, ['j1'])

                # Revoke device -> 401 again
                companion.revoke_device(root, pair_res['device_id'])
                with self.assertRaises(urllib.error.HTTPError) as ctx2:
                    opener.open(req_t)
                self.assertEqual(ctx2.exception.code, 401)
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == '__main__':
    unittest.main()
