---
name: archetype-adventure
description: 第三人称冒险探索（收集 / 开锁 / 躲避巡逻敌人）完整蓝图：KayKit 角色与地牢/自然素材选型、关卡布局与碰撞安全边距、相机相对移动、敌人巡逻、钥匙开门、HUD 与结算重开。
---

# 冒险探索玩法蓝图（第三人称）

适用需求：探索、收集、开锁、躲避/击退敌人、抵达出口、限时挑战。先加载 `godot44-webgl-craft`、`glb-asset-integration`、`game-feel-juice` 获取底层代码，本篇给出可直接落地的整体架构。

## 1. 素材选型（先 `search_assets` 再 `import_asset`）

| 角色 | 推荐 id | target_height | 说明 |
| --- | --- | --- | --- |
| 主角（三选一，按题材） | `knight` / `rogue` / `mage` / `barbarian` | 1.7 | 76 个动画，面向 +Z，`yaw_deg = 0.0` |
| 地牢敌人 | `skeleton_warrior`（1.8）/ `skeleton_minion`（1.4）/ `skeleton_mage`（1.75） | 1.4–1.8 | 95 个动画 |
| 动物伙伴 / 场景生物 | `shiba_inu`（0.75）/ `fox`（0.8）/ `deer`（1.0） | 0.7–1.1 | 奔跑用 `["gallop", "run", "walk"]` |
| 可收集物 | `dungeon_coin`（0.5）或自发光程序化宝珠（0.42） | — | 金色 emission 1.6 更醒目 |
| 目标 / 机关 | `dungeon_chest`（1.0）、`dungeon_torch`（1.0）、`dungeon_pillar`（3.6）、`dungeon_wall_arched`（4.0）、`dungeon_barrel`（1.2） | — | 门可用墙/柱 + 自发光面板拼 |
| 自然场景 | `tree_1` / `tree_3`（3.8–5.2）、`bush_1`（0.9）、`rock_1`（1.0–1.6） | — | 做边界、遮挡与地标 |

地牢主题配 `AssetKit.setup_stylized_environment(self, "dungeon")` + 2–4 个暖色 `OmniLight3D`（火把位置，`Color(1.0, 0.62, 0.3)`，能量 1.1，范围 6m，无阴影）；自然主题用 `"sunny"` 或 `"sunset"`。

## 2. 玩法模式（用一套骨架覆盖三种机制）

| 模式 | 目标 | 胜利条件 | 失败条件 |
| --- | --- | --- | --- |
| `collect` 收集 | 收集全部星光宝珠（默认 6 个） | 集齐即胜 | 倒计时归零 |
| `unlock` 开锁 | 先收集全部钥匙（5 把），再到终点大门前自动开锁 | 集齐后在门前 `dist < 2.2` | 倒计时归零 |
| `avoid` 躲避 | 避开巡逻敌人，抵达绿色出口 | 抵达出口 | 生命耗尽（3 颗心）或倒计时归零 |

状态机：`READY → PLAYING → WON / LOST`，`R` 随时重开（见 `godot44-webgl-craft` 第 7 节）。`READY` 时显示标题+目标+操作提示的居中卡片，或直接开局并把操作提示固定在左下（推荐后者，截图更干净）。

## 3. 节点结构

```text
Main (Node3D, scripts/main.gd)
├── WorldEnvironment / SunLight / FillLight      ← AssetKit.setup_stylized_environment
├── Ground (MeshInstance3D 160×160) + Plaza + Walls + Decor + Obstacles
├── Pickups (Node3D)   ← 每个: Node (Node3D) → vis (AssetKit.load_glb 或程序化宝珠)
├── Enemies (Node3D)   ← 每个: Enemy (Node3D) → visual (Node3D) → model; 内置 AnimationPlayer
├── Gate (Node3D)      ← 门柱 + 门楣 + 门板(GatePanel) + 悬浮标记
├── Player (CharacterBody3D)  ← CollisionShape3D(胶囊) + Visual(Node3D) → hero_model
├── CameraRig (SpringArm3D + Camera3D)         ← top_level = true
└── HUD (CanvasLayer → Control)
```

## 4. 关卡布局规则（照着摆就好看、好玩）

- **场地**：方形 `BOUNDS = 15.0`（或圆形半径 16m）；四周边界墙高 1.6–2.2m，顶部加一圈 0.08m 厚强调色压条；外圈 `PlaneMesh` 160×160 地面，颜色比场内地面略深。
- **出生与终点**：出生点 `(0, 0, 10)`，初始朝向 -Z（`cam_yaw = 0.0`）；终点门 `(0, 0, -11.5)`，门宽 ≥ 3.2m、高 ≥ 2.8m；出生安全区半径 4m 内不放敌人。
- **动线**：从出生点向场内延伸的环形/蛇形主路径，宽 ≥ 3m；关键目标沿路径分布，保证任意时刻至少能看到下一个目标。
- **地标 3–5 个**：巨型树（高 5–6m）、石柱群（3.6m×2）、水晶簇、拱门；颜色与地面强对比，分布在场地边缘形成剪影。
- **终点标记**：门上方 `y = 4.0` 悬浮发光标记（八面体/菱形，`emission_energy = 1.5`，金色或模式对应色，缓慢旋转 + 上下浮动 ±0.16m），保证从任何位置都能辨认方向。
- **收集物**：间距 ≥ 3.5m；距障碍/边界 ≥ 1.5m；悬浮基准高度 1.0m（`vis.position.y = 1.0`），自转 + 浮动 ±0.12m；磁吸半径 3.2m，拾取半径 0.95m。
- **障碍与遮挡**：6–10 个（石柱、木桶、岩石、树、矮墙），高度 1.2–3.5m；彼此通道净宽 ≥ 2.5m；不要放在出生点与第一个目标之间。
- **敌人巡逻**（`avoid` 模式 3–5 个）：沿轴向 `sin(phase)` 往返，区间半长 3.5–5m，速度 2.2–2.8 m/s（玩家 6.0 m/s，能甩开但走神会被抓）；巡逻线与主路径交叉但留 1.5m 侧向空隙；敌人间距 ≥ 4m。
- **相机**：`cam_dist = 6.8`，`cam_pitch = 0.40`，`fov = 62`，`SpringArm3D.collision_mask = 1`（墙/柱用 `StaticBody3D` 第 1 层，相机不会穿墙）。
- **配色**：地面 `Color(0.12, 0.34, 0.2)`（自然）或 `Color(0.22, 0.2, 0.24)`（地牢）；广场/道路比地面亮 15%；收集物金 `Color(1.0, 0.78, 0.25)`；钥匙/下一目标青 `Color(0.3, 0.85, 1.0)`；终点绿 `Color(0.35, 0.95, 0.5)` 或金；HUD 强调色与主题一致。

## 5. 核心代码

### 5.1 玩家移动与朝向（CharacterBody3D + 相机相对）

```gdscript
const MOVE_SPEED := 6.0
const ACCEL := 46.0
const DECEL := 34.0
const PLAYER_RADIUS := 0.4

func _build_player() -> void:
	player = CharacterBody3D.new()
	player.name = "Player"
	player.position = Vector3(0.0, 0.0, 10.0)
	player.floor_snap_length = 0.3
	add_child(player)
	var col := CollisionShape3D.new()
	var cap := CapsuleShape3D.new()
	cap.radius = PLAYER_RADIUS
	cap.height = 1.7
	col.shape = cap
	col.position = Vector3(0.0, 0.85, 0.0)
	player.add_child(col)
	player_visual = Node3D.new()
	player_visual.name = "Visual"
	player.add_child(player_visual)
	var model := AssetKit.load_glb("res://assets/models/knight.glb", 1.7, 0.0)
	if model != null:
		player_visual.add_child(model)
		hero_ap = AssetKit.find_animation_player(model)

func _update_player(delta: float) -> void:
	var dir := _input_dir()          # 见 game-feel-juice 第 1 节（基于 cam_yaw）
	var target := dir * MOVE_SPEED
	var cur := Vector3(velocity.x, 0.0, velocity.z)
	var rate := ACCEL if dir.length_squared() > 0.01 else DECEL
	cur = cur.move_toward(target, rate * delta)
	velocity = Vector3(cur.x, 0.0, cur.z)
	# 水平位移 + 与障碍/边界碰撞（StaticBody3D 走 move_and_slide）
	move_and_slide()
	player.position.x = clampf(player.position.x, -BOUNDS + PLAYER_RADIUS, BOUNDS - PLAYER_RADIUS)
	player.position.z = clampf(player.position.z, -BOUNDS + PLAYER_RADIUS, BOUNDS - PLAYER_RADIUS)
	# 朝向移动方向（KayKit 角色面向 +Z，yaw_deg = 0.0）
	if cur.length() > 0.4:
		player_visual.rotation.y = lerp_angle(player_visual.rotation.y, atan2(cur.x, cur.z), 1.0 - exp(-14.0 * delta))
		_set_anim("run", cur.length())
	else:
		_set_anim("idle")
```

> 障碍物用 `StaticBody3D` + `BoxShape3D`（可见网格挂子节点），`collision_layer = 1`；玩家 `collision_mask = 1`。树/柱的碰撞体半径取视觉底部半径的 0.7–0.8 倍，手感更宽容。`_input_dir()` 用相机 `cam_yaw`，不要用角色自身朝向（否则转视角后操作会拧）。

### 5.2 收集物（宝珠 / 金币 + 磁吸 + 爆发）

```gdscript
func _spawn_pickup(pos: Vector3, color: Color, is_key: bool) -> void:
	var node := Node3D.new()
	node.position = Vector3(pos.x, 0.0, pos.z)
	add_child(node)
	var vis := Node3D.new()
	vis.position = Vector3(0.0, 1.0, 0.0)
	node.add_child(vis)
	var model := AssetKit.load_glb("res://assets/models/dungeon_coin.glb", 0.55, 0.0)
	if model != null:
		vis.add_child(model)
	else:
		# 程序化宝珠：内核 + 外环，自发光
		var mat := _make_mat(color, 0.3, 0.1, 1.5, 0.5)
		var orb := SphereMesh.new()
		orb.radius = 0.26
		orb.height = 0.52
		var mi := MeshInstance3D.new()
		mi.mesh = orb
		mi.material_override = mat
		vis.add_child(mi)
		var ring := TorusMesh.new()
		ring.inner_radius = 0.4
		ring.outer_radius = 0.47
		var ri := MeshInstance3D.new()
		ri.mesh = ring
		ri.material_override = mat
		ri.rotation = Vector3(0.6, 0.0, 0.5)
		vis.add_child(ri)
	# 点光让收集物在暗场景也醒目（可选，总数 ≤ 收集物数量一半）
	pickups.append({"node": node, "vis": vis, "taken": false, "color": color, "kind": "key" if is_key else "orb", "base_y": 1.0})
```

收集判定、磁吸、缩放弹跳、粒子爆发直接用 `game-feel-juice` 第 3 节的 `_update_pickups` / `_collect` / `spawn_burst`。`_collect` 里按 `p["kind"]` 区分 `score` 与 `keys`。

### 5.3 敌人巡逻（往返 + 朝向 + 受击）

```gdscript
func _spawn_enemy(origin: Vector3, axis: Vector3, half_range: float, speed: float, model_id: String) -> void:
	var node := Node3D.new()
	node.position = origin
	add_child(node)
	var visual := Node3D.new()
	node.add_child(visual)
	var model := AssetKit.load_glb("res://assets/models/%s.glb" % model_id, 1.8, 0.0)
	var ap: AnimationPlayer = null
	if model != null:
		visual.add_child(model)
		ap = AssetKit.find_animation_player(model)
		if ap != null:
			AssetKit.play_best_anim(ap, ["run", "walk"], true)
	enemies.append({"node": node, "visual": visual, "ap": ap, "origin": origin, "axis": axis.normalized(), "range": half_range, "speed": speed, "phase": randf() * TAU})

func _update_enemies(delta: float) -> void:
	for e in enemies:
		e["phase"] = float(e["phase"]) + delta * float(e["speed"]) / maxf(float(e["range"]), 0.5)
		var offset: float = sin(float(e["phase"])) * float(e["range"])
		var axis: Vector3 = e["axis"]
		var origin: Vector3 = e["origin"]
		var node: Node3D = e["node"]
		node.position = Vector3(origin.x + axis.x * offset, 0.0, origin.z + axis.z * offset)
		var vdir := axis * cos(float(e["phase"]))
		if vdir.length() > 0.05:
			var visual: Node3D = e["visual"]
			visual.rotation.y = lerp_angle(visual.rotation.y, atan2(vdir.x, vdir.z), 1.0 - exp(-10.0 * delta))
```

受击判定（`avoid` 模式）：水平距离 `< PLAYER_RADIUS + 0.65 + 0.1` 且 `invuln <= 0.0` → `lives -= 1`、`invuln = 1.5`、击退 `velocity = (player.position - enemy.position).normalized() * 9.5`（y=0）、`add_trauma(0.45)`、`_play_sfx("hit")`、`spawn_burst(player.position + Vector3.UP, Color(1.0, 0.35, 0.3), 18)`；`lives <= 0` → `_finish(false)`。受击后无敌闪烁：`player_visual.visible = invuln <= 0.0 or int(invuln * 14.0) % 2 == 0`（结束后恢复 `visible = true`）。

### 5.4 终点大门与开锁

```gdscript
func _add_box(parent: Node3D, size: Vector3, pos: Vector3, mat: Material) -> MeshInstance3D:
	var m := BoxMesh.new()
	m.size = size
	return _add_mesh(parent, m, pos, mat)

func _build_gate() -> void:
	gate = Node3D.new()
	gate.name = "Gate"
	gate.position = Vector3(0.0, 0.0, -11.5)
	add_child(gate)
	var stone := _make_mat(Color(0.36, 0.38, 0.46), 0.75, 0.05, 0.0, 0.3)
	var trim := _make_mat(Color(0.3, 0.85, 1.0), 0.35, 0.2, 1.2, 0.5)
	_add_box(gate, Vector3(0.55, 3.2, 0.55), Vector3(-1.75, 1.6, 0.0), stone)
	_add_box(gate, Vector3(0.55, 3.2, 0.55), Vector3(1.75, 1.6, 0.0), stone)
	_add_box(gate, Vector3(4.1, 0.42, 0.65), Vector3(0.0, 3.35, 0.0), stone)
	_add_box(gate, Vector3(4.0, 0.1, 0.72), Vector3(0.0, 3.6, 0.0), trim)
	gate_panel = Node3D.new()
	gate.add_child(gate_panel)
	_add_box(gate_panel, Vector3(2.95, 2.95, 0.22), Vector3(0.0, 1.5, 0.0), _make_mat(Color(0.16, 0.24, 0.36), 0.5, 0.25, 0.0, 0.45))
	_add_box(gate_panel, Vector3(0.62, 0.56, 0.16), Vector3(0.0, 1.7, 0.2), _make_mat(Color(1.0, 0.82, 0.3), 0.35, 0.4, 1.0, 0.5))
	# 门上方悬浮标记：4 边双锥菱形（自发光、缓慢旋转 + 浮动）
	var marker_mat := _make_mat(Color(1.0, 0.84, 0.32), 0.3, 0.2, 1.6, 0.5)
	goal_marker = Node3D.new()
	goal_marker.position = Vector3(0.0, 4.6, 0.0)
	gate.add_child(goal_marker)
	_add_cylinder(goal_marker, 0.0, 0.42, 0.62, Vector3(0.0, 0.3, 0.0), marker_mat, Vector3.ZERO, 4)
	_add_cylinder(goal_marker, 0.42, 0.0, 0.46, Vector3(0.0, -0.24, 0.0), marker_mat, Vector3.ZERO, 4)

func _open_gate() -> void:
	if gate_open:
		return
	gate_open = true
	_play_sfx("pickup", 0.0)
	spawn_burst(gate.position + Vector3(0.0, 1.6, 0.0), Color(1.0, 0.85, 0.35), 36)
	var tw := create_tween()
	tw.set_parallel(true)
	tw.tween_property(gate_panel, "position:y", -2.9, 0.9).set_trans(Tween.TRANS_CUBIC).set_ease(Tween.EASE_IN_OUT)
	tw.tween_property(gate_panel, "rotation:y", PI * 0.5, 0.9).set_trans(Tween.TRANS_CUBIC).set_ease(Tween.EASE_IN_OUT)
```

- 大门**不要**给玩家加碰撞（简化实现）；胜负由距离判定：`unlock` 模式 `keys >= need_keys and 水平距离 < 2.4` → `_open_gate(); _finish(true)`；钥匙不够靠近时用 `hint_label` 提示“大门紧锁：还需要 N 把钥匙”（冷却 2 秒，避免刷屏）。
- `collect` 模式集齐即胜（`score >= total` → `_finish(true)`，可加 0.4 秒延迟让玩家看到最后一个拾取特效）。
- `avoid` 模式出口用绿色发光圆环（`TorusMesh` 竖立）+ 光柱，距离 `< 1.8` → `_finish(true)`。

### 5.5 主循环顺序（`_process`）

```gdscript
func _process(delta: float) -> void:
	_time += delta
	_update_ambient(delta)                 # 收集物浮动自转、标记旋转
	if state != State.PLAYING:
		_update_camera(player.position, 0.0, delta)
		_apply_shake(delta)
		return
	time_left = maxf(time_left - delta, 0.0)
	invuln = maxf(invuln - delta, 0.0)
	_update_player(delta)
	_update_enemies(delta)
	_update_pickups(delta)
	_check_gate_and_exit()
	if state == State.PLAYING and time_left <= 0.0:
		_finish(false)
	_update_camera(player.position, clampf(Vector3(velocity.x, 0.0, velocity.z).length() / MOVE_SPEED, 0.0, 1.0), delta)
	_apply_shake(delta)
	_refresh_hud()
```

## 6. 参数速查

| 项 | 值 |
| --- | --- |
| 玩家速度 / 加速 / 减速 | 6.0 m/s / 46 / 34 |
| 倒计时 | 60–75 秒（collect 6 个；unlock 5 把；avoid 3 条命） |
| 磁吸 / 拾取半径 | 3.2m / 0.95m |
| 敌人速度 / 受击半径 | 2.4 m/s / 0.4 + 0.65 + 0.1 |
| 相机 | dist 6.8、pitch 0.40、FOV 62、跟随阻尼 10 |
| 场地 | BOUNDS ±15m，边界墙高 1.8m |
| 震动 | 拾取 0.08 / 受击 0.45 |

## 7. 验收清单

- [ ] 开局截图：主角完整可见、双脚落地、面向镜头或侧前方（不是背对）、占画面高度约 25–40%。
- [ ] 收集物/钥匙/终点门一眼可辨（自发光 + 对比色），相机没被树/柱/墙挡住。
- [ ] WASD 相对相机移动正确；鼠标拖动转视角后 W 仍朝屏幕里走。
- [ ] 收集全部目标 → 胜利面板 + `win` 音效；倒计时/生命耗尽 → 失败面板 + `lose` 音效。
- [ ] `R` 在任何状态都能立即重开，所有状态（位置、敌人相位、门、收集物、计时、HUD）完全复位。
- [ ] 中文无方块、HUD 不遮挡主角、操作提示与真实键位一致。
