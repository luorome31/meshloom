---
name: glb-asset-integration
description: 通过 search_assets / import_asset 接入 CC0 GLB 模型，用 AssetKit.load_glb 归一化落地、KayKit 面向 +Z 的 yaw 约定、play_best_anim 关键词表驱动骨骼动画，以及给无骨骼 Meshy/道具模型加程序化动效。
---

# GLB 素材接入与动画驱动

内置素材库（KayKit / Quaternius，CC0）是画面精致度的一半：**优先用精选 GLB，少用粗糙的纯几何体**。

## 1. 接入流程（三步）

1. `search_assets(query="骑士", category="character", theme="adventure")` —— 中文/英文关键词均可；返回 `id / name / zh_name / category / theme / tags / animations / dimensions / description`。素材库会扩充，**以 search_assets 返回的 id 为准**。
2. `import_asset(asset_id="knight")` —— 把模型复制到 `res://assets/models/knight.glb`，返回 `path`（即 `res_path`）、`dimensions`（原始尺寸）、`animations`、`usage`。可选 `target_name` 重命名（同一模型要导入多份时用）。
3. 在 `main.gd` 里用 `AssetKit.load_glb(res_path, target_height, yaw_deg)` 加载。**不要直接用返回 `usage` 里的裸 `load().instantiate()`**——那不会缩放、落地、居中、开阴影，也不能在 Web 导出缺失时回退。

```gdscript
# 加载英雄；失败时退回一个程序化胶囊占位，保证游戏仍可玩（同时先确认路径/import_asset）
var hero: Node3D = AssetKit.load_glb("res://assets/models/knight.glb", 1.7, 0.0)
if hero == null:
	hero = Node3D.new()
	var cap := CapsuleMesh.new()
	cap.radius = 0.35
	cap.height = 1.7
	var mi := MeshInstance3D.new()
	mi.mesh = cap
	mi.position = Vector3(0.0, 0.85, 0.0)
	hero.add_child(mi)
```

## 2. 常用素材速查（先用 search_assets 确认）

| 用途 | 素材 id | 说明 |
| --- | --- | --- |
| 冒险主角 | `knight` `mage` `rogue` `barbarian` | KayKit Adventurers，76 个动画，面向 **+Z** |
| 地牢敌人 | `skeleton_warrior` `skeleton_mage` `skeleton_minion` | 95 个动画，面向 **+Z** |
| 自然动物 / 伙伴 | `shiba_inu` `fox` `deer` | 12–13 个动画，动画名形如 `AnimalArmature|Idle` |
| 科幻角色 | `mech_george` `mech_mike` | 18–20 个动画 |
| 飞船 | `spaceship_challenger` `spaceship_spitfire` `spaceship_zenith` `lander_a` | 无动画，长轴沿 Z |
| 城市车辆 | `car_hatchback` `car_police` `car_taxi` `car_sedan` | 无动画，长轴沿 Z（原始长 0.8–0.94） |
| 地牢场景 | `dungeon_chest` `dungeon_coin` `dungeon_pillar` `dungeon_torch` `dungeon_wall_arched` `dungeon_barrel` | 宝箱/金币/石柱/火把/拱门墙/木桶 |
| 自然场景 | `tree_1` `tree_3` `bush_1` `rock_1` | 阔叶树/针叶树/灌木/岩石 |
| 太空场景 | `space_basemodule_a` `space_landingpad_small` `space_roof_solarpanels` `space_rocks_a` | 基地模块/停机坪/太阳能顶/太空岩石 |
| 街机关卡 | `platformer_chest` `platformer_bouncer` `platformer_bomb` `platformer_cannon` `platformer_bee` | 宝箱/弹跳板/炸弹/大炮/蜜蜂（4 动画） |

## 3. `AssetKit.load_glb(res_path, target_height = 1.6, yaw_deg = 0.0) -> Node3D`

返回值是一个 `Node3D` 枢轴（名字 `GLBAsset`），已经完成：

- **居中落地**：合并所有 `MeshInstance3D` 的包围盒，x/z 中心归零，最低点精确贴在 `y = 0`（不悬空、不陷地）。
- **高度归一**：统一缩放使模型总高 `== target_height`（传 `<= 0` 保持原始大小但仍会居中落地）。
- **朝向**：`pivot.rotation_degrees.y = yaw_deg`。
- **阴影**：子树内所有网格 `cast_shadow = ON`。
- **双通道加载**：优先 `ResourceLoader.load` 已导入的 `PackedScene`（Web 导出包内），失败时回退 `GLTFDocument` 解析原始 `.glb`（未导入/原生直接运行也能用）。
- 加载失败会 `push_error` 并返回 `null`（构建日志会报错）——先确认 `import_asset` 成功且路径一致。

**模型只是视觉**：碰撞、触发、拾取半径自己加。

```gdscript
# 玩家：CharacterBody3D 负责碰撞与移动，GLB 只挂在 Visual 下
var player := CharacterBody3D.new()
player.position = spawn_pos
add_child(player)
var col := CollisionShape3D.new()
var cap := CapsuleShape3D.new()
cap.radius = 0.35
cap.height = 1.7
col.shape = cap
col.position = Vector3(0.0, 0.85, 0.0)
player.add_child(col)
var visual := Node3D.new()
visual.name = "Visual"
player.add_child(visual)
var hero_model := AssetKit.load_glb("res://assets/models/knight.glb", 1.7, 0.0)
if hero_model != null:
	visual.add_child(hero_model)
```

`target_height` 推荐值：

| 对象 | target_height | 备注 |
| --- | --- | --- |
| 玩家英雄（knight/mage/rogue/barbarian） | 1.7（1.65–1.8） | 碰撞胶囊 r=0.35 h=1.7 |
| 人形敌人 / NPC | 1.5–1.9 | 骷髅战士 1.8，小兵 1.4 |
| 动物伙伴（shiba/fox/deer） | 0.7–1.1 | 柴犬 0.75，狐狸 0.8，小鹿 1.0 |
| 金币 / 收集物 | 0.4–0.55 | 悬浮高度 0.8–1.1m |
| 宝箱 / 木桶 | 0.9–1.2 | 宝箱 1.0 |
| 树 / 灌木 / 岩石 | 树 3.5–5.5，灌木 0.8–1.2，岩石 0.8–1.6 | 树可缩放到 1.3× 放大 |
| 汽车（KayKit） | 1.4–1.5 | 高度 1.45 → 车长约 3.1m，宽约 1.6m |
| 飞船 / 机甲 | 飞船 2.2–3.2，机甲 2.2–2.8 | 保持长宽比 |
| 地牢石柱 / 拱门墙 | 3.2–4.0 | 墙原始 4×4×1 |

## 4. 朝向与 yaw 约定（最容易错的地方）

先选定**一种**“前”的约定，全程一致，绝不混用：

| 你的移动/朝向代码 | 节点的“前” | KayKit/Quaternius 角色需要 `yaw_deg` |
| --- | --- | --- |
| `rotation.y = atan2(dir.x, dir.z)`（把局部 **+Z** 对准 `dir`） | +Z | **0.0**（推荐，GLB 原生面向 +Z） |
| `look_at(pos + dir)` 或 `-transform.basis.z` 当正前 | -Z | **180.0** |
| 模型正面实际朝侧面（部分 Meshy 模型） | ±X | **±90.0**（按截图修正） |

- **KayKit 角色（knight/mage/rogue/barbarian/skeleton_*）在 GLB 中正面朝 +Z**。推荐统一用 +Z 为前：

```gdscript
# 让角色平滑转向移动方向（dir 为水平单位向量）
visual.rotation.y = lerp_angle(visual.rotation.y, atan2(dir.x, dir.z), 1.0 - exp(-12.0 * delta))
```

  如果角色“倒着走”，说明你的代码把 -Z 当成了前（例如用了 `look_at()`）：把 `yaw_deg` 改成 `180.0`，或者把转向公式换成上面的 `atan2(dir.x, dir.z)`。**不要只改其中一处。**

- **车辆 / 飞船**：长轴沿 Z。驾驶蓝图（`archetype-driving`）约定 **+Z 为车头**：`car.rotation.y = heading`，前进方向 `Vector3(sin(heading), 0, cos(heading))`。KayKit 车辆先试 `yaw_deg = 0.0`；若车头朝后（追尾相机看到的是车头灯/前脸而不是车尾），改 `yaw_deg = 180.0`。
- **Meshy 生成模型**（`generate_3d_meshy`）：朝向不保证。若返回元数据含 `yaw_degrees` 直接作为 `yaw_deg` 传入；否则在 `build_and_verify` 截图里检查正脸/车头方向，按 0 → 90 → 180 → 270 修正。
- 金币、宝箱、树、岩石等道具朝向不关键；壁挂火把/装饰若贴墙方向不对，加 `yaw_deg = 90.0` 或 `-90.0`。

## 5. 骨骼动画：`find_animation_player` + `play_best_anim`

```gdscript
var ap: AnimationPlayer = AssetKit.find_animation_player(hero_model)   # 递归查找 GLB 内的 AnimationPlayer
if ap != null:
	AssetKit.play_best_anim(ap, ["idle"], true)
```

`AssetKit.play_best_anim(ap, keywords, loop = true) -> String`：

- 按 `keywords` 的**先后优先级**匹配动画名（不区分大小写），返回实际播放的动画名，没匹配到返回 `""`。
- 评分：完全相等 > 前缀（`Idle`、`Running_A`）> 词首（`AnimalArmature|Gallop`）> 子串；并自动避开带 `1H_/2H_ Melee/Ranged/Attack/Block` 前缀的战斗变体——`["idle"]` 命中 `Idle`（不是 `2H_Melee_Idle`），`["jump"]` 命中 `Jump_Full_Long`（不是 `1H_Melee_Attack_Jump_Chop`）。
- `loop=true` 设为循环；`loop=false` 设为单次（jump / attack / cheer / death 用）。
- 幂等：同名动画正在播放时不会重播；已播完（`not ap.is_playing()`）再调用会重播。
- 传 `[""]` 可匹配第一个非 `RESET` 动画。

**关键词表（按优先级排列）**：

| 状态 | keywords | KayKit 命中示例 | loop |
| --- | --- | --- | --- |
| 待机 | `["idle"]` | `Idle` | true |
| 奔跑 / 行走 | `["run", "walk"]` | `Running_A` | true |
| 慢走 | `["walk", "run"]` | `Walking_A` | true |
| 跳跃 / 腾空 | `["jump"]` | `Jump_Full_Long` | false |
| 攻击 | `["attack", "chop", "slash", "shoot"]` | `1H_Melee_Attack_Chop` | false |
| 胜利 / 欢呼 | `["cheer", "win", "victory"]` | `Cheer` | true |
| 受击 | `["hit", "hurt", "recieve"]` | `Block_Hit` / `Idle_HitReact_Left` | false |
| 倒下 | `["death", "die"]` | `Death_A` | false |
| 交互 / 拾取 | `["interact", "pickup", "pick_up"]` | `Interact` / `PickUp` | false |
| 动物奔跑 | `["gallop", "run", "walk"]` | `AnimalArmature|Gallop` | true |
| 动物待机 | `["idle"]` | `AnimalArmature|Idle` | true |
| 任意首个 | `[""]` | — | — |

使用要点：

- **只在状态变化时切换**（`if _anim_state != new_state: …`），不要每帧遍历关键词。
- 奔跑动画速度跟随移速：`ap.speed_scale = clampf(speed / 4.8, 0.8, 1.5)`（待机设回 `1.0`）。
- 单次动画播完后回到待机：在 `_process` 里 `if _anim_once and ap != null and not ap.is_playing(): _set_anim("idle")`。
- 一个 GLB 通常只有一个 `AnimationPlayer`（`knight` 76 个动画、`skeleton_*` 95 个、`shiba_inu` 12 个）；`ap == null` 表示无骨骼动画（车辆、道具、飞船），走下一节程序化动效。
- 同一个 GLB 需要多个实例（3 个骷髅敌人）时，对每个实例分别调用 `AssetKit.load_glb(...)` 并各自 `find_animation_player`。

```gdscript
# 典型动画状态机（放在玩家脚本里）
var _anim_state := ""
var _anim_once := false
var _ap: AnimationPlayer = null

func _set_anim(state_name: String, moving_speed: float = 0.0) -> void:
	if _ap == null or state_name == _anim_state:
		return
	_anim_state = state_name
	_anim_once = false
	match state_name:
		"idle":
			AssetKit.play_best_anim(_ap, ["idle"], true)
			_ap.speed_scale = 1.0
		"run":
			AssetKit.play_best_anim(_ap, ["run", "walk"], true)
			_ap.speed_scale = clampf(moving_speed / 4.8, 0.8, 1.5)
		"jump":
			AssetKit.play_best_anim(_ap, ["jump"], false)
			_anim_once = true
		"cheer":
			AssetKit.play_best_anim(_ap, ["cheer", "win", "victory"], false)
			_anim_once = true
```

## 6. 无骨骼道具 / Meshy 模型：程序化动效

`ap == null` 时用代码补足“生命感”（`vis` 是 `AssetKit.load_glb` 返回的枢轴，`base_y` 是它的初始 y）：

```gdscript
# 收集物：悬浮 + 自转 + 拾取弹跳消失
func _process(delta: float) -> void:
	_time += delta
	for i in range(pickups.size()):
		var p: Dictionary = pickups[i]
		if p["taken"]:
			continue
		var vis: Node3D = p["vis"]
		vis.position.y = float(p["base_y"]) + sin(_time * 2.4 + float(i) * 0.9) * 0.12
		vis.rotation.y += delta * 1.8

func _collect(p: Dictionary) -> void:
	p["taken"] = true
	var vis: Node3D = p["vis"]
	var tw := create_tween()
	tw.set_parallel(true)
	tw.tween_property(vis, "scale", Vector3(1.45, 1.45, 1.45), 0.08).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)
	tw.tween_property(vis, "position:y", float(p["base_y"]) + 0.9, 0.22).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)
	tw.chain().tween_property(vis, "scale", Vector3.ZERO, 0.16).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_IN)
	tw.chain().tween_callback(func() -> void: (p["node"] as Node).queue_free())
```

- 载具/飞船（无动画）：按速度做轻微上下浮沉 `sin(t * 6.0) * 0.03`、加速俯仰 `rotation.x = -accel * 0.004`、转向侧倾 `rotation.z = -steer * 0.15 * speed_ratio`（符号规则见 `archetype-driving`）。
- 敌人若无合适动画：给 `visual` 加“行走上下颠簸 + 左右摇摆” `position.y = absf(sin(t * 9.0)) * 0.06`、`rotation.z = sin(t * 9.0) * 0.05`。
- 朝向移动方向的无骨骼单位：同样用 `visual.rotation.y = lerp_angle(visual.rotation.y, atan2(dir.x, dir.z), 1.0 - exp(-10.0 * delta))`（模型原生朝 +Z 时 `yaw_deg = 0`）。

## 7. 避坑清单

- 不要对 `load_glb` 返回枢轴内部的 `Skeleton3D` / 网格单独缩放或旋转；要改大小/朝向就改枢轴，或重新调用 `load_glb` 并传入正确的 `target_height` / `yaw_deg`。
- 不要给 GLB 子树直接挂 `StaticBody3D` / `Area3D` 当碰撞（骨骼节点不适合做物理体）；在逻辑父节点（`CharacterBody3D` / 独立 `Node3D` + 距离判定）上做。
- 模型加载失败会 `push_error` 并导致构建报错：路径必须与 `import_asset` 返回的 `path` 完全一致（区分大小写）。
- 同一帧里多次 `load_glb` 同一模型没问题（每次实例化独立场景），但材质/网格会在实例间共享，别改共享材质来区分个体（用 `material_override` 或独立材质）。
- 载入后若在截图里发现朝向反了、陷地或比例不对，按 `visual-qa-loop` 修正 `yaw_deg` / `target_height`，不要靠旋转相机遮掩。
