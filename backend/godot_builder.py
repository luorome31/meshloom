"""Godot 4.4.1 sandboxed import / boot / Web export + Chromium visual verification."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import REPO_ROOT

TOOLS_DIR = REPO_ROOT / ".tools"
GODOT_VERSION = "4.4.1.stable"
CSP = (
    "default-src 'self' blob: data:; script-src 'self' blob: 'unsafe-inline' 'unsafe-eval' 'wasm-unsafe-eval'; "
    "style-src 'self' 'unsafe-inline'; connect-src 'self' blob: data:; object-src 'none'; "
    "base-uri 'none'; form-action 'none'"
)
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")
_ERROR_RE = re.compile(r"(?m)^\s*(?:SCRIPT ERROR|Parse Error|FATAL|ERROR):.*$")
_SKIP_NAMES = {".git", ".godot", "__pycache__"}


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text or "")


def discover_tools() -> tuple[Path, Path, str]:
    """Locate the Godot editor, export templates and Chromium binary."""
    editor = Path(os.environ.get("GODOT_BIN", str(TOOLS_DIR / "godot")))
    if not editor.exists():
        found = shutil.which("godot4") or shutil.which("godot")
        if found:
            editor = Path(found)
    template = Path(
        os.environ.get("GODOT_TEMPLATES", str(TOOLS_DIR / "share/godot/export_templates" / GODOT_VERSION))
    )
    if not template.exists():
        template = Path.home() / ".local/share/godot/export_templates" / GODOT_VERSION
    browser = (
        os.environ.get("CHROME_BIN")
        or shutil.which("google-chrome")
        or shutil.which("chromium")
        or shutil.which("chromium-browser")
    )
    if not browser:
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as pw:
                browser = pw.chromium.executable_path
        except Exception:  # noqa: BLE001 - optional playwright fallback
            browser = ""
    try:
        editor_resolved = editor.resolve()
    except OSError:
        editor_resolved = editor
    try:
        template_resolved = template.resolve()
    except OSError:
        template_resolved = template
    return editor_resolved, template_resolved, str(browser or "")


def check_environment() -> dict[str, Any]:
    """Return human-readable status for Godot, templates, browser and bubblewrap."""
    editor, template, browser = discover_tools()
    try:
        version = subprocess.check_output([str(editor), "--version"], text=True, timeout=8).strip()
        if not version.startswith(GODOT_VERSION):
            godot = f"缺少 Godot {GODOT_VERSION}，检测到 {version}"
        else:
            godot = version
    except (OSError, subprocess.SubprocessError):
        godot = f"缺少 Godot {GODOT_VERSION}"
    template_status = (
        "Web 单线程模板就绪"
        if (template / "web_nothreads_release.zip").is_file()
        else "缺少 Web 导出模板"
    )
    browser_status = "Chromium 就绪" if browser and Path(browser).is_file() else "缺少 Chromium"
    return {
        "godot": godot,
        "template": template_status,
        "browser": browser_status,
        "bwrap": shutil.which("bwrap") is not None,
    }


_IGNORED_HEADLESS_ERRORS = (
    'ERROR: Parameter "t" is null.',
)


def _error_lines(log: str) -> list[str]:
    seen: set[str] = set()
    lines: list[str] = []
    for match in _ERROR_RE.finditer(log or ""):
        line = match.group(0).strip()
        if any(ignored in line for ignored in _IGNORED_HEADLESS_ERRORS):
            continue
        if line and line not in seen:
            seen.add(line)
            lines.append(line[:400])
        if len(lines) >= 12:
            break
    return lines


def _bwrap_command(editor: Path, template: Path, src: Path, out: Path, args: list[str]) -> list[str]:
    cmd = [
        "bwrap",
        "--die-with-parent",
        "--unshare-all",
        "--new-session",
        "--clearenv",
        "--setenv",
        "HOME",
        "/tmp",
        "--setenv",
        "LANG",
        "C.UTF-8",
        "--setenv",
        "XDG_DATA_HOME",
        "/tmp/data",
        "--symlink",
        "usr/bin",
        "/bin",
        "--ro-bind",
        "/usr",
        "/usr",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
    ]
    if Path("/etc/fonts").is_dir():
        cmd += ["--ro-bind", "/etc/fonts", "/etc/fonts"]
    cmd += [
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--ro-bind",
        str(editor),
        "/godot",
        "--bind",
        str(src),
        "/game",
        "--bind",
        str(out),
        "/out",
    ]
    if template.is_dir():
        cmd += ["--ro-bind", str(template), "/tmp/data/godot/export_templates/" + GODOT_VERSION]
    cmd += ["--chdir", "/game", "/godot", "--headless", "--path", "/game", *args]
    return cmd


def _looks_like_bwrap_failure(log: str) -> bool:
    lowered = (log or "").lower()
    markers = (
        "bwrap:",
        "creating new namespace failed",
        "no permissions to create",
        "operation not permitted",
        "failed to setup",
        "setting up uid map",
    )
    return any(marker in lowered for marker in markers)


def _direct_godot(
    editor: Path, template: Path, src: Path, out: Path, args: list[str], timeout: int
) -> tuple[str, int, str]:
    """Run Godot without bubblewrap using an isolated HOME / XDG_DATA_HOME."""
    tmp_root = Path(tempfile.mkdtemp(prefix="zaojingtai-godot-"))
    try:
        home = tmp_root / "home"
        data_home = tmp_root / "data"
        home.mkdir(parents=True, exist_ok=True)
        data_home.mkdir(parents=True, exist_ok=True)
        if template.is_dir():
            dest = data_home / "godot" / "export_templates" / GODOT_VERSION
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.symlink(str(template), str(dest))
            except OSError:
                shutil.copytree(template, dest, dirs_exist_ok=True)
        translated = []
        for arg in args:
            if arg == "/out" or arg.startswith("/out/"):
                translated.append(str(out) + arg[len("/out") :])
            else:
                translated.append(arg)
        env = {
            "HOME": str(home),
            "XDG_DATA_HOME": str(data_home),
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "PATH": "/usr/local/bin:/usr/bin:/bin",
        }
        try:
            proc = subprocess.run(
                [str(editor), "--headless", "--path", str(src), *translated],
                cwd=str(src),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
                timeout=timeout,
                check=False,
            )
            return _strip_ansi(proc.stdout), proc.returncode, "direct"
        except subprocess.TimeoutExpired as exc:
            output = exc.stdout if isinstance(exc.stdout, str) else ""
            return _strip_ansi(output) + f"\nGodot 执行超时（{timeout} 秒）", 124, "direct"
        except OSError as exc:
            return f"无法启动 Godot：{exc}", 127, "direct"
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def _run_godot(
    src: Path, out: Path, args: list[str], timeout: int = 120
) -> tuple[str, int, str]:
    """Run headless Godot inside bwrap, falling back to a direct isolated run."""
    editor, template, _ = discover_tools()
    if not editor.exists():
        return f"缺少 Godot {GODOT_VERSION}", 127, "direct"
    if shutil.which("bwrap"):
        cmd = _bwrap_command(editor, template, src, out, args)
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
                timeout=timeout,
                check=False,
            )
            log = _strip_ansi(proc.stdout)
            if proc.returncode != 0 and _looks_like_bwrap_failure(log):
                note = "[harness] bwrap 沙箱不可用，已回退为直接运行 Godot\n"
                direct_log, rc, _ = _direct_godot(editor, template, src, out, args, timeout)
                return note + direct_log, rc, "direct"
            return log, proc.returncode, "bwrap"
        except subprocess.TimeoutExpired as exc:
            output = exc.stdout if isinstance(exc.stdout, str) else ""
            return _strip_ansi(output) + f"\nGodot 执行超时（{timeout} 秒）", 124, "bwrap"
        except OSError:
            pass
    note = "[harness] 未找到 bwrap，已回退为直接运行 Godot\n"
    direct_log, rc, mode = _direct_godot(editor, template, src, out, args, timeout)
    return note + direct_log, rc, mode


def _copy_project(src: Path, dest: Path) -> None:
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in _SKIP_NAMES]
        for name in dirs + files:
            path = Path(root) / name
            if path.is_symlink():
                raise ValueError("工程包含符号链接，需移除后再构建")
    shutil.copytree(
        src,
        dest,
        ignore=shutil.ignore_patterns(".git", ".godot", "__pycache__"),
        symlinks=False,
    )


@contextmanager
def _test_origin(web: Path) -> Iterator[str]:
    class StaticGame(SimpleHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            pass

        def end_headers(self) -> None:
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("Cross-Origin-Resource-Policy", "cross-origin")
            self.send_header("X-Content-Type-Options", "nosniff")
            super().end_headers()

    with ThreadingHTTPServer(("127.0.0.1", 0), partial(StaticGame, directory=str(web))) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/"
        finally:
            server.shutdown()
            thread.join(timeout=3)


def _browser_verify(web: Path, screenshot_path: Path | None) -> tuple[bool, list[str], str]:
    errors: list[str] = []
    ready: list[str] = []
    log_line = ""
    if screenshot_path is not None:
        screenshot_path.parent.mkdir(parents=True, exist_ok=True)
    _, _, browser_bin = discover_tools()
    if not browser_bin or not Path(browser_bin).is_file():
        return False, ["缺少 Chromium 浏览器"], ""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001 - report playwright import failures
        return False, [f"Playwright 不可用：{exc}"], ""

    with _test_origin(web) as origin, sync_playwright() as pw:
        browser = None
        try:
            browser = pw.chromium.launch(
                executable_path=browser_bin,
                args=[
                    "--enable-unsafe-swiftshader",
                    "--use-angle=swiftshader",
                    "--disable-dev-shm-usage",
                    "--no-sandbox",
                ],
            )
            page = browser.new_page(
                viewport={"width": 1280, "height": 720},
                service_workers="block",
            )
            page.context.route(
                "**/*",
                lambda route: (
                    route.continue_() if route.request.url.startswith(origin) else route.abort()
                ),
            )

            def on_console(message: Any) -> None:
                text = message.text or ""
                if text.startswith("HARNESS_READY "):
                    ready.append(text)
                if (
                    message.type == "error"
                    or "SCRIPT ERROR:" in text
                    or text.startswith("ERROR:")
                ) and text not in errors:
                    errors.append(text)

            page.on("console", on_console)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(origin + "index.html", timeout=30000, wait_until="domcontentloaded")

            deadline = time.monotonic() + 45
            canvas_seen_at: float | None = None
            canvas_visible = False
            while not errors and not ready and time.monotonic() < deadline:
                try:
                    visible = page.locator("canvas").first.is_visible()
                except Exception:  # noqa: BLE001 - playwright evaluation may fail during load
                    visible = False
                if visible:
                    if canvas_seen_at is None:
                        canvas_seen_at = time.monotonic()
                    elif time.monotonic() - canvas_seen_at >= 1.5:
                        canvas_visible = True
                        break
                else:
                    canvas_seen_at = None
                page.wait_for_timeout(150)
            page.wait_for_timeout(400)

            web_ready = bool(ready or canvas_visible) and not errors
            if not web_ready:
                if errors:
                    reason = " / ".join(errors[:5])
                else:
                    try:
                        body_text = page.locator("body").inner_text()[:500]
                    except Exception:  # noqa: BLE001 - page may be closed or navigating
                        body_text = ""
                    reason = body_text or "主场景首帧超时"
                if reason not in errors:
                    errors.append(reason[:1500])
            if ready:
                log_line = "Chromium · " + ready[0]
            elif canvas_visible:
                log_line = "Chromium · canvas 可见（未收到 HARNESS_READY）"
            if screenshot_path is not None:
                try:
                    page.screenshot(path=str(screenshot_path), type="png")
                except Exception as exc:  # noqa: BLE001 - screenshot failure is reported
                    errors.append(f"截图失败：{exc}")
                    web_ready = False
        except Exception as exc:  # noqa: BLE001 - convert playwright failures to errors
            if not errors:
                errors.append(f"浏览器验证失败：{exc}")
            web_ready = False
        finally:
            if browser is not None:
                try:
                    browser.close()
                except Exception:  # noqa: BLE001, S110 - best-effort cleanup
                    pass
    return web_ready, errors, log_line


def _write_zip(folder: Path, zip_path: Path, exclude: set[str] | None = None) -> None:
    excluded = exclude or set()
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    entries: list[tuple[Path, str]] = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(folder)
        rel_posix = rel.as_posix()
        if rel_posix in excluded or any(part in _SKIP_NAMES for part in rel.parts):
            continue
        entries.append((path, rel_posix))
    tmp_path = zip_path.with_name("." + zip_path.name + ".tmp")
    with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED, compresslevel=2) as archive:
        for path, rel_posix in entries:
            archive.write(path, rel_posix)
    os.replace(tmp_path, zip_path)


def build_project(
    work_dir: str | os.PathLike[str],
    out_preview_dir: str | os.PathLike[str],
    screenshot_path: str | os.PathLike[str] | None,
    export_web: bool = True,
) -> dict[str, Any]:
    """Import, boot-check, export Web, and verify in Chromium; never raises."""
    started_at = time.monotonic()
    errors: list[str] = []
    logs: list[str] = []
    result: dict[str, Any] = {
        "ok": False,
        "imported": False,
        "started": False,
        "web_ready": False,
        "errors": errors,
        "log": "",
        "screenshot_path": None,
        "duration_ms": 0,
    }
    work = Path(work_dir)
    preview_dir = Path(out_preview_dir)
    shot = Path(screenshot_path) if screenshot_path else None

    def finalize() -> dict[str, Any]:
        result["duration_ms"] = int((time.monotonic() - started_at) * 1000)
        result["log"] = "\n".join(part for part in logs if part).strip()[-12000:]
        result["errors"] = errors[:20]
        if shot is not None and shot.is_file():
            result["screenshot_path"] = str(shot)
        if export_web:
            result["ok"] = bool(
                result["imported"]
                and result["started"]
                and result["web_ready"]
                and not result["errors"]
            )
        else:
            result["ok"] = bool(result["imported"] and result["started"] and not result["errors"])
        return result

    if not work.is_dir():
        errors.append("工程目录不存在")
        return finalize()

    with tempfile.TemporaryDirectory(prefix="zaojingtai-build-") as tmp:
        tmp_path = Path(tmp)
        project = tmp_path / "project"
        out = tmp_path / "out"
        out.mkdir()
        try:
            _copy_project(work, project)
        except Exception as exc:  # noqa: BLE001 - copy errors are reported in result
            errors.append(str(exc))
            return finalize()

        # Step 1: import resources
        log1, rc1, mode1 = _run_godot(project, out, ["--import"], timeout=120)
        logs.append(log1)
        if mode1 == "direct" and "已回退为直接运行 Godot" not in log1:
            logs.append("[harness] 未使用 bwrap 沙箱，已直接运行 Godot")
        import_errors = _error_lines(log1)
        if rc1 != 0 or import_errors:
            errors.append("工程导入失败")
            errors.extend(import_errors[:6] or [log1.strip()[-600:] or f"Godot 返回 {rc1}"])
            return finalize()
        result["imported"] = True

        # Step 2: headless scene boot check
        log2, rc2, _ = _run_godot(project, out, ["--quit-after", "10"], timeout=90)
        logs.append(log2)
        boot_errors = _error_lines(log2)
        marker = next(
            (line.strip() for line in log2.splitlines() if line.strip().startswith("HARNESS_READY")),
            "",
        )
        if not marker:
            errors.append("主场景未报告 HARNESS_READY（首帧未就绪）")
        if rc2 != 0:
            errors.append(f"主场景启动失败（Godot 返回 {rc2}）")
        if boot_errors:
            errors.extend(boot_errors[:6])
        result["started"] = bool(marker) and rc2 == 0 and not boot_errors

        # Step 3: Web export
        if export_web:
            log3, rc3, _ = _run_godot(
                project, out, ["--export-release", "Web", "/out/index.html"], timeout=180
            )
            logs.append(log3)
            export_errors = _error_lines(log3)
            required = ("index.html", "index.wasm", "index.js", "index.pck")
            missing = [name for name in required if not (out / name).is_file()]
            if rc3 != 0 or export_errors or missing:
                detail = f"（缺少 {', '.join(missing)}）" if missing else ""
                errors.append("Web 导出失败" + detail)
                if export_errors:
                    errors.extend(export_errors[:6])
                elif rc3 != 0:
                    errors.append(log3.strip()[-600:] or f"Godot 返回 {rc3}")
            else:
                try:
                    if preview_dir.exists():
                        shutil.rmtree(preview_dir)
                    preview_dir.mkdir(parents=True, exist_ok=True)
                    for item in sorted(out.iterdir()):
                        if item.is_file() and not item.is_symlink():
                            shutil.copyfile(item, preview_dir / item.name)
                    _write_zip(preview_dir, preview_dir / "web.zip", exclude={"web.zip"})
                    web_ready, browser_errors, browser_log = _browser_verify(preview_dir, shot)
                    if browser_log:
                        logs.append(browser_log)
                    result["web_ready"] = web_ready
                    if not web_ready:
                        errors.extend(browser_errors[:6] or ["Web 预览验证失败"])
                except Exception as exc:  # noqa: BLE001 - preview errors are reported in result
                    errors.append(f"Web 预览处理失败：{exc}")

    return finalize()


def create_source_zip(work_dir: str | os.PathLike[str], zip_path: str | os.PathLike[str]) -> str:
    """Zip the Godot project excluding ``.git/`` and ``.godot/``."""
    work = Path(work_dir)
    target = Path(zip_path)
    _write_zip(work, target)
    return str(target)


def launch_native_godot(work_dir: str | os.PathLike[str], editor: bool = False) -> dict[str, Any]:
    """Spawn the native Godot player or editor detached from the sidecar."""
    work = Path(work_dir)
    if not work.is_dir():
        raise FileNotFoundError("工程目录不存在")
    editor_bin, _, _ = discover_tools()
    if not editor_bin.exists():
        raise RuntimeError(f"缺少 Godot {GODOT_VERSION}")
    if editor:
        cmd = [str(editor_bin), "-e", "--path", str(work)]
    else:
        cmd = [str(editor_bin), "--path", str(work)]
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(work),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        raise RuntimeError(f"无法启动 Godot：{exc}") from None
    return {
        "ok": True,
        "pid": proc.pid,
        "mode": "editor" if editor else "play",
        "command": cmd,
    }
