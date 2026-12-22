"""Godot 4.4.1 3D 游戏工程生成器。

对外接口：
    generate(directory, plan, version, image, model, body, scope) -> None

职责：
- scope='initial'：生成完整可运行的 Godot 4.4.1 3D 小游戏工程（含 Web 单线程导出预设）。
- scope='speed'：仅更新 config.json 中的移动速度与版本号。
- scope='subject'：仅更新参考图 / GLB 模型 / subject.json 与版本号。
- scope='action'：仅更新 animation.gd 中的动作参数与版本号。
- scope='rules'：更新 rules.gd、config.json 与版本号，保留可编辑地图 map.gd。
- scope='rebuild'：仅写入版本号（version.txt 与 harness.json）。
- 离线（model 为 None 或不可用）时用参考图生成程序化 3D 主体，并在 harness.json / subject.json 中标记 draft。
"""

from __future__ import annotations

import colorsys
import json
import math
import re
import shutil
import struct
import wave
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

TEMPLATE_DIR = Path(__file__).resolve().parent / "template"

SCOPES = ("initial", "speed", "subject", "action", "rules", "rebuild", "orientation")
MECHANICS = ("collect", "unlock", "race", "avoid")
ROLES = ("player", "item", "vehicle", "enemy")

DEFAULT_MECHANIC_BY_ROLE = {"item": "unlock", "enemy": "avoid", "vehicle": "race", "player": "collect"}
DEFAULT_ROLE_BY_MECHANIC = {"unlock": "item", "avoid": "enemy", "race": "vehicle", "collect": "player"}
DEFAULT_COUNT = {"collect": 5, "unlock": 3, "race": 4, "avoid": 2}
DEFAULT_SPEED = {"player": 5.5, "item": 5.0, "vehicle": 8.0, "enemy": 5.0}
DEFAULT_DURATION = {"collect": 60, "unlock": 75, "race": 60, "avoid": 60}
SUBJECT_HEIGHT = {"player": 1.6, "item": 1.0, "vehicle": 1.15, "enemy": 1.45}
SUBJECT_RADIUS = {"player": 0.5, "item": 0.45, "vehicle": 0.78, "enemy": 0.6}

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_DEFAULT_COLOR = "#4fc3f7"

# 固定障碍物布局：(x, z, 宽, 高, 深)
OBSTACLE_SPECS = [
    (-5.5, 6.0, 2.0, 1.5, 1.2),
    (5.5, 6.0, 2.0, 1.5, 1.2),
    (-8.0, -2.5, 1.6, 1.5, 2.2),
    (8.0, -2.5, 1.6, 1.5, 2.2),
    (-3.0, -8.0, 2.0, 1.5, 1.4),
    (3.0, -8.0, 2.0, 1.5, 1.4),
    (0.0, 0.0, 2.0, 2.2, 2.0),
]

# 收集物 / 钥匙候选点，均已避开障碍物、出生点与终点
COLLECT_POOL = [
    (-7.5, 4.5), (7.5, 4.5), (0.0, 2.8), (-9.5, -0.5), (9.5, -0.5),
    (-5.2, -5.2), (5.2, -5.2), (0.0, -4.6), (-10.0, 8.5), (10.0, 8.5),
    (-10.0, -8.5), (10.0, -8.5),
]

# 竞速检查点顺序
RACE_POOL = [(-8.0, 5.0), (-9.5, -5.0), (0.0, -5.5), (9.5, -5.0), (9.0, 4.5), (0.0, 6.5)]

# 躲避关卡的巡逻路线（均已避开障碍物）
ENEMY_LANES = [
    {"origin": (-6.0, 0.0, 4.0), "axis": (1.0, 0.0, 0.0), "range": 5.0, "speed": 2.4},
    {"origin": (10.0, 0.0, 2.0), "axis": (0.0, 0.0, 1.0), "range": 5.0, "speed": 2.2},
    {"origin": (-6.0, 0.0, -5.0), "axis": (1.0, 0.0, 0.0), "range": 4.5, "speed": 2.5},
    {"origin": (0.0, 0.0, -6.0), "axis": (1.0, 0.0, 0.0), "range": 5.0, "speed": 2.3},
]

DECOR_SPECS = [
    (-12.4, 12.0, "tree", 1.2),
    (12.4, 12.0, "tree", 1.0),
    (-12.4, -12.0, "rock", 1.3),
    (12.4, -12.0, "tree", 1.1),
    (-12.8, 0.0, "crystal", 1.0),
    (12.8, 0.0, "tree", 1.2),
    (0.0, 12.8, "rock", 1.0),
    (-11.8, 7.0, "rock", 0.9),
    (11.8, 7.0, "tree", 0.9),
    (0.0, -12.6, "crystal", 1.1),
]

_PALETTES = [
    (("森林", "树林", "草", "林", "jungle", "forest", "garden", "花园"), "#2f5d3a", "#6fa8cf"),
    (("沙漠", "沙", "荒漠", "desert", "dune"), "#b08a5a", "#e2b57a"),
    (("雪", "冰", "冬", "snow", "ice", "winter"), "#b9c9d8", "#9fb8d6"),
    (("太空", "星", "宇宙", "space", "star", "galaxy"), "#2a2f45", "#0b0f1f"),
    (("熔岩", "火", "火山", "lava", "volcano"), "#4a2b2b", "#3a1414"),
    (("海", "岛", "沙滩", "beach", "ocean", "island"), "#c9b98a", "#5fb0d6"),
    (("城市", "街", "赛博", "city", "neon", "cyber"), "#3a3f4f", "#1a1f33"),
    (("夜", "月", "暗", "night", "moon", "dark"), "#2c3a4a", "#0e1626"),
]


# ============================================================
# 通用小工具
# ============================================================

def _valid_hex(value: Any, fallback: str = _DEFAULT_COLOR) -> str:
    if isinstance(value, str):
        s = value.strip()
        if _HEX_RE.match(s):
            return s.lower()
    return fallback


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    s = _valid_hex(value)
    return int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16)


def _read_json(path: Path, fallback: Any) -> Any:
    try:
        if not path.is_file():
            return fallback
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(fallback, dict) and not isinstance(data, dict):
            return fallback
        return data
    except Exception:
        return fallback


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _vec3(t: tuple[float, float, float]) -> str:
    return f"Vector3({t[0]:.2f}, {t[1]:.2f}, {t[2]:.2f})"


# ============================================================
# 方案归一化
# ============================================================

def _normalize_plan(plan: dict | None) -> dict:
    p = dict(plan or {})
    role = str(p.get("role", "")).strip().lower()
    mechanic = str(p.get("mechanic", "")).strip().lower()
    if mechanic not in MECHANICS:
        mechanic = DEFAULT_MECHANIC_BY_ROLE.get(role, "collect")
    if role not in ROLES:
        role = DEFAULT_ROLE_BY_MECHANIC.get(mechanic, "player")

    def _text(key: str, default: str = "") -> str:
        v = p.get(key, default)
        if v is None:
            return default
        return str(v).strip()

    def _num(key: str, default: float, lo: float, hi: float) -> float:
        try:
            v = float(p.get(key, default))
        except Exception:
            v = default
        if math.isnan(v) or math.isinf(v):
            v = default
        return max(lo, min(hi, v))

    title = _text("title") or "3D 冒险"
    subject = _text("subject") or title
    camera = _text("camera", "follow").lower()
    if camera not in ("follow", "top"):
        camera = "follow"
    checks = p.get("checks", [])
    if not isinstance(checks, list):
        checks = []
    checks = [str(x) for x in checks if str(x).strip()]
    return {
        "title": title,
        "subject": subject,
        "features": _text("features"),
        "color": _valid_hex(p.get("color"), _DEFAULT_COLOR),
        "role": role,
        "actions": _text("actions"),
        "core_action": bool(p.get("core_action", True)),
        "mechanic": mechanic,
        "camera": camera,
        "yaw_degrees": _num("yaw_degrees", 0.0, -360, 360),
        "world": _text("world"),
        "controls": _text("controls"),
        "goal": _text("goal"),
        "rules": _text("rules"),
        "success": _text("success"),
        "failure": _text("failure"),
        "restart": _text("restart"),
        "speed": round(_num("speed", DEFAULT_SPEED.get(role, 5.5), 1.0, 25.0), 3),
        "duration": int(round(_num("duration", DEFAULT_DURATION.get(mechanic, 60), 5, 600))),
        "count": int(round(_num("count", DEFAULT_COUNT.get(mechanic, 5), 1, 12))),
        "checks": checks,
        "reductions": _text("reductions"),
    }


def _pick_palette(text: str) -> dict:
    low = (text or "").lower()
    for keys, ground, sky in _PALETTES:
        if any(k in low for k in keys):
            return {"ground": ground, "sky": sky}
    return {"ground": "#33503f", "sky": "#2a4a6b"}


# ============================================================
# 参考图处理
# ============================================================

def _placeholder_image(hex_color: str) -> Image.Image:
    r, g, b = _hex_to_rgb(hex_color)
    img = Image.new("RGB", (512, 512), (max(0, r - 45), max(0, g - 45), max(0, b - 45)))
    draw = ImageDraw.Draw(img)
    draw.ellipse((116, 86, 396, 366), fill=(r, g, b))
    draw.rectangle((206, 300, 306, 470), fill=(min(255, r + 40), min(255, g + 40), min(255, b + 40)))
    draw.ellipse((200, 180, 242, 222), fill=(20, 24, 32))
    draw.ellipse((270, 180, 312, 222), fill=(20, 24, 32))
    return img


def _dominant_color(img: Image.Image) -> str:
    try:
        small = img.convert("RGB").resize((48, 48), Image.Resampling.BILINEAR)
        q = small.quantize(colors=8, method=Image.Quantize.MEDIANCUT)
        palette = q.getpalette() or []
        counts = q.getcolors() or []
        if not counts or not palette:
            return _DEFAULT_COLOR
        total = sum(c for c, _ in counts) or 1
        best = (79, 195, 247)
        best_score = -1.0
        for count, idx in counts:
            r, g, b = palette[idx * 3: idx * 3 + 3]
            _h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
            weight = 0.35 + s
            if v < 0.08 or v > 0.96:
                weight *= 0.25
            score = (count / total) * weight
            if score > best_score:
                best_score = score
                best = (r, g, b)
        r, g, b = best
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        v = min(max(v, 0.42), 0.95)
        r, g, b = [int(round(c * 255)) for c in colorsys.hsv_to_rgb(h, s, v)]
        return f"#{r:02x}{g:02x}{b:02x}"
    except Exception:
        return _DEFAULT_COLOR


def _load_reference(image: Path | None, dest: Path, fallback_hex: str) -> tuple[Image.Image, str]:
    img: Image.Image | None = None
    if image is not None:
        try:
            p = Path(image)
            if p.is_file():
                with Image.open(p) as im:
                    im.load()
                    img = im.convert("RGB")
        except Exception:
            img = None
    if img is None:
        img = _placeholder_image(fallback_hex)
    if img.width > 1024 or img.height > 1024:
        img.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, format="PNG")
    return img, _dominant_color(img)


# ============================================================
# 地图生成
# ============================================================

def _nudge(x: float, z: float, margin: float, flat_obs: list[tuple[float, float, float, float, float]]) -> tuple[float, float]:
    for ox, oz, w, _h, d in flat_obs:
        if abs(x - ox) < w / 2.0 + margin and abs(z - oz) < d / 2.0 + margin:
            if x >= ox:
                x = ox + w / 2.0 + margin
            else:
                x = ox - w / 2.0 - margin
    x = max(-11.5, min(11.5, x))
    z = max(-11.5, min(11.5, z))
    return x, z


def _build_map(plan: dict) -> dict:
    mechanic = plan["mechanic"]
    count = int(plan["count"])
    obstacles = [((x, h / 2.0, z), (w, h, d)) for (x, z, w, h, d) in OBSTACLE_SPECS]
    flat_obs = list(OBSTACLE_SPECS)
    items: list[tuple[float, float]] = []
    if mechanic in ("collect", "unlock"):
        for i in range(count):
            if i < len(COLLECT_POOL):
                items.append(COLLECT_POOL[i])
            else:
                ang = i * 2.399963
                rad = 4.5 + (i % 3) * 2.2
                x, z = _nudge(math.cos(ang) * rad, math.sin(ang) * rad, 1.2, flat_obs)
                items.append((round(x, 2), round(z, 2)))
    elif mechanic == "race":
        for i in range(count):
            if i < len(RACE_POOL):
                items.append(RACE_POOL[i])
            else:
                ang = -math.pi / 2.0 + float(i - len(RACE_POOL) + 1) * 1.05
                x, z = _nudge(math.cos(ang) * 10.2, math.sin(ang) * 10.2, 1.6, flat_obs)
                items.append((round(x, 2), round(z, 2)))
    enemies: list[dict] = []
    if mechanic == "avoid":
        for i in range(count):
            if i < len(ENEMY_LANES):
                enemies.append(dict(ENEMY_LANES[i]))
            else:
                k = i - len(ENEMY_LANES)
                enemies.append({
                    "origin": (-8.5 if k % 2 == 0 else 8.5, 0.0, 8.5 if (k // 2) % 2 == 0 else -8.5),
                    "axis": (0.0, 0.0, 1.0),
                    "range": 2.0,
                    "speed": 2.0,
                })
    goal = (0.0, 0.0, -11.0 if mechanic == "avoid" else -10.5)
    decor = [{"pos": (x, 0.0, z), "kind": k, "scale": s} for (x, z, k, s) in DECOR_SPECS]
    return {
        "spawn": (0.0, 0.0, 8.0),
        "bounds": 13.0,
        "goal": goal,
        "goal_radius": 1.8,
        "items": items,
        "obstacles": obstacles,
        "enemies": enemies,
        "decor": decor,
    }


def _render_map(m: dict) -> str:
    lines = [
        "extends RefCounted",
        "# 可编辑地图：直接修改本文件中的坐标与尺寸即可调整关卡布局。",
        "# 修改后无需重新生成，游戏运行时会直接读取这里的数据。",
        "",
        f"const SPAWN := {_vec3(m['spawn'])}",
        f"const BOUNDS := {m['bounds']:.2f}",
        f"const GOAL := {_vec3(m['goal'])}",
        f"const GOAL_RADIUS := {m['goal_radius']:.2f}",
        "",
        "# 收集物 / 钥匙 / 检查点位置（按顺序使用）",
        "const ITEMS := [",
    ]
    for x, z in m["items"]:
        lines.append(f"\tVector3({x:.2f}, 0.00, {z:.2f}),")
    lines += ["]", "", "# 障碍物：pos 为中心点，size 为 (宽, 高, 深)", "const OBSTACLES := ["]
    for pos, size in m["obstacles"]:
        lines.append(f'\t{{"pos": {_vec3(pos)}, "size": {_vec3(size)}}},')
    lines += [
        "]",
        "",
        "# 巡逻敌人：origin 为巡逻中心，axis 为方向，range 为单侧距离，speed 为速度",
        "const ENEMIES := [",
    ]
    for e in m["enemies"]:
        lines.append(
            f'\t{{"origin": {_vec3(e["origin"])}, "axis": {_vec3(e["axis"])}, '
            f'"range": {e["range"]:.2f}, "speed": {e["speed"]:.2f}}},'
        )
    lines += ["]", "", "# 装饰物（不参与碰撞）：kind 可为 tree / rock / crystal", "const DECOR := ["]
    for d in m["decor"]:
        lines.append(f'\t{{"pos": {_vec3(d["pos"])}, "kind": "{d["kind"]}", "scale": {d["scale"]:.2f}}},')
    lines += [
        "]",
        "",
        "static func get_data() -> Dictionary:",
        "\treturn {",
        '\t\t"spawn": SPAWN,',
        '\t\t"bounds": BOUNDS,',
        '\t\t"goal": GOAL,',
        '\t\t"goal_radius": GOAL_RADIUS,',
        '\t\t"items": ITEMS,',
        '\t\t"obstacles": OBSTACLES,',
        '\t\t"enemies": ENEMIES,',
        '\t\t"decor": DECOR,',
        "\t}",
        "",
    ]
    return "\n".join(lines)


# ============================================================
# 动作参数
# ============================================================

def _action_profile(plan: dict) -> dict:
    role = plan["role"]
    base_map = {
        "player": {"bob": 0.07, "sway": 0.25, "spin": 0.0, "hover": 0.0, "limb_amp": 0.85, "leg_amp": 0.9, "wheel": 0.0, "squash": 0.28, "tilt": 0.08, "tail": 0.15, "float_speed": 2.0},
        "enemy": {"bob": 0.05, "sway": 0.35, "spin": 0.0, "hover": 0.0, "limb_amp": 0.9, "leg_amp": 1.0, "wheel": 0.0, "squash": 0.22, "tilt": 0.08, "tail": 0.45, "float_speed": 2.2},
        "vehicle": {"bob": 0.02, "sway": 0.1, "spin": 0.0, "hover": 0.0, "limb_amp": 0.0, "leg_amp": 0.0, "wheel": 1.0, "squash": 0.2, "tilt": 0.14, "tail": 0.0, "float_speed": 2.0},
        "item": {"bob": 0.12, "sway": 0.1, "spin": 1.0, "hover": 0.3, "limb_amp": 0.0, "leg_amp": 0.0, "wheel": 0.0, "squash": 0.3, "tilt": 0.05, "tail": 0.1, "float_speed": 2.2},
    }
    prof = dict(base_map.get(role, base_map["player"]))
    text = (plan.get("actions") or "").lower()
    if any(k in text for k in ("跳", "跃", "蹦", "hop", "jump")):
        prof["bob"] += 0.1
        prof["leg_amp"] += 0.25
    if any(k in text for k in ("跑", "冲", "疾", "run", "dash", "fast", "sprint")):
        prof["limb_amp"] += 0.25
        prof["leg_amp"] += 0.25
        prof["bob"] += 0.02
    if any(k in text for k in ("旋转", "自转", "转圈", "spin", "roll")):
        prof["spin"] += 1.5
        if role == "vehicle":
            prof["wheel"] += 0.5
    if any(k in text for k in ("悬浮", "漂浮", "飞", "hover", "float", "fly")):
        prof["hover"] += 0.28
        prof["bob"] += 0.04
    if any(k in text for k in ("摇", "摆", "尾", "wag", "sway", "wave")):
        prof["sway"] += 0.25
        prof["tail"] += 0.45
    if any(k in text for k in ("挥", "拍", "翅", "flap", "wing")):
        prof["limb_amp"] += 0.2
        prof["sway"] += 0.2
    if any(k in text for k in ("轮", "滚", "wheel")):
        prof["wheel"] += 0.4
    if any(k in text for k in ("点头", "呼吸", "idle")):
        prof["bob"] += 0.03
    for key in prof:
        prof[key] = round(max(0.0, min(3.5, float(prof[key]))), 3)
    return prof


def _render_animation(plan: dict) -> str:
    tpl = (TEMPLATE_DIR / "animation.gd").read_text(encoding="utf-8")
    prof = _action_profile(plan)
    tokens = {
        "__BOB__": "bob",
        "__SWAY__": "sway",
        "__SPIN__": "spin",
        "__HOVER__": "hover",
        "__LIMB__": "limb_amp",
        "__LEG__": "leg_amp",
        "__WHEEL__": "wheel",
        "__SQUASH__": "squash",
        "__TILT__": "tilt",
        "__TAIL__": "tail",
        "__FLOAT_SPEED__": "float_speed",
    }
    for token, key in tokens.items():
        tpl = tpl.replace(token, f"{prof[key]:.3f}")
    return tpl


# ============================================================
# 自定义玩法脚本 rules.gd
# ============================================================

def _indent_cols(line: str) -> int:
    cols = 0
    for ch in line:
        if ch == "\t":
            cols += 4
        elif ch == " ":
            cols += 1
        else:
            break
    return cols


def _normalize_body_lines(body: str) -> list[str]:
    if not body:
        return []
    text = body.replace("\r\n", "\n").replace("\r", "\n")
    raw_lines = text.split("\n")
    while raw_lines and raw_lines[0].strip() == "":
        raw_lines.pop(0)
    while raw_lines and raw_lines[-1].strip() == "":
        raw_lines.pop()
    if not raw_lines:
        return []
    indents = [_indent_cols(ln) for ln in raw_lines if ln.strip() != ""]
    base = min(indents) if indents else 0
    positives = [c - base for c in indents if c - base > 0]
    unit = min(positives) if positives else 4
    out: list[str] = []
    for ln in raw_lines:
        if ln.strip() == "":
            out.append("")
            continue
        cols = _indent_cols(ln) - base
        content = ln.lstrip(" \t").rstrip()
        level = int(round(cols / unit)) if cols > 0 else 0
        if level < 0:
            level = 0
        out.append("\t" * level + content)
    if all(not ln.strip() or ln.strip().startswith("#") for ln in out):
        out.append("pass")
    return out


def _render_rules(body: str | None) -> str:
    lines = [
        "extends Node",
        "# 自定义玩法脚本：每帧在游戏进行中被调用。",
        "# 可用对象：game.player (Node3D), game.speed (float), game.score (int),",
        "# game.time_left (float), game.finish(won: bool), game.subject (Node3D)。",
        "",
        "var game = null",
        "",
        "func tick(delta: float) -> void:",
    ]
    body_lines = _normalize_body_lines(body or "")
    if not body_lines:
        body_lines = ["pass"]
    for ln in body_lines:
        lines.append(("\t" + ln) if ln else "")
    return "\n".join(lines) + "\n"


# ============================================================
# 程序合成音效
# ============================================================

def _synth(segments: list[tuple[float, float, float, float, str]], rate: int = 22050) -> list[float]:
    samples: list[float] = []
    for f0, f1, dur, vol, wave_type in segments:
        n = max(1, int(rate * dur))
        phase = 0.0
        for i in range(n):
            t = i / max(n - 1, 1)
            freq = f0 + (f1 - f0) * t
            phase += 2.0 * math.pi * freq / rate
            if wave_type == "square":
                s = (1.0 if math.sin(phase) >= 0.0 else -1.0) * 0.5
            elif wave_type == "tri":
                s = (2.0 / math.pi) * math.asin(math.sin(phase))
            elif wave_type == "noise":
                s = math.sin(phase * 3.7 + i * 12.9898) * math.sin(i * 78.233) * 0.7
            else:
                s = math.sin(phase)
            attack = min(1.0, i / max(1, int(rate * 0.006)))
            env = attack * (max(0.0, 1.0 - t) ** 1.4)
            samples.append(s * vol * env)
    return samples


_SFX_SPECS: dict[str, list[tuple[float, float, float, float, str]]] = {
    "pickup": [(880.0, 1320.0, 0.14, 0.8, "sine"), (1320.0, 1760.0, 0.1, 0.55, "sine")],
    "unlock": [(523.25, 523.25, 0.12, 0.6, "tri"), (659.25, 659.25, 0.12, 0.6, "tri"), (783.99, 783.99, 0.14, 0.65, "tri"), (1046.5, 1046.5, 0.32, 0.7, "sine")],
    "checkpoint": [(660.0, 660.0, 0.1, 0.65, "square"), (990.0, 990.0, 0.16, 0.6, "sine")],
    "hit": [(220.0, 80.0, 0.26, 0.85, "square"), (180.0, 60.0, 0.2, 0.5, "noise")],
    "win": [(523.25, 523.25, 0.12, 0.6, "tri"), (659.25, 659.25, 0.12, 0.62, "tri"), (783.99, 783.99, 0.12, 0.65, "tri"), (1046.5, 1046.5, 0.18, 0.7, "tri"), (1318.5, 1318.5, 0.38, 0.72, "sine")],
    "lose": [(392.0, 392.0, 0.14, 0.6, "tri"), (329.63, 329.63, 0.14, 0.6, "tri"), (261.63, 261.63, 0.16, 0.62, "tri"), (196.0, 130.0, 0.36, 0.65, "sine")],
    "click": [(620.0, 880.0, 0.06, 0.55, "sine")],
}


def _write_wav(path: Path, samples: list[float], rate: int = 22050) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    peak = max((abs(s) for s in samples), default=1.0) or 1.0
    scale = 0.86 / peak
    frames = bytearray()
    for s in samples:
        v = int(max(-1.0, min(1.0, s * scale)) * 32767.0)
        frames += struct.pack("<h", v)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))


def _write_audio_assets(directory: Path, overwrite: bool = False) -> None:
    audio_dir = directory / "assets" / "audio"
    for name, segments in _SFX_SPECS.items():
        dest = audio_dir / f"{name}.wav"
        if overwrite or not dest.is_file():
            _write_wav(dest, _synth(segments))


# ============================================================
# 工程文件
# ============================================================

def _write_project_godot(directory: Path, plan: dict, version: int) -> None:
    tpl = (TEMPLATE_DIR / "project.godot").read_text(encoding="utf-8")
    title = plan["title"].replace('"', "'").replace("\n", " ").strip() or "3D 冒险"
    desc = f"由本地游戏生成工作台创建的 Godot 4.4.1 工程 · 版本 {int(version)}"
    text = tpl.replace("__TITLE__", title).replace("__DESCRIPTION__", desc).replace("__VERSION__", str(int(version)))
    _write_text(directory / "project.godot", text)


def _ensure_core_files(directory: Path, overwrite: bool = False) -> None:
    files = {
        "main.gd": "main.gd",
        "main.tscn": "main.tscn",
        "subject.gd": "subject.gd",
        "export_presets.cfg": "export_presets.cfg",
        "icon.svg": "icon.svg",
    }
    for src_name, dest_rel in files.items():
        src = TEMPLATE_DIR / src_name
        dest = directory / dest_rel
        if src.is_file() and (overwrite or not dest.exists()):
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
    font_src = TEMPLATE_DIR / "assets" / "fonts" / "cjk.ttf"
    font_dest = directory / "assets" / "fonts" / "cjk.ttf"
    if font_src.is_file() and (overwrite or not font_dest.exists()):
        font_dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(font_src, font_dest)
    lic_src = TEMPLATE_DIR / "assets" / "fonts" / "LICENSE.txt"
    if lic_src.is_file() and (overwrite or not (font_dest.parent / "LICENSE.txt").exists()):
        shutil.copyfile(lic_src, font_dest.parent / "LICENSE.txt")
    _write_audio_assets(directory, overwrite=overwrite)


def _build_config(plan: dict, version: int, palette: dict) -> dict:
    return {
        "version": int(version),
        "title": plan["title"],
        "subject": plan["subject"],
        "features": plan["features"],
        "color": plan["color"],
        "role": plan["role"],
        "mechanic": plan["mechanic"],
        "actions": plan["actions"],
        "core_action": plan["core_action"],
        "camera": plan["camera"],
        "world": plan["world"],
        "controls": plan["controls"],
        "goal": plan["goal"],
        "rules": plan["rules"],
        "success": plan["success"],
        "failure": plan["failure"],
        "restart": plan["restart"],
        "speed": plan["speed"],
        "duration": plan["duration"],
        "count": plan["count"],
        "checks": plan["checks"],
        "reductions": plan["reductions"],
        "palette": palette,
    }


def _merge_config(existing: dict, plan: dict, raw_plan: dict, version: int) -> dict:
    palette = existing.get("palette") if isinstance(existing.get("palette"), dict) else _pick_palette(
        " ".join([plan["title"], plan["world"], plan["subject"], plan["features"]])
    )
    cfg = _build_config(plan, version, palette)
    raw = raw_plan if isinstance(raw_plan, dict) else {}
    for key in list(cfg.keys()):
        if key in ("version", "palette"):
            continue
        if key in raw and raw[key] is not None:
            if isinstance(raw[key], str) and raw[key].strip() == "" and key in existing:
                cfg[key] = existing[key]
        elif key in existing:
            cfg[key] = existing[key]
    if "role" in raw or "mechanic" in raw:
        cfg["role"] = plan["role"]
        cfg["mechanic"] = plan["mechanic"]
    return cfg


def _subject_assets(
    directory: Path,
    plan: dict,
    image: Path | None,
    model: Path | None,
    subject_hex: str,
) -> tuple[dict, bool, str]:
    assets = directory / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    _img, dominant = _load_reference(image, assets / "reference.png", subject_hex)
    glb_dest = assets / "subject_model.bin"
    legacy_glb = assets / "subject.glb"
    legacy_import = assets / "subject.glb.import"
    use_model = False
    draft = True
    reason = ""
    if model is not None:
        try:
            model_path = Path(model)
            if model_path.is_file() and model_path.stat().st_size > 0:
                if not (glb_dest.exists() and model_path.resolve() == glb_dest.resolve()):
                    shutil.copyfile(model_path, glb_dest)
                use_model = True
                draft = False
            else:
                reason = "离线模式：未提供可用的 GLB 模型，主体使用参考图程序化 3D 表示"
        except Exception:
            reason = "离线模式：读取 GLB 模型失败，主体使用参考图程序化 3D 表示"
    else:
        reason = "离线模式：主体使用参考图程序化 3D 表示（未生成 GLB 模型）"
    if not use_model:
        if glb_dest.exists():
            glb_dest.unlink()
    for stale in (legacy_glb, legacy_import):
        if stale.exists():
            stale.unlink()
    role = plan["role"]
    subject_cfg = {
        "role": role,
        "color": dominant or subject_hex,
        "use_model": use_model,
        "model": "res://assets/subject_model.bin" if use_model else "",
        "draft": draft,
        "draft_reason": reason,
        "height": SUBJECT_HEIGHT.get(role, 1.6),
        "yaw_degrees": plan["yaw_degrees"],
        "radius": SUBJECT_RADIUS.get(role, 0.5),
        "source_image": "res://assets/reference.png",
    }
    return subject_cfg, draft, reason


def _write_version(
    directory: Path,
    version: int,
    scope: str | None = None,
    plan: dict | None = None,
    draft: bool | None = None,
    reason: str | None = None,
) -> None:
    _write_text(directory / "version.txt", f"{int(version)}\n")
    meta_path = directory / "harness.json"
    meta = _read_json(meta_path, {})
    if not isinstance(meta, dict):
        meta = {}
    meta["generator"] = "local-harness-godot"
    meta["godot"] = "4.4.1"
    meta["version"] = int(version)
    if scope and scope != "rebuild":
        meta["scope"] = scope
    if plan is not None:
        meta["title"] = plan["title"]
        meta["mechanic"] = plan["mechanic"]
        meta["role"] = plan["role"]
        meta["subject"] = plan["subject"]
    if draft is not None:
        meta["draft"] = bool(draft)
        meta["draft_reason"] = reason or ""
        meta["offline_subject"] = bool(draft)
    _write_json(meta_path, meta)


def _render_readme(plan: dict, version: int, draft: bool, reason: str) -> str:
    mechanic_names = {"collect": "收集", "unlock": "开锁", "race": "竞速", "avoid": "躲避"}
    role_names = {"player": "角色", "item": "道具", "vehicle": "载具", "enemy": "敌人"}
    lines = [
        f"# {plan['title']}",
        "",
        f"版本：v{int(version)}（运行时的当前版本以 `version.txt` 为准，并显示在游戏左上角）",
        "",
        "## 一局怎么玩",
        "",
        f"- 主体：{plan['subject']}（{role_names.get(plan['role'], plan['role'])}）",
        f"- 玩法：{mechanic_names.get(plan['mechanic'], plan['mechanic'])}",
        f"- 目标：{plan['goal'] or '见游戏内提示'}",
        f"- 世界与镜头：{plan['world'] or '3D 场景'}（{ '俯视' if plan['camera'] == 'top' else '跟随' }镜头）",
        f"- 动作：{plan['actions'] or '程序化动作与反馈'}",
        "",
        "### 操作（键盘与鼠标）",
        "",
        "- `W` 加速，`S` 制动或倒车，`A/D` 转向，空格刹车" if plan["role"] == "vehicle" else "- `WASD` / 方向键：移动（相对镜头方向）",
        "- 鼠标左键或右键拖动：旋转视角",
        "- 鼠标滚轮：拉近 / 拉远镜头",
        "- 空格 / 回车：开始游戏、结算后重开",
        "- `R`：随时重新开始本局（复位位置、进度、时间、生命与机关）",
        "",
        "## 用 Godot 4.4.1 打开",
        "",
        "1. 使用 Godot 4.4.1 编辑器打开本目录的 `project.godot`。",
        "2. 主场景为 `res://main.tscn`，按 `F5` 运行；无需安装额外插件或下载资源。",
        "3. 首次打开会自动导入资源；游戏第一帧渲染完成后会在控制台输出 `HARNESS_READY`。",
        "",
        "命令行验证：",
        "",
        "```bash",
        "godot --headless --path . --import",
        "godot --headless --path . --quit-after 120",
        "```",
        "",
        "Web 导出（`export_presets.cfg` 已配置 Web 单线程预设，兼容普通静态托管）：",
        "",
        "```bash",
        'godot --headless --path . --export-release "Web" build/web/index.html',
        "```",
        "",
        "## 文件说明",
        "",
        "- `main.gd` / `main.tscn`：主场景与通用玩法逻辑（移动、镜头、四种互动、界面、音效、结算与重开）。",
        "- `map.gd`：**可编辑地图**。修改出生点、终点、道具/检查点/钥匙位置、障碍物、巡逻路线和装饰即可调整关卡，无需重新生成。",
        "- `rules.gd`：自定义玩法脚本，在 `func tick(delta)` 中可访问 `game.player`、`game.speed`、`game.score`、`game.time_left`、`game.finish(won)`、`game.subject`。",
        "- `animation.gd`：程序化动作参数（`PROFILE`），可单独调整幅度与节奏。",
        "- `config.json`：玩法配置（速度、时长、数量、镜头、目标与配色）。",
        "- `subject.json`：主体配置（角色、颜色、是否使用 GLB、比例与碰撞半径）。",
        "- `assets/reference.png`：参考图副本（离线时贴到程序化 3D 主体上）。",
        "- `assets/subject_model.bin`：生成的 GLB 主体模型原始数据（如提供，运行时由 GLTFDocument 加载）。",
        "- `assets/audio/*.wav`：程序合成的基础音效。",
        "- `assets/fonts/cjk.ttf`：中文界面字体子集（文泉驿微米黑，Apache 2.0 / GPLv3 字体例外）。",
        "- `version.txt` / `harness.json`：当前版本号与生成元数据（含草稿标记）。",
        "- `export_presets.cfg`：Web 单线程导出预设。",
        "",
        "## 素材来源",
        "",
        "- 主体参考图：由创作者提供，已复制到 `assets/reference.png`，运行时不依赖工作台缓存或外部路径。",
    ]
    if draft:
        lines.append(f"- 主体模型：未使用 GLB。{reason or '离线程序化 3D 表示'}。")
    else:
        lines.append("- 主体模型：`assets/subject_model.bin`（GLB 原始数据，已保存在工程内，见 DELIVERY.md）。")
    lines += [
        "- 界面字体：文泉驿微米黑子集（见 `assets/fonts/LICENSE.txt`）。",
        "- 音效与粒子：全部由程序合成 / 生成，无外部下载素材。",
        "- 运行游戏不需要任何生成服务密钥或网络请求。",
        "",
    ]
    return "\n".join(lines)


# ============================================================
# 对外入口
# ============================================================

def _generate_full(
    directory: Path,
    plan: dict,
    version: int,
    image: Path | None,
    model: Path | None,
    body: str | None,
    scope: str,
) -> None:
    _write_project_godot(directory, plan, version)
    _ensure_core_files(directory, overwrite=True)
    _write_text(directory / "map.gd", _render_map(_build_map(plan)))
    _write_text(directory / "animation.gd", _render_animation(plan))
    _write_text(directory / "rules.gd", _render_rules(body))
    subject_cfg, draft, reason = _subject_assets(directory, plan, image, model, plan["color"])
    _write_json(directory / "subject.json", subject_cfg)
    palette = _pick_palette(" ".join([plan["title"], plan["world"], plan["subject"], plan["features"]]))
    _write_json(directory / "config.json", _build_config(plan, version, palette))
    _write_json(directory / "plan.json", plan)
    _write_text(directory / "README.md", _render_readme(plan, version, draft, reason))
    _write_version(directory, version, scope, plan, draft, reason)


def generate(
    directory: Path,
    plan: dict,
    version: int,
    image: Path,
    model: Path | None,
    body: str,
    scope: str,
) -> None:
    """生成或局部更新 Godot 4.4.1 3D 游戏工程。"""
    if scope not in SCOPES:
        raise ValueError(f"未知的生成范围: {scope}")
    try:
        version_int = int(version)
    except Exception as exc:
        raise ValueError(f"版本号无效: {version!r}") from exc
    if version_int < 0:
        raise ValueError(f"版本号不能为负: {version_int}")
    plan_n = _normalize_plan(plan)
    raw_plan = plan if isinstance(plan, dict) else {}
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    image_path = Path(image) if image is not None else None
    model_path = Path(model) if model is not None else None
    is_existing = (directory / "project.godot").is_file() and (directory / "main.gd").is_file()

    if scope == "initial" or not is_existing:
        _generate_full(directory, plan_n, version_int, image_path, model_path, body, scope)
        return

    if scope == "rebuild":
        _write_version(directory, version_int, "rebuild")
        return

    _ensure_core_files(directory, overwrite=False)

    if scope == "orientation":
        cfg = _read_json(directory / "subject.json", {})
        cfg["yaw_degrees"] = plan_n["yaw_degrees"]
        _write_json(directory / "subject.json", cfg)
        _write_json(directory / "plan.json", plan_n)
        _write_version(directory, version_int, scope, plan_n)
    elif scope == "speed":
        cfg = _read_json(directory / "config.json", {})
        if not isinstance(cfg, dict) or not cfg:
            palette = _pick_palette(" ".join([plan_n["title"], plan_n["world"], plan_n["subject"]]))
            cfg = _build_config(plan_n, version_int, palette)
        new_speed = plan_n["speed"] if "speed" in raw_plan else cfg.get("speed", plan_n["speed"])
        cfg["speed"] = max(1.0, min(25.0, float(new_speed)))
        _write_json(directory / "config.json", cfg)
        _write_json(directory / "plan.json", plan_n)
        _write_version(directory, version_int, scope, plan_n)
    elif scope == "subject":
        subject_cfg, draft, reason = _subject_assets(directory, plan_n, image_path, model_path, plan_n["color"])
        _write_json(directory / "subject.json", subject_cfg)
        _write_json(directory / "plan.json", plan_n)
        _write_version(directory, version_int, scope, plan_n, draft, reason)
    elif scope == "action":
        _write_text(directory / "animation.gd", _render_animation(plan_n))
        _write_json(directory / "plan.json", plan_n)
        _write_version(directory, version_int, scope, plan_n)
    elif scope == "rules":
        existing_cfg = _read_json(directory / "config.json", {})
        if not isinstance(existing_cfg, dict):
            existing_cfg = {}
        cfg = _merge_config(existing_cfg, plan_n, raw_plan, version_int)
        _write_json(directory / "config.json", cfg)
        _write_text(directory / "rules.gd", _render_rules(body))
        _write_json(directory / "plan.json", plan_n)
        _write_version(directory, version_int, scope, plan_n)
