#!/usr/bin/env python3
"""Real-browser Playwright recorder & smart ffmpeg editor for Meshloom 3-Turn Studio demos.

Records the full Meshloom Web Studio UI (http://127.0.0.1:5173) at 1280x720 with WebGL
enabled under xvfb-run, preserving 100% of the unedited 1x raw video and segmented timeline
JSON in ``pipelines/demos/raw/``, then exports a crisp <5 minute H.264 MP4 in
``pipelines/demos/`` where only pure waiting segments (LLM thinking / 3D gen / Godot build)
are sped up (4x-8x) while all user interactions, UI feedback, 3D viewer previews, and
Godot gameplay stay strictly at 1x native speed.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
DEMOS_DIR = ROOT / "pipelines" / "demos"
RAW_DIR = DEMOS_DIR / "raw"
KEYFRAMES_DIR = DEMOS_DIR / "keyframes"


class TimelineRecorder:
    """Tracks contiguous 1x ('realtime') and fast-forwardable ('wait') segments."""

    def __init__(self, t0: float) -> None:
        self.t0 = t0
        self.segments: list[dict[str, Any]] = []
        self._cur_kind: str | None = None
        self._cur_label: str = ""
        self._cur_start: float = 0.0

    def now(self) -> float:
        return round(max(0.0, time.monotonic() - self.t0), 3)

    def mark(self, kind: str, label: str) -> None:
        t = self.now()
        if self._cur_kind is not None and t > self._cur_start + 0.05:
            self.segments.append(
                {
                    "start": self._cur_start,
                    "end": t,
                    "kind": self._cur_kind,
                    "label": self._cur_label,
                }
            )
        self._cur_kind = kind
        self._cur_label = label
        self._cur_start = t

    def finish(self) -> list[dict[str, Any]]:
        t = self.now()
        if self._cur_kind is not None and t > self._cur_start + 0.05:
            self.segments.append(
                {
                    "start": self._cur_start,
                    "end": t,
                    "kind": self._cur_kind,
                    "label": self._cur_label,
                }
            )
        self._cur_kind = None
        return self.segments


def find_chromium() -> str | None:
    for candidate in (
        os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE"),
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/usr/bin/google-chrome",
    ):
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def ffprobe_info(path: Path) -> dict[str, Any]:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=width,height,codec_name,avg_frame_rate",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    fmt = data.get("format") or {}
    streams = data.get("streams") or [{}]
    vstream = next((s for s in streams if s.get("width")), streams[0])
    return {
        "duration_s": round(float(fmt.get("duration") or 0.0), 2),
        "size_bytes": int(fmt.get("size") or path.stat().st_size),
        "size_mb": round(int(fmt.get("size") or path.stat().st_size) / (1024 * 1024), 2),
        "width": int(vstream.get("width") or 0),
        "height": int(vstream.get("height") or 0),
        "codec": str(vstream.get("codec_name") or ""),
    }


def _merge_adjacent_segments(segments: list[dict[str, Any]], total_duration: float) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    for seg in segments:
        s = max(0.0, min(float(seg["start"]), total_duration))
        e = max(0.0, min(float(seg["end"]), total_duration))
        if e - s < 0.15:
            continue
        kind = seg["kind"]
        if merged and merged[-1]["kind"] == kind and abs(merged[-1]["end"] - s) < 0.25:
            merged[-1]["end"] = e
            merged[-1]["label"] += f"+{seg.get('label', '')}"
        else:
            merged.append({"start": round(s, 3), "end": round(e, 3), "kind": kind, "label": seg.get("label", "")})
    if merged and total_duration - merged[-1]["end"] > 0.5:
        merged[-1]["end"] = round(total_duration, 3)
    return merged


def edit_video(
    raw_video: Path,
    timeline_path: Path,
    out_mp4: Path,
    *,
    min_wait_speed: float = 4.0,
    max_wait_speed: float = 8.0,
    target_max_seconds: float = 275.0,
) -> dict[str, Any]:
    """Smart ffmpeg editor: 1x on realtime segments, 4x-8x (auto-scaled) on wait segments."""
    raw_info = ffprobe_info(raw_video)
    total_raw = raw_info["duration_s"]
    tl = json.loads(timeline_path.read_text(encoding="utf-8"))
    segs = _merge_adjacent_segments(tl.get("segments") or [], total_raw)

    if not segs:
        segs = [{"start": 0.0, "end": total_raw, "kind": "realtime", "label": "full"}]

    rt_dur = sum(s["end"] - s["start"] for s in segs if s["kind"] == "realtime")
    wait_dur = sum(s["end"] - s["start"] for s in segs if s["kind"] == "wait")

    # Pick wait speedup in [4x, 8x] aiming cleanly below target_max_seconds (strictly <300s)
    if wait_dur <= 1.0:
        wait_speed = 1.0
    else:
        desired_wait_budget = max(25.0, target_max_seconds - rt_dur)
        needed_speed = wait_dur / desired_wait_budget
        wait_speed = max(min_wait_speed, min(max_wait_speed, needed_speed))
        if rt_dur + (wait_dur / wait_speed) > 290.0:
            # Cap strictly below 285s if raw wait was extraordinarily long
            wait_speed = max(wait_speed, wait_dur / max(15.0, 285.0 - rt_dur))

    print(
        f"[ffmpeg] raw={total_raw:.1f}s (realtime={rt_dur:.1f}s, wait={wait_dur:.1f}s) "
        f"-> wait_speed={wait_speed:.2f}x | est_out={rt_dur + (wait_dur / wait_speed if wait_speed else 0):.1f}s",
        flush=True,
    )

    filter_parts: list[str] = []
    concat_inputs: list[str] = []
    for idx, seg in enumerate(segs):
        speed = 1.0 if seg["kind"] == "realtime" else wait_speed
        pts_factor = 1.0 / speed
        filter_parts.append(
            f"[0:v]trim=start={seg['start']:.3f}:end={seg['end']:.3f},"
            f"setpts=({pts_factor:.6f})*(PTS-STARTPTS),fps=30[v{idx}]"
        )
        concat_inputs.append(f"[v{idx}]")

    filter_complex = ";".join(filter_parts) + f";{''.join(concat_inputs)}concat=n={len(segs)}:v=1:a=0[outv]"

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp_mp4 = out_mp4.with_suffix(".tmp.mp4")
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(raw_video),
        "-filter_complex",
        filter_complex,
        "-map",
        "[outv]",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "21",
        "-preset",
        "medium",
        "-movflags",
        "+faststart",
        str(tmp_mp4),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    os.replace(tmp_mp4, out_mp4)
    out_info = ffprobe_info(out_mp4)
    print(
        f"[ffmpeg] Exported {out_mp4.name}: {out_info['duration_s']:.1f}s, "
        f"{out_info['width']}x{out_info['height']}, {out_info['size_mb']:.2f} MB",
        flush=True,
    )
    return {
        "raw": raw_info,
        "edited": out_info,
        "wait_speed": round(wait_speed, 2),
        "realtime_s": round(rt_dur, 1),
        "wait_raw_s": round(wait_dur, 1),
    }


def _human_type(page: Any, locator: Any, text: str) -> None:
    locator.click()
    time.sleep(0.25)
    # Type in natural short chunks so 1x playback looks realistic yet crisp
    chunk_size = 10
    for i in range(0, len(text), chunk_size):
        page.keyboard.insert_text(text[i : i + chunk_size])
        time.sleep(0.06)
    time.sleep(0.3)


def _play_godot_stage(
    page: Any,
    duration_s: float,
    *,
    keyframe_path: Path | None = None,
    play_profile: str = "default",
) -> bool:
    """Focus the Godot WebGL iframe canvas and perform genre-appropriate real keyboard + mouse gameplay."""
    iframe_loc = page.locator('iframe[title="Godot WebGL 3D 舞台"]')
    try:
        iframe_loc.wait_for(state="visible", timeout=20000)
    except Exception:
        print("[play] Godot iframe not visible", flush=True)
        return False

    # Wait briefly for WebGL canvas to initialize & render first frames
    time.sleep(2.5)
    box = iframe_loc.bounding_box()
    if not box or box["width"] < 100 or box["height"] < 100:
        print(f"[play] Unexpected iframe box: {box}", flush=True)
        return False

    cx = box["x"] + box["width"] * 0.5
    cy = box["y"] + box["height"] * 0.5

    # Click inside Godot canvas to give it keyboard focus
    page.mouse.click(cx, cy)
    time.sleep(0.5)
    page.mouse.click(cx, cy)
    time.sleep(0.35)

    t_end = time.monotonic() + max(3.0, duration_s)
    captured_kf = False
    step = 0

    if play_profile == "racing":
        # Continuous throttle + corner steering + handbrake drift bursts
        page.keyboard.down("KeyW")
        try:
            maneuvers = [
                (None, 1.4, False),
                ("KeyD", 1.1, True),
                (None, 1.3, False),
                ("KeyA", 1.1, True),
                ("KeyD", 0.9, False),
                (None, 1.4, False),
                ("KeyA", 1.2, True),
            ]
            while time.monotonic() < t_end:
                steer, hold_s, drift = maneuvers[step % len(maneuvers)]
                remain = t_end - time.monotonic()
                if remain <= 0.2:
                    break
                hold = min(hold_s, remain)
                if steer:
                    page.keyboard.down(steer)
                if drift and hold > 0.5:
                    page.keyboard.down("Space")
                    time.sleep(min(0.75, hold * 0.65))
                    page.keyboard.up("Space")
                    time.sleep(max(0.1, hold - min(0.75, hold * 0.65)))
                else:
                    time.sleep(hold)
                if steer:
                    page.keyboard.up(steer)
                if keyframe_path is not None and not captured_kf and step >= 2:
                    keyframe_path.parent.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(keyframe_path), full_page=False)
                    captured_kf = True
                    print(f"[play] Captured gameplay keyframe -> {keyframe_path.name}", flush=True)
                step += 1
        finally:
            page.keyboard.up("KeyW")
    elif play_profile == "roguelite":
        # Circle-strafe kiting + Space dash-nova + Digit1/Digit2 for 3-choice level-up cards
        strafe = [
            (("KeyW", "KeyD"), 1.5, True),
            (("KeyS", "KeyD"), 1.4, False),
            (("KeyS", "KeyA"), 1.5, True),
            (("KeyW", "KeyA"), 1.4, False),
            (("KeyW",), 1.3, True),
            (("KeyD",), 1.2, False),
        ]
        while time.monotonic() < t_end:
            keys, hold_s, dash = strafe[step % len(strafe)]
            remain = t_end - time.monotonic()
            if remain <= 0.2:
                break
            hold = min(hold_s, remain)
            for k in keys:
                page.keyboard.down(k)
            if dash and hold > 0.5:
                time.sleep(0.35)
                page.keyboard.press("Space")
                time.sleep(max(0.1, hold - 0.35))
            else:
                time.sleep(hold)
            for k in keys:
                page.keyboard.up(k)
            # Periodically select upgrade card 1 or 2 if level-up modal is open
            if step % 2 == 1:
                page.keyboard.press("Digit1" if (step % 4 == 1) else "Digit2")
                time.sleep(0.15)
            if keyframe_path is not None and not captured_kf and step >= 2:
                keyframe_path.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(keyframe_path), full_page=False)
                captured_kf = True
                print(f"[play] Captured gameplay keyframe -> {keyframe_path.name}", flush=True)
            step += 1
    elif play_profile == "brawler":
        # Aggressive arena movement + charged Space shockwave slams
        brawl = [
            ("KeyW", 1.1, 0.5),
            ("KeyD", 1.0, 0.0),
            ("KeyS", 1.1, 0.55),
            ("KeyA", 1.1, 0.45),
            ("KeyW", 1.2, 0.5),
            ("KeyD", 1.0, 0.45),
        ]
        while time.monotonic() < t_end:
            key, hold_s, charge_s = brawl[step % len(brawl)]
            remain = t_end - time.monotonic()
            if remain <= 0.2:
                break
            hold = min(hold_s, remain)
            page.keyboard.down(key)
            if charge_s > 0 and hold > charge_s + 0.15:
                time.sleep(0.2)
                page.keyboard.down("Space")
                time.sleep(charge_s)
                page.keyboard.up("Space")
                time.sleep(max(0.1, hold - charge_s - 0.2))
            else:
                time.sleep(hold)
            page.keyboard.up(key)
            if keyframe_path is not None and not captured_kf and step >= 2:
                keyframe_path.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(keyframe_path), full_page=False)
                captured_kf = True
                print(f"[play] Captured gameplay keyframe -> {keyframe_path.name}", flush=True)
            step += 1
    elif play_profile == "platformer":
        # Forward momentum + timed variable-height jumps + Shift air-dash
        hops = [
            ("KeyW", 1.5, 0.30, False),
            ("KeyW", 1.4, 0.32, True),
            ("KeyD", 0.7, 0.0, False),
            ("KeyW", 1.6, 0.30, False),
            ("KeyA", 0.7, 0.22, False),
            ("KeyW", 1.5, 0.32, True),
        ]
        while time.monotonic() < t_end:
            key, hold_s, jump_hold, air_dash = hops[step % len(hops)]
            remain = t_end - time.monotonic()
            if remain <= 0.2:
                break
            hold = min(hold_s, remain)
            page.keyboard.down(key)
            if jump_hold > 0 and hold > jump_hold + 0.25:
                time.sleep(0.25)
                page.keyboard.down("Space")
                time.sleep(jump_hold)
                page.keyboard.up("Space")
                if air_dash:
                    time.sleep(0.12)
                    page.keyboard.press("ShiftLeft")
                time.sleep(max(0.1, hold - jump_hold - 0.4))
            else:
                time.sleep(hold)
            page.keyboard.up(key)
            if keyframe_path is not None and not captured_kf and step >= 2:
                keyframe_path.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(keyframe_path), full_page=False)
                captured_kf = True
                print(f"[play] Captured gameplay keyframe -> {keyframe_path.name}", flush=True)
            step += 1
    else:
        actions = [
            ("KeyW", 1.8, True),
            ("KeyD", 1.2, False),
            ("KeyW", 1.6, True),
            ("KeyA", 1.3, False),
            ("KeyW", 1.8, True),
            ("KeyS", 1.1, False),
            ("KeyD", 1.4, True),
            ("KeyW", 1.6, False),
        ]
        while time.monotonic() < t_end:
            key, hold_s, do_jump = actions[step % len(actions)]
            remain = t_end - time.monotonic()
            if remain <= 0.2:
                break
            hold = min(hold_s, remain)
            page.keyboard.down(key)
            if do_jump and hold > 0.6:
                time.sleep(0.35)
                page.keyboard.press("Space")
                time.sleep(max(0.1, hold - 0.35))
            else:
                time.sleep(hold)
            page.keyboard.up(key)

            # Gentle camera drag or lateral mouse motion
            if step % 2 == 0 and time.monotonic() < t_end - 0.5:
                dx = 90 if (step % 4 == 0) else -90
                page.mouse.move(cx, cy)
                page.mouse.down(button="right")
                page.mouse.move(cx + dx, cy - 15, steps=10)
                page.mouse.up(button="right")
                time.sleep(0.25)

            if keyframe_path is not None and not captured_kf and step >= 2:
                keyframe_path.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(keyframe_path), full_page=False)
                captured_kf = True
                print(f"[play] Captured gameplay keyframe -> {keyframe_path.name}", flush=True)
            step += 1

    if keyframe_path is not None and not captured_kf:
        keyframe_path.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(keyframe_path), full_page=False)
        print(f"[play] Captured gameplay keyframe -> {keyframe_path.name}", flush=True)
    return True


def _wait_turn_and_approve(
    page: Any,
    tl: TimelineRecorder,
    *,
    turn_label: str,
    timeout_s: float = 900.0,
) -> bool:
    """Wait for an agent turn to finish; auto-approve PitchApprovalCard at 1x speed when shown."""
    deadline = time.monotonic() + timeout_s
    approved_once = False
    started_running = False
    tl.mark("wait", f"{turn_label}_agent")

    while time.monotonic() < deadline:
        # Check for PitchApprovalCard ("开始搭建" paired with "继续调整")
        adjust_btn = page.locator('button:has-text("继续调整")').first
        approve_btn = page.locator('button:has-text("开始搭建")').first
        try:
            if adjust_btn.is_visible(timeout=200) and approve_btn.is_visible(timeout=200):
                tl.mark("realtime", f"{turn_label}_pitch_review")
                approve_btn.scroll_into_view_if_needed()
                time.sleep(2.4)
                approve_btn.click()
                approved_once = True
                started_running = True
                print(f"[{turn_label}] Approved PitchApprovalCard", flush=True)
                time.sleep(0.8)
                tl.mark("wait", f"{turn_label}_build")
                continue
        except Exception:
            pass

        stop_btn = page.locator('button:has-text("停止")')
        send_btn = page.locator('button[aria-label="发送"]')
        try:
            stop_vis = stop_btn.count() > 0 and stop_btn.first.is_visible(timeout=150)
        except Exception:
            stop_vis = False
        try:
            send_vis = send_btn.count() > 0 and send_btn.first.is_visible(timeout=150)
        except Exception:
            send_vis = False

        if stop_vis:
            started_running = True
        elif send_vis and (started_running or time.monotonic() > deadline - timeout_s + 12.0):
            # Confirm it stays settled for 2.5s (avoid brief transition gap)
            time.sleep(2.5)
            try:
                still_running = stop_btn.count() > 0 and stop_btn.first.is_visible(timeout=150)
                card_waiting = page.locator('text=请在上方方案卡片').count() > 0
            except Exception:
                still_running = False
                card_waiting = False
            if not still_running and not card_waiting:
                print(f"[{turn_label}] Agent turn finished!", flush=True)
                return True

        time.sleep(1.0)

    print(f"[{turn_label}] WARNING: timed out after {timeout_s:.0f}s", file=sys.stderr, flush=True)
    return False


def _expand_trace_steps(
    page: Any,
    *,
    keywords: tuple[str, ...],
    max_clicks: int = 2,
    recollapse_group: bool = True,
) -> None:
    """Safely expand the latest ToolTraceGroup card, reveal 1-2 key steps, then optionally recollapse."""
    scope = page.locator("main").first
    group_trigger = None
    opened_group = False
    try:
        triggers = scope.locator('button[data-trace-group-trigger="true"]')
        t_cnt = triggers.count()
        if t_cnt > 0:
            group_trigger = triggers.nth(t_cnt - 1)
            state = group_trigger.get_attribute("data-state") or ""
            if state == "closed" and group_trigger.is_visible(timeout=800):
                group_trigger.scroll_into_view_if_needed(timeout=1500)
                group_trigger.click(timeout=1500)
                opened_group = True
                time.sleep(0.9)
    except Exception:
        group_trigger = None
        opened_group = False

    clicked = 0
    for kw in keywords:
        if clicked >= max_clicks:
            break
        try:
            matching = scope.locator(
                f'button[data-state="closed"]:not([data-trace-group-trigger="true"]):has-text("{kw}")'
            )
            cnt = matching.count()
            if cnt > 0:
                target = matching.nth(cnt - 1)
                if target.is_visible(timeout=600):
                    target.scroll_into_view_if_needed(timeout=1500)
                    target.click(timeout=1500)
                    clicked += 1
                    time.sleep(2.2)
        except Exception:
            pass
    if clicked == 0:
        try:
            closed_steps = scope.locator('button[data-state="closed"]:not([data-trace-group-trigger="true"])')
            cnt = closed_steps.count()
            if cnt > 0:
                target = closed_steps.nth(max(0, cnt - 1))
                if target.is_visible(timeout=600):
                    target.scroll_into_view_if_needed(timeout=1500)
                    target.click(timeout=1500)
                    time.sleep(2.0)
        except Exception:
            pass

    if recollapse_group and opened_group and group_trigger is not None:
        try:
            if (group_trigger.get_attribute("data-state") or "") == "open":
                group_trigger.scroll_into_view_if_needed(timeout=1500)
                group_trigger.click(timeout=1500)
                time.sleep(0.5)
        except Exception:
            pass


def _inspect_tool_trace_and_diff(page: Any, tl: TimelineRecorder, label_prefix: str) -> None:
    """Expand ToolTraceGroup steps (visual QA screenshot + code edit/3D gen) and show Git Diff + History at 1x."""
    tl.mark("realtime", f"{label_prefix}_trace_and_diff")
    _expand_trace_steps(
        page,
        keywords=("生成 3D 模型", "构建并验证", "编辑文件", "写入文件"),
        max_clicks=2,
    )

    # Switch to 工程文件 -> 差异 (Git Diff)
    try:
        files_tab = page.locator('header button:has-text("工程文件")').first
        if files_tab.is_visible(timeout=2000):
            files_tab.click()
            time.sleep(1.2)
            diff_btn = page.locator('button:has-text("差异")').first
            if diff_btn.is_visible(timeout=2000):
                diff_btn.click()
                time.sleep(2.4)
    except Exception:
        pass

    # Return to 3D 舞台 and open Git 版本历史 dropdown briefly
    try:
        stage_tab = page.locator('header button:has-text("3D 舞台")').first
        if stage_tab.is_visible(timeout=2000):
            stage_tab.click()
            time.sleep(1.2)
            hist_btn = page.locator('button[title*="Git 版本历史"]').first
            if hist_btn.is_visible(timeout=2000):
                hist_btn.click()
                time.sleep(2.0)
                page.keyboard.press("Escape")
                time.sleep(0.5)
    except Exception:
        pass


def record_experiment(cfg: dict[str, Any], frontend_url: str, backend_url: str) -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    exp_id = str(cfg["exp_id"])
    mode = str(cfg.get("mode") or "library")
    expected_model = str(cfg.get("expected_model") or "deepseek-chat")
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    KEYFRAMES_DIR.mkdir(parents=True, exist_ok=True)

    raw_webm = RAW_DIR / f"{exp_id}_raw.webm"
    timeline_path = RAW_DIR / f"{exp_id}_timeline.json"
    meta_path = RAW_DIR / f"{exp_id}_meta.json"
    keyframe_path = KEYFRAMES_DIR / f"{exp_id}_keyframe.png"
    out_mp4 = DEMOS_DIR / f"{exp_id}.mp4"

    # Snapshot existing project IDs before creating a new one
    with httpx.Client(timeout=15.0, trust_env=False) as client:
        before_projects = {p["id"] for p in (client.get(f"{backend_url}/api/projects").json() or []) if isinstance(p, dict)}

    exe = find_chromium()
    hw_launch_args = [
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--use-gl=angle",
        "--use-angle=gl-egl",
        "--enable-webgl",
        "--ignore-gpu-blocklist",
        "--window-size=1280,720",
    ]
    sw_launch_args = [
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--use-gl=angle",
        "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader",
        "--ignore-gpu-blocklist",
        "--window-size=1280,720",
    ]
    tmp_video_dir = RAW_DIR / f".tmp_{exp_id}_{int(time.time())}"
    tmp_video_dir.mkdir(parents=True, exist_ok=True)
    console_errors: list[str] = []
    webgl_renderer = ""

    with sync_playwright() as pw:
        def _launch(args: list[str]) -> Any:
            return (
                pw.chromium.launch(headless=False, executable_path=exe, args=args)
                if exe
                else pw.chromium.launch(headless=False, args=args)
            )

        # Prefer hardware-accelerated ANGLE GL-EGL (AMD/NVIDIA/Intel GPU); fall back to SwiftShader only if WebGL2 fails
        browser = None
        for label, cand_args in (("hw-angle-gl-egl", hw_launch_args), ("sw-swiftshader", sw_launch_args)):
            try:
                cand = _launch(cand_args)
                probe_page = cand.new_page()
                probe_page.set_content("<canvas id='c' width='64' height='64'></canvas>")
                info = probe_page.evaluate("""() => {
                    const c = document.getElementById('c');
                    const gl = c.getContext('webgl2') || c.getContext('webgl');
                    if (!gl) return {ok: false};
                    const ext = gl.getExtension('WEBGL_debug_renderer_info');
                    return {
                        ok: true,
                        renderer: ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
                    };
                }""")
                probe_page.close()
                if info and info.get("ok"):
                    webgl_renderer = str(info.get("renderer") or "")
                    print(f"[{exp_id}] WebGL backend ({label}): {webgl_renderer}", flush=True)
                    browser = cand
                    break
                cand.close()
            except Exception as exc:
                print(f"[{exp_id}] WebGL probe ({label}) failed: {exc}", flush=True)
        if browser is None:
            browser = _launch(sw_launch_args)
        context = browser.new_context(
            viewport={"width": 1280, "height": 720},
            device_scale_factor=1,
            record_video_dir=str(tmp_video_dir),
            record_video_size={"width": 1280, "height": 720},
        )
        t0 = time.monotonic()
        tl = TimelineRecorder(t0)
        page = context.new_page()
        page.on(
            "console",
            lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
        )

        tl.mark("realtime", "opening_load")
        page.goto(frontend_url, wait_until="networkidle")
        time.sleep(1.5)

        # Verify Light Mode if expected (default: light)
        expected_theme = str(cfg.get("expected_theme") or "light").lower()
        is_light = bool(page.evaluate("() => document.documentElement.classList.contains('light')"))
        print(f"[{exp_id}] Theme check (expect '{expected_theme}'): is_light={is_light}", flush=True)
        if expected_theme == "light" and not is_light:
            raise RuntimeError("Expected Studio UI to be in Light Mode (html.light), but got dark mode")

        # Verify bottom-left LLM model badge matches expected_model (clean name without routing prefix)
        sidebar_text = page.locator("aside").inner_text()
        print(f"[{exp_id}] Sidebar model badge check (expect '{expected_model}'): found={expected_model in sidebar_text}", flush=True)
        if expected_model not in sidebar_text:
            raise RuntimeError(
                f"Expected LLM model '{expected_model}' in bottom-left sidebar, got:\n{sidebar_text[:400]}"
            )

        # Opening Showcase
        if mode == "library":
            tl.mark("realtime", "opening_asset_library")
            # Dismiss any startup modal if present
            if page.locator('[role="dialog"]').count() > 0:
                page.keyboard.press("Escape")
                time.sleep(0.5)

            lib_tab = page.locator('header button:has-text("资产库")').first
            if lib_tab.is_visible(timeout=2000):
                lib_tab.click()
            else:
                page.locator('aside button:has-text("角色与资产库")').first.click()
            time.sleep(1.4)

            search_term = str(cfg.get("library_search") or "")
            if search_term:
                search_box = page.locator('input[placeholder="搜索素材、标签或动画…"]').first
                search_box.wait_for(state="visible", timeout=8000)
                _human_type(page, search_box, search_term)
                time.sleep(1.5)

            # Inspect 1-2 generated assets in the 3D viewer and orbit-drag them
            preview_count = int(cfg.get("preview_assets", 2))
            for idx in range(preview_count):
                cards = page.locator('button:has(img[src*="/api/assets/files/"])')
                if cards.count() <= idx:
                    break
                cards.nth(idx).click()
                time.sleep(2.6)
                # Drag-rotate on ModelViewer3D canvas
                canvas = page.locator("canvas").last
                try:
                    cbox = canvas.bounding_box()
                    if cbox and cbox["width"] > 80:
                        cx = cbox["x"] + cbox["width"] * 0.5
                        cy = cbox["y"] + cbox["height"] * 0.5
                        page.mouse.move(cx - 80, cy)
                        page.mouse.down()
                        page.mouse.move(cx + 110, cy - 20, steps=18)
                        page.mouse.up()
                        time.sleep(1.2)
                except Exception:
                    pass
                back_btn = page.locator('button:has-text("返回资产库")').first
                if back_btn.is_visible(timeout=3000):
                    back_btn.click()
                    time.sleep(0.9)
            if page.locator('[role="dialog"]').count() > 0:
                page.keyboard.press("Escape")
                time.sleep(0.5)
        else:
            # Task 2 opening: show Settings -> 环境检查 -> green Hunyuan3D 已连通 badge
            tl.mark("realtime", "opening_settings_hy3d")
            page.locator('aside button:has-text("设置")').first.click()
            time.sleep(1.0)
            page.locator('[role="tab"]:has-text("3D 生成服务")').first.click()
            time.sleep(2.0)
            page.locator('[role="tab"]:has-text("环境检查")').first.click()
            time.sleep(3.5)
            close_btn = page.locator('button[aria-label="关闭设置"]').first
            if close_btn.is_visible(timeout=2000):
                close_btn.click()
            else:
                page.keyboard.press("Escape")
            time.sleep(0.8)

        # Click New Project
        tl.mark("realtime", "new_project")
        page.locator('aside button:has-text("新建项目")').first.click()
        time.sleep(1.0)

        # Execute 3-Turn conversation
        turns: list[dict[str, Any]] = list(cfg.get("turns") or [])
        for t_idx, turn in enumerate(turns, 1):
            t_label = f"turn{t_idx}"
            tl.mark("realtime", f"{t_label}_compose")

            # Optional image attachment (for Task 2 Path A native Image-to-3D)
            attach_img = turn.get("attach_image")
            if attach_img:
                img_path = Path(attach_img)
                if not img_path.is_absolute():
                    img_path = (ROOT / img_path).resolve()
                if not img_path.is_file():
                    raise RuntimeError(f"Reference image not found: {img_path}")
                ext = img_path.suffix.lower()
                mime_map = {
                    ".png": "image/png",
                    ".jpg": "image/jpeg",
                    ".jpeg": "image/jpeg",
                    ".webp": "image/webp",
                    ".gif": "image/gif",
                }
                mime_type = mime_map.get(ext, "image/png")
                payload = {
                    "name": img_path.name,
                    "mimeType": mime_type,
                    "buffer": img_path.read_bytes(),
                }
                ref_btn = page.locator('button:has-text("参考图")').first
                ref_btn.wait_for(state="visible", timeout=10000)
                with page.expect_file_chooser(timeout=8000) as fc_info:
                    ref_btn.click()
                fc_info.value.set_files(payload)
                # Confirm thumbnail preview chip actually appeared in Composer before sending
                rm_chip = page.locator('button[aria-label="移除参考图"]').first
                rm_chip.wait_for(state="visible", timeout=8000)
                print(
                    f"[{exp_id}] [{t_label}] Attached reference image (chip verified): {img_path.name}",
                    flush=True,
                )
                time.sleep(1.5)

            if t_idx == 1:
                textarea = page.locator('textarea[placeholder="描述你想搭建的 3D 场景、角色或玩法…"]').first
            else:
                textarea = page.locator('textarea[placeholder*="继续描述你想调整的内容"]').first
            textarea.wait_for(state="visible", timeout=15000)
            _human_type(page, textarea, str(turn["prompt"]))

            send_btn = page.locator('button[aria-label="发送"]').first
            send_btn.click()
            print(f"[{exp_id}] [{t_label}] Submitted prompt", flush=True)
            time.sleep(0.8)

            _wait_turn_and_approve(
                page,
                tl,
                turn_label=t_label,
                timeout_s=float(turn.get("timeout_s") or 720.0),
            )

            # Ensure 3D stage tab is visible
            tl.mark("realtime", f"{t_label}_stage_ready")
            try:
                stage_tab = page.locator('header button:has-text("3D 舞台")').first
                if stage_tab.is_visible(timeout=2000):
                    stage_tab.click()
            except Exception:
                pass
            time.sleep(1.5)

            # For Task 2 Turn 2, briefly show newly generated asset in "我的资产" (Asset Library)
            if turn.get("show_vault_asset"):
                tl.mark("realtime", f"{t_label}_show_vault_asset")
                try:
                    page.locator('header button:has-text("资产库")').first.click(timeout=5000)
                    time.sleep(1.0)
                    my_chip = page.locator('button:has-text("我的资产")').first
                    if my_chip.is_visible(timeout=3000):
                        my_chip.click(timeout=3000)
                        time.sleep(1.8)
                        cards = page.locator("div.grid button:has(div.aspect-square)")
                        if cards.count() > 0:
                            cards.first.click(timeout=5000)
                            time.sleep(2.4)
                            canvas = page.locator("canvas").last
                            try:
                                cbox = canvas.bounding_box(timeout=4000)
                            except Exception:
                                cbox = None
                            if cbox and cbox["width"] > 80:
                                cx = cbox["x"] + cbox["width"] * 0.5
                                cy = cbox["y"] + cbox["height"] * 0.5
                                page.mouse.move(cx - 70, cy)
                                page.mouse.down()
                                page.mouse.move(cx + 90, cy - 15, steps=15)
                                page.mouse.up()
                                time.sleep(1.0)
                            back_btn = page.locator('button:has-text("返回资产库")').first
                            if back_btn.is_visible(timeout=2000):
                                back_btn.click(timeout=3000)
                                time.sleep(0.5)
                except Exception as exc:
                    print(f"[{exp_id}] vault showcase warn: {exc}", flush=True)
                finally:
                    # Guarantee no stray dialog/overlay blocks subsequent turns and always return to 3D 舞台
                    for _ in range(2):
                        try:
                            if page.locator('[role="dialog"]').count() > 0:
                                page.keyboard.press("Escape")
                                time.sleep(0.4)
                        except Exception:
                            break
                    try:
                        stage_tab = page.locator('header button:has-text("3D 舞台")').first
                        if stage_tab.is_visible(timeout=3000):
                            stage_tab.click(timeout=3000)
                            time.sleep(1.2)
                    except Exception:
                        pass

            # Optionally expand 1-2 trace steps on intermediate turns (e.g., visual QA screenshot or live 3D gen)
            if turn.get("show_trace") and not turn.get("show_diff"):
                tl.mark("realtime", f"{t_label}_expand_trace")
                _expand_trace_steps(
                    page,
                    keywords=("生成 3D 模型", "构建并验证", "编辑文件"),
                    max_clicks=int(turn.get("trace_clicks", 2)),
                )

            # On final turn, briefly show ToolTrace + Git Diff + Version History BEFORE final gameplay
            if turn.get("show_diff"):
                _inspect_tool_trace_and_diff(page, tl, t_label)

            play_s = float(turn.get("gameplay_seconds") or 0.0)
            if play_s > 0:
                tl.mark("realtime", f"{t_label}_gameplay")
                kf = keyframe_path if t_idx == len(turns) else None
                _play_godot_stage(
                    page,
                    play_s,
                    keyframe_path=kf,
                    play_profile=str(turn.get("play_profile") or cfg.get("play_profile") or "default"),
                )

        tl.mark("realtime", "ending_hold")
        time.sleep(1.2)
        segments = tl.finish()

        video_obj = page.video
        context.close()
        browser.close()
        saved_tmp = Path(video_obj.path()) if video_obj else None

    if saved_tmp is None or not saved_tmp.is_file():
        raise RuntimeError("Playwright failed to produce raw video file")
    shutil.move(str(saved_tmp), str(raw_webm))
    shutil.rmtree(tmp_video_dir, ignore_errors=True)

    timeline_payload = {
        "exp_id": exp_id,
        "mode": mode,
        "raw_video": str(raw_webm),
        "segments": segments,
    }
    timeline_path.write_text(json.dumps(timeline_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Fetch newly created project metadata from backend
    project_meta: dict[str, Any] = {}
    with httpx.Client(timeout=15.0, trust_env=False) as client:
        all_projects = client.get(f"{backend_url}/api/projects").json() or []
        new_ones = [p for p in all_projects if isinstance(p, dict) and p.get("id") not in before_projects]
        if new_ones:
            pid = new_ones[0]["id"]
            project_meta = client.get(f"{backend_url}/api/projects/{pid}").json()
            try:
                files_list = client.get(f"{backend_url}/api/projects/{pid}/files").json()
                project_meta["_files"] = files_list
            except Exception:
                pass
            try:
                versions = client.get(f"{backend_url}/api/projects/{pid}/versions").json()
                project_meta["_versions"] = versions
            except Exception:
                pass
        vault_assets = client.get(f"{backend_url}/api/assets", params={"source": "vault"}).json() or []

    record_meta = {
        "exp_id": exp_id,
        "mode": mode,
        "webgl_renderer": webgl_renderer,
        "raw_video": str(raw_webm),
        "timeline": str(timeline_path),
        "keyframe": str(keyframe_path) if keyframe_path.is_file() else "",
        "edited_mp4": str(out_mp4),
        "console_errors": console_errors,
        "project_id": project_meta.get("id"),
        "project_title": project_meta.get("title"),
        "last_build": project_meta.get("last_build"),
        "cost": project_meta.get("cost"),
        "versions_count": len(project_meta.get("_versions") or []),
        "project_models": [
            f.get("path") if isinstance(f, dict) else str(f)
            for f in (project_meta.get("_files") or [])
            if str(f.get("path") if isinstance(f, dict) else f).endswith(".glb")
        ],
        "vault_assets": [
            {"id": a.get("id"), "name": a.get("name"), "source": a.get("source")}
            for a in vault_assets
            if isinstance(a, dict)
        ],
    }
    meta_path.write_text(json.dumps(record_meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[{exp_id}] Raw video saved -> {raw_webm} | project_id={record_meta['project_id']}", flush=True)
    return record_meta


def main() -> int:
    parser = argparse.ArgumentParser(description="Record & smart-edit Meshloom 3-Turn Studio demos.")
    parser.add_argument("--config", type=Path, help="Experiment JSON config file")
    parser.add_argument("--frontend-url", default="http://127.0.0.1:5173")
    parser.add_argument("--backend-url", default="http://127.0.0.1:8741")
    parser.add_argument("--no-edit", action="store_true", help="Skip ffmpeg editing after recording")
    parser.add_argument("--edit-only", action="store_true", help="Only run ffmpeg edit from existing raw + timeline")
    parser.add_argument("--exp-id", default="", help="With --edit-only, target exp_id")
    args = parser.parse_args()

    if args.edit_only:
        exp_id = args.exp_id
        if not exp_id and args.config:
            exp_id = json.loads(args.config.read_text(encoding="utf-8"))["exp_id"]
        if not exp_id:
            raise SystemExit("Provide --exp-id or --config with --edit-only")
        raw_webm = RAW_DIR / f"{exp_id}_raw.webm"
        timeline_path = RAW_DIR / f"{exp_id}_timeline.json"
        out_mp4 = DEMOS_DIR / f"{exp_id}.mp4"
        res = edit_video(raw_webm, timeline_path, out_mp4)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if not args.config or not args.config.is_file():
        raise SystemExit("Provide --config <experiment.json>")

    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    meta = record_experiment(cfg, args.frontend_url.rstrip("/"), args.backend_url.rstrip("/"))
    if not args.no_edit:
        edit_res = edit_video(
            Path(meta["raw_video"]),
            Path(meta["timeline"]),
            Path(meta["edited_mp4"]),
        )
        meta["video_stats"] = edit_res
        meta_path = RAW_DIR / f"{cfg['exp_id']}_meta.json"
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
