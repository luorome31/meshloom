extends Node3D
## 消灭奶龙：全网保卫战 — 3D 肉鸽割草射击 Starter Kit（Godot 4.4.1 · Compatibility / WebGL2）
## 玩法：操控表情机器人守卫霓虹赛博广场，用「屏蔽词激光」「奥特光线」「静音手雷」疯狂割草，
##       把铺天盖地的迷你奶龙、滚滚奶龙和巨型 Boss 奶龙夸张击飞，每消灭 8 只奶龙选一次肉鸽词条。
## 操作：WASD 移动 · 鼠标左键/空格 释放奥特光线 · 1/2/3 选升级词条 · R 重开

const UI_FONT_PATH := "res://assets/fonts/cjk.ttf"
const MODEL_DIR := "res://assets/models/"
const ARENA_RADIUS := 16.0
const PLAYER_RADIUS := 0.62
const PLAYER_MAX_HP := 100.0
const PLAYER_SPEED := 7.4
const HERO_HEIGHT := 1.86
const KILLS_PER_UPGRADE := 8
const MAX_ALIVE := 30
const WAVE_DURATION := 20.0
const SFX_RATE := 22050

enum State { PLAYING, GAME_OVER }

const COL_CYAN := Color(0.28, 0.92, 1.0)
const COL_MAGENTA := Color(1.0, 0.34, 0.86)
const COL_GOLD := Color(1.0, 0.84, 0.32)


class StatBar extends Control:
	var ratio: float = 1.0
	var fill_a: Color = Color(1.0, 0.36, 0.3)
	var fill_b: Color = Color(1.0, 0.82, 0.3)

	func _init(w: float = 240.0, h: float = 14.0) -> void:
		custom_minimum_size = Vector2(w, h)
		mouse_filter = Control.MOUSE_FILTER_IGNORE

	func set_ratio(r: float) -> void:
		ratio = clampf(r, 0.0, 1.0)
		queue_redraw()

	func _draw() -> void:
		var r := Rect2(Vector2.ZERO, size)
		draw_rect(r, Color(1.0, 1.0, 1.0, 0.12))
		if ratio > 0.002:
			var fw := maxf(size.x * ratio, 2.0)
			draw_rect(Rect2(Vector2.ZERO, Vector2(fw, size.y)), fill_a.lerp(fill_b, ratio))
			draw_rect(Rect2(Vector2.ZERO, Vector2(fw, size.y * 0.42)), Color(1.0, 1.0, 1.0, 0.18))
		draw_rect(r, Color(1.0, 1.0, 1.0, 0.35), false, 1.0)


# ============================================================
# 运行状态
# ============================================================

var state: State = State.PLAYING
var _time: float = 0.0
var _rng := RandomNumberGenerator.new()

var kills: int = 0
var wave: int = 1
var wave_t: float = 0.0
var spawn_t: float = 1.0
var rolling_t: float = 2.8
var kills_to_upgrade: int = 0
var pending_upgrades: int = 0

# 玩家
var hp: float = PLAYER_MAX_HP
var invuln: float = 0.0
var player_pos := Vector3(0.0, 0.0, 2.6)
var player_vel := Vector3.ZERO
var player_face := Vector3(0.0, 0.0, -1.0)
var player_knock := Vector3.ZERO
var hero_root: Node3D = null
var hero_visual: Node3D = null
var hero_ring: MeshInstance3D = null
var hero_ring_mat: StandardMaterial3D = null
var hero_ap: AnimationPlayer = null
var _hero_anim: String = ""
var _hero_anim_lock: float = 0.0

# 武器等级
var laser_lvl: int = 1
var laser_dmg: float = 16.0
var laser_interval: float = 0.45
var laser_t: float = 0.12
var laser_targets: int = 1
var laser_alt: bool = false

var beam_lvl: int = 1
var beam_dmg: float = 62.0
var beam_width: float = 1.15
var beam_cd_max: float = 5.0
var beam_cd: float = 2.1
var beam_auto_t: float = 0.0

var grenade_lvl: int = 1
var grenade_dmg: float = 56.0
var grenade_radius: float = 4.3
var grenade_cd_max: float = 4.2
var grenade_cd: float = 1.2
var grenade_count: int = 1

# 实体
var enemies: Array = []
var beams: Array = []
var grenades: Array = []

# 相机
var cam: Camera3D = null
var _cam_pos := Vector3.ZERO
var _cam_look := Vector3.ZERO
var _trauma: float = 0.0
var _shake_t: float = 0.0
var _cam_kick: float = 0.0

# 音效
var _sfx: Dictionary = {}
var _sfx_idx: Dictionary = {}
var ui_font: Font = null

# HUD
var kills_label: Label = null
var wave_label: Label = null
var hp_label: Label = null
var hp_bar: StatBar = null
var laser_label: Label = null
var beam_label: Label = null
var grenade_label: Label = null
var beam_cd_label: Label = null
var grenade_cd_label: Label = null
var xp_label: Label = null
var hint_label: Label = null
var _hint_tween: Tween = null
var screen_flash: ColorRect = null
var _flash_tween: Tween = null
var picker_center: CenterContainer = null
var picker_title: Label = null
var picker_buttons: Array = []
var result_center: CenterContainer = null
var result_title: Label = null
var result_stats: Label = null


func _ready() -> void:
	_rng.seed = 20261222
	AssetKit.setup_stylized_environment(self, "night")
	_build_arena()
	_build_lights()
	_build_hero()
	_build_camera()
	_build_audio()
	_build_hud()
	_reset_round()
	var title := str(ProjectSettings.get_setting("application/config/name", "消灭奶龙：全网保卫战"))
	HarnessBridge.set_game_title(title)
	if not HarnessBridge.ready_emitted.is_connected(_on_bridge_ready):
		HarnessBridge.ready_emitted.connect(_on_bridge_ready)


func _on_bridge_ready(_id: String) -> void:
	HarnessBridge.report_state({"state": "playing", "kills": kills, "wave": wave})


func _process(delta: float) -> void:
	_time += delta
	_update_camera(delta, false)
	_apply_shake(delta)
	_update_cooldown_hud()


func _physics_process(delta: float) -> void:
	invuln = maxf(invuln - delta, 0.0)
	if state == State.PLAYING:
		_update_player(delta)
		_update_weapons(delta)
		_update_spawning(delta)
	else:
		hero_visual.visible = true
	_update_enemies(delta)
	_update_grenades(delta)
	_update_beams(delta)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey:
		var ke := event as InputEventKey
		if ke.pressed and not ke.echo:
			match ke.keycode:
				KEY_R:
					_reset_round()
					_play_sfx("click", 1.0)
				KEY_SPACE:
					_try_manual_beam()
				KEY_1, KEY_KP_1:
					_choose_upgrade(0)
				KEY_2, KEY_KP_2:
					_choose_upgrade(1)
				KEY_3, KEY_KP_3:
					_choose_upgrade(2)
	elif event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.pressed and mb.button_index == MOUSE_BUTTON_LEFT:
			if picker_center != null and picker_center.visible:
				return
			_try_manual_beam()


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


func _make_billboard_mat(color: Color, alpha: float = 1.0) -> StandardMaterial3D:
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(color.r, color.g, color.b, alpha)
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	mat.billboard_keep_scale = true
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	mat.disable_receive_shadows = true
	if alpha < 0.999:
		mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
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


func _add_omni(pos: Vector3, color: Color, energy: float, rng_m: float) -> OmniLight3D:
	var l := OmniLight3D.new()
	l.position = pos
	l.light_color = color
	l.light_energy = energy
	l.omni_range = rng_m
	l.omni_attenuation = 1.1
	l.shadow_enabled = false
	add_child(l)
	return l


# ------------------------------------------------------------
# 程序化音效合成（22050Hz 16bit 单声道 WAV）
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
		"laser":
			var b := _sfx_buf(0.2)
			_sfx_sweep(b, 0.0, 0.18, 1900.0, 520.0, 0.7, 0.055, 0.8, 0.45)
			_sfx_tone(b, 0.0, 0.05, 2600.0, 0.25, 0.018, 0.2)
			return _sfx_wav(b, 0.62)
		"beam":
			var b2 := _sfx_buf(0.95)
			_sfx_sweep(b2, 0.0, 0.9, 95.0, 58.0, 0.75, 0.42, 1.0, 0.5)
			_sfx_sweep(b2, 0.0, 0.5, 360.0, 1700.0, 0.45, 0.24, 0.7, 0.3)
			_sfx_tone(b2, 0.04, 0.8, 660.0, 0.28, 0.35, 0.4)
			_sfx_noise(b2, 0.0, 0.55, 0.42, 0.2, 77)
			return _sfx_wav(b2, 0.9)
		"pop_small":
			var b3 := _sfx_buf(0.22)
			_sfx_sweep(b3, 0.0, 0.2, 460.0, 1650.0, 0.75, 0.06, 0.65, 0.35)
			_sfx_noise(b3, 0.0, 0.05, 0.35, 0.012, 11)
			return _sfx_wav(b3, 0.72)
		"pop_big":
			var b4 := _sfx_buf(0.38)
			_sfx_sweep(b4, 0.0, 0.34, 170.0, 760.0, 0.8, 0.12, 0.7, 0.4)
			_sfx_sweep(b4, 0.0, 0.2, 90.0, 55.0, 0.5, 0.08, 0.8, 0.2)
			_sfx_noise(b4, 0.0, 0.08, 0.35, 0.02, 23)
			return _sfx_wav(b4, 0.85)
		"boom":
			var b5 := _sfx_buf(0.75)
			_sfx_sweep(b5, 0.0, 0.7, 135.0, 36.0, 0.9, 0.2, 0.8, 0.35)
			_sfx_noise(b5, 0.0, 0.45, 0.6, 0.11, 31)
			_sfx_tone(b5, 0.02, 0.5, 52.0, 0.5, 0.22, 0.2)
			return _sfx_wav(b5, 0.95)
		"hurt":
			var b6 := _sfx_buf(0.3)
			_sfx_sweep(b6, 0.0, 0.26, 340.0, 85.0, 0.8, 0.09, 0.9, 0.4)
			_sfx_noise(b6, 0.0, 0.12, 0.45, 0.035, 41)
			return _sfx_wav(b6, 0.8)
		"throw":
			var b7 := _sfx_buf(0.24)
			_sfx_sweep(b7, 0.0, 0.22, 240.0, 880.0, 0.55, 0.1, 0.6, 0.2)
			return _sfx_wav(b7, 0.55)
		"thud":
			var b8 := _sfx_buf(0.16)
			_sfx_sweep(b8, 0.0, 0.14, 150.0, 55.0, 0.8, 0.05, 0.8, 0.25)
			return _sfx_wav(b8, 0.65)
		"boss":
			var b9 := _sfx_buf(1.0)
			_sfx_sweep(b9, 0.0, 0.9, 72.0, 42.0, 0.85, 0.45, 1.0, 0.6)
			_sfx_sweep(b9, 0.25, 0.7, 110.0, 60.0, 0.6, 0.35, 1.0, 0.5)
			return _sfx_wav(b9, 0.9)
		"upgrade":
			var b10 := _sfx_buf(0.5)
			_sfx_tone(b10, 0.0, 0.22, 523.25, 0.5, 0.09, 0.3)
			_sfx_tone(b10, 0.07, 0.22, 659.25, 0.5, 0.09, 0.3)
			_sfx_tone(b10, 0.14, 0.24, 783.99, 0.5, 0.1, 0.3)
			_sfx_tone(b10, 0.21, 0.28, 1046.5, 0.55, 0.13, 0.35)
			return _sfx_wav(b10, 0.75)
	return AssetKit.make_procedural_sfx(kind)


func _build_audio() -> void:
	var custom := ["laser", "beam", "pop_small", "pop_big", "boom", "hurt", "throw", "thud", "boss", "upgrade"]
	var builtin := ["pickup", "jump", "hit", "win", "lose", "click"]
	for kind in custom:
		var stream := _synth_sfx(kind)
		_register_sfx(kind, stream, 2, -5.0 if kind in ["laser", "pop_small"] else -2.0)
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

func _build_arena() -> void:
	# 外围深色地面（避免镜头看到世界边缘空洞）
	var outer_mat := _make_mat(Color(0.02, 0.028, 0.055), 0.95, 0.1, 0.0, 0.1)
	_add_box(self, Vector3(240.0, 0.2, 240.0), Vector3(0.0, -0.66, 0.0), outer_mat, Vector3.ZERO, false)

	# 圆形赛博广场基座
	var base_mat := _make_mat(Color(0.07, 0.09, 0.145), 0.55, 0.4, 0.0, 0.5)
	_add_cylinder(self, 17.6, 18.1, 0.5, Vector3(0.0, -0.26, 0.0), base_mat, Vector3.ZERO, 64, false)
	var rim_mat := _make_mat(Color(0.11, 0.14, 0.22), 0.42, 0.55, 0.0, 0.55)
	_add_torus(self, 16.55, 16.98, Vector3(0.0, 0.02, 0.0), rim_mat, Vector3.ZERO, 72, false)

	# 地面主体：深石板 + 微反射
	var floor_mat := _make_mat(Color(0.105, 0.13, 0.2), 0.4, 0.34, 0.0, 0.62)
	_add_cylinder(self, 16.5, 16.5, 0.08, Vector3(0.0, -0.04, 0.0), floor_mat, Vector3.ZERO, 64, false)

	# 霓虹网格线（青 / 品红交替）
	var grid_cyan := _make_mat(Color(0.18, 0.84, 1.0), 0.3, 0.2, 2.4, 0.3)
	var grid_mag := _make_mat(Color(1.0, 0.24, 0.8), 0.3, 0.2, 2.1, 0.3)
	var step := 2.65
	for k in range(-5, 6):
		var off := float(k) * step
		var half := sqrt(maxf(15.4 * 15.4 - off * off, 0.0))
		if half < 1.0:
			continue
		var mat := grid_mag if k % 3 == 0 else grid_cyan
		_add_box(self, Vector3(half * 2.0, 0.016, 0.05), Vector3(0.0, 0.012, off), mat, Vector3.ZERO, false)
		_add_box(self, Vector3(0.05, 0.016, half * 2.0), Vector3(off, 0.012, 0.0), mat, Vector3.ZERO, false)

	# 中央同心环徽记
	var emblem_mat := _make_mat(Color(0.115, 0.145, 0.22), 0.34, 0.42, 0.0, 0.65)
	_add_cylinder(self, 4.7, 4.7, 0.014, Vector3(0.0, 0.016, 0.0), emblem_mat, Vector3.ZERO, 56, false)
	_add_torus(self, 2.15, 2.32, Vector3(0.0, 0.03, 0.0), _make_mat(Color(0.2, 0.88, 1.0), 0.3, 0.2, 2.0, 0.3), Vector3.ZERO, 64, false)
	_add_torus(self, 3.55, 3.67, Vector3(0.0, 0.03, 0.0), _make_mat(Color(1.0, 0.26, 0.82), 0.3, 0.2, 1.9, 0.3), Vector3.ZERO, 64, false)
	_add_torus(self, 4.5, 4.64, Vector3(0.0, 0.03, 0.0), _make_mat(Color(0.25, 0.86, 1.0), 0.3, 0.2, 1.6, 0.3), Vector3.ZERO, 64, false)

	# 场地边界光环
	_add_torus(self, 15.92, 16.3, Vector3(0.0, 0.07, 0.0), _make_mat(Color(0.25, 0.9, 1.0), 0.25, 0.2, 2.2, 0.3), Vector3.ZERO, 80, false)

	# 外围能量柱 × 12（青 / 品红交替发光）
	var pillar_body := _make_mat(Color(0.07, 0.09, 0.145), 0.4, 0.6, 0.0, 0.6)
	var pillar_base := _make_mat(Color(0.1, 0.125, 0.19), 0.5, 0.55, 0.0, 0.5)
	for i in range(12):
		var a := float(i) / 12.0 * TAU + 0.26
		var px := cos(a) * 17.7
		var pz := sin(a) * 17.7
		var col := Color(0.2, 0.88, 1.0) if i % 2 == 0 else Color(1.0, 0.26, 0.82)
		var glow := _make_mat(col, 0.3, 0.1, 2.3, 0.3)
		_add_cylinder(self, 0.62, 0.8, 0.55, Vector3(px, 0.275, pz), pillar_base, Vector3.ZERO, 10)
		_add_box(self, Vector3(0.46, 3.5, 0.46), Vector3(px, 2.25, pz), pillar_body)
		_add_box(self, Vector3(0.2, 2.7, 0.2), Vector3(px, 2.35, pz), glow, Vector3.ZERO, false)
		_add_box(self, Vector3(0.62, 0.16, 0.62), Vector3(px, 4.0, pz), pillar_body)
		_add_sphere(self, 0.27, Vector3(px, 4.32, pz), glow, Vector3(1.0, 1.35, 1.0), 10, 5, false)

	# 外圈遗迹石柱剪影
	for i in range(6):
		var a2 := float(i) / 6.0 * TAU + 0.52
		var prop := AssetKit.load_glb(MODEL_DIR + "dungeon_pillar.glb", 6.2, float(i) * 0.7)
		if prop != null:
			prop.position = Vector3(cos(a2) * 21.8, -0.15, sin(a2) * 21.8)
			add_child(prop)


func _build_lights() -> void:
	# 暖色主光让明黄奶龙更醒目 + 青/品红/金彩色轮廓光
	_add_omni(Vector3(0.0, 9.5, 5.5), Color(1.0, 0.93, 0.8), 1.55, 32.0)
	_add_omni(Vector3(-13.0, 5.5, -9.0), Color(0.25, 0.72, 1.0), 2.6, 26.0)
	_add_omni(Vector3(13.0, 5.5, -9.0), Color(1.0, 0.3, 0.82), 2.6, 26.0)
	_add_omni(Vector3(0.0, 6.0, 13.5), Color(1.0, 0.74, 0.32), 1.5, 24.0)
	_add_omni(Vector3(0.0, 4.5, -14.0), Color(1.0, 0.58, 0.22), 1.7, 24.0)


func _build_hero() -> void:
	hero_root = Node3D.new()
	hero_root.name = "Hero"
	add_child(hero_root)
	hero_visual = Node3D.new()
	hero_visual.name = "Visual"
	hero_root.add_child(hero_visual)
	var model := AssetKit.load_glb(MODEL_DIR + "hero_robot.glb", HERO_HEIGHT, 0.0)
	if model != null:
		hero_visual.add_child(model)
		hero_ap = AssetKit.find_animation_player(model)
	else:
		var fallback_mat := _make_mat(Color(0.85, 0.88, 0.95), 0.35, 0.6, 0.0, 0.6)
		_add_cylinder(hero_visual, 0.34, 0.42, 1.3, Vector3(0.0, 0.75, 0.0), fallback_mat, Vector3.ZERO, 12)
		_add_sphere(hero_visual, 0.36, Vector3(0.0, 1.6, 0.0), fallback_mat, Vector3(1.0, 0.9, 1.0), 14, 7)
	# 脚下能量光环 + 随身暖光（让主角与身边奶龙更醒目）
	hero_ring_mat = _make_mat(Color(0.3, 0.92, 1.0), 0.3, 0.2, 2.6, 0.3)
	hero_ring = _add_torus(hero_root, 0.66, 0.82, Vector3(0.0, 0.05, 0.0), hero_ring_mat, Vector3.ZERO, 40, false)
	var hl := OmniLight3D.new()
	hl.name = "HeroLight"
	hl.position = Vector3(0.0, 2.4, 0.6)
	hl.light_color = Color(1.0, 0.93, 0.82)
	hl.light_energy = 1.5
	hl.omni_range = 7.5
	hl.omni_attenuation = 1.2
	hl.shadow_enabled = false
	hero_root.add_child(hl)


func _build_camera() -> void:
	cam = Camera3D.new()
	cam.name = "Camera"
	cam.fov = 52.0
	cam.near = 0.1
	cam.far = 200.0
	add_child(cam)
	cam.current = true


func _load_ui_font() -> Font:
	if ResourceLoader.exists(UI_FONT_PATH):
		var res: Resource = load(UI_FONT_PATH)
		if res is Font:
			return res as Font
	return null


# ============================================================
# 玩法：重置 / 玩家 / 刷怪 / 武器 / 敌人
# ============================================================

func _reset_round() -> void:
	state = State.PLAYING
	kills = 0
	wave = 1
	wave_t = 0.0
	spawn_t = 1.0
	rolling_t = 2.8
	kills_to_upgrade = 0
	pending_upgrades = 0
	hp = PLAYER_MAX_HP
	invuln = 0.0
	player_pos = Vector3(0.0, 0.0, 2.6)
	player_vel = Vector3.ZERO
	player_face = Vector3(0.0, 0.0, -1.0)
	player_knock = Vector3.ZERO
	_hero_anim = ""
	_hero_anim_lock = 0.0
	_trauma = 0.0
	_shake_t = 0.0
	_cam_kick = 0.0

	laser_lvl = 1
	laser_dmg = 16.0
	laser_interval = 0.45
	laser_t = 0.12
	laser_targets = 1
	laser_alt = false
	beam_lvl = 1
	beam_dmg = 62.0
	beam_width = 1.15
	beam_cd_max = 5.0
	beam_cd = 2.1
	beam_auto_t = 0.0
	grenade_lvl = 1
	grenade_dmg = 56.0
	grenade_radius = 4.3
	grenade_cd_max = 4.2
	grenade_cd = 1.2
	grenade_count = 1

	for e in enemies:
		var n: Node3D = e["node"]
		if is_instance_valid(n):
			n.queue_free()
	enemies.clear()
	for b in beams:
		var bn: Node3D = b["node"]
		if is_instance_valid(bn):
			bn.queue_free()
	beams.clear()
	for g in grenades:
		var gn: Node3D = g["node"]
		if is_instance_valid(gn):
			gn.queue_free()
	grenades.clear()

	hero_root.position = player_pos
	hero_visual.rotation.y = atan2(player_face.x, player_face.z)
	hero_visual.visible = true
	hero_visual.scale = Vector3.ONE
	_set_hero_anim("idle", 1.0)

	picker_center.visible = false
	result_center.visible = false
	hint_label.modulate.a = 0.0
	screen_flash.color = Color(1.0, 1.0, 1.0, 0.0)

	# 首帧即开战：9 迷你 + 2 滚滚 + 1 巨型 Boss 已经包围广场
	var minis: Array[Vector3] = [
		Vector3(-4.9, 0.0, -1.4), Vector3(-2.7, 0.0, -4.3), Vector3(0.3, 0.0, -3.0),
		Vector3(3.0, 0.0, -4.5), Vector3(5.3, 0.0, -1.6), Vector3(-6.6, 0.0, 2.0),
		Vector3(6.8, 0.0, 2.4), Vector3(-2.6, 0.0, 4.8), Vector3(3.0, 0.0, 5.0),
	]
	for p in minis:
		_spawn_enemy("mini", p)
	_spawn_enemy("rolling", Vector3(-3.6, 0.0, -6.6))
	_spawn_enemy("rolling", Vector3(3.9, 0.0, -6.4))
	_spawn_enemy("boss", Vector3(0.0, 0.0, -8.8))

	_update_score_hud()
	_update_camera(1.0, true)
	_show_hint("奶龙大军来袭！WASD 走位 · 空格/左键 奥特光线", 2.6)
	HarnessBridge.report_state({"state": "playing", "kills": kills, "wave": wave})


func _alive_count() -> int:
	var c := 0
	for e in enemies:
		if e["state"] == "alive":
			c += 1
	return c


func _update_player(delta: float) -> void:
	var x := float(Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT)) - float(Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT))
	var z := float(Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN)) - float(Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP))
	var dir := Vector3(x, 0.0, z)
	if dir.length_squared() > 1.0:
		dir = dir.normalized()
	var target := dir * PLAYER_SPEED
	var cur := Vector3(player_vel.x, 0.0, player_vel.z)
	cur = cur.move_toward(target, (54.0 if dir.length_squared() > 0.01 else 42.0) * delta)
	player_knock = player_knock.move_toward(Vector3.ZERO, 32.0 * delta)
	cur += player_knock
	player_vel = cur
	player_pos += player_vel * delta
	# 限制在圆形广场内
	var flat := Vector2(player_pos.x, player_pos.z)
	var lim := ARENA_RADIUS - 0.8
	if flat.length() > lim:
		flat = flat.normalized() * lim
		player_pos.x = flat.x
		player_pos.z = flat.y
	if dir.length_squared() > 0.01:
		player_face = dir.normalized()
	hero_root.position = player_pos
	hero_visual.rotation.y = lerp_angle(hero_visual.rotation.y, atan2(player_face.x, player_face.z), 1.0 - exp(-16.0 * delta))

	_hero_anim_lock = maxf(_hero_anim_lock - delta, 0.0)
	var moving := Vector3(player_vel.x, 0.0, player_vel.z).length() > 0.9
	if _hero_anim_lock <= 0.0:
		if moving:
			_set_hero_anim("run", clampf(Vector3(player_vel.x, 0.0, player_vel.z).length() / PLAYER_SPEED, 0.85, 1.55))
		else:
			_set_hero_anim("idle", 1.0)

	if invuln > 0.0:
		hero_visual.visible = int(invuln * 18.0) % 2 == 0
	else:
		hero_visual.visible = true
	var pulse := 1.0 + 0.06 * sin(_time * 6.0)
	hero_ring.scale = Vector3(pulse, 1.0, pulse)


func _set_hero_anim(anim_key: String, speed_scale: float = 1.0) -> void:
	if hero_ap == null:
		return
	if anim_key == _hero_anim:
		hero_ap.speed_scale = speed_scale
		return
	_hero_anim = anim_key
	match anim_key:
		"idle":
			AssetKit.play_best_anim(hero_ap, ["idle"], true)
			hero_ap.speed_scale = 1.0
		"run":
			AssetKit.play_best_anim(hero_ap, ["running", "run", "walk"], true)
			hero_ap.speed_scale = speed_scale
		"punch":
			AssetKit.play_best_anim(hero_ap, ["punch"], false)
			hero_ap.speed_scale = 1.7
		"dance":
			AssetKit.play_best_anim(hero_ap, ["dance"], true)
			hero_ap.speed_scale = 1.2
		"wave":
			AssetKit.play_best_anim(hero_ap, ["wave"], false)
			hero_ap.speed_scale = 1.0
		"death":
			AssetKit.play_best_anim(hero_ap, ["death"], false)
			hero_ap.speed_scale = 1.0


# ------------------------------------------------------------
# 刷怪
# ------------------------------------------------------------

func _ring_spawn_pos(radius: float, angle: float) -> Vector3:
	return Vector3(cos(angle) * radius, 0.0, sin(angle) * radius)


func _edge_spawn_pos(min_dist_player: float) -> Vector3:
	var best := Vector3(13.5, 0.0, 0.0)
	for attempt in range(8):
		var a := _rng.randf_range(0.0, TAU)
		var p := _ring_spawn_pos(_rng.randf_range(12.4, 14.4), a)
		best = p
		if p.distance_to(player_pos) >= min_dist_player:
			break
	return best


func _apply_overlay(node: Node, mat: Material) -> void:
	if node is MeshInstance3D:
		(node as MeshInstance3D).material_overlay = mat
	for c in node.get_children():
		_apply_overlay(c, mat)


func _spawn_enemy(type: String, pos: Vector3) -> Dictionary:
	var root := Node3D.new()
	root.name = "Nailong_" + type
	add_child(root)
	var spin := Node3D.new()
	spin.name = "Spin"
	root.add_child(spin)
	var visual := Node3D.new()
	visual.name = "Visual"
	spin.add_child(visual)

	var height := 0.85
	var radius := 0.48
	var hp_max := 16.0
	var speed := 3.6
	var damage := 6.0
	var vis_base_y := 0.0
	var roll_pivot := 0.0
	match type:
		"mini":
			height = 0.85
			radius = 0.48
			hp_max = 16.0
			speed = 3.55 + 0.14 * float(wave - 1)
			damage = 6.0
		"rolling":
			height = 1.25
			radius = 0.62
			hp_max = 46.0
			speed = 5.2 + 0.12 * float(wave - 1)
			damage = 11.0
			roll_pivot = 0.64
			spin.position.y = roll_pivot
			visual.position.y = -roll_pivot
			vis_base_y = -roll_pivot
		"boss":
			height = 3.2
			radius = 1.35
			hp_max = 520.0 + 140.0 * float(wave - 1)
			speed = 1.95
			damage = 20.0
	if type != "boss":
		hp_max = round(hp_max * (1.0 + 0.12 * float(wave - 1)))

	var model := AssetKit.load_glb(MODEL_DIR + "nailong.glb", height, 0.0)
	if model != null:
		visual.add_child(model)
	else:
		var fb := _make_mat(Color(1.0, 0.82, 0.18), 0.7, 0.05, 0.15, 0.3)
		_add_cylinder(visual, radius * 0.6, radius * 0.85, height, Vector3(0.0, height * 0.5, 0.0), fb, Vector3.ZERO, 12)

	# 轮廓着色 / 受击闪白
	var overlay: StandardMaterial3D = null
	var base_alpha := 0.0
	match type:
		"mini":
			overlay = _make_add_mat(Color(0.6, 0.96, 1.0), 0.0)
			base_alpha = 0.0
		"rolling":
			overlay = _make_add_mat(Color(1.0, 0.42, 0.04), 0.42)
			base_alpha = 0.42
		"boss":
			overlay = _make_add_mat(Color(1.0, 0.16, 0.1), 0.16)
			base_alpha = 0.16
	if overlay != null and model != null:
		_apply_overlay(model, overlay)

	# 类型装饰
	if type == "rolling":
		var fire_ring := _add_torus(root, 0.56, 0.74, Vector3(0.0, 0.07, 0.0), _make_mat(Color(1.0, 0.5, 0.1), 0.3, 0.1, 2.6, 0.3), Vector3.ZERO, 28, false)
		fire_ring.name = "FireRing"
	elif type == "boss":
		_add_torus(root, 1.5, 1.72, Vector3(0.0, 0.08, 0.0), _make_mat(Color(1.0, 0.2, 0.16), 0.3, 0.1, 2.4, 0.3), Vector3.ZERO, 40, false)
		# 小皇冠
		var crown_mat := _make_mat(Color(1.0, 0.82, 0.22), 0.28, 0.7, 0.6, 0.7)
		_add_torus(spin, 0.44, 0.56, Vector3(0.0, 3.06, 0.0), crown_mat, Vector3.ZERO, 20, false)
		for k in range(5):
			var ca := float(k) / 5.0 * TAU
			_add_cylinder(spin, 0.0, 0.095, 0.34, Vector3(cos(ca) * 0.5, 3.26, sin(ca) * 0.5), crown_mat, Vector3.ZERO, 6, false)

	# Boss 悬浮血条 + 名牌
	var bar_root: Node3D = null
	var bar_holder: Node3D = null
	if type == "boss":
		bar_root = Node3D.new()
		bar_root.name = "BossBar"
		bar_root.position = Vector3(0.0, 3.92, 0.0)
		root.add_child(bar_root)
		var bg := MeshInstance3D.new()
		var bg_mesh := QuadMesh.new()
		bg_mesh.size = Vector2(3.1, 0.36)
		bg.mesh = bg_mesh
		bg.material_override = _make_billboard_mat(Color(0.02, 0.03, 0.06, 0.86), 0.86)
		bg.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		bar_root.add_child(bg)
		bar_holder = Node3D.new()
		bar_holder.position = Vector3(-1.48, 0.0, 0.01)
		bar_root.add_child(bar_holder)
		var fill := MeshInstance3D.new()
		var fill_mesh := QuadMesh.new()
		fill_mesh.size = Vector2(2.96, 0.22)
		fill.mesh = fill_mesh
		fill.position = Vector3(1.48, 0.0, 0.0)
		var fill_mat := StandardMaterial3D.new()
		fill_mat.albedo_color = Color(1.0, 0.32, 0.2)
		fill_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		fill_mat.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
		fill_mat.billboard_keep_scale = true
		fill_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
		fill_mat.disable_receive_shadows = true
		fill.material_override = fill_mat
		fill.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		bar_holder.add_child(fill)
		if ui_font != null:
			var tag := Label3D.new()
			tag.text = "巨型 Boss 奶龙"
			tag.font = ui_font
			tag.font_size = 54
			tag.pixel_size = 0.0068
			tag.outline_size = 14
			tag.modulate = Color(1.0, 0.86, 0.4)
			tag.outline_modulate = Color(0.05, 0.02, 0.02, 0.95)
			tag.billboard = BaseMaterial3D.BILLBOARD_ENABLED
			tag.position = Vector3(0.0, 4.52, 0.0)
			tag.no_depth_test = true
			root.add_child(tag)

	var e := {
		"node": root, "spin": spin, "visual": visual, "overlay": overlay, "base_alpha": base_alpha,
		"type": type, "hp": hp_max, "max_hp": hp_max, "radius": radius, "speed": speed,
		"damage": damage, "pos": pos, "knock": Vector3.ZERO, "state": "alive",
		"flash": 0.0, "pop": 0.0, "phase": _rng.randf_range(0.0, TAU), "phase0": _rng.randf_range(0.0, TAU),
		"fly_vel": Vector3.ZERO, "fly_spin": Vector3.ZERO, "fly_t": 0.0, "fly_dur": 1.6,
		"attack_cd": 0.0, "vis_base_y": vis_base_y, "roll_pivot": roll_pivot,
		"bar_root": bar_root, "bar_holder": bar_holder,
	}
	root.position = pos
	root.rotation.y = _rng.randf_range(0.0, TAU)
	if type == "boss":
		root.scale = Vector3.ONE * 0.2
		var tw := root.create_tween()
		tw.tween_property(root, "scale", Vector3.ONE, 0.55).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)
	enemies.append(e)
	return e


func _update_spawning(delta: float) -> void:
	wave_t += delta
	if wave_t >= WAVE_DURATION:
		wave_t = 0.0
		wave += 1
		_update_score_hud()
		if wave % 2 == 1:
			_spawn_enemy("boss", _edge_spawn_pos(10.0))
			_show_hint("警告：第 %d 波 · 巨型 Boss 奶龙登场！！" % wave, 2.4)
			add_trauma(0.45)
			_play_sfx("boss", 0.8, 0.0)
		else:
			_show_hint("第 %d 波奶龙大军来袭！" % wave, 1.8)
		HarnessBridge.report_state({"state": "playing", "kills": kills, "wave": wave})

	spawn_t -= delta
	if spawn_t <= 0.0:
		spawn_t = maxf(0.55, 1.35 - 0.08 * float(wave - 1))
		if _alive_count() < MAX_ALIVE:
			var pack := 2
			if _rng.randf() < 0.3 + 0.06 * float(wave):
				pack = 3
			var base_ang := _rng.randf_range(0.0, TAU)
			for k in range(pack):
				if _alive_count() >= MAX_ALIVE:
					break
				var ang := base_ang + float(k) * 0.24 + _rng.randf_range(-0.08, 0.08)
				_spawn_enemy("mini", _ring_spawn_pos(13.4 + _rng.randf_range(-1.1, 1.1), ang))

	rolling_t -= delta
	if rolling_t <= 0.0:
		rolling_t = maxf(2.2, 5.4 - 0.25 * float(wave - 1))
		if _alive_count() < MAX_ALIVE:
			_spawn_enemy("rolling", _edge_spawn_pos(11.5))


# ------------------------------------------------------------
# 武器
# ------------------------------------------------------------

func _update_weapons(delta: float) -> void:
	laser_t -= delta
	if laser_t <= 0.0:
		laser_t = laser_interval
		_fire_censor_laser()

	beam_cd = maxf(beam_cd - delta, 0.0)
	beam_auto_t -= delta
	if beam_cd <= 0.0 and beam_auto_t <= 0.0 and _alive_count() > 0:
		_cast_ultra_beam()

	grenade_cd = maxf(grenade_cd - delta, 0.0)
	if grenade_cd <= 0.0 and _alive_count() > 0:
		grenade_cd = grenade_cd_max
		_throw_grenades()


func _try_manual_beam() -> void:
	if state != State.PLAYING:
		return
	if beam_cd > 0.0:
		return
	_cast_ultra_beam()


func _fire_censor_laser() -> void:
	var origin := player_pos + Vector3(0.0, 1.15, 0.0)
	var targets: Array = []
	for e in enemies:
		if e["state"] != "alive":
			continue
		var ep: Vector3 = (e["pos"] as Vector3) + Vector3(0.0, float(e["radius"]) * 0.8, 0.0)
		var d := ep - origin
		if d.length() <= 19.0:
			targets.append([d.length_squared(), e])
	if targets.is_empty():
		return
	targets.sort_custom(func(a: Array, b: Array) -> bool: return float(a[0]) < float(b[0]))
	var n := mini(laser_targets, targets.size())
	for k in range(n):
		var tgt: Dictionary = targets[k][1]
		var ep2: Vector3 = (tgt["pos"] as Vector3) + Vector3(0.0, float(tgt["radius"]) * 0.85, 0.0)
		var to := ep2 - origin
		var dir := to.normalized()
		var max_len := minf(to.length() + 5.5, 19.5)
		laser_alt = not laser_alt
		var col := COL_CYAN if laser_alt else COL_MAGENTA
		_spawn_laser_beam(origin, dir, max_len, col)
		for o in enemies:
			if o["state"] != "alive":
				continue
			var op: Vector3 = (o["pos"] as Vector3) + Vector3(0.0, float(o["radius"]) * 0.8, 0.0)
			var rel := op - origin
			var proj := rel.dot(dir)
			if proj < 0.0 or proj > max_len + float(o["radius"]):
				continue
			var perp := (rel - dir * proj).length()
			if perp <= 0.55 + float(o["radius"]) * 0.65:
				_spawn_burst(op, col, 5, 3.6, 0.055, 0.28)
				_damage_enemy(o, laser_dmg, dir, 1.0, 2.2)
		_play_sfx("laser", 1.0 if laser_alt else 1.15, 0.04)


func _spawn_laser_beam(origin: Vector3, dir: Vector3, length: float, col: Color) -> void:
	var root := Node3D.new()
	add_child(root)
	root.position = origin
	root.quaternion = Quaternion(Vector3.UP, dir)
	var outer_mat := _make_add_mat(col, 0.6)
	var mid_mat := _make_add_mat(col.lightened(0.45), 0.85)
	var core_mat := _make_add_mat(Color(1.0, 1.0, 1.0), 1.0)
	_add_cylinder(root, 0.19, 0.19, 1.0, Vector3(0.0, length * 0.5, 0.0), outer_mat, Vector3.ZERO, 8, false, Vector3(1.0, length, 1.0))
	_add_cylinder(root, 0.1, 0.1, 1.0, Vector3(0.0, length * 0.5, 0.0), mid_mat, Vector3.ZERO, 8, false, Vector3(1.0, length, 1.0))
	_add_cylinder(root, 0.048, 0.048, 1.0, Vector3(0.0, length * 0.5, 0.0), core_mat, Vector3.ZERO, 6, false, Vector3(1.0, length, 1.0))
	_add_sphere(root, 0.26, Vector3.ZERO, mid_mat, Vector3.ONE, 10, 5, false)
	var tw := root.create_tween()
	tw.tween_property(root, "scale", Vector3(0.05, 1.0, 0.05), 0.17).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)
	tw.tween_callback(root.queue_free)


func _cast_ultra_beam() -> void:
	beam_cd = beam_cd_max
	beam_auto_t = _rng.randf_range(0.9, 1.5)
	# 自动瞄准最近的奶龙
	var aim := player_face
	var best_d := 1.0e9
	for e in enemies:
		if e["state"] != "alive":
			continue
		var d: Vector3 = (e["pos"] as Vector3) - player_pos
		d.y = 0.0
		var l := d.length()
		if l < best_d and l > 0.05:
			best_d = l
			aim = d.normalized()
	player_face = aim
	var origin := player_pos + Vector3(0.0, 1.12, 0.0) + aim * 0.45
	var length := 27.0
	var root := Node3D.new()
	add_child(root)
	root.position = origin
	root.quaternion = Quaternion(Vector3.UP, aim)
	var w := beam_width
	var bm_outer := _make_add_mat(Color(1.0, 0.72, 0.18), 0.5)
	var bm_mid := _make_add_mat(Color(1.0, 0.93, 0.62), 0.8)
	var bm_core := _make_add_mat(Color(1.0, 1.0, 0.95), 1.0)
	_add_cylinder(root, w * 0.98, w * 0.98, 1.0, Vector3(0.0, length * 0.5, 0.0), bm_outer, Vector3.ZERO, 16, false, Vector3(1.0, length, 1.0))
	_add_cylinder(root, w * 0.6, w * 0.6, 1.0, Vector3(0.0, length * 0.5, 0.0), bm_mid, Vector3.ZERO, 14, false, Vector3(1.0, length, 1.0))
	_add_cylinder(root, w * 0.28, w * 0.28, 1.0, Vector3(0.0, length * 0.5, 0.0), bm_core, Vector3.ZERO, 12, false, Vector3(1.0, length, 1.0))
	_add_sphere(root, w * 0.85, Vector3.ZERO, bm_mid, Vector3.ONE, 14, 7, false)
	# 地面能量环
	var ring := _add_torus(self, 0.72, 0.92, player_pos + Vector3(0.0, 0.1, 0.0), _make_add_mat(Color(1.0, 0.86, 0.4), 0.85), Vector3.ZERO, 36, false)
	ring.scale = Vector3(0.5, 1.0, 0.5)
	var twr := create_tween().set_parallel(true)
	twr.tween_property(ring, "scale", Vector3(4.2, 1.0, 4.2), 0.42).set_trans(Tween.TRANS_QUART).set_ease(Tween.EASE_OUT)
	twr.tween_property(ring, "transparency", 1.0, 0.42)
	twr.chain().tween_callback(ring.queue_free)

	beams.append({
		"node": root, "t": 0.0, "dur": 0.62, "dir": aim, "hit2": false,
		"dmg": beam_dmg, "width": w, "origin": origin,
		"sweep": _rng.randf_range(0.18, 0.3) * (1.0 if _rng.randf() < 0.5 else -1.0),
	})
	_apply_beam_damage(origin, aim, beam_dmg, w)
	_hero_anim_lock = 0.55
	_set_hero_anim("punch", 1.7)
	_play_sfx("beam", 1.0, 0.03)
	add_trauma(0.55)
	_cam_kick = 6.5
	_flash_screen(Color(1.0, 0.92, 0.6), 0.3)
	_spawn_burst(origin, Color(1.0, 0.9, 0.55), 16, 6.5, 0.075, 0.42)
	_show_hint("奥特光线！！", 0.85)


func _apply_beam_damage(origin: Vector3, dir: Vector3, dmg: float, width: float) -> void:
	for e in enemies:
		if e["state"] != "alive":
			continue
		var ep: Vector3 = (e["pos"] as Vector3) + Vector3(0.0, float(e["radius"]) * 0.7, 0.0)
		var rel := ep - origin
		var proj := rel.dot(dir)
		if proj < -1.2 or proj > 28.0:
			continue
		var perp := (rel - dir * proj).length()
		if perp <= width + float(e["radius"]) * 0.9:
			_spawn_burst(ep, Color(1.0, 0.88, 0.45), 8, 5.5, 0.07, 0.45)
			_damage_enemy(e, dmg, dir, 1.4, 5.0)


func _pick_grenade_target() -> Vector3:
	var best_score := -1.0e9
	var best_pos := Vector3.ZERO
	var found := false
	for e in enemies:
		if e["state"] != "alive":
			continue
		var p: Vector3 = e["pos"]
		var cnt := 0.0
		for o in enemies:
			if o["state"] != "alive":
				continue
			var d: Vector3 = (o["pos"] as Vector3) - p
			d.y = 0.0
			var l := d.length()
			if l < 4.4:
				cnt += 1.0 - l / 7.0
		var score := cnt - p.distance_to(player_pos) * 0.035
		if score > best_score:
			best_score = score
			best_pos = p
			found = true
	return best_pos if found else Vector3.INF


func _throw_grenades() -> void:
	var target_pos := _pick_grenade_target()
	if target_pos == Vector3.INF:
		return
	var start := player_pos + Vector3(0.0, 1.3, 0.0)
	for k in range(grenade_count):
		var off := Vector3.ZERO
		if k > 0:
			var ang := float(k) * 2.1 + _rng.randf_range(0.0, 1.2)
			off = Vector3(cos(ang), 0.0, sin(ang)) * _rng.randf_range(1.6, 2.9)
		var tgt := target_pos + off
		tgt.x = clampf(tgt.x, -ARENA_RADIUS + 0.8, ARENA_RADIUS - 0.8)
		tgt.z = clampf(tgt.z, -ARENA_RADIUS + 0.8, ARENA_RADIUS - 0.8)
		tgt.y = 0.0
		var node := Node3D.new()
		add_child(node)
		_add_sphere(node, 0.24, Vector3.ZERO, _make_mat(Color(0.72, 0.35, 1.0), 0.3, 0.1, 3.0, 0.3), Vector3.ONE, 12, 6)
		_add_sphere(node, 0.43, Vector3.ZERO, _make_add_mat(Color(0.55, 0.85, 1.0), 0.42), Vector3.ONE, 12, 6, false)
		node.position = start
		grenades.append({
			"node": node, "start": start, "target": tgt, "t": 0.0,
			"dur": 0.72 + 0.07 * float(k), "arc": 3.4, "phase": 0,
			"spin": _rng.randf_range(5.0, 8.0),
		})
	_play_sfx("throw", 1.0, 0.06)


func _update_grenades(delta: float) -> void:
	var i := grenades.size() - 1
	while i >= 0:
		var g: Dictionary = grenades[i]
		g["t"] = float(g["t"]) + delta
		var t: float = g["t"]
		var dur: float = g["dur"]
		var node: Node3D = g["node"]
		var start: Vector3 = g["start"]
		var target: Vector3 = g["target"]
		var phase: int = g["phase"]
		var u := clampf(t / maxf(dur, 0.01), 0.0, 1.0)
		node.position = start.lerp(target, u) + Vector3.UP * (sin(u * PI) * float(g["arc"]))
		node.rotation.x += float(g["spin"]) * delta
		node.rotation.z += float(g["spin"]) * 0.7 * delta
		if u >= 1.0:
			if phase == 0:
				# 落地弹一下再炸
				g["phase"] = 1
				g["t"] = 0.0
				g["start"] = target
				var dir_out := target - player_pos
				dir_out.y = 0.0
				if dir_out.length() < 0.1:
					dir_out = Vector3(1.0, 0.0, 0.0)
				dir_out = dir_out.normalized().rotated(Vector3.UP, _rng.randf_range(-0.7, 0.7))
				var land := target + dir_out * 1.6
				land.x = clampf(land.x, -ARENA_RADIUS + 0.8, ARENA_RADIUS - 0.8)
				land.z = clampf(land.z, -ARENA_RADIUS + 0.8, ARENA_RADIUS - 0.8)
				land.y = 0.0
				g["target"] = land
				g["dur"] = 0.34
				g["arc"] = 1.15
				_spawn_burst(target + Vector3(0.0, 0.12, 0.0), Color(0.75, 0.55, 1.0), 6, 2.8, 0.05, 0.3)
				_play_sfx("thud", 1.25, 0.06)
			else:
				_explode_grenade(target)
				node.queue_free()
				grenades.remove_at(i)
		i -= 1


func _explode_grenade(pos: Vector3) -> void:
	var r := grenade_radius
	var center := pos + Vector3(0.0, 0.35, 0.0)
	for e in enemies:
		if e["state"] != "alive":
			continue
		var d: Vector3 = (e["pos"] as Vector3) - pos
		d.y = 0.0
		var l := d.length()
		if l <= r + float(e["radius"]) * 0.6:
			var dir := Vector3(0.0, 0.0, 1.0)
			if l > 0.01:
				dir = d / l
			_damage_enemy(e, grenade_dmg, dir, 1.2, 8.0)

	# 紫 / 青双色扩张冲击波球
	var sw := Node3D.new()
	add_child(sw)
	sw.position = center
	var m1 := _make_add_mat(Color(0.68, 0.32, 1.0), 0.42)
	var m2 := _make_add_mat(Color(0.3, 0.9, 1.0), 0.36)
	_add_sphere(sw, 1.0, Vector3.ZERO, m1, Vector3.ONE, 22, 11, false)
	_add_sphere(sw, 0.72, Vector3.ZERO, m2, Vector3.ONE, 16, 8, false)
	sw.scale = Vector3.ONE * 0.3
	var tw := sw.create_tween().set_parallel(true)
	tw.tween_property(sw, "scale", Vector3.ONE * r, 0.34).set_trans(Tween.TRANS_QUART).set_ease(Tween.EASE_OUT)
	tw.tween_property(m1, "albedo_color:a", 0.0, 0.38).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)
	tw.tween_property(m2, "albedo_color:a", 0.0, 0.38).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)
	tw.chain().tween_callback(sw.queue_free)

	# 地面扩散环
	var ring := _add_torus(self, 0.86, 1.0, pos + Vector3(0.0, 0.12, 0.0), _make_add_mat(Color(0.78, 0.48, 1.0), 0.85), Vector3.ZERO, 48, false)
	ring.scale = Vector3(0.4, 1.0, 0.4)
	var tw2 := ring.create_tween().set_parallel(true)
	tw2.tween_property(ring, "scale", Vector3(r * 1.15, 1.0, r * 1.15), 0.42).set_trans(Tween.TRANS_QUART).set_ease(Tween.EASE_OUT)
	tw2.tween_property(ring, "transparency", 1.0, 0.42)
	tw2.chain().tween_callback(ring.queue_free)

	# 瞬时点光
	var l := OmniLight3D.new()
	l.light_color = Color(0.72, 0.48, 1.0)
	l.light_energy = 3.4
	l.omni_range = r * 2.3
	l.omni_attenuation = 1.2
	l.position = center + Vector3(0.0, 1.2, 0.0)
	add_child(l)
	var tw3 := l.create_tween()
	tw3.tween_property(l, "light_energy", 0.0, 0.36).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)
	tw3.tween_callback(l.queue_free)

	_spawn_burst(center, Color(0.75, 0.42, 1.0), 24, 9.0, 0.095, 0.55)
	_spawn_burst(center, Color(0.35, 0.92, 1.0), 16, 6.5, 0.085, 0.5)
	_spawn_burst(center, Color(1.0, 0.85, 0.35), 14, 7.5, 0.08, 0.55)
	_play_sfx("boom", 1.0, 0.05)
	add_trauma(0.48)


# ------------------------------------------------------------
# 敌人更新 / 伤害 / 击飞
# ------------------------------------------------------------

func _update_enemies(delta: float) -> void:
	var i := enemies.size() - 1
	while i >= 0:
		var e: Dictionary = enemies[i]
		var st: String = e["state"]
		if st == "flying":
			_update_flying(e, delta)
			if e["state"] == "dead":
				enemies.remove_at(i)
		elif st == "alive":
			_update_enemy_alive(e, delta)
		i -= 1


func _update_enemy_alive(e: Dictionary, delta: float) -> void:
	var root: Node3D = e["node"]
	var spin: Node3D = e["spin"]
	var visual: Node3D = e["visual"]
	var pos: Vector3 = e["pos"]
	var type: String = e["type"]
	var radius: float = e["radius"]
	var to_p := player_pos - pos
	to_p.y = 0.0
	var dist := to_p.length()
	var dir := Vector3(0.0, 0.0, 1.0)
	if dist > 0.001:
		dir = to_p / dist
	var speed: float = e["speed"]
	var phase: float = float(e["phase"]) + delta
	e["phase"] = phase
	var phase0: float = e["phase0"]
	var vel := Vector3.ZERO
	if state == State.PLAYING:
		match type:
			"mini":
				var side := Vector3(-dir.z, 0.0, dir.x)
				vel = dir * speed + side * sin(phase * 4.4 + phase0) * speed * 0.72
			_:
				vel = dir * speed
	# 彼此分离，避免叠在一起
	for o in enemies:
		if o == e or o["state"] != "alive":
			continue
		var d: Vector3 = pos - (o["pos"] as Vector3)
		d.y = 0.0
		var dd := d.length()
		var min_d: float = radius + float(o["radius"]) + 0.18
		if dd < min_d and dd > 0.001:
			vel += d / dd * (min_d - dd) * 6.0
	var knock: Vector3 = e["knock"]
	knock = knock.move_toward(Vector3.ZERO, 20.0 * delta)
	e["knock"] = knock
	pos += (vel + knock) * delta
	var flat := Vector2(pos.x, pos.z)
	var lim := ARENA_RADIUS - radius * 0.5
	if flat.length() > lim:
		flat = flat.normalized() * lim
		pos.x = flat.x
		pos.z = flat.y
	e["pos"] = pos
	root.position = pos
	if dist > 0.05:
		root.rotation.y = lerp_angle(root.rotation.y, atan2(dir.x, dir.z), 1.0 - exp(-8.0 * delta))

	var vis_base_y: float = e["vis_base_y"]
	match type:
		"mini":
			spin.rotation = Vector3.ZERO
			visual.rotation.z = sin(phase * 11.0 + phase0) * 0.2
			visual.position = Vector3(0.0, vis_base_y + absf(sin(phase * 11.0 + phase0)) * 0.09, 0.0)
		"rolling":
			spin.rotation.x += speed * delta / maxf(float(e["roll_pivot"]), 0.3)
			spin.rotation.y = 0.0
			spin.rotation.z = 0.0
			visual.rotation.z = 0.0
			visual.position = Vector3(0.0, vis_base_y, 0.0)
		"boss":
			var stomp := absf(sin(phase * 4.0))
			spin.rotation = Vector3(0.06, 0.0, sin(phase * 4.0) * 0.07)
			visual.position = Vector3(0.0, vis_base_y + stomp * 0.15, 0.0)

	# 挤压回弹
	var pop: float = float(e["pop"])
	if pop > 0.001:
		var s := 1.0 + pop * 0.35
		visual.scale = Vector3(1.0 / sqrt(s), s, 1.0 / sqrt(s))
		e["pop"] = maxf(pop - delta * 5.0, 0.0)
	else:
		visual.scale = Vector3.ONE

	# 受击闪白
	var flash: float = maxf(float(e["flash"]) - delta * 5.5, 0.0)
	e["flash"] = flash
	var ov = e["overlay"]
	if ov != null:
		(ov as StandardMaterial3D).albedo_color.a = clampf(float(e["base_alpha"]) + flash * 0.72, 0.0, 1.0)

	# Boss 血条
	var br = e["bar_root"]
	if br != null:
		(br as Node3D).rotation.y = -root.rotation.y
		var holder: Node3D = e["bar_holder"]
		holder.scale.x = maxf(clampf(float(e["hp"]) / float(e["max_hp"]), 0.0, 1.0), 0.002)

	# 撞击玩家
	if state == State.PLAYING:
		e["attack_cd"] = maxf(float(e["attack_cd"]) - delta, 0.0)
		if dist < radius + PLAYER_RADIUS and float(e["attack_cd"]) <= 0.0 and invuln <= 0.0:
			e["attack_cd"] = 0.9
			_hurt_player(float(e["damage"]), dir)


func _update_flying(e: Dictionary, delta: float) -> void:
	var t: float = float(e["fly_t"]) + delta
	e["fly_t"] = t
	var pos: Vector3 = e["pos"]
	var vel: Vector3 = e["fly_vel"]
	vel.y -= 25.0 * delta
	pos += vel * delta
	e["pos"] = pos
	e["fly_vel"] = vel
	var root: Node3D = e["node"]
	root.position = pos
	var spin: Node3D = e["spin"]
	var fs: Vector3 = e["fly_spin"]
	spin.rotation += fs * delta
	var visual: Node3D = e["visual"]
	var pop := exp(-t * 9.0)
	var sy := 1.0 + 0.6 * pop
	visual.scale = Vector3(1.0 / sqrt(sy), sy, 1.0 / sqrt(sy))
	if t >= float(e["fly_dur"]):
		e["state"] = "dead"
		_spawn_burst(pos, Color(1.0, 0.9, 0.5), 10, 4.2, 0.07, 0.45)
		root.queue_free()


func _damage_enemy(e: Dictionary, amount: float, dir: Vector3, power: float, push: float) -> void:
	if e["state"] != "alive":
		return
	e["hp"] = float(e["hp"]) - amount
	e["flash"] = 1.0
	e["pop"] = maxf(float(e["pop"]), 0.8)
	var type: String = e["type"]
	if float(e["hp"]) <= 0.0:
		_launch_enemy(e, dir, power)
	else:
		var kb := push * (0.22 if type == "boss" else 1.0)
		var d := dir
		d.y = 0.0
		if d.length() > 0.01:
			e["knock"] = (e["knock"] as Vector3) + d.normalized() * kb


func _launch_enemy(e: Dictionary, dir: Vector3, power: float) -> void:
	if e["state"] != "alive":
		return
	var type: String = e["type"]
	var d := dir
	d.y = 0.0
	if d.length() < 0.01:
		d = Vector3(_rng.randf_range(-1.0, 1.0), 0.0, _rng.randf_range(-1.0, 1.0))
	d = d.normalized()
	var xz_min := 16.0
	var xz_max := 28.0
	var up_min := 12.0
	var up_max := 22.0
	var spin_mag := 15.0
	var dur := 1.6
	var pitch := 1.32
	match type:
		"rolling":
			xz_min = 14.0
			xz_max = 24.0
			up_min = 11.0
			up_max = 18.0
			spin_mag = 13.0
			dur = 1.6
			pitch = 1.0
		"boss":
			xz_min = 9.0
			xz_max = 15.0
			up_min = 10.0
			up_max = 15.0
			spin_mag = 5.0
			dur = 2.2
			pitch = 0.56
	var fly_vel := d * _rng.randf_range(xz_min, xz_max) * power + Vector3.UP * _rng.randf_range(up_min, up_max) * (0.78 + 0.22 * power)
	var spin_dir := Vector3(_rng.randf_range(-1.0, 1.0), _rng.randf_range(-1.0, 1.0), _rng.randf_range(-1.0, 1.0))
	if spin_dir.length() < 0.05:
		spin_dir = Vector3(1.0, 0.4, 0.3)
	e["state"] = "flying"
	e["fly_t"] = 0.0
	e["fly_dur"] = dur
	e["fly_vel"] = fly_vel
	e["fly_spin"] = spin_dir.normalized() * spin_mag * _rng.randf_range(0.85, 1.25)
	e["pop"] = 1.0
	e["flash"] = 1.0
	var br = e["bar_root"]
	if br != null:
		(br as Node3D).visible = false

	var burst_pos: Vector3 = (e["pos"] as Vector3) + Vector3(0.0, float(e["radius"]) + 0.25, 0.0)
	var big := type != "mini"
	_spawn_burst(burst_pos, Color(1.0, 0.84, 0.25), 34 if type == "boss" else (20 if big else 16), 7.0, 0.09, 0.65)
	_spawn_burst(burst_pos, Color(1.0, 0.98, 0.85), 14 if type == "boss" else 8, 4.5, 0.065, 0.42)
	_play_sfx("pop_big" if big else "pop_small", pitch, 0.08)
	add_trauma(0.4 if type == "boss" else (0.1 if big else 0.06))
	if type == "boss":
		_show_hint("巨型 Boss 奶龙 被击飞上天！！", 1.8)
		_cam_kick = 5.0

	kills += 1
	kills_to_upgrade += 1
	_update_score_hud()
	if kills_to_upgrade >= KILLS_PER_UPGRADE:
		kills_to_upgrade -= KILLS_PER_UPGRADE
		pending_upgrades += 1
		_show_picker()


func _hurt_player(amount: float, from_dir: Vector3) -> void:
	if invuln > 0.0 or state != State.PLAYING:
		return
	hp = maxf(hp - amount, 0.0)
	invuln = 0.85
	player_knock = from_dir * 11.0
	add_trauma(0.42)
	_play_sfx("hurt", 1.0, 0.05)
	_spawn_burst(player_pos + Vector3(0.0, 1.1, 0.0), Color(1.0, 0.35, 0.3), 14, 5.2, 0.075, 0.45)
	_flash_screen(Color(1.0, 0.15, 0.1), 0.3)
	_update_score_hud()
	if hp <= 0.0:
		_game_over()


func _game_over() -> void:
	state = State.GAME_OVER
	player_knock = Vector3.ZERO
	player_vel = Vector3.ZERO
	_hero_anim_lock = 9999.0
	_set_hero_anim("death", 1.0)
	_play_sfx("lose", 1.0, 0.0)
	_hide_picker()
	result_title.text = "被奶龙淹没了！"
	result_stats.text = "消灭奶龙 %d 只  ·  撑到第 %d 波  ·  激光 Lv.%d / 光线 Lv.%d / 手雷 Lv.%d" % [kills, wave, laser_lvl, beam_lvl, grenade_lvl]
	result_center.visible = true
	HarnessBridge.report_state({"state": "game_over", "kills": kills, "wave": wave})


func _update_beams(delta: float) -> void:
	var i := beams.size() - 1
	while i >= 0:
		var b: Dictionary = beams[i]
		var t: float = float(b["t"]) + delta
		b["t"] = t
		var dur: float = b["dur"]
		var node: Node3D = b["node"]
		var dir: Vector3 = b["dir"]
		var u := clampf(t / dur, 0.0, 1.0)
		var sweep := sin(u * PI) * float(b["sweep"])
		var cur_dir := dir.rotated(Vector3.UP, sweep)
		node.quaternion = Quaternion(Vector3.UP, cur_dir)
		var thick := 1.0 + 0.2 * sin(t * 46.0)
		var fade := 1.0
		if t < 0.08:
			fade = t / 0.08
			thick *= 0.55 + 0.45 * fade
		elif t > dur - 0.24:
			fade = clampf((dur - t) / 0.24, 0.0, 1.0)
		var sc := thick * (0.35 + 0.65 * fade)
		node.scale = Vector3(sc, 1.0, sc)
		if not bool(b["hit2"]) and t >= 0.22:
			b["hit2"] = true
			_apply_beam_damage(b["origin"] as Vector3, cur_dir, float(b["dmg"]) * 0.55, float(b["width"]))
		if t >= dur:
			node.queue_free()
			beams.remove_at(i)
		i -= 1


# ------------------------------------------------------------
# 升级词条
# ------------------------------------------------------------

func _apply_upgrade(idx: int) -> String:
	match idx:
		0:
			laser_lvl += 1
			laser_dmg += 8.0
			laser_interval = maxf(0.15, laser_interval * 0.82)
			if laser_lvl % 2 == 0:
				laser_targets = mini(4, laser_targets + 1)
			return "屏蔽词激光 Lv.%d" % laser_lvl
		1:
			beam_lvl += 1
			beam_dmg += 28.0
			beam_width = minf(3.6, beam_width + 0.55)
			beam_cd_max = maxf(2.0, beam_cd_max * 0.86)
			return "奥特光线 Lv.%d" % beam_lvl
		_:
			grenade_lvl += 1
			grenade_dmg += 22.0
			grenade_radius = minf(7.2, grenade_radius + 0.45)
			grenade_cd_max = maxf(1.5, grenade_cd_max * 0.87)
			grenade_count = mini(4, 1 + (grenade_lvl - 1))
			return "静音手雷 Lv.%d" % grenade_lvl


func _choose_upgrade(idx: int) -> void:
	if state != State.PLAYING or pending_upgrades <= 0:
		return
	pending_upgrades -= 1
	var up_name := _apply_upgrade(idx)
	_play_sfx("upgrade", 1.0, 0.02)
	_hero_anim_lock = 0.75
	_set_hero_anim("dance", 1.2)
	_spawn_burst(player_pos + Vector3(0.0, 1.2, 0.0), COL_GOLD, 18, 5.2, 0.075, 0.5)
	_update_score_hud()
	if pending_upgrades > 0:
		picker_title.text = "升级！还有 %d 次选择（按 1 / 2 / 3 或点击）" % pending_upgrades
		_pop_hud_label(picker_center)
	else:
		picker_center.visible = false
	_show_hint("已升级：" + up_name, 1.3)


func _show_picker() -> void:
	if state != State.PLAYING:
		return
	picker_title.text = "升级！按 1 / 2 / 3 或点击选择词条" if pending_upgrades <= 1 else "升级！还有 %d 次选择（按 1 / 2 / 3 或点击）" % pending_upgrades
	picker_center.visible = true
	_pop_hud_label(picker_center)
	_play_sfx("pickup", 1.15, 0.03)


func _hide_picker() -> void:
	if picker_center != null:
		picker_center.visible = false


# ============================================================
# 粒子 / 屏幕反馈 / 相机
# ============================================================

func spawn_burst(pos: Vector3, color: Color, amount: int = 16, speed: float = 5.0, size: float = 0.08, lifetime: float = 0.55) -> void:
	var p := CPUParticles3D.new()
	p.amount = clampi(amount, 4, 48)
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
	mat.emission_energy_multiplier = 2.2
	mesh.material = mat
	p.mesh = mesh
	p.position = pos
	add_child(p)
	p.emitting = true
	get_tree().create_timer(lifetime + 0.8).timeout.connect(p.queue_free)


func _spawn_burst(pos: Vector3, color: Color, amount: int = 16, speed: float = 5.0, size: float = 0.08, lifetime: float = 0.55) -> void:
	spawn_burst(pos, color, amount, speed, size, lifetime)


func _flash_screen(color: Color, alpha: float) -> void:
	if screen_flash == null:
		return
	if _flash_tween != null and _flash_tween.is_valid():
		_flash_tween.kill()
	screen_flash.color = Color(color.r, color.g, color.b, alpha)
	_flash_tween = create_tween()
	_flash_tween.tween_property(screen_flash, "color:a", 0.0, 0.42).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)


func add_trauma(amount: float) -> void:
	_trauma = clampf(_trauma + amount, 0.0, 1.0)


func _apply_shake(delta: float) -> void:
	_trauma = maxf(_trauma - 1.8 * delta, 0.0)
	_shake_t += delta * 40.0


func _update_camera(delta: float, snap: bool) -> void:
	var focus := player_pos + Vector3(0.0, 0.5, 0.0)
	var want_pos := focus + Vector3(0.0, 13.0, 11.6)
	var want_look := focus + Vector3(0.0, 0.4, -2.2)
	if snap:
		_cam_pos = want_pos
		_cam_look = want_look
	else:
		_cam_pos = _cam_pos.lerp(want_pos, 1.0 - exp(-6.0 * delta))
		_cam_look = _cam_look.lerp(want_look, 1.0 - exp(-7.0 * delta))
	if cam == null:
		return
	var s := _trauma * _trauma
	var ox := sin(_shake_t * 1.13) * 0.55 * s
	var oy := sin(_shake_t * 1.71 + 1.3) * 0.45 * s
	var oz := sin(_shake_t * 0.87 + 0.4) * 0.34 * s
	cam.position = _cam_pos + Vector3(ox, oy, oz)
	cam.look_at(_cam_look + Vector3(ox * 0.6, oy * 0.6, 0.0), Vector3.UP)
	cam.rotate_object_local(Vector3(0.0, 0.0, 1.0), sin(_shake_t * 0.9 + 0.5) * 0.035 * s)
	_cam_kick = maxf(_cam_kick - delta * 16.0, 0.0)
	cam.fov = 52.0 + _cam_kick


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
	sb.shadow_color = Color(0.0, 0.0, 0.0, 0.32)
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
	lbl.scale = Vector2(1.12, 1.12)
	var tw := create_tween()
	tw.tween_property(lbl, "scale", Vector2.ONE, 0.24).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)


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


func _show_hint(text: String, duration: float = 1.6) -> void:
	_set_hint(text, duration)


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

	# 全屏受击 / 光束闪光层
	screen_flash = ColorRect.new()
	screen_flash.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	screen_flash.color = Color(1.0, 1.0, 1.0, 0.0)
	screen_flash.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(screen_flash)

	# 左上：标题 / 击杀 / 波次 / HP
	var card := _make_pill(Color(0.035, 0.045, 0.085, 0.82), Color(COL_CYAN.r, COL_CYAN.g, COL_CYAN.b, 0.5), 16, 20.0, 12.0)
	card.position = Vector2(22.0, 18.0)
	root.add_child(card)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 5)
	v.mouse_filter = Control.MOUSE_FILTER_IGNORE
	card.add_child(v)
	v.add_child(_make_label("消灭奶龙：全网保卫战", 23, Color(1.0, 0.97, 0.9)))
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 20)
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	v.add_child(row)
	kills_label = _make_label("已消灭奶龙: 0", 26, COL_GOLD)
	row.add_child(kills_label)
	wave_label = _make_label("波次 Wave 1", 19, COL_CYAN)
	wave_label.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	row.add_child(wave_label)
	var hp_row := HBoxContainer.new()
	hp_row.add_theme_constant_override("separation", 10)
	hp_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	v.add_child(hp_row)
	hp_bar = StatBar.new(236.0, 15.0)
	hp_bar.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	hp_row.add_child(hp_bar)
	hp_label = _make_label("HP 100 / 100", 15, Color(0.95, 0.97, 1.0))
	hp_row.add_child(hp_label)

	# 右上：武器等级与冷却
	var wcard := _make_pill(Color(0.035, 0.045, 0.085, 0.82), Color(COL_MAGENTA.r, COL_MAGENTA.g, COL_MAGENTA.b, 0.45), 16, 18.0, 11.0)
	wcard.set_anchors_preset(Control.PRESET_TOP_RIGHT)
	wcard.grow_horizontal = Control.GROW_DIRECTION_BEGIN
	wcard.offset_left = -286.0
	wcard.offset_right = -22.0
	wcard.offset_top = 18.0
	root.add_child(wcard)
	var wv := VBoxContainer.new()
	wv.add_theme_constant_override("separation", 3)
	wv.mouse_filter = Control.MOUSE_FILTER_IGNORE
	wcard.add_child(wv)
	laser_label = _make_label("● 屏蔽词激光  Lv.1", 17, COL_CYAN)
	wv.add_child(laser_label)
	beam_label = _make_label("● 奥特光线  Lv.1", 17, COL_GOLD)
	wv.add_child(beam_label)
	beam_cd_label = _make_label("  空格/左键 释放 · 就绪！", 13, Color(0.95, 0.9, 0.7))
	wv.add_child(beam_cd_label)
	grenade_label = _make_label("● 静音手雷  Lv.1", 17, Color(0.82, 0.62, 1.0))
	wv.add_child(grenade_label)
	grenade_cd_label = _make_label("  自动投掷 · 冷却 1.2s", 13, Color(0.82, 0.8, 0.95))
	wv.add_child(grenade_cd_label)
	xp_label = _make_label("距下次升级  0 / 8", 14, Color(1.0, 0.86, 0.45))
	wv.add_child(xp_label)

	# 中上：事件提示
	var hint_band := CenterContainer.new()
	hint_band.set_anchors_preset(Control.PRESET_TOP_WIDE)
	hint_band.offset_top = 22.0
	hint_band.offset_bottom = 66.0
	hint_band.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(hint_band)
	hint_label = _make_label("", 24, Color(1.0, 0.9, 0.5))
	hint_label.add_theme_color_override("font_outline_color", Color(0.02, 0.03, 0.06, 0.92))
	hint_label.add_theme_constant_override("outline_size", 8)
	hint_label.modulate.a = 0.0
	hint_band.add_child(hint_label)

	# 底部：操作提示
	var bottom_band := CenterContainer.new()
	bottom_band.set_anchors_preset(Control.PRESET_BOTTOM_WIDE)
	bottom_band.offset_top = -56.0
	bottom_band.offset_bottom = -16.0
	bottom_band.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(bottom_band)
	var hint_pill := _make_pill(Color(0.035, 0.045, 0.085, 0.8), Color(1.0, 1.0, 1.0, 0.16), 16, 20.0, 8.0)
	bottom_band.add_child(hint_pill)
	hint_pill.add_child(_make_label("WASD 移动  ·  鼠标/空格 释放奥特光线  ·  1/2/3 选词条  ·  R 重开", 15, Color(0.92, 0.95, 1.0)))

	# 升级词条选择条（非阻塞）
	picker_center = CenterContainer.new()
	picker_center.name = "UpgradePicker"
	picker_center.set_anchors_preset(Control.PRESET_BOTTOM_WIDE)
	picker_center.offset_top = -226.0
	picker_center.offset_bottom = -70.0
	picker_center.mouse_filter = Control.MOUSE_FILTER_IGNORE
	picker_center.visible = false
	root.add_child(picker_center)
	var ppanel := _make_pill(Color(0.03, 0.042, 0.085, 0.92), Color(COL_GOLD.r, COL_GOLD.g, COL_GOLD.b, 0.72), 18, 18.0, 11.0)
	ppanel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	picker_center.add_child(ppanel)
	var pv := VBoxContainer.new()
	pv.add_theme_constant_override("separation", 8)
	pv.mouse_filter = Control.MOUSE_FILTER_IGNORE
	ppanel.add_child(pv)
	picker_title = _make_label("升级！按 1 / 2 / 3 或点击选择词条", 17, COL_GOLD)
	picker_title.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	pv.add_child(picker_title)
	var prow := HBoxContainer.new()
	prow.add_theme_constant_override("separation", 10)
	prow.mouse_filter = Control.MOUSE_FILTER_IGNORE
	pv.add_child(prow)
	var card_defs := [
		["【1】屏蔽词激光 + 射速\n射速 +22% · 伤害 +8 · 每2级多锁1个目标", COL_CYAN],
		["【2】奥特光线 + 范围\n光束加粗 · 伤害 +28 · 冷却 -14%", COL_GOLD],
		["【3】静音手雷 + 连发\n每次多扔1颗 · 范围 +0.45m · 伤害 +22", Color(0.82, 0.62, 1.0)],
	]
	for i in range(3):
		var btn := Button.new()
		btn.name = "UpgradeCard%d" % (i + 1)
		btn.focus_mode = Control.FOCUS_NONE
		btn.custom_minimum_size = Vector2(296.0, 76.0)
		btn.text = str(card_defs[i][0])
		btn.alignment = HORIZONTAL_ALIGNMENT_CENTER
		btn.add_theme_font_size_override("font_size", 16)
		var accent: Color = card_defs[i][1]
		for st_name in ["normal", "hover", "pressed"]:
			var sb := StyleBoxFlat.new()
			if st_name == "normal":
				sb.bg_color = Color(0.07, 0.095, 0.17, 0.95)
				sb.border_color = Color(accent.r, accent.g, accent.b, 0.55)
			else:
				sb.bg_color = Color(accent.r * 0.3 + 0.08, accent.g * 0.3 + 0.1, accent.b * 0.3 + 0.16, 0.98)
				sb.border_color = Color(accent.r, accent.g, accent.b, 1.0)
			sb.set_border_width_all(1 if st_name == "normal" else 2)
			sb.set_corner_radius_all(12)
			sb.content_margin_left = 10.0
			sb.content_margin_right = 10.0
			sb.content_margin_top = 8.0
			sb.content_margin_bottom = 8.0
			btn.add_theme_stylebox_override(st_name, sb)
		btn.add_theme_color_override("font_color", Color(0.95, 0.97, 1.0))
		btn.add_theme_color_override("font_hover_color", Color(1.0, 1.0, 1.0))
		btn.add_theme_color_override("font_pressed_color", Color(1.0, 0.95, 0.7))
		btn.pressed.connect(_choose_upgrade.bind(i))
		prow.add_child(btn)
		picker_buttons.append(btn)

	# 失败结算面板
	result_center = CenterContainer.new()
	result_center.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	result_center.mouse_filter = Control.MOUSE_FILTER_IGNORE
	result_center.visible = false
	root.add_child(result_center)
	var rcard := _make_pill(Color(0.035, 0.045, 0.085, 0.95), Color(1.0, 0.45, 0.4, 0.65), 22, 44.0, 28.0)
	rcard.mouse_filter = Control.MOUSE_FILTER_STOP
	result_center.add_child(rcard)
	var rv := VBoxContainer.new()
	rv.add_theme_constant_override("separation", 12)
	rv.alignment = BoxContainer.ALIGNMENT_CENTER
	rcard.add_child(rv)
	result_title = _make_label("被奶龙淹没了！", 42, Color(1.0, 0.55, 0.45))
	result_title.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	rv.add_child(result_title)
	result_stats = _make_label("", 18, Color(0.88, 0.93, 1.0))
	result_stats.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	rv.add_child(result_stats)
	var btn2 := Button.new()
	btn2.text = "重新开战（R）"
	btn2.focus_mode = Control.FOCUS_NONE
	btn2.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
	btn2.add_theme_font_size_override("font_size", 20)
	btn2.add_theme_color_override("font_color", Color(0.06, 0.07, 0.1))
	btn2.add_theme_color_override("font_hover_color", Color(0.06, 0.07, 0.1))
	btn2.add_theme_color_override("font_pressed_color", Color(0.06, 0.07, 0.1))
	for st_name in ["normal", "hover", "pressed"]:
		var sb2 := StyleBoxFlat.new()
		sb2.bg_color = COL_GOLD.lightened(0.1) if st_name == "normal" else COL_GOLD.lightened(0.3)
		sb2.set_corner_radius_all(12)
		sb2.content_margin_left = 30.0
		sb2.content_margin_right = 30.0
		sb2.content_margin_top = 11.0
		sb2.content_margin_bottom = 11.0
		btn2.add_theme_stylebox_override(st_name, sb2)
	btn2.pressed.connect(_reset_round)
	rv.add_child(btn2)


func _update_score_hud() -> void:
	if kills_label == null:
		return
	kills_label.text = "已消灭奶龙: %d" % kills
	wave_label.text = "波次 Wave %d" % wave
	hp_bar.set_ratio(hp / PLAYER_MAX_HP)
	hp_label.text = "HP %d / %d" % [int(ceil(hp)), int(PLAYER_MAX_HP)]
	laser_label.text = "● 屏蔽词激光  Lv.%d" % laser_lvl
	beam_label.text = "● 奥特光线  Lv.%d" % beam_lvl
	grenade_label.text = "● 静音手雷  Lv.%d" % grenade_lvl
	xp_label.text = "距下次升级  %d / %d" % [kills_to_upgrade, KILLS_PER_UPGRADE]


func _update_cooldown_hud() -> void:
	if beam_cd_label == null:
		return
	if beam_cd <= 0.0:
		beam_cd_label.text = "  空格/左键 释放 · 就绪！"
		beam_cd_label.add_theme_color_override("font_color", Color(1.0, 0.9, 0.45))
	else:
		beam_cd_label.text = "  空格/左键 释放 · 冷却 %.1fs" % beam_cd
		beam_cd_label.add_theme_color_override("font_color", Color(0.72, 0.7, 0.62))
	if grenade_cd <= 0.0:
		grenade_cd_label.text = "  自动投掷 · 就绪！"
		grenade_cd_label.add_theme_color_override("font_color", Color(0.86, 0.72, 1.0))
	else:
		grenade_cd_label.text = "  自动投掷 · 冷却 %.1fs" % grenade_cd
		grenade_cd_label.add_theme_color_override("font_color", Color(0.72, 0.68, 0.8))
