"""Tests for Session 0 service <-> authorized local IPC <-> Session 1 desktop agent."""
import base64
import ctypes
import json
import os
from pathlib import Path
import secrets
import struct
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _paths  # noqa: F401
import desktop_agent
import desktop_ipc
import desktop_service
import desktop_win32


def _make_endpoint(tmp_dir):
    tag = secrets.token_hex(6)
    if os.name == 'nt':
        return rf'\\.\pipe\WinDeskPreview.Test.{tag}'
    return str(Path(tmp_dir) / f'agent-{tag}.sock')


class DesktopComputerUseTest(unittest.TestCase):
    def test_authorized_ipc_auth_and_anti_replay(self):
        with tempfile.TemporaryDirectory() as td:
            key = desktop_ipc.ensure_ipc_key(td)
            endpoint = _make_endpoint(td)
            srv = desktop_ipc.LocalIPCServer(endpoint, key, lambda op, p: dict(ok=True, op=op, echo=p)).start()
            try:
                res = desktop_ipc.ipc_call(endpoint, key, 'ping', {'msg': 'hello'})
                self.assertEqual(res['echo']['msg'], 'hello')

                # Wrong key rejected
                wrong_env = desktop_ipc.sign_envelope(b'x' * 64, 'ping', {})
                with self.assertRaises(PermissionError):
                    desktop_ipc.ipc_send_raw(endpoint, b'x' * 64, wrong_env)

                # Tampered payload rejected
                tampered = desktop_ipc.sign_envelope(key, 'ping', {'a': 1})
                tampered['params']['a'] = 2
                with self.assertRaises(PermissionError):
                    desktop_ipc.ipc_send_raw(endpoint, key, tampered)

                # Replayed nonce rejected
                replay_env = desktop_ipc.sign_envelope(key, 'ping', {'n': 1})
                self.assertTrue(desktop_ipc.ipc_send_raw(endpoint, key, replay_env)['ok'])
                with self.assertRaises(PermissionError):
                    desktop_ipc.ipc_send_raw(endpoint, key, replay_env)

                # Expired timestamp rejected
                expired = desktop_ipc.sign_envelope(key, 'ping', {})
                expired['ts'] = time.time() - 120
                with self.assertRaises(PermissionError):
                    desktop_ipc.ipc_send_raw(endpoint, key, expired)
            finally:
                srv.stop()

    def test_session0_policy_and_session1_mock_e2e(self):
        with tempfile.TemporaryDirectory() as td:
            endpoint = _make_endpoint(td)
            agent = desktop_agent.DesktopAgent(td, endpoint, driver='mock').start()
            try:
                # Health check
                h = desktop_service.relay({'op': 'health'}, state_dir=td, endpoint=endpoint)
                self.assertTrue(h['ok'])
                self.assertEqual(h['agent']['driver'], 'mock')
                self.assertEqual(h['agent']['session_id'], 1)

                # Default-deny policy blocks operations
                with self.assertRaises(PermissionError):
                    desktop_service.relay({'op': 'screenshot'}, state_dir=td, endpoint=endpoint)
                with self.assertRaises(PermissionError):
                    desktop_service.relay({'op': 'mouse_click', 'params': {'x': 10, 'y': 20}}, state_dir=td, endpoint=endpoint)
                with self.assertRaises(PermissionError):
                    desktop_service.relay({'op': 'browser_open', 'params': {'url': 'https://example.com'}}, state_dir=td, endpoint=endpoint)

                # Enable capabilities + domain allowlist
                pol = desktop_service.relay({
                    'op': 'policy_set',
                    'params': {
                        'screenshot_enabled': True,
                        'browser_enabled': True,
                        'input_enabled': True,
                        'computer_use_enabled': True,
                        'allowed_domains': ['example.com'],
                    },
                }, state_dir=td, endpoint=endpoint)['policy']
                self.assertTrue(pol['computer_use_enabled'])

                # Screenshot & window list
                wins = desktop_service.relay({'op': 'list_windows'}, state_dir=td, endpoint=endpoint)['windows']
                self.assertGreaterEqual(len(wins), 1)
                desktop_service.relay({'op': 'focus_window', 'params': {'hwnd': wins[0]['hwnd']}}, state_dir=td, endpoint=endpoint)
                shot = desktop_service.relay({'op': 'screenshot'}, state_dir=td, endpoint=endpoint)
                png = base64.b64decode(shot['image_b64'])
                self.assertTrue(png.startswith(b'\x89PNG\r\n\x1a\n'))

                # Input + blocked hotkey
                desktop_service.relay({'op': 'mouse_click', 'params': {'x': 120, 'y': 240}}, state_dir=td, endpoint=endpoint)
                desktop_service.relay({'op': 'key_type', 'params': {'text': 'SENSITIVE_SECRET_VALUE'}}, state_dir=td, endpoint=endpoint)
                with self.assertRaises(ValueError):
                    desktop_service.relay({'op': 'key_hotkey', 'params': {'keys': 'ctrl+alt+delete'}}, state_dir=td, endpoint=endpoint)

                # Browser policy enforcement
                with self.assertRaises(ValueError):
                    desktop_service.relay({'op': 'browser_open', 'params': {'url': 'https://evil.org'}}, state_dir=td, endpoint=endpoint)
                with self.assertRaises(ValueError):
                    desktop_service.relay({'op': 'browser_open', 'params': {'url': 'http://example.com'}}, state_dir=td, endpoint=endpoint)
                desktop_service.relay({'op': 'browser_open', 'params': {'url': 'https://example.com'}}, state_dir=td, endpoint=endpoint)
                snap = desktop_service.relay({'op': 'browser_snapshot'}, state_dir=td, endpoint=endpoint)
                self.assertEqual(snap['url'], 'https://example.com')
                desktop_service.relay({'op': 'browser_fill', 'params': {'selector': '#pwd', 'text': 'MY_PASS_123'}}, state_dir=td, endpoint=endpoint)
                desktop_service.relay({'op': 'browser_close'}, state_dir=td, endpoint=endpoint)

                # Multi-step Computer Use run
                run_res = desktop_service.relay({
                    'op': 'computer_use_run',
                    'params': {
                        'steps': [
                            {'op': 'list_windows'},
                            {'op': 'mouse_move', 'x': 50, 'y': 60},
                            {'op': 'screenshot'},
                        ],
                        'capture_after': True,
                    },
                }, state_dir=td, endpoint=endpoint)
                self.assertTrue(run_res['ok'])
                self.assertEqual(len(run_res['steps']), 3)
                self.assertTrue(base64.b64decode(run_res['screenshot']['image_b64']).startswith(b'\x89PNG\r\n\x1a\n'))

                # Audit log must never store typed raw text
                audit_text = (Path(td) / 'audit.jsonl').read_text(encoding='utf-8')
                self.assertNotIn('SENSITIVE_SECRET_VALUE', audit_text)
                self.assertNotIn('MY_PASS_123', audit_text)
            finally:
                agent.stop()

    def test_png_encoder_and_win32_primitives(self):
        png = desktop_win32.encode_png(8, 6, b'\x11\x22\x33' * 48)
        self.assertTrue(png.startswith(b'\x89PNG\r\n\x1a\n'))
        w, h = struct.unpack('>II', png[16:24])
        self.assertEqual((w, h), (8, 6))
        if os.name == 'nt':
            self.assertGreaterEqual(desktop_win32.get_current_session_id(), 0)
            expected_size = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
            self.assertEqual(ctypes.sizeof(desktop_win32.INPUT), expected_size)
            self.assertIsInstance(desktop_win32.list_windows(), list)


if __name__ == '__main__':
    unittest.main()
