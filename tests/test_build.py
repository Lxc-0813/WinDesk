"""Cross-platform unit tests for build.py release and paired packaging."""
import hashlib
import json
from pathlib import Path
import plistlib
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _paths  # noqa: F401
import build


class BuildPackagingTests(unittest.TestCase):
    def test_normalize_version(self):
        self.assertEqual(build.normalize_version("3.0.1"), ("3.0.1", "3.0.1"))
        self.assertEqual(build.normalize_version("v3.0.1"), ("3.0.1", "3.0.1"))
        self.assertEqual(
            build.normalize_version("v3.1.0-preview.1"),
            ("3.1.0", "3.1.0-preview.1"),
        )
        for bad in ("", "abc", "../1.0", "1", "3.0.1/extra"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    build.normalize_version(bad)

    def test_validate_build_number(self):
        self.assertEqual(build.validate_build_number("7"), "7")
        self.assertEqual(build.validate_build_number("42"), "42")
        self.assertEqual(build.validate_build_number("1.2.3"), "1.2.3")
        for bad in ("", "7a", "-1"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    build.validate_build_number(bad)

    def test_release_config_uses_example_placeholders(self):
        cfg = build.release_config()
        example = json.loads((build.ROOT / "host.example.json").read_bytes())
        self.assertEqual(cfg, example)
        self.assertIn("SHA256:REPLACE_WITH_", cfg["host_fingerprint"])
        self.assertIn("SHA256:REPLACE_WITH_", cfg["mac_fingerprint"])

    def test_config_validation(self):
        paired = json.loads((build.ROOT / "host.example.json").read_bytes())
        paired["host_fingerprint"] = "SHA256:" + "A" * 43
        paired["mac_fingerprint"] = "SHA256:" + "B" * 43
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "host.local.json"
            p.write_text(json.dumps(paired), encoding="utf-8")
            self.assertEqual(build.config(p), paired)
            bad = dict(paired, address="192.168.1.10")
            p.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                build.config(p)

    def _run_mocked_build(self, settings, **kwargs):
        calls = []

        def fake_run(cmd, **run_kwargs):
            calls.append(list(cmd))
            if cmd[0] == "swiftc":
                out_idx = cmd.index("-o") + 1
                binary = Path(cmd[out_idx])
                binary.parent.mkdir(parents=True, exist_ok=True)
                binary.write_bytes(b"FAKE_ARM64_BINARY")
            return mock.Mock(returncode=0)

        def fake_dmg(app, dmg_path, **dmg_kwargs):
            dmg_path = Path(dmg_path)
            dmg_path.parent.mkdir(parents=True, exist_ok=True)
            dmg_path.write_bytes(b"FAKE_UDZO_DMG")
            return dmg_path

        with mock.patch.object(build.subprocess, "run", side_effect=fake_run), mock.patch.object(
            build, "create_dmg", side_effect=fake_dmg
        ):
            with tempfile.TemporaryDirectory() as work:
                outputs = build.build(settings, Path(work), **kwargs)
                return outputs, calls

    def test_release_build_outputs_and_checksums(self):
        with tempfile.TemporaryDirectory() as out:
            out_dir = Path(out) / "dist"
            outputs, calls = self._run_mocked_build(
                build.release_config(),
                version="v3.2.0-preview.1",
                build_number="42",
                sign_identity="-",
                optimize=True,
                make_dmg=True,
                out_dir=out_dir,
                release_mode=True,
            )
            swift_cmd = next(c for c in calls if c[0] == "swiftc")
            self.assertIn("-O", swift_cmd)
            sign_cmd = next(c for c in calls if c[0] == "codesign" and "--force" in c)
            self.assertIn("-", sign_cmd)
            self.assertNotIn("runtime", sign_cmd)

            app_zip = outputs["app_zip"]
            resident_zip = outputs["resident_zip"]
            installer = outputs["installer"]
            dmg = outputs["dmg"]
            checksums = outputs["checksums"]

            self.assertEqual(app_zip.name, "WinDeskPreview-3.2.0-preview.1-macos-arm64.zip")
            self.assertEqual(resident_zip.name, "WinDeskPreview-3.2.0-preview.1-Resident.zip")
            self.assertEqual(installer.name, "InstallWinDeskPreview-3.2.0-preview.1-macos-arm64.command")
            self.assertEqual(dmg.name, "WinDeskPreview-3.2.0-preview.1-macos-arm64.dmg")
            self.assertEqual(checksums.name, "SHA256SUMS.txt")

            with zipfile.ZipFile(app_zip) as z:
                info = plistlib.loads(z.read("WinDesk Preview.app/Contents/Info.plist"))
                self.assertEqual(info["CFBundleShortVersionString"], "3.2.0")
                self.assertEqual(info["CFBundleVersion"], "42")
                self.assertEqual(info["CFBundleGetInfoString"], "WinDesk Preview 3.2.0-preview.1")
                host_data = json.loads(z.read("WinDesk Preview.app/Contents/Resources/host.json"))
                self.assertIn("SHA256:REPLACE_WITH_", host_data["host_fingerprint"])

            with zipfile.ZipFile(resident_zip) as z:
                names = set(z.namelist())
                for required in ("resident.py", "desktop_agent.py", "RESIDENT.md", "DESKTOP_AGENT.md"):
                    self.assertIn(required, names)

            installer_raw = installer.read_bytes()
            self.assertNotIn(b"\r\n", installer_raw.split(b"__WINDESK_BUNDLE__", 1)[0])
            installer_text = installer_raw.decode("utf-8", errors="ignore")
            self.assertIn("3.2.0-preview.1", installer_text)
            self.assertNotIn("@@VERSION@@", installer_text)
            self.assertNotIn("@@HASH@@", installer_text)
            zip_sha = hashlib.sha256(app_zip.read_bytes()).hexdigest()
            self.assertIn(zip_sha, installer_text)

            lines = [line for line in checksums.read_text(encoding="utf-8").splitlines() if line]
            self.assertEqual(len(lines), 4)
            for line in lines:
                digest, fname = line.split("  ", 1)
                self.assertEqual(digest, hashlib.sha256((out_dir / fname).read_bytes()).hexdigest())

    def test_developer_id_codesign_flags(self):
        with tempfile.TemporaryDirectory() as out:
            _, calls = self._run_mocked_build(
                build.release_config(),
                version="3.0.1",
                build_number="8",
                sign_identity="Developer ID Application: Test",
                optimize=True,
                make_dmg=False,
                out_dir=Path(out) / "dist",
                release_mode=True,
            )
            sign_cmd = next(c for c in calls if c[0] == "codesign" and "--force" in c)
            self.assertIn("--options", sign_cmd)
            self.assertIn("runtime", sign_cmd)
            self.assertIn("--timestamp", sign_cmd)
            self.assertIn("Developer ID Application: Test", sign_cmd)

    def test_default_paired_build_backwards_compatible(self):
        paired = json.loads((build.ROOT / "host.example.json").read_bytes())
        paired["host_fingerprint"] = "SHA256:" + "A" * 43
        paired["mac_fingerprint"] = "SHA256:" + "B" * 43
        with tempfile.TemporaryDirectory() as tmp_build:
            with mock.patch.object(build, "BUILD", Path(tmp_build)):
                outputs, _ = self._run_mocked_build(paired)
                self.assertEqual(outputs["app_zip"].name, "WinDeskPreview.zip")
                self.assertEqual(outputs["resident_zip"].name, "WinDeskPreview-Resident.zip")
                self.assertEqual(outputs["installer"].name, "InstallWinDeskPreview.command")
                self.assertTrue(outputs["app_zip"].is_file())
                self.assertTrue(outputs["resident_zip"].is_file())
                self.assertTrue(outputs["installer"].is_file())


if __name__ == "__main__":
    unittest.main()
