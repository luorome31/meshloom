"""Build a private copy without network or host credentials. Verify the delivered bytes."""

import ast
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / ".tools"
VERSION = "4.4.1.stable"
CSP = (
    "default-src 'self' blob: data:; script-src 'self' blob: 'unsafe-inline' 'wasm-unsafe-eval'; "
    "style-src 'self' 'unsafe-inline'; connect-src 'self' blob: data:; object-src 'none'; base-uri 'none'; form-action 'none'"
)
EXTS = set(
    ".gd .gdshader .tres .tscn .scn .res .png .jpg .jpeg .webp .svg .ogg .wav .mp3 .glb .gltf .bin .ttf .otf .woff .woff2 .import .uid .material .mesh .anim .translation .csv .obj .mtl".split()
)


def source_files(path):
    for f in path.rglob("*"):
        rel = f.relative_to(path)
        if f.is_symlink():
            raise ValueError("工程包含符号链接，需移除后再构建")
        if any(p.startswith(".") for p in rel.parts) or not f.is_file():
            continue
        if f.name.lower() in {
            "secrets.json",
            "settings.json",
            "credentials.json",
            "ledger.json",
            "auth.json",
        }:
            continue
        if (
            str(rel)
            in {
                "project.godot",
                "export_presets.cfg",
                "README.md",
                "DELIVERY.md",
                "subject.json",
                "config.json",
                "plan.json",
                "harness.json",
            }
            or f.suffix.lower() in EXTS
            or str(rel) in ("version.txt", "assets/fonts/LICENSE.txt")
        ):
            yield rel


def tools():
    editor = Path(os.environ.get("GODOT_BIN", TOOLS / "godot"))
    if not editor.exists():
        editor = Path(shutil.which("godot4") or shutil.which("godot") or editor)
    template = Path(
        os.environ.get("GODOT_TEMPLATES", TOOLS / "share/godot/export_templates" / VERSION)
    )
    if not template.exists():
        template = Path.home() / ".local/share/godot/export_templates" / VERSION
    chrome = (
        os.environ.get("CHROME_BIN") or shutil.which("google-chrome") or shutil.which("chromium")
    )
    if not chrome:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            chrome = pw.chromium.executable_path
    return editor.resolve(), template.resolve(), chrome


def check():
    editor, template, browser = tools()
    try:
        version = subprocess.check_output([editor, "--version"], text=True, timeout=5).strip()
        if not version.startswith(VERSION):
            version = "缺少 Godot " + VERSION + "，检测到 " + version
    except (OSError, subprocess.SubprocessError):
        version = "缺少 Godot " + VERSION
    if not shutil.which("bwrap"):
        version += " · 缺少 bubblewrap"
    return dict(
        godot=version,
        template="Web 单线程模板就绪"
        if (template / "web_nothreads_release.zip").is_file()
        else "缺少 Web 导出模板",
        browser="Chromium 就绪" if Path(browser).is_file() else "缺少 Chromium",
    )


def validate_body(body):
    # The paid model may supply a small per-frame expression/branch program only.
    if not body.strip():
        return ""
    if len(body) > 6000 or re.search(r"[^\w\s.(),+*/%=<>!:#-]", body, re.ASCII):
        raise ValueError("规则包含不支持的字符")
    normalized = re.sub(r"(?m)^(\s*)var +", r"\1", body.replace(":=", "="))
    try:
        tree = ast.parse(normalized)
    except SyntaxError as exc:
        raise ValueError(f"规则第 {exc.lineno} 行无法解析") from None
    values = {
        "delta",
        "true",
        "false",
        "PI",
        "TAU",
        "game",
        "Vector3",
        "abs",
        "sin",
        "cos",
        "min",
        "max",
        "clamp",
        "lerp",
        "sqrt",
        "floor",
        "round",
        "int",
        "float",
        "randf",
        "randf_range",
        "is_zero_approx",
    }
    fields = {
        "player",
        "subject",
        "position",
        "global_position",
        "rotation",
        "x",
        "y",
        "z",
        "score",
        "speed",
        "time_left",
        "finish",
        "distance_to",
        "length",
        "normalized",
        "direction_to",
        "is_action_pressed",
        "move_toward",
    }
    for n in ast.walk(tree):
        if not isinstance(
            n,
            (
                ast.Module,
                ast.If,
                ast.Assign,
                ast.AugAssign,
                ast.Return,
                ast.Pass,
                ast.Expr,
                ast.Name,
                ast.Attribute,
                ast.Load,
                ast.Store,
                ast.Call,
                ast.Constant,
                ast.UnaryOp,
                ast.BinOp,
                ast.BoolOp,
                ast.Compare,
                ast.operator,
                ast.unaryop,
                ast.boolop,
                ast.cmpop,
            ),
        ):
            raise ValueError("规则仅支持条件、赋值和简单表达式")
        if isinstance(n, ast.Name):
            if isinstance(n.ctx, ast.Store) and n.id not in values and not n.id.startswith("_"):
                values.add(n.id)
            if n.id not in values:
                raise ValueError("规则禁止访问 " + n.id)
        if isinstance(n, ast.Attribute) and n.attr not in fields:
            raise ValueError("规则禁止访问 " + n.attr)
        if isinstance(n, ast.Constant) and type(n.value) not in (int, float, bool):
            raise ValueError("规则常量无效")
    return body


def sandbox(src, out, args, timeout=100):
    editor, template, _ = tools()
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
        "--ro-bind",
        "/etc/fonts",
        "/etc/fonts",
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
        cmd += [
            "--ro-bind",
            str(template),
            "/tmp/data/godot/export_templates/" + VERSION,
        ]
    cmd += ["--chdir", "/game", "/godot", "--headless", "--path", "/game", *args]
    p = subprocess.run(
        cmd,
        check=False,
        timeout=timeout,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )
    log = re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", p.stdout)
    if p.returncode or re.search(r"(?m)^\s*(?:SCRIPT ERROR|ERROR|Parse Error|FATAL):", log):
        raise ValueError(log[-4000:] or f"Godot 返回 {p.returncode}")
    return log


@contextmanager
def test_origin(web):
    class StaticGame(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def end_headers(self):
            self.send_header("Content-Security-Policy", CSP)
            super().end_headers()

    with ThreadingHTTPServer(("127.0.0.1", 0), partial(StaticGame, directory=str(web))) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/"
        finally:
            server.shutdown()
            thread.join()


def browser_check(web):
    from playwright.sync_api import sync_playwright

    errors, ready = [], []
    with test_origin(web) as origin, sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=tools()[2],
            args=[
                "--enable-unsafe-swiftshader",
                "--use-angle=swiftshader",
                "--disable-dev-shm-usage",
            ],
        )
        page = browser.new_page(service_workers="block")
        page.context.route(
            "**/*",
            lambda route: (
                route.continue_() if route.request.url.startswith(origin) else route.abort()
            ),
        )

        def on_console(m):

            if m.text.startswith("HARNESS_READY "):
                ready.append(m.text)
            if m.type == "error" or "SCRIPT ERROR:" in m.text or m.text.startswith("ERROR:"):
                errors.append(m.text)

        page.on("console", on_console)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(origin + "index.html", timeout=30000, wait_until="domcontentloaded")
        limit = time.monotonic() + 45
        while not errors and not ready and time.monotonic() < limit:
            page.wait_for_timeout(150)
        page.wait_for_timeout(400)
        if not ready or errors or not page.locator("canvas").first.is_visible():
            reason = " / ".join(errors) or (
                page.locator("body").inner_text()[:500] or "主场景首帧超时"
            )
            raise ValueError(reason[:1500])
        browser.close()
    return "Chromium · " + ready[0]


def archive(folder, path):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=2) as z:
        for f in sorted(folder.rglob("*")):
            if f.is_file() and not f.is_symlink():
                z.write(f, f.relative_to(folder))


def run(src, folder, report):
    result = dict(imported=False, started=False, web=False, log="", reason="")
    stage = "工程导入"
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        project = temp / "project"
        out = temp / "out"
        out.mkdir()
        shutil.copytree(src, project)
        try:
            report(stage)
            sandbox(project, out, ["--import"])
            result["imported"] = True
            stage = "主场景启动"
            report(stage)
            log = sandbox(project, out, ["--quit-after", "12"])
            marker = next(
                (line.strip() for line in log.splitlines() if line.startswith("HARNESS_READY ")), ""
            )
            if not marker.startswith(
                "HARNESS_READY " + (src / "version.txt").read_text().strip() + " "
            ):
                raise ValueError("主场景未报告首帧")
            stage = "Web 导出"
            report(stage)
            sandbox(project, out, ["--export-release", "Web", "/out/index.html"], 180)
            if not all((out / ("index." + ext)).is_file() for ext in ("html", "wasm", "js", "pck")):
                raise ValueError("缺少完整 Web 文件")
            web = folder / "web"
            web.mkdir()
            for f in out.iterdir():
                if f.name.startswith("index.") and f.is_file() and not f.is_symlink():
                    shutil.copyfile(f, web / f.name)
            shutil.copyfile(src / "DELIVERY.md", web / "README.txt")
            if (src / "assets/fonts/LICENSE.txt").exists():
                shutil.copyfile(src / "assets/fonts/LICENSE.txt", web / "FONT-LICENSE.txt")
            archive(web, folder / "web.zip")
            result["web"] = True
            stage = "浏览器启动"
            report(stage)
            result["log"] = browser_check(web)
            if not result["log"].endswith(marker):
                raise ValueError("Web 与源工程版本或配置不符")
            result["started"] = True
        except (InterruptedError, KeyboardInterrupt):
            raise
        except Exception as exc:
            result.update(reason=stage + "失败", log=str(exc)[-4000:])
    return result
