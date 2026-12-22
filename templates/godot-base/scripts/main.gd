extends Node3D
## 基础展示场景（templates/godot-base 默认主场景）
## 用途：验证 工程导入 / 首帧启动 / AssetKit 环境与材质 / 中文字体 HUD / 程序化音效 全部就绪。
## Agent 可直接改造本脚本，或替换 scenes/main.tscn 为新的主场景（保持 project.godot 的 main_scene 与 autoload 不变）。

const UI_FONT_PATH := "res://assets/fonts/cjk.ttf"

var _gem_group: Node3D = null
var _ring_a: Node3D = null
var _ring_b: Node3D = null
var _gem_base_y: float = 1.15
var _time: float = 0.0
var _pop_tween: Tween = null
var _sfx: Dictionary = {}
var _sfx_player: AudioStreamPlayer = null
var _status_label: Label = null


func _ready() -> void:
	var title := str(ProjectSettings.get_setting("application/config/name", "3D Game"))
	AssetKit.setup_stylized_environment(self, "sunny")
	_build_ground()
	_build_hero()
	_build_scenery()
	_build_camera()
	_build_audio()
	_build_hud(title)
	HarnessBridge.set_game_title(title)
	if not HarnessBridge.ready_emitted.is_connected(_on_bridge_ready):
		HarnessBridge.ready_emitted.connect(_on_bridge_ready)


func _process(delta: float) -> void:
	_time += delta
	if _gem_group != null:
		_gem_group.position.y = _gem_base_y + sin(_time * 1.7) * 0.12
		_gem_group.rotation.y += delta * 0.8
	if _ring_a != null:
		_ring_a.rotation.y += delta * 0.9
	if _ring_b != null:
		_ring_b.rotation.y -= delta * 0.55


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey:
		var ke := event as InputEventKey
		if ke.pressed and not ke.echo:
			if ke.keycode == KEY_SPACE:
				_interact()
			elif ke.keycode == KEY_R:
				_reset_showcase()


func _on_bridge_ready(_id: String) -> void:
	HarnessBridge.report_state({"state": "showcase", "scene": "main"})


func _interact() -> void:
	_play_sfx("pickup")
	if _gem_group == null:
		return
	if _pop_tween != null and _pop_tween.is_valid():
		_pop_tween.kill()
	_gem_group.scale = Vector3.ONE
	_pop_tween = create_tween()
	_pop_tween.tween_property(_gem_group, "scale", Vector3(1.18, 1.18, 1.18), 0.12).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)
	_pop_tween.tween_property(_gem_group, "scale", Vector3.ONE, 0.22).set_trans(Tween.TRANS_SINE).set_ease(Tween.EASE_IN_OUT)
	if _status_label != null:
		_status_label.text = "● 核心共鸣"


func _reset_showcase() -> void:
	_time = 0.0
	if _pop_tween != null and _pop_tween.is_valid():
		_pop_tween.kill()
	if _gem_group != null:
		_gem_group.scale = Vector3.ONE
		_gem_group.rotation.y = 0.0
	if _status_label != null:
		_status_label.text = "● 运行中"
	_play_sfx("click")


# ============================================================
# 材质与网格工具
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


func _add_cylinder(parent: Node3D, top_r: float, bottom_r: float, height: float, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO, segments: int = 20) -> MeshInstance3D:
	var m := CylinderMesh.new()
	m.top_radius = top_r
	m.bottom_radius = bottom_r
	m.height = height
	m.radial_segments = segments
	m.rings = 1
	return _add_mesh(parent, m, pos, mat, rot)


func _add_torus(parent: Node3D, inner_r: float, outer_r: float, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO, rings: int = 40) -> MeshInstance3D:
	var m := TorusMesh.new()
	m.inner_radius = inner_r
	m.outer_radius = outer_r
	m.rings = rings
	m.ring_segments = 12
	return _add_mesh(parent, m, pos, mat, rot)


func _add_sphere(parent: Node3D, radius: float, pos: Vector3, mat: Material, scl: Vector3 = Vector3.ONE) -> MeshInstance3D:
	var m := SphereMesh.new()
	m.radius = radius
	m.height = radius * 2.0
	m.radial_segments = 14
	m.rings = 7
	return _add_mesh(parent, m, pos, mat, Vector3.ZERO, scl)


# ============================================================
# 场景搭建
# ============================================================

func _build_ground() -> void:
	# 外围大地面：避免镜头看到世界边缘之外的空洞
	var outer := MeshInstance3D.new()
	var plane := PlaneMesh.new()
	plane.size = Vector2(160.0, 160.0)
	outer.mesh = plane
	outer.material_override = _make_mat(Color(0.12, 0.34, 0.2), 0.96, 0.0, 0.0, 0.15)
	outer.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(outer)
	# 圆形广场 + 石质基座 + 发光环
	var plaza_mat := _make_mat(Color(0.4, 0.37, 0.33), 0.95, 0.0, 0.0, 0.15)
	var pedestal_mat := _make_mat(Color(0.25, 0.3, 0.42), 0.58, 0.2, 0.0, 0.45)
	var trim_mat := _make_mat(Color(0.25, 0.85, 0.95), 0.35, 0.2, 0.8, 0.5)
	_add_cylinder(self, 3.95, 4.05, 0.16, Vector3(0.0, 0.08, 0.0), plaza_mat, Vector3.ZERO, 48)
	_add_cylinder(self, 1.12, 1.34, 0.32, Vector3(0.0, 0.32, 0.0), pedestal_mat, Vector3.ZERO, 32)
	_add_torus(self, 0.98, 1.1, Vector3(0.0, 0.49, 0.0), trim_mat, Vector3.ZERO, 48)


func _build_hero() -> void:
	# 悬浮水晶核心：双锥水晶 + 侧晶 + 两条倾斜轨道环 + 点光源
	_gem_group = Node3D.new()
	_gem_group.name = "GemGroup"
	_gem_group.position = Vector3(0.0, _gem_base_y, 0.0)
	add_child(_gem_group)
	var gem_mat := _make_mat(Color(0.08, 0.55, 0.72), 0.16, 0.2, 0.45, 0.6)
	var side_mat := _make_mat(Color(0.3, 0.82, 0.92), 0.2, 0.15, 0.3, 0.5)
	var gold_mat := _make_mat(Color(0.95, 0.66, 0.2), 0.28, 0.65, 0.12, 0.7)
	var pearl_mat := _make_mat(Color(0.82, 0.9, 0.97), 0.3, 0.2, 0.15, 0.5)
	# 主水晶（总高 1.3）
	_add_cylinder(_gem_group, 0.0, 0.5, 0.75, Vector3(0.0, 0.305, 0.0), gem_mat, Vector3.ZERO, 6)
	_add_cylinder(_gem_group, 0.5, 0.0, 0.55, Vector3(0.0, -0.345, 0.0), gem_mat, Vector3.ZERO, 6)
	# 两侧小水晶
	_add_cylinder(_gem_group, 0.0, 0.24, 0.44, Vector3(-0.62, -0.12, 0.06), side_mat, Vector3(0.0, 0.0, 0.42), 6)
	_add_cylinder(_gem_group, 0.24, 0.0, 0.3, Vector3(-0.71, -0.45, 0.06), side_mat, Vector3(0.0, 0.0, 0.42), 6)
	_add_cylinder(_gem_group, 0.0, 0.24, 0.44, Vector3(0.62, -0.12, 0.06), side_mat, Vector3(0.0, 0.0, -0.42), 6)
	_add_cylinder(_gem_group, 0.24, 0.0, 0.3, Vector3(0.71, -0.45, 0.06), side_mat, Vector3(0.0, 0.0, -0.42), 6)
	# 轨道环 A（金）
	_ring_a = Node3D.new()
	_ring_a.name = "OrbitRingA"
	_gem_group.add_child(_ring_a)
	_add_torus(_ring_a, 0.98, 1.06, Vector3.ZERO, gold_mat, Vector3(deg_to_rad(72.0), 0.0, deg_to_rad(18.0)), 48)
	# 轨道环 B（珠白，更大、反向倾斜）
	_ring_b = Node3D.new()
	_ring_b.name = "OrbitRingB"
	_gem_group.add_child(_ring_b)
	_add_torus(_ring_b, 1.26, 1.31, Vector3.ZERO, pearl_mat, Vector3(deg_to_rad(-58.0), 0.0, deg_to_rad(-32.0)), 48)
	# 水晶内部点光：照亮基座与广场
	var glow := OmniLight3D.new()
	glow.name = "GemGlow"
	glow.light_color = Color(0.4, 0.86, 1.0)
	glow.light_energy = 0.65
	glow.omni_range = 4.6
	glow.omni_attenuation = 1.3
	glow.position = Vector3(0.0, 0.05, 0.0)
	_gem_group.add_child(glow)


func _build_scenery() -> void:
	var trunk_mat := _make_mat(Color(0.3, 0.2, 0.12), 0.92, 0.0, 0.0, 0.15)
	var leaf_dark := _make_mat(Color(0.09, 0.32, 0.18), 0.88, 0.0, 0.0, 0.15)
	var leaf_light := _make_mat(Color(0.14, 0.42, 0.23), 0.86, 0.0, 0.0, 0.15)
	var rock_mat := _make_mat(Color(0.4, 0.44, 0.5), 0.9, 0.02, 0.0, 0.2)
	var trees := [
		[-7.6, -6.4, 1.05], [7.9, -7.0, 1.2], [-9.6, 1.2, 0.9], [9.4, 0.4, 1.0],
		[-4.6, -9.8, 1.25], [5.4, -10.4, 1.1], [0.6, -11.8, 1.35], [-10.6, -4.2, 1.15],
	]
	for i in range(trees.size()):
		var t: Array = trees[i]
		var tree := Node3D.new()
		tree.position = Vector3(float(t[0]), 0.0, float(t[1]))
		tree.scale = Vector3.ONE * float(t[2])
		tree.rotation.y = float(i) * 1.3
		add_child(tree)
		var leaf := leaf_dark if i % 2 == 0 else leaf_light
		_add_cylinder(tree, 0.15, 0.22, 1.0, Vector3(0.0, 0.5, 0.0), trunk_mat, Vector3.ZERO, 10)
		_add_cylinder(tree, 0.0, 0.95, 1.9, Vector3(0.0, 1.85, 0.0), leaf, Vector3.ZERO, 12)
		_add_cylinder(tree, 0.0, 0.68, 1.35, Vector3(0.0, 2.85, 0.0), leaf, Vector3.ZERO, 12)
	var rocks := [
		[5.9, 2.5, 1.1], [-6.1, 3.3, 0.9], [-4.4, -5.9, 0.8], [4.9, -6.2, 1.25], [1.6, -7.4, 0.7],
	]
	for r in rocks:
		var rock := _add_sphere(self, 0.55, Vector3(float(r[0]), 0.26 * float(r[2]), float(r[1])), rock_mat, Vector3(1.35, 0.78, 1.1) * float(r[2]))
		rock.rotation.y = float(r[0]) * 0.7


func _build_camera() -> void:
	var cam := Camera3D.new()
	cam.name = "Camera"
	cam.fov = 40.0
	cam.near = 0.1
	cam.far = 160.0
	cam.position = Vector3(4.9, 3.5, 6.6)
	add_child(cam)
	cam.look_at(Vector3(0.0, 1.5, 0.0), Vector3.UP)
	cam.current = true


func _build_audio() -> void:
	_sfx_player = AudioStreamPlayer.new()
	_sfx_player.name = "SfxPlayer"
	_sfx_player.volume_db = -4.0
	add_child(_sfx_player)
	_sfx["click"] = AssetKit.make_procedural_sfx("click")
	_sfx["pickup"] = AssetKit.make_procedural_sfx("pickup")


func _play_sfx(kind: String) -> void:
	if _sfx_player == null or not _sfx.has(kind):
		return
	_sfx_player.stream = _sfx[kind] as AudioStream
	_sfx_player.pitch_scale = randf_range(0.97, 1.04)
	_sfx_player.play()


# ============================================================
# HUD（深色半透明胶囊 + 中文字体）
# ============================================================

func _load_ui_font() -> Font:
	if ResourceLoader.exists(UI_FONT_PATH):
		var res: Resource = load(UI_FONT_PATH)
		if res is Font:
			return res as Font
	return null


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


func _make_label(text: String, size_px: int, color: Color) -> Label:
	var lbl := Label.new()
	lbl.text = text
	lbl.add_theme_font_size_override("font_size", size_px)
	lbl.add_theme_color_override("font_color", color)
	lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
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
	var font := _load_ui_font()
	if font != null:
		var th := Theme.new()
		th.default_font = font
		root.theme = th

	# 左上：标题胶囊
	var card := _make_pill(Color(0.05, 0.07, 0.11, 0.78), Color(0.36, 0.84, 1.0, 0.5))
	card.position = Vector2(24.0, 22.0)
	root.add_child(card)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 3)
	v.mouse_filter = Control.MOUSE_FILTER_IGNORE
	card.add_child(v)
	v.add_child(_make_label(title, 26, Color(0.95, 0.98, 1.0)))
	v.add_child(_make_label("Godot 4.4.1 · Compatibility · WebGL2 基础场景", 15, Color(0.68, 0.82, 0.95)))
	_status_label = _make_label("● 运行中", 14, Color(0.5, 0.95, 0.68))
	v.add_child(_status_label)

	# 左下：操作提示胶囊
	var hint := _make_pill(Color(0.05, 0.07, 0.11, 0.72), Color(1.0, 1.0, 1.0, 0.14))
	hint.set_anchors_preset(Control.PRESET_BOTTOM_LEFT)
	hint.offset_left = 24.0
	hint.offset_right = 624.0
	hint.offset_top = -72.0
	hint.offset_bottom = -22.0
	hint.grow_vertical = Control.GROW_DIRECTION_BEGIN
	root.add_child(hint)
	var hv := VBoxContainer.new()
	hv.add_theme_constant_override("separation", 2)
	hv.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hint.add_child(hv)
	hv.add_child(_make_label("空格 互动共鸣 · R 重置展示", 16, Color(0.94, 0.97, 1.0)))
	hv.add_child(_make_label("这是基础展示场景：替换 scripts/main.gd 与 scenes/main.tscn 即可开始创作。", 14, Color(0.7, 0.8, 0.9)))
