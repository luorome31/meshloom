---
name: archetype-driving
description: 街机 3D 车辆游戏完整蓝图：W/S/A/D + 空格手刹漂移的街机物理、速度相关转向与侧向抓地、车身俯仰侧倾、坡道腾空与落地、检查点圆环与圈速 HUD、追尾相机、Meshy 车辆 yaw 修正。
---

# 街机驾驶玩法蓝图

适用需求：赛车、追逐、特技、越野、飞船竞速。先加载 `godot44-webgl-craft`、`glb-asset-integration`、`game-feel-juice`。

## 1. 素材选型（先 `search_assets` 再 `import_asset`）

| 用途 | 推荐 id | `load_glb` 高度 |
| --- | --- | --- |
| 玩家车辆 | `car_hatchback` / `car_police` / `car_taxi` / `car_sedan`（无动画，长轴沿 Z） | 1.45（车长约 3.1m） |
| 对手 / 场景车 | 同上其他颜色 | 1.45 |
| 科幻飞船 | `spaceship_spitfire` / `spaceship_challenger` / `spaceship_zenith` | 2.4–3.0（配合 `"space"` 环境） |
| 场边地标 | `tree_1` / `tree_3`（3.8–5）、`rock_1`（1.2–1.8）、`dungeon_pillar`（3.6）、`bush_1`（0.9） | 做弯道参照物 |
| 观众 / 点缀 | `shiba_inu`、`dungeon_torch`、`space_landingpad_small` | 可选 |

环境：`AssetKit.setup_stylized_environment(self, "sunset")`（黄昏竞速最出片）、`"sunny"`、`"night"` 或 `"space"`。

## 2. 约定（务必全程一致）

- **+Z 为车头**：`car.rotation.y = heading`，前进方向 `fwd = Vector3(sin(heading), 0, cos(heading))`，右侧 `right = Vector3(cos(heading), 0, -sin(heading))`。
- 追尾相机在车后方 `-fwd * dist`，看向 `+fwd`。此时屏幕右方 = 世界 `-X`，所以 **D（右转）= `heading` 减小**。
- 车辆逻辑用**运动学模型 + 手写 AABB 碰撞**（不用 `VehicleBody3D` / 物理引擎），Web 上完全确定、可调、无抖动。

节点结构：

```text
Main (Node3D, scripts/main.gd)
├── WorldEnvironment / SunLight / FillLight
├── Ground (PlaneMesh 160×160 深色沥青) + Road (椭圆环带) + 坡道 + 场边地标 + 边界墙
├── Checkpoints (Node3D)  ← 每个圆环: Node(朝向赛道) → MeshInstance3D(TorusMesh 竖立)
├── Car (Node3D)          ← 位置 + heading；原点在车轮接地点
│   └── CarVisual (Node3D) ← 俯仰/侧倾作用于此
│       └── model (AssetKit.load_glb("res://assets/models/car_hatchback.glb", 1.45, yaw_deg))
├── Camera (Camera3D, current)
└── HUD (CanvasLayer → Control)
```

```gdscript
car = Node3D.new()
car.name = "Car"
car.position = Vector3(0.0, 0.0, 14.0)
car.rotation.y = PI          # 初始朝 -Z（沿赛道出发）
heading = PI
add_child(car)
car_visual = Node3D.new()
car_visual.name = "CarVisual"
car.add_child(car_visual)
var model := AssetKit.load_glb("res://assets/models/car_hatchback.glb", 1.45, 0.0)
if model != null:
	car_visual.add_child(model)
```

## 3. 街机车辆模型（核心，直接可用）

```gdscript
const MAX_SPEED := 23.0          # m/s ≈ 83 km/h
const REVERSE_SPEED := 8.0
const ACCEL := 13.0              # 0→极速约 1.8s
const BRAKE := 28.0
const COAST_DECEL := 5.5
const GRAVITY := 26.0
const WHEEL_RADIUS := 0.36
const CAR_RADIUS := 1.05         # 水平碰撞半径
const BOUNDS := 27.0
const TOTAL_LAPS := 3

var car: Node3D
var car_visual: Node3D
var heading: float = PI
var vel: Vector3 = Vector3.ZERO  # 水平世界速度（含侧滑分量）
var steer: float = 0.0
var long_speed: float = 0.0
var lat_speed: float = 0.0
var vy: float = 0.0
var grounded: bool = true
var prev_long_speed: float = 0.0
var obstacles: Array = []        # 每项 {"pos": Vector3, "half": Vector3}（AABB 半尺寸，仅用 x/z）

func _physics_process(delta: float) -> void:
	if state != State.PLAYING:
		return
	var throttle := float(Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP)) - float(Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN))
	var steer_in := float(Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT)) - float(Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT))
	var handbrake := Input.is_key_pressed(KEY_SPACE)

	var fwd := Vector3(sin(heading), 0.0, cos(heading))
	var right := Vector3(cos(heading), 0.0, -sin(heading))
	long_speed = vel.dot(fwd)
	lat_speed = vel.dot(right)
	var speed_ratio := clampf(absf(long_speed) / MAX_SPEED, 0.0, 1.0)

	if grounded:
		# 纵向：W 加速 / S 刹车与倒车 / 松油门滑行 / 空格手刹减速
		if throttle > 0.0:
			long_speed = move_toward(long_speed, MAX_SPEED, ACCEL * delta)
		elif throttle < 0.0:
			var rate := BRAKE if long_speed > 0.5 else ACCEL * 0.85
			long_speed = move_toward(long_speed, -REVERSE_SPEED, rate * delta)
		else:
			long_speed = move_toward(long_speed, 0.0, COAST_DECEL * delta)
		if handbrake:
			long_speed = move_toward(long_speed, 0.0, 7.0 * delta)
		# 转向：速度越快前轮最大转角越小；倒车反向；手刹时更灵敏
		var steer_max := lerpf(0.62, 0.24, speed_ratio)
		steer = move_toward(steer, steer_in * steer_max, 5.0 * delta)
		var dir_sign := 1.0 if long_speed >= -0.1 else -1.0
		var agility := 1.35 if handbrake else 1.0
		var turn_rate := steer * 2.6 * agility * clampf(absf(long_speed) / 2.5, 0.0, 1.0) * dir_sign
		heading -= turn_rate * delta
		# 侧向抓地：手刹时骤降 → 甩尾漂移；松开后迅速回正把车"弹"出去
		var grip := 1.7 if handbrake else 9.0
		lat_speed = lerpf(lat_speed, 0.0, 1.0 - exp(-grip * delta))
	else:
		# 腾空：不加速不刹车，仅保留极轻的空中姿态修正
		steer = move_toward(steer, 0.0, 2.0 * delta)
		heading -= steer * 0.6 * delta

	vel = fwd * long_speed + right * lat_speed

	# ---- 水平位移 + 障碍/边界碰撞 ----
	var want := car.position + vel * delta
	var resolved := _resolve_obstacles(want, CAR_RADIUS)
	resolved.x = clampf(resolved.x, -BOUNDS, BOUNDS)
	resolved.z = clampf(resolved.z, -BOUNDS, BOUNDS)
	if Vector2(resolved.x - want.x, resolved.z - want.z).length_squared() > 0.0004:
		var impact := absf(long_speed)
		long_speed *= 0.35
		lat_speed *= 0.30
		vel = fwd * long_speed + right * lat_speed
		if impact > 5.0:
			add_trauma(0.35)
			_play_sfx("hit")
	car.position.x = resolved.x
	car.position.z = resolved.z

	# ---- 垂直：坡道贴合 / 离坡腾空 / 落地 ----
	var gh := _ground_height(car.position)
	if car.position.y > gh + 0.06:
		grounded = false
		vy -= GRAVITY * delta
		car.position.y += vy * delta
		if car.position.y <= gh:
			car.position.y = gh
			if vy < -5.0:
				add_trauma(0.25)
				_play_sfx("hit")
				spawn_burst(car.position + Vector3(0.0, 0.2, 0.0), Color(0.78, 0.74, 0.68), 14)
			vy = 0.0
			grounded = true
	else:
		vy = clampf((gh - car.position.y) / maxf(delta, 0.0001), 0.0, 14.0) if gh > car.position.y + 0.001 else 0.0
		car.position.y = gh
		grounded = true

	car.rotation.y = heading
	_update_visuals(delta, steer_in, handbrake, speed_ratio)
	_update_engine(speed_ratio, throttle)
	_check_checkpoints()
```

AABB 推出（与 `obstacles` 数组同步；添加障碍物时同时加视觉网格与 `obstacles.append({"pos": pos, "half": half})`）：

```gdscript
func _resolve_obstacles(pos: Vector3, radius: float) -> Vector3:
	var out := Vector3(pos.x, pos.y, pos.z)
	for ob in obstacles:
		var c: Vector3 = ob["pos"]
		var half: Vector3 = ob["half"]
		var cx := clampf(out.x, c.x - half.x, c.x + half.x)
		var cz := clampf(out.z, c.z - half.z, c.z + half.z)
		var dx := out.x - cx
		var dz := out.z - cz
		var d2 := dx * dx + dz * dz
		if d2 < radius * radius:
			if d2 > 0.000001:
				var d := sqrt(d2)
				out.x = cx + dx / d * radius
				out.z = cz + dz / d * radius
			else:
				var px := half.x + radius - absf(out.x - c.x)
				var pz := half.z + radius - absf(out.z - c.z)
				if px < pz:
					out.x = c.x + (half.x + radius) * (1.0 if out.x >= c.x else -1.0)
				else:
					out.z = c.z + (half.z + radius) * (1.0 if out.z >= c.z else -1.0)
	return out
```

## 4. 车身俯仰 / 侧倾 / 车轮 / 漂移烟雾

```gdscript
var _smoke_cd: float = 0.0
var front_wheels: Array = []     # 仅程序化拼装车辆需要（节点名 WheelFL / WheelFR）
var all_wheels: Array = []       # WheelFL / FR / BL / BR

func _update_visuals(delta: float, steer_in: float, handbrake: bool, speed_ratio: float) -> void:
	var long_accel := (long_speed - prev_long_speed) / maxf(delta, 0.0001)
	prev_long_speed = long_speed
	# 加速抬头（rotation.x 负）、刹车点头（正）、腾空时跟随 vy 抬头/低头
	var pitch_target := clampf(-long_accel * 0.0055, -0.075, 0.075) if grounded else clampf(-vy * 0.012, -0.12, 0.12)
	# 转弯/侧滑时车身向外侧倾（rotation.z 负 = 车顶向 +X 倾斜）
	var roll_target := clampf(-steer_in * 0.11 * speed_ratio - lat_speed * 0.013, -0.22, 0.22)
	var k := 1.0 - exp(-9.0 * delta)
	car_visual.rotation.x = lerpf(car_visual.rotation.x, pitch_target, k)
	car_visual.rotation.z = lerpf(car_visual.rotation.z, roll_target, k)
	# 前轮转向（程序化车轮）；所有车轮按速度滚动
	for w in front_wheels:
		(w as Node3D).rotation.y = lerpf((w as Node3D).rotation.y, -steer_in * 0.5, 1.0 - exp(-14.0 * delta))
	for w in all_wheels:
		(w as Node3D).rotation.x += long_speed / WHEEL_RADIUS * delta
	# 漂移 / 手刹轮胎烟
	_smoke_cd = maxf(_smoke_cd - delta, 0.0)
	if grounded and _smoke_cd <= 0.0 and ((handbrake and absf(long_speed) > 4.0) or absf(lat_speed) > 3.2):
		_smoke_cd = 0.09
		var rear := car.position - Vector3(sin(heading), 0.0, cos(heading)) * 1.25 + Vector3(0.0, 0.25, 0.0)
		spawn_burst(rear, Color(0.86, 0.86, 0.9), 8)
```

- KayKit 车辆是**单个网格**（没有独立车轮节点），只做车身俯仰/侧倾 + 漂移烟雾就足够好看；不要试图在 GLB 里找车轮。
- 若用程序化拼装车（`BoxMesh` 车身 + 4 个 `CylinderMesh` 车轮，车轮 `rotation.z = PI * 0.5` 使圆柱轴沿 X），把车轮命名为 `WheelFL` / `WheelFR` / `WheelBL` / `WheelBR` 并填进 `front_wheels` / `all_wheels`。
- 漂移手感：`grip` 正常 9.0 / 手刹 1.7、`agility` 手刹 1.35；想更甩尾就降手刹 grip 到 1.2，想更稳就升到 2.4。

## 5. 坡道与地形

```gdscript
const RAMP_X := 3.2               # 半宽（坡道宽 6.4m）
const RAMP_Z_START := -15.0       # 坡底（高度 0）
const RAMP_Z_END := -22.0         # 坡顶（高度 RAMP_H），朝 -Z 方向上升
const RAMP_H := 1.7

func _ground_height(p: Vector3) -> float:
	if absf(p.x) <= RAMP_X and p.z <= RAMP_Z_START and p.z >= RAMP_Z_END:
		var t := (RAMP_Z_START - p.z) / (RAMP_Z_START - RAMP_Z_END)
		return t * RAMP_H
	return 0.0

func _build_ramp() -> void:
	var run := RAMP_Z_START - RAMP_Z_END
	var slope := atan2(RAMP_H, run)
	var length := sqrt(run * run + RAMP_H * RAMP_H)
	var mi := MeshInstance3D.new()
	var box := BoxMesh.new()
	box.size = Vector3(RAMP_X * 2.0, 0.3, length)
	mi.mesh = box
	mi.material_override = _make_mat(Color(0.34, 0.36, 0.42), 0.85, 0.05, 0.0, 0.25)
	mi.rotation.x = slope
	var normal := Vector3(0.0, cos(slope), sin(slope))
	mi.position = Vector3(0.0, RAMP_H * 0.5, (RAMP_Z_START + RAMP_Z_END) * 0.5) - normal * 0.15
	add_child(mi)
```

- 坡道视觉（`rotation.x = slope`，顶面朝 -Z 升高）必须与 `_ground_height` 的区间一致，否则车会穿模或悬空。
- 坡宽 ≥ 6m、坡度 ≤ 15°、坡顶后留 ≥ 12m 平地作为落地区，落地区内不要放障碍。
- 车沿 `heading = PI`（朝 -Z）加速即可冲上示例坡道：上坡时 `vy` 自动记录爬升速度，离开坡顶后进入腾空抛物线，落地触发震动 + 尘土。
- 需要多个坡道时，扩展 `_ground_height` 返回各区间最大值，并复制 `_build_ramp` 的位置。

## 6. 检查点、圈数与计时

```gdscript
var checkpoints: Array = []       # 每项 {"pos": Vector3, "dir": Vector3, "ring": MeshInstance3D, "mat": StandardMaterial3D}
var next_cp: int = 0
var lap: int = 1
var elapsed: float = 0.0
var best_lap: float = 0.0
var _lap_start: float = 0.0

func _build_checkpoints() -> void:
	# 椭圆赛道 8 个检查点，按顺时针/逆时针行驶顺序排列；按你的赛道形状改 pts
	var pts: Array[Vector3] = [
		Vector3(0.0, 0.0, -18.0), Vector3(14.0, 0.0, -12.0), Vector3(18.0, 0.0, 2.0),
		Vector3(10.0, 0.0, 15.0), Vector3(-4.0, 0.0, 18.0), Vector3(-16.0, 0.0, 10.0),
		Vector3(-18.0, 0.0, -4.0), Vector3(-10.0, 0.0, -16.0),
	]
	for i in range(pts.size()):
		var pos: Vector3 = pts[i]
		var nxt: Vector3 = pts[(i + 1) % pts.size()]
		var prv: Vector3 = pts[(i - 1 + pts.size()) % pts.size()]
		var dir := nxt - prv
		dir.y = 0.0
		dir = dir.normalized()
		var node := Node3D.new()
		node.position = pos
		node.rotation.y = atan2(dir.x, dir.z)       # 圆环正面朝向赛道切线方向
		add_child(node)
		var mat := _make_mat(Color(0.4, 0.44, 0.52), 0.4, 0.1, 0.15, 0.4)
		var torus := TorusMesh.new()
		torus.inner_radius = 3.0
		torus.outer_radius = 3.25
		torus.rings = 40
		torus.ring_segments = 10
		var ring := MeshInstance3D.new()
		ring.mesh = torus
		ring.material_override = mat
		ring.rotation = Vector3(PI * 0.5, 0.0, 0.0)  # 竖立成拱门
		ring.position = Vector3(0.0, 3.1, 0.0)
		node.add_child(ring)
		checkpoints.append({"pos": pos, "dir": dir, "ring": ring, "mat": mat})
	_refresh_checkpoints()

func _refresh_checkpoints() -> void:
	for i in range(checkpoints.size()):
		var cp: Dictionary = checkpoints[i]
		var mat: StandardMaterial3D = cp["mat"]
		if i == next_cp:
			mat.albedo_color = Color(0.25, 0.85, 1.0)
			mat.emission = Color(0.25, 0.85, 1.0)
			mat.emission_energy_multiplier = 1.5
		elif i < next_cp:
			mat.albedo_color = Color(0.3, 0.85, 0.5)
			mat.emission = Color(0.25, 0.9, 0.45)
			mat.emission_energy_multiplier = 0.5
		else:
			mat.albedo_color = Color(0.4, 0.44, 0.52)
			mat.emission = Color(0.2, 0.25, 0.3)
			mat.emission_energy_multiplier = 0.1

func _check_checkpoints() -> void:
	if next_cp >= checkpoints.size():
		return
	var cp: Dictionary = checkpoints[next_cp]
	var cp_pos: Vector3 = cp["pos"]
	var dx := car.position.x - cp_pos.x
	var dz := car.position.z - cp_pos.z
	if dx * dx + dz * dz < 3.4 * 3.4 and absf(car.position.y - cp_pos.y) < 2.5:
		spawn_burst(cp_pos + Vector3(0.0, 2.2, 0.0), Color(0.4, 0.9, 1.0), 22)
		_play_sfx("pickup", 0.0)
		add_trauma(0.06)
		next_cp += 1
		if next_cp >= checkpoints.size():
			var lap_time := elapsed - _lap_start
			if best_lap <= 0.0 or lap_time < best_lap:
				best_lap = lap_time
			_lap_start = elapsed
			next_cp = 0
			if lap >= TOTAL_LAPS:
				_finish(true)
				return
			lap += 1
			_set_hint("第 %d / %d 圈！" % [lap, TOTAL_LAPS], 1.6)
		else:
			_set_hint("检查点 %d / %d" % [next_cp, checkpoints.size()], 0.9)
		_refresh_checkpoints()
```

- 只认**下一个**检查点（防止抄近路跳圈）；过最后一个检查点 = 完成一圈并回到 0 号。
- `_process` 里 `elapsed += delta`（仅 `PLAYING`）；`next_cp` 当前圆环每帧脉冲 `ring.scale = Vector3.ONE * (1.0 + sin(_time * 4.0) * 0.04)`。
- 倒计时模式可改为 `time_left` 递减、归零 `_finish(false)`；`_finish(won)` 里停掉引擎声并弹出结算卡（总用时、最佳单圈、圈数）。
- 重开：`_reset_round()` 把 `car.position = Vector3(0, 0, 14)`、`heading = PI`、`vel = Vector3.ZERO`、`steer = 0`、`long_speed = 0`、`lat_speed = 0`、`vy = 0`、`grounded = true`、`lap = 1`、`next_cp = 0`、`elapsed = 0`、`best_lap = 0`、`_lap_start = 0`、`_smoke_cd = 0`，并 `_refresh_checkpoints()`。

## 7. 追尾相机

```gdscript
func _update_camera(delta: float, speed_ratio: float, snap: bool = false) -> void:
	var fwd := Vector3(sin(heading), 0.0, cos(heading))
	var desired := car.position - fwd * (7.2 + speed_ratio * 1.4) + Vector3(0.0, 3.0, 0.0)
	if snap:
		cam.position = desired
	else:
		cam.position = cam.position.lerp(desired, 1.0 - exp(-5.5 * delta))
	var look := car.position + fwd * 2.2 + Vector3(0.0, 1.15, 0.0)
	cam.look_at(look, Vector3.UP)
	cam.fov = lerpf(cam.fov, 66.0 + speed_ratio * 10.0, 1.0 - exp(-4.0 * delta))
```

- 首帧构图：`_ready()` 末尾 `_update_camera(1.0, 0.0, true)`；`_apply_shake(delta)` 放在 `look_at` 之后。
- 相机初始 FOV 66，距离 7.2m，高度 3.0m，看向车前 2.2m —— 车在画面下方中央，前方赛道占画面 2/3，能提前看到下一个发光圆环。

## 8. HUD

复用 `game-feel-juice` 的胶囊样式，字段：

- 左上：`圈数 1 / 3`（26px）+ `检查点 2 / 8`（16px）+ 漂移提示（`漂移！` 仅在 `handbrake or absf(lat_speed) > 3.0` 时显示，颜色 `Color(1.0, 0.8, 0.35)`）。
- 右上：`时间 00:12.4`（22px）+ `最佳圈 00:18.9`（15px）。
- 右下或左下速度表：`128 km/h`（28px，`int(absf(long_speed) * 3.6)`）+ 小字 `km/h`。
- 左下操作提示：`W 加速 · S 刹车/倒车 · A/D 转向 · 空格 手刹漂移 · R 重新开始`。
- 中下 `hint_label` 用于“检查点 3 / 8”“第 2 / 3 圈！”提示（1 秒淡出）。
- 结算卡：胜利 `冲线！` / 失败 `时间到` + 总用时/最佳圈 + `重新开始（R）` 按钮。

## 9. 音效

```gdscript
var _engine_player: AudioStreamPlayer

func _build_audio() -> void:
	_engine_player = AudioStreamPlayer.new()
	_engine_player.stream = AssetKit.make_procedural_sfx("engine")   # 0.5s 无缝循环
	_engine_player.volume_db = -16.0
	add_child(_engine_player)
	# 其余 "hit" / "pickup" / "win" / "lose" / "click" 用 _build_audio 循环创建（见 game-feel-juice 第 6 节）

func _update_engine(speed_ratio: float, throttle: float) -> void:
	if _engine_player == null:
		return
	if state == State.PLAYING and not _engine_player.playing:
		_engine_player.play()
	_engine_player.pitch_scale = 0.75 + speed_ratio * 0.85 + (0.06 if throttle > 0.0 else 0.0)
	_engine_player.volume_db = -16.0 + speed_ratio * 8.0 + (2.0 if throttle != 0.0 else 0.0)
```

`_finish()` 里 `_engine_player.stop()`；`_start_game()` / `_restart()` 里再次 `play()`（发生在用户按键之后，满足 WebAudio 策略）。

## 10. Meshy 车辆 / 飞船 yaw 修正与验收

- 约定 +Z 为车头。导入 Meshy 车后先 `AssetKit.load_glb(path, 1.45, 0.0)`，在首帧截图里从追尾相机看：应看到**车尾**。
  - 看到车头/前脸 → 车头朝 -Z → `yaw_deg = 180.0`。
  - 看到车身侧面、车沿 X 方向拉长 → 模型长轴在 X → `yaw_deg = 90.0` 或 `-90.0`（车头朝 +Z 的那个）。
  - 若 `generate_3d_meshy` 返回元数据带 `yaw_degrees`，直接采用。
- 高度：Meshy 车 `target_height = 1.45 ~ 1.6`；飞船 `2.4 ~ 3.0`。如果归一化后车太长/太短，调 `target_height` 或换素材。
- 参数速查：`MAX_SPEED 23` / `ACCEL 13` / `BRAKE 28` / `COAST 5.5` / 正常 `grip 9.0` / 手刹 `grip 1.7` / `steer_max 0.62→0.24` / `turn_rate 2.6 rad/s` / `CAR_RADIUS 1.05` / `BOUNDS 27` / 检查点判定 3.4m / 圆环半径 3.0m / `TOTAL_LAPS 3` / FOV 66→76。
- 验收清单：
  - [ ] 首帧截图：车完整可见、四轮（或底盘）贴地不悬空、位于画面下方中央，前方赛道与发光圆环清晰可见。
  - [ ] 按 W 车沿车头方向前进（不是横着走/倒着走）；A/D 转向方向与屏幕一致；S 先刹车再倒车；空格入弯甩尾、松开回正。
  - [ ] 车身随加速抬头、刹车点头、转弯外倾；漂移时有烟雾与速度感（FOV 拉伸）。
  - [ ] 冲上坡道会腾空并落地；撞障碍掉速 + 震动 + 音效，不会卡死或穿出边界。
  - [ ] 按顺序过圆环：当前青色脉冲、已过变绿、未到暗灰；完成 3 圈弹出结算卡；`R` 完全复位。
  - [ ] HUD 中文清晰、速度/圈数/时间实时刷新、不遮挡车辆与前方赛道。
