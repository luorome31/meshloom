"""Exercise the real UI and loopback API in memory without binding a port."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from harness import build
from harness.engine import Engine
from harness.web import applications


def test_workbench(tmp_path):
    chrome = build.tools()[2]
    if not Path(chrome).exists():
        pytest.skip("install Chrome/Chromium or set CHROME_BIN")
    engine = Engine(tmp_path)
    app, _ = applications(engine)
    origin = "http://127.0.0.1"
    errors = []
    with TestClient(app, base_url=origin) as client, sync_playwright() as pw:

        def dispatch(route):
            req = route.request
            url = urlsplit(req.url)
            if url.netloc != "127.0.0.1":
                errors.append(req.url)
                return route.abort()
            response = client.request(
                req.method,
                url.path,
                content=req.post_data_buffer,
                headers={"content-type": req.headers.get("content-type", "")},
            )
            if response.is_error:
                errors.append((url.path, response.status_code))
            route.fulfill(
                status=response.status_code, headers=dict(response.headers), body=response.content
            )

        browser = pw.chromium.launch(executable_path=chrome)
        page = browser.new_page(reduced_motion="reduce")
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/*", dispatch)
        page.goto(origin)
        ui = page.locator
        expect(ui(".dropzone")).to_be_visible()
        for width in (320, 390, 820, 1360):
            page.set_viewport_size({"width": width, "height": 900})
            page.wait_for_function(
                "w => innerWidth === w && document.documentElement.scrollWidth <= w",
                arg=width,
                timeout=2500,
            )
            assert ui(".composer").evaluate("e => e.scrollWidth <= e.clientWidth")
        expect(ui(".limits-row")).to_be_hidden()
        ui(".composer-budget summary").click()
        ui('[data-fkey="composer-limit-openai"]').fill("1")
        page.get_by_text("小探险车", exact=True).click()
        ui("#modal-root .btn-primary").last.click()
        ui(".composer .chip").first.click()
        expect(ui("#prompt-input")).to_have_value("驾驶小车，在 60 秒内依次通过 3 个检查点")
        ui(".cta-row button").click()
        expect(ui(".plan-actions")).to_be_visible()
        expect(ui(".offline-note")).to_be_visible()
        ui(".subject-options summary").click()
        yaw = ui('[data-fkey="plan-yaw_degrees"]')
        yaw.fill("361")
        ui("[data-save-btn]").click()
        expect(yaw).to_be_focused()
        yaw.fill("180")
        ui("#plan-title").fill("山谷之旅")
        ui("[data-save-btn]").click()
        expect(ui("[data-plan-dirty]")).to_be_hidden()
        project = engine.get(engine.projects()[0]["id"])
        assert project["plan"]["yaw_degrees"] == 180
        assert project["plan"]["title"] == "山谷之旅"
        assert project["budget"]["openai"]["limit"] == 1
        ui('[data-nav="library"]').click()
        expect(ui(".project-card")).to_contain_text("山谷之旅")
        expect(ui(".composer")).to_have_count(0)
        ui('[data-nav="settings"]').click()
        ui(".mode-card").last.click()
        ui("[data-save-settings]").click()
        expect(ui("#mode-pill")).to_contain_text("在线计费")
        ui('[data-nav="home"]').click()
        expect(ui(".limits-row")).to_be_visible()
        expect(ui(".fineprint")).to_contain_text("产生费用")
        assert not errors
        browser.close()


def test_embedded_input_listener_is_preview_only(tmp_path):
    engine = Engine(tmp_path)
    _, preview = applications(engine)
    pid = "a" * 32
    folder = tmp_path / "projects" / pid / "versions" / "1" / "web"
    folder.mkdir(parents=True)
    html = b'<html><body><canvas id="canvas"></canvas></body></html>'
    (folder / "index.html").write_bytes(html)
    url = f"/{pid}/1/index.html"
    with TestClient(preview) as client:
        assert b"harness:play-input" in client.get(url + "?embedded=1").content
        assert client.get(url).content == html
        assert (folder / "index.html").read_bytes() == html
