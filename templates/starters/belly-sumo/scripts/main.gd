extends Node3D
## 肚皮相扑：抽象萌宠擂台 — 物理派对大乱斗 Starter Kit（Godot 4.4.1 · Compatibility / WebGL2）
## 玩法：奶龙、卡比兽、可达鸭、鲤鱼王、耿鬼在持续缩小的浮空冰面擂台上大乱斗。
##       用 WASD 走位 + 空格/左键「大肚皮冲撞」，把对手全员弹性顶下悬崖，最后一个留在台上即获胜。
## 操作：WASD 走位 · 空格/鼠标左键 大肚皮冲撞 · 1-5 切换操控萌宠并重开 · R 重开

const UI_FONT_PATH := "res://assets/fonts/cjk.ttf"
const MODEL_DIR := "res://assets/models/"
const START_RADIUS := 11.5
const MIN_RADIUS := 4.2
const SHRINK_TIME := 68.0
const PET_COUNT := 5
const ACCEL := 34.0
const COAST_DECEL := 2.3
const MAX_SPEED := 7.6
const DASH_SPEED := 18.0
const DASH_TIME := 0.3
const DASH_CD := 1.05
const DASH_WINDUP := 0.09
const DASH_KNOCK := 9.0
const KNOCK_TIME := 0.55
const KNOCK_DRAG := 6.5
const RESTITUTION := 0.9
const SFX_RATE := 22050

enum State { PLAYING, ROUND_OVER }

const PETS := [
	{"id": "nailong", "name": "奶龙", "file": "nailong.glb", "height": 1.78, "radius": 0.86, "mass": 1.25, "accent": Color(1.0, 0.82, 0.25), "hover": 0.0},
	{"id": "snorlax", "name": "卡比兽", "file": "snorlax.glb", "height": 1.72, "radius": 1.02, "mass": 1.55, "accent": Color(0.45, 0.74, 0.98), "hover": 0.0},
	{"id": "psyduck", "name": "可达鸭", "file": "psyduck.glb", "height": 1.52, "radius": 0.74, "mass": 0.95, "accent": Color(1.0, 0.88, 0.35), "hover": 0.0},
	{"id": "magikarp", "name": "鲤鱼王", "file": "magikarp.glb", "height": 1.36, "radius": 0.78, "mass": 0.85, "accent": Color(1.0, 0.48, 0.32), "hover": 0.14},
	{"id": "gengar", "name": "耿鬼", "file": "gengar.glb", "height": 1.62, "radius": 0.84, "mass": 1.0, "accent": Color(0.7, 0.46, 1.0), "hover": 0.36},
]

const COL_CYAN := Color(0.3, 0.9, 1.0)
const COL_GOLD := Color(1.0, 0.86, 0.35)
const COL_RED := Color(1.0, 0.32, 0.26)


class StatBar extends Control:
	var ratio: float = 1.0
	var fill: Color = Color(0.3, 0.9, 1.0)

	func _init(w: float = 260.0, h: float = 12.0) -> void:
		custom_minimum_size = Vector2(w, h)
		mouse_filter = Control.MOUSE_FILTER_IGNORE

	func set_ratio(r: float) -> void:
		ratio = clampf(r, 0.0, 1.0)
		queue_redraw()

	func _draw() -> void:
		var r := Rect2(Vector2.ZERO, size)
		draw_rect(r, Color(1.0, 1.0, 1.0, 0.16))
		if ratio > 0.002:
			var fw := maxf(size.x * ratio, 3.0)
			draw_rect(Rect2(Vector2.ZERO, Vector2(fw, size.y)), fill)
			draw_rect(Rect2(Vector2.ZERO, Vector2(fw, size.y * 0.42)), Color(1.0, 1.0, 1.0, 0.28))
		draw_rect(r, Color(1.0, 1.0, 1.0, 0.42), false, 1.0)


# ============================================================
# 状态
# ============================================================

var state: State = State.PLAYING
var _time: float = 0.0
var _rng := RandomNumberGenerator.new()
var selected_pet: int = 0
var round_t: float = 0.0
var arena_r: float = START_RADIUS
var fighters: Array = []
var _player_dash_queued: bool = false

# 场景节点
var cam: Camera3D = null
var _cam_pos := Vector3.ZERO
var _cam_look := Vector3.ZERO
var _cam_k: float = 1.0
var _trauma: float = 0.0
var _shake_t: float = 0.0
var ice_disc: MeshInstance3D = null
var ice_top: MeshInstance3D = null
var ice_under: MeshInstance3D = null
var ice_tip: MeshInstance3D = null
var ring_root: Node3D = null
var pattern_root: Node3D = null
var boundary_root: Node3D = null
var ring_red: MeshInstance3D = null
var ring_red_mat: StandardMaterial3D = null
var boundary_mat: StandardMaterial3D = null
var center_emblem: Node3D = null
var clouds: Array = []

# 音效与字体
var _sfx: Dictionary = {}
var _sfx_idx: Dictionary = {}
var ui_font: Font = null

# HUD
var alive_label: Label = null
var radius_label: Label = null
var dash_bar: StatBar = null
var dash_label: Label = null
var pet_rows: Array = []
var toast_box: VBoxContainer = null
var screen_flash: ColorRect = null
var _flash_tween: Tween = null
var result_center: CenterContainer = null
var result_title: Label = null
var result_sub: Label = null
var result_stats: Label = null


func _ready() -> void:
	_rng.seed = 20261222
	var we := AssetKit.setup_stylized_environment(self, "sunny")
	# 俯视视角看到的是天空球的"下半球"：调成明亮欢快的晴空蓝，并略增对比与饱和让萌宠更鲜艳
	if we != null and we.environment != null:
		var env := we.environment
		env.adjustment_saturation = 1.18
		env.adjustment_contrast = 1.1
		env.tonemap_exposure = 0.96
		env.ambient_light_energy = 0.36
		if env.sky != null and env.sky.sky_material is ProceduralSkyMaterial:
			var sm := env.sky.sky_material as ProceduralSkyMaterial
			sm.ground_horizon_color = Color(0.7, 0.88, 1.0)
			sm.ground_bottom_color = Color(0.32, 0.62, 0.95)
			sm.ground_curve = 0.35
	_build_sky_world()
	_build_arena()
	_build_camera()
	_build_audio()
	_build_hud()
	_reset_round()
	var title := str(ProjectSettings.get_setting("application/config/name", "肚皮相扑：抽象萌宠擂台"))
	HarnessBridge.set_game_title(title)
	if not HarnessBridge.ready_emitted.is_connected(_on_bridge_ready):
		HarnessBridge.ready_emitted.connect(_on_bridge_ready)


func _on_bridge_ready(_id: String) -> void:
	HarnessBridge.report_state({"state": "playing", "pet": PETS[selected_pet]["id"], "alive": PET_COUNT})


func _process(delta: float) -> void:
	_time += delta
	_update_arena_visuals(delta)
	_update_camera(delta)
	_apply_shake(delta)
	_update_cooldown_hud()


func _physics_process(delta: float) -> void:
	if state == State.PLAYING:
		round_t += delta
		arena_r = _radius_at(round_t)
	else:
		arena_r = _radius_at(round_t)
	_update_fighters_input(delta)
	_integrate_fighters(delta)
	_resolve_collisions(delta)
	_check_boundary()
	_update_fighter_visuals(delta)
	_check_round_end()


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey:
		var ke := event as InputEventKey
		if ke.pressed and not ke.echo:
			match ke.keycode:
				KEY_R:
					_reset_round()
					_play_sfx("click", 1.0, 0.02)
				KEY_SPACE:
					_queue_player_dash()
				KEY_1, KEY_KP_1:
					_reset_round(0)
					_play_sfx("select", 1.0, 0.02)
				KEY_2, KEY_KP_2:
					_reset_round(1)
					_play_sfx("select", 1.0, 0.02)
				KEY_3, KEY_KP_3:
					_reset_round(2)
					_play_sfx("select", 1.0, 0.02)
				KEY_4, KEY_KP_4:
					_reset_round(3)
					_play_sfx("select", 1.0, 0.02)
				KEY_5, KEY_KP_5:
					_reset_round(4)
					_play_sfx("select", 1.0, 0.02)
	elif event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.pressed and mb.button_index == MOUSE_BUTTON_LEFT:
			_queue_player_dash()


func _queue_player_dash() -> void:
	if state != State.PLAYING:
		return
	_player_dash_queued = true


func _radius_at(t: float) -> float:
	var u := clampf(t / SHRINK_TIME, 0.0, 1.0)
	return lerpf(START_RADIUS, MIN_RADIUS, pow(u, 1.3))


func _alive_count() -> int:
	var c := 0
	for f in fighters:
		if f["state"] == "alive":
			c += 1
	return c


# ============================================================
# 材质 / 网格 / 音效工具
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


func _make_add_mat(color: Color, alpha: float) -> StandardMaterial3D:
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(color.r, color.g, color.b, alpha)
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	mat.disable_receive_shadows = true
	return mat


func _add_mesh(parent: Node3D, mesh: Mesh, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO, scl: Vector3 = Vector3.ONE, shadow: bool = true) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.position = pos
	mi.rotation = rot
	mi.scale = scl
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if shadow else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	parent.add_child(mi)
	return mi


func _add_box(parent: Node3D, size: Vector3, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO, shadow: bool = true) -> MeshInstance3D:
	var m := BoxMesh.new()
	m.size = size
	return _add_mesh(parent, m, pos, mat, rot, Vector3.ONE, shadow)


func _add_cylinder(parent: Node3D, top_r: float, bottom_r: float, height: float, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO, segments: int = 20, shadow: bool = true, scl: Vector3 = Vector3.ONE) -> MeshInstance3D:
	var m := CylinderMesh.new()
	m.top_radius = top_r
	m.bottom_radius = bottom_r
	m.height = height
	m.radial_segments = segments
	m.rings = 1
	return _add_mesh(parent, m, pos, mat, rot, scl, shadow)


func _add_torus(parent: Node3D, inner_r: float, outer_r: float, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO, rings: int = 40, shadow: bool = false) -> MeshInstance3D:
	var m := TorusMesh.new()
	m.inner_radius = inner_r
	m.outer_radius = outer_r
	m.rings = rings
	m.ring_segments = 8
	return _add_mesh(parent, m, pos, mat, rot, Vector3.ONE, shadow)


func _add_sphere(parent: Node3D, radius: float, pos: Vector3, mat: Material, scl: Vector3 = Vector3.ONE, segments: int = 12, rings_n: int = 6, shadow: bool = true) -> MeshInstance3D:
	var m := SphereMesh.new()
	m.radius = radius
	m.height = radius * 2.0
	m.radial_segments = segments
	m.rings = rings_n
	return _add_mesh(parent, m, pos, mat, Vector3.ZERO, scl, shadow)


# ------------------------------------------------------------
# 程序化音效
# ------------------------------------------------------------

func _sfx_buf(dur: float) -> PackedFloat32Array:
	var b := PackedFloat32Array()
	b.resize(int(ceil(dur * float(SFX_RATE))))
	b.fill(0.0)
	return b


func _sfx_tone(buf: PackedFloat32Array, start: float, dur: float, freq: float, amp: float, tau: float, harmonic: float = 0.0) -> void:
	var rate := float(SFX_RATE)
	var i0 := int(start * rate)
	var count := int(dur * rate)
	var total := buf.size()
	for i in range(count):
		var idx := i0 + i
		if idx >= total:
			break
		var t := float(i) / rate
		var env := exp(-t / maxf(tau, 0.001)) * minf(t / 0.004, 1.0)
		var tail := dur - t
		if tail < 0.008:
			env *= maxf(tail / 0.008, 0.0)
		var ph := TAU * freq * t
		var s := sin(ph)
		if harmonic > 0.0:
			s += harmonic * sin(ph * 2.0) * exp(-t / maxf(tau * 0.5, 0.001))
		buf[idx] += s * env * amp


func _sfx_sweep(buf: PackedFloat32Array, start: float, dur: float, f0: float, f1: float, amp: float, tau: float, curve: float = 1.0, harmonic: float = 0.0) -> void:
	var rate := float(SFX_RATE)
	var i0 := int(start * rate)
	var count := int(dur * rate)
	var total := buf.size()
	var phase := 0.0
	var prev_t := 0.0
	for i in range(count):
		var idx := i0 + i
		if idx >= total:
			break
		var t := float(i) / rate
		var u := clampf(t / maxf(dur, 0.001), 0.0, 1.0)
		var f := lerpf(f0, f1, pow(u, curve))
		phase += TAU * f * maxf(t - prev_t, 0.0)
		prev_t = t
		var env := exp(-t / maxf(tau, 0.001)) * minf(t / 0.004, 1.0)
		var tail := dur - t
		if tail < 0.01:
			env *= maxf(tail / 0.01, 0.0)
		var s := sin(phase)
		if harmonic > 0.0:
			s += harmonic * sin(phase * 2.0)
		buf[idx] += s * env * amp


func _sfx_noise(buf: PackedFloat32Array, start: float, dur: float, amp: float, tau: float, seed_v: int) -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = seed_v
	var rate := float(SFX_RATE)
	var i0 := int(start * rate)
	var count := int(dur * rate)
	var total := buf.size()
	for i in range(count):
		var idx := i0 + i
		if idx >= total:
			break
		var t := float(i) / rate
		var env := exp(-t / maxf(tau, 0.001)) * minf(t / 0.003, 1.0)
		buf[idx] += rng.randf_range(-1.0, 1.0) * env * amp


func _sfx_wav(buf: PackedFloat32Array, peak: float) -> AudioStreamWAV:
	var m := 0.0
	for v in buf:
		m = maxf(m, absf(v))
	if m > 0.0001:
		var k := peak / m
		for i in range(buf.size()):
			buf[i] = buf[i] * k
	var bytes := PackedByteArray()
	bytes.resize(buf.size() * 2)
	for i in range(buf.size()):
		bytes.encode_s16(i * 2, int(round(clampf(buf[i], -1.0, 1.0) * 32000.0)))
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = SFX_RATE
	wav.stereo = false
	wav.data = bytes
	return wav


func _synth_sfx(kind: String) -> AudioStreamWAV:
	match kind:
		"charge":
			var b := _sfx_buf(0.16)
			_sfx_sweep(b, 0.0, 0.14, 190.0, 760.0, 0.7, 0.07, 0.7, 0.3)
			return _sfx_wav(b, 0.55)
		"dash":
			var b2 := _sfx_buf(0.3)
			_sfx_sweep(b2, 0.0, 0.26, 980.0, 240.0, 0.7, 0.1, 0.8, 0.35)
			_sfx_noise(b2, 0.0, 0.16, 0.45, 0.045, 17)
			return _sfx_wav(b2, 0.72)
		"bump":
			var b3 := _sfx_buf(0.28)
			_sfx_sweep(b3, 0.0, 0.24, 240.0, 66.0, 0.9, 0.07, 0.8, 0.55)
			_sfx_noise(b3, 0.0, 0.07, 0.5, 0.018, 29)
			_sfx_tone(b3, 0.0, 0.1, 420.0, 0.25, 0.03, 0.3)
			return _sfx_wav(b3, 0.88)
		"fall":
			var b4 := _sfx_buf(0.85)
			_sfx_sweep(b4, 0.0, 0.8, 880.0, 130.0, 0.75, 0.5, 1.35, 0.22)
			_sfx_noise(b4, 0.0, 0.2, 0.2, 0.06, 37)
			return _sfx_wav(b4, 0.66)
		"select":
			var b5 := _sfx_buf(0.22)
			_sfx_tone(b5, 0.0, 0.14, 659.25, 0.55, 0.05, 0.3)
			_sfx_tone(b5, 0.06, 0.16, 987.77, 0.55, 0.06, 0.3)
			return _sfx_wav(b5, 0.62)
	return AssetKit.make_procedural_sfx(kind)


func _build_audio() -> void:
	var custom := ["charge", "dash", "bump", "fall", "select"]
	var builtin := ["pickup", "jump", "hit", "win", "lose", "click"]
	for kind in custom:
		_register_sfx(kind, _synth_sfx(kind), 3 if kind == "bump" else 2, -4.0)
	for kind in builtin:
		_register_sfx(kind, AssetKit.make_procedural_sfx(kind), 1, -5.0)


func _register_sfx(kind: String, stream: AudioStream, voices: int, vol_db: float) -> void:
	var arr: Array = []
	for i in range(voices):
		var p := AudioStreamPlayer.new()
		p.name = "Sfx_%s_%d" % [kind, i]
		p.stream = stream
		p.volume_db = vol_db
		add_child(p)
		arr.append(p)
	_sfx[kind] = arr
	_sfx_idx[kind] = 0


func _play_sfx(kind: String, pitch: float = 1.0, jitter: float = 0.05) -> void:
	var arr: Array = _sfx.get(kind, [])
	if arr.is_empty():
		return
	var idx: int = int(_sfx_idx.get(kind, 0)) % arr.size()
	_sfx_idx[kind] = idx + 1
	var p: AudioStreamPlayer = arr[idx]
	p.pitch_scale = clampf(pitch * (1.0 + _rng.randf_range(-jitter, jitter)), 0.3, 2.6)
	p.play()


# ============================================================
# 场景搭建
# ============================================================

func _build_sky_world() -> void:
	# 飘浮云朵（高空 + 擂台下方）
	var cloud_mat := _make_mat(Color(0.96, 0.98, 1.0), 0.95, 0.0, 0.05, 0.05)
	var cloud_mat2 := _make_mat(Color(0.84, 0.91, 1.0), 0.95, 0.0, 0.04, 0.05)
	var cloud_defs := [
		[-15.0, -7.0, -8.0, 2.6], [14.0, -9.0, -5.0, 3.0], [-7.0, -11.0, 11.0, 2.4],
		[10.0, -12.0, 10.0, 2.8], [0.0, -14.5, -13.0, 3.4], [-20.0, -5.0, 6.0, 2.2],
		[20.0, -6.0, 7.0, 2.5], [5.0, 8.5, -26.0, 3.2], [-13.0, 10.5, -28.0, 2.8], [16.0, 11.5, -29.0, 3.5],
		[-22.0, 7.0, -20.0, 2.4], [23.0, 6.5, -22.0, 2.6],
	]
	for i in range(cloud_defs.size()):
		var cd: Array = cloud_defs[i]
		var node := Node3D.new()
		node.position = Vector3(float(cd[0]), float(cd[1]), float(cd[2]))
		add_child(node)
		var s: float = float(cd[3])
		var mat := cloud_mat if i % 2 == 0 else cloud_mat2
		_add_sphere(node, 1.0, Vector3.ZERO, mat, Vector3(1.5, 0.62, 1.1) * s, 12, 6, false)
		_add_sphere(node, 0.8, Vector3(1.05, 0.15, 0.1) * s, mat, Vector3(1.2, 0.7, 1.0) * s, 10, 5, false)
		_add_sphere(node, 0.75, Vector3(-1.0, -0.05, -0.1) * s, mat, Vector3(1.25, 0.66, 1.0) * s, 10, 5, false)
		clouds.append({"node": node, "x0": float(cd[0]), "sp": 0.22 + 0.07 * float(i % 4), "ph": float(i) * 1.3})

	# 周围浮空小冰岛
	var isle_top := _make_mat(Color(0.76, 0.92, 1.0), 0.5, 0.05, 0.04, 0.3)
	var isle_bot := _make_mat(Color(0.24, 0.46, 0.84), 0.8, 0.0, 0.0, 0.2)
	var isle_defs := [
		[-12.5, -6.0, -5.5, 2.3], [11.5, -7.5, -3.5, 2.0], [-9.0, -9.5, 8.0, 1.8],
		[12.5, -11.0, 8.5, 2.2], [0.5, -12.5, -11.0, 2.5], [-17.0, -4.0, 1.5, 1.4], [17.5, -5.0, 2.0, 1.5],
	]
	for d in isle_defs:
		var n := Node3D.new()
		n.position = Vector3(float(d[0]), float(d[1]), float(d[2]))
		add_child(n)
		var r: float = float(d[3])
		_add_cylinder(n, r, r * 0.9, 0.55, Vector3.ZERO, isle_top, Vector3.ZERO, 14, false)
		_add_cylinder(n, r * 0.88, r * 0.1, r * 1.9, Vector3(0.0, -r * 1.18, 0.0), isle_bot, Vector3.ZERO, 12, false)
		_add_torus(n, r * 0.7, r * 0.79, Vector3(0.0, 0.29, 0.0), _make_mat(Color(0.45, 0.86, 1.0), 0.3, 0.1, 1.8, 0.3), Vector3.ZERO, 28, false)


func _build_arena() -> void:
	# 冰面圆盘（单位半径，每帧按 arena_r 缩放）
	ice_disc = MeshInstance3D.new()
	var disc_mesh := CylinderMesh.new()
	disc_mesh.top_radius = 1.0
	disc_mesh.bottom_radius = 0.94
	disc_mesh.height = 0.56
	disc_mesh.radial_segments = 64
	disc_mesh.rings = 1
	ice_disc.mesh = disc_mesh
	ice_disc.position = Vector3(0.0, -0.31, 0.0)
	ice_disc.material_override = _make_mat(Color(0.2, 0.46, 0.86), 0.26, 0.12, 0.03, 0.7)
	ice_disc.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(ice_disc)

	ice_top = MeshInstance3D.new()
	var top_mesh := CylinderMesh.new()
	top_mesh.top_radius = 0.992
	top_mesh.bottom_radius = 1.0
	top_mesh.height = 0.06
	top_mesh.radial_segments = 64
	top_mesh.rings = 1
	ice_top.mesh = top_mesh
	ice_top.position = Vector3(0.0, -0.03, 0.0)
	ice_top.material_override = _make_mat(Color(0.3, 0.58, 0.92), 0.14, 0.12, 0.0, 0.95)
	ice_top.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(ice_top)

	# 冰下锥形浮岛底座
	ice_under = MeshInstance3D.new()
	var under_mesh := CylinderMesh.new()
	under_mesh.top_radius = 1.0
	under_mesh.bottom_radius = 0.42
	under_mesh.height = 2.6
	under_mesh.radial_segments = 32
	under_mesh.rings = 1
	ice_under.mesh = under_mesh
	ice_under.position = Vector3(0.0, -1.88, 0.0)
	ice_under.material_override = _make_mat(Color(0.22, 0.44, 0.82), 0.5, 0.05, 0.0, 0.35)
	add_child(ice_under)

	ice_tip = MeshInstance3D.new()
	var tip_mesh := CylinderMesh.new()
	tip_mesh.top_radius = 0.42
	tip_mesh.bottom_radius = 0.04
	tip_mesh.height = 2.8
	tip_mesh.radial_segments = 20
	tip_mesh.rings = 1
	ice_tip.mesh = tip_mesh
	ice_tip.position = Vector3(0.0, -4.58, 0.0)
	ice_tip.material_override = _make_mat(Color(0.16, 0.34, 0.72), 0.6, 0.05, 0.0, 0.3)
	add_child(ice_tip)

	# 冰面纹路（随擂台缩放）
	pattern_root = Node3D.new()
	pattern_root.name = "Patterns"
	pattern_root.position = Vector3(0.0, 0.012, 0.0)
	add_child(pattern_root)
	var pat_mat := _make_mat(Color(0.88, 0.98, 1.0), 0.2, 0.05, 0.6, 0.5)
	_add_torus(pattern_root, 4.25, 4.4, Vector3.ZERO, pat_mat, Vector3.ZERO, 56, false)
	_add_torus(pattern_root, 7.35, 7.46, Vector3.ZERO, pat_mat, Vector3.ZERO, 72, false)
	var pat_mat2 := _make_mat(Color(0.66, 0.9, 1.0), 0.2, 0.05, 0.55, 0.5)
	_add_torus(pattern_root, 9.35, 9.44, Vector3.ZERO, pat_mat2, Vector3.ZERO, 80, false)
	for i in range(8):
		var a := float(i) / 8.0 * TAU + 0.2
		_add_box(pattern_root, Vector3(0.08, 0.02, 1.6), Vector3(cos(a) * 8.35, 0.0, sin(a) * 8.35), pat_mat2, Vector3(0.0, -a + PI * 0.5, 0.0), false)

	# 中央徽记（缓慢旋转）
	center_emblem = Node3D.new()
	center_emblem.position = Vector3(0.0, 0.014, 0.0)
	add_child(center_emblem)
	_add_cylinder(center_emblem, 1.72, 1.72, 0.014, Vector3.ZERO, _make_mat(Color(0.42, 0.7, 0.97), 0.2, 0.1, 0.08, 0.6), Vector3.ZERO, 40, false)
	_add_torus(center_emblem, 1.5, 1.72, Vector3(0.0, 0.01, 0.0), _make_mat(Color(0.22, 0.86, 1.0), 0.3, 0.1, 1.25, 0.3), Vector3.ZERO, 48, false)
	for i in range(4):
		var a2 := float(i) / 4.0 * TAU + 0.4
		_add_box(center_emblem, Vector3(0.16, 0.016, 1.05), Vector3(cos(a2) * 0.85, 0.012, sin(a2) * 0.85), _make_mat(Color(1.0, 0.82, 0.32), 0.3, 0.1, 1.1, 0.3), Vector3(0.0, -a2 + PI * 0.5, 0.0), false)

	# 发光环（青色边环 + 品红内环），随 arena_r 缩放
	ring_root = Node3D.new()
	ring_root.name = "Rings"
	ring_root.position = Vector3(0.0, 0.05, 0.0)
	add_child(ring_root)
	_add_torus(ring_root, 11.06, 11.3, Vector3.ZERO, _make_mat(Color(0.22, 0.86, 1.0), 0.25, 0.1, 1.35, 0.3), Vector3.ZERO, 88, false)
	_add_torus(ring_root, 7.56, 7.7, Vector3.ZERO, _make_mat(Color(1.0, 0.36, 0.84), 0.25, 0.1, 1.2, 0.3), Vector3.ZERO, 72, false)

	# 红色危险边界环 + 警示晶体（缩放跟随当前 arena_r）
	boundary_root = Node3D.new()
	boundary_root.name = "Boundary"
	boundary_root.position = Vector3(0.0, 0.045, 0.0)
	add_child(boundary_root)
	ring_red_mat = _make_mat(Color(1.0, 0.14, 0.08), 0.25, 0.1, 1.6, 0.3)
	ring_red = _add_torus(boundary_root, 1.0, 1.04, Vector3.ZERO, ring_red_mat, Vector3.ZERO, 88, false)
	boundary_mat = _make_mat(Color(1.0, 0.24, 0.1), 0.25, 0.1, 1.6, 0.3)
	for i in range(16):
		var a3 := float(i) / 16.0 * TAU
		_add_cylinder(boundary_root, 0.0, 0.036, 0.22, Vector3(cos(a3) * 1.055, 0.07, sin(a3) * 1.055), boundary_mat, Vector3.ZERO, 5, false)


func _build_camera() -> void:
	cam = Camera3D.new()
	cam.name = "Camera"
	cam.fov = 54.0
	cam.near = 0.1
	cam.far = 240.0
	add_child(cam)
	cam.current = true


func _load_ui_font() -> Font:
	if ResourceLoader.exists(UI_FONT_PATH):
		var res: Resource = load(UI_FONT_PATH)
		if res is Font:
			return res as Font
	return null


# ============================================================
# 回合 / 角色
# ============================================================

func _reset_round(pet_idx: int = -1) -> void:
	if pet_idx >= 0:
		selected_pet = clampi(pet_idx, 0, PET_COUNT - 1)
	state = State.PLAYING
	round_t = 0.0
	arena_r = START_RADIUS
	_trauma = 0.0
	_shake_t = 0.0
	_player_dash_queued = false

	for f in fighters:
		var n: Node3D = f["node"]
		if is_instance_valid(n):
			n.queue_free()
	fighters.clear()
	for i in range(toast_box.get_child_count() - 1, -1, -1):
		var c := toast_box.get_child(i)
		toast_box.remove_child(c)
		c.queue_free()

	result_center.visible = false
	screen_flash.color = Color(1.0, 1.0, 1.0, 0.0)

	# 五只萌宠围成一圈，首帧全员在场
	for i in range(PET_COUNT):
		var ang := PI * 0.5 + float(i) * TAU / float(PET_COUNT)
		var p := Vector3(cos(ang) * 6.7, 0.0, sin(ang) * 6.7)
		var yaw := atan2(-p.x, -p.z)
		_spawn_fighter(i, p, yaw)

	_update_arena_visuals(0.0)
	_update_hud()
	_update_camera(1.0, true)
	_show_toast("把对手全都顶下冰面擂台！空格 / 左键 大肚皮冲撞", COL_GOLD)
	HarnessBridge.report_state({"state": "playing", "pet": PETS[selected_pet]["id"], "alive": PET_COUNT})


func _spawn_fighter(idx: int, pos: Vector3, yaw: float) -> Dictionary:
	var def: Dictionary = PETS[idx]
	var root := Node3D.new()
	root.name = "Pet_" + str(def["id"])
	add_child(root)
	var spin := Node3D.new()
	spin.name = "Spin"
	root.add_child(spin)
	var visual := Node3D.new()
	visual.name = "Visual"
	spin.add_child(visual)
	var model := AssetKit.load_glb(MODEL_DIR + str(def["file"]), float(def["height"]), 0.0)
	if model != null:
		visual.add_child(model)
	else:
		var fb := _make_mat(def["accent"], 0.7, 0.05, 0.1, 0.3)
		_add_sphere(visual, float(def["radius"]) * 0.9, Vector3(0.0, float(def["height"]) * 0.5, 0.0), fb, Vector3(1.0, 1.15, 1.0), 14, 7)

	# 头顶名牌
	var is_player := idx == selected_pet
	var tag := Label3D.new()
	tag.text = str(def["name"]) + ("（你）" if is_player else "")
	if ui_font != null:
		tag.font = ui_font
	tag.font_size = 50
	tag.pixel_size = 0.0072
	tag.outline_size = 18
	tag.modulate = Color(1.0, 0.92, 0.5) if is_player else Color(1.0, 1.0, 1.0)
	tag.outline_modulate = Color(0.03, 0.07, 0.18, 0.96)
	tag.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	tag.no_depth_test = true
	tag.position = Vector3(0.0, float(def["height"]) + 0.8, 0.0)
	root.add_child(tag)

	# 脚下光环
	var accent: Color = def["accent"]
	var ring_mat := _make_mat(accent, 0.3, 0.15, 2.6 if is_player else 1.2, 0.3)
	var ring := _add_torus(root, float(def["radius"]) * 0.95, float(def["radius"]) * 1.08, Vector3(0.0, 0.07, 0.0), ring_mat, Vector3.ZERO, 36, false)

	# 玩家头顶倒锥指示箭头
	var arrow: MeshInstance3D = null
	if is_player:
		var arrow_mat := _make_mat(Color(1.0, 0.82, 0.2), 0.3, 0.2, 1.5, 0.3)
		arrow = _add_cylinder(root, 0.3, 0.0, 0.62, Vector3(0.0, float(def["height"]) + 1.46, 0.0), arrow_mat, Vector3.ZERO, 4, false)
		arrow.name = "PlayerArrow"

	var f := {
		"idx": idx, "id": def["id"], "name": def["name"], "accent": accent,
		"node": root, "spin": spin, "visual": visual, "tag": tag, "ring": ring, "arrow": arrow,
		"radius": def["radius"], "mass": def["mass"], "hover": def["hover"], "height": def["height"],
		"pos": pos, "vel": Vector3.ZERO, "yaw": yaw, "target_yaw": yaw,
		"dash_cd": 0.0, "dash_t": 0.0, "windup": 0.0, "dash_dir": Vector3.ZERO,
		"state": "alive", "squash": 0.0, "hop": 0.0, "hop_v": 0.0, "knock_t": 0.0,
		"phase": _rng.randf_range(0.0, TAU), "vy": 0.0, "fall_t": 0.0,
		"fall_spin": Vector3.ZERO, "last_hit_by": -1, "last_hit_t": -99.0, "trail_t": 0.0,
		"ai_think": _rng.randf_range(0.3, 0.7), "ai_target": -1,
		"ai_strafe": 1.0 if _rng.randf() < 0.5 else -1.0,
		"ai_dash_delay": _rng.randf_range(1.0, 1.8) if not is_player else 0.0,
	}
	root.position = Vector3(pos.x, float(def["hover"]), pos.z)
	root.rotation.y = yaw
	fighters.append(f)
	return f


# ============================================================
# 输入 / AI
# ============================================================

func _update_fighters_input(delta: float) -> void:
	var pidx := selected_pet
	for f in fighters:
		f["dash_cd"] = maxf(float(f["dash_cd"]) - delta, 0.0)
		f["knock_t"] = maxf(float(f["knock_t"]) - delta, 0.0)
		if f["state"] != "alive":
			continue
		var idx: int = f["idx"]
		var is_player := idx == pidx
		var desired := Vector3.ZERO
		var want_dash := false
		if state == State.PLAYING:
			if is_player:
				var x := float(Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT)) - float(Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT))
				var z := float(Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN)) - float(Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP))
				desired = Vector3(x, 0.0, z)
				if desired.length_squared() > 1.0:
					desired = desired.normalized()
				if _player_dash_queued:
					want_dash = true
					_player_dash_queued = false
			else:
				var ai := _ai_think(f, delta)
				desired = ai[0]
				want_dash = ai[1]
		elif is_player:
			_player_dash_queued = false

		# 被大肚皮冲撞击飞：短暂失控，带着巨大动量在冰面上滑出去
		if float(f["knock_t"]) > 0.0:
			desired = Vector3.ZERO
			want_dash = false

		# 触发冲刺蓄力
		if want_dash and float(f["dash_cd"]) <= 0.0 and float(f["windup"]) <= 0.0 and float(f["dash_t"]) <= 0.0:
			var dd := desired
			if dd.length() < 0.1:
				dd = Vector3(sin(float(f["yaw"])), 0.0, cos(float(f["yaw"])))
			dd = dd.normalized()
			f["dash_dir"] = dd
			f["target_yaw"] = atan2(dd.x, dd.z)
			f["windup"] = DASH_WINDUP
			f["dash_cd"] = DASH_CD
			_play_sfx("charge", 1.0 + 0.07 * float(idx), 0.05)

		# 蓄力阶段：急停蓄力
		if float(f["windup"]) > 0.0:
			f["windup"] = maxf(float(f["windup"]) - delta, 0.0)
			var v0: Vector3 = f["vel"]
			f["vel"] = v0 * exp(-10.0 * delta)
			if float(f["windup"]) <= 0.0:
				var dd2: Vector3 = f["dash_dir"]
				var sp := DASH_SPEED * (0.9 if idx == 1 else (1.08 if idx == 3 else 1.0))
				var v1: Vector3 = f["vel"]
				f["vel"] = dd2 * sp + Vector3(v1.x, 0.0, v1.z) * 0.25
				f["dash_t"] = DASH_TIME
				f["hop_v"] = maxf(float(f["hop_v"]), 2.6)
				var accent: Color = f["accent"]
				_spawn_dash_ring(f["pos"] as Vector3, accent.lerp(Color(1, 1, 1), 0.25), 1.5 + float(f["radius"]) * 0.5)
				_spawn_burst((f["pos"] as Vector3) + Vector3(0.0, 0.3, 0.0), Color(0.88, 0.97, 1.0), 10, 4.4, 0.075, 0.4)
				_play_sfx("dash", 1.0 + 0.06 * float(idx), 0.05)
				if is_player:
					add_trauma(0.12)
			continue

		# 冲刺阶段：保持惯性 + 冰晶拖尾
		if float(f["dash_t"]) > 0.0:
			f["dash_t"] = maxf(float(f["dash_t"]) - delta, 0.0)
			var v2: Vector3 = f["vel"]
			f["vel"] = v2 * exp(-0.9 * delta)
			f["trail_t"] = float(f["trail_t"]) - delta
			if float(f["trail_t"]) <= 0.0:
				f["trail_t"] = 0.035
				var tp: Vector3 = (f["pos"] as Vector3) + Vector3(0.0, 0.2, 0.0)
				_spawn_burst(tp, Color(0.8, 0.95, 1.0), 4, 2.4, 0.075, 0.36)
				_spawn_burst(tp, f["accent"] as Color, 3, 2.0, 0.06, 0.32)
			continue

		# 普通移动：灵敏加速 + 冰面低摩擦滑行（被击飞时失控高速滑行）
		var vel: Vector3 = f["vel"]
		var knocked := float(f["knock_t"]) > 0.0
		if desired.length_squared() > 0.01 and not knocked:
			if desired.length() > 1.0:
				desired = desired.normalized()
			vel += desired * (ACCEL / sqrt(float(f["mass"]))) * delta
		if knocked:
			var kd := exp(-KNOCK_DRAG * delta)
			vel.x *= kd
			vel.z *= kd
		else:
			var sp2 := Vector2(vel.x, vel.z).length()
			if sp2 > 0.01:
				var fric := maxf(sp2 - COAST_DECEL * delta, 0.0) / sp2
				vel.x *= fric
				vel.z *= fric
		var sp3 := Vector2(vel.x, vel.z).length()
		if sp3 > MAX_SPEED and not knocked:
			var k := MAX_SPEED / sp3
			vel.x *= k
			vel.z *= k
		vel.y = 0.0
		f["vel"] = vel
		if knocked:
			if sp3 > 0.6:
				f["target_yaw"] = atan2(vel.x, vel.z)
		elif desired.length_squared() > 0.01:
			f["target_yaw"] = atan2(desired.x, desired.z)
		elif sp3 > 1.2:
			f["target_yaw"] = atan2(vel.x, vel.z)


func _ai_think(f: Dictionary, delta: float) -> Array:
	f["ai_think"] = float(f["ai_think"]) - delta
	f["ai_dash_delay"] = float(f["ai_dash_delay"]) - delta
	var pos: Vector3 = f["pos"]
	var dist_c := Vector2(pos.x, pos.z).length()
	if float(f["ai_think"]) <= 0.0:
		f["ai_think"] = _rng.randf_range(0.25, 0.55)
		var best := -1
		var best_d := 1.0e9
		for o in fighters:
			if o == f or o["state"] != "alive":
				continue
			var d: Vector3 = (o["pos"] as Vector3) - pos
			d.y = 0.0
			var l := d.length()
			if l < best_d:
				best_d = l
				best = int(o["idx"])
		f["ai_target"] = best
		if _rng.randf() < 0.4:
			f["ai_strafe"] = -float(f["ai_strafe"])
	var target_pos := Vector3.ZERO
	var has_target := false
	var t_idx: int = f["ai_target"]
	if t_idx >= 0 and fighters[t_idx]["state"] == "alive":
		target_pos = fighters[t_idx]["pos"]
		has_target = true
	var desired := Vector3.ZERO
	var want_dash := false
	var edge_margin := 2.0 + float(f["radius"]) * 0.5
	if dist_c > arena_r - edge_margin:
		# 靠近边缘：优先回中心，带切向绕行
		var to_c := Vector3(-pos.x, 0.0, -pos.z).normalized()
		var tang := Vector3(-to_c.z, 0.0, to_c.x) * float(f["ai_strafe"]) * 0.45
		desired = (to_c + tang).normalized()
		if has_target and float(f["dash_cd"]) <= 0.0 and float(f["ai_dash_delay"]) <= 0.0:
			var to_t := target_pos - pos
			to_t.y = 0.0
			var l2 := to_t.length()
			if l2 < 3.4 and l2 > 0.05 and to_t.normalized().dot(to_c) > 0.72:
				want_dash = true
				desired = to_t.normalized()
	else:
		if has_target:
			var to_t2 := target_pos - pos
			to_t2.y = 0.0
			var l3 := to_t2.length()
			var dir_t := to_t2.normalized() if l3 > 0.01 else Vector3(0.0, 0.0, 1.0)
			var perp := Vector3(-dir_t.z, 0.0, dir_t.x)
			desired = (dir_t + perp * float(f["ai_strafe"]) * 0.32).normalized()
			if l3 < 3.7 + float(f["radius"]) and float(f["dash_cd"]) <= 0.0 and float(f["ai_dash_delay"]) <= 0.0:
				var would_be := pos + dir_t * 3.4
				if Vector2(would_be.x, would_be.z).length() < arena_r - 1.3:
					want_dash = true
					desired = dir_t
		else:
			desired = Vector3(-pos.x, 0.0, -pos.z).normalized()
	if want_dash:
		f["ai_dash_delay"] = _rng.randf_range(0.6, 1.4)
	return [desired, want_dash]


# ============================================================
# 物理 / 碰撞 / 掉落
# ============================================================

func _integrate_fighters(delta: float) -> void:
	for f in fighters:
		var st: String = f["state"]
		var pos: Vector3 = f["pos"]
		if st == "alive":
			var vel: Vector3 = f["vel"]
			pos.x += vel.x * delta
			pos.z += vel.z * delta
			pos.y = 0.0
			f["pos"] = pos
			f["yaw"] = lerp_angle(float(f["yaw"]), float(f["target_yaw"]), 1.0 - exp(-13.0 * delta))
			var hop: float = f["hop"]
			var hop_v: float = f["hop_v"]
			if hop > 0.0 or hop_v > 0.0:
				hop_v -= 22.0 * delta
				hop = maxf(hop + hop_v * delta, 0.0)
				if hop <= 0.0:
					hop = 0.0
					hop_v = 0.0
				f["hop"] = hop
				f["hop_v"] = hop_v
			f["squash"] = maxf(float(f["squash"]) - delta * 4.2, 0.0)
		elif st == "falling":
			var ft: float = float(f["fall_t"]) + delta
			f["fall_t"] = ft
			var vy: float = float(f["vy"]) - 23.0 * delta
			f["vy"] = vy
			pos.y += vy * delta
			var fv: Vector3 = f["vel"]
			pos.x += fv.x * delta
			pos.z += fv.z * delta
			f["pos"] = pos
			if pos.y < -15.0:
				f["state"] = "dead"
				(f["node"] as Node3D).visible = false


func _resolve_collisions(_delta: float) -> void:
	var n := fighters.size()
	for i in range(n):
		var a: Dictionary = fighters[i]
		if a["state"] != "alive":
			continue
		for j in range(i + 1, n):
			var b: Dictionary = fighters[j]
			if b["state"] != "alive":
				continue
			var pa: Vector3 = a["pos"]
			var pb: Vector3 = b["pos"]
			var d := pb - pa
			d.y = 0.0
			var dist := d.length()
			var min_d: float = float(a["radius"]) + float(b["radius"])
			if dist >= min_d or dist < 0.0001:
				continue
			var nrm := d / dist
			var ma: float = a["mass"]
			var mb: float = b["mass"]
			var inv_a := 1.0 / ma
			var inv_b := 1.0 / mb
			var inv_tot := inv_a + inv_b
			var overlap := min_d - dist
			a["pos"] = pa - nrm * overlap * (inv_a / inv_tot)
			b["pos"] = pb + nrm * overlap * (inv_b / inv_tot)

			var va: Vector3 = a["vel"]
			var vb: Vector3 = b["vel"]
			var rel := vb - va
			rel.y = 0.0
			var vn := rel.dot(nrm)
			var a_dash := float(a["dash_t"]) > 0.0
			var b_dash := float(b["dash_t"]) > 0.0
			var impact := absf(vn) + (6.0 if a_dash else 0.0) + (6.0 if b_dash else 0.0)
			if vn < 0.0:
				var jimp := -(1.0 + RESTITUTION) * vn / inv_tot
				va -= nrm * jimp * inv_a
				vb += nrm * jimp * inv_b
			# 大肚皮冲撞：额外弹性击退 + 冲撞者反冲
			if a_dash:
				vb += nrm * (DASH_KNOCK * 1.25 / sqrt(mb))
				va -= nrm * 2.6
				a["dash_t"] = 0.0
				b["knock_t"] = maxf(float(b["knock_t"]), KNOCK_TIME)
			if b_dash:
				va -= nrm * (DASH_KNOCK * 1.25 / sqrt(ma))
				vb += nrm * 2.6
				b["dash_t"] = 0.0
				a["knock_t"] = maxf(float(a["knock_t"]), KNOCK_TIME)
			a["vel"] = va
			b["vel"] = vb

			# 记录最近接触者（用于 KO 播报归属）
			if a_dash and not b_dash:
				b["last_hit_by"] = int(a["idx"])
				b["last_hit_t"] = round_t
				a["last_hit_by"] = int(b["idx"])
				a["last_hit_t"] = round_t
			elif b_dash and not a_dash:
				a["last_hit_by"] = int(b["idx"])
				a["last_hit_t"] = round_t
				b["last_hit_by"] = int(a["idx"])
				b["last_hit_t"] = round_t
			else:
				if va.length() > vb.length() + 1.2:
					b["last_hit_by"] = int(a["idx"])
					b["last_hit_t"] = round_t
				elif vb.length() > va.length() + 1.2:
					a["last_hit_by"] = int(b["idx"])
					a["last_hit_t"] = round_t

			if impact > 1.6:
				var mid := (pa + pb) * 0.5
				var strength := clampf(impact / 17.0, 0.3, 1.0)
				a["squash"] = maxf(float(a["squash"]), strength)
				b["squash"] = maxf(float(b["squash"]), strength)
				a["hop_v"] = maxf(float(a["hop_v"]), 1.8 + impact * 0.22)
				b["hop_v"] = maxf(float(b["hop_v"]), 1.8 + impact * 0.22)
				var ca: Color = a["accent"]
				var cb: Color = b["accent"]
				var burst_pos := mid + Vector3(0.0, 0.85, 0.0)
				_spawn_burst(burst_pos, ca.lerp(Color(1, 1, 1), 0.35), 9, 4.6 + impact * 0.36, 0.08, 0.42)
				_spawn_burst(burst_pos, cb.lerp(Color(1, 1, 1), 0.35), 9, 4.6 + impact * 0.36, 0.08, 0.42)
				_spawn_impact_ring(mid, Color(1.0, 0.98, 0.86), 1.0 + impact * 0.13, 0.26)
				_play_sfx("bump", 1.18 - strength * 0.5, 0.07)
				add_trauma(0.08 + strength * 0.28)


func _check_boundary() -> void:
	if state != State.PLAYING:
		return
	for f in fighters:
		if f["state"] != "alive":
			continue
		var p: Vector3 = f["pos"]
		if Vector2(p.x, p.z).length() > arena_r + 0.1:
			_start_fall(f)


func _start_fall(f: Dictionary) -> void:
	f["state"] = "falling"
	f["fall_t"] = 0.0
	f["vy"] = 2.5
	f["dash_t"] = 0.0
	f["windup"] = 0.0
	f["knock_t"] = 0.0
	f["squash"] = 0.0
	f["fall_spin"] = Vector3(_rng.randf_range(-7.0, 7.0), _rng.randf_range(-5.0, 5.0), _rng.randf_range(-8.0, 8.0))
	var v: Vector3 = f["vel"]
	f["vel"] = Vector3(v.x * 0.55, 0.0, v.z * 0.55)
	(f["tag"] as Label3D).visible = false
	(f["ring"] as MeshInstance3D).visible = false
	var arrow := (f["node"] as Node3D).get_node_or_null("PlayerArrow")
	if arrow != null:
		(arrow as Node3D).visible = false

	var killer_idx: int = -1
	if int(f["last_hit_by"]) >= 0 and round_t - float(f["last_hit_t"]) < 3.2:
		killer_idx = int(f["last_hit_by"])
	var msg := ""
	if killer_idx >= 0 and killer_idx != int(f["idx"]) and fighters[killer_idx]["state"] != "dead":
		msg = "%s 把 %s 顶下擂台！" % [fighters[killer_idx]["name"], f["name"]]
		_push_toast(msg, COL_CYAN, killer_idx)
	else:
		msg = "%s 脚滑掉下擂台！" % str(f["name"])
		_push_toast(msg, Color(0.95, 0.95, 1.0), -1)
	_spawn_burst((f["pos"] as Vector3) + Vector3(0.0, 0.8, 0.0), Color(0.88, 0.96, 1.0), 14, 5.2, 0.085, 0.5)
	_play_sfx("fall", 1.0 + 0.05 * float(int(f["idx"])), 0.04)
	_play_sfx("bump", 1.3, 0.05)
	add_trauma(0.2)
	if int(f["idx"]) == selected_pet:
		_flash_screen(Color(1.0, 0.25, 0.25), 0.22)
	_update_hud()
	HarnessBridge.report_state({"state": "playing", "pet": PETS[selected_pet]["id"], "alive": _alive_count()})


func _check_round_end() -> void:
	if state != State.PLAYING:
		return
	var alive_list: Array = []
	for f in fighters:
		if f["state"] == "alive":
			alive_list.append(f)
	if alive_list.size() > 1:
		return
	var champion: Dictionary = {}
	if alive_list.size() == 1:
		champion = alive_list[0]
	else:
		var best_t := -1.0
		for f in fighters:
			if f["state"] == "falling" and float(f["fall_t"]) > best_t:
				best_t = float(f["fall_t"])
				champion = f
	if champion.is_empty():
		return
	_finish_round(champion)


func _finish_round(champion: Dictionary) -> void:
	state = State.ROUND_OVER
	_player_dash_queued = false
	var won: bool = int(champion["idx"]) == selected_pet
	var cname: String = champion["name"]
	if won:
		result_title.text = "胜利！%s 称霸擂台！" % cname
		result_title.add_theme_color_override("font_color", Color(1.0, 0.88, 0.35))
		result_sub.text = "你把所有对手都顶下了浮空冰面擂台！"
		_play_sfx("win", 1.0, 0.0)
	else:
		result_title.text = "惜败！冠军是 %s" % cname
		result_title.add_theme_color_override("font_color", Color(1.0, 0.62, 0.55))
		result_sub.text = "你操控的 %s 掉下了擂台…按 1-5 换一只萌宠再战！" % str(PETS[selected_pet]["name"])
		_play_sfx("lose", 1.0, 0.0)
	result_stats.text = "用时 %.1f 秒  ·  最终擂台半径 %.1f m" % [round_t, arena_r]
	result_center.visible = true
	if champion["state"] == "alive":
		var cpos: Vector3 = champion["pos"]
		_spawn_burst(cpos + Vector3(0.0, 1.5, 0.0), Color(1.0, 0.86, 0.35), 28, 7.2, 0.095, 0.9)
		_spawn_burst(cpos + Vector3(0.0, 1.8, 0.0), champion["accent"] as Color, 22, 6.2, 0.09, 0.9)
		_spawn_dash_ring(cpos, Color(1.0, 0.88, 0.4), 4.5)
		add_trauma(0.28)
	HarnessBridge.report_state({"state": "round_over", "winner": champion["id"], "player_pet": PETS[selected_pet]["id"], "won": won, "time": snappedf(round_t, 0.1)})


# ============================================================
# 视觉更新
# ============================================================

func _update_fighter_visuals(delta: float) -> void:
	for f in fighters:
		var st: String = f["state"]
		if st == "dead":
			continue
		var root: Node3D = f["node"]
		var spin: Node3D = f["spin"]
		var visual: Node3D = f["visual"]
		var pos: Vector3 = f["pos"]
		var phase: float = float(f["phase"]) + delta
		f["phase"] = phase
		root.position = Vector3(pos.x, pos.y + float(f["hover"]) + float(f["hop"]), pos.z)
		root.rotation.y = float(f["yaw"])
		if st == "alive":
			var speed := Vector2((f["vel"] as Vector3).x, (f["vel"] as Vector3).z).length()
			var mr := clampf(speed / 7.0, 0.0, 1.0)
			var dashing := float(f["dash_t"]) > 0.0
			var winding := float(f["windup"]) > 0.0
			match str(f["id"]):
				"nailong":
					spin.position.y = absf(sin(phase * 8.0)) * 0.13 * (0.45 + mr)
					spin.rotation = Vector3(0.05 + mr * 0.1, 0.0, sin(phase * 6.0) * 0.13)
				"snorlax":
					spin.position.y = absf(sin(phase * 4.6)) * 0.1 * (0.4 + mr)
					spin.rotation = Vector3(mr * 0.08, 0.0, sin(phase * 4.6) * 0.07)
				"psyduck":
					spin.position.y = absf(sin(phase * 9.0)) * 0.07 * (0.5 + mr)
					spin.rotation = Vector3(sin(phase * 4.5) * 0.06, 0.0, sin(phase * 9.0) * 0.17)
				"magikarp":
					spin.position.y = 0.08 + absf(sin(phase * 9.0)) * (0.2 + 0.22 * mr)
					spin.rotation = Vector3(sin(phase * 11.0) * 0.48 - 0.12, 0.0, sin(phase * 7.3) * 0.26)
				"gengar":
					spin.position.y = sin(phase *2.6) * 0.16
					spin.rotation = Vector3(0.04, sin(phase * 1.7) * 0.2, sin(phase * 2.2) * 0.09)
			# 挤压拉伸
			var sc := Vector3.ONE
			var sq: float = f["squash"]
			if winding:
				sc = Vector3(1.3, 0.68, 1.3)
				visual.scale = visual.scale.lerp(sc, 1.0 - exp(-30.0 * delta))
			elif dashing:
				sc = Vector3(0.82, 1.06, 1.32)
				visual.scale = visual.scale.lerp(sc, 1.0 - exp(-26.0 * delta))
			elif sq > 0.001:
				sc = Vector3(1.0 + 0.3 * sq, 1.0 - 0.26 * sq, 1.0 + 0.3 * sq)
				visual.scale = visual.scale.lerp(sc, 1.0 - exp(-30.0 * delta))
			else:
				visual.scale = visual.scale.lerp(Vector3.ONE, 1.0 - exp(-16.0 * delta))
			# 光环脉动
			var ring: MeshInstance3D = f["ring"]
			var rs := 1.0 + 0.06 * sin(phase * 5.0) + (0.38 if dashing else 0.0) + (0.2 if winding else 0.0)
			ring.scale = Vector3(rs, 1.0, rs)
			# 玩家指示箭头上下漂浮旋转
			var arrow = f["arrow"]
			if arrow != null:
				var ar: Node3D = arrow
				ar.position.y = float(f["height"]) + 1.46 + sin(phase * 3.2) * 0.12
				ar.rotation.y = phase * 2.2
		elif st == "falling":
			spin.rotation += (f["fall_spin"] as Vector3) * delta
			var ft: float = f["fall_t"]
			var shrink := clampf(1.0 - ft * 0.22, 0.42, 1.0)
			visual.scale = Vector3.ONE * shrink


func _update_arena_visuals(delta: float) -> void:
	ice_disc.scale = Vector3(arena_r, 1.0, arena_r)
	ice_top.scale = Vector3(arena_r, 1.0, arena_r)
	ice_under.scale = Vector3(arena_r * 0.985, 1.0, arena_r * 0.985)
	ice_tip.scale = Vector3(arena_r * 0.5, 1.0, arena_r * 0.5)
	var rr := arena_r / START_RADIUS
	ring_root.scale = Vector3(rr, 1.0, rr)
	pattern_root.scale = Vector3(rr, 1.0, rr)
	boundary_root.scale = Vector3(arena_r, 1.0, arena_r)
	boundary_root.rotation.y = _time * 0.3
	center_emblem.rotation.y = _time * 0.45
	# 红色危险环脉冲
	var pulse := 0.5 + 0.5 * sin(_time * 6.5)
	ring_red_mat.emission_energy_multiplier = 1.3 + pulse * 1.3
	boundary_mat.emission_energy_multiplier = 1.2 + pulse * 1.2
	ring_red.scale = Vector3(1.0 + 0.005 * pulse, 1.0 + 0.2 * pulse, 1.0 + 0.005 * pulse)
	for c in clouds:
		var node: Node3D = c["node"]
		node.position.x = float(c["x0"]) + sin(_time * float(c["sp"]) + float(c["ph"])) * 2.4
	if delta > 0.0:
		# 擂台缩小时的视觉提示：边环轻微闪烁
		pass


func _update_camera(delta: float, snap: bool = false) -> void:
	var ratio := clampf((arena_r - MIN_RADIUS) / (START_RADIUS - MIN_RADIUS), 0.0, 1.0)
	var want_k := 0.56 + 0.44 * ratio
	if snap:
		_cam_k = want_k
	else:
		_cam_k = lerpf(_cam_k, want_k, 1.0 - exp(-2.2 * delta))
	var k := _cam_k
	var want_pos := Vector3(0.0, 14.0, 18.5) * k
	var want_look := Vector3(0.0, 0.5 * k, 2.8 * k)
	if snap:
		_cam_pos = want_pos
		_cam_look = want_look
	else:
		_cam_pos = want_pos
		_cam_look = want_look
	if cam == null:
		return
	var s := _trauma * _trauma
	var ox := sin(_shake_t * 1.13) * 0.55 * s
	var oy := sin(_shake_t * 1.71 + 1.3) * 0.45 * s
	var oz := sin(_shake_t * 0.87 + 0.4) * 0.34 * s
	cam.position = _cam_pos + Vector3(ox, oy, oz)
	cam.look_at(_cam_look + Vector3(ox * 0.6, oy * 0.6, 0.0), Vector3.UP)
	cam.rotate_object_local(Vector3(0.0, 0.0, 1.0), sin(_shake_t * 0.9 + 0.5) * 0.035 * s)


func add_trauma(amount: float) -> void:
	_trauma = clampf(_trauma + amount, 0.0, 1.0)


func _apply_shake(delta: float) -> void:
	_trauma = maxf(_trauma - 1.9 * delta, 0.0)
	_shake_t += delta * 40.0


# ============================================================
# 粒子 / 冲击环 / 屏幕反馈
# ============================================================

func _spawn_burst(pos: Vector3, color: Color, amount: int = 12, speed: float = 5.0, size: float = 0.08, lifetime: float = 0.5) -> void:
	var p := CPUParticles3D.new()
	p.amount = clampi(amount, 4, 44)
	p.lifetime = lifetime
	p.one_shot = true
	p.explosiveness = 0.93
	p.randomness = 0.45
	p.local_coords = false
	p.direction = Vector3.UP
	p.spread = 180.0
	p.initial_velocity_min = speed * 0.4
	p.initial_velocity_max = speed
	p.gravity = Vector3(0.0, -11.0, 0.0)
	p.damping_min = 1.2
	p.damping_max = 2.6
	p.scale_amount_min = 0.55
	p.scale_amount_max = 1.25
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
	get_tree().create_timer(lifetime + 0.8).timeout.connect(p.queue_free)


func _spawn_dash_ring(pos: Vector3, color: Color, max_scale: float) -> void:
	var ring := _add_torus(self, 0.86, 1.0, pos + Vector3(0.0, 0.16, 0.0), _make_add_mat(color, 0.85), Vector3.ZERO, 40, false)
	ring.scale = Vector3(0.45, 1.0, 0.45)
	var tw := create_tween().set_parallel(true)
	tw.tween_property(ring, "scale", Vector3(max_scale, 1.0, max_scale), 0.36).set_trans(Tween.TRANS_QUART).set_ease(Tween.EASE_OUT)
	tw.tween_property(ring, "transparency", 1.0, 0.36)
	tw.chain().tween_callback(ring.queue_free)


func _spawn_impact_ring(pos: Vector3, color: Color, max_scale: float, dur: float) -> void:
	var ring := _add_torus(self, 0.84, 1.0, pos + Vector3(0.0, 0.14, 0.0), _make_add_mat(color, 0.9), Vector3.ZERO, 32, false)
	ring.scale = Vector3(0.35, 1.0, 0.35)
	var tw := create_tween().set_parallel(true)
	tw.tween_property(ring, "scale", Vector3(max_scale, 1.0, max_scale), dur).set_trans(Tween.TRANS_QUART).set_ease(Tween.EASE_OUT)
	tw.tween_property(ring, "transparency", 1.0, dur)
	tw.chain().tween_callback(ring.queue_free)


func _flash_screen(color: Color, alpha: float) -> void:
	if screen_flash == null:
		return
	if _flash_tween != null and _flash_tween.is_valid():
		_flash_tween.kill()
	screen_flash.color = Color(color.r, color.g, color.b, alpha)
	_flash_tween = create_tween()
	_flash_tween.tween_property(screen_flash, "color:a", 0.0, 0.42).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)


# ============================================================
# HUD
# ============================================================

func _make_pill(bg: Color, border: Color, radius: int = 16, pad_x: float = 18.0, pad_y: float = 10.0) -> PanelContainer:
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
	sb.shadow_color = Color(0.0, 0.0, 0.0, 0.28)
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

	# 全屏受击闪光
	screen_flash = ColorRect.new()
	screen_flash.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	screen_flash.color = Color(1.0, 1.0, 1.0, 0.0)
	screen_flash.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(screen_flash)

	# 左上：标题 / 存活 / 擂台半径
	var card := _make_pill(Color(0.04, 0.08, 0.15, 0.82), Color(COL_CYAN.r, COL_CYAN.g, COL_CYAN.b, 0.55), 16, 20.0, 11.0)
	card.position = Vector2(22.0, 18.0)
	root.add_child(card)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 4)
	v.mouse_filter = Control.MOUSE_FILTER_IGNORE
	card.add_child(v)
	v.add_child(_make_label("肚皮相扑：抽象萌宠擂台", 22, Color(1.0, 0.98, 0.94)))
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 20)
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	v.add_child(row)
	alive_label = _make_label("存活 5 / 5", 21, COL_CYAN)
	row.add_child(alive_label)
	radius_label = _make_label("擂台半径 11.5 m", 17, Color(1.0, 0.82, 0.55))
	radius_label.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	row.add_child(radius_label)
	v.add_child(_make_label("把对手撞出红色边界环，最后一个留在冰面上即获胜", 14, Color(0.82, 0.9, 1.0)))

	# 右上：萌宠选择列表（1-5 随时切换并重开）
	var pcard := _make_pill(Color(0.04, 0.08, 0.15, 0.82), Color(COL_GOLD.r, COL_GOLD.g, COL_GOLD.b, 0.5), 16, 16.0, 9.0)
	pcard.set_anchors_preset(Control.PRESET_TOP_RIGHT)
	pcard.grow_horizontal = Control.GROW_DIRECTION_BEGIN
	pcard.offset_left = -186.0
	pcard.offset_right = -22.0
	pcard.offset_top = 18.0
	root.add_child(pcard)
	var pv := VBoxContainer.new()
	pv.add_theme_constant_override("separation", 1)
	pv.mouse_filter = Control.MOUSE_FILTER_IGNORE
	pcard.add_child(pv)
	pv.add_child(_make_label("选择萌宠（1-5）", 14, Color(0.78, 0.86, 0.98)))
	for i in range(PET_COUNT):
		var row_lbl := _make_label("", 17, Color(0.92, 0.95, 1.0))
		pv.add_child(row_lbl)
		pet_rows.append(row_lbl)

	# 顶部居中：KO 播报 / 事件提示
	toast_box = VBoxContainer.new()
	toast_box.name = "ToastBox"
	toast_box.set_anchors_preset(Control.PRESET_TOP_WIDE)
	toast_box.offset_left = 396.0
	toast_box.offset_right = -200.0
	toast_box.offset_top = 20.0
	toast_box.offset_bottom = 150.0
	toast_box.alignment = BoxContainer.ALIGNMENT_BEGIN
	toast_box.add_theme_constant_override("separation", 4)
	toast_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(toast_box)

	# 底部居中：冲撞冷却条 + 操作提示
	var bottom := VBoxContainer.new()
	bottom.set_anchors_preset(Control.PRESET_BOTTOM_WIDE)
	bottom.offset_left = 300.0
	bottom.offset_right = -300.0
	bottom.offset_top = -104.0
	bottom.offset_bottom = -14.0
	bottom.alignment = BoxContainer.ALIGNMENT_END
	bottom.add_theme_constant_override("separation", 6)
	bottom.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(bottom)
	var dash_row := HBoxContainer.new()
	dash_row.alignment = BoxContainer.ALIGNMENT_CENTER
	dash_row.add_theme_constant_override("separation", 10)
	dash_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	bottom.add_child(dash_row)
	dash_label = _make_label("大肚皮冲撞 就绪！", 16, COL_GOLD)
	dash_label.add_theme_color_override("font_outline_color", Color(0.04, 0.08, 0.16, 0.95))
	dash_label.add_theme_constant_override("outline_size", 6)
	dash_row.add_child(dash_label)
	dash_bar = StatBar.new(200.0, 12.0)
	dash_bar.fill = Color(1.0, 0.84, 0.34)
	dash_bar.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	dash_row.add_child(dash_bar)
	var hint_center := CenterContainer.new()
	hint_center.mouse_filter = Control.MOUSE_FILTER_IGNORE
	bottom.add_child(hint_center)
	var hint_pill := _make_pill(Color(0.04, 0.08, 0.15, 0.82), Color(1.0, 1.0, 1.0, 0.18), 16, 20.0, 8.0)
	hint_center.add_child(hint_pill)
	hint_pill.add_child(_make_label("WASD 走位  ·  空格/左键 大肚皮冲撞  ·  1-5 切换萌宠并重开  ·  R 重开", 15, Color(0.94, 0.97, 1.0)))

	# 结算横幅
	result_center = CenterContainer.new()
	result_center.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	result_center.mouse_filter = Control.MOUSE_FILTER_IGNORE
	result_center.visible = false
	root.add_child(result_center)
	var rcard := _make_pill(Color(0.04, 0.075, 0.14, 0.95), Color(COL_GOLD.r, COL_GOLD.g, COL_GOLD.b, 0.72), 22, 46.0, 28.0)
	rcard.mouse_filter = Control.MOUSE_FILTER_STOP
	result_center.add_child(rcard)
	var rv := VBoxContainer.new()
	rv.add_theme_constant_override("separation", 11)
	rv.alignment = BoxContainer.ALIGNMENT_CENTER
	rcard.add_child(rv)
	result_title = _make_label("胜利！", 42, COL_GOLD)
	result_title.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	rv.add_child(result_title)
	result_sub = _make_label("", 19, Color(0.9, 0.95, 1.0))
	result_sub.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	rv.add_child(result_sub)
	result_stats = _make_label("", 16, Color(0.76, 0.86, 0.98))
	result_stats.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	rv.add_child(result_stats)
	var btn := Button.new()
	btn.text = "再来一局（R）"
	btn.focus_mode = Control.FOCUS_NONE
	btn.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
	btn.add_theme_font_size_override("font_size", 20)
	btn.add_theme_color_override("font_color", Color(0.06, 0.08, 0.12))
	btn.add_theme_color_override("font_hover_color", Color(0.06, 0.08, 0.12))
	btn.add_theme_color_override("font_pressed_color", Color(0.06, 0.08, 0.12))
	for st_name in ["normal", "hover", "pressed"]:
		var sb2 := StyleBoxFlat.new()
		sb2.bg_color = COL_GOLD.lightened(0.08) if st_name == "normal" else COL_GOLD.lightened(0.28)
		sb2.set_corner_radius_all(12)
		sb2.content_margin_left = 30.0
		sb2.content_margin_right = 30.0
		sb2.content_margin_top = 11.0
		sb2.content_margin_bottom = 11.0
		btn.add_theme_stylebox_override(st_name, sb2)
	btn.pressed.connect(_reset_round)
	rv.add_child(btn)
	var tip := _make_label("按 1 奶龙 · 2 卡比兽 · 3 可达鸭 · 4 鲤鱼王 · 5 耿鬼 切换操控萌宠并立即重开", 14, Color(0.78, 0.86, 0.98))
	tip.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	rv.add_child(tip)


func _push_toast(text: String, color: Color, killer_idx: int) -> void:
	if toast_box == null:
		return
	while toast_box.get_child_count() >= 4:
		var old := toast_box.get_child(0)
		toast_box.remove_child(old)
		old.queue_free()
	var lbl := _make_label(text, 23, color)
	lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	lbl.add_theme_color_override("font_outline_color", Color(0.03, 0.07, 0.15, 0.95))
	lbl.add_theme_constant_override("outline_size", 9)
	toast_box.add_child(lbl)
	if killer_idx == selected_pet:
		lbl.text = "★ " + text
	var tw := lbl.create_tween()
	tw.tween_interval(2.4)
	tw.tween_property(lbl, "modulate:a", 0.0, 0.55)
	tw.tween_callback(lbl.queue_free)


func _show_toast(text: String, color: Color) -> void:
	_push_toast(text, color, -1)


func _update_hud() -> void:
	if alive_label == null:
		return
	alive_label.text = "存活 %d / %d" % [_alive_count(), PET_COUNT]
	radius_label.text = "擂台半径 %.1f m" % arena_r
	for i in range(pet_rows.size()):
		var lbl: Label = pet_rows[i]
		if i == selected_pet:
			lbl.text = "▶ %d  %s（你）" % [i + 1, str(PETS[i]["name"])]
			lbl.add_theme_color_override("font_color", COL_GOLD)
		else:
			lbl.text = "    %d  %s" % [i + 1, str(PETS[i]["name"])]
			lbl.add_theme_color_override("font_color", Color(0.86, 0.92, 1.0))


func _update_cooldown_hud() -> void:
	if dash_label == null:
		return
	var pf: Dictionary = {}
	if selected_pet >= 0 and selected_pet < fighters.size():
		pf = fighters[selected_pet]
	if pf.is_empty() or pf["state"] != "alive":
		dash_label.text = "你已掉下擂台 · 观战中…"
		dash_label.add_theme_color_override("font_color", Color(0.8, 0.82, 0.9))
		dash_bar.set_ratio(0.0)
		return
	var cd: float = float(pf["dash_cd"])
	if cd <= 0.0:
		dash_label.text = "大肚皮冲撞 就绪！（空格 / 左键）"
		dash_label.add_theme_color_override("font_color", COL_GOLD)
		dash_bar.set_ratio(1.0)
	else:
		dash_label.text = "大肚皮冲撞 冷却 %.1fs" % cd
		dash_label.add_theme_color_override("font_color", Color(0.86, 0.88, 0.95))
		dash_bar.set_ratio(1.0 - clampf(cd / DASH_CD, 0.0, 1.0))
	if alive_label != null:
		radius_label.text = "擂台半径 %.1f m" % arena_r
