#!/usr/bin/env python3
"""Generate publication-grade figures and sanitized screenshots for Meshloom report."""
import functools
import glob
import http.server
import json
import os
import shutil
import socketserver
import statistics
import tempfile
import threading
import time
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = "/home/luorome/.t3/scratch/2026-12-19-harness-3d-api-meshy-ai-2ca9d117"
os.chdir(ROOT)

# Global academic matplotlib styling (Times / TeX Gyre Termes serif, >= 8pt)
plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["TeX Gyre Termes", "Times New Roman", "DejaVu Serif"],
    "mathtext.fontset": "stix",
    "axes.edgecolor": "#4A5568",
    "axes.linewidth": 0.8,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "xtick.color": "#2D3748",
    "ytick.color": "#2D3748",
    "text.color": "#1A202C",
    "font.size": 8.5,
    "axes.titlesize": 9.5,
    "axes.labelsize": 8.5,
    "xtick.labelsize": 7.8,
    "ytick.labelsize": 7.8,
    "legend.fontsize": 7.8,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
})

# Muted academic palette (inspired by Meshloom Studio indigo/slate/amber/teal)
C_INDIGO = "#3B5B92"
C_TEAL = "#2A7B7B"
C_AMBER = "#C97D2E"
C_CORAL = "#B85450"
C_SLATE = "#64748B"
C_LIGHT = "#CBD5E1"


def _load_live_hy3d_seconds(meta_path):
    """Read real client end-to-end generate_3d_asset duration (seconds) from project.json."""
    meta = json.load(open(meta_path))
    pid = meta.get("project_id")
    if not pid:
        return 0.0
    pj_path = Path(".harness_data/demo_e2e/projects") / pid / "project.json"
    if not pj_path.exists():
        return 0.0
    pj = json.load(open(pj_path))
    total_ms = 0.0
    for msg in pj.get("messages", []):
        for tc in msg.get("tool_calls", []) or []:
            if tc.get("name") == "generate_3d_asset" and tc.get("duration_ms") is not None:
                total_ms += float(tc["duration_ms"])
    return total_ms / 1000.0


def _mono_font(size=13, bold=False):
    candidates = (
        ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", "/usr/share/fonts/truetype/ubuntu/UbuntuMono-B.ttf"]
        if bold
        else ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/usr/share/fonts/truetype/ubuntu/UbuntuMono-R.ttf"]
    )
    for p in candidates:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _sans_font(size=14, bold=True):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def sanitize_nvidia_smi():
    """Redact usernames/IPs/paths and crop-stitch GPU 4-5 & NFS rows for crisp readability."""
    src = "docs/report_figures/real_terminal_asus_nvidia_smi_annotated.png"
    dst = "report/screenshots/real_terminal_asus_nvidia_smi.png"
    img = Image.open(src).convert("RGB")
    draw = ImageDraw.Draw(img)
    w, h = img.size

    bg = img.getpixel((420, 1200))
    bg_teal = img.getpixel((200, 960))
    bg_ora = img.getpixel((200, 1065))
    title_bg = img.getpixel((200, 24))
    mono = _mono_font(12, bold=False)
    mono_b = _mono_font(12, bold=True)
    sans_b = _sans_font(14, bold=True)

    # 1. Redact window titlebar -> 'user@gpu01: ~'
    draw.rectangle((340, 10, 560, 40), fill=title_bg)
    draw.text((390, 16), "user@gpu01: ~", fill=(55, 55, 55), font=sans_b)

    # 2. Redact green prompts -> 'user@gpu01'
    prompt_green = (78, 178, 52)
    draw.rectangle((6, 53, 85, 67), fill=bg)
    draw.text((7, 53), "user@gpu01", fill=prompt_green, font=mono_b)
    draw.rectangle((6, 1058, 85, 1072), fill=bg_ora)
    draw.text((7, 1058), "user@gpu01", fill=prompt_green, font=mono_b)

    # 3. Redact internal service directory path -> '...ta/hy3d-stack/venv/bin/python'
    text_white = (224, 224, 224)
    for y0 in (953, 983):
        draw.rectangle((351, y0, 608, y0 + 13), fill=bg_teal)
        draw.text((353, y0), "...ta/hy3d-stack/venv/bin/python", fill=text_white, font=mono)

    # 4. Redact internal NFS host IP -> '<NFS-HOST>'
    draw.rectangle((6, 1102, 87, 1116), fill=bg_ora)
    draw.text((7, 1102), "<NFS-HOST>", fill=text_white, font=mono)

    # 5. Crop & vertically stitch key bands (omit GPUs 0-3, 6-7 & trailing empty rows)
    bands = [
        img.crop((0, 0, w, 184)),       # Titlebar + nvidia-smi header
        None,                           # Ellipsis divider (GPUs 0-3 omitted)
        img.crop((0, 419, w, 539)),     # Blue box: GPU 4 & GPU 5
        None,                           # Ellipsis divider (GPUs 6-7 omitted)
        img.crop((0, 686, w, 759)),     # Processes table header
        None,                           # Ellipsis divider (other GPU processes omitted)
        img.crop((0, 948, w, 1001)),    # Teal box: PID 2870476 on GPU 4 & 5 (clean border bounds)
        img.crop((0, 1030, w, 1126)),   # Table bottom border + Orange box: df -h / /home/data
    ]
    div_labels = [
        "   ...  (GPUs 0-3 omitted; other shared jobs)  ...",
        "   ...  (GPUs 6-7 idle, omitted)  ...",
        "   ...  (Processes on GPUs 0-3 omitted)  ...",
    ]
    div_h = 22
    total_h = sum(b.height if b is not None else div_h for b in bands) + 10
    stitched = Image.new("RGB", (w, total_h), bg)
    sdraw = ImageDraw.Draw(stitched)
    y_cur = 0
    div_idx = 0
    for b in bands:
        if b is not None:
            stitched.paste(b, (0, y_cur))
            y_cur += b.height
        else:
            sdraw.rectangle((0, y_cur, w, y_cur + div_h), fill=(36, 10, 28))
            sdraw.line((12, y_cur + div_h // 2, 170, y_cur + div_h // 2), fill=(110, 82, 102), width=1)
            sdraw.line((560, y_cur + div_h // 2, 720, y_cur + div_h // 2), fill=(110, 82, 102), width=1)
            sdraw.text((178, y_cur + 4), div_labels[div_idx], fill=(175, 165, 175), font=mono)
            div_idx += 1
            y_cur += div_h

    stitched.save(dst)
    tmp = "report/screenshots/_tmp_ip_check.png"
    if os.path.exists(tmp):
        os.remove(tmp)
    print(f"Saved sanitized & cropped {dst} ({stitched.size})")


def sanitize_server_log():
    """Redact usernames/hosts/internal paths and trim trailing blank terminal space."""
    src = "docs/report_figures/real_terminal_hy3d_server_log_annotated.png"
    dst = "report/screenshots/real_terminal_hy3d_server_log.png"
    img = Image.open(src).convert("RGB")
    draw = ImageDraw.Draw(img)
    w, h = img.size

    bg = img.getpixel((1100, 650))
    bg_blue = img.getpixel((1100, 330))
    bg_green = img.getpixel((580, 470))
    title_bg = img.getpixel((200, 24))
    mono = _mono_font(12, bold=False)
    mono_b = _mono_font(12, bold=True)
    sans_b = _sans_font(14, bold=True)
    prompt_green = (78, 178, 52)
    text_white = (224, 224, 224)

    # 1. Redact window titlebar -> 'user@studio-host: ~/meshloom'
    draw.rectangle((500, 10, 830, 40), fill=title_bg)
    draw.text((545, 16), "user@studio-host: ~/meshloom", fill=(55, 55, 55), font=sans_b)

    # 2. Redact top remote prompt and log directory path
    draw.rectangle((6, 54, 85, 67), fill=bg)
    draw.text((7, 54), "user@gpu01", fill=prompt_green, font=mono_b)
    draw.rectangle((430, 54, 728, 67), fill=bg)
    draw.text((431, 54), "/home/data/hy3d-stack/logs/server.log", fill=text_white, font=mono)

    # 3. Redact output path on three PBR GLB saved lines (staying off blue box borders)
    mono13 = _mono_font(13, bold=False)
    for y0, fill_c in [(120, bg), (204, bg), (324, bg_blue)]:
        draw.rectangle((158, y0, 396, y0 + 14), fill=fill_c)
        draw.text((159, y0), "/home/data/hy3d-stack/outputs/", fill=text_white, font=mono13)

    # 4. Redact lower local prompt inside green box -> 'user@studio-host'
    draw.rectangle((6, 428, 134, 442), fill=bg_green)
    draw.text((7, 428), "user@studio-host", fill=prompt_green, font=mono_b)

    # 5. Redact owner/group columns on seven ls -lh rows -> 'devuser devuser'
    for y0 in (462, 479, 496, 513, 530, 547, 564):
        draw.rectangle((108, y0, 232, y0 + 13), fill=bg_green)
        draw.text((111, y0), "devuser devuser", fill=text_white, font=mono)

    # 6. Trim empty bottom terminal area (also removes trailing blank prompt at y=596)
    cropped = img.crop((0, 0, w, 592))
    cropped.save(dst)
    print(f"Saved sanitized & cropped {dst} ({cropped.size})")


def crop_stage_panels():
    """Crop the 3D Stage pane cleanly from 1280x720 Web Studio frames for crisp comparison figures."""
    # Right 3D Stage canvas in 1280x720 Meshloom Studio is approximately x=660..1276, y=86..718
    stage_box = (660, 86, 1276, 718)
    pairs = [
        ("report/screenshots/exp2d_t1_stage.png", "report/screenshots/exp2d_t1_crop.png", stage_box),
        ("report/screenshots/exp2d_t2_stage.png", "report/screenshots/exp2d_t2_crop.png", stage_box),
        ("report/screenshots/exp2d_t3_stage.png", "report/screenshots/exp2d_t3_crop.png", stage_box),
        ("report/screenshots/exp2b_t3_stage.png", "report/screenshots/exp2b_stage_crop.png", stage_box),
        ("report/screenshots/exp1c_keyframe.png", "report/screenshots/exp1c_stage_crop.png", stage_box),
        ("report/screenshots/exp1b_keyframe.png", "report/screenshots/exp1b_stage_crop.png", stage_box),
        ("report/screenshots/exp2a_keyframe.png", "report/screenshots/exp2a_stage_crop.png", stage_box),
        # Vault 3D preview right panel (x=660..1276, y=45..718)
        ("report/screenshots/exp2d_t2_vault.png", "report/screenshots/exp2d_vault_crop.png", (660, 45, 1276, 718)),
    ]
    for src, dst, box in pairs:
        im = Image.open(src).convert("RGB")
        im.crop(box).save(dst)
    print("Cropped 3D stage and Vault panels.")


def make_fig3_single_id_trace():
    """Build two-row end-to-end 3D asset provenance figure (Offline Batch vs Live Image-to-3D)."""
    # Row 1: mf_mon_moss_golem (Z-Image-Turbo ref -> Hunyuan3D-2.1 GLB thumb -> Godot scene crop)
    # Row 2: vault-8b97dd42416b (dragon_relic_ref.png -> Hunyuan3D-2.1 GLB -> Vault viewer -> Godot altar crop)
    def load_sq(path, crop_box=None):
        im = Image.open(path).convert("RGB")
        if crop_box:
            im = im.crop(crop_box)
        return im

    exp2d_hero = Image.open("report/screenshots/fig1_hero_exp2d.png").convert("RGB")
    exp2d_t3 = Image.open("report/screenshots/exp2d_t3_crop.png").convert("RGB")
    exp2d_vault = Image.open("report/screenshots/exp2d_t2_vault.png").convert("RGB")

    # Crop unobstructed sunlit moss golem from fig1_hero_exp2d (right courtyard: x=1015..1225, y=185..395)
    golem_ingame = exp2d_hero.crop((1015, 185, 1225, 395))
    # Crop dragon idol in-game on altar from exp2d_t3_crop (center top archway: x=180..450, y=10..280)
    dragon_ingame = exp2d_t3.crop((185, 8, 445, 268))
    # Crop dragon in Vault 3D viewer from exp2d_t2_vault (black canvas: x=678..1260, y=182..490 -> center square)
    dragon_vault_view = exp2d_vault.crop((795, 185, 1135, 495))

    fig, axes = plt.subplots(2, 4, figsize=(7.0, 3.55), dpi=300)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.90, bottom=0.05, wspace=0.14, hspace=0.34)

    # Row A: Offline Batch mf_mon_moss_golem
    # Col 0: Text prompt card
    ax = axes[0, 0]
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    rect = mpatches.FancyBboxPatch((0.03, 0.05), 0.94, 0.90, boxstyle="round,pad=0.03,rounding_size=0.06",
                                   facecolor="#F8FAFC", edgecolor=C_INDIGO, linewidth=1.0)
    ax.add_patch(rect)
    ax.text(0.5, 0.82, "ID: mf_mon_moss_golem", ha="center", va="center", fontsize=7.6, fontweight="bold", color=C_INDIGO)
    ax.text(0.5, 0.45, "\"chunky mossy stone\ngolem creature with\namber rune core,\nmedieval fantasy,\nhand-painted PBR\"",
            ha="center", va="center", fontsize=7.0, color="#334155", linespacing=1.35)
    ax.text(0.5, 0.14, "Offline Batch 03 (Manifest)", ha="center", va="center", fontsize=6.8, color=C_SLATE, style="italic")
    ax.set_title("(a1) Manifest Text Prompt", fontsize=8.0, pad=4)

    # Col 1: Z-Image-Turbo Ref
    axes[0, 1].imshow(load_sq("pipelines/outputs/ref_images/mf_mon_moss_golem.png"))
    axes[0, 1].set_title("(a2) Z-Image-Turbo Ref", fontsize=8.0, pad=4)

    # Col 2: Hunyuan3D-2.1 GLB thumbnail
    axes[0, 2].imshow(load_sq("assets_library/thumbnails/mf_mon_moss_golem.png"))
    axes[0, 2].set_title("(a3) Hy3D-2.1 GLB (106.7s)", fontsize=8.0, pad=4)

    # Col 3: Godot In-Game
    axes[0, 3].imshow(golem_ingame)
    axes[0, 3].set_title("(a4) Godot Scene (Case 8)", fontsize=8.0, pad=4)

    # Row B: Live Interactive Image-to-3D vault-8b97dd42416b
    axes[1, 0].imshow(load_sq("pipelines/demos/refs/dragon_relic_ref.png"))
    axes[1, 0].set_title("(b1) Uploaded Ref Image", fontsize=8.0, pad=4)

    # Col 1: Dual-4090 Info / Live API Card
    ax = axes[1, 1]
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    rect2 = mpatches.FancyBboxPatch((0.03, 0.05), 0.94, 0.90, boxstyle="round,pad=0.03,rounding_size=0.06",
                                    facecolor="#FFFBEB", edgecolor=C_AMBER, linewidth=1.0)
    ax.add_patch(rect2)
    case8_hy3d_s = _load_live_hy3d_seconds("pipelines/demos/raw/exp2d_fantasy_nailong_i23d_live_hy3d_meta.json")
    ax.text(0.5, 0.82, "vault-8b97dd42416b", ha="center", va="center", fontsize=7.6, fontweight="bold", color=C_AMBER)
    ax.text(0.5, 0.48, f"generate_3d_asset\nimage=\"ref\", texture=true\nDual RTX 4090 (GPU 4+5)\nLatency: {case8_hy3d_s:.1f} s  |  7.29 MB\nAABB: 1.40 x 1.99 x 1.46 m",
            ha="center", va="center", fontsize=6.9, color="#334155", linespacing=1.35)
    ax.text(0.5, 0.14, "Live Path A (Image-to-3D)", ha="center", va="center", fontsize=6.8, color=C_SLATE, style="italic")
    ax.set_title("(b2) Live Hy3D-2.1 Synthesis", fontsize=8.0, pad=4)

    axes[1, 2].imshow(dragon_vault_view)
    axes[1, 2].set_title("(b3) Studio Vault 3D Viewer", fontsize=8.0, pad=4)

    axes[1, 3].imshow(dragon_ingame)
    axes[1, 3].set_title("(b4) Altar Integration (Case 8)", fontsize=8.0, pad=4)

    for r in range(2):
        for c in range(4):
            if (r == 0 and c == 0) or (r == 1 and c == 1):
                continue
            axes[r, c].set_xticks([])
            axes[r, c].set_yticks([])
            for sp in axes[r, c].spines.values():
                sp.set_visible(True)
                sp.set_edgecolor("#CBD5E1")
                sp.set_linewidth(0.8)

    # Add subtle arrows between columns
    for r, y_fig in [(0, 0.70), (1, 0.25)]:
        for x_fig in [0.253, 0.498, 0.743]:
            fig.text(x_fig, y_fig, r"$\rightarrow$", ha="center", va="center", fontsize=11, color="#475569", fontweight="bold")

    fig.savefig("report/figures/fig3_asset_trace.pdf", dpi=300)
    plt.close(fig)
    print("Generated report/figures/fig3_asset_trace.pdf")


# Curated 6-asset 2D-Ref vs 3D-GLB showcase (6 distinct themes x 6 distinct asset types)
# Each tuple: (asset_id, display_title, azimuth_deg, elevation_deg, has_ground_shadow)
FIG4_PICKS = [
    ("mf_arch_castle_archway", "Medieval Fantasy · Archway", -22, 3, True),
    ("sp_wpn_wrench_axe", "Steampunk · Wrench Axe", 8, 3, False),
    ("sf_veh_lunar_rover", "Sci-Fi · Lunar Rover", -46, 9, True),
    ("cp_mon_cyber_hound", "Cyberpunk · Cyber Hound", 46, 8, True),
    ("cz_prop_wishing_well", "Cozy Pastoral · Wishing Well", -34, 14, True),
    ("ch_mon_pudding_dino", "Chibi Party · Pudding Dino", 30, 6, True),
]

STUDIO_WHITE_HTML = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<style>
  html, body {
    margin: 0; padding: 0; width: 640px; height: 640px; overflow: hidden;
    background: #ffffff;
  }
  canvas { display: block; width: 640px; height: 640px; }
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

const SIZE = 640;
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(1);
renderer.setSize(SIZE, SIZE);
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.03;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
document.body.appendChild(renderer.domElement);

const scene = new THREE.Scene();
const pmrem = new THREE.PMREMGenerator(renderer);
const envRT = pmrem.fromScene(new RoomEnvironment(), 0.04);
scene.environment = envRT.texture;
scene.environmentIntensity = 0.68;

const hemi = new THREE.HemisphereLight(0xffffff, 0xdbe3ee, 0.85);
scene.add(hemi);

const key = new THREE.DirectionalLight(0xfffaf2, 2.05);
key.castShadow = true;
key.shadow.mapSize.set(1024, 1024);
key.shadow.bias = -0.0005;
key.shadow.normalBias = 0.02;
scene.add(key);
scene.add(key.target);

const fill = new THREE.DirectionalLight(0xe8f1ff, 1.0);
scene.add(fill);

const rim = new THREE.DirectionalLight(0xffffff, 0.95);
scene.add(rim);

const camera = new THREE.PerspectiveCamera(28, 1, 0.01, 4000);
const root = new THREE.Group();
scene.add(root);
const loader = new GLTFLoader();

function makeSoftBlobTexture() {
  const c = document.createElement('canvas');
  c.width = c.height = 256;
  const ctx = c.getContext('2d');
  const g = ctx.createRadialGradient(128, 128, 8, 128, 128, 120);
  g.addColorStop(0, 'rgba(30, 41, 59, 0.20)');
  g.addColorStop(0.50, 'rgba(30, 41, 59, 0.07)');
  g.addColorStop(0.85, 'rgba(30, 41, 59, 0.01)');
  g.addColorStop(1, 'rgba(30, 41, 59, 0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 256, 256);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}
const blobTexture = makeSoftBlobTexture();

function computeSafeBox(model) {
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

window.renderStudioModel = async function (url, azDeg, elDeg, hasGroundShadow) {
  root.clear();
  const gltf = await loader.loadAsync(url);
  const model = gltf.scene;
  model.updateMatrixWorld(true);

  let box = computeSafeBox(model);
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
        m.envMapIntensity = 0.85;
        if ('metalness' in m && m.metalness > 0.82) m.metalness = 0.82;
        if ('roughness' in m && m.roughness < 0.20) m.roughness = 0.20;
        m.needsUpdate = true;
      }
    }
  });
  root.add(model);

  if (hasGroundShadow) {
    const blobW = Math.max(size.x, size.z) * 1.22 + radius * 0.04;
    const blob = new THREE.Mesh(
      new THREE.PlaneGeometry(blobW, blobW),
      new THREE.MeshBasicMaterial({ map: blobTexture, transparent: true, depthWrite: false, opacity: 0.85 })
    );
    blob.rotation.x = -Math.PI / 2;
    blob.position.y = -0.001 * radius;
    blob.renderOrder = -1;
    root.add(blob);
  }

  const az = THREE.MathUtils.degToRad(azDeg);
  const el = THREE.MathUtils.degToRad(elDeg);
  const dir = new THREE.Vector3(
    Math.cos(el) * Math.sin(az),
    Math.sin(el),
    Math.cos(el) * Math.cos(az)
  ).normalize();
  const worldUp = new THREE.Vector3(0, 1, 0);
  const right = new THREE.Vector3().crossVectors(worldUp, dir).normalize();
  const camUp = new THREE.Vector3().crossVectors(dir, right).normalize();
  const tanV = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
  const tanH = tanV * camera.aspect;
  const margin = 1.15;
  let dist = 0;
  const mn = box.min, mx = box.max;
  for (let i = 0; i < 8; i++) {
    const p = new THREE.Vector3(
      (i & 1) ? mx.x : mn.x,
      (i & 2) ? mx.y : mn.y,
      (i & 4) ? mx.z : mn.z
    ).sub(center);
    dist = Math.max(
      dist,
      p.dot(dir) + (Math.abs(p.dot(right)) * margin) / tanH,
      p.dot(dir) + (Math.abs(p.dot(camUp)) * margin) / tanV
    );
  }
  camera.position.copy(center).addScaledVector(dir, dist);
  camera.near = Math.max(0.001, dist * 0.01);
  camera.far = dist * 12 + radius * 10 + 10;
  camera.lookAt(center);
  camera.updateProjectionMatrix();

  // Camera-relative studio lighting so every viewpoint is cleanly illuminated
  key.position.copy(center.clone().addScaledVector(dir, radius * 2.5).addScaledVector(right, radius * 1.4).addScaledVector(worldUp, radius * 2.1));
  key.target.position.copy(center);
  key.target.updateMatrixWorld();
  const sc = key.shadow.camera;
  const ext = Math.max(size.x, size.y, size.z) * 0.95 + radius * 0.3;
  sc.left = -ext; sc.right = ext; sc.top = ext; sc.bottom = -ext;
  sc.near = 0.01; sc.far = radius * 10 + 10;
  sc.updateProjectionMatrix();
  fill.position.copy(center.clone().addScaledVector(dir, radius * 2.0).addScaledVector(right, -radius * 2.2).addScaledVector(worldUp, radius * 0.9));
  rim.position.copy(center.clone().addScaledVector(dir, -radius * 2.2).addScaledVector(right, -radius * 1.0).addScaledVector(worldUp, radius * 1.8));

  renderer.render(scene, camera);
  await new Promise((r) => requestAnimationFrame(() => r()));
  renderer.render(scene, camera);
  return { triangles: renderer.info.render.triangles };
};

window.__PAGE_READY__ = true;
</script>
</body>
</html>
"""


def _find_chromium():
    env = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
    if env and Path(env).exists():
        return env
    cands = []
    cache = Path.home() / ".cache" / "ms-playwright"
    if cache.exists():
        for pat in (
            "chromium-*/chrome-linux*/chrome",
            "chromium_headless_shell-*/chrome-headless-shell-linux*/chrome-headless-shell",
        ):
            cands.extend(sorted(cache.glob(pat), reverse=True))
    for p in ("/usr/bin/chromium-browser", "/usr/bin/chromium", "/usr/bin/google-chrome", "/opt/google/chrome/chrome"):
        cands.append(Path(p))
    for c in cands:
        if c.exists() and os.access(c, os.X_OK):
            return str(c)
    return None


def _ensure_three_cache():
    three_ver = "0.169.0"
    cache_dir = Path(tempfile.gettempdir()) / "meshloom_three_cache" / f"three-{three_ver}"
    files = [
        "build/three.module.js",
        "examples/jsm/loaders/GLTFLoader.js",
        "examples/jsm/utils/BufferGeometryUtils.js",
        "examples/jsm/environments/RoomEnvironment.js",
    ]
    missing = [rel for rel in files if not (cache_dir / rel).exists()]
    if missing:
        import requests
        cdn = f"https://cdn.jsdelivr.net/npm/three@{three_ver}"
        for rel in missing:
            dest = cache_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            resp = requests.get(f"{cdn}/{rel}", timeout=60)
            resp.raise_for_status()
            dest.write_bytes(resp.content)
    return cache_dir


def render_fig4_studio_3d_renders(force=False):
    """Render matched white-background studio 3D views into report/figures/renders_3d/."""
    out_dir = Path(ROOT) / "report" / "figures" / "renders_3d"
    out_dir.mkdir(parents=True, exist_ok=True)

    todo = [item for item in FIG4_PICKS if force or not (out_dir / f"{item[0]}.png").exists()]
    if not todo:
        print("Reusing existing studio 3D renders in report/figures/renders_3d/")
        return

    cache_dir = _ensure_three_cache()
    serve_root = Path(tempfile.mkdtemp(prefix="meshloom_fig4_"))
    try:
        (serve_root / "assets").symlink_to(Path(ROOT) / "assets_library", target_is_directory=True)
        (serve_root / "three").symlink_to(cache_dir, target_is_directory=True)
        (serve_root / "index.html").write_text(STUDIO_WHITE_HTML, encoding="utf-8")

        class _QuietHandler(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass

        class _Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

        server = _Server(("127.0.0.1", 0), functools.partial(_QuietHandler, directory=str(serve_root)))
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()

        from playwright.sync_api import sync_playwright
        exe = _find_chromium()
        launch_args = [
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--use-gl=angle",
            "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader",
            "--ignore-gpu-blocklist",
            "--hide-scrollbars",
        ]
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=exe, args=launch_args) if exe else pw.chromium.launch(args=launch_args)
            context = browser.new_context(viewport={"width": 640, "height": 640}, device_scale_factor=1)
            page = context.new_page()
            page.goto(f"http://127.0.0.1:{port}/index.html", wait_until="load")
            page.wait_for_function("window.__PAGE_READY__ === true", timeout=30000)

            for aid, _, az_deg, el_deg, has_shadow in todo:
                url = f"http://127.0.0.1:{port}/assets/models/{aid}.glb"
                info = page.evaluate(
                    "([u, a, e, s]) => window.renderStudioModel(u, a, e, s)",
                    [url, az_deg, el_deg, has_shadow],
                )
                out_path = out_dir / f"{aid}.png"
                page.screenshot(path=str(out_path), full_page=False, type="png")
                print(f"Rendered studio 3D view: {out_path.relative_to(ROOT)} (az={az_deg}, el={el_deg}, tris={info.get('triangles', 0)})")

            context.close()
            browser.close()
        server.shutdown()
        server.server_close()
    finally:
        shutil.rmtree(serve_root, ignore_errors=True)


def _normalize_white_studio_frame(path, out_size=512, fill_ratio=0.88, bg_thresh=242):
    """Crop tight foreground object and center onto a seamless pure-white square canvas."""
    im = Image.open(path).convert("RGB")
    arr = np.asarray(im)
    fg = (arr < bg_thresh).any(axis=2)
    # Anchor crop strictly on core object pixels (ignoring pale ground shadow)
    fg_core = (arr < 224).any(axis=2)
    ys, xs = np.where(fg_core if fg_core.any() else fg)
    if len(xs) == 0:
        return im.resize((out_size, out_size), Image.LANCZOS)

    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    # Include soft contact shadow margin around the object, then feather outer border to pure white
    obj_w, obj_h = x1 - x0, y1 - y0
    pad_x = max(8, int(obj_w * 0.06))
    pad_top = max(6, int(obj_h * 0.04))
    pad_bot = max(12, int(obj_h * 0.08))
    h_im, w_im = arr.shape[:2]
    cx0, cy0 = max(0, x0 - pad_x), max(0, y0 - pad_top)
    cx1, cy1 = min(w_im, x1 + pad_x), min(h_im, y1 + pad_bot)

    crop_arr = arr[cy0:cy1, cx0:cx1].astype(np.float32)
    ch, cw = crop_arr.shape[:2]
    # Smoothly feather the outer 6% edge toward pure white (#FFFFFF) so soft floor shadows never show a rectangular seam
    fx = max(4, int(cw * 0.06))
    fy_top = max(3, int(ch * 0.04))
    fy_bot = max(6, int(ch * 0.08))
    wx = np.ones(cw, dtype=np.float32)
    wx[:fx] = np.linspace(0.0, 1.0, fx)
    wx[-fx:] = np.linspace(1.0, 0.0, fx)
    wy = np.ones(ch, dtype=np.float32)
    wy[:fy_top] = np.linspace(0.0, 1.0, fy_top)
    wy[-fy_bot:] = np.linspace(1.0, 0.0, fy_bot)
    alpha = (wy[:, None] * wx[None, :])[:, :, None]
    # Only fade near-white/shadow pixels at the border; never touch dark foreground
    is_pale = (crop_arr.min(axis=2, keepdims=True) > 205).astype(np.float32)
    eff_alpha = 1.0 - is_pale * (1.0 - alpha)
    crop_arr = crop_arr * eff_alpha + 255.0 * (1.0 - eff_alpha)
    crop = Image.fromarray(np.clip(crop_arr, 0, 255).astype(np.uint8), mode="RGB")

    # Scale based on core object span so left (2D Ref) and right (3D Render) match object size 1:1
    target_obj = int(out_size * fill_ratio)
    scale = target_obj / float(max(obj_w, obj_h))
    nw = min(out_size - 4, max(1, int(round(cw * scale))))
    nh = min(out_size - 4, max(1, int(round(ch * scale))))
    # Preserve exact aspect ratio if clamped
    actual_scale = min(nw / float(cw), nh / float(ch))
    nw, nh = max(1, int(round(cw * actual_scale))), max(1, int(round(ch * actual_scale)))
    resized = crop.resize((nw, nh), Image.LANCZOS)

    canvas = Image.new("RGB", (out_size, out_size), (255, 255, 255))
    ox = (out_size - nw) // 2
    oy = (out_size - nh) // 2
    canvas.paste(resized, (ox, oy))
    return canvas


def make_fig4_asset_gallery(force_render=False):
    """3x2 side-by-side 2D Reference vs 3D Hunyuan3D-2.1 Render showcase across 6 themes & categories."""
    render_fig4_studio_3d_renders(force=force_render)
    ledger = json.load(open("pipelines/outputs/hunyuan3d/ledger.json"))["items"]

    fig = plt.figure(figsize=(7.0, 5.45), dpi=300, facecolor="#FFFFFF")

    # 3 rows x 2 cards; each card hosts [2D Ref | 3D Render] with unified white studio framing
    nrows, ncols = 3, 2
    margin_l, margin_r = 0.012, 0.012
    margin_t, margin_b = 0.012, 0.012
    gap_x, gap_y = 0.022, 0.024
    card_w = (1.0 - margin_l - margin_r - (ncols - 1) * gap_x) / ncols
    card_h = (1.0 - margin_t - margin_b - (nrows - 1) * gap_y) / nrows

    for idx, (aid, title, _, _, _) in enumerate(FIG4_PICKS):
        r, c = divmod(idx, ncols)
        x0 = margin_l + c * (card_w + gap_x)
        y0 = 1.0 - margin_t - (r + 1) * card_h - r * gap_y

        # Card outer background & rounded border
        card_bg = mpatches.FancyBboxPatch(
            (x0, y0), card_w, card_h,
            boxstyle="round,pad=0.0,rounding_size=0.012",
            transform=fig.transFigure,
            facecolor="#FFFFFF",
            edgecolor="#CBD5E1",
            linewidth=0.85,
            zorder=1,
        )
        fig.patches.append(card_bg)

        # Header strip inside card
        hdr_h = card_h * 0.145
        hdr_y = y0 + card_h - hdr_h
        hdr_bg = mpatches.FancyBboxPatch(
            (x0 + 0.001, hdr_y), card_w - 0.002, hdr_h - 0.001,
            boxstyle="round,pad=0.0,rounding_size=0.010",
            transform=fig.transFigure,
            facecolor="#F8FAFC",
            edgecolor="none",
            zorder=2,
        )
        fig.patches.append(hdr_bg)
        hdr_line = plt.Line2D(
            [x0 + 0.003, x0 + card_w - 0.003], [hdr_y, hdr_y],
            transform=fig.transFigure, color="#E2E8F0", linewidth=0.65, zorder=3
        )
        fig.lines.append(hdr_line)

        rec = ledger[aid]
        t_s = rec["elapsed_s"]
        mb = rec["size_kb"] / 1024.0
        fig.text(
            x0 + card_w / 2.0, hdr_y + hdr_h * 0.50,
            f"{title}  ({t_s:.1f} s, {mb:.2f} MB)",
            ha="center", va="center", fontsize=7.9, fontweight="bold", color="#1E293B", zorder=4,
        )

        # Sub-image positions: two crisp square axes inside card body
        body_y0 = y0 + card_h * 0.112
        body_h = hdr_y - body_y0 - card_h * 0.018
        fig_w_in, fig_h_in = fig.get_size_inches()
        img_h_in = body_h * fig_h_in
        img_w_fig = img_h_in / fig_w_in
        inner_gap = 0.018
        max_img_w = (card_w - 0.018 - inner_gap) / 2.0
        if img_w_fig > max_img_w:
            img_w_fig = max_img_w
            body_h = (img_w_fig * fig_w_in) / fig_h_in
            body_y0 = y0 + card_h * 0.112 + ((hdr_y - y0 - card_h * 0.13) - body_h) / 2.0

        total_imgs_w = 2 * img_w_fig + inner_gap
        left_x = x0 + (card_w - total_imgs_w) / 2.0
        right_x = left_x + img_w_fig + inner_gap

        ref_img = _normalize_white_studio_frame(f"pipelines/outputs/ref_images/{aid}.png", out_size=512, fill_ratio=0.88)
        ren_img = _normalize_white_studio_frame(f"report/figures/renders_3d/{aid}.png", out_size=512, fill_ratio=0.88)

        for ax_x, img_arr, sub_lbl in [
            (left_x, ref_img, "2D Ref"),
            (right_x, ren_img, "3D Render"),
        ]:
            ax = fig.add_axes([ax_x, body_y0, img_w_fig, body_h], zorder=3)
            ax.imshow(img_arr)
            ax.set_xticks([])
            ax.set_yticks([])
            for sp in ax.spines.values():
                sp.set_visible(False)
            fig.text(
                ax_x + img_w_fig / 2.0, y0 + card_h * 0.056,
                sub_lbl, ha="center", va="center", fontsize=7.5, color="#475569", zorder=4,
            )

        # Subtle vertical divider + arrow between 2D Ref and 3D Render
        mid_x = left_x + img_w_fig + inner_gap / 2.0
        div_line = plt.Line2D(
            [mid_x, mid_x], [body_y0 + body_h * 0.08, body_y0 + body_h * 0.92],
            transform=fig.transFigure, color="#E2E8F0", linewidth=0.6, linestyle="--", zorder=3
        )
        fig.lines.append(div_line)
        fig.text(
            mid_x, body_y0 + body_h * 0.50, r"$\rightarrow$",
            ha="center", va="center", fontsize=8.5, color="#64748B",
            bbox=dict(boxstyle="circle,pad=0.06", facecolor="#FFFFFF", edgecolor="none"),
            zorder=5,
        )

    fig.savefig("report/figures/fig4_asset_gallery.pdf", dpi=300)
    plt.close(fig)
    print("Generated report/figures/fig4_asset_gallery.pdf")


def make_fig7_eval_metrics():
    """Two-panel publication-grade quantitative evaluation chart (Times font, vector PDF)."""
    ledger = json.load(open("pipelines/outputs/hunyuan3d/ledger.json"))["items"]
    manifest_type = {}
    for mf in sorted(glob.glob("pipelines/manifests/batch_*.json")):
        d = json.load(open(mf))
        for it in (d if isinstance(d, list) else d.get("items", d.get("assets", []))):
            manifest_type[it["id"]] = it.get("asset_type", "unknown")

    by_type = defaultdict(list)
    for aid, rec in ledger.items():
        by_type[manifest_type.get(aid, "unknown")].append(rec)

    # Sort categories by mean latency descending
    type_labels = {
        "vehicle": "Vehicle (n=8)",
        "modular_arch": "Arch (n=8)",
        "monster": "Monster (n=8)",
        "humanoid_character": "Character (n=8)",
        "mechanism": "Mechanism (n=8)",
        "collectible": "Collectible (n=16)",
        "vegetation": "Vegetation (n=8)",
        "weapon": "Weapon (n=8)",
        "static_prop": "Static Prop (n=16)",
        "terrain": "Terrain (n=8)",
    }
    ordered = sorted(by_type.keys(), key=lambda k: statistics.mean(x["elapsed_s"] for x in by_type[k]))
    y_pos = np.arange(len(ordered))
    means_t = [statistics.mean(x["elapsed_s"] for x in by_type[k]) for k in ordered]
    stds_t = [statistics.stdev(x["elapsed_s"] for x in by_type[k]) for k in ordered]
    means_mb = [statistics.mean(x["size_kb"] / 1024.0 for x in by_type[k]) for k in ordered]

    # Right panel: 8 test cases Turn 1 / Turn 2 / Turn 3 wall-clock times (dynamically read from timelines & project.json)
    exp_rows = [
        ("Case 1 (Steampunk)", "pipelines/demos/raw/exp1a_steampunk_timeline.json", "pipelines/demos/raw/exp1a_steampunk_meta.json"),
        ("Case 2 (Cyber Racing)", "pipelines/demos/raw/exp1b_cyberpunk_timeline.json", "pipelines/demos/raw/exp1b_cyberpunk_meta.json"),
        ("Case 3 (Candy Party)", "pipelines/demos/raw/exp1c_chibi_party_timeline.json", "pipelines/demos/raw/exp1c_chibi_party_meta.json"),
        ("Case 4 (Orchard TD)", "pipelines/demos/raw/exp1d_cozy_nailong_td_timeline.json", "pipelines/demos/raw/exp1d_cozy_nailong_td_meta.json"),
        ("Case 5 (Castle I23D v1)", "pipelines/demos/raw/exp2a_fantasy_i23d_live_hy3d_timeline.json", "pipelines/demos/raw/exp2a_fantasy_i23d_live_hy3d_meta.json"),
        ("Case 6 (Sci-Fi T23D)", "pipelines/demos/raw/exp2b_scifi_t23d_live_hy3d_timeline.json", "pipelines/demos/raw/exp2b_scifi_t23d_live_hy3d_meta.json"),
        ("Case 7 (Sky Island T23D)", "pipelines/demos/raw/exp2c_solarpunk_t23d_live_hy3d_timeline.json", "pipelines/demos/raw/exp2c_solarpunk_t23d_live_hy3d_meta.json"),
        ("Case 8 (Castle Action I23D)", "pipelines/demos/raw/exp2d_fantasy_nailong_i23d_live_hy3d_timeline.json", "pipelines/demos/raw/exp2d_fantasy_nailong_i23d_live_hy3d_meta.json"),
    ]
    exp_names, t1_vals, t2_other_vals, t2_hy3d_vals, t3_vals = [], [], [], [], []
    for name, tl_path, meta_path in exp_rows:
        tl = json.load(open(tl_path))
        hy3d_s = _load_live_hy3d_seconds(meta_path)
        segs = {s["label"]: (s["start"], s["end"]) for s in tl["segments"]}
        t1 = segs["turn1_stage_ready"][1] - segs["turn1_compose"][0]
        t2 = segs["turn2_stage_ready"][1] - segs["turn2_compose"][0]
        t3 = segs["turn3_stage_ready"][1] - segs["turn3_compose"][0]
        exp_names.append(name)
        t1_vals.append(t1 / 60.0)
        t2_hy3d_vals.append(hy3d_s / 60.0)
        t2_other_vals.append(max(0.0, t2 - hy3d_s) / 60.0)
        t3_vals.append(t3 / 60.0)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.0, 3.05), dpi=300, gridspec_kw={"width_ratios": [1.0, 1.18]})
    fig.subplots_adjust(left=0.145, right=0.985, top=0.87, bottom=0.17, wspace=0.58)

    # Panel A: 96-asset latency & GLB size
    bars = ax1.barh(y_pos, means_t, height=0.62, color=C_INDIGO, alpha=0.86, label="Gen. Latency (s)")
    ax1.errorbar(means_t, y_pos, xerr=stds_t, fmt="none", ecolor="#334155", elinewidth=0.85, capsize=2)
    ax1.axvline(85.11, color=C_CORAL, linestyle="--", linewidth=0.9, label="Overall Mean (85.1 s)")
    ax1.set_yticks(y_pos)
    ax1.set_yticklabels([type_labels[k] for k in ordered], fontsize=7.5)
    ax1.set_xlabel("Generation Time (s)")
    ax1.set_xlim(0, 142)
    ax1.grid(axis="x", linestyle=":", alpha=0.45, color="#94A3B8")
    ax1.set_axisbelow(True)
    ax1.set_title("(a) 96-Asset Hy3D-2.1 Latency & Size", fontsize=8.8, pad=6)

    # Twin top axis for mean GLB size (MB): discrete scatter markers (unordered categories, no connecting line)
    ax1_top = ax1.twiny()
    ax1_top.spines["right"].set_visible(False)
    ax1_top.spines["top"].set_visible(True)
    ax1_top.spines["top"].set_color(C_AMBER)
    ax1_top.scatter(means_mb, y_pos, marker="D", s=24, color=C_AMBER, edgecolors="#FFFFFF", linewidths=0.55, zorder=5, label="Mean Size (MB)")
    ax1_top.set_xlim(0, 8.2)
    ax1_top.set_xlabel("Mean GLB Size (MB)", color=C_AMBER, fontsize=7.6, labelpad=3)
    ax1_top.tick_params(axis="x", colors=C_AMBER, labelsize=7.2)

    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax1_top.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="upper center", bbox_to_anchor=(0.48, -0.17), ncol=2, frameon=False, fontsize=6.9, columnspacing=0.9)

    # Panel B: 8-case stacked turn timings
    y2 = np.arange(len(exp_names))[::-1]
    t1_arr = np.array(t1_vals)
    t2o_arr = np.array(t2_other_vals)
    t2h_arr = np.array(t2_hy3d_vals)
    t3_arr = np.array(t3_vals)

    ax2.barh(y2, t1_arr, height=0.60, color=C_INDIGO, alpha=0.90, label="Turn 1 (Init)")
    ax2.barh(y2, t2o_arr, left=t1_arr, height=0.60, color=C_TEAL, alpha=0.86, label="Turn 2 (Agent+Build)")
    ax2.barh(y2, t2h_arr, left=t1_arr + t2o_arr, height=0.60, color=C_AMBER, alpha=0.95, label="Turn 2 (Live Hy3D)")
    ax2.barh(y2, t3_arr, left=t1_arr + t2o_arr + t2h_arr, height=0.60, color="#94A3B8", alpha=0.88, label="Turn 3 (Polish)")

    totals = t1_arr + t2o_arr + t2h_arr + t3_arr
    for yi, tot in zip(y2, totals):
        ax2.text(tot + 0.30, yi, f"{tot:.1f}m", va="center", ha="left", fontsize=7.0, color="#1E293B")

    ax2.set_yticks(y2)
    ax2.set_yticklabels(exp_names, fontsize=7.3)
    ax2.set_xlabel("3-Turn Wall-Clock Duration (min)")
    ax2.set_xlim(0, 24.8)
    ax2.axhline(3.5, color="#64748B", linestyle=":", linewidth=0.85)
    ax2.text(24.4, 4.40, "Library-Only", ha="right", va="center", fontsize=6.8, color="#475569", style="italic")
    ax2.text(24.4, 2.35, "With Live\nHy3D-2.1", ha="right", va="center", fontsize=6.8, color="#475569", style="italic")
    ax2.grid(axis="x", linestyle=":", alpha=0.45, color="#94A3B8")
    ax2.set_axisbelow(True)
    ax2.set_title("(b) 8-Case End-to-End Turn Breakdown", fontsize=8.8, pad=6)
    ax2.legend(loc="upper center", bbox_to_anchor=(0.48, -0.17), ncol=2, frameon=False, fontsize=6.9, columnspacing=0.9)

    fig.savefig("report/figures/fig7_eval_metrics.pdf", dpi=300, bbox_inches="tight")
    plt.close(fig)
    print("Generated report/figures/fig7_eval_metrics.pdf")


if __name__ == "__main__":
    sanitize_nvidia_smi()
    sanitize_server_log()
    crop_stage_panels()
    make_fig3_single_id_trace()
    make_fig4_asset_gallery(force_render=False)
    make_fig7_eval_metrics()
    print("ALL REPORT ASSETS GENERATED.")
