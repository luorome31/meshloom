"""Loopback only. Serve the Web export on a separate origin without API routes."""

import re
import threading
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import build, services

STATIC = Path(__file__).resolve().parents[1] / "static"

# Notify the parent once without intercepting input or disclosing any key data.
# This listener is only served in the embedded preview, never in the exported ZIP.
PLAY_INPUT = b"""<script>
(() => {
  const listener = new AbortController();
  for (const type of ['pointerdown', 'keydown']) {
    window.addEventListener(type, event => {
      if (!event.isTrusted || event.target.id !== 'canvas') return;
      parent.postMessage('harness:play-input', '*');
      listener.abort();
    }, {capture: true, signal: listener.signal});
  }
})();
</script>"""


def applications(engine):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    preview = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        h = request.headers
        host = h.get("host", "")
        invalid = not re.fullmatch(r"(?:localhost|127\.0\.0\.1)(?::\d+)?", host)
        if (
            invalid
            or h.get("origin", f"http://{host}") != f"http://{host}"
            or h.get("sec-fetch-site") in ("cross-site", "same-site")
        ):
            return JSONResponse({"detail": "仅允许本机工作台访问"}, 403)
        if request.method == "POST" and int(h.get("content-length", "0")) > 23000000:
            return JSONResponse({"detail": "请求过大"}, 413)
        if (
            request.method == "POST"
            and h.get("content-length", "0") != "0"
            and not h.get("content-type", "").startswith("application/json")
        ):
            return JSONResponse({"detail": "需要 JSON"}, 415)
        try:
            response = await call_next(request)
        except (ValueError, KeyError, TypeError) as e:
            return JSONResponse({"detail": str(e)}, 400)
        response.headers.update(
            {
                "X-Frame-Options": "DENY",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
                "Content-Security-Policy": "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-src "
                + engine.preview
                + "; base-uri 'none'; object-src 'none'",
            }
        )
        return response

    @app.get("/")
    def home():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC))

    @app.get("/api/settings")
    def settings():
        return services.settings(engine.root)

    @app.post("/api/settings")
    def configure(patch: dict):
        return services.configure(engine.root, patch)

    @app.post("/api/check")
    def check():
        return {**build.check(), **services.check(engine.root)}

    @app.get("/api/projects")
    def projects():
        return engine.projects()

    @app.post("/api/projects")
    def create(data: dict):
        return engine.create(data["image"], data["prompt"], data.get("limits"))

    @app.get("/api/projects/{pid}")
    def status(pid: str):
        return engine.get(pid)

    @app.get("/api/projects/{pid}/image")
    def image(pid: str):
        return FileResponse(engine.folder(pid) / "cache" / engine.get(pid)["ref"])

    @app.post("/api/projects/{pid}/{action}")
    def action(pid: str, action: str, data: dict | None = None):
        return engine.action(pid, action, data or {}, background=True)

    @app.get("/api/projects/{pid}/versions/{n}/{filename}")
    def download(pid: str, n: int, filename: str):
        file = engine.folder(pid) / "versions" / str(n) / filename
        if filename not in ("source.zip", "web.zip") or not file.is_file():
            return JSONResponse({"detail": "此版本没有对应产物"}, 404)
        return FileResponse(file, filename=f"{pid[:8]}-v{n}-{filename}")

    @preview.get("/{pid}/{n}/{filename}")
    def game(pid: str, n: int, filename: str, embedded: bool = False):
        if not re.fullmatch("[0-9a-f]{32}", pid) or not re.fullmatch(
            r"index[.][A-Za-z0-9_.-]+", filename
        ):
            return JSONResponse({}, 404)
        file = engine.root / "projects" / pid / "versions" / str(n) / "web" / filename
        if not file.is_file():
            return JSONResponse({}, 404)
        headers = {"Content-Security-Policy": build.CSP, "X-Content-Type-Options": "nosniff"}
        if embedded and filename == "index.html":
            html = file.read_bytes().replace(b"</body>", PLAY_INPUT + b"</body>", 1)
            return HTMLResponse(html, headers=headers)
        return FileResponse(file, headers=headers)

    return app, preview


def track_pending(engine, stop):
    # Re-query known jobs even after the creator stops or closes the page.
    while not stop.wait(30):
        for f in (engine.root / "projects").glob("*/project.json"):
            if stop.is_set():
                return
            try:
                pid = f.parent.name
                pending = any(
                    r.get("task_id")
                    and r["service"] == "meshy"
                    and r["status"] in ("unknown", "pending")
                    for r in services.ledger(engine.root, pid)
                )
                if pending and engine.get(pid)["status"] != "running":
                    services.reconcile(engine.root, pid)
            except (ValueError, OSError):
                continue


def serve(engine, port, game_port):
    app, web = applications(engine)
    # Bind both ports before accepting requests so previews never point at another process.
    import socket

    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", game_port))
        sock.listen()
        preview = uvicorn.Server(uvicorn.Config(web, log_level="warning"))
        thread = threading.Thread(target=preview.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        stop = threading.Event()
        threading.Thread(target=track_pending, args=(engine, stop), daemon=True).start()
        try:
            uvicorn.run(app, host="127.0.0.1", port=port, access_log=False)
        finally:
            stop.set()
            preview.should_exit = True
            thread.join(3)
