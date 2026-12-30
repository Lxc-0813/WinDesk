"""Build a paired, locally signed WinDesk app on Apple Silicon."""
import argparse
import base64
import hashlib
import ipaddress
import json
import ntpath
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / ".build"


def config(path):
    example = json.loads((ROOT / "host.example.json").read_bytes())
    data = json.loads(path.read_bytes())
    if set(data) != set(example) or not all(
        isinstance(v, str) and v.strip() == v and v for v in data.values()
    ):
        raise ValueError("请按 host.example.json 填写全部字段，不要加入密码或密钥。")
    if ipaddress.IPv4Address(data["address"]) not in ipaddress.IPv4Network("10.0.0.0/8"):
        raise ValueError("当前版本仅支持 10.x.x.x 地址。")
    for key in ("host_fingerprint", "mac_fingerprint"):
        if not re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", data[key]):
            raise ValueError("请核对公钥指纹字段 " + key)
    for key in ("user", "known_host"):
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", data[key]):
            raise ValueError("无效的主机名或账号字段 " + key)
    project = data["project"]
    if (not re.fullmatch(r'[A-Za-z]:\\[^:*?"<>|\x00-\x1f]+', project)
            or ntpath.normpath(project) != project
            or any(p.endswith((" ", ".")) for p in project.split("\\"))):
        raise ValueError("project 需要使用规范的 Windows 绝对目录路径。")
    # Only a plain executable path reaches the remote login shell.
    if not re.fullmatch(r"[A-Za-z]:\\(?:[A-Za-z0-9_.-]+\\)*codex\.(cmd|exe)",
                        data["codex"], re.IGNORECASE):
        raise ValueError("codex 应为不带空格和参数的 codex.cmd 或 codex.exe 绝对路径。")
    return data


def build(settings, work):
    app = work / "WinDesk Preview.app"
    resources = app / "Contents/Resources"
    binary = app / "Contents/MacOS/WinDeskPreview"
    resources.mkdir(parents=True)
    binary.parent.mkdir()
    for name in (
        "desk.py", "macenv.py", "common.py", "hosts.py", "files_git.py",
        "governance.py", "ecosystem.py", "automation.py", "memory.py",
        "project_io.py", "workbench.py", "agents.py", "orchestrator.py", "companion.py",
        "desktop_ipc.py", "desktop_win32.py", "desktop_browser.py",
        "desktop_service.py", "desktop_agent.py", "desktop-relay.ps1",
        "remote-helper.py", "remote-helper.ps1", "route.ps1",
        "resident-relay.ps1", "ssh.zsh", "AppIcon.icns",
    ):
        shutil.copyfile(ROOT / name, resources / name)
    web_src = ROOT / "mobile" / "web"
    if web_src.is_dir():
        shutil.copytree(web_src, resources / "mobile" / "web")
    (resources / "host.json").write_text(json.dumps(settings, ensure_ascii=False))
    info = dict(
        CFBundleIdentifier="local.winworker.windesk.preview",
        CFBundleName="WinDesk Preview",
        CFBundleDisplayName="WinDesk Preview",
        CFBundleExecutable="WinDeskPreview",
        CFBundlePackageType="APPL",
        CFBundleShortVersionString="3.0.1",
        CFBundleVersion="7",
        NSHighResolutionCapable=True,
        NSPrincipalClass="NSApplication",
        NSLocalNetworkUsageDescription="通过 SSH 连接已配对的 Windows，查看项目并运行 Codex。",
        CFBundleIconFile="AppIcon",
        LSMinimumSystemVersion="15.0",
        CFBundleDevelopmentRegion="zh_CN",
    )
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
    subprocess.run([
        "swiftc", "-target", "arm64-apple-macosx15.0", "-swift-version", "5",
        "-parse-as-library", "-module-cache-path", BUILD / "module-cache",
        "Core.swift", "Chat.swift", "WorkbenchViews.swift", "Main.swift", "-o", binary,
    ], cwd=ROOT, check=True)
    subprocess.run(["codesign", "--force", "--sign", "-", app], check=True)
    subprocess.run(["codesign", "--verify", "--strict", "--deep", app], check=True)

    archive = work / "WinDeskPreview.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for f in sorted(app.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(work))
    with zipfile.ZipFile(BUILD / "WinDeskPreview-Resident.zip", "w", zipfile.ZIP_DEFLATED) as worker:
        for name in (
            "desk.py", "common.py", "automation.py", "resident.py", "governance.py",
            "desktop_ipc.py", "desktop_win32.py", "desktop_browser.py",
            "desktop_service.py", "desktop_agent.py", "desktop-relay.ps1",
            "install-resident.ps1", "install-desktop-agent.ps1",
            "RESIDENT.md", "DESKTOP_AGENT.md",
        ):
            worker.write(ROOT / name, name)
    raw = archive.read_bytes()
    header = (ROOT / "install.zsh").read_text().replace("@@HASH@@", hashlib.sha256(raw).hexdigest())
    installer = work / "InstallWinDeskPreview.command"
    installer.write_bytes(header.encode() + base64.encodebytes(raw))
    installer.chmod(0o700)
    for f in (archive, installer):
        f.replace(BUILD / f.name)
    print("已构建 .build/InstallWinDeskPreview.command 和 .build/WinDeskPreview.zip，包含本机配对信息。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "host.local.json")
    args = parser.parse_args()
    if not args.config.is_file():
        parser.error("请从 host.example.json 复制并配置 host.local.json。")
    os.umask(0o077)
    settings = config(args.config)
    BUILD.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BUILD) as path:
        build(settings, Path(path))
