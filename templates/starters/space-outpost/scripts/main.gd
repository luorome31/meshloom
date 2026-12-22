extends Node3D
## 星际前哨柴犬大冒险 — Starter Kit（低重力 3D 平台探索）
## 玩法：操控柴犬在低重力月球上跳跃，收集 5 枚能量核 → 登上起降坪上的挑战者号飞船。
## 操作：WASD 移动 · 空格 跳跃 · 鼠标拖动 视角 · 滚轮 缩放 · R 重开

const UI_FONT_PATH := "res://assets/fonts/cjk.ttf"
const MODEL_DIR := "res://assets/models/"

enum State { PLAYING, WON }

const BOUNDS := 20.5
const SPAWN := Vector3(0.8, 0.05, 9.5)
const GRAVITY := 11.0
const JUMP_VELOCITY := 7.6
const JUMP_CUT_SPEED := 2.8
const TERMINAL_FALL := -20.0
const MOVE_SPEED := 5.6
const ACCEL_GROUND := 42.0
const ACCEL_AIR := 22.0
const DECEL_GROUND := 34.0
const COYOTE_TIME := 0.14
const JUMP_BUFFER := 0.14
const PLAYER_RADIUS := 0.4
const TOTAL_CRYSTALS := 5
const COLLECT_RADIUS := 1.35
const PAD_POS := Vector3(0.0, 0.0, -12.5)
const PAD_HEIGHT := 2.5
const PAD_HALF := 4.5
const SHIP_POS := Vector3(0.0, 2.44, -12.5)
const BOARD_RADIUS := 4.1
const ACCENT := Color(0.36, 0.9, 1.0)
const OK_COLOR := Color(0.5, 1.0, 0.74)

var state: State = State.PLAYING
var _time: float = 0.0
var elapsed: float = 0.0
var crystals: int = 0
var ship_unlocked: bool = false
var hint_cd: float = 0.0

# 玩家
var player: CharacterBody3D = null
var player_visual: Node3D = null
var hero_ap: AnimationPlayer = null
var _anim_state: String = ""
var _vy: float = 0.0
var _coyote: float = 0.0
var _jump_buf: float = 0.0
var _space_down: bool = false
var _jumping: bool = false
var _was_on_floor: bool = true
var _fall_speed: float = 0.0
var _move_ratio: float = 0.0

# 相机
var cam_rig: Node3D = null
var cam_arm: SpringArm3D = null
var cam: Camera3D = null
var cam_yaw: float = 0.0
var cam_pitch: float = 0.26
var cam_dist: float = 6.4
var _dragging: bool = false
var _trauma: float = 0.0
var _shake_t: float = 0.0

# 世界对象
var crystal_list: Array = []
var floaters: Array = []
var mech_ap: AnimationPlayer = null
var mech_ring: MeshInstance3D = null
var mech_ring_mat: StandardMaterial3D = null
var ship_node: Node3D = null
var ship_marker: Node3D = null
var ship_marker_mat: StandardMaterial3D = null
var ship_beam: MeshInstance3D = null
var ship_beam_mat: StandardMaterial3D = null
var beacon_ring: MeshInstance3D = null
var beacon_ring_mat: StandardMaterial3D = null
var ship_light: OmniLight3D = null

# 音效与 HUD
var _sfx_players: Dictionary = {}
var ui_font: Font = null
var objective_label: Label = null
var crystals_label: Label = null
var ship_label: Label = null
var timer_label: Label = null
var hint_label: Label = null
var _hint_tween: Tween = null
var result_center: CenterContainer = null
var result_title: Label = null
var result_sub: Label = null
var result_stats: Label = null


func _ready() -> void:
	AssetKit.setup_stylized_environment(self, "space")
	_build_sky()
	_build_ground()
	_build_base()
	_build_pad()
	_build_mech()
	_build_platforms()
	_build_crystals()
	_build_player()
	_build_camera()
	_build_audio()
	_build_hud()
	_reset_round()
	var title := str(ProjectSettings.get_setting("application/config/name", "星际前哨柴犬大冒险"))
	HarnessBridge.set_game_title(title)
	if not HarnessBridge.ready_emitted.is_connected(_on_bridge_ready):
		HarnessBridge.ready_emitted.connect(_on_bridge_ready)


func _on_bridge_ready(_id: String) -> void:
	HarnessBridge.report_state({"state": "playing", "crystals": crystals})


func _process(delta: float) -> void:
	_time += delta
	_update_ambient(delta)
	if state == State.PLAYING:
		elapsed += delta
		hint_cd = maxf(hint_cd - delta, 0.0)
		_update_crystals()
		_check_boarding()
		timer_label.text = "用时  " + _fmt_time(elapsed)
	_update_camera(delta, false)
	_apply_shake(delta)


func _physics_process(delta: float) -> void:
	if state != State.PLAYING:
		return
	_update_player(delta)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_LEFT or mb.button_index == MOUSE_BUTTON_RIGHT:
			_dragging = mb.pressed
		elif mb.pressed and mb.button_index == MOUSE_BUTTON_WHEEL_UP:
			cam_dist = clampf(cam_dist - 0.5, 4.4, 12.0)
		elif mb.pressed and mb.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			cam_dist = clampf(cam_dist + 0.5, 4.4, 12.0)
	elif event is InputEventMouseMotion and _dragging:
		var mm := event as InputEventMouseMotion
		cam_yaw -= mm.relative.x * 0.006
		cam_pitch = clampf(cam_pitch + mm.relative.y * 0.004, 0.1, 1.2)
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


func _add_sphere(parent: Node3D, radius: float, pos: Vector3, mat: Material, scl: Vector3 = Vector3.ONE, segments: int = 12) -> MeshInstance3D:
	var m := SphereMesh.new()
	m.radius = radius
	m.height = radius * 2.0
	m.radial_segments = segments
	m.rings = maxi(segments / 2, 4)
	return _add_mesh(parent, m, pos, mat, Vector3.ZERO, scl)


func _add_static_box(center: Vector3, size: Vector3, layer: int = 1, rot: Vector3 = Vector3.ZERO) -> StaticBody3D:
	var body := StaticBody3D.new()
	body.collision_layer = layer
	body.collision_mask = 0
	body.position = center
	body.rotation = rot
	add_child(body)
	var cs := CollisionShape3D.new()
	var shape := BoxShape3D.new()
	shape.size = size
	cs.shape = shape
	body.add_child(cs)
	return body


# ============================================================
# 场景搭建：星空 / 月面
# ============================================================

func _build_sky() -> void:
	# 星星（三个色温批次）
	var star_cols: Array[Color] = [Color(1.0, 1.0, 1.0), Color(0.72, 0.84, 1.0), Color(1.0, 0.9, 0.76)]
	var star_mats: Array[StandardMaterial3D] = []
	for c in star_cols:
		var sm := StandardMaterial3D.new()
		sm.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		sm.albedo_color = c
		sm.disable_fog = true
		star_mats.append(sm)
	var rng := RandomNumberGenerator.new()
	rng.seed = 9917
	for i in range(120):
		var y := rng.randf_range(0.06, 1.0)
		var ang := rng.randf_range(0.0, TAU)
		var rr := sqrt(maxf(1.0 - y * y, 0.0))
		var dir := Vector3(cos(ang) * rr, y, sin(ang) * rr)
		var rad := rng.randf_range(0.45, 1.1)
		var star := _add_sphere(self, rad, dir * 132.0, star_mats[rng.randi_range(0, 2)], Vector3.ONE, 8)
		star.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF

	# 远处的蓝色巨行星与环
	var planet_mat := _make_mat(Color(0.3, 0.52, 0.92), 0.85, 0.0, 0.45, 0.1)
	planet_mat.disable_fog = true
	_add_sphere(self, 16.0, Vector3(62.0, 50.0, -136.0), planet_mat, Vector3.ONE, 32)
	var ring_mat := StandardMaterial3D.new()
	ring_mat.albedo_color = Color(0.6, 0.74, 0.98, 0.34)
	ring_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	ring_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	ring_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	ring_mat.disable_fog = true
	_add_torus(self, 21.0, 27.5, Vector3(62.0, 50.0, -136.0), ring_mat, Vector3(1.15, 0.0, 0.4), 56, false)

	# 小卫星
	var moon_mat := _make_mat(Color(0.86, 0.74, 0.7), 0.9, 0.0, 0.28, 0.1)
	moon_mat.disable_fog = true
	_add_sphere(self, 6.5, Vector3(-22.0, 30.0, -140.0), moon_mat, Vector3.ONE, 24)


func _build_ground() -> void:
	# 远景深色基底
	var void_mat := _make_mat(Color(0.15, 0.16, 0.21), 1.0, 0.0, 0.0, 0.04)
	_add_box(self, Vector3(420.0, 0.2, 420.0), Vector3(0.0, -0.22, 0.0), void_mat, Vector3.ZERO, false)

	# 月壤主圆盘（顶面 y = 0）
	var regolith := _make_mat(Color(0.28, 0.265, 0.255), 0.96, 0.0, 0.0, 0.12)
	_add_cylinder(self, 46.0, 46.0, 0.24, Vector3(0.0, -0.12, 0.0), regolith, Vector3.ZERO, 56, false)

	# 地表碰撞（顶面 y = 0）
	_add_static_box(Vector3(0.0, -0.5, 0.0), Vector3(64.0, 1.0, 64.0), 1)

	# 月壤色斑（细微明暗变化）
	var rng := RandomNumberGenerator.new()
	rng.seed = 4127
	var patch_cols: Array[Color] = [
		Color(0.22, 0.21, 0.205), Color(0.33, 0.315, 0.3), Color(0.25, 0.245, 0.25), Color(0.31, 0.295, 0.28),
	]
	var patch_mats: Array[StandardMaterial3D] = []
	for c in patch_cols:
		patch_mats.append(_make_mat(c, 0.97, 0.0, 0.0, 0.08))
	for i in range(36):
		var px := rng.randf_range(-30.0, 30.0)
		var pz := rng.randf_range(-30.0, 30.0)
		var pr := rng.randf_range(1.3, 3.6)
		_add_cylinder(self, pr, pr, 0.024, Vector3(px, 0.012, pz), patch_mats[rng.randi_range(0, patch_mats.size() - 1)], Vector3.ZERO, 20, false)

	# 环形陨石坑
	var crater_floor := _make_mat(Color(0.205, 0.195, 0.19), 0.97, 0.0, 0.0, 0.08)
	var crater_rim := _make_mat(Color(0.325, 0.31, 0.295), 0.94, 0.0, 0.0, 0.14)
	var crater_defs: Array = [
		[-9.5, 7.5, 2.2], [12.8, 5.2, 1.8], [-3.2, 4.6, 1.6], [3.8, 9.0, 1.6],
		[-15.8, -2.2, 2.4], [16.8, -5.0, 2.0], [-7.0, 16.5, 1.6], [8.5, 17.2, 1.8],
	]
	for cd in crater_defs:
		var cx: float = cd[0]
		var cz: float = cd[1]
		var cr: float = cd[2]
		_add_cylinder(self, cr, cr, 0.03, Vector3(cx, 0.018, cz), crater_floor, Vector3.ZERO, 26, false)
		_add_torus(self, cr * 0.9, cr * 1.0, Vector3(cx, 0.03, cz), crater_rim, Vector3.ZERO, 30, false).scale = Vector3(1.0, 0.14, 1.0)

	# 场外远景岩石群（地平线剪影）
	for i in range(20):
		var ang := float(i) * TAU / 20.0 + rng.randf_range(-0.1, 0.1)
		var rad := rng.randf_range(27.5, 31.5)
		var h := rng.randf_range(1.9, 3.0)
		var rock := AssetKit.load_glb(MODEL_DIR + "space_rocks_a.glb", h, rng.randf_range(0.0, TAU))
		if rock != null:
			rock.position = Vector3(cos(ang) * rad, -0.02, sin(ang) * rad)
			add_child(rock)
	for i in range(12):
		var ang2 := float(i) * TAU / 12.0 + 0.26 + rng.randf_range(-0.12, 0.12)
		var rad2 := rng.randf_range(34.0, 39.0)
		var h2 := rng.randf_range(3.2, 4.4)
		var rock2 := AssetKit.load_glb(MODEL_DIR + "space_rocks_a.glb", h2, rng.randf_range(0.0, TAU))
		if rock2 != null:
			rock2.position = Vector3(cos(ang2) * rad2, -0.02, sin(ang2) * rad2)
			add_child(rock2)

	# 场内可碰撞岩石
	var inner_rocks: Array = [
		[14.6, 11.4, 1.1, 0.4], [-14.2, 12.4, 1.2, 1.2], [-15.6, 1.8, 1.0, 0.7],
		[17.0, 1.4, 1.15, 2.1], [-9.6, 16.6, 0.9, 0.2], [11.6, 17.0, 1.0, 1.6],
	]
	for rd in inner_rocks:
		var rx: float = rd[0]
		var rz: float = rd[1]
		var rh: float = rd[2]
		var ryaw: float = rd[3]
		var rk := AssetKit.load_glb(MODEL_DIR + "space_rocks_a.glb", rh, rad_to_deg(ryaw))
		if rk != null:
			rk.position = Vector3(rx, 0.0, rz)
			add_child(rk)
		_add_static_box(Vector3(rx, rh * 0.42, rz), Vector3(3.2 * rh, rh * 0.9, 3.6 * rh), 1, Vector3(0.0, ryaw, 0.0))

	# 边界信标柱（8 根，青蓝灯帽）
	var post_mat := _make_mat(Color(0.2, 0.22, 0.3), 0.5, 0.5, 0.0, 0.5)
	var cap_mat := _make_mat(Color(0.36, 0.92, 1.0), 0.35, 0.1, 2.2, 0.4)
	for i in range(8):
		var a := float(i) * TAU / 8.0 + PI * 0.125
		var p := Vector3(cos(a) * 21.6, 0.0, sin(a) * 21.6)
		_add_cylinder(self, 0.3, 0.4, 0.4, p + Vector3(0.0, 0.2, 0.0), post_mat, Vector3.ZERO, 10)
		_add_cylinder(self, 0.09, 0.13, 1.2, p + Vector3(0.0, 1.0, 0.0), post_mat, Vector3.ZERO, 8)
		_add_sphere(self, 0.17, p + Vector3(0.0, 1.7, 0.0), cap_mat, Vector3.ONE, 10)


func _build_base() -> void:
	# 前哨站居住舱 + 太阳能屋顶
	var mod_defs: Array = [
		{"pos": Vector3(-9.8, 0.0, -13.8), "yaw": 0.16, "h": 2.8},
		{"pos": Vector3(-14.0, 0.0, -10.6), "yaw": 0.52, "h": 2.4},
		{"pos": Vector3(9.6, 0.0, -14.8), "yaw": -0.2, "h": 2.8},
		{"pos": Vector3(13.6, 0.0, -11.2), "yaw": -0.5, "h": 2.4},
	]
	var win_mat := _make_mat(Color(1.0, 0.88, 0.6), 0.4, 0.0, 1.7, 0.3)
	var trim_mat := _make_mat(Color(0.22, 0.3, 0.42), 0.55, 0.45, 0.0, 0.5)
	for d in mod_defs:
		var pos: Vector3 = d["pos"]
		var yaw: float = d["yaw"]
		var h: float = d["h"]
		var node := Node3D.new()
		node.position = pos
		node.rotation.y = yaw
		add_child(node)
		var mod := AssetKit.load_glb(MODEL_DIR + "space_basemodule_a.glb", h, 0.0)
		if mod != null:
			node.add_child(mod)
		var roof := AssetKit.load_glb(MODEL_DIR + "space_roof_solarpanels.glb", h * 0.56, 0.0)
		if roof != null:
			roof.position = Vector3(0.0, h - 0.06, 0.0)
			node.add_child(roof)
		# 舷窗灯带与门框
		_add_box(node, Vector3(1.25, 0.34, 0.08), Vector3(0.0, h * 0.56, 1.08 * h), win_mat, Vector3.ZERO, false)
		_add_box(node, Vector3(0.5, 0.5, 0.08), Vector3(-0.82 * h, h * 0.26, 0.98 * h), win_mat, Vector3.ZERO, false)
		_add_box(node, Vector3(1.7, 0.1, 0.12), Vector3(0.0, h * 0.74, 1.08 * h), trim_mat, Vector3.ZERO, false)
		_add_static_box(pos + Vector3(0.0, h * 0.5, 0.0), Vector3(5.4, h, 5.4), 1)


func _build_pad() -> void:
	# 起降坪
	var pad := AssetKit.load_glb(MODEL_DIR + "space_landingpad_small.glb", PAD_HEIGHT, 0.0)
	if pad != null:
		pad.position = PAD_POS
		add_child(pad)
	_add_static_box(PAD_POS + Vector3(0.0, PAD_HEIGHT * 0.5, 0.0), Vector3(PAD_HALF * 2.0, PAD_HEIGHT, PAD_HALF * 2.0), 1)

	# 挑战者号飞船（停在坪顶，机头朝南）
	ship_node = AssetKit.load_glb(MODEL_DIR + "spaceship_challenger.glb", 2.3, 0.0)
	if ship_node != null:
		ship_node.position = SHIP_POS
		add_child(ship_node)
	_add_static_box(Vector3(SHIP_POS.x, SHIP_POS.y + 1.1, SHIP_POS.z), Vector3(5.6, 2.2, 5.2), 1)

	# 登舰坡道（南侧，36° 缓坡）
	var ramp_theta := atan2(PAD_HEIGHT, 3.4)
	var ramp_top_center := Vector3(0.0, PAD_HEIGHT * 0.5, -8.05 + 1.7)
	var ramp_node := Node3D.new()
	ramp_node.name = "Ramp"
	ramp_node.position = ramp_top_center
	ramp_node.rotation.x = ramp_theta
	add_child(ramp_node)
	var deck_mat := _make_mat(Color(0.24, 0.27, 0.36), 0.55, 0.45, 0.0, 0.5)
	var rail_mat := _make_mat(Color(0.15, 0.17, 0.25), 0.5, 0.5, 0.0, 0.5)
	var strip_mat := _make_mat(Color(0.36, 0.92, 1.0), 0.35, 0.1, 1.7, 0.4)
	var stripe_mat := _make_mat(Color(0.3, 0.78, 0.9), 0.4, 0.1, 0.9, 0.4)
	_add_box(ramp_node, Vector3(3.4, 0.3, 4.22), Vector3(0.0, -0.15, 0.0), deck_mat)
	for side in [-1.0, 1.0]:
		_add_box(ramp_node, Vector3(0.16, 0.18, 4.22), Vector3(1.66 * side, 0.05, 0.0), rail_mat)
		_add_box(ramp_node, Vector3(0.06, 0.05, 3.9), Vector3(1.66 * side, 0.16, 0.0), strip_mat, Vector3.ZERO, false)
	for k in range(4):
		_add_box(ramp_node, Vector3(2.3, 0.03, 0.14), Vector3(0.0, 0.012, -1.5 + float(k) * 1.0), stripe_mat, Vector3.ZERO, false)
	var ramp_normal := Vector3(0.0, cos(ramp_theta), sin(ramp_theta))
	_add_static_box(ramp_top_center - ramp_normal * 0.15, Vector3(3.4, 0.3, 4.22), 1, Vector3(ramp_theta, 0.0, 0.0))

	# 坪顶信标光环（收集齐后变绿并出现光柱）
	beacon_ring_mat = _make_mat(Color(0.36, 0.9, 1.0), 0.35, 0.2, 0.5, 0.5)
	beacon_ring = _add_torus(self, 5.0, 5.24, Vector3(PAD_POS.x, PAD_HEIGHT + 0.07, PAD_POS.z), beacon_ring_mat, Vector3.ZERO, 64, false)

	ship_beam_mat = StandardMaterial3D.new()
	ship_beam_mat.albedo_color = Color(0.4, 0.92, 1.0, 0.16)
	ship_beam_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	ship_beam_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	ship_beam_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	ship_beam_mat.emission_enabled = true
	ship_beam_mat.emission = Color(0.4, 0.92, 1.0)
	ship_beam_mat.emission_energy_multiplier = 1.2
	ship_beam = _add_cylinder(self, 0.5, 0.9, 26.0, Vector3(PAD_POS.x, PAD_HEIGHT + 13.1, PAD_POS.z), ship_beam_mat, Vector3.ZERO, 20, false)
	ship_beam.visible = false

	# 悬浮菱形标记（飞船正上方）
	ship_marker_mat = _make_mat(Color(0.4, 0.92, 1.0), 0.3, 0.2, 1.0, 0.5)
	ship_marker = Node3D.new()
	ship_marker.position = Vector3(PAD_POS.x, 8.2, PAD_POS.z)
	add_child(ship_marker)
	_add_cylinder(ship_marker, 0.0, 0.46, 0.7, Vector3(0.0, 0.35, 0.0), ship_marker_mat, Vector3.ZERO, 4, false)
	_add_cylinder(ship_marker, 0.46, 0.0, 0.7, Vector3(0.0, -0.35, 0.0), ship_marker_mat, Vector3.ZERO, 4, false)

	ship_light = OmniLight3D.new()
	ship_light.name = "ShipLight"
	ship_light.position = Vector3(PAD_POS.x, 4.4, PAD_POS.z + 2.2)
	ship_light.light_color = Color(0.4, 0.85, 1.0)
	ship_light.light_energy = 1.0
	ship_light.omni_range = 12.0
	ship_light.omni_attenuation = 1.2
	ship_light.shadow_enabled = false
	add_child(ship_light)


func _build_mech() -> void:
	# 机甲乔治：在起降坪左侧挥手迎接
	var node := Node3D.new()
	node.name = "MechGeorge"
	node.position = Vector3(-6.9, 0.0, -7.3)
	node.rotation.y = 0.32
	add_child(node)
	var model := AssetKit.load_glb(MODEL_DIR + "mech_george.glb", 2.95, 0.0)
	if model != null:
		node.add_child(model)
		mech_ap = AssetKit.find_animation_player(model)
		if mech_ap != null:
			AssetKit.play_best_anim(mech_ap, ["hello"], true)
			mech_ap.speed_scale = 0.9
	_add_static_box(Vector3(-6.9, 1.5, -7.3), Vector3(1.7, 3.0, 1.7), 1)
	mech_ring_mat = _make_mat(Color(0.4, 0.92, 1.0), 0.4, 0.2, 0.8, 0.4)
	mech_ring = _add_torus(self, 1.15, 1.28, Vector3(-6.9, 0.04, -7.3), mech_ring_mat, Vector3.ZERO, 36, false)


func _build_platforms() -> void:
	# 悬浮月岩平台（阶梯式上升）
	var defs: Array = [
		{"pos": Vector3(5.6, 2.0, 2.6), "size": Vector3(4.6, 0.5, 4.2)},
		{"pos": Vector3(9.6, 3.7, -1.0), "size": Vector3(4.2, 0.5, 4.0)},
		{"pos": Vector3(11.6, 5.3, -5.4), "size": Vector3(3.8, 0.5, 3.6)},
	]
	var side_mat := _make_mat(Color(0.28, 0.3, 0.4), 0.85, 0.08, 0.0, 0.25)
	var top_mat := _make_mat(Color(0.46, 0.48, 0.57), 0.9, 0.02, 0.0, 0.18)
	var under_mat := _make_mat(Color(0.3, 0.31, 0.39), 0.95, 0.0, 0.0, 0.12)
	var trim_mat := _make_mat(Color(0.36, 0.92, 1.0), 0.35, 0.1, 1.6, 0.4)
	var pebble_mat := _make_mat(Color(0.42, 0.44, 0.54), 0.9, 0.05, 0.0, 0.2)
	for i in range(defs.size()):
		var d: Dictionary = defs[i]
		var pos: Vector3 = d["pos"]
		var size: Vector3 = d["size"]
		var w := size.x
		var dp := size.z
		var top := pos.y
		var cy := top - size.y * 0.5
		var root := Node3D.new()
		root.position = Vector3(pos.x, 0.0, pos.z)
		add_child(root)
		_add_box(root, size, Vector3(0.0, cy, 0.0), side_mat)
		_add_box(root, Vector3(w - 0.16, 0.06, dp - 0.16), Vector3(0.0, top - 0.03, 0.0), top_mat, Vector3.ZERO, false)
		# 青蓝发光包边
		_add_box(root, Vector3(w + 0.1, 0.08, 0.12), Vector3(0.0, top - 0.12, dp * 0.5), trim_mat, Vector3.ZERO, false)
		_add_box(root, Vector3(w + 0.1, 0.08, 0.12), Vector3(0.0, top - 0.12, -dp * 0.5), trim_mat, Vector3.ZERO, false)
		_add_box(root, Vector3(0.12, 0.08, dp + 0.1), Vector3(w * 0.5, top - 0.12, 0.0), trim_mat, Vector3.ZERO, false)
		_add_box(root, Vector3(0.12, 0.08, dp + 0.1), Vector3(-w * 0.5, top - 0.12, 0.0), trim_mat, Vector3.ZERO, false)
		# 底部倒悬岩锥
		_add_cylinder(root, minf(w, dp) * 0.42, 0.2, 1.9, Vector3(0.0, top - 0.5 - 0.95, 0.0), under_mat, Vector3.ZERO, 7)
		_add_cylinder(root, minf(w, dp) * 0.2, 0.08, 1.1, Vector3(0.0, top - 0.5 - 1.9 - 0.5, 0.0), under_mat, Vector3.ZERO, 6)
		_add_static_box(Vector3(pos.x, cy, pos.z), size, 1)
		# 环绕漂浮的小碎石
		var offs: Array[Vector3] = [
			Vector3(w * 0.5 + 0.9, top - 0.3, dp * 0.3),
			Vector3(-w * 0.5 - 0.8, top - 0.6, -dp * 0.25),
			Vector3(w * 0.1, top + 0.5, -dp * 0.5 - 0.9),
		]
		for k in range(offs.size()):
			var base := Vector3(pos.x, 0.0, pos.z) + offs[k]
			var peb := Node3D.new()
			peb.position = base
			add_child(peb)
			var pr := 0.16 + 0.06 * float(k)
			_add_cylinder(peb, 0.0, pr, pr * 2.1, Vector3(0.0, pr * 0.2, 0.0), pebble_mat, Vector3.ZERO, 5)
			_add_cylinder(peb, pr, 0.0, pr * 1.3, Vector3(0.0, -pr * 1.35, 0.0), pebble_mat, Vector3.ZERO, 5)
			floaters.append({"node": peb, "base": base, "phase": float(i) * 1.9 + float(k) * 2.1, "amp": 0.16 + 0.05 * float(k), "spin": 0.35 + 0.2 * float(k)})


func _build_crystals() -> void:
	# 5 枚能量核：2 枚地面 + 3 枚平台高处
	var spots: Array[Vector3] = [
		Vector3(-4.2, 1.15, 6.4),
		Vector3(7.6, 1.15, 6.6),
		Vector3(5.6, 3.05, 2.6),
		Vector3(9.6, 4.75, -1.0),
		Vector3(11.6, 6.35, -5.4),
	]
	var crystal_mat := _make_mat(Color(0.32, 0.92, 1.0), 0.22, 0.15, 2.1, 0.6)
	var core_mat := _make_mat(Color(0.82, 1.0, 1.0), 0.2, 0.1, 3.2, 0.6)
	var halo_mat := _make_mat(Color(0.36, 0.9, 1.0), 0.35, 0.2, 1.5, 0.5)
	for i in range(spots.size()):
		var home: Vector3 = spots[i]
		var node := Node3D.new()
		node.name = "Crystal%d" % i
		node.position = home
		add_child(node)
		var vis := Node3D.new()
		node.add_child(vis)
		_add_cylinder(vis, 0.0, 0.28, 0.44, Vector3(0.0, 0.22, 0.0), crystal_mat, Vector3.ZERO, 4, false)
		_add_cylinder(vis, 0.28, 0.0, 0.44, Vector3(0.0, -0.22, 0.0), crystal_mat, Vector3.ZERO, 4, false)
		_add_cylinder(vis, 0.0, 0.13, 0.24, Vector3(0.0, 0.12, 0.0), core_mat, Vector3.ZERO, 4, false)
		_add_cylinder(vis, 0.13, 0.0, 0.24, Vector3(0.0, -0.12, 0.0), core_mat, Vector3.ZERO, 4, false)
		var halo := _add_torus(vis, 0.5, 0.56, Vector3(0.0, -0.5, 0.0), halo_mat, Vector3.ZERO, 28, false)
		var light := OmniLight3D.new()
		light.name = "CrystalLight"
		light.light_color = Color(0.3, 0.85, 1.0)
		light.light_energy = 1.4
		light.omni_range = 6.0
		light.omni_attenuation = 1.3
		light.shadow_enabled = false
		node.add_child(light)
		crystal_list.append({"node": node, "vis": vis, "halo": halo, "light": light, "home": home, "taken": false, "tween": null, "phase": float(i) * 1.3})


func _build_player() -> void:
	player = CharacterBody3D.new()
	player.name = "Player"
	player.collision_layer = 1
	player.collision_mask = 3
	player.floor_snap_length = 0.35
	player.floor_max_angle = deg_to_rad(46.0)
	player.position = SPAWN
	add_child(player)
	var col := CollisionShape3D.new()
	var cap := CapsuleShape3D.new()
	cap.radius = PLAYER_RADIUS
	cap.height = 1.0
	col.shape = cap
	col.position = Vector3(0.0, 0.5, 0.0)
	player.add_child(col)
	player_visual = Node3D.new()
	player_visual.name = "Visual"
	player.add_child(player_visual)
	var model := AssetKit.load_glb(MODEL_DIR + "shiba_inu.glb", 1.22, 0.0)
	if model != null:
		player_visual.add_child(model)
		hero_ap = AssetKit.find_animation_player(model)
	else:
		var fallback_mat := _make_mat(Color(0.9, 0.55, 0.25), 0.7, 0.0, 0.0, 0.3)
		_add_box(player_visual, Vector3(0.5, 0.5, 0.95), Vector3(0.0, 0.45, 0.0), fallback_mat)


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
	cam.far = 340.0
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
	var on_floor := player.is_on_floor()
	var target := dir * MOVE_SPEED
	var cur := Vector3(player.velocity.x, 0.0, player.velocity.z)
	var rate := ACCEL_GROUND if on_floor else ACCEL_AIR
	if dir.length_squared() < 0.01:
		rate = DECEL_GROUND if on_floor else 2.0
	cur = cur.move_toward(target, rate * delta)
	player.velocity.x = cur.x
	player.velocity.z = cur.z

	# 低重力跳跃：土狼时间 + 跳跃缓冲 + 可变跳高
	var space_now := Input.is_key_pressed(KEY_SPACE)
	_fall_speed = 0.0
	if on_floor:
		_coyote = COYOTE_TIME
		_jumping = false
		if _vy < 0.0:
			_fall_speed = -_vy
			_vy = 0.0
	else:
		_coyote = maxf(_coyote - delta, 0.0)
		_vy -= GRAVITY * delta
		if _vy < TERMINAL_FALL:
			_vy = TERMINAL_FALL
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
		spawn_burst(player.position + Vector3(0.0, 0.08, 0.0), Color(0.78, 0.8, 0.88), 9, 1.9, -3.0, 0.055, 0.5)
	if _jumping and not space_now and _vy > JUMP_CUT_SPEED:
		_vy = JUMP_CUT_SPEED
	player.velocity.y = _vy
	player.move_and_slide()
	player.position.x = clampf(player.position.x, -BOUNDS, BOUNDS)
	player.position.z = clampf(player.position.z, -BOUNDS, BOUNDS)

	# 落地尘土
	if player.is_on_floor() and not _was_on_floor and _fall_speed > 3.0:
		spawn_burst(player.position + Vector3(0.0, 0.08, 0.0), Color(0.8, 0.82, 0.9), 10, 2.2, -3.0, 0.06, 0.5)
	_was_on_floor = player.is_on_floor()

	# 掉出世界保护
	if player.position.y < -8.0:
		player.position = SPAWN
		player.velocity = Vector3.ZERO
		_vy = 0.0

	# 朝向与动画
	var moving := Vector3(player.velocity.x, 0.0, player.velocity.z).length()
	if dir.length_squared() > 0.01:
		player_visual.rotation.y = lerp_angle(player_visual.rotation.y, atan2(dir.x, dir.z), 1.0 - exp(-12.0 * delta))
	if not player.is_on_floor():
		_set_anim("jump")
	elif moving > 0.7:
		_set_anim("run")
		hero_ap_speed(moving)
	else:
		_set_anim("idle")
	_move_ratio = clampf(moving / MOVE_SPEED, 0.0, 1.0)


func hero_ap_speed(moving: float) -> void:
	if hero_ap != null and _anim_state == "run":
		hero_ap.speed_scale = clampf(moving / 4.6, 0.8, 1.45)


func _set_anim(state_name: String) -> void:
	if hero_ap == null or state_name == _anim_state:
		return
	_anim_state = state_name
	match state_name:
		"idle":
			AssetKit.play_best_anim(hero_ap, ["idle"], true)
			hero_ap.speed_scale = 1.0
		"run":
			AssetKit.play_best_anim(hero_ap, ["gallop", "walk"], true)
			hero_ap.speed_scale = 1.0
		"jump":
			AssetKit.play_best_anim(hero_ap, ["gallop_jump", "jump"], false)
			hero_ap.speed_scale = 1.0


func _update_crystals() -> void:
	var focus := player.position + Vector3(0.0, 0.6, 0.0)
	for p in crystal_list:
		if bool(p["taken"]):
			continue
		var node: Node3D = p["node"]
		if focus.distance_to(node.position) < COLLECT_RADIUS:
			_collect(p)


func _collect(p: Dictionary) -> void:
	p["taken"] = true
	var node: Node3D = p["node"]
	var vis: Node3D = p["vis"]
	var pos := node.global_position
	spawn_burst(pos, Color(0.42, 0.92, 1.0), 24, 4.8, -4.0, 0.07, 0.6)
	_play_sfx("pickup")
	add_trauma(0.06)
	crystals += 1
	crystals_label.text = "能量核  %d / %d" % [crystals, TOTAL_CRYSTALS]
	_pop_hud_label(crystals_label)
	var tw := create_tween()
	tw.set_parallel(true)
	tw.tween_property(vis, "scale", Vector3(1.55, 1.55, 1.55), 0.08).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)
	tw.tween_property(vis, "position:y", 1.0, 0.26).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)
	tw.chain().tween_property(vis, "scale", Vector3.ZERO, 0.16).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_IN)
	tw.chain().tween_callback(func() -> void: node.visible = false)
	p["tween"] = tw

	if crystals >= TOTAL_CRYSTALS and not ship_unlocked:
		_unlock_ship()
	else:
		_set_hint("能量核 %d / %d" % [crystals, TOTAL_CRYSTALS], 1.2)
	HarnessBridge.report_state({"state": "playing", "crystals": crystals})


func _unlock_ship() -> void:
	ship_unlocked = true
	_set_hint("能量核集齐！登上起降坪上的挑战者号飞船", 3.0)
	_play_sfx("win", 0.0)
	add_trauma(0.12)
	ship_marker_mat.albedo_color = Color(0.56, 1.0, 0.7)
	ship_marker_mat.emission = Color(0.45, 1.0, 0.66)
	ship_marker_mat.emission_energy_multiplier = 2.2
	beacon_ring_mat.albedo_color = Color(0.5, 1.0, 0.7)
	beacon_ring_mat.emission = Color(0.42, 1.0, 0.64)
	beacon_ring_mat.emission_energy_multiplier = 1.6
	ship_beam.visible = true
	ship_beam_mat.albedo_color = Color(0.46, 1.0, 0.7, 0.17)
	ship_beam_mat.emission = Color(0.46, 1.0, 0.7)
	ship_light.light_color = Color(0.5, 1.0, 0.74)
	ship_light.light_energy = 2.0
	spawn_burst(Vector3(PAD_POS.x, 3.6, PAD_POS.z + 3.0), Color(0.5, 1.0, 0.72), 36, 5.4, -4.0, 0.075, 0.7)
	spawn_burst(Vector3(PAD_POS.x, 5.0, PAD_POS.z), Color(0.86, 1.0, 0.95), 22, 4.0, -3.0, 0.065, 0.7)
	objective_label.text = "能量核集齐！登上起降坪上的挑战者号飞船"
	ship_label.text = "飞船  已就绪"
	ship_label.add_theme_color_override("font_color", OK_COLOR)
	_pop_hud_label(ship_label)


func _check_boarding() -> void:
	if ship_unlocked:
		var dx := player.position.x - PAD_POS.x
		var dz := player.position.z - PAD_POS.z
		if dx * dx + dz * dz < BOARD_RADIUS * BOARD_RADIUS and player.position.y > 1.6:
			_finish()
	else:
		var dx2 := player.position.x - PAD_POS.x
		var dz2 := player.position.z - PAD_POS.z
		if dx2 * dx2 + dz2 * dz2 < 5.2 * 5.2 and hint_cd <= 0.0:
			hint_cd = 2.8
			_set_hint("飞船引擎未充能：还需要 %d 枚能量核" % (TOTAL_CRYSTALS - crystals), 1.8)


func _finish() -> void:
	if state != State.PLAYING:
		return
	state = State.WON
	player.velocity = Vector3.ZERO
	_vy = 0.0
	_move_ratio = 0.0
	if _hint_tween != null and _hint_tween.is_valid():
		_hint_tween.kill()
	hint_label.modulate.a = 0.0
	add_trauma(0.18)
	var ship_front := Vector3(PAD_POS.x, SHIP_POS.y + 1.2, PAD_POS.z + 3.2)
	spawn_burst(ship_front, Color(0.45, 0.95, 1.0), 40, 6.2, -4.0, 0.075, 0.75)
	spawn_burst(ship_front + Vector3(0.0, 0.8, 0.0), Color(0.92, 1.0, 1.0), 24, 4.2, -3.0, 0.065, 0.7)
	_play_sfx("win", 0.0)
	var to_ship := Vector3(SHIP_POS.x - player.position.x, 0.0, SHIP_POS.z - player.position.z)
	if to_ship.length() > 0.1:
		player_visual.rotation.y = atan2(to_ship.x, to_ship.z)
	_set_anim("jump")
	if ship_node != null:
		var tw := create_tween()
		tw.tween_property(ship_node, "scale", Vector3(1.07, 1.07, 1.07), 0.14).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)
		tw.tween_property(ship_node, "scale", Vector3.ONE, 0.3).set_trans(Tween.TRANS_SINE).set_ease(Tween.EASE_IN_OUT)
	var hop := create_tween()
	hop.tween_property(player_visual, "position:y", 0.85, 0.2).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)
	hop.tween_property(player_visual, "position:y", 0.0, 0.26).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)
	objective_label.text = "登舰成功！柴犬与能量核已安全登船"
	_show_result(true, "柴犬带着 5 枚能量核登上了挑战者号，启程返航！", "能量核 %d / %d   ·   用时 %s" % [crystals, TOTAL_CRYSTALS, _fmt_time(elapsed)])
	HarnessBridge.report_state({"state": "won", "crystals": crystals, "time": snappedf(elapsed, 0.1)})


func _restart() -> void:
	_reset_round()
	_play_sfx("click")


func _reset_round() -> void:
	state = State.PLAYING
	elapsed = 0.0
	crystals = 0
	ship_unlocked = false
	hint_cd = 0.0
	_vy = 0.0
	_coyote = 0.0
	_jump_buf = 0.0
	_space_down = false
	_jumping = false
	_was_on_floor = true
	_fall_speed = 0.0
	_move_ratio = 0.0
	_trauma = 0.0
	_shake_t = 0.0
	player.position = SPAWN
	player.velocity = Vector3.ZERO
	player_visual.position = Vector3.ZERO
	player_visual.rotation.y = 0.35
	player_visual.scale = Vector3.ONE
	_anim_state = ""
	_set_anim("idle")

	for p in crystal_list:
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

	if ship_node != null:
		ship_node.scale = Vector3.ONE
	ship_marker_mat.albedo_color = Color(0.4, 0.92, 1.0)
	ship_marker_mat.emission = Color(0.4, 0.92, 1.0)
	ship_marker_mat.emission_energy_multiplier = 1.0
	beacon_ring_mat.albedo_color = Color(0.36, 0.9, 1.0)
	beacon_ring_mat.emission = Color(0.36, 0.9, 1.0)
	beacon_ring_mat.emission_energy_multiplier = 0.5
	beacon_ring.scale = Vector3.ONE
	ship_beam.visible = false
	ship_beam_mat.albedo_color = Color(0.4, 0.92, 1.0, 0.16)
	ship_beam_mat.emission = Color(0.4, 0.92, 1.0)
	ship_beam.scale = Vector3.ONE
	ship_light.light_color = Color(0.4, 0.85, 1.0)
	ship_light.light_energy = 1.0

	cam_yaw = 0.0
	cam_pitch = 0.26
	cam_dist = 6.4
	_update_camera(1.0, true)

	objective_label.text = "收集 5 枚能量核，然后登上起降坪上的挑战者号飞船"
	crystals_label.text = "能量核  0 / %d" % TOTAL_CRYSTALS
	crystals_label.scale = Vector2.ONE
	ship_label.text = "飞船  未就绪"
	ship_label.add_theme_color_override("font_color", Color(1.0, 0.82, 0.5))
	ship_label.scale = Vector2.ONE
	timer_label.text = "用时  00:00.0"
	result_center.visible = false
	hint_label.modulate.a = 0.0
	HarnessBridge.report_state({"state": "playing", "crystals": 0})


func _update_ambient(delta: float) -> void:
	for p in crystal_list:
		if bool(p["taken"]):
			continue
		var vis: Node3D = p["vis"]
		var phase: float = p["phase"]
		vis.position.y = sin(_time * 2.1 + phase) * 0.13
		vis.rotation.y += delta * 1.7
		var halo: MeshInstance3D = p["halo"]
		var hs := 1.0 + 0.12 * sin(_time * 4.2 + phase)
		halo.scale = Vector3(hs, 1.0, hs)
		var light: OmniLight3D = p["light"]
		light.light_energy = 1.35 + 0.3 * sin(_time * 3.4 + phase)

	for f in floaters:
		var n: Node3D = f["node"]
		var base: Vector3 = f["base"]
		n.position = base + Vector3(0.0, sin(_time * 1.4 + float(f["phase"])) * float(f["amp"]), 0.0)
		n.rotation.y += delta * float(f["spin"])
		n.rotation.x += delta * float(f["spin"]) * 0.6

	if mech_ring != null:
		mech_ring_mat.emission_energy_multiplier = 0.7 + 0.35 * sin(_time * 2.4)

	if ship_marker != null:
		ship_marker.rotation.y += delta * (2.2 if ship_unlocked else 0.9)
		ship_marker.position.y = 8.2 + sin(_time * 2.0) * 0.16
	var pulse := 0.5 + 0.5 * sin(_time * (6.0 if ship_unlocked else 2.6))
	if ship_unlocked:
		ship_marker_mat.emission_energy_multiplier = 1.9 + pulse * 1.0
		beacon_ring_mat.emission_energy_multiplier = 1.2 + pulse * 1.2
		beacon_ring.scale = Vector3.ONE * (1.0 + 0.03 * sin(_time * 5.0))
		ship_light.light_energy = 1.9 + pulse * 0.7
		var bs := 1.0 + 0.12 * pulse
		ship_beam.scale = Vector3(bs, 1.0, bs)
	else:
		ship_marker_mat.emission_energy_multiplier = 0.9 + pulse * 0.4
		beacon_ring_mat.emission_energy_multiplier = 0.35 + pulse * 0.25


func _update_camera(delta: float, snap: bool) -> void:
	if cam_rig == null or player == null:
		return
	var focus := player.position + Vector3(0.0, 1.1, 0.0)
	if snap:
		cam_rig.global_position = focus
	else:
		cam_rig.global_position = cam_rig.global_position.lerp(focus, 1.0 - exp(-10.0 * delta))
	cam_rig.rotation = Vector3(-cam_pitch, cam_yaw, 0.0)
	var want_len := cam_dist * (1.0 + _move_ratio * 0.06)
	if snap:
		cam_arm.spring_length = want_len
	else:
		cam_arm.spring_length = lerpf(cam_arm.spring_length, want_len, 1.0 - exp(-6.0 * delta))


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


func spawn_burst(pos: Vector3, color: Color, amount: int = 20, speed: float = 4.6, gravity: float = -6.0, size: float = 0.065, life: float = 0.6) -> void:
	var p := CPUParticles3D.new()
	p.amount = clampi(amount, 6, 48)
	p.lifetime = life
	p.one_shot = true
	p.explosiveness = 0.92
	p.randomness = 0.4
	p.local_coords = false
	p.direction = Vector3.UP
	p.spread = 180.0
	p.initial_velocity_min = speed * 0.45
	p.initial_velocity_max = speed
	p.gravity = Vector3(0.0, gravity, 0.0)
	p.damping_min = 0.8
	p.damping_max = 1.8
	p.scale_amount_min = 0.5
	p.scale_amount_max = 1.0
	p.color = color
	var mesh := SphereMesh.new()
	mesh.radius = size
	mesh.height = size * 2.0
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
	get_tree().create_timer(life + 0.8).timeout.connect(p.queue_free)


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

	# 左上：标题 + 目标 + 能量核 + 飞船状态
	var card := _make_pill(Color(0.03, 0.06, 0.12, 0.82), Color(ACCENT.r, ACCENT.g, ACCENT.b, 0.5))
	card.position = Vector2(24.0, 22.0)
	root.add_child(card)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 6)
	v.mouse_filter = Control.MOUSE_FILTER_IGNORE
	card.add_child(v)
	v.add_child(_make_label("星际前哨柴犬大冒险", 25, Color(0.92, 0.98, 1.0)))
	objective_label = _make_label("收集 5 枚能量核，然后登上起降坪上的挑战者号飞船", 15, Color(0.72, 0.84, 1.0))
	v.add_child(objective_label)
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 24)
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	v.add_child(row)
	crystals_label = _make_label("能量核  0 / 5", 21, Color(0.45, 0.92, 1.0))
	row.add_child(crystals_label)
	ship_label = _make_label("飞船  未就绪", 17, Color(1.0, 0.82, 0.5))
	ship_label.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	row.add_child(ship_label)

	# 右上：计时
	var stat := _make_pill(Color(0.03, 0.06, 0.12, 0.76), Color(1.0, 1.0, 1.0, 0.14), 16, 18.0, 10.0)
	stat.set_anchors_preset(Control.PRESET_TOP_RIGHT)
	stat.offset_left = -186.0
	stat.offset_right = -24.0
	stat.offset_top = 22.0
	stat.offset_bottom = 66.0
	stat.grow_horizontal = Control.GROW_DIRECTION_BEGIN
	root.add_child(stat)
	timer_label = _make_label("用时  00:00.0", 18, Color(0.86, 0.96, 1.0))
	timer_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	stat.add_child(timer_label)

	# 中下：事件提示
	var hint_band := CenterContainer.new()
	hint_band.set_anchors_preset(Control.PRESET_BOTTOM_WIDE)
	hint_band.offset_top = -134.0
	hint_band.offset_bottom = -94.0
	hint_band.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(hint_band)
	hint_label = _make_label("", 21, Color(0.66, 0.96, 1.0))
	hint_label.add_theme_color_override("font_outline_color", Color(0.02, 0.03, 0.08, 0.85))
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
	var hint_pill := _make_pill(Color(0.03, 0.06, 0.12, 0.76), Color(1.0, 1.0, 1.0, 0.14), 16, 20.0, 9.0)
	bottom_band.add_child(hint_pill)
	hint_pill.add_child(_make_label("WASD 移动  ·  空格 跳跃  ·  鼠标拖动 旋转视角  ·  滚轮 缩放  ·  R 重开", 15, Color(0.9, 0.95, 1.0)))

	# 结算面板
	result_center = CenterContainer.new()
	result_center.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	result_center.mouse_filter = Control.MOUSE_FILTER_IGNORE
	result_center.visible = false
	root.add_child(result_center)
	var rcard := _make_pill(Color(0.025, 0.045, 0.09, 0.94), Color(ACCENT.r, ACCENT.g, ACCENT.b, 0.6), 22, 46.0, 30.0)
	rcard.mouse_filter = Control.MOUSE_FILTER_STOP
	result_center.add_child(rcard)
	var rv := VBoxContainer.new()
	rv.add_theme_constant_override("separation", 12)
	rv.alignment = BoxContainer.ALIGNMENT_CENTER
	rcard.add_child(rv)
	result_title = _make_label("登舰成功！", 42, OK_COLOR)
	result_title.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	rv.add_child(result_title)
	result_sub = _make_label("", 19, Color(0.88, 0.94, 1.0))
	result_sub.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	rv.add_child(result_sub)
	result_stats = _make_label("", 16, Color(0.72, 0.84, 0.96))
	result_stats.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	rv.add_child(result_stats)
	var btn := Button.new()
	btn.text = "再玩一次（R）"
	btn.focus_mode = Control.FOCUS_NONE
	btn.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
	btn.add_theme_font_size_override("font_size", 20)
	btn.add_theme_color_override("font_color", Color(0.03, 0.07, 0.12))
	btn.add_theme_color_override("font_hover_color", Color(0.03, 0.07, 0.12))
	btn.add_theme_color_override("font_pressed_color", Color(0.03, 0.07, 0.12))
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
	result_title.text = "登舰成功！" if won else "任务失败"
	result_title.add_theme_color_override("font_color", OK_COLOR if won else Color(1.0, 0.55, 0.5))
	result_sub.text = sub
	result_stats.text = stats
	result_center.visible = true
