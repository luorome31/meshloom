"""Durable project state. One worker per project across CLI and HTTP processes."""

import base64
import difflib
import fcntl
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageOps

from . import build, game, services


def uid():
    return uuid.uuid4().hex


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def write(path, data):
    tmp = path.with_name("." + uid())
    tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False))
    os.replace(tmp, path)


def read(path):
    if not path.is_file():
        raise ValueError("项目或快照不存在")
    return json.loads(path.read_text())


def ingest(data, folder):
    try:
        if isinstance(data, str):
            if len(data) > 22000000:
                raise ValueError
            data = base64.b64decode(data.split(",")[-1], validate=True)
        with Image.open(io.BytesIO(data)) as img:
            if img.width * img.height > 24000000:
                raise ValueError
            img = ImageOps.exif_transpose(img).convert("RGBA")
            img.thumbnail((1536, 1536))
            img.info.clear()
            stream = io.BytesIO()
            img.save(stream, "PNG")
    except Exception:
        raise ValueError("请选择可读取的参考图，最多 16 MB、2400 万像素") from None
    raw = stream.getvalue()
    name = hashlib.sha256(raw).hexdigest() + ".png"
    (folder / name).write_bytes(raw)
    return name


def digest(f):
    h = hashlib.sha256()
    with f.open("rb") as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def manifest(path):
    return {str(rel): digest(path / rel) for rel in build.source_files(path)}


def copy_source(src, dest):
    dest.mkdir(parents=True, exist_ok=True)
    for rel in build.source_files(src):
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / rel, dest / rel)


def changed(a, b):
    return {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)}


def apply_changes(src, dest, keys):
    for k in sorted(keys):
        target = dest / k
        if not (src / k).exists():
            target.unlink(missing_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name("." + uid())
        shutil.copyfile(src / k, tmp)
        os.replace(tmp, target)


def diff(a, b, k):
    def lines(path):
        if not path.exists():
            return []
        if path.stat().st_size > 200000:
            raise UnicodeError()
        return path.read_text().splitlines()

    try:
        return "\n".join(
            difflib.unified_diff(lines(a / k), lines(b / k), "手改", "生成", lineterm="")
        )[:8000]
    except UnicodeError:
        return "二进制资源或大文件已变化"


def validate(plan):
    if not isinstance(plan, dict):
        raise ValueError("方案格式错误")
    p = dict(plan)
    for k in "title subject features color actions world controls goal rules success failure restart reductions".split():
        p[k] = str(p.get(k, ""))[:2500]
    if not re.fullmatch("#[0-9a-fA-F]{6}", p["color"]):
        p["color"] = "#64b8e8"
    for k, opts in [
        ("role", "player vehicle item enemy"),
        ("camera", "follow top"),
        ("mechanic", "collect unlock race avoid"),
    ]:
        if p.get(k) not in opts.split():
            raise ValueError("无效方案选项 " + k)
    for k, low, high, convert in [
        ("speed", 1, 25, float),
        ("count", 1, 12, int),
        ("duration", 5, 600, int),
    ]:
        v = convert(p.get(k, 0))
        if not low <= v <= high:
            raise ValueError(f"{k} 范围为 {low}–{high}")
        p[k] = v
    angle = float(p.get("yaw_degrees", 0))
    if not -360 <= angle <= 360:
        raise ValueError("模型朝向请填写 -360 到 360 度")
    p["yaw_degrees"] = angle
    if p["role"] == "vehicle":
        p["controls"] = "空格开局，W 加速，S 制动或倒车，A/D 转向，行驶中空格刹车，R 重开"
    p["core_action"] = bool(p.get("core_action"))
    if not isinstance(p.get("checks"), list):
        p["checks"] = []
    return p


def edit_plan(plan, text, image):
    p = dict(plan)
    orientation = re.search(
        r"(?:朝向|偏航|yaw)\s*(?:改为|调到|设为|旋转|=)?\s*(-?\d+(?:\.\d+)?)", text, re.I
    )
    if orientation:
        p["yaw_degrees"] = float(orientation[1])
    if image:
        return validate(p), "subject"
    if orientation:
        return validate(p), "orientation"
    if re.search("动作|动画|animation", text, re.I) and re.search("只|重做|only|redo", text, re.I):
        p["actions"] = text
        return p, "action"
    speed = re.search(r"(?:移速|速度|speed|加速|减速).*?(\d+(?:\.\d+)?)\s*([%％]?)", text, re.I)
    if speed:
        n = float(speed[1])
        sign = -1 if re.search("减|慢|降|slow|decrease", text, re.I) else 1
        p["speed"] = round(p["speed"] * (1 + sign * n / 100) if speed[2] else n, 4)
        if not re.search("时间|时长|数量|镜头|目标|关卡|同时|并且", text):
            return validate(p), "speed"
    for k, pattern in [
        ("duration", r"(\d+)\s*(?:秒|seconds)"),
        ("count", r"(\d+)\s*(?:个|枚|颗|coins)"),
    ]:
        m = re.search(pattern, text, re.I)
        if m:
            p[k] = int(m[1])
    if re.search("俯视|鸟瞰|top.down", text, re.I):
        p["camera"] = "top"
    if re.search("跟随|追踪|follow", text, re.I):
        p["camera"] = "follow"
    for regex, mechanic, role in [
        ("开锁|解锁|unlock", "unlock", "item"),
        ("躲避|avoid", "avoid", "enemy"),
        ("竞速|赛跑|race", "race", "vehicle"),
        ("收集|collect", "collect", "player"),
    ]:
        if re.search(regex, text, re.I):
            p.update(mechanic=mechanic, role=role)
    if p["mechanic"] != plan["mechanic"]:
        p["goal"] = {
            "collect": "收集所有发光目标",
            "unlock": "拾取全部钥匙后靠近大门",
            "race": "按顺序通过检查点并到达终点",
            "avoid": "避开巡逻者并抵达出口",
        }[p["mechanic"]]
        p["rules"] = text
        p["success"] = p["goal"]
        p["failure"] = "时间或生命耗尽"
    else:
        for field in ("goal", "rules", "world", "success", "failure"):
            p[field] = re.sub(
                rf"{plan['count']} (?=[个枚颗把辆])",
                f"{p['count']} ",
                p[field].replace(f"{plan['duration']} 秒", f"{p['duration']} 秒"),
            )
        if not any(p[k] != plan[k] for k in ("duration", "count", "speed", "camera")):
            p["rules"] += "\n" + text
    return validate(p), "rules"


@contextmanager
def lock(folder):
    with (folder / "worker.lock").open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("项目正在运行，请等待或停止") from None
        yield


class Engine:
    def __init__(self, root, preview="http://127.0.0.1:8742"):
        self.root = Path(root).resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.preview = preview

    def folder(self, pid):
        if not re.fullmatch("[a-f0-9]{32}", pid):
            raise ValueError("无效项目")
        path = self.root / "projects" / pid
        if not path.is_dir():
            raise ValueError("找不到项目")
        return path

    def save(self, p, event=""):
        if event:
            p["stage"] = event
            p["events"] = (p["events"] + [event])[-100:]
        p["updated"] = now()
        write(self.folder(p["id"]) / "project.json", p)

    def create(self, image, prompt, limits=None):
        if not prompt.strip():
            raise ValueError("请写下玩法")
        pid = uid()
        folder = self.root / "projects" / pid
        for d in ["cache", "versions", "work", "runs"]:
            (folder / d).mkdir(parents=True)
        ref = ingest(image, folder / "cache")
        services.init_budget(self.root, pid, limits or {})
        # Omitted values inherit defaults. Explicitly cleared UI fields block spending.
        if limits:
            services.set_limits(self.root, pid, limits)
        p = dict(
            id=pid,
            title=prompt[:24],
            prompt=prompt,
            mode=services.settings(self.root)["mode"],
            status="new",
            error="",
            current=None,
            plan=None,
            versions=[],
            conflicts=[],
            workdir=str(folder / "work"),
            messages=[],
            assets=[],
            confirmed=False,
            events=[],
            ref=ref,
            job=None,
        )
        self.save(p, "已保存参考图")
        return self.get(pid)

    def get(self, pid):
        folder = self.folder(pid)
        p = read(folder / "project.json")
        if p["status"] == "running":
            try:
                with lock(folder):
                    p = read(folder / "project.json")
                    if p["status"] == "running":
                        p.update(status="paused", error="执行器中断，可继续原任务")
                        self.save(p, "等待恢复")
            except ValueError:
                pass
        p.update(
            budget=services.budget(self.root, pid),
            ledger=services.ledger(self.root, pid),
            quote=services.quote(self.root),
        )
        for v in p["versions"]:
            v["preview"] = f"{self.preview}/{pid}/{v['n']}/index.html" if v["web"] else ""
        p.pop("job", None)
        return p

    def projects(self):
        return sorted(
            [self.get(f.parent.name) for f in (self.root / "projects").glob("*/project.json")],
            key=lambda p: p["updated"],
            reverse=True,
        )

    def action(self, pid, action, data=None, background=False):
        data = data or {}
        folder = self.folder(pid)
        if action == "restore_snapshot":
            snap = data["run"]
            if not re.fullmatch("[0-9a-f]{32}", snap):
                raise ValueError("无效快照")
            with lock(folder):
                path = folder / "runs" / snap / "before"
                if not path.is_dir():
                    raise ValueError("改前快照不存在")
                work = folder / "work"
                copy_source(work, folder / "runs" / uid() / "before")
                apply_changes(path, work, changed(manifest(path), manifest(work)))
                p = read(folder / "project.json")
                self.save(p, "已恢复改前工作目录，重新导出可保存为新版本")
            return self.get(pid)
        if action == "stop":
            (folder / "stop").touch()
            return self.get(pid)
        if action in ("limits", "reconcile", "settle", "open"):
            if action == "limits":
                services.set_limits(self.root, pid, data)
            if action == "reconcile":
                services.reconcile(self.root, pid)
            if action == "settle":
                services.settle_manual(self.root, pid, data["op"], float(data["amount"]))
            if action == "open":
                subprocess.Popen(["xdg-open", str(folder / "work")], stderr=subprocess.DEVNULL)
            return self.get(pid)
        worker = (folder / "worker.lock").open("a")
        try:
            fcntl.flock(worker, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            worker.close()
            raise ValueError("项目正在运行，请先停止") from None
        try:
            p = read(folder / "project.json")
            run = self.prepare(p, action, data)
            if run:
                (folder / "stop").unlink(missing_ok=True)
                p.update(status="running", error="", conflicts=[])
                self.save(p, "准备执行")
                if background:
                    thread = threading.Thread(target=self.execute, args=(p, worker), daemon=True)
                    thread.start()
                    worker = None
                else:
                    self.execute(p, worker)
        finally:
            if worker:
                worker.close()
        return self.get(pid)

    def prepare(self, p, action, d):
        folder = self.folder(p["id"])
        if action == "accept":
            v = self.version(p, int(d["version"]))
            if not v["started"]:
                raise ValueError("该版本未通过启动检查")
            v["accepted"] = bool(d["passed"])
            self.save(p, "已记录人工试玩结果")
            return False
        if action == "cancel" or (action == "resolve" and d["choice"] == "cancel"):
            p.update(status="cancelled", conflicts=[], job=None, error="")
            self.save(p, "已取消，保留历史费用")
            return False
        if action == "resolve":
            if p["status"] != "conflict" or d["choice"] not in ("mine", "ai"):
                raise ValueError("没有可处理的冲突")
            p["job"]["choice"] = d["choice"]
            return True
        if action == "resume":
            if not p.get("job") or p["status"] == "conflict":
                raise ValueError("请先处理冲突或开始新任务")
            return True
        if action == "rollback":
            v = self.version(p, int(d["version"]))
            snap = folder / "runs" / uid() / "before"
            copy_source(folder / "work", snap)
            src = folder / "versions" / str(v["n"]) / "source"
            apply_changes(src, folder / "work", changed(manifest(src), manifest(snap)))
            self.select(p, v)
            p.update(job=None, conflicts=[], error="")
            self.save(p, f"已恢复 v{v['n']} · 改前副本 {snap.parent.name}")
            return False
        if p["status"] == "conflict":
            raise ValueError("请先解决文件冲突")
        job = dict(
            id=uid(),
            kind=action,
            ref=p["ref"],
            instruction=p["prompt"],
            scope="initial",
            plan=p["plan"],
        )
        if action in ("plan", "save", "confirm"):
            if p["confirmed"]:
                raise ValueError("已确认，请通过对话修改")
            if action == "plan":
                p["prompt"] = d.get("prompt") or p["prompt"]
                job["instruction"] = p["prompt"]
            else:
                if not p["plan"]:
                    raise ValueError("请先生成方案")
                p["plan"] = job["plan"] = validate(d.get("plan") or p["plan"])
                p["title"] = p["plan"]["title"]
                if action == "save":
                    p["status"] = "planned"
                    self.save(p, "方案已更新")
                    return False
                if d.get("model") is not None:
                    glb = d["model"]
                    if (
                        not isinstance(glb, bytes)
                        or glb[:4] != b"glTF"
                        or int.from_bytes(glb[8:12], "little") != len(glb)
                    ):
                        raise ValueError("本地素材必须是完整 GLB")
                    if p["mode"] != "offline":
                        raise ValueError("仅离线项目支持导入本地模型")
                    job["model"] = "local-" + hashlib.sha256(glb).hexdigest() + ".glb"
                    (folder / "cache" / job["model"]).write_bytes(glb)
                p["confirmed"] = True
                job["snapshot"] = dict(
                    budget=services.budget(self.root, p["id"]),
                    quote=services.quote(self.root),
                )
        elif action in ("edit", "export"):
            if not p["confirmed"]:
                raise ValueError("请先确认方案")
            if action == "export" and not p["current"]:
                raise ValueError("尚无源工程，需先继续制作")
            if action == "edit":
                text = d["instruction"].strip()
                if not text:
                    raise ValueError("修改指令不能为空")
                p["messages"].append(dict(role="user", text=text))
                if not d.get("image") and re.search(
                    r"[?？]$|^(如何|怎么|为什么|what |how |当前.*多少)", text, re.I
                ):
                    plan = p["plan"]
                    p["messages"].append(
                        dict(
                            role="assistant",
                            text=f"当前移速 {plan['speed']} m/s，时限 {plan['duration']} 秒。{plan['controls']}。目标为{plan['goal']}。{plan['rules']}",
                        )
                    )
                    self.save(p, "已回答，工程未改变")
                    return False
                job["plan"], job["scope"] = edit_plan(p["plan"], text, d.get("image"))
                job["instruction"] = text
                if d.get("image"):
                    job["ref"] = ingest(d["image"], folder / "cache")
            else:
                job.update(scope="rebuild", instruction="导出当前工程")
            if p["current"] is None:
                job["scope"] = "initial"
        else:
            raise ValueError("未知操作")
        job["n"] = len(p["versions"]) + 1
        p["job"] = job
        return True

    @staticmethod
    def version(p, n):
        if n < 1 or n > len(p["versions"]):
            raise ValueError("找不到版本")
        return p["versions"][n - 1]

    @staticmethod
    def select(p, v):
        p.update(
            current=v["n"],
            plan=v["plan"],
            ref=v["ref"],
            assets=v["assets"],
            status="draft" if v["draft"] else "ready",
            title=v["plan"]["title"],
        )

    def execute(self, p, worker):
        pid = p["id"]
        folder = self.folder(pid)
        job = p["job"]

        def report(stage):
            if (folder / "stop").exists():
                raise InterruptedError()
            self.save(p, stage)

        try:
            cfg = services.settings(self.root)
            if job["kind"] == "confirm" and cfg["mode"] != p["mode"]:
                raise ValueError("确认时的模式与方案不同，请恢复原模式后继续")
            if cfg["mode"] != p["mode"]:
                if (
                    p["confirmed"]
                    and p["current"]
                    and job["scope"] not in ("subject", "speed", "rebuild", "action", "orientation")
                ):
                    raise ValueError("服务模式已切换。请恢复原模式，或先换图重新生成主体")
                if job["scope"] in ("initial", "subject"):
                    p["mode"] = cfg["mode"]
            if cfg["mode"] == "live" and job["scope"] not in (
                "orientation",
                "speed",
                "rebuild",
                "action",
            ):
                missing = [v for v in build.check().values() if "缺少" in v]
                if missing:
                    raise ValueError("；".join(missing))
            image = folder / "cache" / job["ref"]
            if job["kind"] == "plan":
                report("看图与玩法规划")
                plan = validate(services.plan(self.root, pid, job["id"], image, p["prompt"]))
                p.update(plan=plan, title=plan["title"], status="planned", job=None)
                self.save(p, "方案待确认")
            else:
                self.produce(p, folder, job, image, report)
        except InterruptedError:
            p["status"] = "paused"
            self.save(p, "已停止派发，可继续本轮")
        except Exception as e:
            msg = re.sub(r"(?:sk-|msy_|Bearer )\S+|https?://\S+", "[已隐藏]", str(e))
            p.update(status="blocked", error=msg[:1800] or type(e).__name__)
            self.save(p, p["stage"] + " · 已暂停")
        finally:
            worker.close()

    def produce(self, p, folder, job, image, report):
        pid = p["id"]
        op = job["id"]
        run = folder / "runs" / op
        before = run / "before"
        work = folder / "work"
        scope, plan, n = job["scope"], job["plan"], job["n"]
        if not before.exists():
            report("保存改前快照")
            copy_source(work, run / "snapshot")
            (run / "snapshot").rename(before)
            write(run / "request.json", job)
        parent = self.version(p, p["current"]) if p["current"] else None
        base = manifest(folder / "versions" / str(parent["n"]) / "source") if parent else {}
        previous = manifest(before)
        model = folder / "cache" / (op + ".glb")
        if scope in ("initial", "subject"):
            if (
                services.settings(self.root)["mode"] == "live"
                and scope == "initial"
                and "model" not in job
            ):
                cfg = services.settings(self.root)
                costs = services.quote(self.root)
                budgets = services.budget(self.root, pid)
                if not (
                    cfg["has_openai_key"]
                    and cfg["allow_code"]
                    and cfg["has_meshy_key"]
                    and cfg["allow_meshy"]
                ):
                    raise ValueError("请先配置并授权 OpenAI 编程和 Meshy 生成")
                if not any(row["op"].startswith(op) for row in services.ledger(self.root, pid)):
                    for service, kind in [("openai", "code"), ("meshy", "meshy")]:
                        available = budgets[service]["available"]
                        if available is None:
                            raise ValueError(service + " 未设置项目限额")
                        if available < costs[kind]:
                            raise ValueError(
                                f"{service} 预算还差 {costs[kind] - available:.8g} {budgets[service]['unit']}，请提额或停止本轮"
                            )
            if "mode" not in job:
                job["mode"] = services.settings(self.root)["mode"]
            if job["mode"] != services.settings(self.root)["mode"]:
                raise ValueError("请恢复本轮服务模式再继续")
            if "model" not in job:
                report("准备主体模型")
                while True:
                    try:
                        ok = services.mesh(self.root, pid, op + "-mesh", image, model)
                        break
                    except services.Pending as e:
                        report(str(e)[:200])
                        time.sleep(4)
                        report("查询原模型任务")
                job["model"] = model.name if ok else None
                self.save(p, "主体资产已保存")
        else:
            job["model"] = parent["model"]
        model = folder / "cache" / job["model"] if job["model"] else None
        origin = (
            ("本地 GLB" if model.name.startswith("local-") else "Meshy 生成模型")
            if model
            else "参考图代理"
        )
        assets = [
            dict(
                name=plan["subject"],
                status=("已生成" if scope in ("initial", "subject") else "已复用")
                if model
                else "参考图占位",
                detail=f"{job['ref'][:10]} · {origin}"
                + (" · res://assets/subject_model.bin" if model else ""),
                sha256=digest(model) if model else digest(image),
            ),
            dict(
                name="地图与目标物",
                status="程序生成" if scope == "initial" else "复用关卡",
                detail=plan["world"],
            ),
            dict(
                name="动作",
                status="程序动画" if not plan["core_action"] else "需核对核心动作",
                detail=plan["actions"] + " · 无独立骨骼，使用整体运动，可通过对话重做动作",
            ),
        ]
        p["assets"] = assets
        body = ""
        invalid = ""
        if scope in ("initial", "rules"):
            if services.settings(self.root)["mode"] != p["mode"]:
                raise ValueError("服务模式已改变，请检查后恢复原模式")
            report("生成玩法规则")
            ctx = "Only if needed, write a tick(delta) function body. Use if, var, assignment, game.score, game.time_left, game.speed, game.player.position, game.subject.position, game.finish(true/false), distance_to, Vector3 and math. No strings, loops or API calls. Existing mechanic is built in. Use pass if sufficient."
            body = services.code(self.root, pid, op + "-code", plan, job["instruction"], ctx)
            try:
                build.validate_body(body)
            except ValueError as e:
                invalid = str(e)
                body = ""
        report("搭建 Godot 工程")
        candidate = run / "candidate"
        shutil.rmtree(candidate, ignore_errors=True)
        copy_source(before, candidate)
        if scope != "initial" and not all(
            (before / k).is_file() for k in ("project.godot", "main.gd")
        ):
            raise ValueError("工程入口缺失，请恢复 project.godot 和 main.gd 后继续")
        game.generate(candidate, plan, n, image, model, body, scope)
        if (
            scope == "rules"
            and (not body or body.strip() == "pass")
            and (before / "rules.gd").is_file()
        ):
            shutil.copyfile(before / "rules.gd", candidate / "rules.gd")
        (candidate / "DELIVERY.md").write_text(f"""v{n} · Godot 4.4.1
源工程用 Godot 项目管理器导入 project.godot，按 F5。
Web 包请完整解压，保持文件名，执行 python3 -m http.server 8080 后访问 http://localhost:8080/ 。支持 WebGL 2 和 WebAssembly 的桌面浏览器。
{plan["controls"]} · {plan["restart"]}
素材来自用户参考图、{origin}和程序生成内容。发布前请确认素材授权。
""")
        wanted = manifest(candidate)
        touched = changed(previous, wanted)
        live = manifest(work)
        overlaps = (changed(base, previous) | changed(previous, live)) & touched
        overlaps = {k for k in overlaps if live.get(k) != wanted.get(k)}
        if overlaps and (not job.get("choice") or job.get("reviewed") != live):
            return self.conflict(p, job, live, overlaps, work, candidate)
        if job.get("choice") == "mine":
            touched -= overlaps
        apply_changes(work, candidate, changed(live, wanted) - touched)
        stage = run / "result"
        shutil.rmtree(stage, ignore_errors=True)
        src = stage / "source"
        copy_source(candidate, src)
        report("打包源工程")
        build.archive(src, stage / "source.zip")
        result = build.run(src, stage, report)
        if (
            not result["imported"]
            and body
            and "rules.gd" in result["log"]
            and "rules.gd" in touched
            and job.get("choice") != "mine"
        ):
            # A single free, local repair. Never overwrite a creator's rules with a blank file.
            invalid = "自定义规则导入失败，已退回基础规则（修复 1/1）"
            first_log = result["log"]
            if (before / "rules.gd").is_file():
                shutil.copyfile(before / "rules.gd", src / "rules.gd")
            else:
                (src / "rules.gd").write_text(game._render_rules(""))
            report(invalid)
            build.archive(src, stage / "source.zip")
            result = build.run(src, stage, report)
            result["log"] += "\n首次导入：" + first_log
        if (src / "config.json").is_file():
            actual = read(src / "config.json")
            for key in ("speed", "duration", "count", "mechanic", "role", "camera"):
                if key in actual:
                    plan[key] = actual[key]
        report("核对工程变更")
        latest = manifest(work)
        if live != latest:
            if changed(live, latest) & touched:
                return self.conflict(
                    p, job, latest, changed(live, latest) & touched, work, candidate
                )
            raise ValueError("构建期间发现新的手改。继续即可合入后重新检查")
        reasons = [result["reason"], invalid]
        if (
            not model
            or not (src / "assets/subject_model.bin").exists()
            or not read(src / "subject.json").get("use_model")
        ):
            reasons.append("参考图代理，尚无真实主体模型")
        if plan.get("core_action"):
            reasons.append("未验证独立核心动作，仅实现程序运动")
        if (
            scope == "rules"
            and (not body or body.strip() == "pass")
            and not changed(
                {k: str(plan[k]) for k in ("duration", "mechanic", "camera", "count", "speed")},
                {
                    k: str(parent["plan"][k])
                    for k in ("duration", "mechanic", "camera", "count", "speed")
                },
            )
        ):
            reasons.append("新规则未实现，需要进一步修改")
        reason = " · ".join(filter(None, reasons))
        result.update(reason=reason, draft=bool(reason or not result["started"]))
        ops = [r["op"] for r in services.ledger(self.root, pid) if r["op"].startswith(op)]
        summary = {
            "speed": f"移速调整至 {plan['speed']} m/s，复用模型和关卡",
            "initial": "创建主体、玩法和关卡",
            "subject": "仅替换主体，保留地图",
            "orientation": f"模型朝向设为 {plan['yaw_degrees']}°，复用模型和地图",
            "action": "更新程序动作，保留模型和地图",
            "rules": "更新玩法与规则",
            "rebuild": "从当前工作目录重新导出",
        }[scope]
        v = dict(
            n=n,
            parent=p["current"],
            instruction=job["instruction"],
            summary=summary,
            assets=assets,
            ops=ops,
            plan=plan,
            accepted=None,
            ref=job["ref"],
            model=job["model"],
            run=op,
            **result,
        )
        result["log"] = re.sub(r"(?:sk-|msy_|Bearer )\S+|https?://\S+", "[已隐藏]", result["log"])
        v["log"] = result["log"]
        dest = folder / "versions" / str(n)
        if dest.exists():
            dest.rename(run / ("interrupted-" + uid()))
        stage.rename(dest)
        p["versions"].append(v)
        if result["started"] or parent is None:
            apply_changes(dest / "source", work, touched)
            self.select(p, v)
        else:
            p.update(
                status="draft",
                assets=parent["assets"],
                error=f"v{n} {reason}，保留 v{parent['n']}。可切换到草稿修复后重新导出",
            )
        p.update(job=None, conflicts=[])
        p["messages"].append(dict(role="assistant", text=f"v{n} · {summary}。" + reason))
        shutil.rmtree(candidate, ignore_errors=True)
        self.save(p, f"v{n} · " + ("草稿" if v["draft"] else "可试玩 · 玩法待验收"))

    def conflict(self, p, job, live, paths, work, candidate):
        job.update(reviewed=live, choice=None)
        p.update(
            status="conflict",
            conflicts=[dict(path=k, diff=diff(work, candidate, k)) for k in sorted(paths)],
        )
        self.save(p, "手改冲突，工作目录尚未写入")
