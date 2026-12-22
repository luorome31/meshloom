extends Node3D
## 圣殿遗迹寻宝 — Starter Kit（第三人称动作冒险）
## 玩法：收集 6 枚旋转金币 → 躲开巡逻的骷髅守卫 → 解锁并开启祭坛上的黄金宝箱。
## 操作：WASD 移动 · 空格 跳跃 · Shift 冲刺 · 鼠标拖动 视角 · 滚轮 缩放 · R 重开

const UI_FONT_PATH := "res://assets/fonts/cjk.ttf"
const MODEL_DIR := "res://assets/models/"

enum State { PLAYING, WON, LOST }

const BOUNDS := 13.2
const SPAWN := Vector3(0.0, 0.0, 7.4)
const CHEST_POS := Vector3(0.0, 0.1, -11.2)
const MOVE_SPEED := 6.2
const SPRINT_SPEED := 8.8
const ACCEL := 48.0
const DECEL := 36.0
const GRAVITY := 24.0
const JUMP_VELOCITY := 8.3
const COYOTE_TIME := 0.12
const JUMP_BUFFER := 0.12
const PLAYER_RADIUS := 0.38
const MAGNET_RADIUS := 3.2
const COLLECT_RADIUS := 0.95
const TOTAL_COINS := 6
const ACCENT := Color(1.0, 0.78, 0.32)

var state: State = State.PLAYING
var _time: float = 0.0
var elapsed: float = 0.0
var coins: int = 0
var lives: int = 3
var invuln: float = 0.0
var unlocked: bool = false
var hint_cd: float = 0.0

# 玩家
var player: CharacterBody3D = null
var player_visual: Node3D = null
var hero_ap: AnimationPlayer = null
var _anim_state: String = ""
var _anim_once: bool = false
var _vy: float = 0.0
var _coyote: float = 0.0
var _jump_buf: float = 0.0
var _space_down: bool = false
var _jumping: bool = false
var _knock: Vector3 = Vector3.ZERO
var _sprint_ratio: float = 0.0

# 相机
var cam_rig: Node3D = null
var cam_arm: SpringArm3D = null
var cam: Camera3D = null
var cam_yaw: float = -0.40
var cam_pitch: float = 0.40
var cam_dist: float = 6.6
var _dragging: bool = false
var _trauma: float = 0.0
var _shake_t: float = 0.0

# 世界对象
var pickups: Array = []
var enemies: Array = []
var torches: Array = []
var chest_node: Node3D = null
var chest_lid: Node3D = null
var chest_marker: Node3D = null
var chest_marker_mat: StandardMaterial3D = null
var chest_beam: MeshInstance3D = null
var chest_ring: MeshInstance3D = null
var chest_ring_mat: StandardMaterial3D = null
var chest_light: OmniLight3D = null

# 音效与 HUD
var _sfx_players: Dictionary = {}
var ui_font: Font = null
var objective_label: Label = null
var coins_label: Label = null
var hearts_bar: HeartBar = null
var timer_label: Label = null
var hint_label: Label = null
var _hint_tween: Tween = null
var damage_flash: ColorRect = null
var _flash_tween: Tween = null
var result_center: CenterContainer = null
var result_title: Label = null
var result_sub: Label = null
var result_stats: Label = null


class HeartBar extends Control:
	var hearts: int = 3
	var max_hearts: int = 3

	func _init(max_n: int = 3) -> void:
		max_hearts = max_n
		hearts = max_n
		custom_minimum_size = Vector2(float(max_n) * 36.0, 30.0)
		mouse_filter = Control.MOUSE_FILTER_IGNORE

	func set_hearts(n: int) -> void:
		hearts = clampi(n, 0, max_hearts)
		queue_redraw()

	func _draw() -> void:
		for i in range(max_hearts):
			var c := Vector2(15.0 + float(i) * 36.0, 15.0)
			if i < hearts:
				_draw_heart(c, 11.5, Color(1.0, 0.3, 0.36))
				_draw_heart(c + Vector2(-2.0, -2.5), 4.0, Color(1.0, 0.66, 0.66, 0.55))
			else:
				_draw_heart(c, 11.5, Color(1.0, 1.0, 1.0, 0.15))

	func _draw_heart(c: Vector2, s: float, col: Color) -> void:
		draw_circle(c + Vector2(-s * 0.48, -s * 0.22), s * 0.56, col)
		draw_circle(c + Vector2(s * 0.48, -s * 0.22), s * 0.56, col)
		draw_colored_polygon(PackedVector2Array([c + Vector2(-s * 0.98, 0.0), c + Vector2(s * 0.98, 0.0), c + Vector2(0.0, s * 1.02)]), col)


func _ready() -> void:
	AssetKit.setup_stylized_environment(self, "dungeon")
	_build_arena()
	_build_torches()
	_build_chest()
	_build_pickups()
	_build_enemies()
	_build_player()
	_build_camera()
	_build_audio()
	_build_hud()
	_reset_round()
	var title := str(ProjectSettings.get_setting("application/config/name", "圣殿遗迹寻宝"))
	HarnessBridge.set_game_title(title)
	if not HarnessBridge.ready_emitted.is_connected(_on_bridge_ready):
		HarnessBridge.ready_emitted.connect(_on_bridge_ready)


func _on_bridge_ready(_id: String) -> void:
	HarnessBridge.report_state({"state": "playing", "coins": coins, "lives": lives})


func _process(delta: float) -> void:
	_time += delta
	_update_ambient(delta)
	if state == State.PLAYING:
		elapsed += delta
		invuln = maxf(invuln - delta, 0.0)
		hint_cd = maxf(hint_cd - delta, 0.0)
		_update_pickups(delta)
		_check_chest()
		timer_label.text = "用时  " + _fmt_time(elapsed)
	_update_camera(delta, false)
	_apply_shake(delta)


func _physics_process(delta: float) -> void:
	if state != State.PLAYING:
		return
	_update_player(delta)
	_update_enemies(delta)
	_check_enemy_hits()


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_LEFT or mb.button_index == MOUSE_BUTTON_RIGHT:
			_dragging = mb.pressed
		elif mb.pressed and mb.button_index == MOUSE_BUTTON_WHEEL_UP:
			cam_dist = clampf(cam_dist - 0.5, 4.2, 10.0)
		elif mb.pressed and mb.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			cam_dist = clampf(cam_dist + 0.5, 4.2, 10.0)
	elif event is InputEventMouseMotion and _dragging:
		var mm := event as InputEventMouseMotion
		cam_yaw -= mm.relative.x * 0.006
		cam_pitch = clampf(cam_pitch + mm.relative.y * 0.004, 0.14, 1.15)
	elif event is InputEventKey:
		var ke := event as InputEventKey
		if ke.pressed and not ke.echo:
			if ke.keycode == KEY_R:
				_restart()


# ============================================================
# 材质 / 网格 / 碰撞工具
# ============================================================

func _make_mat(color: Color, roughness: float = 0.8, metallic: float = 0.05, emission_energy: float = 0.0, specular: float = 0.25) -> StandardMaterial3D:
	var mat := StandardMaterial3D.new()
	mat.albedo_color = color
	mat.roughness = roughness
	mat.metallic = metallic
	mat.metallic_specular = specular
	if emission_energy > 0.0:
		mat.emission_enabled = true
		mat.emission = color
		mat.emission_energy_multiplier = emission_energy
	return mat


func _add_mesh(parent: Node3D, mesh: Mesh, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO, scl: Vector3 = Vector3.ONE) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.position = pos
	mi.rotation = rot
	mi.scale = scl
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
	parent.add_child(mi)
	return mi


func _add_box(parent: Node3D, size: Vector3, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO, shadow: bool = true) -> MeshInstance3D:
	var m := BoxMesh.new()
	m.size = size
	var mi := _add_mesh(parent, m, pos, mat, rot)
	if not shadow:
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	return mi


func _add_cylinder(parent: Node3D, top_r: float, bottom_r: float, height: float, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO, segments: int = 20, shadow: bool = true) -> MeshInstance3D:
	var m := CylinderMesh.new()
	m.top_radius = top_r
	m.bottom_radius = bottom_r
	m.height = height
	m.radial_segments = segments
	m.rings = 1
	var mi := _add_mesh(parent, m, pos, mat, rot)
	if not shadow:
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	return mi


func _add_torus(parent: Node3D, inner_r: float, outer_r: float, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO, rings: int = 40, shadow: bool = false) -> MeshInstance3D:
	var m := TorusMesh.new()
	m.inner_radius = inner_r
	m.outer_radius = outer_r
	m.rings = rings
	m.ring_segments = 10
	var mi := _add_mesh(parent, m, pos, mat, rot)
	if not shadow:
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	return mi


func _add_sphere(parent: Node3D, radius: float, pos: Vector3, mat: Material, scl: Vector3 = Vector3.ONE) -> MeshInstance3D:
	var m := SphereMesh.new()
	m.radius = radius
	m.height = radius * 2.0
	m.radial_segments = 12
	m.rings = 6
	return _add_mesh(parent, m, pos, mat, Vector3.ZERO, scl)


func _add_static_box(center: Vector3, size: Vector3, layer: int = 1) -> StaticBody3D:
	var body := StaticBody3D.new()
	body.collision_layer = layer
	body.collision_mask = 0
	body.position = center
	add_child(body)
	var cs := CollisionShape3D.new()
	var shape := BoxShape3D.new()
	shape.size = size
	cs.shape = shape
	body.add_child(cs)
	return body


func _find_node(root: Node, target: String) -> Node:
	if root == null:
		return null
	if str(root.name) == target:
		return root
	for c in root.get_children():
		var r := _find_node(c, target)
		if r != null:
			return r
	return null


# ============================================================
# 场景搭建
# ============================================================

func _build_arena() -> void:
	# 外圈深色地面（避免镜头看到世界边缘空洞）
	var outer_mat := _make_mat(Color(0.065, 0.07, 0.09), 1.0, 0.0, 0.0, 0.08)
	_add_box(self, Vector3(160.0, 0.2, 160.0), Vector3(0.0, -0.24, 0.0), outer_mat, Vector3.ZERO, false)
	# 砖缝底色石板
	var grout_mat := _make_mat(Color(0.06, 0.065, 0.08), 0.98, 0.0, 0.0, 0.1)
	_add_box(self, Vector3(28.6, 0.14, 28.6), Vector3(0.0, -0.075, 0.0), grout_mat, Vector3.ZERO, false)

	# 10×10 石板地砖：细微色差 + 中轴与两翼图案
	var tile_cols: Array[Color] = [
		Color(0.24, 0.25, 0.29), Color(0.2, 0.21, 0.25), Color(0.27, 0.26, 0.29),
		Color(0.17, 0.18, 0.22), Color(0.29, 0.27, 0.27), Color(0.22, 0.23, 0.27),
	]
	var tile_mats: Array[StandardMaterial3D] = []
	for c in tile_cols:
		tile_mats.append(_make_mat(c, 0.92, 0.02, 0.0, 0.18))
	var rng := RandomNumberGenerator.new()
	rng.seed = 20261222
	for ix in range(10):
		for iz in range(10):
			var px := -12.6 + float(ix) * 2.8
			var pz := -12.6 + float(iz) * 2.8
			var idx := rng.randi_range(0, tile_mats.size() - 1)
			if ix == 4 or ix == 5:
				idx = 2
			elif (ix + iz) % 2 == 0:
				idx = 1
			_add_box(self, Vector3(2.72, 0.08, 2.72), Vector3(px, -0.04, pz), tile_mats[idx], Vector3.ZERO, false)

	# 中央石环徽记
	var emblem_mat := _make_mat(Color(0.31, 0.3, 0.34), 0.86, 0.04, 0.0, 0.22)
	var emblem_trim := _make_mat(Color(0.62, 0.47, 0.24), 0.5, 0.45, 0.1, 0.5)
	_add_cylinder(self, 3.15, 3.15, 0.016, Vector3(0.0, 0.008, 0.0), emblem_mat, Vector3.ZERO, 44, false)
	_add_torus(self, 2.72, 2.94, Vector3(0.0, 0.022, 0.0), emblem_trim, Vector3.ZERO, 48, false)
	_add_torus(self, 1.05, 1.18, Vector3(0.0, 0.022, 0.0), emblem_trim, Vector3.ZERO, 36, false)

	# 四周低矮石墙 + 金属压顶（碰撞放在第 2 层：阻挡玩家但不挡相机）
	var wall_mat := _make_mat(Color(0.23, 0.23, 0.28), 0.9, 0.03, 0.0, 0.2)
	var trim_mat := _make_mat(Color(0.5, 0.4, 0.25), 0.55, 0.35, 0.0, 0.45)
	var wall_h := 1.25
	var wall_t := 0.8
	var wall_len := 28.9
	for side in range(4):
		var horizontal := side < 2
		var sgn := -1.0 if side % 2 == 0 else 1.0
		if horizontal:
			_add_box(self, Vector3(wall_len, wall_h, wall_t), Vector3(0.0, wall_h * 0.5, 14.0 * sgn), wall_mat)
			_add_box(self, Vector3(wall_len + 0.24, 0.14, wall_t + 0.24), Vector3(0.0, wall_h + 0.07, 14.0 * sgn), trim_mat)
		else:
			_add_box(self, Vector3(wall_t, wall_h, wall_len), Vector3(14.0 * sgn, wall_h * 0.5, 0.0), wall_mat)
			_add_box(self, Vector3(wall_t + 0.24, 0.14, wall_len + 0.24), Vector3(14.0 * sgn, wall_h + 0.07, 0.0), trim_mat)
	_add_static_box(Vector3(0.0, 2.0, -14.0), Vector3(29.2, 4.0, 1.0), 2)
	_add_static_box(Vector3(0.0, 2.0, 14.0), Vector3(29.2, 4.0, 1.0), 2)
	_add_static_box(Vector3(-14.0, 2.0, 0.0), Vector3(1.0, 4.0, 29.2), 2)
	_add_static_box(Vector3(14.0, 2.0, 0.0), Vector3(1.0, 4.0, 29.2), 2)

	# 宏伟拱门（在低墙外侧，形成遗迹轮廓；南侧中间留空避免挡住出生点镜头）
	var arch_defs: Array = [
		{"pos": Vector3(0.0, 0.0, -14.55), "yaw": 0.0},
		{"pos": Vector3(14.55, 0.0, 0.0), "yaw": PI * 0.5},
		{"pos": Vector3(-14.55, 0.0, 0.0), "yaw": PI * 0.5},
		{"pos": Vector3(10.2, 0.0, 14.55), "yaw": 0.0},
		{"pos": Vector3(-10.2, 0.0, 14.55), "yaw": 0.0},
	]
	for ad in arch_defs:
		var arch := AssetKit.load_glb(MODEL_DIR + "dungeon_wall_arched.glb", 4.3, 0.0)
		if arch != null:
			arch.position = ad["pos"]
			arch.rotation.y = float(ad["yaw"])
			add_child(arch)

	# 石柱：四角 + 每边两根
	var pillar_spots: Array[Vector3] = [
		Vector3(-13.3, 0.0, -13.3), Vector3(13.3, 0.0, -13.3), Vector3(-13.3, 0.0, 13.3), Vector3(13.3, 0.0, 13.3),
		Vector3(-13.3, 0.0, -6.8), Vector3(-13.3, 0.0, 6.8), Vector3(13.3, 0.0, -6.8), Vector3(13.3, 0.0, 6.8),
		Vector3(-6.8, 0.0, -13.3), Vector3(6.8, 0.0, -13.3), Vector3(-6.8, 0.0, 13.3), Vector3(6.8, 0.0, 13.3),
	]
	for p in pillar_spots:
		var pillar := AssetKit.load_glb(MODEL_DIR + "dungeon_pillar.glb", 3.8, 0.0)
		if pillar != null:
			pillar.position = p
			add_child(pillar)
		_add_static_box(p + Vector3(0.0, 1.9, 0.0), Vector3(0.92, 3.8, 0.92), 1)

	# 木桶与断柱（场内障碍物，通道保持 ≥ 2.5m）
	var barrel_spots: Array[Vector3] = [
		Vector3(-9.9, 0.0, -8.9), Vector3(10.2, 0.0, 4.0), Vector3(-3.1, 0.0, -12.7), Vector3(11.2, 0.0, 9.2),
	]
	for b in barrel_spots:
		var barrel := AssetKit.load_glb(MODEL_DIR + "dungeon_barrel.glb", 1.25, float(int(b.x * 37.0)) * 0.3)
		if barrel != null:
			barrel.position = b
			add_child(barrel)
		_add_static_box(b + Vector3(0.0, 0.62, 0.0), Vector3(1.05, 1.25, 1.05), 1)

	var stub_spots: Array[Vector3] = [Vector3(-8.7, 0.0, 0.4), Vector3(8.4, 0.0, -2.6)]
	for s in stub_spots:
		var stub := AssetKit.load_glb(MODEL_DIR + "dungeon_pillar.glb", 1.9, 0.6)
		if stub != null:
			stub.position = s
			add_child(stub)
		_add_static_box(s + Vector3(0.0, 0.95, 0.0), Vector3(0.86, 1.9, 0.86), 1)


func _build_torches() -> void:
	var flame_mat := _make_mat(Color(1.0, 0.56, 0.16), 0.4, 0.0, 2.6, 0.2)
	var core_mat := _make_mat(Color(1.0, 0.9, 0.55), 0.4, 0.0, 3.0, 0.2)
	var torch_spots: Array[Vector3] = [
		Vector3(-4.9, 0.0, -10.5), Vector3(4.9, 0.0, -10.5),
		Vector3(-11.5, 0.0, -4.6), Vector3(11.5, 0.0, -4.6),
		Vector3(-11.5, 0.0, 5.2), Vector3(11.5, 0.0, 5.2),
	]
	for i in range(torch_spots.size()):
		var pos: Vector3 = torch_spots[i]
		var model := AssetKit.load_glb(MODEL_DIR + "dungeon_torch.glb", 1.55, 0.0)
		if model != null:
			model.position = pos
			add_child(model)
		var flame := Node3D.new()
		flame.position = pos + Vector3(0.0, 1.4, 0.0)
		add_child(flame)
		_add_cylinder(flame, 0.0, 0.15, 0.44, Vector3(0.0, 0.2, 0.0), flame_mat, Vector3.ZERO, 6, false)
		_add_cylinder(flame, 0.0, 0.085, 0.3, Vector3(0.0, 0.13, 0.0), core_mat, Vector3.ZERO, 6, false)
		var light := OmniLight3D.new()
		light.name = "TorchLight"
		light.position = pos + Vector3(0.0, 2.0, 0.0)
		light.light_color = Color(1.0, 0.58, 0.26)
		light.light_energy = 1.3
		light.omni_range = 8.4
		light.omni_attenuation = 1.2
		light.shadow_enabled = false
		add_child(light)
		torches.append({"light": light, "flame": flame, "base": 1.3, "phase": float(i) * 1.7})


func _build_chest() -> void:
	# 祭坛石台
	var dais_mat := _make_mat(Color(0.42, 0.38, 0.36), 0.86, 0.05, 0.0, 0.25)
	_add_cylinder(self, 2.55, 2.75, 0.1, Vector3(CHEST_POS.x, 0.05, CHEST_POS.z), dais_mat, Vector3.ZERO, 36, false)
	_add_cylinder(self, 1.55, 1.7, 0.1, Vector3(CHEST_POS.x, 0.1, CHEST_POS.z), dais_mat, Vector3.ZERO, 28, false)

	chest_ring_mat = _make_mat(Color(1.0, 0.8, 0.34), 0.4, 0.3, 0.4, 0.4)
	chest_ring = _add_torus(self, 2.2, 2.38, Vector3(CHEST_POS.x, 0.13, CHEST_POS.z), chest_ring_mat, Vector3.ZERO, 44, false)

	# 宝箱本体（朝 +Z 面向玩家）
	chest_node = AssetKit.load_glb(MODEL_DIR + "dungeon_chest.glb", 1.38, 0.0)
	if chest_node != null:
		chest_node.position = Vector3(CHEST_POS.x, CHEST_POS.y + 0.04, CHEST_POS.z)
		add_child(chest_node)
		var lid := _find_node(chest_node, "chest_lid")
		if lid is Node3D:
			chest_lid = lid as Node3D

	# 悬浮菱形标记
	chest_marker_mat = _make_mat(Color(1.0, 0.78, 0.3), 0.3, 0.2, 0.9, 0.5)
	chest_marker = Node3D.new()
	chest_marker.position = Vector3(CHEST_POS.x, 3.5, CHEST_POS.z)
	add_child(chest_marker)
	_add_cylinder(chest_marker, 0.0, 0.44, 0.68, Vector3(0.0, 0.34, 0.0), chest_marker_mat, Vector3.ZERO, 4, false)
	_add_cylinder(chest_marker, 0.44, 0.0, 0.68, Vector3(0.0, -0.34, 0.0), chest_marker_mat, Vector3.ZERO, 4, false)

	# 解锁后的光柱
	var beam_mat := StandardMaterial3D.new()
	beam_mat.albedo_color = Color(1.0, 0.86, 0.42, 0.2)
	beam_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	beam_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	beam_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	beam_mat.emission_enabled = true
	beam_mat.emission = Color(1.0, 0.82, 0.4)
	beam_mat.emission_energy_multiplier = 1.2
	chest_beam = _add_cylinder(self, 0.42, 0.78, 7.0, Vector3(CHEST_POS.x, 3.6, CHEST_POS.z), beam_mat, Vector3.ZERO, 20, false)
	chest_beam.visible = false

	chest_light = OmniLight3D.new()
	chest_light.name = "ChestLight"
	chest_light.position = Vector3(CHEST_POS.x, 2.3, CHEST_POS.z + 0.8)
	chest_light.light_color = Color(1.0, 0.8, 0.42)
	chest_light.light_energy = 0.85
	chest_light.omni_range = 7.5
	chest_light.omni_attenuation = 1.2
	chest_light.shadow_enabled = false
	add_child(chest_light)


func _build_pickups() -> void:
	var spots: Array[Vector2] = [
		Vector2(0.0, 3.2), Vector2(-6.4, 4.6), Vector2(7.6, 2.6),
		Vector2(-7.8, -4.4), Vector2(8.2, -6.2), Vector2(0.0, -6.6),
	]
	var halo_mat := _make_mat(Color(1.0, 0.8, 0.32), 0.35, 0.3, 1.25, 0.5)
	for i in range(spots.size()):
		var sp: Vector2 = spots[i]
		var home := Vector3(sp.x, 1.05, sp.y)
		var node := Node3D.new()
		node.position = home
		add_child(node)
		var vis := Node3D.new()
		node.add_child(vis)
		var model := AssetKit.load_glb(MODEL_DIR + "dungeon_coin.glb", 0.2, 0.0)
		if model != null:
			var spin := Node3D.new()
			spin.rotation.x = PI * 0.5
			spin.position.y = -0.1
			vis.add_child(spin)
			spin.add_child(model)
		else:
			var orb_mat := _make_mat(Color(1.0, 0.8, 0.3), 0.3, 0.2, 1.5, 0.5)
			_add_sphere(vis, 0.24, Vector3.ZERO, orb_mat)
		# 底部金色光环（不随金币自转）
		var halo := _add_torus(node, 0.38, 0.43, Vector3(0.0, -0.08, 0.0), halo_mat, Vector3.ZERO, 24, false)
		pickups.append({"node": node, "vis": vis, "halo": halo, "home": home, "taken": false, "tween": null, "phase": float(i) * 1.1})


func _build_enemies() -> void:
	var defs: Array = [
		{"origin": Vector3(-5.5, 0.0, 1.2), "axis": Vector3(1.0, 0.0, 0.0), "range": 4.2, "speed": 2.3, "phase": 0.5},
		{"origin": Vector3(5.6, 0.0, -3.2), "axis": Vector3(0.0, 0.0, 1.0), "range": 3.8, "speed": 2.5, "phase": 2.2},
	]
	for d in defs:
		var node := Node3D.new()
		node.name = "Skeleton"
		node.position = d["origin"]
		add_child(node)
		var visual := Node3D.new()
		node.add_child(visual)
		var model := AssetKit.load_glb(MODEL_DIR + "skeleton_warrior.glb", 1.9, 0.0)
		var ap: AnimationPlayer = null
		if model != null:
			visual.add_child(model)
			ap = AssetKit.find_animation_player(model)
			if ap != null:
				AssetKit.play_best_anim(ap, ["run", "walk"], true)
				ap.speed_scale = 0.95
		enemies.append({"node": node, "visual": visual, "ap": ap, "origin": d["origin"], "axis": d["axis"], "range": d["range"], "speed": d["speed"], "phase": d["phase"], "phase0": d["phase"]})


func _build_player() -> void:
	player = CharacterBody3D.new()
	player.name = "Player"
	player.collision_layer = 1
	player.collision_mask = 3
	player.floor_snap_length = 0.3
	player.floor_max_angle = deg_to_rad(46.0)
	player.position = SPAWN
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
	var model := AssetKit.load_glb(MODEL_DIR + "knight.glb", 1.74, 0.0)
	if model != null:
		player_visual.add_child(model)
		hero_ap = AssetKit.find_animation_player(model)
	else:
		var fallback_mat := _make_mat(Color(0.6, 0.65, 0.78), 0.5, 0.4, 0.0, 0.5)
		_add_cylinder(player_visual, 0.28, 0.36, 1.5, Vector3(0.0, 0.8, 0.0), fallback_mat, Vector3.ZERO, 12)


func _build_camera() -> void:
	cam_rig = Node3D.new()
	cam_rig.name = "CameraRig"
	cam_rig.top_level = true
	add_child(cam_rig)
	cam_arm = SpringArm3D.new()
	cam_arm.name = "SpringArm"
	cam_arm.spring_length = cam_dist
	cam_arm.margin = 0.25
	var probe := SphereShape3D.new()
	probe.radius = 0.25
	cam_arm.shape = probe
	cam_arm.collision_mask = 1
	if player != null:
		cam_arm.add_excluded_object(player.get_rid())
	cam_rig.add_child(cam_arm)
	cam = Camera3D.new()
	cam.name = "Camera"
	cam.fov = 60.0
	cam.near = 0.1
	cam.far = 160.0
	cam_arm.add_child(cam)
	cam.current = true


func _build_audio() -> void:
	for kind in ["pickup", "jump", "hit", "win", "lose", "click"]:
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


# ============================================================
# 玩法逻辑
# ============================================================

func _input_dir() -> Vector3:
	var x := float(Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT)) - float(Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT))
	var z := float(Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP)) - float(Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN))
	if x == 0.0 and z == 0.0:
		return Vector3.ZERO
	var fwd := Vector3(-sin(cam_yaw), 0.0, -cos(cam_yaw))
	var right := Vector3(cos(cam_yaw), 0.0, -sin(cam_yaw))
	var dir := right * x + fwd * z
	return dir.normalized() if dir.length() > 1.0 else dir


func _update_player(delta: float) -> void:
	var dir := _input_dir()
	var sprinting := Input.is_key_pressed(KEY_SHIFT) and dir.length_squared() > 0.01
	var speed := SPRINT_SPEED if sprinting else MOVE_SPEED
	var target := dir * speed
	var cur := Vector3(player.velocity.x, 0.0, player.velocity.z)
	var rate := ACCEL if dir.length_squared() > 0.01 else DECEL
	cur = cur.move_toward(target, rate * delta)
	_knock = _knock.move_toward(Vector3.ZERO, 26.0 * delta)
	cur += _knock
	player.velocity.x = cur.x
	player.velocity.z = cur.z

	# 跳跃：土狼时间 + 跳跃缓冲 + 可变跳高
	var space_now := Input.is_key_pressed(KEY_SPACE)
	if player.is_on_floor():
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
		spawn_burst(player.position + Vector3(0.0, 0.08, 0.0), Color(0.86, 0.82, 0.72), 8, 2.2)
	if _jumping and not space_now and _vy > 2.6:
		_vy = 2.6
	player.velocity.y = _vy
	player.move_and_slide()
	player.position.x = clampf(player.position.x, -BOUNDS, BOUNDS)
	player.position.z = clampf(player.position.z, -BOUNDS, BOUNDS)
	if player.position.y < -4.0:
		player.position = Vector3(SPAWN.x, 0.3, SPAWN.z)
		player.velocity = Vector3.ZERO
		_vy = 0.0

	# 朝向与动画
	var moving := Vector3(player.velocity.x, 0.0, player.velocity.z).length()
	if dir.length_squared() > 0.01:
		player_visual.rotation.y = lerp_angle(player_visual.rotation.y, atan2(dir.x, dir.z), 1.0 - exp(-14.0 * delta))
	if not player.is_on_floor():
		_set_anim("jump", 0.0)
	elif moving > 0.6:
		_set_anim("run", moving)
	else:
		_set_anim("idle", 0.0)
	_sprint_ratio = clampf((moving - MOVE_SPEED) / (SPRINT_SPEED - MOVE_SPEED), 0.0, 1.0) if moving > MOVE_SPEED * 0.9 else 0.0

	# 无敌闪烁
	if invuln > 0.0:
		player_visual.visible = int(invuln * 14.0) % 2 == 0
	else:
		player_visual.visible = true


func _set_anim(state_name: String, moving_speed: float) -> void:
	if hero_ap == null or state_name == _anim_state:
		return
	_anim_state = state_name
	_anim_once = false
	match state_name:
		"idle":
			AssetKit.play_best_anim(hero_ap, ["idle"], true)
			hero_ap.speed_scale = 1.0
		"run":
			AssetKit.play_best_anim(hero_ap, ["run", "walk"], true)
			hero_ap.speed_scale = clampf(moving_speed / 5.6, 0.85, 1.65)
		"jump":
			AssetKit.play_best_anim(hero_ap, ["jump"], false)
			_anim_once = true
			hero_ap.speed_scale = 1.1
		"cheer":
			AssetKit.play_best_anim(hero_ap, ["cheer", "win", "victory"], true)
			hero_ap.speed_scale = 1.0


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


func _check_enemy_hits() -> void:
	if invuln > 0.0:
		return
	for e in enemies:
		var node: Node3D = e["node"]
		var dx := player.position.x - node.position.x
		var dz := player.position.z - node.position.z
		if dx * dx + dz * dz < 1.18 * 1.18 and absf(player.position.y - node.position.y) < 1.6:
			_hurt_player(node.position)
			break


func _hurt_player(enemy_pos: Vector3) -> void:
	if invuln > 0.0 or state != State.PLAYING:
		return
	lives -= 1
	invuln = 1.6
	var away := player.position - enemy_pos
	away.y = 0.0
	if away.length() < 0.05:
		away = Vector3(0.0, 0.0, 1.0)
	_knock = away.normalized() * 10.5
	_vy = 3.4
	add_trauma(0.45)
	_play_sfx("hit")
	spawn_burst(player.position + Vector3(0.0, 1.0, 0.0), Color(1.0, 0.35, 0.3), 18, 5.2)
	hearts_bar.set_hearts(lives)
	_pop_hud_label(hearts_bar)
	_flash_damage()
	if lives <= 0:
		_finish(false)
	else:
		HarnessBridge.report_state({"state": "playing", "coins": coins, "lives": lives})


func _flash_damage() -> void:
	if damage_flash == null:
		return
	if _flash_tween != null and _flash_tween.is_valid():
		_flash_tween.kill()
	damage_flash.color = Color(1.0, 0.16, 0.12, 0.34)
	_flash_tween = create_tween()
	_flash_tween.tween_property(damage_flash, "color:a", 0.0, 0.45).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)


func _update_pickups(delta: float) -> void:
	var focus := player.position + Vector3(0.0, 1.0, 0.0)
	for p in pickups:
		if bool(p["taken"]):
			continue
		var node: Node3D = p["node"]
		var to := focus - node.position
		var dist := to.length()
		if dist < MAGNET_RADIUS:
			var pull := 7.0 + (1.0 - dist / MAGNET_RADIUS) * 16.0
			node.position += to.normalized() * minf(pull * delta, dist)
			dist = (focus - node.position).length()
		if dist < COLLECT_RADIUS:
			_collect(p)


func _collect(p: Dictionary) -> void:
	p["taken"] = true
	var node: Node3D = p["node"]
	var vis: Node3D = p["vis"]
	var pos := node.global_position
	spawn_burst(pos, Color(1.0, 0.82, 0.32), 22, 5.0)
	_play_sfx("pickup")
	add_trauma(0.08)
	coins += 1
	coins_label.text = "金币  %d / %d" % [coins, TOTAL_COINS]
	_pop_hud_label(coins_label)
	var tw := create_tween()
	tw.set_parallel(true)
	tw.tween_property(vis, "scale", Vector3(1.5, 1.5, 1.5), 0.08).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)
	tw.tween_property(vis, "position:y", 0.9, 0.26).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)
	tw.chain().tween_property(vis, "scale", Vector3.ZERO, 0.16).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_IN)
	tw.chain().tween_callback(func() -> void: node.visible = false)
	p["tween"] = tw

	if coins >= TOTAL_COINS and not unlocked:
		unlocked = true
		_set_hint("全部金币集齐！前往祭坛开启宝箱", 2.8)
		_play_sfx("win", 0.0)
		chest_marker_mat.albedo_color = Color(0.6, 1.0, 0.62)
		chest_marker_mat.emission = Color(0.5, 1.0, 0.55)
		chest_marker_mat.emission_energy_multiplier = 2.3
		chest_beam.visible = true
		chest_light.light_color = Color(0.62, 1.0, 0.68)
		chest_light.light_energy = 1.8
		chest_ring_mat.albedo_color = Color(0.55, 1.0, 0.62)
		chest_ring_mat.emission = Color(0.45, 1.0, 0.55)
		chest_ring_mat.emission_energy_multiplier = 1.4
		spawn_burst(Vector3(CHEST_POS.x, 1.6, CHEST_POS.z), Color(1.0, 0.86, 0.4), 32, 5.4)
		add_trauma(0.12)
		objective_label.text = "宝箱已解锁！前往祭坛开启宝箱"
	HarnessBridge.report_state({"state": "playing", "coins": coins, "lives": lives})


func _check_chest() -> void:
	var dx := player.position.x - CHEST_POS.x
	var dz := player.position.z - CHEST_POS.z
	var d := sqrt(dx * dx + dz * dz)
	if unlocked:
		if d < 2.35:
			_finish(true)
	else:
		if d < 2.5 and hint_cd <= 0.0:
			hint_cd = 2.8
			_set_hint("宝箱紧锁：还需要 %d 枚金币" % (TOTAL_COINS - coins), 1.8)


func _finish(won: bool) -> void:
	if state != State.PLAYING:
		return
	state = State.WON if won else State.LOST
	player.velocity = Vector3.ZERO
	_knock = Vector3.ZERO
	_vy = 0.0
	_sprint_ratio = 0.0
	player_visual.visible = true
	if _hint_tween != null and _hint_tween.is_valid():
		_hint_tween.kill()
	hint_label.modulate.a = 0.0
	add_trauma(0.18)
	spawn_burst(Vector3(CHEST_POS.x, 1.5, CHEST_POS.z), Color(1.0, 0.86, 0.35), 44, 6.6)
	spawn_burst(Vector3(CHEST_POS.x, 2.0, CHEST_POS.z), Color(1.0, 0.96, 0.72), 26, 4.4)
	if won:
		_play_sfx("win", 0.0)
		if chest_lid != null:
			var tw := create_tween()
			tw.tween_property(chest_lid, "rotation:x", -1.12, 0.55).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)
		if chest_node != null:
			var tw2 := create_tween()
			tw2.tween_property(chest_node, "scale", Vector3(1.14, 1.14, 1.14), 0.14).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)
			tw2.tween_property(chest_node, "scale", Vector3.ONE, 0.26).set_trans(Tween.TRANS_SINE).set_ease(Tween.EASE_IN_OUT)
		_set_anim("cheer", 0.0)
		var to_chest := Vector3(CHEST_POS.x - player.position.x, 0.0, CHEST_POS.z - player.position.z)
		if to_chest.length() > 0.1:
			player_visual.rotation.y = atan2(to_chest.x, to_chest.z)
		objective_label.text = "宝箱已开启！寻宝成功"
		_show_result(true, "你开启了圣殿祭坛的黄金宝箱", "金币 %d / %d   ·   用时 %s   ·   剩余生命 %d" % [coins, TOTAL_COINS, _fmt_time(elapsed), lives])
		HarnessBridge.report_state({"state": "won", "coins": coins, "lives": lives, "time": snappedf(elapsed, 0.1)})
	else:
		_play_sfx("lose", 0.0)
		objective_label.text = "被骷髅守卫击倒了…按 R 重新挑战"
		_show_result(false, "被巡逻的骷髅守卫击倒了", "金币 %d / %d   ·   用时 %s" % [coins, TOTAL_COINS, _fmt_time(elapsed)])
		HarnessBridge.report_state({"state": "lost", "coins": coins, "lives": 0})


func _restart() -> void:
	_reset_round()
	_play_sfx("click")


func _reset_round() -> void:
	state = State.PLAYING
	elapsed = 0.0
	coins = 0
	lives = 3
	invuln = 0.0
	unlocked = false
	hint_cd = 0.0
	_knock = Vector3.ZERO
	_vy = 0.0
	_coyote = 0.0
	_jump_buf = 0.0
	_space_down = false
	_jumping = false
	_sprint_ratio = 0.0
	_trauma = 0.0
	_shake_t = 0.0
	player.position = SPAWN
	player.velocity = Vector3.ZERO
	player_visual.rotation.y = 0.28
	player_visual.visible = true
	player_visual.scale = Vector3.ONE
	_anim_state = ""
	_anim_once = false
	_set_anim("idle", 0.0)

	for p in pickups:
		var tw: Tween = p.get("tween")
		if tw != null and tw.is_valid():
			tw.kill()
		p["tween"] = null
		p["taken"] = false
		var node: Node3D = p["node"]
		node.visible = true
		node.position = p["home"]
		var vis: Node3D = p["vis"]
		vis.scale = Vector3.ONE
		vis.position = Vector3.ZERO

	for e in enemies:
		e["phase"] = float(e["phase0"])
		(e["node"] as Node3D).position = e["origin"]
		(e["visual"] as Node3D).rotation.y = PI

	if chest_lid != null:
		chest_lid.rotation.x = 0.0
	if chest_node != null:
		chest_node.scale = Vector3.ONE
	chest_marker_mat.albedo_color = Color(1.0, 0.78, 0.3)
	chest_marker_mat.emission = Color(1.0, 0.78, 0.3)
	chest_marker_mat.emission_energy_multiplier = 0.9
	chest_beam.visible = false
	chest_ring.scale = Vector3.ONE
	chest_ring_mat.albedo_color = Color(1.0, 0.8, 0.34)
	chest_ring_mat.emission = Color(1.0, 0.8, 0.34)
	chest_ring_mat.emission_energy_multiplier = 0.4
	chest_light.light_color = Color(1.0, 0.8, 0.42)
	chest_light.light_energy = 0.85

	cam_yaw = -0.40
	cam_pitch = 0.40
	cam_dist = 6.6
	_update_camera(1.0, true)

	objective_label.text = "收集全部 6 枚金币，解锁并开启祭坛宝箱"
	coins_label.text = "金币  0 / %d" % TOTAL_COINS
	coins_label.scale = Vector2.ONE
	hearts_bar.set_hearts(lives)
	hearts_bar.scale = Vector2.ONE
	timer_label.text = "用时  00:00.0"
	result_center.visible = false
	hint_label.modulate.a = 0.0
	damage_flash.color = Color(1.0, 0.16, 0.12, 0.0)
	HarnessBridge.report_state({"state": "playing", "coins": 0, "lives": lives})


func _update_ambient(delta: float) -> void:
	for t in torches:
		var phase: float = t["phase"]
		var f := 0.86 + 0.14 * sin(_time * 11.0 + phase) + 0.07 * sin(_time * 23.0 + phase * 1.7)
		var light: OmniLight3D = t["light"]
		light.light_energy = float(t["base"]) * f
		var flame: Node3D = t["flame"]
		flame.scale = Vector3(1.0, 0.88 + 0.2 * sin(_time * 13.0 + phase), 1.0)
		flame.rotation.y = _time * 2.0 + phase

	for p in pickups:
		if bool(p["taken"]):
			continue
		var vis: Node3D = p["vis"]
		var phase2: float = p["phase"]
		vis.position.y = sin(_time * 2.4 + phase2) * 0.12
		vis.rotation.y += delta * 2.4
		var halo: MeshInstance3D = p["halo"]
		var hs := 1.0 + 0.1 * sin(_time * 4.0 + phase2)
		halo.scale = Vector3(hs, 1.0, hs)

	if chest_marker != null:
		chest_marker.rotation.y += delta * (1.9 if unlocked else 0.9)
		chest_marker.position.y = 3.9 + sin(_time * 2.2) * 0.14
	if unlocked:
		var pulse := 0.5 + 0.5 * sin(_time * 5.0)
		chest_marker_mat.emission_energy_multiplier = 2.0 + pulse * 0.9
		chest_ring.scale = Vector3.ONE * (1.0 + 0.06 * sin(_time * 4.0))
		chest_ring_mat.emission_energy_multiplier = 1.2 + pulse * 0.8
		if chest_beam != null:
			var bs := 1.0 + 0.1 * sin(_time * 5.0)
			chest_beam.scale = Vector3(bs, 1.0, bs)


func _update_camera(delta: float, snap: bool) -> void:
	if cam_rig == null or player == null:
		return
	var focus := player.position + Vector3(0.0, 1.4, 0.0)
	if snap:
		cam_rig.global_position = focus
	else:
		cam_rig.global_position = cam_rig.global_position.lerp(focus, 1.0 - exp(-10.0 * delta))
	cam_rig.rotation = Vector3(-cam_pitch, cam_yaw, 0.0)
	var want_len := cam_dist * (1.0 + _sprint_ratio * 0.1)
	if snap:
		cam_arm.spring_length = want_len
	else:
		cam_arm.spring_length = lerpf(cam_arm.spring_length, want_len, 1.0 - exp(-6.0 * delta))
	var want_fov := 60.0 + _sprint_ratio * 5.0
	if snap:
		cam.fov = want_fov
	else:
		cam.fov = lerpf(cam.fov, want_fov, 1.0 - exp(-4.0 * delta))


func add_trauma(amount: float) -> void:
	_trauma = clampf(_trauma + amount, 0.0, 1.0)


func _apply_shake(delta: float) -> void:
	_trauma = maxf(_trauma - 1.7 * delta, 0.0)
	_shake_t += delta * 38.0
	var s := _trauma * _trauma
	if cam == null:
		return
	cam.h_offset = sin(_shake_t * 1.13) * 0.22 * s
	cam.v_offset = sin(_shake_t * 1.71 + 1.3) * 0.2 * s
	cam.rotation.z = sin(_shake_t * 0.9 + 0.5) * 0.03 * s


func spawn_burst(pos: Vector3, color: Color, amount: int = 20, speed: float = 4.6) -> void:
	var p := CPUParticles3D.new()
	p.amount = clampi(amount, 6, 48)
	p.lifetime = 0.55
	p.one_shot = true
	p.explosiveness = 0.92
	p.randomness = 0.4
	p.local_coords = false
	p.direction = Vector3.UP
	p.spread = 180.0
	p.initial_velocity_min = speed * 0.45
	p.initial_velocity_max = speed
	p.gravity = Vector3(0.0, -10.0, 0.0)
	p.damping_min = 1.0
	p.damping_max = 2.0
	p.scale_amount_min = 0.5
	p.scale_amount_max = 1.0
	p.color = color
	var mesh := SphereMesh.new()
	mesh.radius = 0.065
	mesh.height = 0.13
	mesh.radial_segments = 6
	mesh.rings = 3
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = color
	mat.emission_enabled = true
	mat.emission = color
	mat.emission_energy_multiplier = 2.0
	mesh.material = mat
	p.mesh = mesh
	p.position = pos
	add_child(p)
	p.emitting = true
	get_tree().create_timer(1.3).timeout.connect(p.queue_free)


# ============================================================
# HUD
# ============================================================

func _load_ui_font() -> Font:
	if ResourceLoader.exists(UI_FONT_PATH):
		var res: Resource = load(UI_FONT_PATH)
		if res is Font:
			return res as Font
	return null


func _make_pill(bg: Color, border: Color, radius: int = 16, pad_x: float = 20.0, pad_y: float = 12.0) -> PanelContainer:
	var panel := PanelContainer.new()
	panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(radius)
	sb.content_margin_left = pad_x
	sb.content_margin_right = pad_x
	sb.content_margin_top = pad_y
	sb.content_margin_bottom = pad_y
	sb.shadow_color = Color(0.0, 0.0, 0.0, 0.3)
	sb.shadow_size = 10
	sb.shadow_offset = Vector2(0.0, 4.0)
	panel.add_theme_stylebox_override("panel", sb)
	return panel


func _make_label(text: String, size_px: int, color: Color) -> Label:
	var lbl := Label.new()
	lbl.text = text
	lbl.add_theme_font_size_override("font_size", size_px)
	lbl.add_theme_color_override("font_color", color)
	lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	return lbl


func _pop_hud_label(lbl: Control) -> void:
	if lbl == null:
		return
	lbl.pivot_offset = lbl.size * 0.5
	lbl.scale = Vector2(1.22, 1.22)
	var tw := create_tween()
	tw.tween_property(lbl, "scale", Vector2.ONE, 0.22).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)


func _set_hint(text: String, duration: float = 1.6) -> void:
	if hint_label == null:
		return
	hint_label.text = text
	hint_label.modulate.a = 1.0
	if _hint_tween != null and _hint_tween.is_valid():
		_hint_tween.kill()
	_hint_tween = create_tween()
	_hint_tween.tween_interval(duration)
	_hint_tween.tween_property(hint_label, "modulate:a", 0.0, 0.45)


func _fmt_time(t: float) -> String:
	var m := int(t) / 60
	var s := t - float(m * 60)
	return "%02d:%04.1f" % [m, s]


func _build_hud() -> void:
	var layer := CanvasLayer.new()
	layer.name = "HUD"
	add_child(layer)
	var root := Control.new()
	root.name = "Root"
	root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	layer.add_child(root)
	ui_font = _load_ui_font()
	if ui_font != null:
		var th := Theme.new()
		th.default_font = ui_font
		root.theme = th

	# 受击红色闪烁
	damage_flash = ColorRect.new()
	damage_flash.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	damage_flash.color = Color(1.0, 0.16, 0.12, 0.0)
	damage_flash.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(damage_flash)

	# 左上：标题 + 目标 + 金币 + 生命
	var card := _make_pill(Color(0.05, 0.06, 0.1, 0.8), Color(ACCENT.r, ACCENT.g, ACCENT.b, 0.5))
	card.position = Vector2(24.0, 22.0)
	root.add_child(card)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 6)
	v.mouse_filter = Control.MOUSE_FILTER_IGNORE
	card.add_child(v)
	v.add_child(_make_label("圣殿遗迹寻宝", 25, Color(1.0, 0.96, 0.9)))
	objective_label = _make_label("收集全部 6 枚金币，解锁并开启祭坛宝箱", 15, Color(0.78, 0.82, 0.92))
	v.add_child(objective_label)
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 22)
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	v.add_child(row)
	coins_label = _make_label("金币  0 / 6", 21, Color(1.0, 0.84, 0.4))
	row.add_child(coins_label)
	hearts_bar = HeartBar.new(3)
	hearts_bar.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	row.add_child(hearts_bar)

	# 右上：计时
	var stat := _make_pill(Color(0.05, 0.06, 0.1, 0.74), Color(1.0, 1.0, 1.0, 0.14), 16, 18.0, 10.0)
	stat.set_anchors_preset(Control.PRESET_TOP_RIGHT)
	stat.offset_left = -186.0
	stat.offset_right = -24.0
	stat.offset_top = 22.0
	stat.offset_bottom = 66.0
	stat.grow_horizontal = Control.GROW_DIRECTION_BEGIN
	root.add_child(stat)
	timer_label = _make_label("用时  00:00.0", 18, Color(1.0, 0.92, 0.7))
	timer_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	stat.add_child(timer_label)

	# 中下：事件提示
	var hint_band := CenterContainer.new()
	hint_band.set_anchors_preset(Control.PRESET_BOTTOM_WIDE)
	hint_band.offset_top = -134.0
	hint_band.offset_bottom = -94.0
	hint_band.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(hint_band)
	hint_label = _make_label("", 21, Color(1.0, 0.9, 0.58))
	hint_label.add_theme_color_override("font_outline_color", Color(0.02, 0.03, 0.06, 0.85))
	hint_label.add_theme_constant_override("outline_size", 6)
	hint_label.modulate.a = 0.0
	hint_band.add_child(hint_label)

	# 底部居中：操作提示
	var bottom_band := CenterContainer.new()
	bottom_band.set_anchors_preset(Control.PRESET_BOTTOM_WIDE)
	bottom_band.offset_top = -72.0
	bottom_band.offset_bottom = -20.0
	bottom_band.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(bottom_band)
	var hint_pill := _make_pill(Color(0.05, 0.06, 0.1, 0.74), Color(1.0, 1.0, 1.0, 0.14), 16, 20.0, 9.0)
	bottom_band.add_child(hint_pill)
	hint_pill.add_child(_make_label("WASD 移动  ·  空格 跳跃  ·  Shift 冲刺  ·  鼠标拖动 旋转视角  ·  滚轮 缩放  ·  R 重开", 15, Color(0.92, 0.95, 1.0)))

	# 结算面板
	result_center = CenterContainer.new()
	result_center.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	result_center.mouse_filter = Control.MOUSE_FILTER_IGNORE
	result_center.visible = false
	root.add_child(result_center)
	var rcard := _make_pill(Color(0.04, 0.055, 0.09, 0.94), Color(ACCENT.r, ACCENT.g, ACCENT.b, 0.6), 22, 46.0, 30.0)
	rcard.mouse_filter = Control.MOUSE_FILTER_STOP
	result_center.add_child(rcard)
	var rv := VBoxContainer.new()
	rv.add_theme_constant_override("separation", 12)
	rv.alignment = BoxContainer.ALIGNMENT_CENTER
	rcard.add_child(rv)
	result_title = _make_label("寻宝成功！", 42, Color(0.55, 1.0, 0.68))
	result_title.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	rv.add_child(result_title)
	result_sub = _make_label("", 19, Color(0.88, 0.93, 1.0))
	result_sub.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	rv.add_child(result_sub)
	result_stats = _make_label("", 16, Color(0.72, 0.82, 0.95))
	result_stats.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	rv.add_child(result_stats)
	var btn := Button.new()
	btn.text = "重新开始（R）"
	btn.focus_mode = Control.FOCUS_NONE
	btn.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
	btn.add_theme_font_size_override("font_size", 20)
	btn.add_theme_color_override("font_color", Color(0.05, 0.07, 0.1))
	btn.add_theme_color_override("font_hover_color", Color(0.05, 0.07, 0.1))
	btn.add_theme_color_override("font_pressed_color", Color(0.05, 0.07, 0.1))
	for st_name in ["normal", "hover", "pressed"]:
		var sb := StyleBoxFlat.new()
		sb.bg_color = ACCENT.lightened(0.12) if st_name == "normal" else ACCENT.lightened(0.28)
		sb.set_corner_radius_all(12)
		sb.content_margin_left = 30.0
		sb.content_margin_right = 30.0
		sb.content_margin_top = 11.0
		sb.content_margin_bottom = 11.0
		btn.add_theme_stylebox_override(st_name, sb)
	btn.pressed.connect(_restart)
	rv.add_child(btn)


func _show_result(won: bool, sub: String, stats: String) -> void:
	result_title.text = "寻宝成功！" if won else "冒险失败"
	result_title.add_theme_color_override("font_color", Color(0.55, 1.0, 0.68) if won else Color(1.0, 0.55, 0.5))
	result_sub.text = sub
	result_stats.text = stats
	result_center.visible = true
