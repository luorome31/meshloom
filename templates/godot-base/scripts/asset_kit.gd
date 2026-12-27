class_name AssetKit
extends RefCounted
## AssetKit — Agent 可直接复用的 3D 资产 / 音效 / 环境工具箱（Godot 4.4.1 Compatibility / WebGL2 安全）。
##
## 典型用法：
##   var hero := AssetKit.load_glb("res://assets/models/knight.glb", 1.7, 0.0)
##   AssetKit.add_box_collider(prop_node, 0.85)
##   AssetKit.animate_character(hero, move_ratio, is_on_floor(), t, velocity.y, turn_rate)
##   AssetKit.add_blob_shadow(player_body, 0.65)
##   var ap := AssetKit.find_animation_player(hero)
##   AssetKit.play_best_anim(ap, ["idle"])
##   AssetKit.setup_stylized_environment(self, "sunny")
##   var sfx := AssetKit.make_procedural_sfx("pickup")
##
## 约定：所有函数均为 static，无需实例化。

const SFX_RATE := 22050


# ============================================================
# 1. GLB 加载：居中、落地、缩放、朝向、阴影
# ============================================================

## 加载 .glb 模型并返回一个可直接 add_child 的枢轴 Node3D：
## - 同时兼容编辑器/原生（已导入 PackedScene）与 Web 导出 / 未导入原始 GLB（GLTFDocument 回退解析）
## - 按所有 MeshInstance3D 合并包围盒统一缩放，使模型高度 == target_height（<= 0 表示保持原始大小）
## - 水平居中（x/z 中心在 0），最低点精确落在 y = 0（不会悬空或陷地）
## - pivot.rotation_degrees.y = yaw_deg（KayKit 角色正面朝 +Z，默认 0 即可）
## - 所有网格开启投射阴影
## 失败时 push_error 并返回 null，调用方需准备程序化占位体。
static func load_glb(res_path: String, target_height: float = 1.6, yaw_deg: float = 0.0) -> Node3D:
	var inst: Node = _instantiate_glb(res_path)
	if inst == null:
		push_error("AssetKit.load_glb: 无法加载模型 '%s'（请确认已通过 import_asset 导入且路径正确）" % res_path)
		return null
	var pivot := Node3D.new()
	pivot.name = "GLBAsset"
	var holder := Node3D.new()
	holder.name = "Fit"
	pivot.add_child(holder)
	holder.add_child(inst)
	var info := _collect_aabb(inst, Transform3D.IDENTITY)
	if bool(info[0]):
		var aabb: AABB = info[1]
		var s := 1.0
		if target_height > 0.0:
			if aabb.size.y > 0.001:
				s = target_height / aabb.size.y
			else:
				var alt := maxf(aabb.size.x, aabb.size.z)
				if alt > 0.001:
					s = target_height / alt
		holder.scale = Vector3.ONE * s
		holder.position = Vector3(-aabb.get_center().x * s, -aabb.position.y * s, -aabb.get_center().z * s)
	pivot.rotation_degrees.y = yaw_deg
	_enable_shadows(pivot)
	return pivot


static func _instantiate_glb(res_path: String) -> Node:
	var path := res_path.strip_edges()
	if path == "":
		return null
	if not path.begins_with("res://") and not path.begins_with("user://"):
		path = "res://" + path
	var ext := path.get_extension().to_lower()
	# 1) 优先加载 Godot 已导入的 PackedScene（编辑器 / 原生 / Web 导出包内最快最稳）
	if ext == "glb" or ext == "gltf" or ext == "scn":
		if ResourceLoader.exists(path):
			var res: Resource = ResourceLoader.load(path)
			if res is PackedScene:
				var inst: Node = (res as PackedScene).instantiate()
				if inst != null:
					return inst
	# 2) 回退：直接读取原始 GLB/GLTF 字节，用 GLTFDocument 运行时解析（未导入 / 原始数据路径均可用）
	if FileAccess.file_exists(path):
		var bytes := FileAccess.get_file_as_bytes(path)
		if not bytes.is_empty():
			var doc := GLTFDocument.new()
			var state := GLTFState.new()
			var base_dir := path.get_base_dir()
			if not base_dir.ends_with("/"):
				base_dir += "/"
			if doc.append_from_buffer(bytes, base_dir, state) == OK:
				var scene: Node = doc.generate_scene(state)
				if scene != null:
					return scene
	return null


static func _enable_shadows(node: Node) -> void:
	if node is GeometryInstance3D:
		(node as GeometryInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
	for child in node.get_children():
		_enable_shadows(child)


## 返回 [has_mesh: bool, aabb: AABB]，aabb 为 node 子树在 parent_xf 空间下的合并包围盒。
static func _collect_aabb(node: Node, parent_xf: Transform3D) -> Array:
	var xf := parent_xf
	if node is Node3D:
		xf = parent_xf * (node as Node3D).transform
	var has := false
	var result := AABB()
	if node is VisualInstance3D:
		var local_aabb: AABB = (node as VisualInstance3D).get_aabb()
		if local_aabb.size.length_squared() > 0.0:
			result = _transform_aabb(xf, local_aabb)
			has = true
	for child in node.get_children():
		var r := _collect_aabb(child, xf)
		if bool(r[0]):
			if has:
				result = result.merge(r[1] as AABB)
			else:
				result = r[1] as AABB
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
		min_v = Vector3(minf(min_v.x, p.x), minf(min_v.y, p.y), minf(min_v.z, p.z))
		max_v = Vector3(maxf(max_v.x, p.x), maxf(max_v.y, p.y), maxf(max_v.z, p.z))
	return AABB(min_v, max_v - min_v)


# ============================================================
# 1b. 自动物理碰撞、3C 程序化步态与脚底落点阴影
# ============================================================

## 为任意 load_glb 加载的建筑/树木/巨石/道具节点自动挂载精准贴合的 StaticBody3D 盒形碰撞体：
## - 自动合并节点下所有 MeshInstance3D / VisualInstance3D 的局部 AABB
## - 默认 shrink=0.85 略微内缩防止空气墙过宽，同时避免人物穿模
## - 注意：需要玩家穿行的拱门/城门本体不要直接套整块盒碰撞，可单独为左右门柱加碰撞体
static func add_box_collider(node: Node3D, shrink: float = 0.85) -> StaticBody3D:
	if node == null:
		return null
	var has := false
	var merged := AABB()
	for child in node.get_children():
		var info := _collect_aabb(child, Transform3D.IDENTITY)
		if bool(info[0]):
			if has:
				merged = merged.merge(info[1] as AABB)
			else:
				merged = info[1] as AABB
				has = true
	if not has or merged.size.length_squared() < 0.0001:
		return null
	var s := clampf(shrink, 0.25, 1.0)
	var box_size := Vector3(
		maxf(merged.size.x * s, 0.15),
		maxf(merged.size.y * s, 0.15),
		maxf(merged.size.z * s, 0.15)
	)
	var body := StaticBody3D.new()
	body.name = "AutoCollider"
	var shape := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = box_size
	shape.shape = box
	shape.position = merged.get_center()
	body.add_child(shape)
	node.add_child(body)
	return body


## 为角色视觉节点（特别是无内置骨骼动画的 nailong.glb）每帧施加鲜活的程序化 3C 步态与弹性：
## - 待机：柔和呼吸缩放（垂直/水平反向微动）
## - 奔跑：|sin| 脚步轻弹起伏 + 左右 waddle 摇摆 + 微微前倾 pitch + 转弯侧倾 banking
## - 跳跃与落地：滞空纵向拉伸 + 落地瞬间弹性挤压（squash & stretch）自动回弹
## - 安全保留 load_glb 设定的基础 yaw 与 scale，不会漂移或覆盖朝向
static func animate_character(
	visual: Node3D,
	move_ratio: float,
	on_floor: bool,
	time_sec: float,
	vy: float = 0.0,
	turn_rate: float = 0.0
) -> void:
	if visual == null:
		return
	if not visual.has_meta("_ak_base_scale"):
		visual.set_meta("_ak_base_scale", visual.scale)
		visual.set_meta("_ak_base_yaw", visual.rotation.y)
		visual.set_meta("_ak_base_y", visual.position.y)
		visual.set_meta("_ak_was_floor", on_floor)
		visual.set_meta("_ak_land_sq", 0.0)
		visual.set_meta("_ak_last_t", time_sec)

	var base_scale: Vector3 = visual.get_meta("_ak_base_scale")
	var base_yaw: float = float(visual.get_meta("_ak_base_yaw"))
	var base_y: float = float(visual.get_meta("_ak_base_y"))
	var was_floor: bool = bool(visual.get_meta("_ak_was_floor"))
	var land_sq: float = float(visual.get_meta("_ak_land_sq"))
	var last_t: float = float(visual.get_meta("_ak_last_t"))
	var dt := clampf(time_sec - last_t, 0.001, 0.08)

	if not was_floor and on_floor:
		land_sq = 0.28
	land_sq = move_toward(land_sq, 0.0, dt * 1.9)
	visual.set_meta("_ak_was_floor", on_floor)
	visual.set_meta("_ak_land_sq", land_sq)
	visual.set_meta("_ak_last_t", time_sec)

	var spd := clampf(move_ratio, 0.0, 1.4)
	var breath := sin(time_sec * 3.0) * 0.03 * (1.0 - minf(spd, 1.0))
	var stride_phase := time_sec * 10.0
	var hop := absf(sin(stride_phase)) * 0.14 * minf(spd, 1.2) if on_floor else 0.0
	var waddle := sin(stride_phase) * 0.11 * minf(spd, 1.2) if on_floor else 0.0
	var run_pitch := 0.10 * minf(spd, 1.2) if on_floor else clampf(-vy * 0.025, -0.22, 0.22)
	var bank := clampf(-turn_rate * 0.08, -0.22, 0.22)

	var sy := 1.0 + breath
	if not on_floor:
		sy += clampf(absf(vy) * 0.03, 0.0, 0.20)
	elif land_sq > 0.001:
		sy -= land_sq * 0.72
	elif spd > 0.15:
		sy += (absf(sin(stride_phase)) - 0.5) * 0.08 * minf(spd, 1.0)
	sy = clampf(sy, 0.72, 1.26)
	var sxz := 1.0 / sqrt(sy)

	var target_scale := Vector3(base_scale.x * sxz, base_scale.y * sy, base_scale.z * sxz)
	var blend := clampf(dt * 16.0, 0.12, 1.0)
	visual.scale = visual.scale.lerp(target_scale, blend)
	visual.position.y = lerpf(visual.position.y, base_y + hop, blend)
	visual.rotation.x = lerpf(visual.rotation.x, run_pitch, blend)
	visual.rotation.y = base_yaw
	visual.rotation.z = lerpf(visual.rotation.z, waddle + bank, blend)


## 在角色脚底添加柔和深色圆形落点投影（Blob Shadow），让 3D 跳跃高度与落点一目了然。
static func add_blob_shadow(parent: Node3D, radius: float = 0.65) -> MeshInstance3D:
	if parent == null:
		return null
	var mi := MeshInstance3D.new()
	mi.name = "BlobShadow"
	var cyl := CylinderMesh.new()
	cyl.top_radius = maxf(radius, 0.15)
	cyl.bottom_radius = maxf(radius, 0.15)
	cyl.height = 0.015
	cyl.radial_segments = 24
	mi.mesh = cyl
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.albedo_color = Color(0.05, 0.06, 0.10, 0.34)
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.position = Vector3(0.0, 0.025, 0.0)
	parent.add_child(mi)
	return mi


# ============================================================
# 2. 动画：查找 AnimationPlayer 并按关键词播放最合适的动画
# ============================================================

## 递归查找模型内部的 AnimationPlayer（KayKit / Quaternius 骨骼动画通常位于 GLB 内部）。
static func find_animation_player(root: Node) -> AnimationPlayer:
	if root == null:
		return null
	if root is AnimationPlayer:
		return root as AnimationPlayer
	for child in root.get_children():
		var found := find_animation_player(child)
		if found != null:
			return found
	return null


## 按 keywords 的先后优先级（不区分大小写）选择并播放最合适的动画，返回实际播放的动画名（没找到返回 ""）。
## 例：play_best_anim(ap, ["run", "walk"], true) 会优先选 "Running_A"/"Run"，其次 "Walking"。
## 匹配评分：完全相等 > 前缀（"Idle" / "Running_A"）> 词首（"AnimalArmature|Gallop"）> 子串；
## 并自动避开 "1H_Melee_Attack_Jump_Chop" 这类战斗变体，保证 ["idle"] 命中 "Idle"、["jump"] 命中 "Jump_Full_Long"。
## 特殊：keywords 传 [""] 可匹配第一个非 RESET 动画。loop=false 时自动设为单次播放（适合 jump/attack）。
static func play_best_anim(ap: AnimationPlayer, keywords: Array, loop: bool = true) -> String:
	if ap == null:
		return ""
	var names: PackedStringArray = ap.get_animation_list()
	var chosen := ""
	for kw_v in keywords:
		var kw := str(kw_v).strip_edges().to_lower()
		var best_score := -1
		for raw_name in names:
			var anim_name := str(raw_name)
			var lower := anim_name.to_lower()
			if lower == "reset":
				continue
			var sc := _score_anim(lower, kw)
			if sc > best_score:
				best_score = sc
				chosen = anim_name
		if best_score >= 0:
			break
		chosen = ""
	if chosen == "":
		return ""
	var anim: Animation = ap.get_animation(chosen)
	if anim != null:
		anim.loop_mode = Animation.LOOP_LINEAR if loop else Animation.LOOP_NONE
	if ap.current_animation != chosen or not ap.is_playing():
		ap.play(chosen, 0.15)
	return chosen


const _COMBAT_KEYWORDS := ["attack", "melee", "ranged", "block", "hit", "combat", "slash", "chop", "shoot", "spin", "stab", "swing"]


static func _score_anim(lower: String, kw: String) -> int:
	if kw == "":
		return 1
	var score := -1
	if lower == kw:
		score = 1000
	elif lower.begins_with(kw):
		score = 500
	elif lower.contains("|" + kw) or lower.contains("_" + kw) or lower.contains(" " + kw):
		score = 300
	elif lower.contains(kw):
		score = 120
	if score < 0:
		return -1
	if not _COMBAT_KEYWORDS.has(kw):
		if lower.contains("melee") or lower.contains("ranged") or lower.contains("attack") or lower.contains("block"):
			score -= 220
	return score


# ============================================================
# 3. 程序化音效：零外部文件依赖，内存生成 16-bit 单声道 WAV
# ============================================================

## 生成干净悦耳的程序化音效。kind 可选：
## "pickup" 收集上行三音 | "jump" 起跳上滑音 | "hit" 受击闷响 | "win" 胜利琶音
## "lose" 失败下行 | "engine" 可循环引擎低鸣（LOOP_FORWARD）| "click" UI 轻点
static func make_procedural_sfx(kind: String) -> AudioStreamWAV:
	match kind.strip_edges().to_lower():
		"pickup":
			return _sfx_pickup()
		"jump":
			return _sfx_jump()
		"hit":
			return _sfx_hit()
		"win":
			return _sfx_win()
		"lose":
			return _sfx_lose()
		"engine":
			return _sfx_engine()
		"click":
			return _sfx_click()
	return _sfx_click()


static func _new_buf(duration: float) -> PackedFloat32Array:
	var buf := PackedFloat32Array()
	buf.resize(int(ceil(duration * float(SFX_RATE))))
	buf.fill(0.0)
	return buf


## 叠加一个带指数衰减包络的音符；harmonic 为二次谐波比例（让音色更亮而不刺耳）。
static func _add_tone(buf: PackedFloat32Array, start: float, duration: float, freq: float, amp: float, tau: float, harmonic: float = 0.0) -> void:
	var rate := float(SFX_RATE)
	var i0 := int(start * rate)
	var count := int(duration * rate)
	var total := buf.size()
	for i in range(count):
		var idx := i0 + i
		if idx >= total:
			break
		var t := float(i) / rate
		var env := exp(-t / maxf(tau, 0.001))
		if t < 0.004:
			env *= t / 0.004
		var tail := duration - t
		if tail < 0.008:
			env *= maxf(tail / 0.008, 0.0)
		var ph := TAU * freq * t
		var s := sin(ph)
		if harmonic > 0.0:
			s += harmonic * sin(ph * 2.0) * exp(-t / maxf(tau * 0.5, 0.001))
		buf[idx] += s * env * amp


## 叠加一段指数衰减的滑音（f0 -> f1）。
static func _add_sweep(buf: PackedFloat32Array, start: float, duration: float, f0: float, f1: float, amp: float, tau: float, curve: float = 1.0, harmonic: float = 0.0) -> void:
	var rate := float(SFX_RATE)
	var i0 := int(start * rate)
	var count := int(duration * rate)
	var total := buf.size()
	var phase := 0.0
	var prev_t := 0.0
	for i in range(count):
		var idx := i0 + i
		if idx >= total:
			break
		var t := float(i) / rate
		var u := clampf(t / maxf(duration, 0.001), 0.0, 1.0)
		var f := lerpf(f0, f1, pow(u, curve))
		phase += TAU * f * maxf(t - prev_t, 0.0)
		prev_t = t
		var env := exp(-t / maxf(tau, 0.001))
		if t < 0.005:
			env *= t / 0.005
		var tail := duration - t
		if tail < 0.01:
			env *= maxf(tail / 0.01, 0.0)
		var s := sin(phase)
		if harmonic > 0.0:
			s += harmonic * sin(phase * 2.0)
		buf[idx] += s * env * amp


static func _normalize(buf: PackedFloat32Array, peak: float) -> void:
	var m := 0.0
	for v in buf:
		m = maxf(m, absf(v))
	if m < 0.0001:
		return
	var k := peak / m
	for i in range(buf.size()):
		buf[i] = buf[i] * k


static func _encode_wav(samples: PackedFloat32Array, loop: bool = false) -> AudioStreamWAV:
	var frames := samples.size()
	var bytes := PackedByteArray()
	bytes.resize(frames * 2)
	for i in range(frames):
		var v := clampf(samples[i], -1.0, 1.0)
		bytes.encode_s16(i * 2, int(round(v * 32000.0)))
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = SFX_RATE
	wav.stereo = false
	wav.data = bytes
	if loop:
		wav.loop_mode = AudioStreamWAV.LOOP_FORWARD
		wav.loop_begin = 0
		wav.loop_end = frames
	else:
		wav.loop_mode = AudioStreamWAV.LOOP_DISABLED
	return wav


static func _sfx_pickup() -> AudioStreamWAV:
	# E5 -> B5 -> E6：明亮的三音上行，短促干净。
	var buf := _new_buf(0.36)
	_add_tone(buf, 0.0, 0.16, 659.25, 0.5, 0.07, 0.25)
	_add_tone(buf, 0.055, 0.16, 987.77, 0.5, 0.075, 0.25)
	_add_tone(buf, 0.11, 0.24, 1318.51, 0.55, 0.1, 0.3)
	_normalize(buf, 0.78)
	return _encode_wav(buf)


static func _sfx_jump() -> AudioStreamWAV:
	var buf := _new_buf(0.2)
	_add_sweep(buf, 0.0, 0.2, 260.0, 760.0, 0.55, 0.085, 0.7, 0.18)
	_normalize(buf, 0.7)
	return _encode_wav(buf)


static func _sfx_hit() -> AudioStreamWAV:
	var buf := _new_buf(0.24)
	_add_sweep(buf, 0.0, 0.22, 160.0, 52.0, 0.8, 0.065, 0.8, 0.15)
	var rng := RandomNumberGenerator.new()
	rng.seed = 20240607
	var rate := float(SFX_RATE)
	var count := int(0.12 * rate)
	for i in range(count):
		var t := float(i) / rate
		var env := exp(-t / 0.028) * minf(t / 0.002, 1.0)
		buf[i] += rng.randf_range(-1.0, 1.0) * env * 0.5
	_normalize(buf, 0.85)
	return _encode_wav(buf)


static func _sfx_win() -> AudioStreamWAV:
	# C5 -> E5 -> G5 -> C6 大调琶音 + 高八度泛音闪光。
	var buf := _new_buf(0.85)
	_add_tone(buf, 0.0, 0.4, 523.25, 0.42, 0.16, 0.3)
	_add_tone(buf, 0.09, 0.4, 659.25, 0.42, 0.16, 0.3)
	_add_tone(buf, 0.18, 0.42, 783.99, 0.42, 0.17, 0.3)
	_add_tone(buf, 0.27, 0.55, 1046.5, 0.5, 0.22, 0.35)
	_add_tone(buf, 0.27, 0.55, 1318.51, 0.18, 0.18, 0.2)
	_normalize(buf, 0.8)
	return _encode_wav(buf)


static func _sfx_lose() -> AudioStreamWAV:
	# E4 -> C4 -> A3 小调下行。
	var buf := _new_buf(0.9)
	_add_tone(buf, 0.0, 0.45, 329.63, 0.45, 0.2, 0.12)
	_add_tone(buf, 0.14, 0.45, 261.63, 0.45, 0.2, 0.12)
	_add_tone(buf, 0.28, 0.58, 220.0, 0.5, 0.26, 0.1)
	_normalize(buf, 0.72)
	return _encode_wav(buf)


static func _sfx_click() -> AudioStreamWAV:
	var buf := _new_buf(0.07)
	_add_tone(buf, 0.0, 0.07, 1040.0, 0.5, 0.014, 0.2)
	_normalize(buf, 0.6)
	return _encode_wav(buf)


static func _sfx_engine() -> AudioStreamWAV:
	# 0.5s 无缝循环：所有频率与调制均为 2Hz 整数倍，首尾相位连续。
	var buf := _new_buf(0.5)
	var rate := float(SFX_RATE)
	var n := buf.size()
	for i in range(n):
		var t := float(i) / rate
		var s := 0.0
		s += 0.50 * sin(TAU * 60.0 * t)
		s += 0.28 * sin(TAU * 120.0 * t + 0.4)
		s += 0.16 * sin(TAU * 180.0 * t + 0.9)
		s += 0.08 * sin(TAU * 240.0 * t + 1.3)
		s += 0.05 * sin(TAU * 300.0 * t + 0.2)
		var mod := (0.80 + 0.20 * sin(TAU * 4.0 * t)) * (0.86 + 0.14 * sin(TAU * 12.0 * t))
		buf[i] = s * mod
	_normalize(buf, 0.62)
	for i in range(n):
		buf[i] = tanh(buf[i] * 1.35)
	_normalize(buf, 0.66)
	return _encode_wav(buf, true)


# ============================================================
# 4. 风格化环境：ProceduralSky + 柔和阴影主光 + 补光 + 距离雾
# ============================================================

## 为 parent 创建（或替换 AssetKit 之前创建的）风格化环境，返回 WorldEnvironment。
## preset 可选："sunny" 晴天 | "sunset" 黄昏 | "dungeon" 地牢 | "space" 太空 | "night" 夜晚。
## 全部参数均为 Godot 4.4 Compatibility（WebGL2）安全特性，无 SDFGI / VoxelGI / 体积雾依赖。
static func setup_stylized_environment(parent: Node3D, preset: String = "sunny") -> WorldEnvironment:
	if parent == null:
		return null
	var key := preset.strip_edges().to_lower()
	var p := _env_preset(key)
	if p.is_empty():
		p = _env_preset("sunny")
		key = "sunny"
	# 幂等：移除上一次由 AssetKit 创建的环境节点，避免重复叠加。
	for child in parent.get_children():
		if child.has_meta("asset_kit_env"):
			parent.remove_child(child)
			child.queue_free()

	var env := Environment.new()
	env.background_mode = Environment.BG_SKY
	var sky := Sky.new()
	var sky_mat := ProceduralSkyMaterial.new()
	sky_mat.sky_top_color = p["sky_top"]
	sky_mat.sky_horizon_color = p["sky_horizon"]
	sky_mat.sky_curve = 0.12
	sky_mat.sky_energy_multiplier = float(p.get("sky_energy", 1.0))
	sky_mat.ground_horizon_color = p["ground_horizon"]
	sky_mat.ground_bottom_color = p["ground_bottom"]
	sky_mat.ground_curve = 0.08
	sky_mat.ground_energy_multiplier = 1.0
	sky_mat.sun_angle_max = 18.0
	sky_mat.sun_curve = 0.12
	sky_mat.use_debanding = true
	sky.sky_material = sky_mat
	sky.radiance_size = Sky.RADIANCE_SIZE_128
	env.sky = sky

	# 环境光与反射：Compatibility 下 AMBIENT_SOURCE_SKY 的亮度不可调（会明显偏亮偏蓝），
	# 因此用带天空色调的 COLOR 环境光 + 能量精确控制；反射仍取天空，让金属/水晶有高光层次。
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = p["ambient_color"]
	env.ambient_light_sky_contribution = 0.0
	env.ambient_light_energy = float(p["ambient"])
	env.reflected_light_source = Environment.REFLECTION_SOURCE_SKY

	# 色调映射与轻微调色
	env.tonemap_mode = Environment.TONE_MAPPER_FILMIC
	env.tonemap_exposure = float(p.get("exposure", 1.0))
	env.tonemap_white = 1.15
	env.adjustment_enabled = true
	env.adjustment_brightness = 1.0
	env.adjustment_contrast = float(p.get("contrast", 1.05))
	env.adjustment_saturation = float(p.get("saturation", 1.08))

	# 距离雾：让远景自然衰减、增强纵深
	env.fog_enabled = bool(p.get("fog_enabled", true))
	env.fog_light_color = p["fog_color"]
	env.fog_light_energy = 1.0
	env.fog_density = float(p["fog_density"])
	env.fog_sky_affect = float(p.get("fog_sky_affect", 0.25))
	env.fog_sun_scatter = 0.12

	var we := WorldEnvironment.new()
	we.name = "WorldEnvironment"
	we.environment = env
	we.set_meta("asset_kit_env", true)
	parent.add_child(we)

	# 主光：方向光 + 柔和阴影（PSSM 2 级联，阴影距离 70m）
	var sun := DirectionalLight3D.new()
	sun.name = "SunLight"
	sun.rotation_degrees = Vector3(float(p["sun_pitch"]), float(p["sun_yaw"]), 0.0)
	sun.light_color = p["sun_color"]
	sun.light_energy = float(p["sun_energy"])
	sun.light_specular = 0.65
	sun.shadow_enabled = true
	sun.shadow_opacity = 0.85
	sun.shadow_blur = 1.2
	sun.shadow_bias = 0.08
	sun.shadow_normal_bias = 2.2
	sun.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS
	sun.directional_shadow_max_distance = 70.0
	sun.directional_shadow_fade_start = 0.85
	sun.directional_shadow_blend_splits = true
	sun.sky_mode = DirectionalLight3D.SKY_MODE_LIGHT_AND_SKY
	sun.set_meta("asset_kit_env", true)
	parent.add_child(sun)

	# 补光：无阴影的冷/暖反向光，避免背光面死黑（不参与天空绘制）
	var fill_energy := float(p.get("fill_energy", 0.0))
	if fill_energy > 0.0:
		var fill := DirectionalLight3D.new()
		fill.name = "FillLight"
		fill.rotation_degrees = Vector3(float(p.get("fill_pitch", -30.0)), float(p.get("fill_yaw", 145.0)), 0.0)
		fill.light_color = p["fill_color"]
		fill.light_energy = fill_energy
		fill.light_specular = 0.0
		fill.shadow_enabled = false
		fill.sky_mode = DirectionalLight3D.SKY_MODE_LIGHT_ONLY
		fill.set_meta("asset_kit_env", true)
		parent.add_child(fill)
	return we


static func _env_preset(preset: String) -> Dictionary:
	match preset:
		"sunny":
			return {
				"sky_top": Color(0.15, 0.4, 0.82),
				"sky_horizon": Color(0.64, 0.83, 1.0),
				"ground_horizon": Color(0.6, 0.79, 0.95),
				"ground_bottom": Color(0.14, 0.2, 0.28),
				"sun_color": Color(1.0, 0.95, 0.84),
				"sun_energy": 1.0,
				"sun_pitch": -52.0,
				"sun_yaw": -35.0,
				"fill_color": Color(0.58, 0.76, 1.0),
				"fill_energy": 0.14,
				"fill_pitch": -25.0,
				"fill_yaw": 140.0,
				"ambient_color": Color(0.55, 0.68, 0.92),
				"ambient": 0.42,
				"fog_enabled": true,
				"fog_color": Color(0.66, 0.82, 0.98),
				"fog_density": 0.003,
				"fog_sky_affect": 0.22,
				"exposure": 0.98,
				"contrast": 1.07,
				"saturation": 1.1,
			}
		"sunset":
			return {
				"sky_top": Color(0.14, 0.13, 0.4),
				"sky_horizon": Color(1.0, 0.56, 0.32),
				"ground_horizon": Color(0.95, 0.52, 0.36),
				"ground_bottom": Color(0.18, 0.11, 0.22),
				"sun_color": Color(1.0, 0.66, 0.4),
				"sun_energy": 1.12,
				"sun_pitch": -15.0,
				"sun_yaw": 35.0,
				"fill_color": Color(0.5, 0.46, 0.92),
				"fill_energy": 0.2,
				"fill_pitch": -40.0,
				"fill_yaw": -140.0,
				"ambient_color": Color(0.52, 0.42, 0.66),
				"ambient": 0.42,
				"fog_enabled": true,
				"fog_color": Color(0.92, 0.56, 0.42),
				"fog_density": 0.0045,
				"fog_sky_affect": 0.3,
				"exposure": 1.0,
				"contrast": 1.07,
				"saturation": 1.12,
			}
		"dungeon":
			return {
				"sky_top": Color(0.03, 0.04, 0.07),
				"sky_horizon": Color(0.09, 0.12, 0.18),
				"ground_horizon": Color(0.08, 0.1, 0.15),
				"ground_bottom": Color(0.025, 0.03, 0.045),
				"sun_color": Color(1.0, 0.8, 0.58),
				"sun_energy": 0.9,
				"sun_pitch": -56.0,
				"sun_yaw": 28.0,
				"fill_color": Color(0.42, 0.58, 1.0),
				"fill_energy": 0.22,
				"fill_pitch": -35.0,
				"fill_yaw": -150.0,
				"ambient_color": Color(0.32, 0.4, 0.62),
				"ambient": 0.34,
				"fog_enabled": true,
				"fog_color": Color(0.07, 0.09, 0.14),
				"fog_density": 0.01,
				"fog_sky_affect": 0.2,
				"exposure": 1.02,
				"contrast": 1.08,
				"saturation": 1.06,
			}
		"space":
			return {
				"sky_top": Color(0.012, 0.016, 0.045),
				"sky_horizon": Color(0.045, 0.065, 0.15),
				"ground_horizon": Color(0.045, 0.065, 0.14),
				"ground_bottom": Color(0.01, 0.012, 0.03),
				"sun_color": Color(0.9, 0.95, 1.0),
				"sun_energy": 1.05,
				"sun_pitch": -46.0,
				"sun_yaw": -30.0,
				"fill_color": Color(0.55, 0.42, 0.95),
				"fill_energy": 0.2,
				"fill_pitch": -25.0,
				"fill_yaw": 150.0,
				"ambient_color": Color(0.34, 0.38, 0.62),
				"ambient": 0.34,
				"fog_enabled": true,
				"fog_color": Color(0.045, 0.065, 0.15),
				"fog_density": 0.0018,
				"fog_sky_affect": 0.1,
				"exposure": 1.0,
				"contrast": 1.07,
				"saturation": 1.12,
			}
		"night":
			return {
				"sky_top": Color(0.018, 0.035, 0.1),
				"sky_horizon": Color(0.085, 0.14, 0.3),
				"ground_horizon": Color(0.075, 0.12, 0.24),
				"ground_bottom": Color(0.02, 0.03, 0.06),
				"sun_color": Color(0.6, 0.74, 1.0),
				"sun_energy": 0.75,
				"sun_pitch": -48.0,
				"sun_yaw": -32.0,
				"fill_color": Color(0.95, 0.7, 0.45),
				"fill_energy": 0.14,
				"fill_pitch": -30.0,
				"fill_yaw": 145.0,
				"ambient_color": Color(0.26, 0.36, 0.64),
				"ambient": 0.36,
				"fog_enabled": true,
				"fog_color": Color(0.05, 0.08, 0.17),
				"fog_density": 0.007,
				"fog_sky_affect": 0.28,
				"exposure": 1.02,
				"contrast": 1.06,
				"saturation": 1.1,
			}
	return {}
