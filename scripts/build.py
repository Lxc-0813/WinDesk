"""Build a paired, locally signed WinDesk app or an unpaired macOS release package."""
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
import sys
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / ".build"
MACOS_DIR = ROOT / "macos"
BACKEND_DIR = ROOT / "backend"
SCRIPTS_DIR = ROOT / "scripts"
WIN_SCRIPTS_DIR = SCRIPTS_DIR / "windows"
ASSETS_DIR = ROOT / "assets"
DOCS_DIR = ROOT / "docs"
DEFAULT_VERSION = "3.0.1"
DEFAULT_BUILD = "7"


def normalize_version(raw):
    val = str(raw).strip()
    if val[:1] in ("v", "V"):
        val = val[1:]
    match = re.fullmatch(r"(\d+(?:\.\d+){1,2})(?:-[A-Za-z0-9][A-Za-z0-9.-]*)?", val)
    if not match:
        raise ValueError("无效的版本号: " + str(raw))
    return match.group(1), val


def validate_build_number(raw):
    val = str(raw).strip()
    if not re.fullmatch(r"\d+(?:\.\d+){0,2}", val):
        raise ValueError("无效的构建号: " + str(raw))
    return val


def release_config():
    data = json.loads((ROOT / "host.example.json").read_bytes())
    if not isinstance(data, dict) or not all(
        isinstance(v, str) and v.strip() == v and v for v in data.values()
    ):
        raise ValueError("host.example.json 格式无效。")
    return data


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


def write_checksums(files, output):
    output = Path(output)
    lines = []
    for f in sorted((Path(p) for p in files), key=lambda p: p.name):
        digest = hashlib.sha256(f.read_bytes()).hexdigest()
        lines.append(f"{digest}  {f.name}\n")
    output.write_text("".join(lines), encoding="utf-8")
    return output


def create_dmg(app, dmg_path, *, volname="WinDesk Preview", sign_identity="-"):
    app = Path(app)
    dmg_path = Path(dmg_path)
    dmg_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dmg_path.parent) as stage_tmp:
        stage = Path(stage_tmp)
        staged_app = stage / app.name
        if sys.platform == "darwin":
            subprocess.run(["ditto", str(app), str(staged_app)], check=True)
        else:
            shutil.copytree(app, staged_app)
        os.symlink("/Applications", stage / "Applications")
        cmd = [
            "hdiutil", "create", "-volname", volname,
            "-srcfolder", str(stage), "-ov", "-format", "UDZO", str(dmg_path),
        ]
        last_err = None
        for attempt in range(3):
            try:
                subprocess.run(cmd, check=True)
                last_err = None
                break
            except subprocess.CalledProcessError as exc:
                last_err = exc
                if attempt < 2:
                    time.sleep(2)
        if last_err is not None:
            raise last_err
    if sign_identity != "-":
        subprocess.run(
            ["codesign", "--force", "--sign", sign_identity, "--timestamp", str(dmg_path)],
            check=True,
        )
    return dmg_path


def build(
    settings,
    work,
    *,
    version=DEFAULT_VERSION,
    build_number=DEFAULT_BUILD,
    sign_identity="-",
    optimize=False,
    make_dmg=False,
    out_dir=None,
    release_mode=False,
):
    short_version, display_version = normalize_version(version)
    build_num = validate_build_number(build_number)

    work = Path(work)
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
        "desktop_service.py", "desktop_agent.py", "remote-helper.py",
    ):
        shutil.copyfile(BACKEND_DIR / name, resources / name)
    for name in (
        "desktop-relay.ps1", "remote-helper.ps1", "route.ps1", "resident-relay.ps1",
    ):
        shutil.copyfile(WIN_SCRIPTS_DIR / name, resources / name)
    shutil.copyfile(SCRIPTS_DIR / "ssh.zsh", resources / "ssh.zsh")
    shutil.copyfile(ASSETS_DIR / "AppIcon.icns", resources / "AppIcon.icns")
    web_src = ROOT / "mobile" / "web"
    if web_src.is_dir():
        shutil.copytree(web_src, resources / "mobile" / "web")
    (resources / "host.json").write_text(json.dumps(settings, ensure_ascii=False), encoding="utf-8")
    info = dict(
        CFBundleIdentifier="local.winworker.windesk.preview",
        CFBundleName="WinDesk Preview",
        CFBundleDisplayName="WinDesk Preview",
        CFBundleExecutable="WinDeskPreview",
        CFBundlePackageType="APPL",
        CFBundleShortVersionString=short_version,
        CFBundleVersion=build_num,
        CFBundleGetInfoString=f"WinDesk Preview {display_version}",
        NSHighResolutionCapable=True,
        NSPrincipalClass="NSApplication",
        NSLocalNetworkUsageDescription="通过 SSH 连接已配对的 Windows，查看项目并运行 Codex。",
        CFBundleIconFile="AppIcon",
        LSMinimumSystemVersion="15.0",
        CFBundleDevelopmentRegion="zh_CN",
    )
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
    swift_cmd = [
        "swiftc", "-target", "arm64-apple-macosx15.0", "-swift-version", "5",
        "-parse-as-library", "-module-cache-path", str(BUILD / "module-cache"),
    ]
    if optimize:
        swift_cmd.append("-O")
    swift_cmd.extend([
        str(MACOS_DIR / name)
        for name in ("Core.swift", "Chat.swift", "WorkbenchViews.swift", "Main.swift")
    ])
    swift_cmd.extend(["-o", str(binary)])
    subprocess.run(swift_cmd, cwd=ROOT, check=True)
    if sign_identity == "-":
        subprocess.run(["codesign", "--force", "--sign", "-", str(app)], check=True)
    else:
        subprocess.run([
            "codesign", "--force", "--options", "runtime", "--timestamp",
            "--sign", sign_identity, str(app),
        ], check=True)
    subprocess.run(["codesign", "--verify", "--strict", "--deep", str(app)], check=True)

    archive = work / "WinDeskPreview.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for f in sorted(app.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(work))
    resident_zip_tmp = work / "WinDeskPreview-Resident.zip"
    with zipfile.ZipFile(resident_zip_tmp, "w", compression=zipfile.ZIP_DEFLATED) as worker:
        for name in (
            "desk.py", "common.py", "automation.py", "resident.py", "governance.py",
            "desktop_ipc.py", "desktop_win32.py", "desktop_browser.py",
            "desktop_service.py", "desktop_agent.py",
        ):
            worker.write(BACKEND_DIR / name, name)
        for name in (
            "desktop-relay.ps1", "install-resident.ps1", "install-desktop-agent.ps1",
        ):
            worker.write(WIN_SCRIPTS_DIR / name, name)
        worker.write(DOCS_DIR / "resident.md", "RESIDENT.md")
        worker.write(DOCS_DIR / "desktop-agent.md", "DESKTOP_AGENT.md")
    raw = archive.read_bytes()
    header = (SCRIPTS_DIR / "install.zsh").read_text(encoding="utf-8").replace("\r\n", "\n")
    header = header.replace("@@VERSION@@", display_version).replace(
        "@@HASH@@", hashlib.sha256(raw).hexdigest()
    )
    if not header.endswith("\n"):
        header += "\n"
    installer = work / "InstallWinDeskPreview.command"
    installer.write_bytes(header.encode("utf-8") + base64.encodebytes(raw))
    installer.chmod(0o755 if release_mode else 0o700)

    if out_dir is None:
        BUILD.mkdir(exist_ok=True)
        app_zip_out = BUILD / "WinDeskPreview.zip"
        resident_zip_out = BUILD / "WinDeskPreview-Resident.zip"
        installer_out = BUILD / "InstallWinDeskPreview.command"
        archive.replace(app_zip_out)
        resident_zip_tmp.replace(resident_zip_out)
        installer.replace(installer_out)
        outputs = dict(
            app_zip=app_zip_out,
            resident_zip=resident_zip_out,
            installer=installer_out,
        )
        if make_dmg:
            outputs["dmg"] = create_dmg(
                app, BUILD / "WinDeskPreview.dmg", sign_identity=sign_identity
            )
        if release_mode:
            print(f"已构建 WinDesk Preview {display_version} 发布产物到 {BUILD}")
        else:
            print("已构建 .build/InstallWinDeskPreview.command 和 .build/WinDeskPreview.zip，包含本机配对信息。")
        return outputs

    dest = Path(out_dir)
    dest.mkdir(parents=True, exist_ok=True)
    app_zip_out = dest / f"WinDeskPreview-{display_version}-macos-arm64.zip"
    resident_zip_out = dest / f"WinDeskPreview-{display_version}-Resident.zip"
    installer_out = dest / f"InstallWinDeskPreview-{display_version}-macos-arm64.command"
    shutil.copy2(archive, app_zip_out)
    shutil.copy2(resident_zip_tmp, resident_zip_out)
    shutil.copy2(installer, installer_out)
    produced = [app_zip_out, resident_zip_out, installer_out]
    outputs = dict(
        app_zip=app_zip_out,
        resident_zip=resident_zip_out,
        installer=installer_out,
    )
    if make_dmg:
        dmg_out = dest / f"WinDeskPreview-{display_version}-macos-arm64.dmg"
        create_dmg(app, dmg_out, sign_identity=sign_identity)
        produced.append(dmg_out)
        outputs["dmg"] = dmg_out
    checksums = write_checksums(produced, dest / "SHA256SUMS.txt")
    outputs["checksums"] = checksums
    print(f"已构建 WinDesk Preview {display_version} 发布产物到 {dest}: " + ", ".join(p.name for p in produced + [checksums]))
    return outputs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--release", action="store_true",
                        help="构建公开 Release 包（使用 host.example.json 模板，默认启用 -O 优化）")
    parser.add_argument("--optimize", action="store_true", help="启用 swiftc -O 发布优化")
    parser.add_argument("--version", default=DEFAULT_VERSION, help="发布版本号（如 3.0.1 或 v3.0.1-preview.1）")
    parser.add_argument("--build-number", default=DEFAULT_BUILD, help="CFBundleVersion 构建号")
    parser.add_argument("--sign-identity", default="-", help="codesign 证书身份（默认 - 为 ad-hoc 签名）")
    parser.add_argument("--dmg", action="store_true", help="同时生成 UDZO 格式的 macOS .dmg 安装镜像")
    parser.add_argument("--out-dir", type=Path, default=None, help="版本化发布产物输出目录（含 SHA256SUMS.txt）")
    args = parser.parse_args()
    if args.release:
        os.umask(0o022)
        settings = config(args.config) if args.config else release_config()
        optimize = True
    else:
        cfg_path = args.config or (ROOT / "host.local.json")
        if not cfg_path.is_file():
            parser.error("请从 host.example.json 复制并配置 host.local.json。")
        os.umask(0o077)
        settings = config(cfg_path)
        optimize = args.optimize
    BUILD.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BUILD) as path:
        build(
            settings,
            Path(path),
            version=args.version,
            build_number=args.build_number,
            sign_identity=args.sign_identity,
            optimize=optimize,
            make_dmg=args.dmg,
            out_dir=args.out_dir,
            release_mode=args.release,
        )
