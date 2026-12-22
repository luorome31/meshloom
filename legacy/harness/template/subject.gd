extends RefCounted
# 主体构建器：优先加载 res://assets/subject_model.bin（GLB 模型原始数据，运行时由 GLTFDocument 解析），
# 缺失或离线时使用参考图生成程序化 3D 主体（带贴图与可动部件）。
# 部件命名约定（供 animation.gd 使用）：Visual 下的 LimbL / LimbR / LegL / LegR /
# WheelFL / WheelFR / WheelBL / WheelBR / Tail / Head。


static func build_subject(cfg: Dictionary, texture: Texture2D) -> Node3D:
	var root := Node3D.new()
	root.name = "Subject"
	var visual := Node3D.new()
	visual.name = "Visual"
	root.add_child(visual)
	var role := str(cfg.get("role", "player"))
	var color: Color = Color(0.31, 0.76, 0.97)
	if cfg.get("color") is Color:
		color = cfg["color"]
	var target_h := float(cfg.get("height", 1.6))
	var use_model := bool(cfg.get("use_model", false))
	var model_path := str(cfg.get("model", "res://assets/subject_model.bin"))
	if use_model and model_path != "":
		var inst: Node = _load_glb(model_path)
		if inst != null:
			var mount := Node3D.new()
			mount.name = "ModelMount"
			visual.add_child(mount)
			mount.add_child(inst)
			if _normalize_model(inst, target_h):
				mount.rotation_degrees.y = float(cfg.get("yaw_degrees", 0.0))
				return root
			mount.free()
	if use_model:
		push_error("Missing or unusable GLB subject")
	if role == "vehicle":
		_build_vehicle(visual, color, texture)
	elif role == "item":
		_build_item(visual, color, texture)
	elif role == "enemy":
		_build_creature(visual, color, texture, true, Color(1.0, 0.25, 0.2))
	else:
		_build_creature(visual, color, texture, false, Color(0.1, 0.16, 0.25))
	return root


static func _load_glb(path: String) -> Node:
	# 运行时解析 GLB，避免无头导入阶段依赖渲染器；也支持直接加载已导入的 .glb 场景。
	if path.get_extension().to_lower() == "glb" and ResourceLoader.exists(path):
		var res = load(path)
		if res is PackedScene:
			return (res as PackedScene).instantiate()
	if not FileAccess.file_exists(path):
		return null
	var bytes := FileAccess.get_file_as_bytes(path)
	if bytes.is_empty():
		return null
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	if doc.append_from_buffer(bytes, "res://assets/", state) != OK:
		return null
	return doc.generate_scene(state)


static func build_explorer(color: Color, accent: Color) -> Node3D:
	var root := Node3D.new()
	root.name = "Explorer"
	var visual := Node3D.new()
	visual.name = "Visual"
	root.add_child(visual)
	_build_creature(visual, color, null, false, Color(0.1, 0.16, 0.25), accent)
	return root


static func _make_mat(color: Color, texture: Texture2D = null, emission: float = 0.0) -> StandardMaterial3D:
	var mat := StandardMaterial3D.new()
	mat.albedo_color = color
	if texture != null:
		mat.albedo_texture = texture
	mat.roughness = 0.65
	mat.metallic = 0.05
	if emission > 0.0:
		mat.emission_enabled = true
		mat.emission = color
		mat.emission_energy_multiplier = emission
	return mat


static func _add_mesh(parent: Node3D, mesh: Mesh, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO, scl: Vector3 = Vector3.ONE) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.position = pos
	mi.rotation = rot
	mi.scale = scl
	mi.material_override = mat
	parent.add_child(mi)
	return mi


static func _add_box(parent: Node3D, size: Vector3, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO) -> MeshInstance3D:
	var m := BoxMesh.new()
	m.size = size
	return _add_mesh(parent, m, pos, mat, rot)


static func _add_sphere(parent: Node3D, radius: float, pos: Vector3, mat: Material, scl: Vector3 = Vector3.ONE) -> MeshInstance3D:
	var m := SphereMesh.new()
	m.radius = radius
	m.height = radius * 2.0
	m.radial_segments = 20
	m.rings = 10
	return _add_mesh(parent, m, pos, mat, Vector3.ZERO, scl)


static func _add_capsule(parent: Node3D, radius: float, height: float, pos: Vector3, mat: Material) -> MeshInstance3D:
	var m := CapsuleMesh.new()
	m.radius = radius
	m.height = height
	m.radial_segments = 16
	m.rings = 6
	return _add_mesh(parent, m, pos, mat)


static func _add_cylinder(parent: Node3D, top_r: float, bottom_r: float, height: float, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO) -> MeshInstance3D:
	var m := CylinderMesh.new()
	m.top_radius = top_r
	m.bottom_radius = bottom_r
	m.height = height
	m.radial_segments = 16
	m.rings = 2
	return _add_mesh(parent, m, pos, mat, rot)


static func _add_torus(parent: Node3D, inner_r: float, outer_r: float, pos: Vector3, mat: Material, rot: Vector3 = Vector3.ZERO) -> MeshInstance3D:
	var m := TorusMesh.new()
	m.inner_radius = inner_r
	m.outer_radius = outer_r
	m.rings = 24
	m.ring_segments = 12
	return _add_mesh(parent, m, pos, mat, rot)


static func _build_creature(visual: Node3D, color: Color, texture: Texture2D, is_enemy: bool, eye_color: Color, accent_override = null) -> void:
	var body_color := Color.WHITE if texture != null else color
	var body_mat := _make_mat(body_color, texture)
	var accent: Color = accent_override if accent_override is Color else color.lightened(0.25)
	var head_mat := _make_mat(accent.lightened(0.2))
	var limb_mat := _make_mat(color.darkened(0.18))
	var eye_mat := _make_mat(eye_color, null, 1.6 if is_enemy else 0.4)
	var body_y := 0.82
	var head_y := 1.42
	if is_enemy:
		body_y = 0.72
		head_y = 1.26
		# 身体与头部
	_add_capsule(visual, 0.34, 0.96, Vector3(0.0, body_y, 0.0), body_mat)
	_add_sphere(visual, 0.28, Vector3(0.0, head_y, 0.02), head_mat)
	# 眼睛（朝向 +Z）
	_add_sphere(visual, 0.055, Vector3(-0.1, head_y + 0.05, 0.25), eye_mat)
	_add_sphere(visual, 0.055, Vector3(0.1, head_y + 0.05, 0.25), eye_mat)
	# 胸前徽记
	_add_sphere(visual, 0.1, Vector3(0.0, body_y + 0.08, 0.3), _make_mat(accent, null, 0.9))
	# 手臂
	var arm_l := Node3D.new()
	arm_l.name = "LimbL"
	arm_l.position = Vector3(-0.43, body_y + 0.22, 0.0)
	visual.add_child(arm_l)
	_add_box(arm_l, Vector3(0.14, 0.54, 0.14), Vector3(0.0, -0.26, 0.0), limb_mat)
	var arm_r := Node3D.new()
	arm_r.name = "LimbR"
	arm_r.position = Vector3(0.43, body_y + 0.22, 0.0)
	visual.add_child(arm_r)
	_add_box(arm_r, Vector3(0.14, 0.54, 0.14), Vector3(0.0, -0.26, 0.0), limb_mat)
	# 腿
	var leg_l := Node3D.new()
	leg_l.name = "LegL"
	leg_l.position = Vector3(-0.17, 0.46, 0.0)
	visual.add_child(leg_l)
	_add_box(leg_l, Vector3(0.18, 0.46, 0.22), Vector3(0.0, -0.23, 0.02), limb_mat)
	var leg_r := Node3D.new()
	leg_r.name = "LegR"
	leg_r.position = Vector3(0.17, 0.46, 0.0)
	visual.add_child(leg_r)
	_add_box(leg_r, Vector3(0.18, 0.46, 0.22), Vector3(0.0, -0.23, 0.02), limb_mat)
	if is_enemy:
		var spike_mat := _make_mat(color.darkened(0.35), null, 0.35)
		_add_cylinder(visual, 0.0, 0.09, 0.28, Vector3(-0.16, head_y + 0.3, -0.02), spike_mat)
		_add_cylinder(visual, 0.0, 0.1, 0.34, Vector3(0.0, head_y + 0.36, -0.05), spike_mat)
		_add_cylinder(visual, 0.0, 0.09, 0.28, Vector3(0.16, head_y + 0.3, -0.02), spike_mat)
		var tail := Node3D.new()
		tail.name = "Tail"
		tail.position = Vector3(0.0, body_y - 0.05, -0.3)
		visual.add_child(tail)
		_add_cylinder(tail, 0.02, 0.09, 0.55, Vector3(0.0, 0.12, -0.26), _make_mat(color.darkened(0.1)), Vector3(-1.1, 0.0, 0.0))


static func _build_vehicle(visual: Node3D, color: Color, texture: Texture2D) -> void:
	var body_color := Color.WHITE if texture != null else color
	var body_mat := _make_mat(body_color, texture)
	var trim_mat := _make_mat(color.darkened(0.3))
	var cabin_mat := _make_mat(color.lightened(0.2) if texture == null else color.lightened(0.55))
	var glass_mat := _make_mat(Color(0.1, 0.2, 0.32), null, 0.35)
	var light_mat := _make_mat(Color(1.0, 0.95, 0.75), null, 2.2)
	var tail_mat := _make_mat(Color(1.0, 0.25, 0.2), null, 1.6)
	var tire_mat := _make_mat(Color(0.08, 0.09, 0.11))
	var hub_mat := _make_mat(color.lightened(0.3), null, 0.5)
	# 车身（车头朝 +Z）
	_add_box(visual, Vector3(1.0, 0.4, 1.8), Vector3(0.0, 0.56, 0.0), body_mat)
	_add_box(visual, Vector3(0.8, 0.34, 0.82), Vector3(0.0, 0.92, -0.12), cabin_mat)
	_add_box(visual, Vector3(0.82, 0.2, 0.06), Vector3(0.0, 0.94, 0.3), glass_mat, Vector3(-0.35, 0.0, 0.0))
	_add_box(visual, Vector3(1.06, 0.14, 0.2), Vector3(0.0, 0.36, 0.94), trim_mat)
	_add_box(visual, Vector3(1.06, 0.14, 0.2), Vector3(0.0, 0.36, -0.94), trim_mat)
	_add_sphere(visual, 0.08, Vector3(-0.32, 0.58, 0.9), light_mat)
	_add_sphere(visual, 0.08, Vector3(0.32, 0.58, 0.9), light_mat)
	_add_box(visual, Vector3(0.18, 0.08, 0.04), Vector3(-0.32, 0.58, -0.91), tail_mat)
	_add_box(visual, Vector3(0.18, 0.08, 0.04), Vector3(0.32, 0.58, -0.91), tail_mat)
	# 车轮
	var wheel_positions := {
		"WheelFL": Vector3(-0.56, 0.32, 0.56),
		"WheelFR": Vector3(0.56, 0.32, 0.56),
		"WheelBL": Vector3(-0.56, 0.32, -0.56),
		"WheelBR": Vector3(0.56, 0.32, -0.56),
	}
	for wn in wheel_positions.keys():
		var pivot := Node3D.new()
		pivot.name = wn
		pivot.position = wheel_positions[wn]
		visual.add_child(pivot)
		_add_cylinder(pivot, 0.32, 0.32, 0.22, Vector3.ZERO, tire_mat, Vector3(0.0, 0.0, PI * 0.5))
		_add_cylinder(pivot, 0.14, 0.14, 0.25, Vector3.ZERO, hub_mat, Vector3(0.0, 0.0, PI * 0.5))


static func _build_item(visual: Node3D, color: Color, texture: Texture2D) -> void:
	var body_color := Color.WHITE if texture != null else color
	var body_mat := _make_mat(body_color, texture)
	var accent := color.lightened(0.25)
	_add_sphere(visual, 0.42, Vector3(0.0, 0.88, 0.0), body_mat, Vector3(1.0, 0.95, 1.0))
	_add_torus(visual, 0.56, 0.68, Vector3(0.0, 0.88, 0.0), _make_mat(accent, null, 1.4))
	_add_torus(visual, 0.72, 0.78, Vector3(0.0, 0.88, 0.0), _make_mat(accent, null, 1.0), Vector3(PI * 0.5, 0.0, 0.0))
	_add_sphere(visual, 0.1, Vector3(0.0, 1.38, 0.0), _make_mat(Color(1.0, 0.95, 0.7), null, 1.8))


static func _normalize_model(inst: Node, target_h: float) -> bool:
	var info := _collect_aabb(inst, Transform3D.IDENTITY)
	if not bool(info[0]):
		return false
	var aabb: AABB = info[1]
	if aabb.size.y < 0.0001 or aabb.size.x + aabb.size.z < 0.0001:
		return false
	var node3d := inst as Node3D
	if node3d == null:
		return false
	var s: float = target_h / aabb.size.y
	node3d.scale = Vector3.ONE * s
	node3d.position = Vector3(-aabb.get_center().x * s, -aabb.position.y * s, -aabb.get_center().z * s)
	return true


static func _collect_aabb(node: Node, parent_xf: Transform3D) -> Array:
	var xf := parent_xf
	if node is Node3D:
		xf = parent_xf * (node as Node3D).transform
	var has := false
	var result := AABB()
	if node is VisualInstance3D:
		var local_aabb: AABB = (node as VisualInstance3D).get_aabb()
		result = _transform_aabb(xf, local_aabb)
		has = true
	for child in node.get_children():
		var r := _collect_aabb(child, xf)
		if bool(r[0]):
			if has:
				result = result.merge(r[1])
			else:
				result = r[1]
				has = true
	return [has, result]


static func _transform_aabb(xf: Transform3D, aabb: AABB) -> AABB:
	var min_v := Vector3(INF, INF, INF)
	var max_v := Vector3(-INF, -INF, -INF)
	for i in range(8):
		var corner := aabb.position + Vector3(
			aabb.size.x if (i & 1) != 0 else 0.0,
			aabb.size.y if (i & 2) != 0 else 0.0,
			aabb.size.z if (i & 4) != 0 else 0.0)
		var p := xf * corner
		min_v = Vector3(min(min_v.x, p.x), min(min_v.y, p.y), min(min_v.z, p.z))
		max_v = Vector3(max(max_v.x, p.x), max(max_v.y, p.y), max(max_v.z, p.z))
	return AABB(min_v, max_v - min_v)
