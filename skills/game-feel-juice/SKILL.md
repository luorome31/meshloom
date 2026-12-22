---
name: game-feel-juice
description: 可直接粘贴的 GDScript 4.4 手感配方：SpringArm3D 平滑相机、土狼时间与跳跃缓冲、加减速曲线、磁吸收集+缩放弹跳+粒子爆发、trauma 屏幕震动、深色胶囊 HUD、AssetKit 程序化音效接线。
---

# 手感与表现力配方

好玩的 3D 小游戏 = 清晰的反馈 + 顺滑的相机 + 干净的 HUD。下面每段代码都是 Godot 4.4.1 Compatibility 实测可用的写法，直接改参数即用。

## 1. SpringArm3D 平滑相机（第三人称 / 追尾 / 俯视通用）

```gdscript
var cam_rig: Node3D
var cam_arm: SpringArm3D
var cam: Camera3D
var cam_yaw: float = 0.0       # 0 = 相机在目标 +Z 后方，看向 -Z
var cam_pitch: float = 0.42    # 弧度；越大越俯视（0.15 ~ 1.2）
var cam_dist: float = 6.2
var _dragging: bool = false

func _build_camera(target: CollisionObject3D) -> void:
	cam_rig = Node3D.new()
	cam_rig.name = "CameraRig"
	cam_rig.top_level = true          # 不继承玩家变换，自己平滑跟随
	add_child(cam_rig)
	cam_arm = SpringArm3D.new()
	cam_arm.name = "SpringArm"
	cam_arm.spring_length = cam_dist
	cam_arm.margin = 0.25
	var probe := SphereShape3D.new()
	probe.radius = 0.25
	cam_arm.shape = probe
	cam_arm.collision_mask = 1        # 只和场景静态碰撞层（第 1 层）做避障
	if target != null:
		cam_arm.add_excluded_object(target.get_rid())
	cam_rig.add_child(cam_arm)
	cam = Camera3D.new()
	cam.name = "Camera"
	cam.fov = 62.0
	cam.near = 0.1
	cam.far = 160.0
	cam_arm.add_child(cam)
	cam.current = true

func _update_camera(target_pos: Vector3, speed_ratio: float, delta: float, snap: bool = false) -> void:
	var focus := target_pos + Vector3(0.0, 1.35, 0.0)
	if snap:
		cam_rig.global_position = focus
	else:
		cam_rig.global_position = cam_rig.global_position.lerp(focus, 1.0 - exp(-10.0 * delta))
	cam_rig.rotation = Vector3(-cam_pitch, cam_yaw, 0.0)
	cam_arm.spring_length = lerpf(cam_arm.spring_length, cam_dist * (1.0 + speed_ratio * 0.12), 1.0 - exp(-6.0 * delta))
	cam.fov = lerpf(cam.fov, 62.0 + speed_ratio * 5.0, 1.0 - exp(-4.0 * delta))
```

- **相机相对移动**（与 `cam_yaw` 严格配套）：

```gdscript
func _input_dir() -> Vector3:
	var x := float(Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT)) - float(Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT))
	var z := float(Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP)) - float(Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN))
	if x == 0.0 and z == 0.0:
		return Vector3.ZERO
	var fwd := Vector3(-sin(cam_yaw), 0.0, -cos(cam_yaw))   # 相机看向的方向
	var right := Vector3(cos(cam_yaw), 0.0, -sin(cam_yaw))
	var dir := right * x + fwd * z
	return dir.normalized() if dir.length() > 1.0 else dir
```

- **鼠标拖动旋转 + 滚轮缩放**（不要用鼠标捕获）：

```gdscript
func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_LEFT or mb.button_index == MOUSE_BUTTON_RIGHT:
			_dragging = mb.pressed
		elif mb.pressed and mb.button_index == MOUSE_BUTTON_WHEEL_UP:
			cam_dist = clampf(cam_dist - 0.5, 3.8, 9.0)
		elif mb.pressed and mb.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			cam_dist = clampf(cam_dist + 0.5, 3.8, 9.0)
	elif event is InputEventMouseMotion and _dragging:
		var mm := event as InputEventMouseMotion
		cam_yaw -= mm.relative.x * 0.006
		cam_pitch = clampf(cam_pitch + mm.relative.y * 0.004, 0.12, 1.25)
```

- `_ready()` 末尾调用一次 `_update_camera(player.position, 0.0, 1.0, true)` 让首帧构图就位（截图 QA 用得到）。
- 无 SpringArm 的固定俯视/展示相机：直接 `cam.position = …; cam.look_at(…, Vector3.UP)`，FOV 40–50。

## 2. 土狼时间 + 跳跃缓冲 + 可变跳高（CharacterBody3D）

```gdscript
const GRAVITY := 24.0
const JUMP_VELOCITY := 8.6
const COYOTE_TIME := 0.12
const JUMP_BUFFER := 0.12
const MOVE_SPEED := 6.0
const ACCEL := 46.0
const DECEL := 34.0
const AIR_CONTROL := 0.55

var _vy: float = 0.0
var _coyote: float = 0.0
var _jump_buf: float = 0.0
var _space_down: bool = false
var _jumping: bool = false

func _physics_process(delta: float) -> void:
	# ---- 水平移动：相机相对 + 加速/减速曲线 ----
	var dir := _input_dir()
	var target := dir * MOVE_SPEED
	var cur := Vector3(velocity.x, 0.0, velocity.z)
	var rate := ACCEL if dir.length_squared() > 0.01 else DECEL
	if not is_on_floor():
		rate *= AIR_CONTROL
	cur = cur.move_toward(target, rate * delta)
	velocity.x = cur.x
	velocity.z = cur.z

	# ---- 垂直：土狼时间 + 跳跃缓冲 + 可变跳高 ----
	var space_now := Input.is_key_pressed(KEY_SPACE)
	if is_on_floor():
		_coyote = COYOTE_TIME
		_jumping = false
		if _vy < 0.0:
			_vy = 0.0
	else:
		_coyote = maxf(_coyote - delta, 0.0)
		_vy -= GRAVITY * delta
	if space_now and not _space_down:
		_jump_buf = JUMP_BUFFER
	else:
		_jump_buf = maxf(_jump_buf - delta, 0.0)
	_space_down = space_now
	if _jump_buf > 0.0 and _coyote > 0.0:
		_vy = JUMP_VELOCITY
		_jump_buf = 0.0
		_coyote = 0.0
		_jumping = true
		_play_sfx("jump")
	if _jumping and not space_now and _vy > 2.0:
		_vy = 2.0                      # 松开空格立刻截断上升 → 短跳/长跳
	velocity.y = _vy
	move_and_slide()

	# ---- 朝向：KayKit 角色 +Z 为前，yaw_deg = 0.0 ----
	if dir.length_squared() > 0.01:
		visual.rotation.y = lerp_angle(visual.rotation.y, atan2(dir.x, dir.z), 1.0 - exp(-14.0 * delta))
		_set_anim("run", cur.length())
	else:
		_set_anim("idle")
```

CharacterBody3D 初始化：`floor_snap_length = 0.3`、`floor_max_angle = deg_to_rad(46.0)`；碰撞胶囊 `radius=0.35, height=1.7`，放在 `y=0.85`（节点原点在脚底）。

参数速查：`MOVE_SPEED` 5.5–6.5；`ACCEL` 40–55；`DECEL` 28–38（减速略慢于加速更有惯性）；`JUMP_VELOCITY` 8.2–9.0（跳高约 1.4–1.6m）；空中控制 0.5–0.65。

## 3. 磁吸收集 + 缩放弹跳 + 粒子爆发

```gdscript
const MAGNET_RADIUS := 3.2
const COLLECT_RADIUS := 0.95

func _update_pickups(delta: float) -> void:
	var focus := player.position + Vector3(0.0, 1.0, 0.0)
	for p in pickups:
		if bool(p["taken"]):
			continue
		var node: Node3D = p["node"]
		var to := focus - node.position
		var dist := to.length()
		if dist < MAGNET_RADIUS:
			var pull := 7.0 + (1.0 - dist / MAGNET_RADIUS) * 16.0   # 越近吸得越快
			node.position += to.normalized() * minf(pull * delta, dist)
			dist = (focus - node.position).length()
		if dist < COLLECT_RADIUS:
			_collect(p)

func _collect(p: Dictionary) -> void:
	p["taken"] = true
	var node: Node3D = p["node"]
	var vis: Node3D = p["vis"]
	var pos := node.position
	spawn_burst(pos, p["color"])
	_play_sfx("pickup")
	add_trauma(0.08)
	score += 1
	_refresh_hud()
	_pop_hud_label(progress_label)
	# 缩放弹跳后消失（先放大回弹，再上浮缩小）
	var tw := create_tween()
	tw.set_parallel(true)
	tw.tween_property(vis, "scale", Vector3(1.45, 1.45, 1.45), 0.08).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)
	tw.tween_property(vis, "position:y", vis.position.y + 0.9, 0.24).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)
	tw.chain().tween_property(vis, "scale", Vector3.ZERO, 0.16).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_IN)
	tw.chain().tween_callback(func() -> void: node.queue_free())
```

粒子爆发（`GPUParticles3D`，4.4 Compatibility 可用；量小、一次性、自动释放）：

```gdscript
func spawn_burst(pos: Vector3, color: Color, amount: int = 20) -> void:
	var p := GPUParticles3D.new()
	p.amount = clampi(amount, 8, 48)
	p.lifetime = 0.55
	p.one_shot = true
	p.explosiveness = 0.92
	p.randomness = 0.4
	p.local_coords = false
	p.visibility_aabb = AABB(Vector3(-6.0, -6.0, -6.0), Vector3(12.0, 12.0, 12.0))
	var proc := ParticleProcessMaterial.new()
	proc.direction = Vector3.UP
	proc.spread = 180.0
	proc.initial_velocity_min = 2.4
	proc.initial_velocity_max = 5.6
	proc.gravity = Vector3(0.0, -10.0, 0.0)
	proc.damping_min = 1.0
	proc.damping_max = 2.0
	proc.scale_min = 0.5
	proc.scale_max = 1.0
	p.process_material = proc
	var mesh := SphereMesh.new()
	mesh.radius = 0.06
	mesh.height = 0.12
	mesh.radial_segments = 6
	mesh.rings = 3
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = color
	mat.emission_enabled = true
	mat.emission = color
	mat.emission_energy_multiplier = 2.2
	mesh.material = mat
	p.draw_pass_1 = mesh
	p.position = pos
	add_child(p)
	p.emitting = true
	get_tree().create_timer(1.2).timeout.connect(p.queue_free)
```

> 若粒子不显示：改用 `CPUParticles3D`（属性名几乎相同：`amount / lifetime / one_shot / explosiveness / direction / spread / initial_velocity_min / initial_velocity_max / gravity / scale_amount_min / scale_amount_max / mesh`），`emitting` 在 `add_child` 之后再设 `true`。

HUD 数字弹跳：

```gdscript
func _pop_hud_label(lbl: Label) -> void:
	if lbl == null:
		return
	lbl.pivot_offset = lbl.size * 0.5
	lbl.scale = Vector2(1.22, 1.22)
	var tw := create_tween()
	tw.tween_property(lbl, "scale", Vector2.ONE, 0.22).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)
```

## 4. Trauma 屏幕震动（平方衰减，比随机抖动更高级）

```gdscript
var _trauma: float = 0.0
var _shake_t: float = 0.0

func add_trauma(amount: float) -> void:
	_trauma = clampf(_trauma + amount, 0.0, 1.0)

func _apply_shake(delta: float) -> void:
	_trauma = maxf(_trauma - 1.7 * delta, 0.0)
	_shake_t += delta * 38.0
	var s := _trauma * _trauma
	if cam == null:
		return
	cam.h_offset = sin(_shake_t * 1.13) * 0.22 * s
	cam.v_offset = sin(_shake_t * 1.71 + 1.3) * 0.20 * s
	cam.rotation.z = sin(_shake_t * 0.90 + 0.5) * 0.03 * s
```

建议值：拾取 0.08；受击 0.45；撞墙 0.35；落地 0.22；胜利 0.15。在相机更新之后、每帧末尾调用 `_apply_shake(delta)`。

## 5. 极简干净 HUD（深色半透明胶囊 + 中文字体）

视觉规范：深色半透明底 `Color(0.05, 0.07, 0.11, 0.78)`、1px 强调色描边（alpha 0.5）、圆角 16、柔和投影；主文字 `Color(0.95, 0.98, 1.0)`，次要文字 `Color(0.68, 0.82, 0.95)`；数字用强调色；留边距 20–24px。

```gdscript
var ui_font: Font = null
var progress_label: Label = null
var timer_label: Label = null
var hint_label: Label = null
var accent: Color = Color(0.36, 0.84, 1.0)

func _make_pill(bg: Color, border: Color) -> PanelContainer:
	var panel := PanelContainer.new()
	panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(16)
	sb.content_margin_left = 20.0
	sb.content_margin_right = 20.0
	sb.content_margin_top = 12.0
	sb.content_margin_bottom = 12.0
	sb.shadow_color = Color(0.0, 0.0, 0.0, 0.28)
	sb.shadow_size = 10
	sb.shadow_offset = Vector2(0.0, 4.0)
	panel.add_theme_stylebox_override("panel", sb)
	return panel

func _make_label(text: String, size_px: int, color: Color, wrap: bool = false) -> Label:
	var lbl := Label.new()
	lbl.text = text
	lbl.add_theme_font_size_override("font_size", size_px)
	lbl.add_theme_color_override("font_color", color)
	lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	if wrap:
		lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	return lbl

func _build_hud(title: String) -> void:
	var layer := CanvasLayer.new()
	layer.name = "HUD"
	add_child(layer)
	var root := Control.new()
	root.name = "Root"
	root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	layer.add_child(root)
	if ResourceLoader.exists("res://assets/fonts/cjk.ttf"):
		var fres: Resource = load("res://assets/fonts/cjk.ttf")
		if fres is Font:
			ui_font = fres as Font
	if ui_font != null:
		var th := Theme.new()
		th.default_font = ui_font
		root.theme = th

	# 左上：标题 + 目标 + 进度
	var card := _make_pill(Color(0.05, 0.07, 0.11, 0.78), Color(accent.r, accent.g, accent.b, 0.5))
	card.position = Vector2(24.0, 22.0)
	root.add_child(card)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 4)
	v.mouse_filter = Control.MOUSE_FILTER_IGNORE
	card.add_child(v)
	v.add_child(_make_label(title, 26, Color(0.95, 0.98, 1.0)))
	v.add_child(_make_label("目标：收集全部星光并抵达终点", 15, Color(0.68, 0.82, 0.95)))
	progress_label = _make_label("0 / 6", 22, accent.lightened(0.25))
	v.add_child(progress_label)

	# 右上：计时 / 生命
	var stat := _make_pill(Color(0.05, 0.07, 0.11, 0.72), Color(1.0, 1.0, 1.0, 0.14))
	stat.set_anchors_preset(Control.PRESET_TOP_RIGHT)
	stat.offset_left = -230.0
	stat.offset_right = -24.0
	stat.offset_top = 22.0
	stat.offset_bottom = 86.0
	stat.grow_horizontal = Control.GROW_DIRECTION_BEGIN
	root.add_child(stat)
	timer_label = _make_label("剩余 60.0 秒", 22, Color(1.0, 0.92, 0.62))
	stat.add_child(timer_label)

	# 左下：操作提示
	var hint := _make_pill(Color(0.05, 0.07, 0.11, 0.72), Color(1.0, 1.0, 1.0, 0.14))
	hint.set_anchors_preset(Control.PRESET_BOTTOM_LEFT)
	hint.offset_left = 24.0
	hint.offset_right = 700.0
	hint.offset_top = -68.0
	hint.offset_bottom = -22.0
	hint.grow_vertical = Control.GROW_DIRECTION_BEGIN
	root.add_child(hint)
	hint.add_child(_make_label("WASD / 方向键 移动 · 鼠标拖动 旋转视角 · 空格 跳跃 · R 重新开始", 15, Color(0.9, 0.95, 1.0)))

	# 中下：临时提示（淡出）
	hint_label = _make_label("", 20, Color(1.0, 0.92, 0.55))
	hint_label.set_anchors_preset(Control.PRESET_CENTER_BOTTOM)
	hint_label.offset_left = -360.0
	hint_label.offset_right = 360.0
	hint_label.offset_top = -132.0
	hint_label.offset_bottom = -96.0
	hint_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	hint_label.modulate.a = 0.0
	root.add_child(hint_label)
```

- 操作提示必须写出**真实键位**（与代码一致）和 `R 重新开始`；玩法目标用一句话写清。
- 结算面板：`CenterContainer`（全屏）→ `PanelContainer` 胶囊（底 `Color(0.045, 0.065, 0.1, 0.94)`）→ 大标题（胜利 `Color(0.55, 1.0, 0.68)` / 失败 `Color(1.0, 0.55, 0.5)`，40px）+ 原因/统计（18px）+ 按钮 `重新开始（R）`（`focus_mode = FOCUS_NONE`，强调色底）。
- 所有控件 `mouse_filter = MOUSE_FILTER_IGNORE`，避免挡住 3D 输入。

## 6. 程序化音效接线（`AssetKit.make_procedural_sfx`）

可用音色：`"pickup"` 上行三音、`"jump"` 起跳上滑、`"hit"` 受击闷响、`"win"` 胜利琶音、`"lose"` 失败下行、`"engine"` 可循环引擎低鸣、`"click"` UI 轻点。

```gdscript
var _sfx_players: Dictionary = {}

func _build_audio() -> void:
	for kind in ["pickup", "jump", "hit", "win", "lose", "click", "engine"]:
		var ap := AudioStreamPlayer.new()
		ap.name = "Sfx_" + str(kind)
		ap.stream = AssetKit.make_procedural_sfx(str(kind))
		ap.volume_db = -5.0
		add_child(ap)
		_sfx_players[kind] = ap

func _play_sfx(kind: String, pitch_jitter: float = 0.06) -> void:
	var ap: AudioStreamPlayer = _sfx_players.get(kind)
	if ap == null:
		return
	ap.pitch_scale = 1.0 + randf_range(-pitch_jitter, pitch_jitter)
	ap.play()
```

- 引擎声循环：`engine` 是 `LOOP_FORWARD`，在开始游戏后 `play()`，每帧 `pitch_scale = 0.75 + speed_ratio * 0.85`、`volume_db = -16.0 + speed_ratio * 8.0`；结束/重开时继续循环即可。
- 连续拾取音调递升（连击感）：`ap.pitch_scale = 1.0 + minf(combo, 6) * 0.06`。
- 受击/撞击可同时用两个播放器避免互相打断（或接受打断，短音效影响很小）。
- 首次播放必须发生在用户输入之后（WebAudio 自动播放策略）。

## 7. 微手感清单（按优先级加）

1. **每一步都有反馈**：移动有动画/倾斜、拾取有音效+粒子+缩放+计数跳动、受击有震动+闪烁+击退、胜负有大字+音效。
2. **无敌闪烁**：受击后 `invuln = 1.4` 秒，`visual.visible = invuln <= 0.0 or int(invuln * 14.0) % 2 == 0`。
3. **击退**：受击时 `velocity = (player.position - enemy.position).normalized() * 9.0`（y=0）。
4. **目标脉冲**：下一个目标/检查点 `scale = 1.0 + sin(t * 4.0) * 0.05` 且自发光更亮；已完成的变暗/变绿。
5. **连击/倒计时压力**：最后 10 秒计时数字变红并每秒脉冲一次。
6. **胜负定格**：胜利播 `win` + 角色 `Cheer` 动画；失败播 `lose` + 轻微慢动作（可选 `Engine.time_scale = 0.35` 持续 0.4 秒后恢复，记得恢复为 1.0）。
