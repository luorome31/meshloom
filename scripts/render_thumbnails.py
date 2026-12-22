#!/usr/bin/env python3
"""Render crisp 512x512 studio-lit PNG thumbnails for every catalog asset.

Uses Playwright Chromium + Three.js (served from a local HTTP server with a
cached copy of three@0.169.0) to auto-frame each .glb model in an isometric
3/4 view over a dark neutral studio gradient with soft key/fill/rim lights
and ground contact shadow. Every generated PNG is verified with Pillow.
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import os
import shutil
import socketserver
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageStat

ROOT = Path(__file__).resolve().parent.parent
LIB_DIR = ROOT / "assets_library"
CATALOG_PATH = LIB_DIR / "catalog.json"
THUMBS_DIR = LIB_DIR / "thumbnails"

SIZE = 512
THREE_VERSION = "0.169.0"
THREE_CDN = f"https://cdn.jsdelivr.net/npm/three@{THREE_VERSION}"
THREE_FILES = [
    "build/three.module.js",
    "examples/jsm/loaders/GLTFLoader.js",
    "examples/jsm/utils/BufferGeometryUtils.js",
    "examples/jsm/environments/RoomEnvironment.js",
]

INDEX_HTML = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<style>
  html, body {
    margin: 0; padding: 0; width: 512px; height: 512px; overflow: hidden;
    background:
      radial-gradient(circle at 50% 34%, rgba(44, 50, 64, 0.55) 0%, rgba(20, 22, 27, 0) 58%),
      linear-gradient(160deg, #14161b 0%, #101217 52%, #0d0f13 100%);
  }
  canvas { display: block; width: 512px; height: 512px; }
</style>
<script type="importmap">
{ "imports": {
    "three": "/three/build/three.module.js",
    "three/addons/": "/three/examples/jsm/"
} }
</script>
</head>
<body>
<script type="module">
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

const SIZE = 512;

const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(1);
renderer.setSize(SIZE, SIZE);
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.12;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
document.body.appendChild(renderer.domElement);

const scene = new THREE.Scene();
const pmrem = new THREE.PMREMGenerator(renderer);
const envRT = pmrem.fromScene(new RoomEnvironment(), 0.04);
scene.environment = envRT.texture;
scene.environmentIntensity = 0.6;

const hemi = new THREE.HemisphereLight(0xdbe6ff, 0x252830, 0.5);
scene.add(hemi);

const key = new THREE.DirectionalLight(0xfff2e0, 2.7);
key.castShadow = true;
key.shadow.mapSize.set(1024, 1024);
key.shadow.bias = -0.0006;
key.shadow.normalBias = 0.03;
scene.add(key);
scene.add(key.target);

const fill = new THREE.DirectionalLight(0xb9d2ff, 0.85);
scene.add(fill);

const rim = new THREE.DirectionalLight(0xffffff, 1.5);
scene.add(rim);

const camera = new THREE.PerspectiveCamera(32, 1, 0.01, 4000);

const root = new THREE.Group();
scene.add(root);

// Soft radial contact-shadow blob (drawn under the real shadow-mapped shadow)
function makeBlobTexture() {
  const c = document.createElement('canvas');
  c.width = c.height = 256;
  const ctx = c.getContext('2d');
  const g = ctx.createRadialGradient(128, 128, 8, 128, 128, 124);
  g.addColorStop(0, 'rgba(0,0,0,0.42)');
  g.addColorStop(0.45, 'rgba(0,0,0,0.22)');
  g.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 256, 256);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}
const blobTexture = makeBlobTexture();

function disposeGroup(group) {
  group.traverse((obj) => {
    if (obj.geometry) obj.geometry.dispose();
    if (obj.material) {
      const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
      for (const m of mats) {
        for (const k of ['map', 'normalMap', 'roughnessMap', 'metalnessMap', 'emissiveMap', 'aoMap', 'alphaMap']) {
          if (m[k]) m[k].dispose();
        }
        m.dispose();
      }
    }
  });
  group.clear();
}

function clearScene() {
  disposeGroup(root);
}

function computeSafeBox(model) {
  // Robust AABB: union of geometry bounds transformed by matrixWorld.
  // Avoids NaN results from Box3.setFromObject on some malformed skin weights.
  const box = new THREE.Box3();
  const tmp = new THREE.Box3();
  model.updateMatrixWorld(true);
  model.traverse((o) => {
    if (!o.isMesh || !o.geometry) return;
    if (!o.geometry.boundingBox) o.geometry.computeBoundingBox();
    const gb = o.geometry.boundingBox;
    if (!gb || gb.isEmpty()) return;
    tmp.copy(gb).applyMatrix4(o.matrixWorld);
    const vals = [tmp.min.x, tmp.min.y, tmp.min.z, tmp.max.x, tmp.max.y, tmp.max.z];
    if (vals.every(Number.isFinite)) box.union(tmp);
  });
  return box;
}

const loader = new GLTFLoader();

window.renderModel = async function (url) {
  clearScene();
  const gltf = await loader.loadAsync(url);
  const model = gltf.scene;
  model.updateMatrixWorld(true);

  // Normalize: keep model scale, place bottom-center at world origin
  let box = computeSafeBox(model);
  if (box.isEmpty()) throw new Error('empty bounding box');
  let center = box.getCenter(new THREE.Vector3());
  model.position.x -= center.x;
  model.position.z -= center.z;
  model.position.y -= box.min.y;
  model.updateMatrixWorld(true);
  box = computeSafeBox(model);
  center = box.getCenter(new THREE.Vector3());
  const size = box.getSize(new THREE.Vector3());
  const radius = Math.max(size.length() * 0.5, 0.05);

  model.traverse((obj) => {
    if (obj.isMesh) {
      obj.castShadow = true;
      obj.receiveShadow = true;
      obj.frustumCulled = false;
      const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
      for (const m of mats) {
        if (!m) continue;
        if (m.map) m.map.anisotropy = 4;
        m.envMapIntensity = 0.75;
        if ('metalness' in m && m.metalness > 0.85) m.metalness = 0.85;
        if ('roughness' in m && m.roughness < 0.18) m.roughness = 0.18;
        m.needsUpdate = true;
      }
    }
  });
  root.add(model);

  // Ground plane for real shadow
  const planeSize = Math.max(size.x, size.z, radius * 2) * 5 + 2;
  const ground = new THREE.Mesh(
    new THREE.PlaneGeometry(planeSize, planeSize),
    new THREE.ShadowMaterial({ opacity: 0.36, color: 0x000000 })
  );
  ground.rotation.x = -Math.PI / 2;
  ground.position.y = 0.0;
  ground.receiveShadow = true;
  root.add(ground);

  // Soft contact blob just above ground
  const blobSize = Math.max(size.x, size.z) * 1.55 + radius * 0.15;
  const blob = new THREE.Mesh(
    new THREE.PlaneGeometry(blobSize, blobSize),
    new THREE.MeshBasicMaterial({ map: blobTexture, transparent: true, depthWrite: false, opacity: 0.75 })
  );
  blob.rotation.x = -Math.PI / 2;
  blob.position.y = 0.001 * radius + 0.0005;
  blob.renderOrder = -1;
  root.add(blob);

  // Auto-frame camera: isometric 3/4 view fitting the world AABB
  const dir = new THREE.Vector3(1.0, 0.82, 1.0).normalize();
  const worldUp = new THREE.Vector3(0, 1, 0);
  const right = new THREE.Vector3().crossVectors(worldUp, dir).normalize();
  const camUp = new THREE.Vector3().crossVectors(dir, right).normalize();
  const tanV = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
  const tanH = tanV * camera.aspect;
  const margin = 1.14;
  let dist = 0;
  const mn = box.min, mx = box.max;
  for (let i = 0; i < 8; i++) {
    const p = new THREE.Vector3(
      (i & 1) ? mx.x : mn.x,
      (i & 2) ? mx.y : mn.y,
      (i & 4) ? mx.z : mn.z
    ).sub(center);
    const x = Math.abs(p.dot(right));
    const y = Math.abs(p.dot(camUp));
    const z = p.dot(dir);
    dist = Math.max(dist, z + (x * margin) / tanH, z + (y * margin) / tanV);
  }
  camera.position.copy(center).addScaledVector(dir, dist);
  camera.near = Math.max(0.001, dist * 0.01);
  camera.far = dist * 12 + radius * 10 + 10;
  camera.lookAt(center);
  camera.updateProjectionMatrix();

  // Position lights relative to model bounds
  key.shadow.bias = -0.0004;
  key.shadow.normalBias = Math.max(radius * 0.008, 0.0004);
  key.position.set(center.x + radius * 1.4, center.y + radius * 2.2, center.z + radius * 1.6);
  key.target.position.copy(center);
  key.target.updateMatrixWorld();
  const sc = key.shadow.camera;
  const ext = Math.max(size.x, size.z, size.y) * 0.95 + radius * 0.3;
  sc.left = -ext; sc.right = ext; sc.top = ext; sc.bottom = -ext;
  sc.near = 0.01; sc.far = radius * 10 + 10;
  sc.updateProjectionMatrix();
  fill.position.set(center.x - radius * 2.2, center.y + radius * 1.2, center.z + radius * 1.8);
  rim.position.set(center.x - radius * 1.6, center.y + radius * 2.0, center.z - radius * 2.2);

  renderer.render(scene, camera);
  // Second frame to settle any lazy shader compilation / shadow pass
  await new Promise((r) => requestAnimationFrame(() => r()));
  renderer.render(scene, camera);
  return {
    width: size.x, height: size.y, depth: size.z,
    triangles: renderer.info.render.triangles
  };
};

window.__PAGE_READY__ = true;
</script>
</body>
</html>
"""


def download_three(cache_dir: Path) -> None:
    import requests

    for rel in THREE_FILES:
        dest = cache_dir / rel
        if dest.exists() and dest.stat().st_size > 1000:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        url = f"{THREE_CDN}/{rel}"
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                resp = requests.get(url, timeout=60)
                resp.raise_for_status()
                dest.write_bytes(resp.content)
                last_exc = None
                break
            except Exception as exc:
                last_exc = exc
                time.sleep(1.0 + attempt)
        if last_exc is not None:
            raise RuntimeError(f"Failed to download {url}: {last_exc}")


def find_chromium() -> str | None:
    env = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
    if env and Path(env).exists():
        return env
    candidates: list[Path] = []
    cache = Path.home() / ".cache" / "ms-playwright"
    if cache.exists():
        for pattern in (
            "chromium-*/chrome-linux*/chrome",
            "chromium_headless_shell-*/chrome-headless-shell-linux*/chrome-headless-shell",
        ):
            candidates.extend(sorted(cache.glob(pattern), reverse=True))
    for p in ("/usr/bin/chromium-browser", "/usr/bin/chromium", "/usr/bin/google-chrome", "/opt/google/chrome/chrome"):
        candidates.append(Path(p))
    for cand in candidates:
        if cand.exists() and os.access(cand, os.X_OK):
            return str(cand)
    return None


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        pass


class ReusableTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def start_server(serve_root: Path) -> tuple[ReusableTCPServer, int]:
    handler = functools.partial(QuietHandler, directory=str(serve_root))
    server = ReusableTCPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def verify_png(path: Path) -> tuple[bool, str, dict[str, float]]:
    if not path.exists():
        return False, "missing file", {}
    try:
        with Image.open(path) as im:
            if im.size != (SIZE, SIZE):
                return False, f"wrong size {im.size}", {}
            rgb = im.convert("RGB")
            gray = rgb.convert("L")
            stat = ImageStat.Stat(gray)
            mean = stat.mean[0]
            std = stat.stddev[0]
            # Center crop: gradient alone is nearly flat; a rendered model is not.
            c0, c1 = SIZE // 4, SIZE * 3 // 4
            center = gray.crop((c0, c0, c1, c1))
            cstat = ImageStat.Stat(center)
            cstd = cstat.stddev[0]
            extrema = gray.getextrema()
            hist = center.histogram()
            bright = sum(hist[56:])
            stats = {
                "mean": round(mean, 2),
                "std": round(std, 2),
                "center_std": round(cstd, 2),
                "bright_px": bright,
                "min": extrema[0],
                "max": extrema[1],
            }
            if std < 4.0:
                return False, f"blank/flat image (std={std:.2f})", stats
            if cstd < 5.0 or bright < 400:
                return False, f"no visible model in center (center_std={cstd:.2f}, bright={bright})", stats
            return True, "ok", stats
    except Exception as exc:
        return False, f"unreadable PNG: {exc}", {}


def main() -> int:
    parser = argparse.ArgumentParser(description="Render 512x512 studio thumbnails for catalog assets")
    parser.add_argument("--ids", nargs="*", help="Only render specific asset ids")
    parser.add_argument("--keep-server", action="store_true", help="(debug) leave temp dir intact")
    args = parser.parse_args()

    if not CATALOG_PATH.exists():
        print(f"catalog.json not found at {CATALOG_PATH}; run fetch_assets.py first", file=sys.stderr)
        return 1
    catalog: list[dict[str, Any]] = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    if args.ids:
        wanted = set(args.ids)
        catalog = [a for a in catalog if a["id"] in wanted]
    THUMBS_DIR.mkdir(parents=True, exist_ok=True)

    cache_dir = Path(tempfile.gettempdir()) / "zaojingtai_three_cache" / f"three-{THREE_VERSION}"
    download_three(cache_dir)

    # Build a serve root: assets -> assets_library, three -> cached three files, index.html
    serve_root = Path(tempfile.mkdtemp(prefix="zaojingtai_thumbs_"))
    try:
        (serve_root / "assets").symlink_to(LIB_DIR, target_is_directory=True)
        (serve_root / "three").symlink_to(cache_dir, target_is_directory=True)
        (serve_root / "index.html").write_text(INDEX_HTML, encoding="utf-8")
        server, port = start_server(serve_root)
        base_url = f"http://127.0.0.1:{port}"

        from playwright.sync_api import sync_playwright

        exe = find_chromium()
        launch_args = [
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--use-gl=angle",
            "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader",
            "--ignore-gpu-blocklist",
            "--hide-scrollbars",
        ]
        if exe is None:
            print("No Chromium executable found; trying Playwright default", file=sys.stderr)

        results: list[tuple[str, bool, str]] = []
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=exe, args=launch_args) if exe else pw.chromium.launch(args=launch_args)
            context = browser.new_context(viewport={"width": SIZE, "height": SIZE}, device_scale_factor=1)
            page = context.new_page()
            page.on("console", lambda msg: print(f"  [console:{msg.type}] {msg.text}", file=sys.stderr) if msg.type == "error" else None)
            page.on("pageerror", lambda err: print(f"  [pageerror] {err}", file=sys.stderr))

            def ensure_page() -> None:
                page.goto(f"{base_url}/index.html", wait_until="load")
                page.wait_for_function("window.__PAGE_READY__ === true", timeout=30000)

            ensure_page()

            for i, item in enumerate(catalog, 1):
                aid = item["id"]
                model_url = f"{base_url}/assets/{item['file']}"
                out_path = THUMBS_DIR / f"{aid}.png"
                ok = False
                detail = ""
                for attempt in range(2):
                    try:
                        info = page.evaluate("(url) => window.renderModel(url)", model_url)
                        page.screenshot(path=str(out_path), full_page=False, type="png")
                        ok, detail, stats = verify_png(out_path)
                        if ok:
                            print(
                                f"[{i:2d}/{len(catalog)}] {aid:26s} OK  "
                                f"tris={info.get('triangles', 0):6d}  std={stats['std']:.1f}  "
                                f"center_std={stats['center_std']:.1f}  bright={stats['bright_px']}"
                            )
                            break
                        detail = f"verify failed: {detail}"
                    except Exception as exc:
                        ok = False
                        detail = f"render error: {exc}"
                        try:
                            ensure_page()
                        except Exception:
                            pass
                    if attempt == 0:
                        print(f"  retry {aid}: {detail}", file=sys.stderr)
                        try:
                            ensure_page()
                        except Exception:
                            pass
                results.append((aid, ok, detail))
                if not ok:
                    print(f"[{i:2d}/{len(catalog)}] {aid:26s} FAIL: {detail}", file=sys.stderr)

            context.close()
            browser.close()
        server.shutdown()
        server.server_close()
    finally:
        if not args.keep_server:
            shutil.rmtree(serve_root, ignore_errors=True)

    passed = sum(1 for _, ok, _ in results if ok)
    failed = [(aid, detail) for aid, ok, detail in results if not ok]
    print(f"\nThumbnails: {passed}/{len(results)} rendered and verified (512x512, non-blank).")
    if failed:
        for aid, detail in failed:
            print(f"  FAILED {aid}: {detail}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
