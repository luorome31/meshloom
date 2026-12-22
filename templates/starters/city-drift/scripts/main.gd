extends Node3D
## 都市巡警竞速 — Starter Kit（街机 3D 驾驶）
## 玩法：在 60 秒内驾驶警车依次穿过 6 个发光检查点拱门，冲过终点线即完成巡逻。
## 操作：W 加速 · S 刹车/倒车 · A/D 转向 · Space 手刹漂移 · R 重开

const UI_FONT_PATH := "res://assets/fonts/cjk.ttf"
const MODEL_DIR := "res://assets/models/"

enum State { PLAYING, WON, LOST }

# 赛道（椭圆中心线 + 法向偏移生成路面 / 路缘 / 人行道）
const RX := 23.0
const RZ := 15.5
const ROAD_HW := 5.2
const BOUNDS := 31.0
const CP_RADIUS := 4.6
const TOTAL_CPS := 6
const TIME_LIMIT := 60.0
const START_POS := Vector3(0.0, 0.0, RZ)
const START_HEADING := PI * 0.5

# 车辆参数
const MAX_SPEED := 24.0
const REVERSE_SPEED := 8.5
const ACCEL := 13.5
const BRAKE := 30.0
const COAST_DECEL := 5.0
const CAR_RADIUS := 1.15
const WHEEL_RADIUS := 0.25
const ACCENT := Color(0.36, 0.86, 1.0)
const WARM := Color(1.0, 0.8, 0.42)

var state: State = State.PLAYING
var _time: float = 0.0
var elapsed: float = 0.0
var time_left: float = TIME_LIMIT
var next_cp: int = 0
var top_speed_kmh: float = 0.0

# 车辆
var car: Node3D = null
var car_visual: Node3D = null
var car_model: Node3D = null
var front_wheels: Array = []
var all_wheels: Array = []
var heading: float = START_HEADING
var vel: Vector3 = Vector3.ZERO
var steer: float = 0.0
var long_speed: float = 0.0
var lat_speed: float = 0.0
var prev_long_speed: float = 0.0
var _wheel_spin: float = 0.0
var _smoke_cd: float = 0.0
var _skid_cd: float = 0.0
var obstacles: Array = []

# 相机
var cam: Camera3D = null
var _trauma: float = 0.0
var _shake_t: float = 0.0

# 场景对象
var checkpoints: Array = []
var cp_light: OmniLight3D = null
var beacon: MeshInstance3D = null
var arrow_root: Node3D = null
var skid_mat: StandardMaterial3D = null
var active_ring: MeshInstance3D = null

# 音效与 HUD
var _sfx_players: Dictionary = {}
var _engine_player: AudioStreamPlayer = null
var _engine_wanted: bool = false
var ui_font: Font = null
var checkpoints_label: Label = null
var timer_label: Label = null
var speed_label: Label = null
var drift_label: Label = null
var hint_label: Label = null
var _hint_tween: Tween = null
var result_center: CenterContainer = null
var result_title: Label = null
var result_sub: Label = null
var result_stats: Label = null


func _ready() -> void:
	AssetKit.setup_stylized_environment(self, "sunset")
	_build_track()
	_build_city()
	_build_checkpoints()
	_build_car()
	_build_camera()
	_build_audio()
	_build_hud()
	_reset_round()
	var title := str(ProjectSettings.get_setting("application/config/name", "都市巡警竞速"))
	HarnessBridge.set_game_title(title)
	if not HarnessBridge.ready_emitted.is_connected(_on_bridge_ready):
		HarnessBridge.ready_emitted.connect(_on_bridge_ready)


func _on_bridge_ready(_id: String) -> void:
	HarnessBridge.report_state({"state": "playing", "checkpoints": next_cp, "time_left": snappedf(time_left, 0.1)})


func _process(delta: float) -> void:
	_time += delta
	_update_ambient(delta)
	if state == State.PLAYING:
		_update_timer_label()
		_update_arrow()
	var speed_ratio := clampf(absf(long_speed) / MAX_SPEED, 0.0, 1.0)
	_update_camera(delta, speed_ratio, false)
	_apply_shake(delta)


func _physics_process(delta: float) -> void:
	if state != State.PLAYING:
		return
	elapsed += delta
	time_left = maxf(time_left - delta, 0.0)
	if time_left <= 0.0:
		_finish(false)
		return
	_update_car(delta)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey:
		var ke := event as InputEventKey
		if ke.pressed and not ke.echo:
			if ke.keycode == KEY_R:
				_restart()


# ============================================================
# 材质 / 网格工具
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


func _make_flat_mat(color: Color, roughness: float = 0.88, emission_energy: float = 0.0, specular: float = 0.2) -> StandardMaterial3D:
	var mat := _make_mat(color, roughness, 0.02, emission_energy, specular)
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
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


func _add_cylinder(parent: Node3D, top_r: float, bottom_r: float, height: float, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO, segments: int = 16, shadow: bool = true) -> MeshInstance3D:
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
	m.ring_segments = 12
	var mi := _add_mesh(parent, m, pos, mat, rot)
	if not shadow:
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	return mi


func _add_sphere(parent: Node3D, radius: float, pos: Vector3, mat: Material, scl: Vector3 = Vector3.ONE) -> MeshInstance3D:
	var m := SphereMesh.new()
	m.radius = radius
	m.height = radius * 2.0
	m.radial_segments = 14
	m.rings = 7
	return _add_mesh(parent, m, pos, mat, Vector3.ZERO, scl)


# ============================================================
# 赛道几何
# ============================================================

func _ellipse_center(theta: float) -> Vector2:
	return Vector2(RX * sin(theta), RZ * cos(theta))


func _ellipse_outward(theta: float) -> Vector2:
	var o := Vector2(sin(theta) / RX, cos(theta) / RZ)
	return o.normalized()


func _ellipse_tangent(theta: float) -> Vector2:
	return Vector2(RX * cos(theta), -RZ * sin(theta)).normalized()


func _ellipse_point(theta: float, offset: float) -> Vector2:
	return _ellipse_center(theta) + _ellipse_outward(theta) * offset


func _st_ribbon(st: SurfaceTool, t0: float, t1: float, off_a: float, off_b: float, y: float, segs: int) -> void:
	for i in range(segs):
		var at := lerpf(t0, t1, float(i) / float(segs))
		var bt := lerpf(t0, t1, float(i + 1) / float(segs))
		var p00 := _ellipse_point(at, off_a)
		var p01 := _ellipse_point(at, off_b)
		var p10 := _ellipse_point(bt, off_a)
		var p11 := _ellipse_point(bt, off_b)
		for p in [p00, p01, p10, p01, p11, p10]:
			st.set_normal(Vector3.UP)
			st.add_vertex(Vector3(p.x, y, p.y))


func _commit_st(st: SurfaceTool, mat: Material, shadow: bool = false) -> MeshInstance3D:
	var mesh: ArrayMesh = st.commit()
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if shadow else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(mi)
	return mi


func _add_ring_ribbon(off_a: float, off_b: float, y: float, mat: Material, segs: int = 120) -> MeshInstance3D:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	_st_ribbon(st, 0.0, TAU, off_a, off_b, y, segs)
	return _commit_st(st, mat, false)


func _add_disc(offset: float, y: float, mat: Material, segs: int = 80) -> MeshInstance3D:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for i in range(segs):
		var t0 := TAU * float(i) / float(segs)
		var t1 := TAU * float(i + 1) / float(segs)
		var p0 := _ellipse_point(t0, offset)
		var p1 := _ellipse_point(t1, offset)
		for p in [Vector2.ZERO, p0, p1]:
			st.set_normal(Vector3.UP)
			st.add_vertex(Vector3(p.x, y, p.y))
	return _commit_st(st, mat, false)


func _build_track() -> void:
	# 外圈大地面（黄昏城市基座）
	var ground_mat := _make_flat_mat(Color(0.16, 0.14, 0.19), 0.96, 0.0, 0.12)
	var ground := MeshInstance3D.new()
	var plane := PlaneMesh.new()
	plane.size = Vector2(240.0, 240.0)
	ground.mesh = plane
	ground.material_override = ground_mat
	ground.position = Vector3(0.0, -0.03, 0.0)
	ground.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(ground)

	# 内场铺装 + 外圈人行道
	var infield_mat := _make_flat_mat(Color(0.2, 0.17, 0.22), 0.92, 0.0, 0.16)
	_add_disc(-8.55, 0.015, infield_mat, 84)
	var walk_mat := _make_flat_mat(Color(0.3, 0.24, 0.26), 0.9, 0.0, 0.16)
	_add_ring_ribbon(-8.6, -5.62, 0.03, walk_mat, 110)
	_add_ring_ribbon(5.62, 9.2, 0.03, walk_mat, 110)
	# 人行道外缘收边
	var edge_mat := _make_flat_mat(Color(0.44, 0.34, 0.3), 0.85, 0.0, 0.2)
	_add_ring_ribbon(-8.95, -8.55, 0.035, edge_mat, 110)
	_add_ring_ribbon(9.2, 9.6, 0.035, edge_mat, 110)

	# 沥青路面
	var road_mat := _make_flat_mat(Color(0.105, 0.11, 0.14), 0.86, 0.0, 0.26)
	_add_ring_ribbon(-ROAD_HW, ROAD_HW, 0.02, road_mat, 130)

	# 红白路缘石：白色底带 + 红色分段
	var curb_white := _make_flat_mat(Color(0.9, 0.84, 0.72), 0.8, 0.0, 0.22)
	var curb_red := _make_flat_mat(Color(0.82, 0.26, 0.22), 0.8, 0.0, 0.22)
	_add_ring_ribbon(-5.62, -5.14, 0.05, curb_white, 110)
	_add_ring_ribbon(5.14, 5.62, 0.05, curb_white, 110)
	var st_red := SurfaceTool.new()
	st_red.begin(Mesh.PRIMITIVE_TRIANGLES)
	var curb_segs := 44
	for i in range(curb_segs):
		if i % 2 == 0:
			continue
		var t0 := TAU * float(i) / float(curb_segs)
		var t1 := TAU * float(i + 1) / float(curb_segs)
		_st_ribbon(st_red, t0, t1, -5.64, -5.12, 0.062, 3)
		_st_ribbon(st_red, t0, t1, 5.12, 5.64, 0.062, 3)
	_commit_st(st_red, curb_red, false)

	# 车道线：两侧实线 + 中央虚线
	var line_mat := _make_flat_mat(Color(0.92, 0.88, 0.74), 0.7, 0.18, 0.2)
	var st_line := SurfaceTool.new()
	st_line.begin(Mesh.PRIMITIVE_TRIANGLES)
	_st_ribbon(st_line, 0.0, TAU, -4.42, -4.26, 0.034, 120)
	_st_ribbon(st_line, 0.0, TAU, 4.26, 4.42, 0.034, 120)
	_commit_st(st_line, line_mat, false)
	var st_dash := SurfaceTool.new()
	st_dash.begin(Mesh.PRIMITIVE_TRIANGLES)
	var dash_count := 34
	for i in range(dash_count):
		var a := TAU * (float(i) + 0.18) / float(dash_count)
		var b := TAU * (float(i) + 0.62) / float(dash_count)
		_st_ribbon(st_dash, a, b, -0.11, 0.11, 0.036, 3)
	_commit_st(st_dash, line_mat, false)

	# 起终点黑白格
	var check_white := _make_mat(Color(0.94, 0.92, 0.86), 0.7, 0.0, 0.08, 0.25)
	var check_black := _make_mat(Color(0.05, 0.055, 0.07), 0.7, 0.0, 0.0, 0.25)
	for row in range(2):
		for col in range(8):
			var lat := -4.025 + float(col) * 1.15
			var along := -0.575 + float(row) * 1.15
			var mat := check_white if (row + col) % 2 == 0 else check_black
			_add_box(self, Vector3(1.1, 0.024, 1.1), Vector3(along, 0.042, RZ + lat), mat, Vector3.ZERO, false)


func _build_city() -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = 20261222

	# 内场圆形广场 + 中央纪念碑
	var plaza_mat := _make_mat(Color(0.33, 0.26, 0.26), 0.88, 0.04, 0.0, 0.22)
	var plaza_ring := _make_mat(Color(0.86, 0.62, 0.3), 0.5, 0.4, 0.25, 0.5)
	var stone_mat := _make_mat(Color(0.34, 0.31, 0.36), 0.8, 0.08, 0.0, 0.28)
	var gold_mat := _make_mat(Color(1.0, 0.72, 0.3), 0.32, 0.55, 1.1, 0.6)
	_add_cylinder(self, 6.1, 6.25, 0.07, Vector3(0.0, 0.055, 0.0), plaza_mat, Vector3.ZERO, 48, false)
	_add_torus(self, 5.55, 5.82, Vector3(0.0, 0.1, 0.0), plaza_ring, Vector3.ZERO, 48, false)
	_add_torus(self, 2.05, 2.24, Vector3(0.0, 0.1, 0.0), plaza_ring, Vector3.ZERO, 40, false)
	_add_cylinder(self, 1.6, 1.85, 0.55, Vector3(0.0, 0.34, 0.0), stone_mat, Vector3.ZERO, 12)
	_add_cylinder(self, 0.86, 1.05, 0.5, Vector3(0.0, 0.86, 0.0), stone_mat, Vector3.ZERO, 12)
	_add_cylinder(self, 0.42, 0.56, 3.4, Vector3(0.0, 2.8, 0.0), stone_mat, Vector3.ZERO, 12)
	_add_sphere(self, 0.78, Vector3(0.0, 5.05, 0.0), gold_mat)
	_add_torus(self, 1.05, 1.24, Vector3(0.0, 4.35, 0.0), gold_mat, Vector3.ZERO, 36, false)
	obstacles.append({"pos": Vector3(0.0, 0.0, 0.0), "half": Vector3(1.9, 1.0, 1.9)})

	# 街灯（外圈人行道）
	var pole_mat := _make_mat(Color(0.1, 0.1, 0.14), 0.6, 0.5, 0.0, 0.5)
	var bulb_mat := _make_mat(Color(1.0, 0.84, 0.58), 0.4, 0.0, 2.3, 0.2)
	for i in range(8):
		var th := (float(i) + 0.5) * TAU / 8.0
		var p := _ellipse_point(th, 8.6)
		var lamp := Node3D.new()
		lamp.position = Vector3(p.x, 0.0, p.y)
		add_child(lamp)
		_add_cylinder(lamp, 0.08, 0.12, 4.7, Vector3(0.0, 2.35, 0.0), pole_mat, Vector3.ZERO, 8)
		_add_cylinder(lamp, 0.2, 0.3, 0.36, Vector3(0.0, 0.18, 0.0), pole_mat, Vector3.ZERO, 8)
		_add_sphere(lamp, 0.26, Vector3(0.0, 4.86, 0.0), bulb_mat)
		_add_cylinder(lamp, 0.34, 0.2, 0.14, Vector3(0.0, 4.7, 0.0), pole_mat, Vector3.ZERO, 8, false)

	# 周边楼宇剪影 + 发光窗格
	var b_cols: Array[Color] = [
		Color(0.15, 0.13, 0.22), Color(0.2, 0.15, 0.24), Color(0.12, 0.12, 0.2),
		Color(0.23, 0.16, 0.2), Color(0.17, 0.16, 0.26),
	]
	var b_mats: Array[StandardMaterial3D] = []
	for c in b_cols:
		b_mats.append(_make_mat(c, 0.86, 0.05, 0.0, 0.22))
	var win_warm := _make_mat(Color(1.0, 0.78, 0.42), 0.5, 0.0, 1.7, 0.2)
	var win_cool := _make_mat(Color(0.45, 0.82, 1.0), 0.5, 0.0, 1.4, 0.2)
	var win_dark := _make_mat(Color(0.07, 0.08, 0.13), 0.3, 0.2, 0.0, 0.5)
	var roof_mat := _make_mat(Color(0.1, 0.09, 0.15), 0.9, 0.03, 0.0, 0.2)
	var n_buildings := 14
	for k in range(n_buildings):
		var theta := (float(k) + 0.5) * TAU / float(n_buildings) + rng.randf_range(-0.05, 0.05)
		var off := rng.randf_range(13.2, 15.6)
		var p := _ellipse_point(theta, off)
		var outw := _ellipse_outward(theta)
		var yaw := atan2(outw.x, outw.y)
		var w := rng.randf_range(5.4, 8.4)
		var d := rng.randf_range(5.6, 7.6)
		var h := rng.randf_range(9.0, 20.0)
		if k % 4 == 0:
			h = rng.randf_range(19.0, 26.0)
		var node := Node3D.new()
		node.position = Vector3(p.x, 0.0, p.y)
		node.rotation.y = yaw
		add_child(node)
		_add_box(node, Vector3(w, h, d), Vector3(0.0, h * 0.5, 0.0), b_mats[k % b_mats.size()])
		if k % 3 == 0:
			_add_box(node, Vector3(w * 0.42, 1.4, d * 0.42), Vector3(0.0, h + 0.7, 0.0), roof_mat)
		var cols := 3 if w >= 6.6 else 2
		var rows := clampi(int(h / 4.2), 2, 4)
		for r in range(rows):
			for c in range(cols):
				var wx := (float(c) - float(cols - 1) * 0.5) * (w / float(cols)) * 0.74
				var wy := 2.7 + float(r) * (h - 4.0) / float(rows)
				var lit := rng.randf()
				var wm: Material = win_dark
				if lit < 0.44:
					wm = win_warm
				elif lit < 0.6:
					wm = win_cool
				_add_box(node, Vector3(0.95, 0.68, 0.08), Vector3(wx, wy, -d * 0.5 - 0.02), wm, Vector3.ZERO, false)
		var hx := absf(cos(yaw)) * w * 0.5 + absf(sin(yaw)) * d * 0.5
		var hz := absf(sin(yaw)) * w * 0.5 + absf(cos(yaw)) * d * 0.5
		obstacles.append({"pos": Vector3(p.x, 0.0, p.y), "half": Vector3(hx, 1.0, hz)})

	# 场边停放车辆（出租车 / 掀背车）
	var parked: Array = [
		{"model": "car_taxi.glb", "theta": 0.82},
		{"model": "car_hatchback.glb", "theta": 2.3},
		{"model": "car_taxi.glb", "theta": 3.82},
		{"model": "car_hatchback.glb", "theta": 5.32},
	]
	for i in range(parked.size()):
		var pk: Dictionary = parked[i]
		var th: float = float(pk["theta"])
		var p := _ellipse_point(th, 7.35)
		var tan := _ellipse_tangent(th)
		var pm := AssetKit.load_glb(MODEL_DIR + str(pk["model"]), 1.42, 0.0)
		if pm != null:
			pm.position = Vector3(p.x, 0.03, p.y)
			pm.rotation.y = atan2(tan.x, tan.y) + (PI if i % 2 == 0 else 0.0)
			add_child(pm)
		obstacles.append({"pos": Vector3(p.x, 0.0, p.y), "half": Vector3(1.2, 1.0, 1.2)})

	# 树木：内场 4 棵 + 外圈 6 棵
	var tree_defs: Array = [
		{"pos": Vector3(-6.6, 0.0, 0.6), "h": 4.8, "yaw": 0.4},
		{"pos": Vector3(6.6, 0.0, -0.6), "h": 5.2, "yaw": 1.7},
		{"pos": Vector3(-3.2, 0.0, 4.0), "h": 4.4, "yaw": 2.6},
		{"pos": Vector3(3.2, 0.0, -4.0), "h": 4.6, "yaw": 3.9},
	]
	var outer_trees: Array = [[0.22, 4.9], [1.15, 5.3], [2.1, 4.7], [3.35, 5.1], [4.55, 4.8], [5.6, 5.2]]
	for ot in outer_trees:
		var p := _ellipse_point(float(ot[0]), 10.3)
		tree_defs.append({"pos": Vector3(p.x, 0.0, p.y), "h": float(ot[1]), "yaw": float(ot[0]) * 2.3})
	for td in tree_defs:
		var tp: Vector3 = td["pos"]
		var tm := AssetKit.load_glb(MODEL_DIR + "tree_1.glb", float(td["h"]), 0.0)
		if tm != null:
			tm.position = tp
			tm.rotation.y = float(td["yaw"])
			add_child(tm)
		obstacles.append({"pos": tp, "half": Vector3(0.55, 1.0, 0.55)})

	# 岩石点缀
	var rock_defs: Array = [[0.7, 10.9, 1.4], [2.65, 11.0, 1.1], [4.95, 10.8, 1.3], [-5.0, 0.0, 1.0]]
	for rd in rock_defs:
		var rp: Vector3
		if float(rd[1]) > 0.01:
			var pp := _ellipse_point(float(rd[0]), float(rd[1]))
			rp = Vector3(pp.x, 0.0, pp.y)
		else:
			rp = Vector3(float(rd[0]), 0.0, 2.6)
		var rm := AssetKit.load_glb(MODEL_DIR + "rock_1.glb", float(rd[2]), 0.0)
		if rm != null:
			rm.position = rp
			rm.rotation.y = float(rd[0]) * 3.0
			add_child(rm)
		obstacles.append({"pos": rp, "half": Vector3(0.7, 1.0, 0.7)})


func _build_checkpoints() -> void:
	var angles: Array[float] = [PI / 6.0, PI / 2.0, 5.0 * PI / 6.0, 7.0 * PI / 6.0, 3.0 * PI / 2.0, 11.0 * PI / 6.0]
	for i in range(TOTAL_CPS):
		var theta: float = angles[i]
		var c := _ellipse_center(theta)
		var dir := _ellipse_tangent(theta)
		var pos := Vector3(c.x, 0.0, c.y)
		var node := Node3D.new()
		node.name = "Checkpoint_%d" % i
		node.position = pos
		node.rotation.y = atan2(dir.x, dir.y)
		add_child(node)
		var mat := _make_mat(Color(0.42, 0.46, 0.56), 0.35, 0.2, 0.16, 0.5)
		var torus := TorusMesh.new()
		torus.inner_radius = 4.4
		torus.outer_radius = 4.78
		torus.rings = 56
		torus.ring_segments = 12
		var ring := MeshInstance3D.new()
		ring.mesh = torus
		ring.material_override = mat
		ring.rotation = Vector3(PI * 0.5, 0.0, 0.0)
		ring.position = Vector3(0.0, 3.5, 0.0)
		ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		node.add_child(ring)
		# 两侧门柱
		for sx in [-4.35, 4.35]:
			_add_box(node, Vector3(0.28, 6.2, 0.28), Vector3(sx, 3.1, 0.0), mat, Vector3.ZERO, false)
			_add_box(node, Vector3(0.62, 0.3, 0.62), Vector3(sx, 0.15, 0.0), mat, Vector3.ZERO, false)
		# 拱顶旋转金币
		var coin_root := Node3D.new()
		coin_root.position = Vector3(0.0, 9.5, 0.0)
		node.add_child(coin_root)
		var spin := Node3D.new()
		spin.rotation.x = PI * 0.5
		spin.position.y = -0.13
		coin_root.add_child(spin)
		var coin_model := AssetKit.load_glb(MODEL_DIR + "dungeon_coin.glb", 0.26, 0.0)
		if coin_model != null:
			spin.add_child(coin_model)
		var halo_mat := _make_mat(Color(1.0, 0.8, 0.32), 0.35, 0.3, 1.6, 0.5)
		_add_torus(coin_root, 0.46, 0.52, Vector3.ZERO, halo_mat, Vector3(PI * 0.5, 0.0, 0.0), 28, false)
		checkpoints.append({"pos": pos, "dir": dir, "node": node, "ring": ring, "mat": mat, "coin": coin_root, "phase": float(i) * 0.7})

	# 当前检查点的指引光柱 + 点光（每帧移动到激活检查点）
	var beam_mat := StandardMaterial3D.new()
	beam_mat.albedo_color = Color(0.35, 0.88, 1.0, 0.11)
	beam_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	beam_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	beam_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	beam_mat.emission_enabled = true
	beam_mat.emission = Color(0.35, 0.88, 1.0)
	beam_mat.emission_energy_multiplier = 1.0
	beacon = _add_cylinder(self, 0.55, 0.95, 26.0, Vector3(0.0, 13.0, 0.0), beam_mat, Vector3.ZERO, 18, false)
	beacon.visible = false

	cp_light = OmniLight3D.new()
	cp_light.name = "CheckpointLight"
	cp_light.light_color = Color(0.4, 0.88, 1.0)
	cp_light.light_energy = 1.7
	cp_light.omni_range = 19.0
	cp_light.omni_attenuation = 1.0
	cp_light.shadow_enabled = false
	cp_light.visible = false
	add_child(cp_light)


func _build_car() -> void:
	car = Node3D.new()
	car.name = "Car"
	car.position = START_POS
	car.rotation.y = START_HEADING
	add_child(car)
	car_visual = Node3D.new()
	car_visual.name = "CarVisual"
	car.add_child(car_visual)
	car_model = AssetKit.load_glb(MODEL_DIR + "car_police.glb", 1.45, 0.0)
	if car_model != null:
		car_visual.add_child(car_model)
		var found: Array = []
		_collect_wheels(car_model, found)
		for w in found:
			all_wheels.append(w)
			if str((w as Node).name).to_lower().contains("front"):
				front_wheels.append(w)
	else:
		var body_mat := _make_mat(Color(0.9, 0.9, 0.94), 0.45, 0.3, 0.0, 0.5)
		_add_box(car_visual, Vector3(1.7, 0.7, 3.6), Vector3(0.0, 0.65, 0.0), body_mat)
		_add_box(car_visual, Vector3(1.5, 0.55, 1.8), Vector3(0.0, 1.25, -0.2), _make_mat(Color(0.15, 0.2, 0.3), 0.3, 0.2, 0.0, 0.5))

	# 指向下一检查点的 3D 箭头（挂在 car 上，不随车身侧倾）
	arrow_root = Node3D.new()
	arrow_root.name = "DirectionArrow"
	arrow_root.position = Vector3(0.0, 3.55, 0.0)
	car.add_child(arrow_root)
	var arrow_mat := _make_mat(Color(0.32, 0.9, 1.0), 0.3, 0.2, 2.2, 0.5)
	var head := CylinderMesh.new()
	head.top_radius = 0.0
	head.bottom_radius = 0.42
	head.height = 0.95
	head.radial_segments = 4
	head.rings = 1
	_add_mesh(arrow_root, head, Vector3(0.0, 0.0, 0.42), arrow_mat, Vector3(PI * 0.5, 0.0, 0.0))
	_add_box(arrow_root, Vector3(0.26, 0.08, 0.62), Vector3(0.0, 0.0, -0.34), arrow_mat, Vector3.ZERO, false)
	_add_torus(arrow_root, 0.5, 0.58, Vector3(0.0, 0.0, 0.0), arrow_mat, Vector3.ZERO, 24, false)

	skid_mat = _make_mat(Color(0.03, 0.03, 0.04), 0.95, 0.0, 0.0, 0.1)


func _collect_wheels(node: Node, out: Array) -> void:
	if node is Node3D and str(node.name).to_lower().contains("wheel"):
		out.append(node)
	for c in node.get_children():
		_collect_wheels(c, out)


func _build_camera() -> void:
	cam = Camera3D.new()
	cam.name = "ChaseCamera"
	cam.fov = 64.0
	cam.near = 0.1
	cam.far = 260.0
	add_child(cam)
	cam.current = true


func _build_audio() -> void:
	for kind in ["pickup", "hit", "win", "lose", "click"]:
		var ap := AudioStreamPlayer.new()
		ap.name = "Sfx_" + str(kind)
		ap.stream = AssetKit.make_procedural_sfx(str(kind))
		ap.volume_db = -5.0
		add_child(ap)
		_sfx_players[kind] = ap
	_engine_player = AudioStreamPlayer.new()
	_engine_player.name = "Engine"
	_engine_player.stream = AssetKit.make_procedural_sfx("engine")
	_engine_player.volume_db = -18.0
	add_child(_engine_player)


func _play_sfx(kind: String, pitch_jitter: float = 0.06) -> void:
	var ap: AudioStreamPlayer = _sfx_players.get(kind)
	if ap == null:
		return
	ap.pitch_scale = 1.0 + randf_range(-pitch_jitter, pitch_jitter)
	ap.play()


func _update_engine(speed_ratio: float, throttle: float) -> void:
	if _engine_player == null:
		return
	if _engine_wanted and state == State.PLAYING and not _engine_player.playing:
		_engine_player.play()
	_engine_player.pitch_scale = 0.75 + speed_ratio * 0.85 + (0.06 if throttle > 0.0 else 0.0)
	_engine_player.volume_db = -17.0 + speed_ratio * 8.0 + (2.0 if throttle != 0.0 else 0.0)


# ============================================================
# 街机车辆物理
# ============================================================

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


func _update_car(delta: float) -> void:
	var throttle := float(Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP)) - float(Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN))
	var steer_in := float(Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT)) - float(Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT))
	var handbrake := Input.is_key_pressed(KEY_SPACE)
	if throttle != 0.0 or steer_in != 0.0 or handbrake:
		_engine_wanted = true

	var fwd := Vector3(sin(heading), 0.0, cos(heading))
	var right := Vector3(cos(heading), 0.0, -sin(heading))
	long_speed = vel.dot(fwd)
	lat_speed = vel.dot(right)
	var speed_ratio := clampf(absf(long_speed) / MAX_SPEED, 0.0, 1.0)

	# 纵向：W 加速 / S 先刹车再倒车 / 松油门滑行 / 空格手刹减速
	if throttle > 0.0:
		long_speed = move_toward(long_speed, MAX_SPEED, ACCEL * delta)
	elif throttle < 0.0:
		var rate := BRAKE if long_speed > 0.5 else ACCEL * 0.85
		long_speed = move_toward(long_speed, -REVERSE_SPEED, rate * delta)
	else:
		long_speed = move_toward(long_speed, 0.0, COAST_DECEL * delta)
	if handbrake:
		long_speed = move_toward(long_speed, 0.0, 5.0 * delta)

	# 转向：速度越快前轮最大转角越小；倒车自动反向；手刹更灵敏
	var steer_max := lerpf(0.62, 0.24, speed_ratio)
	steer = move_toward(steer, steer_in * steer_max, 5.5 * delta)
	var dir_sign := 1.0 if long_speed >= -0.1 else -1.0
	var agility := 1.38 if handbrake else 1.0
	var turn_rate := steer * 2.6 * agility * clampf(absf(long_speed) / 2.5, 0.0, 1.0) * dir_sign
	heading -= turn_rate * delta

	# 侧向抓地：手刹时骤降 → 甩尾漂移；松开后迅速回正
	var grip := 1.65 if handbrake else 9.0
	lat_speed = lerpf(lat_speed, 0.0, 1.0 - exp(-grip * delta))
	vel = fwd * long_speed + right * lat_speed

	# 水平位移 + 障碍 / 边界碰撞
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
	car.rotation.y = heading

	_update_visuals(delta, steer_in, handbrake, speed_ratio)
	_update_engine(speed_ratio, throttle)
	_check_checkpoints()


func _update_visuals(delta: float, steer_in: float, handbrake: bool, speed_ratio: float) -> void:
	var long_accel := (long_speed - prev_long_speed) / maxf(delta, 0.0001)
	prev_long_speed = long_speed
	# 加速抬头（rotation.x 负）、刹车点头（正）、漂移时轻微外倾
	var pitch_target := clampf(-long_accel * 0.0055, -0.075, 0.075)
	var roll_target := clampf(-steer_in * 0.11 * speed_ratio - lat_speed * 0.013, -0.22, 0.22)
	var k := 1.0 - exp(-9.0 * delta)
	car_visual.rotation.x = lerpf(car_visual.rotation.x, pitch_target, k)
	car_visual.rotation.z = lerpf(car_visual.rotation.z, roll_target, k)
	car_visual.position.y = sin(_time * 24.0) * 0.012 * speed_ratio

	# 车轮：前轮转向 + 四轮滚动（KayKit 车辆自带独立车轮节点）
	_wheel_spin += long_speed / WHEEL_RADIUS * delta
	for w in front_wheels:
		(w as Node3D).rotation.y = lerpf((w as Node3D).rotation.y, -steer_in * 0.45, 1.0 - exp(-14.0 * delta))
	for w in all_wheels:
		(w as Node3D).rotation.x = _wheel_spin

	# 漂移烟雾 + 胎痕
	_smoke_cd = maxf(_smoke_cd - delta, 0.0)
	_skid_cd = maxf(_skid_cd - delta, 0.0)
	var drifting := (handbrake and absf(long_speed) > 4.0) or absf(lat_speed) > 3.2
	if drifting and _smoke_cd <= 0.0:
		_smoke_cd = 0.07
		var rear := car.position - Vector3(sin(heading), 0.0, cos(heading)) * 1.3 + Vector3(0.0, 0.22, 0.0)
		spawn_burst(rear, Color(0.84, 0.82, 0.84), 8, 1.8, 0.15, 0.65)
	if drifting and _skid_cd <= 0.0:
		_skid_cd = 0.07
		var fwd := Vector3(sin(heading), 0.0, cos(heading))
		var right := Vector3(cos(heading), 0.0, -sin(heading))
		var rear_center := car.position - fwd * 1.15
		for side in [-1.0, 1.0]:
			var mark := _add_box(self, Vector3(0.22, 0.016, 0.62), rear_center + right * (0.62 * side) + Vector3(0.0, 0.045, 0.0), skid_mat, Vector3(0.0, heading, 0.0), false)
			get_tree().create_timer(2.2).timeout.connect(mark.queue_free)

	# HUD 速度与漂移提示
	if speed_label != null:
		var kmh := int(round(absf(long_speed) * 3.6))
		speed_label.text = str(kmh)
		if float(kmh) > top_speed_kmh:
			top_speed_kmh = float(kmh)
	if drift_label != null:
		drift_label.visible = drifting


func _check_checkpoints() -> void:
	if next_cp >= checkpoints.size():
		return
	var cp: Dictionary = checkpoints[next_cp]
	var cp_pos: Vector3 = cp["pos"]
	var dx := car.position.x - cp_pos.x
	var dz := car.position.z - cp_pos.z
	if dx * dx + dz * dz < CP_RADIUS * CP_RADIUS and absf(car.position.y - cp_pos.y) < 2.5:
		spawn_burst(cp_pos + Vector3(0.0, 3.2, 0.0), Color(0.4, 0.9, 1.0), 26, 5.6, 0.08, 0.6)
		_play_sfx("pickup")
		add_trauma(0.06)
		next_cp += 1
		if next_cp >= checkpoints.size():
			_refresh_checkpoints()
			_finish(true)
			return
		checkpoints_label.text = "检查点  %d / %d" % [next_cp, checkpoints.size()]
		_pop_label(checkpoints_label)
		_set_hint("检查点 %d / %d" % [next_cp, checkpoints.size()], 1.0)
		_refresh_checkpoints()
		HarnessBridge.report_state({"state": "playing", "checkpoints": next_cp, "time_left": snappedf(time_left, 0.1)})


func _refresh_checkpoints() -> void:
	active_ring = null
	for i in range(checkpoints.size()):
		var cp: Dictionary = checkpoints[i]
		var mat: StandardMaterial3D = cp["mat"]
		var ring: MeshInstance3D = cp["ring"]
		if i == next_cp:
			mat.albedo_color = Color(0.3, 0.9, 1.0)
			mat.emission = Color(0.3, 0.9, 1.0)
			mat.emission_energy_multiplier = 2.0
			ring.scale = Vector3.ONE
			active_ring = ring
		elif i < next_cp:
			mat.albedo_color = Color(0.3, 0.9, 0.5)
			mat.emission = Color(0.25, 0.9, 0.45)
			mat.emission_energy_multiplier = 0.55
			ring.scale = Vector3.ONE
		else:
			mat.albedo_color = Color(0.42, 0.46, 0.56)
			mat.emission = Color(0.25, 0.32, 0.42)
			mat.emission_energy_multiplier = 0.16
			ring.scale = Vector3.ONE
	if next_cp < checkpoints.size():
		var cp_pos: Vector3 = (checkpoints[next_cp] as Dictionary)["pos"]
		cp_light.position = Vector3(cp_pos.x, 5.8, cp_pos.z)
		cp_light.visible = true
		beacon.position = Vector3(cp_pos.x, 13.0, cp_pos.z)
		beacon.visible = true
		arrow_root.visible = true
	else:
		cp_light.visible = false
		beacon.visible = false
		arrow_root.visible = false


func _update_arrow() -> void:
	if arrow_root == null or not arrow_root.visible or next_cp >= checkpoints.size():
		return
	var cp_pos: Vector3 = (checkpoints[next_cp] as Dictionary)["pos"]
	var to := Vector3(cp_pos.x - car.position.x, 0.0, cp_pos.z - car.position.z)
	if to.length_squared() > 0.01:
		arrow_root.rotation.y = atan2(to.x, to.z) - heading
	arrow_root.position.y = 3.55 + sin(_time * 4.5) * 0.12


func _update_timer_label() -> void:
	if timer_label == null:
		return
	timer_label.text = "剩余  %.1f 秒" % time_left
	if time_left <= 10.0:
		timer_label.add_theme_color_override("font_color", Color(1.0, 0.42, 0.36))
		timer_label.scale = Vector2.ONE * (1.0 + 0.06 * sin(_time * 10.0))
	else:
		timer_label.add_theme_color_override("font_color", WARM)
		timer_label.scale = Vector2.ONE


func _finish(won: bool) -> void:
	if state != State.PLAYING:
		return
	state = State.WON if won else State.LOST
	if _engine_player != null:
		_engine_player.stop()
	drift_label.visible = false
	if _hint_tween != null and _hint_tween.is_valid():
		_hint_tween.kill()
	hint_label.modulate.a = 0.0
	add_trauma(0.16)
	if won:
		_play_sfx("win", 0.0)
		spawn_burst(car.position + Vector3(0.0, 1.6, 0.0), Color(1.0, 0.85, 0.4), 44, 6.6, 0.085, 0.7)
		spawn_burst(car.position + Vector3(0.0, 2.2, 0.0), Color(0.45, 0.9, 1.0), 30, 4.8, 0.075, 0.6)
		checkpoints_label.text = "检查点  %d / %d" % [TOTAL_CPS, TOTAL_CPS]
		_show_result(true, "在限时内通过了全部检查点，巡逻完成！", "用时 %.1f 秒   ·   剩余 %.1f 秒   ·   最高时速 %d km/h" % [elapsed, time_left, int(round(top_speed_kmh))])
		HarnessBridge.report_state({"state": "won", "checkpoints": TOTAL_CPS, "time": snappedf(elapsed, 0.1)})
	else:
		_play_sfx("lose", 0.0)
		_show_result(false, "时间耗尽，未能在 60 秒内完成巡逻", "已通过检查点 %d / %d   ·   最高时速 %d km/h" % [next_cp, TOTAL_CPS, int(round(top_speed_kmh))])
		HarnessBridge.report_state({"state": "lost", "checkpoints": next_cp, "time_left": 0.0})


func _restart() -> void:
	_reset_round()
	_play_sfx("click")


func _reset_round() -> void:
	state = State.PLAYING
	elapsed = 0.0
	time_left = TIME_LIMIT
	next_cp = 0
	top_speed_kmh = 0.0
	heading = START_HEADING
	vel = Vector3.ZERO
	steer = 0.0
	long_speed = 0.0
	lat_speed = 0.0
	prev_long_speed = 0.0
	_wheel_spin = 0.0
	_smoke_cd = 0.0
	_skid_cd = 0.0
	_trauma = 0.0
	_shake_t = 0.0
	_engine_wanted = false
	car.position = START_POS
	car.rotation.y = START_HEADING
	car_visual.rotation = Vector3.ZERO
	car_visual.position = Vector3.ZERO
	if _engine_player != null:
		_engine_player.stop()
	_refresh_checkpoints()
	_update_arrow()
	_update_camera(1.0, 0.0, true)

	checkpoints_label.text = "检查点  0 / %d" % TOTAL_CPS
	checkpoints_label.scale = Vector2.ONE
	speed_label.text = "0"
	drift_label.visible = false
	_update_timer_label()
	result_center.visible = false
	hint_label.modulate.a = 0.0
	HarnessBridge.report_state({"state": "playing", "checkpoints": 0, "time_left": TIME_LIMIT})


func _update_ambient(delta: float) -> void:
	# 当前检查点脉冲 + 金币旋转
	for i in range(checkpoints.size()):
		var cp: Dictionary = checkpoints[i]
		var coin: Node3D = cp["coin"]
		var phase: float = cp["phase"]
		coin.rotation.y += delta * (2.8 if i == next_cp else 0.9)
		coin.position.y = 9.5 + sin(_time * 2.6 + phase) * 0.18
		var cs := 1.0 + (0.12 * sin(_time * 4.2) if i == next_cp else 0.0)
		coin.scale = Vector3.ONE * cs
	if active_ring != null:
		active_ring.scale = Vector3.ONE * (1.0 + sin(_time * 4.6) * 0.045)
		var mat: StandardMaterial3D = checkpoints[next_cp]["mat"]
		mat.emission_energy_multiplier = 1.9 + 0.7 * (0.5 + 0.5 * sin(_time * 4.6))
	if beacon != null and beacon.visible:
		var bs := 1.0 + 0.12 * sin(_time * 5.0)
		beacon.scale = Vector3(bs, 1.0, bs)


func _update_camera(delta: float, speed_ratio: float, snap: bool) -> void:
	if cam == null or car == null:
		return
	var fwd := Vector3(sin(heading), 0.0, cos(heading))
	var desired := car.position - fwd * (7.4 + speed_ratio * 1.6) + Vector3(0.0, 3.05 + speed_ratio * 0.35, 0.0)
	if snap:
		cam.position = desired
	else:
		cam.position = cam.position.lerp(desired, 1.0 - exp(-5.5 * delta))
	var look := car.position + fwd * 2.4 + Vector3(0.0, 1.15, 0.0)
	cam.look_at(look, Vector3.UP)
	var want_fov := 64.0 + speed_ratio * 10.0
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


func spawn_burst(pos: Vector3, color: Color, amount: int = 20, speed: float = 4.6, size: float = 0.065, life: float = 0.55) -> void:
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
	p.gravity = Vector3(0.0, -6.0, 0.0)
	p.damping_min = 1.0
	p.damping_max = 2.0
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
	mat.emission_energy_multiplier = 1.4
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


func _pop_label(lbl: Control) -> void:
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

	# 左上：标题 + 检查点 + 倒计时
	var card := _make_pill(Color(0.05, 0.06, 0.1, 0.8), Color(ACCENT.r, ACCENT.g, ACCENT.b, 0.5))
	card.position = Vector2(24.0, 22.0)
	root.add_child(card)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 5)
	v.mouse_filter = Control.MOUSE_FILTER_IGNORE
	card.add_child(v)
	v.add_child(_make_label("都市巡警竞速", 25, Color(1.0, 0.96, 0.92)))
	checkpoints_label = _make_label("检查点  0 / 6", 21, ACCENT.lightened(0.2))
	v.add_child(checkpoints_label)
	timer_label = _make_label("剩余  60.0 秒", 21, WARM)
	timer_label.pivot_offset = Vector2(70.0, 14.0)
	v.add_child(timer_label)

	# 右下：速度表 + 漂移提示
	var spd := _make_pill(Color(0.05, 0.06, 0.1, 0.8), Color(ACCENT.r, ACCENT.g, ACCENT.b, 0.45), 18, 22.0, 12.0)
	spd.set_anchors_preset(Control.PRESET_BOTTOM_RIGHT)
	spd.offset_left = -232.0
	spd.offset_right = -24.0
	spd.offset_top = -128.0
	spd.offset_bottom = -24.0
	spd.grow_horizontal = Control.GROW_DIRECTION_BEGIN
	spd.grow_vertical = Control.GROW_DIRECTION_BEGIN
	root.add_child(spd)
	var sv := VBoxContainer.new()
	sv.add_theme_constant_override("separation", 0)
	sv.alignment = BoxContainer.ALIGNMENT_CENTER
	sv.mouse_filter = Control.MOUSE_FILTER_IGNORE
	spd.add_child(sv)
	var sh := HBoxContainer.new()
	sh.alignment = BoxContainer.ALIGNMENT_CENTER
	sh.add_theme_constant_override("separation", 8)
	sh.mouse_filter = Control.MOUSE_FILTER_IGNORE
	sv.add_child(sh)
	speed_label = _make_label("0", 44, Color(0.96, 0.98, 1.0))
	sh.add_child(speed_label)
	var unit := _make_label("km/h", 17, Color(0.7, 0.82, 0.95))
	unit.size_flags_vertical = Control.SIZE_SHRINK_END
	sh.add_child(unit)
	drift_label = _make_label("漂移！", 16, Color(1.0, 0.78, 0.35))
	drift_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	drift_label.visible = false
	sv.add_child(drift_label)

	# 中下：事件提示
	var hint_band := CenterContainer.new()
	hint_band.set_anchors_preset(Control.PRESET_BOTTOM_WIDE)
	hint_band.offset_top = -134.0
	hint_band.offset_bottom = -94.0
	hint_band.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(hint_band)
	hint_label = _make_label("", 22, Color(1.0, 0.9, 0.58))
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
	hint_pill.add_child(_make_label("W 加速  ·  S 刹车/倒车  ·  A/D 转向  ·  Space 漂移  ·  R 重开", 15, Color(0.92, 0.95, 1.0)))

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
	result_title = _make_label("巡逻完成！", 42, Color(0.55, 1.0, 0.68))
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
	result_title.text = "巡逻完成！" if won else "时间到！"
	result_title.add_theme_color_override("font_color", Color(0.55, 1.0, 0.68) if won else Color(1.0, 0.55, 0.5))
	result_sub.text = sub
	result_stats.text = stats
	result_center.visible = true
