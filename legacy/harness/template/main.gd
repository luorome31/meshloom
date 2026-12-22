extends Node3D
# 主游戏场景：运行时程序化搭建世界、主体、玩法、界面与音效。
# 可编辑地图在 res://map.gd，自定义玩法在 res://rules.gd，动作参数在 res://animation.gd。

const MapData = preload("res://map.gd")
const SubjectBuilder = preload("res://subject.gd")
const AnimationScript = preload("res://animation.gd")
const RulesScript = preload("res://rules.gd")

const MECHANIC_NAMES := {"collect": "收集", "unlock": "开锁", "race": "竞速", "avoid": "躲避"}
const ROLE_NAMES := {"player": "角色", "item": "道具", "vehicle": "载具", "enemy": "敌人"}
const FALLBACK_TIPS := "WASD / 方向键 移动 · 鼠标拖动 旋转视角 · 滚轮 缩放 · R 重新开始"

# ---- 游戏状态（供 rules.gd 访问）----
var config: Dictionary = {}
var map_data: Dictionary = {}
var player: Node3D = null
var subject: Node3D = null
var speed: float = 5.0
var score: int = 0
var time_left: float = 60.0
var mechanic: String = "collect"
var role: String = "player"
var count: int = 5
var state: String = "ready"
var rules: Node = null

# ---- 内部状态 ----
var bounds: float = 13.0
var spawn_pos: Vector3 = Vector3(0.0, 0.0, 8.0)
var goal_pos: Vector3 = Vector3(0.0, 0.0, -10.5)
var goal_radius: float = 1.8
var player_radius: float = 0.55
var velocity: Vector3 = Vector3.ZERO
var yaw: float = 0.0
var pitch: float = 0.36
var zoom: float = 1.0
var base_dist: float = 6.6
var top_cam: bool = false
var camera: Camera3D = null
var dragging: bool = false
var turn_input: float = 0.0
var drive_speed: float = 0.0
var items: Array = []
var obstacles: Array = []
var enemies: Array = []
var gate_node: Node3D = null
var gate_panel: Node3D = null
var gate_tween: Tween = null
var gate_open: bool = false
var goal_marker: Node3D = null
var goal_marker_base_y: float = 3.9
var next_checkpoint: int = 0
var invuln: float = 0.0
var shake: float = 0.0
var elapsed: float = 0.0
var game_time: float = 0.0
var lives: int = 3
var hint_timer: float = 0.0
var gate_hint_cd: float = 0.0
var result_reason: String = ""
var draft: bool = false
var subject_name: String = ""
var accent_color: Color = Color(0.31, 0.76, 0.97)
var subject_color: Color = Color(0.31, 0.76, 0.97)
var ground_color: Color = Color(0.2, 0.32, 0.25)
var sky_color: Color = Color(0.1, 0.16, 0.26)
var subject_texture: Texture2D = null
var subject_json: Dictionary = {}
var player_visual: Node3D = null
var main_anim = null
var exhaust: CPUParticles3D = null

# ---- 界面 ----
var hud_root: Control = null
var start_panel: Control = null
var result_panel: Control = null
var title_label: Label = null
var goal_label: Label = null
var progress_label: Label = null
var timer_label: Label = null
var lives_label: Label = null
var hint_label: Label = null
var result_title: Label = null
var result_detail: Label = null
var start_button: Button = null
var restart_button: Button = null
var ui_font: Font = null

# ---- 音效 ----
var sfx: Dictionary = {}


func _ready() -> void:
	_load_data()
	_build_environment()
	_build_arena()
	_build_decor()
	_build_obstacles()
	_build_goal()
	_build_entities()
	_build_items()
	_build_enemies()
	_build_rules()
	_build_audio()
	_build_hud()
	_update_camera(1.0)
	_refresh_hud()
	_emit_ready_signal()


func _emit_ready_signal() -> void:
	await get_tree().process_frame
	await get_tree().process_frame
	if not config.is_empty() and not subject_json.is_empty() and FileAccess.file_exists("res://version.txt"):
		print("HARNESS_READY ", _read_version(), " ", mechanic, " ", speed)
	else:
		push_error("Missing exported game configuration")


# ============================================================
# 数据加载
# ============================================================

func _read_json(path: String, fallback: Dictionary) -> Dictionary:
	if not FileAccess.file_exists(path):
		return fallback.duplicate(true)
	var f := FileAccess.open(path, FileAccess.READ)
	if f == null:
		return fallback.duplicate(true)
	var parsed = JSON.parse_string(f.get_as_text())
	if typeof(parsed) == TYPE_DICTIONARY:
		return parsed
	return fallback.duplicate(true)


func _read_version() -> String:
	if FileAccess.file_exists("res://version.txt"):
		var f := FileAccess.open("res://version.txt", FileAccess.READ)
		if f != null:
			var v := f.get_as_text().strip_edges()
			if v != "":
				return v
	return str(config.get("version", "1"))


func _parse_color(text: String, fallback: Color) -> Color:
	var s := text.strip_edges()
	if s == "":
		return fallback
	return Color.from_string(s, fallback)


func _load_data() -> void:
	config = _read_json("res://config.json", {})
	subject_json = _read_json("res://subject.json", {})
	map_data = MapData.get_data()
	mechanic = str(config.get("mechanic", "collect"))
	if not MECHANIC_NAMES.has(mechanic):
		mechanic = "collect"
	role = str(config.get("role", "player"))
	if not ROLE_NAMES.has(role):
		role = "player"
	speed = max(1.0, float(config.get("speed", 5.0)))
	count = max(1, int(config.get("count", 5)))
	time_left = max(5.0, float(config.get("duration", 60.0)))
	subject_name = str(config.get("subject", ""))
	if subject_name == "":
		subject_name = str(config.get("title", "主体"))
	accent_color = _parse_color(str(config.get("color", "#4fc3f7")), Color(0.31, 0.76, 0.97))
	subject_color = _parse_color(str(subject_json.get("color", "")), accent_color)
	var pal = config.get("palette", {})
	if typeof(pal) != TYPE_DICTIONARY:
		pal = {}
	ground_color = _parse_color(str(pal.get("ground", "#33503f")), Color(0.2, 0.31, 0.25))
	sky_color = _parse_color(str(pal.get("sky", "#2a4a6b")), Color(0.16, 0.29, 0.42))
	top_cam = str(config.get("camera", "follow")) == "top"
	if top_cam:
		pitch = 1.06
		base_dist = 16.0
	else:
		pitch = 0.36
		base_dist = 6.6
	yaw = 0.0
	spawn_pos = map_data.get("spawn", Vector3(0.0, 0.0, 8.0))
	goal_pos = map_data.get("goal", Vector3(0.0, 0.0, -10.5))
	goal_radius = float(map_data.get("goal_radius", 1.8))
	bounds = float(map_data.get("bounds", 13.0))
	draft = bool(subject_json.get("draft", false))
	player_radius = float(subject_json.get("radius", 0.5))
	if mechanic == "avoid":
		player_radius = 0.5
	player_radius = clamp(player_radius, 0.3, 0.95)


# ============================================================
# 场景搭建
# ============================================================

func _make_mat(color: Color, emission: float = 0.0, roughness: float = 0.7) -> StandardMaterial3D:
	var mat := StandardMaterial3D.new()
	mat.albedo_color = color
	mat.roughness = roughness
	mat.metallic = 0.05
	if emission > 0.0:
		mat.emission_enabled = true
		mat.emission = color
		mat.emission_energy_multiplier = emission
	return mat


func _add_mesh(parent: Node3D, mesh: Mesh, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO, scl: Vector3 = Vector3.ONE) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.position = pos
	mi.rotation = rot
	mi.scale = scl
	mi.material_override = mat
	parent.add_child(mi)
	return mi


func _add_box(parent: Node3D, size: Vector3, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO) -> MeshInstance3D:
	var m := BoxMesh.new()
	m.size = size
	return _add_mesh(parent, m, pos, mat, rot)


func _add_sphere(parent: Node3D, radius: float, pos: Vector3, mat: Material, scl: Vector3 = Vector3.ONE) -> MeshInstance3D:
	var m := SphereMesh.new()
	m.radius = radius
	m.height = radius * 2.0
	m.radial_segments = 18
	m.rings = 9
	return _add_mesh(parent, m, pos, mat, Vector3.ZERO, scl)


func _add_cylinder(parent: Node3D, top_r: float, bottom_r: float, height: float, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO) -> MeshInstance3D:
	var m := CylinderMesh.new()
	m.top_radius = top_r
	m.bottom_radius = bottom_r
	m.height = height
	m.radial_segments = 16
	m.rings = 2
	return _add_mesh(parent, m, pos, mat, rot)


func _add_torus(parent: Node3D, inner_r: float, outer_r: float, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO) -> MeshInstance3D:
	var m := TorusMesh.new()
	m.inner_radius = inner_r
	m.outer_radius = outer_r
	m.rings = 24
	m.ring_segments = 12
	return _add_mesh(parent, m, pos, mat, rot)


func _build_environment() -> void:
	var env := Environment.new()
	env.background_mode = Environment.BG_SKY
	var sky := Sky.new()
	var sky_mat := ProceduralSkyMaterial.new()
	sky_mat.sky_top_color = sky_color.darkened(0.3)
	sky_mat.sky_horizon_color = sky_color.lightened(0.2)
	sky_mat.ground_bottom_color = ground_color.darkened(0.3)
	sky_mat.ground_horizon_color = sky_color.lightened(0.05)
	sky_mat.sun_angle_max = 18.0
	sky_mat.sun_curve = 0.12
	sky.sky_material = sky_mat
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_energy = 0.85
	env.tonemap_mode = Environment.TONE_MAPPER_FILMIC
	env.fog_enabled = false
	var we := WorldEnvironment.new()
	we.environment = env
	add_child(we)
	var sun := DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-52.0, -35.0, 0.0)
	sun.light_energy = 1.2
	sun.light_color = Color(1.0, 0.96, 0.88)
	sun.shadow_enabled = true
	add_child(sun)


func _build_arena() -> void:
	var span: float = (bounds + 3.6) * 2.0
	# 外围大地面，避免镜头看到地图边缘之外的空洞
	var outer := MeshInstance3D.new()
	var opm := PlaneMesh.new()
	opm.size = Vector2(180.0, 180.0)
	outer.mesh = opm
	outer.material_override = _make_mat(ground_color.darkened(0.12), 0.0, 0.96)
	outer.position = Vector3(0.0, -0.02, 0.0)
	add_child(outer)
	var ground := MeshInstance3D.new()
	var pm := PlaneMesh.new()
	pm.size = Vector2(span, span)
	ground.mesh = pm
	ground.material_override = _make_mat(ground_color, 0.0, 0.94)
	add_child(ground)
	# 网格线，帮助判断移动与距离
	var line_mat := _make_mat(ground_color.lightened(0.16), 0.0, 0.9)
	for i in range(-3, 4):
		var lx := MeshInstance3D.new()
		var bmx := BoxMesh.new()
		bmx.size = Vector3(0.06, 0.02, (bounds + 1.0) * 2.0)
		lx.mesh = bmx
		lx.material_override = line_mat
		lx.position = Vector3(float(i) * 4.0, 0.012, 0.0)
		add_child(lx)
		var lz := MeshInstance3D.new()
		var bmz := BoxMesh.new()
		bmz.size = Vector3((bounds + 1.0) * 2.0, 0.02, 0.06)
		lz.mesh = bmz
		lz.material_override = line_mat
		lz.position = Vector3(0.0, 0.013, float(i) * 4.0)
		add_child(lz)
	# 四周边界墙
	var wall_mat := _make_mat(ground_color.darkened(0.35).lerp(Color(0.2, 0.25, 0.35), 0.4), 0.0, 0.85)
	var trim_mat := _make_mat(accent_color, 0.45, 0.5)
	var wall_h := 1.0
	var wall_t := 0.7
	var wpos: float = bounds + 3.4
	var long_len: float = (bounds + 3.4) * 2.0
	_add_box(self, Vector3(long_len, wall_h, wall_t), Vector3(0.0, wall_h * 0.5, -wpos), wall_mat)
	_add_box(self, Vector3(long_len, wall_h, wall_t), Vector3(0.0, wall_h * 0.5, wpos), wall_mat)
	_add_box(self, Vector3(wall_t, wall_h, long_len), Vector3(-wpos, wall_h * 0.5, 0.0), wall_mat)
	_add_box(self, Vector3(wall_t, wall_h, long_len), Vector3(wpos, wall_h * 0.5, 0.0), wall_mat)
	_add_box(self, Vector3(long_len, 0.08, 0.18), Vector3(0.0, wall_h + 0.04, -wpos), trim_mat)
	_add_box(self, Vector3(long_len, 0.08, 0.18), Vector3(0.0, wall_h + 0.04, wpos), trim_mat)
	_add_box(self, Vector3(0.18, 0.08, long_len), Vector3(-wpos, wall_h + 0.04, 0.0), trim_mat)
	_add_box(self, Vector3(0.18, 0.08, long_len), Vector3(wpos, wall_h + 0.04, 0.0), trim_mat)


func _build_decor() -> void:
	var decor_list = map_data.get("decor", [])
	if typeof(decor_list) != TYPE_ARRAY:
		return
	var trunk_mat := _make_mat(Color(0.32, 0.22, 0.14), 0.0, 0.9)
	var leaf_mat := _make_mat(ground_color.lightened(0.18).lerp(Color(0.2, 0.55, 0.3), 0.4), 0.0, 0.85)
	var rock_mat := _make_mat(Color(0.42, 0.45, 0.5), 0.0, 0.9)
	var crystal_mat := _make_mat(accent_color.lightened(0.15), 1.4, 0.35)
	for d in decor_list:
		if typeof(d) != TYPE_DICTIONARY:
			continue
		var pos: Vector3 = d.get("pos", Vector3.ZERO)
		var kind := str(d.get("kind", "tree"))
		var scl := float(d.get("scale", 1.0))
		var node := Node3D.new()
		node.position = Vector3(pos.x, 0.0, pos.z)
		node.scale = Vector3.ONE * scl
		add_child(node)
		if kind == "rock":
			_add_sphere(node, 0.75, Vector3(0.0, 0.45, 0.0), rock_mat, Vector3(1.2, 0.75, 1.0))
			_add_sphere(node, 0.45, Vector3(0.6, 0.28, 0.25), rock_mat, Vector3(1.0, 0.8, 0.9))
		elif kind == "crystal":
			_add_cylinder(node, 0.0, 0.42, 1.6, Vector3(0.0, 0.8, 0.0), crystal_mat)
			_add_cylinder(node, 0.0, 0.25, 1.0, Vector3(0.45, 0.5, 0.1), crystal_mat, Vector3(0.15, 0.0, -0.25))
			_add_cylinder(node, 0.0, 0.22, 0.85, Vector3(-0.4, 0.42, -0.15), crystal_mat, Vector3(-0.1, 0.0, 0.3))
		else:
			_add_cylinder(node, 0.14, 0.2, 1.3, Vector3(0.0, 0.65, 0.0), trunk_mat)
			_add_cylinder(node, 0.0, 0.85, 1.5, Vector3(0.0, 1.85, 0.0), leaf_mat)
			_add_cylinder(node, 0.0, 0.62, 1.2, Vector3(0.0, 2.65, 0.0), leaf_mat)


func _build_obstacles() -> void:
	obstacles.clear()
	var obs_list = map_data.get("obstacles", [])
	if typeof(obs_list) != TYPE_ARRAY:
		return
	var body_mat := _make_mat(ground_color.lightened(0.12).lerp(Color(0.36, 0.42, 0.52), 0.4), 0.0, 0.82)
	var cap_mat := _make_mat(accent_color.darkened(0.05), 0.3, 0.5)
	for o in obs_list:
		if typeof(o) != TYPE_DICTIONARY:
			continue
		var pos: Vector3 = o.get("pos", Vector3(0.0, 0.75, 0.0))
		var size: Vector3 = o.get("size", Vector3(1.0, 1.5, 1.0))
		obstacles.append({"pos": pos, "size": size})
		_add_box(self, size, pos, body_mat)
		_add_box(self, Vector3(size.x * 0.96, 0.08, size.z * 0.96), Vector3(pos.x, pos.y + size.y * 0.5 + 0.03, pos.z), cap_mat)


func _build_goal() -> void:
	gate_node = Node3D.new()
	gate_node.name = "Goal"
	gate_node.position = Vector3(goal_pos.x, 0.0, goal_pos.z)
	add_child(gate_node)
	var stone_mat := _make_mat(Color(0.4, 0.44, 0.52), 0.0, 0.75)
	if mechanic == "unlock":
		_add_box(gate_node, Vector3(0.5, 2.6, 0.5), Vector3(-1.5, 1.3, 0.0), stone_mat)
		_add_box(gate_node, Vector3(0.5, 2.6, 0.5), Vector3(1.5, 1.3, 0.0), stone_mat)
		_add_box(gate_node, Vector3(3.5, 0.35, 0.6), Vector3(0.0, 2.75, 0.0), stone_mat)
		gate_panel = Node3D.new()
		gate_panel.name = "GatePanel"
		gate_node.add_child(gate_panel)
		var panel_mat := _make_mat(accent_color.darkened(0.3), 0.4, 0.45)
		_add_box(gate_panel, Vector3(2.5, 2.45, 0.24), Vector3(0.0, 1.25, 0.0), panel_mat)
		var lock_mat := _make_mat(Color(1.0, 0.84, 0.35), 1.0, 0.35)
		_add_box(gate_panel, Vector3(0.56, 0.5, 0.14), Vector3(0.0, 1.42, 0.18), lock_mat)
		_add_torus(gate_panel, 0.16, 0.25, Vector3(0.0, 1.82, 0.18), lock_mat, Vector3(PI * 0.5, 0.0, 0.0))
	elif mechanic == "race":
		_add_box(gate_node, Vector3(0.45, 3.1, 0.45), Vector3(-2.0, 1.55, 0.0), stone_mat)
		_add_box(gate_node, Vector3(0.45, 3.1, 0.45), Vector3(2.0, 1.55, 0.0), stone_mat)
		_add_box(gate_node, Vector3(4.6, 0.32, 0.5), Vector3(0.0, 3.3, 0.0), stone_mat)
		var white_mat := _make_mat(Color(0.94, 0.95, 0.97), 0.25, 0.5)
		var dark_mat := _make_mat(Color(0.08, 0.09, 0.12), 0.0, 0.5)
		for i in range(6):
			var bx: float = -1.55 + float(i) * 0.62
			_add_box(gate_node, Vector3(0.6, 0.5, 0.14), Vector3(bx, 2.86, 0.0), white_mat if i % 2 == 0 else dark_mat)
	elif mechanic == "avoid":
		var exit_mat := _make_mat(Color(0.3, 0.95, 0.5), 1.2, 0.4)
		_add_torus(gate_node, 1.05, 1.32, Vector3(0.0, 1.5, 0.0), exit_mat, Vector3(PI * 0.5, 0.0, 0.0))
		_add_cylinder(gate_node, 0.05, 0.05, 5.0, Vector3(0.0, 2.5, 0.0), _make_mat(Color(0.3, 0.95, 0.5), 0.6, 0.5))
	else:
		var portal_mat := _make_mat(accent_color, 0.9, 0.4)
		_add_torus(gate_node, 1.05, 1.32, Vector3(0.0, 1.5, 0.0), portal_mat, Vector3(PI * 0.5, 0.0, 0.0))
	# 目标上方悬浮标记
	goal_marker = Node3D.new()
	goal_marker.name = "GoalMarker"
	goal_marker_base_y = 4.15
	goal_marker.position = Vector3(0.0, goal_marker_base_y, 0.0)
	gate_node.add_child(goal_marker)
	var marker_color := Color(0.4, 1.0, 0.6) if mechanic == "avoid" else Color(1.0, 0.86, 0.35)
	_add_cylinder(goal_marker, 0.3, 0.0, 0.55, Vector3.ZERO, _make_mat(marker_color, 1.2, 0.3))


func _build_entities() -> void:
	player = Node3D.new()
	player.name = "Player"
	player.position = Vector3(spawn_pos.x, 0.0, spawn_pos.z)
	player.rotation.y = PI
	add_child(player)
	if ResourceLoader.exists("res://assets/reference.png"):
		var res = load("res://assets/reference.png")
		if res is Texture2D:
			subject_texture = res
	var cfg := {
		"role": role,
		"color": subject_color,
		"use_model": bool(subject_json.get("use_model", false)),
		"yaw_degrees": float(subject_json.get("yaw_degrees", 0.0)),
		"model": str(subject_json.get("model", "res://assets/subject_model.bin")),
		"height": float(subject_json.get("height", 1.6)),
		"draft": draft,
	}
	if mechanic == "avoid" or role == "item":
		player_visual = SubjectBuilder.build_explorer(Color(0.92, 0.96, 1.0), accent_color)
		player.add_child(player_visual)
		subject = null
		main_anim = AnimationScript.new()
		main_anim.setup(player_visual, "player")
	else:
		var built: Node3D = SubjectBuilder.build_subject(cfg, subject_texture)
		player.add_child(built)
		subject = built
		player_visual = built
		main_anim = AnimationScript.new()
		main_anim.setup(built, role)
	# 主体附近补光，保证暗色场景也能看清
	var glow := OmniLight3D.new()
	glow.light_color = accent_color.lightened(0.2)
	glow.light_energy = 0.45
	glow.omni_range = 5.0
	glow.position = Vector3(0.0, 1.8, 0.0)
	player.add_child(glow)
	# 载具尾气粒子
	if role == "vehicle" and mechanic != "avoid":
		exhaust = CPUParticles3D.new()
		exhaust.amount = 14
		exhaust.lifetime = 0.5
		exhaust.emitting = false
		exhaust.local_coords = false
		exhaust.direction = Vector3(0.0, 0.25, -1.0)
		exhaust.spread = 18.0
		exhaust.initial_velocity_min = 1.0
		exhaust.initial_velocity_max = 2.0
		exhaust.gravity = Vector3(0.0, 1.2, 0.0)
		exhaust.scale_amount_min = 0.06
		exhaust.scale_amount_max = 0.14
		var em := SphereMesh.new()
		em.radius = 0.5
		em.height = 1.0
		em.radial_segments = 6
		em.rings = 3
		em.material = _make_mat(Color(0.75, 0.8, 0.9), 0.3, 0.9)
		exhaust.mesh = em
		exhaust.position = Vector3(0.0, 0.38, -0.95)
		player.add_child(exhaust)
	# 相机
	camera = Camera3D.new()
	camera.name = "Camera"
	camera.fov = 74.0 if top_cam else 62.0
	camera.near = 0.1
	camera.far = 120.0
	camera.current = true
	add_child(camera)


func _positions_for(n: int) -> Array:
	var src = map_data.get("items", [])
	var out: Array = []
	for i in range(n):
		if typeof(src) == TYPE_ARRAY and i < src.size():
			out.append({"pos": src[i], "fallback": false})
		else:
			var ang: float = float(i) * 2.399963
			var rad: float = 4.5 + float(i % 3) * 2.2
			var p := Vector3(cos(ang) * rad, 0.0, sin(ang) * rad)
			out.append({"pos": p, "fallback": true})
	return out


func _avoid_obstacles(p: Vector3, margin: float) -> Vector3:
	var out := Vector3(p.x, 0.0, p.z)
	for ob in obstacles:
		var c: Vector3 = ob["pos"]
		var half: Vector3 = ob["size"] * 0.5
		if abs(out.x - c.x) < half.x + margin and abs(out.z - c.z) < half.z + margin:
			if out.x >= c.x:
				out.x = c.x + half.x + margin
			else:
				out.x = c.x - half.x - margin
	return out


func _make_orb_visual(color: Color) -> Node3D:
	var v := Node3D.new()
	_add_sphere(v, 0.36, Vector3.ZERO, _make_mat(color, 0.85, 0.3))
	_add_sphere(v, 0.17, Vector3.ZERO, _make_mat(color.lightened(0.55), 1.1, 0.25))
	_add_torus(v, 0.52, 0.64, Vector3.ZERO, _make_mat(color.lightened(0.25), 0.7, 0.35))
	return v


func _make_key_visual(color: Color) -> Node3D:
	var v := Node3D.new()
	var gold: Color = color.lerp(Color(1.0, 0.82, 0.3), 0.65)
	var mat := _make_mat(gold, 0.8, 0.35)
	_add_torus(v, 0.2, 0.33, Vector3(0.0, 0.38, 0.0), mat, Vector3(PI * 0.5, 0.0, 0.0))
	_add_cylinder(v, 0.075, 0.075, 0.72, Vector3(0.0, -0.08, 0.0), mat)
	_add_box(v, Vector3(0.22, 0.09, 0.09), Vector3(0.11, -0.3, 0.0), mat)
	_add_box(v, Vector3(0.16, 0.09, 0.09), Vector3(0.08, -0.14, 0.0), mat)
	return v


func _make_checkpoint_visual(mat: StandardMaterial3D) -> Node3D:
	var v := Node3D.new()
	_add_torus(v, 1.05, 1.3, Vector3(0.0, 1.45, 0.0), mat, Vector3(PI * 0.5, 0.0, 0.0))
	_add_cylinder(v, 0.04, 0.04, 4.6, Vector3(0.0, 2.3, 0.0), mat)
	_add_box(v, Vector3(0.6, 0.1, 0.6), Vector3(0.0, 0.05, 0.0), mat)
	return v


func _build_items() -> void:
	items.clear()
	next_checkpoint = 0
	if mechanic == "avoid":
		return
	var positions: Array = _positions_for(count)
	for i in range(positions.size()):
		var entry: Dictionary = positions[i]
		var p: Vector3 = entry["pos"]
		if bool(entry["fallback"]):
			p = _avoid_obstacles(p, 1.4)
		var node := Node3D.new()
		node.name = "Item%d" % i
		node.position = Vector3(p.x, 0.0, p.z)
		add_child(node)
		if role == "item" and mechanic in ["collect", "unlock"]:
			var cfg := subject_json.duplicate()
			cfg["height"] = 1.1
			cfg["color"] = subject_color
			var prop: Node3D = SubjectBuilder.build_subject(cfg, subject_texture)
			prop.position.y = 0.55
			node.add_child(prop)
			if i == 0:
				subject = node
			items.append({"node": node, "vis": prop, "pos": node.position, "taken": false, "radius": 1.2, "base_y": 0.55, "kind": "key"})
		elif mechanic == "collect":
			var vis := _make_orb_visual(accent_color)
			vis.position = Vector3(0.0, 1.0, 0.0)
			node.add_child(vis)
			items.append({"node": node, "vis": vis, "pos": Vector3(p.x, 0.0, p.z), "taken": false, "radius": 1.15, "base_y": 1.0, "kind": "orb"})
		elif mechanic == "unlock":
			var kvis := _make_key_visual(accent_color)
			kvis.position = Vector3(0.0, 1.25, 0.0)
			kvis.scale = Vector3(1.25, 1.25, 1.25)
			node.add_child(kvis)
			items.append({"node": node, "vis": kvis, "pos": Vector3(p.x, 0.0, p.z), "taken": false, "radius": 1.15, "base_y": 1.25, "kind": "key"})
		else:
			var mat := _make_mat(Color(0.35, 0.4, 0.48), 0.2, 0.45)
			var cvis := _make_checkpoint_visual(mat)
			node.add_child(cvis)
			items.append({"node": node, "vis": cvis, "pos": Vector3(p.x, 0.0, p.z), "taken": false, "radius": 1.8, "base_y": 0.0, "kind": "checkpoint", "mat": mat})
	if mechanic == "race":
		_update_checkpoint_visuals()


func _update_checkpoint_visuals() -> void:
	for i in range(items.size()):
		var it: Dictionary = items[i]
		if not it.has("mat"):
			continue
		var mat: StandardMaterial3D = it["mat"]
		if i < next_checkpoint:
			mat.albedo_color = Color(0.3, 0.85, 0.5)
			mat.emission = Color(0.25, 0.9, 0.45)
			mat.emission_energy_multiplier = 0.45
		elif i == next_checkpoint:
			mat.albedo_color = accent_color
			mat.emission = accent_color
			mat.emission_energy_multiplier = 1.3
		else:
			mat.albedo_color = Color(0.35, 0.4, 0.48)
			mat.emission = Color(0.2, 0.25, 0.3)
			mat.emission_energy_multiplier = 0.1


func _build_enemies() -> void:
	enemies.clear()
	if mechanic != "avoid":
		return
	var lanes = map_data.get("enemies", [])
	var n: int = count
	var cfg := {
		"role": "enemy",
		"color": subject_color,
		"use_model": bool(subject_json.get("use_model", false)),
		"yaw_degrees": float(subject_json.get("yaw_degrees", 0.0)),
		"model": str(subject_json.get("model", "res://assets/subject_model.bin")),
		"height": float(subject_json.get("height", 1.45)),
		"draft": draft,
	}
	for i in range(n):
		var origin := Vector3(-6.0 + float(i % 3) * 6.0, 0.0, -4.0 + float(i / 3) * 3.0)
		var axis := Vector3(1.0, 0.0, 0.0)
		var rng := 4.0
		var espd := 2.3
		if typeof(lanes) == TYPE_ARRAY and i < lanes.size() and typeof(lanes[i]) == TYPE_DICTIONARY:
			var lane: Dictionary = lanes[i]
			origin = lane.get("origin", origin)
			axis = lane.get("axis", axis)
			rng = float(lane.get("range", rng))
			espd = float(lane.get("speed", espd))
		if axis.length() < 0.01:
			axis = Vector3(1.0, 0.0, 0.0)
		axis = axis.normalized()
		var node := Node3D.new()
		node.name = "Enemy%d" % i
		node.position = Vector3(origin.x, 0.0, origin.z)
		add_child(node)
		var vis: Node3D = SubjectBuilder.build_subject(cfg, subject_texture)
		node.add_child(vis)
		var anim = AnimationScript.new()
		anim.setup(vis, "enemy")
		enemies.append({
			"node": node,
			"visual": vis,
			"anim": anim,
			"origin": Vector3(origin.x, 0.0, origin.z),
			"axis": axis,
			"range": max(rng, 0.5),
			"speed": max(espd, 0.5),
			"phase": float(i) * 1.9,
			"radius": 0.75,
		})
	if enemies.size() > 0:
		subject = enemies[0]["node"]


func _build_rules() -> void:
	rules = RulesScript.new()
	rules.name = "Rules"
	add_child(rules)
	rules.set("game", self)


func _build_audio() -> void:
	var names := ["pickup", "unlock", "checkpoint", "hit", "win", "lose", "click"]
	for n in names:
		var path := "res://assets/audio/%s.wav" % n
		if not ResourceLoader.exists(path):
			continue
		var stream = load(path)
		if stream is AudioStream:
			var ap := AudioStreamPlayer.new()
			ap.name = "Sfx_" + n
			ap.stream = stream
			ap.volume_db = -3.0
			add_child(ap)
			sfx[n] = ap


func _play_sfx(sfx_name: String) -> void:
	if sfx.has(sfx_name):
		var ap: AudioStreamPlayer = sfx[sfx_name]
		if ap != null:
			ap.play()


# ============================================================
# 界面
# ============================================================

func _style_panel(panel: PanelContainer, bg: Color, border: Color, margin: int = 14) -> void:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(12)
	sb.content_margin_left = margin
	sb.content_margin_right = margin
	sb.content_margin_top = margin - 2
	sb.content_margin_bottom = margin - 2
	panel.add_theme_stylebox_override("panel", sb)


func _style_button(btn: Button, size_px: int = 22) -> void:
	var text_col := Color(0.04, 0.07, 0.1) if accent_color.get_luminance() > 0.55 else Color(0.96, 0.98, 1.0)
	var normal := StyleBoxFlat.new()
	normal.bg_color = accent_color
	normal.set_corner_radius_all(10)
	normal.content_margin_left = 24
	normal.content_margin_right = 24
	normal.content_margin_top = 10
	normal.content_margin_bottom = 10
	var hover: StyleBoxFlat = normal.duplicate()
	hover.bg_color = accent_color.lightened(0.18)
	var pressed: StyleBoxFlat = normal.duplicate()
	pressed.bg_color = accent_color.darkened(0.22)
	btn.add_theme_stylebox_override("normal", normal)
	btn.add_theme_stylebox_override("hover", hover)
	btn.add_theme_stylebox_override("pressed", pressed)
	btn.add_theme_stylebox_override("focus", hover)
	btn.add_theme_color_override("font_color", text_col)
	btn.add_theme_color_override("font_hover_color", text_col)
	btn.add_theme_color_override("font_pressed_color", text_col)
	btn.add_theme_color_override("font_focus_color", text_col)
	btn.add_theme_font_size_override("font_size", size_px)
	btn.focus_mode = Control.FOCUS_NONE


func _make_label(text: String, size_px: int, color: Color, wrap: bool = false) -> Label:
	var lbl := Label.new()
	lbl.text = text
	lbl.add_theme_font_size_override("font_size", size_px)
	lbl.add_theme_color_override("font_color", color)
	lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	if wrap:
		lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	return lbl


func _build_hud() -> void:
	var controls := "W 加速 · S 制动 / 倒车 · A/D 转向 · 空格刹车 · R 重开" if role == "vehicle" else FALLBACK_TIPS
	if ResourceLoader.exists("res://assets/fonts/cjk.ttf"):
		var fres = load("res://assets/fonts/cjk.ttf")
		if fres is Font:
			ui_font = fres
	var layer := CanvasLayer.new()
	layer.name = "HUD"
	add_child(layer)
	hud_root = Control.new()
	hud_root.name = "Root"
	hud_root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	hud_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	layer.add_child(hud_root)
	if ui_font != null:
		var th := Theme.new()
		th.default_font = ui_font
		hud_root.theme = th
	var panel_bg := Color(0.05, 0.07, 0.11, 0.82)
	var text_col := Color(0.94, 0.97, 1.0)
	var muted_col := Color(0.74, 0.82, 0.92)
	# 左上信息面板
	var info := PanelContainer.new()
	info.position = Vector2(18.0, 16.0)
	info.custom_minimum_size = Vector2(430.0, 0.0)
	info.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_style_panel(info, panel_bg, Color(accent_color.r, accent_color.g, accent_color.b, 0.75), 14)
	hud_root.add_child(info)
	var info_box := VBoxContainer.new()
	info_box.add_theme_constant_override("separation", 5)
	info_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	info.add_child(info_box)
	title_label = _make_label("", 22, text_col)
	info_box.add_child(title_label)
	goal_label = _make_label("", 15, muted_col, true)
	goal_label.custom_minimum_size = Vector2(400.0, 0.0)
	info_box.add_child(goal_label)
	progress_label = _make_label("", 20, accent_color.lightened(0.2))
	info_box.add_child(progress_label)
	timer_label = _make_label("", 18, text_col)
	info_box.add_child(timer_label)
	lives_label = _make_label("", 18, Color(1.0, 0.55, 0.5))
	info_box.add_child(lives_label)
	# 左下操作提示
	var ctrl := PanelContainer.new()
	ctrl.set_anchors_preset(Control.PRESET_BOTTOM_LEFT)
	ctrl.offset_left = 18.0
	ctrl.offset_right = 680.0
	ctrl.offset_top = -86.0
	ctrl.offset_bottom = -14.0
	ctrl.grow_vertical = Control.GROW_DIRECTION_BEGIN
	ctrl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_style_panel(ctrl, Color(0.05, 0.07, 0.11, 0.72), Color(1.0, 1.0, 1.0, 0.12), 12)
	hud_root.add_child(ctrl)
	var ctrl_box := VBoxContainer.new()
	ctrl_box.add_theme_constant_override("separation", 2)
	ctrl_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	ctrl.add_child(ctrl_box)
	ctrl_box.add_child(_make_label("操作：" + controls, 15, muted_col))
	ctrl_box.add_child(_make_label(_mechanic_tip(), 15, text_col))
	# 中下方临时提示
	hint_label = _make_label("", 20, Color(1.0, 0.92, 0.55))
	hint_label.set_anchors_preset(Control.PRESET_CENTER_BOTTOM, false)
	hint_label.offset_left = -340.0
	hint_label.offset_right = 340.0
	hint_label.offset_top = -142.0
	hint_label.offset_bottom = -104.0
	hint_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	hint_label.modulate.a = 0.0
	hud_root.add_child(hint_label)
	# 开始面板
	var start_center := CenterContainer.new()
	start_center.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	start_center.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hud_root.add_child(start_center)
	start_panel = PanelContainer.new()
	start_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_style_panel(start_panel, Color(0.045, 0.065, 0.1, 0.93), Color(accent_color.r, accent_color.g, accent_color.b, 0.85), 26)
	start_center.add_child(start_panel)
	var sv := VBoxContainer.new()
	sv.add_theme_constant_override("separation", 10)
	sv.mouse_filter = Control.MOUSE_FILTER_IGNORE
	sv.alignment = BoxContainer.ALIGNMENT_CENTER
	start_panel.add_child(sv)
	var stitle := _make_label(str(config.get("title", "3D 小游戏")), 34, text_col)
	stitle.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	sv.add_child(stitle)
	var subj_text := str(config.get("subject", ""))
	var world_text := str(config.get("world", ""))
	var sub_line := "主体：%s（%s）  ·  玩法：%s" % [subject_name, str(ROLE_NAMES.get(role, role)), str(MECHANIC_NAMES.get(mechanic, mechanic))]
	sv.add_child(_make_label(sub_line, 17, accent_color.lightened(0.25)))
	if world_text != "":
		var wlbl := _make_label("世界：" + world_text, 15, muted_col, true)
		wlbl.custom_minimum_size = Vector2(560.0, 0.0)
		wlbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		sv.add_child(wlbl)
	if subj_text != "" and subj_text != subject_name:
		var slbl := _make_label("参考主体：" + subj_text, 15, muted_col, true)
		slbl.custom_minimum_size = Vector2(560.0, 0.0)
		slbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		sv.add_child(slbl)
	var goallbl := _make_label("目标：" + _goal_text(), 18, Color(1.0, 0.9, 0.6), true)
	goallbl.custom_minimum_size = Vector2(560.0, 0.0)
	goallbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	sv.add_child(goallbl)
	var rules_text := str(config.get("rules", ""))
	if rules_text != "":
		var rlbl := _make_label(rules_text, 15, muted_col, true)
		rlbl.custom_minimum_size = Vector2(560.0, 0.0)
		rlbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		sv.add_child(rlbl)
	var ctrl_lbl := _make_label("操作：" + controls, 16, text_col, true)
	ctrl_lbl.custom_minimum_size = Vector2(560.0, 0.0)
	ctrl_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	sv.add_child(ctrl_lbl)
	var tip_lbl := _make_label(_mechanic_tip(), 15, Color(0.75, 0.95, 0.85), true)
	tip_lbl.custom_minimum_size = Vector2(560.0, 0.0)
	tip_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	sv.add_child(tip_lbl)
	start_button = Button.new()
	start_button.text = "开始游戏（空格 / 回车）"
	start_button.custom_minimum_size = Vector2(320.0, 56.0)
	start_button.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
	_style_button(start_button, 22)
	start_button.pressed.connect(_on_start_pressed)
	sv.add_child(start_button)
	# 结算面板
	var res_center := CenterContainer.new()
	res_center.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	res_center.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hud_root.add_child(res_center)
	result_panel = PanelContainer.new()
	result_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	result_panel.visible = false
	_style_panel(result_panel, Color(0.045, 0.065, 0.1, 0.94), Color(accent_color.r, accent_color.g, accent_color.b, 0.85), 26)
	res_center.add_child(result_panel)
	var rv := VBoxContainer.new()
	rv.add_theme_constant_override("separation", 12)
	rv.mouse_filter = Control.MOUSE_FILTER_IGNORE
	rv.alignment = BoxContainer.ALIGNMENT_CENTER
	result_panel.add_child(rv)
	result_title = _make_label("", 40, text_col)
	result_title.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	rv.add_child(result_title)
	result_detail = _make_label("", 18, muted_col, true)
	result_detail.custom_minimum_size = Vector2(460.0, 0.0)
	result_detail.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	rv.add_child(result_detail)
	restart_button = Button.new()
	restart_button.text = "重新开始（R）"
	restart_button.custom_minimum_size = Vector2(280.0, 56.0)
	restart_button.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
	_style_button(restart_button, 22)
	restart_button.pressed.connect(_on_restart_pressed)
	rv.add_child(restart_button)


func _mechanic_tip() -> String:
	match mechanic:
		"collect":
			return "触碰发光目标即可收集，在时间耗尽前集齐全部目标。"
		"unlock":
			return "先收集全部钥匙，再走到终点大门前自动开锁。"
		"race":
			return "按顺序穿过高亮检查点，全部通过后冲过终点拱门。"
		"avoid":
			return "避开来回巡逻的%s；被碰到会损失生命，抵达绿色出口获胜。" % subject_name
	return ""


func _goal_text() -> String:
	var g := str(config.get("goal", "")).strip_edges()
	if g != "":
		return g
	match mechanic:
		"collect":
			return "在限定时间内收集 %d 个发光目标" % count
		"unlock":
			return "收集 %d 把钥匙，再打开终点大门" % count
		"race":
			return "按顺序通过 %d 个检查点，再冲过终点拱门" % count
		"avoid":
			return "避开 %d 个巡逻的%s，抵达绿色出口" % [count, subject_name]
	return "完成目标"


func _hearts(n: int) -> String:
	var out := ""
	for i in range(max(lives, 0)):
		if i < n:
			out += "♥"
		else:
			out += "♡"
	if out == "":
		out = "—"
	return out


func _refresh_hud() -> void:
	if progress_label == null:
		return
	var ver := _read_version()
	title_label.text = "%s  ·  v%s" % [str(config.get("title", "3D 小游戏")), ver]
	goal_label.text = "目标：" + _goal_text()
	match mechanic:
		"collect":
			progress_label.text = "已收集 %d / %d" % [min(score, count), count]
		"unlock":
			if score >= count:
				progress_label.text = "钥匙 %d / %d  ·  前往终点大门开锁" % [min(score, count), count]
			else:
				progress_label.text = "钥匙 %d / %d" % [min(score, count), count]
		"race":
			if score >= count:
				progress_label.text = "检查点 %d / %d  ·  冲向终点拱门" % [min(score, count), count]
			else:
				progress_label.text = "检查点 %d / %d" % [min(score, count), count]
		"avoid":
			var d: float = Vector2(player.position.x - goal_pos.x, player.position.z - goal_pos.z).length()
			progress_label.text = "距离出口 %.1f 米" % d
	timer_label.text = "剩余时间：%.1f 秒" % max(time_left, 0.0)
	if role == "vehicle":
		timer_label.text += "    %.1f m/s" % drive_speed
	lives_label.visible = (mechanic == "avoid")
	if mechanic == "avoid":
		lives_label.text = "生命：%s  ×%d" % [_hearts(lives), max(lives, 0)]


func _set_hint(text: String, duration: float = 1.8) -> void:
	if hint_label == null:
		return
	hint_label.text = text
	hint_label.modulate.a = 1.0
	hint_timer = duration


func _update_hint(delta: float) -> void:
	if hint_label == null:
		return
	if hint_timer > 0.0:
		hint_timer -= delta
		if hint_timer <= 0.0:
			hint_label.modulate.a = 0.0
		elif hint_timer < 0.4:
			hint_label.modulate.a = hint_timer / 0.4


func _on_start_pressed() -> void:
	_start_game()


func _on_restart_pressed() -> void:
	_restart()


# ============================================================
# 游戏流程
# ============================================================

func _reset_round() -> void:
	score = 0
	time_left = max(5.0, float(config.get("duration", 60.0)))
	elapsed = 0.0
	lives = 3
	invuln = 0.0
	shake = 0.0
	velocity = Vector3.ZERO
	turn_input = 0.0
	drive_speed = 0.0
	gate_open = false
	next_checkpoint = 0
	result_reason = ""
	hint_timer = 0.0
	gate_hint_cd = 0.0
	if hint_label != null:
		hint_label.modulate.a = 0.0
	if player != null:
		player.position = Vector3(spawn_pos.x, 0.0, spawn_pos.z)
		player.rotation.y = PI
		player.visible = true
	if player_visual != null:
		player_visual.visible = true
	if gate_panel != null:
		if gate_tween != null and gate_tween.is_valid():
			gate_tween.kill()
		gate_tween = null
		gate_panel.position = Vector3.ZERO
		gate_panel.rotation = Vector3.ZERO
	if main_anim != null:
		main_anim.extra_spin = 0.0
		main_anim.punch = 0.0
		main_anim.spin_boost = 0.0
	for i in range(items.size()):
		var it: Dictionary = items[i]
		it["taken"] = false
		var node: Node3D = it["node"]
		if node != null:
			node.visible = true
	if mechanic == "race":
		_update_checkpoint_visuals()
	for e in enemies:
		var node: Node3D = e["node"]
		var origin: Vector3 = e["origin"]
		e["phase"] = float(e.get("phase", 0.0))
		node.position = origin
	yaw = 0.0
	zoom = 1.0
	if top_cam:
		pitch = 1.06
	else:
		pitch = 0.36


func _start_game() -> void:
	if state == "playing":
		return
	_reset_round()
	state = "playing"
	if start_panel != null:
		start_panel.visible = false
	if result_panel != null:
		result_panel.visible = false
	_play_sfx("click")
	_refresh_hud()


func _restart() -> void:
	_reset_round()
	state = "playing"
	if start_panel != null:
		start_panel.visible = false
	if result_panel != null:
		result_panel.visible = false
	_play_sfx("click")
	_refresh_hud()


func finish(won: bool) -> void:
	if state != "playing":
		return
	state = "won" if won else "lost"
	if main_anim != null:
		main_anim.trigger("win" if won else "lose")
	if won:
		_play_sfx("win")
	else:
		_play_sfx("lose")
	_show_result(won)
	_refresh_hud()


func _end_round(won: bool, reason: String) -> void:
	if state != "playing":
		return
	result_reason = reason
	finish(won)


func _show_result(won: bool) -> void:
	if result_panel == null:
		return
	start_panel.visible = false
	result_panel.visible = true
	if won:
		result_title.text = "胜利！"
		result_title.add_theme_color_override("font_color", Color(0.55, 1.0, 0.68))
	else:
		result_title.text = "挑战失败"
		result_title.add_theme_color_override("font_color", Color(1.0, 0.55, 0.5))
	var reason := result_reason
	if reason == "":
		reason = "已达成目标" if won else "未能在时间内完成目标"
	var stat := ""
	if mechanic == "avoid":
		stat = "剩余生命 %d · 用时 %.1f 秒" % [max(lives, 0), elapsed]
	else:
		stat = "进度 %d / %d · 用时 %.1f 秒" % [min(score, count), count, elapsed]
	result_detail.text = "%s\n%s\n按 R 键或点击下方按钮重新开始。" % [reason, stat]


func _process(delta: float) -> void:
	game_time += delta
	_animate_ambient(delta)
	_update_enemies(delta)
	if state == "ready":
		yaw += delta * 0.22
		_update_anims(delta, false, 0.0, 0.0)
	elif state == "playing":
		elapsed += delta
		time_left = max(0.0, time_left - delta)
		invuln = max(0.0, invuln - delta)
		gate_hint_cd = max(0.0, gate_hint_cd - delta)
		_update_player(delta)
		_update_anims(delta, velocity.length() > 0.4, clamp(velocity.length() / max(speed, 0.1), 0.0, 1.5), turn_input)
		if exhaust != null:
			exhaust.emitting = velocity.length() > 1.0
		if rules != null:
			rules.tick(delta)
		if state == "playing":
			_check_items()
		if state == "playing":
			_check_goal_and_items()
		if state == "playing" and time_left <= 0.0:
			_end_round(false, "时间耗尽")
		_refresh_hud()
	else:
		velocity = velocity.move_toward(Vector3.ZERO, 30.0 * delta)
		if exhaust != null:
			exhaust.emitting = false
		_update_anims(delta, false, 0.0, 0.0)
	# 无敌闪烁
	if player_visual != null and state == "playing" and mechanic == "avoid":
		player_visual.visible = (invuln <= 0.0) or (int(invuln * 12.0) % 2 == 0)
	_update_camera(delta)
	_update_hint(delta)
	shake = max(0.0, shake - delta * 1.6)


func _input_direction() -> Vector3:
	var x := 0.0
	var z := 0.0
	if Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT):
		x -= 1.0
	if Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT):
		x += 1.0
	if Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP):
		z += 1.0
	if Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN):
		z -= 1.0
	if x == 0.0 and z == 0.0:
		return Vector3.ZERO
	var fwd := Vector3(-sin(yaw), 0.0, -cos(yaw))
	var right := Vector3(cos(yaw), 0.0, -sin(yaw))
	var dir := right * x + fwd * z
	if dir.length() > 1.0:
		dir = dir.normalized()
	return dir


func _drive(delta: float, throttle: float, steer: float, brake: bool) -> void:
	# Signed longitudinal velocity and a short wheelbase keep tight corners usable.
	var target := speed * (throttle if throttle >= 0.0 else throttle * 0.42)
	var accel := maxf(4.0, speed * 1.35)
	if brake:
		target = 0.0
		accel = maxf(8.0, speed * 3.0)
	elif throttle * drive_speed < 0.0:
		accel *= 2.0
	elif throttle == 0.0:
		accel *= 0.38
	turn_input = move_toward(turn_input, steer, 5.0 * delta)
	var steps := maxi(1, ceili(delta * 60.0))
	var dt := delta / steps
	for i in range(steps):
		drive_speed = move_toward(drive_speed, target, accel * dt)
		var angular_speed := clampf(drive_speed * tan(turn_input * 0.54) / 1.55, -2.6, 2.6)
		player.rotation.y -= angular_speed * dt
		var forward := player.transform.basis.z
		velocity = forward * drive_speed
		var proposed := player.position + velocity * dt
		var actual := _resolve_collisions(proposed, player_radius)
		var limit := bounds - player_radius
		actual.x = clampf(actual.x, -limit, limit)
		actual.z = clampf(actual.z, -limit, limit)
		if actual.distance_squared_to(proposed) > 0.000001:
			var normal := (actual - proposed).normalized()
			var impact := absf(forward.dot(normal))
			if impact > 0.5 and absf(drive_speed) > 3.0:
				shake = 0.24
				_play_sfx("hit")
			drive_speed *= 1.0 - impact * 0.85
			velocity = forward * drive_speed
		player.position = actual
	if not top_cam and not dragging and absf(drive_speed) > 0.25:
		yaw = lerp_angle(yaw, player.rotation.y - PI, 1.0 - exp(-5.0 * delta))


func _update_player(delta: float) -> void:
	if role == "vehicle":
		var throttle := float(Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP)) - float(Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN))
		var steer := float(Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT)) - float(Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT))
		_drive(delta, throttle, steer, Input.is_key_pressed(KEY_SPACE))
		return
	var dir := _input_direction()
	var target_vel: Vector3 = dir * speed
	var accel: float = 42.0
	velocity = velocity.move_toward(target_vel, accel * delta)
	var next_pos: Vector3 = player.position + velocity * delta
	next_pos = _resolve_collisions(next_pos, player_radius)
	var lim: float = bounds - player_radius
	next_pos.x = clamp(next_pos.x, -lim, lim)
	next_pos.z = clamp(next_pos.z, -lim, lim)
	next_pos.y = 0.0
	player.position = next_pos
	turn_input = 0.0
	if velocity.length() > 0.35:
		var target_angle: float = atan2(velocity.x, velocity.z)
		turn_input = clamp(wrapf(target_angle - player.rotation.y, -PI, PI) * 1.4, -1.0, 1.0)
		player.rotation.y = lerp_angle(player.rotation.y, target_angle, clamp(delta * 10.0, 0.0, 1.0))


func _resolve_collisions(pos: Vector3, radius: float) -> Vector3:
	var out := Vector3(pos.x, 0.0, pos.z)
	for ob in obstacles:
		var c: Vector3 = ob["pos"]
		var half: Vector3 = ob["size"] * 0.5
		var cx: float = clamp(out.x, c.x - half.x, c.x + half.x)
		var cz: float = clamp(out.z, c.z - half.z, c.z + half.z)
		var dx: float = out.x - cx
		var dz: float = out.z - cz
		var d2: float = dx * dx + dz * dz
		if d2 < radius * radius:
			if d2 > 0.000001:
				var d: float = sqrt(d2)
				out.x = cx + dx / d * radius
				out.z = cz + dz / d * radius
			else:
				var px: float = half.x + radius - abs(out.x - c.x)
				var pz: float = half.z + radius - abs(out.z - c.z)
				if px < pz:
					var sx: float = 1.0 if out.x >= c.x else -1.0
					out.x = c.x + sx * (half.x + radius)
				else:
					var sz: float = 1.0 if out.z >= c.z else -1.0
					out.z = c.z + sz * (half.z + radius)
	return out


func _update_enemies(delta: float) -> void:
	for e in enemies:
		var rng: float = float(e["range"])
		e["phase"] = float(e["phase"]) + delta * float(e["speed"]) / max(rng, 0.5)
		var offset: float = sin(float(e["phase"])) * rng
		var node: Node3D = e["node"]
		var origin: Vector3 = e["origin"]
		var axis: Vector3 = e["axis"]
		node.position = Vector3(origin.x + axis.x * offset, 0.0, origin.z + axis.z * offset)
		var vdir: Vector3 = axis * cos(float(e["phase"]))
		if vdir.length() > 0.05:
			node.rotation.y = atan2(vdir.x, vdir.z)
		var anim = e["anim"]
		if anim != null:
			anim.update(delta, true, 0.85, 0.0)


func _animate_ambient(delta: float) -> void:
	for i in range(items.size()):
		var it: Dictionary = items[i]
		var node: Node3D = it["node"]
		var vis: Node3D = it["vis"]
		if node == null or vis == null or not node.visible:
			continue
		var kind := str(it.get("kind", "orb"))
		if kind == "checkpoint":
			if i == next_checkpoint and state == "playing":
				var s: float = 1.0 + sin(game_time * 4.0) * 0.045
				vis.scale = Vector3(s, s, s)
			else:
				vis.scale = Vector3.ONE
		else:
			node.rotation.y += delta * 1.7
			vis.position.y = float(it["base_y"]) + sin(game_time * 2.4 + float(i) * 0.9) * 0.14
	if goal_marker != null:
		goal_marker.rotation.y += delta * 1.8
		goal_marker.position.y = goal_marker_base_y + sin(game_time * 2.2) * 0.16


func _update_anims(delta: float, moving: bool, ratio: float, turn: float) -> void:
	if main_anim != null:
		main_anim.update(delta, moving, drive_speed / maxf(speed, 0.1) if role == "vehicle" else ratio, turn)


func _check_items() -> void:
	var pp: Vector3 = player.position
	if mechanic == "collect" or mechanic == "unlock":
		for i in range(items.size()):
			var it: Dictionary = items[i]
			if bool(it["taken"]):
				continue
			var ip: Vector3 = it["pos"]
			var dx: float = pp.x - ip.x
			var dz: float = pp.z - ip.z
			if dx * dx + dz * dz <= float(it["radius"]) * float(it["radius"]):
				it["taken"] = true
				var node: Node3D = it["node"]
				if node != null:
					node.visible = false
				score += 1
				_play_sfx("pickup")
				if main_anim != null:
					main_anim.trigger("pickup")
				_spawn_burst(Vector3(ip.x, 1.1, ip.z), accent_color.lightened(0.2), 16)
				if mechanic == "unlock" and score >= count:
					_set_hint("钥匙已集齐！前往终点大门开锁。", 2.4)
	elif mechanic == "race":
		if next_checkpoint < items.size() and next_checkpoint < count:
			var cp: Dictionary = items[next_checkpoint]
			var cpp: Vector3 = cp["pos"]
			var dx: float = pp.x - cpp.x
			var dz: float = pp.z - cpp.z
			if dx * dx + dz * dz <= float(cp["radius"]) * float(cp["radius"]):
				cp["taken"] = true
				score += 1
				next_checkpoint += 1
				_play_sfx("checkpoint")
				if main_anim != null:
					main_anim.trigger("pickup")
				_spawn_burst(Vector3(cpp.x, 1.5, cpp.z), accent_color.lightened(0.2), 22)
				_update_checkpoint_visuals()
				if score >= count:
					_set_hint("检查点全部通过！冲向终点拱门。", 2.6)
				else:
					_set_hint("检查点 %d / %d 通过！" % [score, count], 1.2)
	elif mechanic == "avoid":
		if invuln > 0.0:
			return
		for e in enemies:
			var node: Node3D = e["node"]
			var ep: Vector3 = node.position
			var dx: float = pp.x - ep.x
			var dz: float = pp.z - ep.z
			var reach: float = player_radius + float(e["radius"]) + 0.08
			if dx * dx + dz * dz <= reach * reach:
				_take_hit(ep)
				break


func _check_goal_and_items() -> void:
	var pp: Vector3 = player.position
	var dx: float = pp.x - goal_pos.x
	var dz: float = pp.z - goal_pos.z
	var d2: float = dx * dx + dz * dz
	var gr: float = goal_radius
	match mechanic:
		"collect":
			if score >= count:
				_end_round(true, "全部目标已收集完成！")
		"unlock":
			if score >= count:
				if d2 <= gr * gr:
					_open_gate()
					_end_round(true, "成功打开终点大门！")
				elif gate_hint_cd <= 0.0:
					gate_hint_cd = 4.0
					_set_hint("钥匙已集齐，前往金色标记处开锁！", 1.8)
			else:
				if d2 <= gr * gr and gate_hint_cd <= 0.0:
					gate_hint_cd = 2.0
					_set_hint("大门紧锁：还需要 %d 把钥匙。" % (count - score), 1.5)
		"race":
			if score >= count:
				if d2 <= gr * gr:
					_end_round(true, "冲过终点线，赢得竞速！")
				elif gate_hint_cd <= 0.0:
					gate_hint_cd = 4.0
					_set_hint("检查点已全部通过，冲向终点拱门！", 1.8)
			elif d2 <= gr * gr and gate_hint_cd <= 0.0:
				gate_hint_cd = 2.0
				_set_hint("终点尚未开启：还需通过 %d 个检查点。" % (count - score), 1.5)
		"avoid":
			if d2 <= gr * gr:
				_end_round(true, "成功避开巡逻者，抵达出口！")


func _take_hit(from_pos: Vector3) -> void:
	lives -= 1
	invuln = 1.6
	shake = 0.45
	var push: Vector3 = player.position - from_pos
	push.y = 0.0
	if push.length() < 0.01:
		push = Vector3(0.0, 0.0, 1.0)
	velocity = push.normalized() * 9.5
	_play_sfx("hit")
	if main_anim != null:
		main_anim.trigger("hit")
	_spawn_burst(player.position + Vector3(0.0, 1.0, 0.0), Color(1.0, 0.32, 0.25), 20)
	if lives <= 0:
		_end_round(false, "生命耗尽：被巡逻者抓住了")
	else:
		_set_hint("被击中！剩余生命 %d" % lives, 1.4)


func _open_gate() -> void:
	if gate_open:
		return
	gate_open = true
	_play_sfx("unlock")
	_spawn_burst(Vector3(goal_pos.x, 1.5, goal_pos.z), Color(1.0, 0.85, 0.35), 36)
	if gate_panel != null:
		gate_tween = create_tween()
		gate_tween.set_parallel(true)
		gate_tween.tween_property(gate_panel, "position:y", -2.7, 0.9).set_trans(Tween.TRANS_CUBIC).set_ease(Tween.EASE_IN_OUT)
		gate_tween.tween_property(gate_panel, "rotation:y", PI * 0.5, 0.9).set_trans(Tween.TRANS_CUBIC).set_ease(Tween.EASE_IN_OUT)


func _spawn_burst(pos: Vector3, color: Color, amount: int = 16) -> void:
	var p := CPUParticles3D.new()
	p.emitting = false
	p.one_shot = true
	p.amount = max(amount, 4)
	p.lifetime = 0.55
	p.explosiveness = 0.95
	p.direction = Vector3.UP
	p.spread = 180.0
	p.initial_velocity_min = 2.4
	p.initial_velocity_max = 5.4
	p.gravity = Vector3(0.0, -9.0, 0.0)
	p.scale_amount_min = 0.06
	p.scale_amount_max = 0.13
	var mesh := SphereMesh.new()
	mesh.radius = 0.5
	mesh.height = 1.0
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
	var tm := get_tree().create_timer(1.2)
	tm.timeout.connect(p.queue_free)


func _update_camera(delta: float) -> void:
	if camera == null or player == null:
		return
	var target: Vector3 = player.position + Vector3(0.0, 1.05, 0.0)
	var dist: float = base_dist * zoom
	var cp: float = clamp(pitch, 0.08, 1.35)
	var offset := Vector3(sin(yaw) * cos(cp), sin(cp), cos(yaw) * cos(cp)) * dist
	var desired: Vector3 = target + offset
	if shake > 0.0:
		desired += Vector3(randf_range(-1.0, 1.0), randf_range(-1.0, 1.0), randf_range(-1.0, 1.0)) * shake * 0.35
	if delta >= 0.5:
		camera.position = desired
	else:
		camera.position = camera.position.lerp(desired, clamp(delta * 7.0, 0.0, 1.0))
	camera.look_at(target, Vector3.UP)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey:
		var ke: InputEventKey = event
		if ke.pressed and not ke.echo:
			if ke.keycode == KEY_R:
				if state == "ready":
					_start_game()
				else:
					_restart()
			elif ke.keycode == KEY_SPACE or ke.keycode == KEY_ENTER or ke.keycode == KEY_KP_ENTER:
				if state == "ready":
					_start_game()
				elif state == "won" or state == "lost":
					_restart()
	elif event is InputEventMouseButton:
		var mb: InputEventMouseButton = event
		var zmax: float = 1.15 if top_cam else 1.7
		if mb.button_index == MOUSE_BUTTON_WHEEL_UP and mb.pressed:
			zoom = clamp(zoom - 0.08, 0.6, zmax)
		elif mb.button_index == MOUSE_BUTTON_WHEEL_DOWN and mb.pressed:
			zoom = clamp(zoom + 0.08, 0.6, zmax)
		elif mb.button_index == MOUSE_BUTTON_LEFT or mb.button_index == MOUSE_BUTTON_RIGHT:
			if mb.pressed:
				if state == "ready" and mb.button_index == MOUSE_BUTTON_LEFT:
					_start_game()
				elif state == "playing":
					dragging = true
			else:
				dragging = false
	elif event is InputEventMouseMotion:
		if dragging and state == "playing":
			var mm: InputEventMouseMotion = event
			yaw -= mm.relative.x * 0.006
			pitch = clamp(pitch + mm.relative.y * 0.004, 0.1, 1.3)
