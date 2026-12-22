extends RefCounted
# 程序化动作：根据主体身份与方案中的动作描述驱动部件运动。
# 可手动调整下方 PROFILE 中的参数，改变各动作的幅度与节奏。

const PROFILE := {
	"bob": __BOB__,
	"sway": __SWAY__,
	"spin": __SPIN__,
	"hover": __HOVER__,
	"limb_amp": __LIMB__,
	"leg_amp": __LEG__,
	"wheel": __WHEEL__,
	"squash": __SQUASH__,
	"tilt": __TILT__,
	"tail": __TAIL__,
	"float_speed": __FLOAT_SPEED__,
}

var subject: Node3D = null
var role: String = "player"
var visual: Node3D = null
var t: float = 0.0
var move_blend: float = 0.0
var punch: float = 0.0
var extra_spin: float = 0.0
var spin_boost: float = 0.0
var base_pos: Vector3 = Vector3.ZERO
var base_rot: Vector3 = Vector3.ZERO
var base_scale: Vector3 = Vector3.ONE
var parts: Dictionary = {}


func setup(p_subject: Node3D, p_role: String) -> void:
	subject = p_subject
	role = p_role
	if subject == null:
		return
	visual = subject.get_node_or_null("Visual") as Node3D
	if visual != null:
		base_pos = visual.position
		base_rot = visual.rotation
		base_scale = visual.scale
	var names := ["LimbL", "LimbR", "LegL", "LegR", "WheelFL", "WheelFR", "WheelBL", "WheelBR", "Tail", "Head", "WingL", "WingR"]
	for n in names:
		var node = subject.get_node_or_null("Visual/" + n) as Node3D
		if node != null:
			parts[n] = {"node": node, "rot": node.rotation}


func trigger(kind: String) -> void:
	if kind == "pickup" or kind == "unlock":
		punch = 1.0
		spin_boost = 3.0
	elif kind == "hit":
		punch = 1.0
		spin_boost = 7.0
	elif kind == "win":
		punch = 1.0
		spin_boost = 12.0
	elif kind == "lose":
		punch = 0.7


func update(delta: float, moving: bool, speed_ratio: float, turn: float) -> void:
	t += delta
	move_blend = move_toward(move_blend, 1.0 if moving else 0.0, delta * 6.0)
	punch = move_toward(punch, 0.0, delta * 3.5)
	spin_boost = move_toward(spin_boost, 0.0, delta * 5.0)
	extra_spin += spin_boost * delta
	if visual == null:
		return
	var p = PROFILE
	var sr: float = clamp(absf(speed_ratio), 0.0, 1.6)
	if role == "vehicle":
		var lean: float = clamp(turn, -1.0, 1.0) * float(p["tilt"])
		visual.position = base_pos + Vector3(0.0, sin(t * 11.0) * 0.018 * (0.4 + move_blend), 0.0)
		visual.rotation = Vector3(-sr * 0.035, 0.0, lean)
		_spin_wheels(delta, sr * signf(speed_ratio))
		var sq_v: float = 1.0 + punch * float(p["squash"]) * 0.6
		visual.scale = base_scale * Vector3(1.0 + punch * 0.1, sq_v, 1.0 + punch * 0.1)
	elif role == "item":
		var hover_y: float = float(p["hover"]) + sin(t * float(p["float_speed"])) * float(p["bob"])
		visual.position = base_pos + Vector3(0.0, hover_y, 0.0)
		visual.rotation = Vector3(sin(t * 1.4) * 0.14, t * (1.1 + float(p["spin"])) + extra_spin, sin(t * 1.1) * 0.1)
		var sq_i: float = 1.0 + punch * float(p["squash"])
		visual.scale = base_scale * Vector3(1.0 + punch * 0.12, sq_i, 1.0 + punch * 0.12)
	else:
		var stride: float = t * (5.0 + 6.5 * sr) if moving else t * 2.2
		var swing: float = sin(stride) * float(p["limb_amp"]) * move_blend
		var swing_b: float = sin(stride + PI) * float(p["limb_amp"]) * move_blend
		var leg: float = sin(stride) * float(p["leg_amp"]) * move_blend
		var leg_b: float = sin(stride + PI) * float(p["leg_amp"]) * move_blend
		_set_part_rot("LimbL", Vector3(swing_b, 0.0, float(p["sway"]) * 0.25))
		_set_part_rot("LimbR", Vector3(swing, 0.0, -float(p["sway"]) * 0.25))
		_set_part_rot("LegL", Vector3(leg, 0.0, 0.0))
		_set_part_rot("LegR", Vector3(leg_b, 0.0, 0.0))
		_set_part_rot("WingL", Vector3(0.0, 0.0, sin(t * 8.0) * float(p["sway"]) * 0.8))
		_set_part_rot("WingR", Vector3(0.0, 0.0, -sin(t * 8.0) * float(p["sway"]) * 0.8))
		_set_part_rot("Tail", Vector3(0.0, sin(t * 5.0 + stride * 0.4) * float(p["tail"]) * 0.8, 0.0))
		var hop: float = abs(sin(stride)) * float(p["bob"]) * (0.35 + 0.65 * move_blend)
		visual.position = base_pos + Vector3(0.0, hop, 0.0)
		visual.rotation = Vector3(0.0, extra_spin + sin(t * 1.3) * float(p["tail"]) * 0.12, sin(stride) * float(p["sway"]) * 0.05 * move_blend)
		var sq_c: float = 1.0 + punch * float(p["squash"])
		visual.scale = base_scale * Vector3(1.0 + punch * 0.18, sq_c, 1.0 + punch * 0.18)


func _set_part_rot(part_name: String, rot: Vector3) -> void:
	if not parts.has(part_name):
		return
	var entry = parts[part_name]
	var node = entry["node"] as Node3D
	var base = entry["rot"] as Vector3
	if node != null:
		node.rotation = base + rot


func _spin_wheels(delta: float, sr: float) -> void:
	var moving_factor: float = 1.0 if (absf(sr) > 0.05 or move_blend > 0.2) else 0.0
	var spin: float = (12.0 * sr) * float(PROFILE["wheel"]) * delta * moving_factor
	if spin == 0.0:
		return
	for wn in ["WheelFL", "WheelFR", "WheelBL", "WheelBR"]:
		if parts.has(wn):
			var node = parts[wn]["node"] as Node3D
			if node != null:
				node.rotation.x += spin
