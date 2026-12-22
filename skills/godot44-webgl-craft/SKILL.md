---
name: godot44-webgl-craft
description: Godot 4.4.1 Compatibility (WebGL2) 工程骨架、渲染红线、环境与材质调色、中文字体、输入焦点、HarnessBridge 契约与性能预算；编写任何 3D 场景或脚本前先读。
---

# Godot 4.4.1 WebGL 工艺规范

目标平台：**Godot 4.4.1 · GL Compatibility 渲染器 · Web 单线程导出（WebGL2）**。所有代码必须在这个环境里零错误运行，并在 1280×720 截图中好看。

## 0. 工程骨架（templates/godot-base，已就绪，直接在上面改）

| 文件 | 作用 |
| --- | --- |
| `project.godot` | 主场景 `res://scenes/main.tscn`；autoload `HarnessBridge`；`gl_compatibility`；1280×720，`canvas_items` + `expand`；2× MSAA |
| `export_presets.cfg` | Web 单线程预设（预设名 `Web`，`thread_support=false`，自动包含 `config.json` / `version.txt`）——不要改预设名 |
| `scenes/main.tscn` + `scripts/main.gd` | 主场景：`main.gd` 在 `_ready()` 里程序化搭建世界、玩法、HUD、音效（现为展示场景，可整体改写） |
| `scripts/asset_kit.gd` | `class_name AssetKit` 全局工具类：GLB 加载、动画匹配、程序化音效、风格化环境 |
| `scripts/harness_bridge.gd` | autoload 单例 `HarnessBridge`：首帧打印 `HARNESS_READY`、Web 预览输入回传、状态上报 |
| `assets/fonts/cjk.ttf` | 中文子集字体（文泉驿微米黑，含常用中文/ASCII/符号） |

硬性约定：

- 主场景保持 `res://scenes/main.tscn`（或同步修改 `project.godot` 的 `run/main_scene`），**不要删 `[autoload]` 里的 `HarnessBridge`**。
- 用 `write_project_file` / `patch_project_file` 编辑；路径写 `res://scripts/main.gd` 或 `scripts/main.gd` 均可。
- **GDScript 必须用 Tab 缩进**，不要混用空格；同一文件缩进层级保持一致。
- 项目标题改 `project.godot` 的 `config/name`；`main.gd` 读取它作为 HUD 标题。
- 不访问 `.git`、`.godot`；不引入外部网络资源、原生插件、C# 或额外运行时。

## 1. Compatibility / WebGL2 渲染红线

| 禁止 / 避免 | 替代方案 |
| --- | --- |
| SDFGI、VoxelGI、LightmapGI、SSAO、SSIL、SSR、体积雾、Glow 后处理 | `AssetKit.setup_stylized_environment(self, "sunny")`；发光靠 `StandardMaterial3D` 的 `emission_enabled + emission_energy_multiplier`（1.2–2.2） |
| 计算着色器 / `RenderingDevice` / 多线程（`Thread`、`WorkerThreadPool`） | 单线程导出，全部在 `_process` / `_physics_process` 里做 |
| 外部贴图 / 运行时下载 / 依赖网络 | 只用内置素材库 GLB + 程序化网格 + 程序化音效 |
| `Input.set_mouse_mode(MOUSE_MODE_CAPTURED)`、`LineEdit`/`TextEdit` 文本输入 | 按住鼠标拖动旋转视角；键盘 + 点击完成全部操作 |
| 大量投影灯、超大阴影距离、每帧新建节点/材质 | 1 个投影 `DirectionalLight3D`（≤70m 阴影）+ 1 个无阴影补光 + 少量无阴影 `OmniLight3D` |

粒子：4.4 Compatibility 支持 `GPUParticles3D`，但每个发射器 `amount ≤ 48`、同时存在的发射器 ≤ 3 个，一次性粒子用完 `queue_free()`。若担心性能/兼容，可把 `GPUParticles3D` 换成参数同名的 `CPUParticles3D`。

天空只用 `ProceduralSkyMaterial`（由 `AssetKit.setup_stylized_environment` 创建），不要用 `PanoramaSkyMaterial`。

## 2. 光照与材质调色（实测经验，直接照做）

Godot 4.4 Compatibility 有三个实测特性，踩了画面就会发白或发灰：

1. `AMBIENT_SOURCE_SKY` 的环境光在 Compatibility 下**极亮且几乎不受 `ambient_light_energy` 控制**，会让地面发白发蓝。  
   → 环境一律用 `AssetKit.setup_stylized_environment(self, "sunny" | "sunset" | "dungeon" | "space" | "night")`，它内部用**带天空色调的 `AMBIENT_SOURCE_COLOR` + 可调能量**。
2. `StandardMaterial3D.metallic_specular` 默认 `0.5`，粗糙平面也会反射天光而发白。  
   → 哑光表面（地面、石台、树叶、岩石、木头）显式设 `mat.metallic_specular = 0.15 ~ 0.25`；金属/水晶设 `0.5 ~ 0.7`。
3. 调色板：地面/大色块用中等偏深的饱和色（例如草地 `Color(0.12, 0.34, 0.2)`、石台 `Color(0.4, 0.37, 0.33)`、深色路面 `Color(0.16, 0.17, 0.2)`），主体/目标物用高饱和 + 自发光与地面拉开对比。

通用材质工厂（每个颜色复用同一个材质实例，不要每帧 `new`）：

```gdscript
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
```

环境调用（幂等，重复调用会替换上一次由 AssetKit 创建的环境节点）：

```gdscript
AssetKit.setup_stylized_environment(self, "sunny")   # 明亮户外 / 自然 / 城市
AssetKit.setup_stylized_environment(self, "sunset")  # 黄昏暖色 / 竞速
AssetKit.setup_stylized_environment(self, "dungeon") # 地牢幽暗暖光
AssetKit.setup_stylized_environment(self, "space")   # 深空冷色
AssetKit.setup_stylized_environment(self, "night")   # 月夜蓝调
```

世界必须有**外圈大地面**（`PlaneMesh` 160×160，`cast_shadow = OFF`）和边界（墙/树篱/岩壁，高 1.2–2.5m），否则镜头会看到世界边缘外的空洞。

## 3. 中文字体与 HUD

- 字体：`res://assets/fonts/cjk.ttf`（**不要用引擎默认字体渲染中文，会变方块**）。子集只含常用中文、ASCII 与常用符号，避免生僻字与 emoji。
- 给 HUD 根 `Control` 设置 `theme.default_font`，子节点自动继承：

```gdscript
func _load_ui_font() -> Font:
	if ResourceLoader.exists("res://assets/fonts/cjk.ttf"):
		var res: Resource = load("res://assets/fonts/cjk.ttf")
		if res is Font:
			return res as Font
	return null

func _build_hud() -> void:
	var layer := CanvasLayer.new()
	add_child(layer)
	var root := Control.new()
	root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	layer.add_child(root)
	var font := _load_ui_font()
	if font != null:
		var th := Theme.new()
		th.default_font = font
		root.theme = th
	# … 之后所有 PanelContainer / Label 都 add_child 到 root 下
```

- 字号：正文/提示 ≥ 14–16px，HUD 主数字 20–26px，标题 26–36px，结算标题 38–44px。
- 所有非交互控件 `mouse_filter = Control.MOUSE_FILTER_IGNORE`；按钮 `focus_mode = Control.FOCUS_NONE`。
- 深色半透明胶囊风格、布局与完整代码见 `game-feel-juice` 技能。
- HUD 必含：当前目标/进度、操作提示（键位）、`R 重新开始` 提示、结算面板（胜利/失败 + 原因 + 重新开始按钮）。

## 4. 输入（Web 内嵌 iframe 稳定写法）

- **持续按住**用轮询（最稳，不依赖 InputMap）：

```gdscript
var x := float(Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT)) - float(Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT))
var z := float(Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP)) - float(Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN))
```

- **单次触发**（开始、重开、交互、跳）用 `_unhandled_input`，并过滤 `echo`：

```gdscript
func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey:
		var ke := event as InputEventKey
		if ke.pressed and not ke.echo:
			if ke.keycode == KEY_R:
				_restart()
			elif ke.keycode == KEY_SPACE or ke.keycode == KEY_ENTER:
				_on_confirm()
```

- 拖动旋转相机：`_unhandled_input` 里跟踪 `InputEventMouseButton`（左/右键按下/松开置 `_dragging`）+ `InputEventMouseMotion`（`relative.x / relative.y`），滚轮调 `zoom`。
- 音效：WebAudio 要求用户手势后才能播放，首次按键/点击后再 `play()`（Godot 会自动解锁）；不要在 `_ready` 里直接循环播放引擎声并期待有声。
- 不要依赖 `ui_accept` 之外的默认 UI 焦点导航；所有操作可只靠 WASD/方向键 + 空格/回车 + R + 鼠标点击完成。

## 5. HarnessBridge 契约（已自动加载，勿改勿删）

- `_ready()` 之后首帧绘制完成时自动 `print("HARNESS_READY <game_id>")`（`game_id` 取 `res://version.txt` → `config.json` 的 `game_id/version` → `"dev"`）。**不要自己在 `main.gd` 里再 print 一遍 `HARNESS_READY`**，也不要删 `project.godot` 的 `[autoload]` 行。
- Web 内嵌预览中，首次真实输入（`pointerdown` / `keydown`）会通过 `JavaScriptBridge.eval` 向父页面 `postMessage('harness:play-input')` 一次，同时把焦点还给 canvas——已封装，无需处理。
- 可选辅助：

```gdscript
HarnessBridge.set_game_title("星海拾光")                       # 同步窗口标题 / document.title
HarnessBridge.report_state({"state": "playing", "score": 3})  # 仅在状态变化时调用，会打印 HARNESS_STATE 并同步给父页面
```

`_ready()` 里不要 `await` 长时间计时器或写死循环，否则首帧与 `HARNESS_READY` 会被卡住；重活拆到 `_process`。

## 6. 性能与结构预算

- 单场景、程序化搭建：`_ready()` 按 `_build_environment → _build_level → _build_player → _build_pickups → _build_enemies → _build_camera → _build_audio → _build_hud` 顺序分段，方法短小、节点命名清晰。
- 每帧只做数学与状态更新：不在 `_process` 里 `new` 节点/材质/数组，不在 `_process` 里 `get_nodes_in_group`；用成员变量缓存引用。
- 网格实例预算：普通物体 ≤ 250 个 `MeshInstance3D`；同色物体复用材质；`SphereMesh` 段数 ≤ 16，`CylinderMesh` 段数 ≤ 24（大圆盘 48 以内）。
- 相机 `far = 120 ~ 160`，`near = 0.1`；阴影最大距离 70m。
- 逻辑坐标统一用米：角色 1.7m，门高 2.6–3m，竞技场半径 14–18m，收集物 0.4–0.6m。

## 7. 状态机与重开（所有玩法通用）

```gdscript
enum State { READY, PLAYING, WON, LOST }
var state: State = State.READY

func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey and (event as InputEventKey).pressed and not (event as InputEventKey).echo:
		match (event as InputEventKey).keycode:
			KEY_R:
				if state == State.READY:
					_start_game()
				else:
					_restart()
			KEY_SPACE, KEY_ENTER, KEY_KP_ENTER:
				if state == State.READY:
					_start_game()
				elif state == State.WON or state == State.LOST:
					_restart()

func _start_game() -> void:
	_reset_round()
	state = State.PLAYING
	_play_sfx("click")

func _restart() -> void:
	_reset_round()
	state = State.PLAYING
	_play_sfx("click")

func _finish(won: bool) -> void:
	if state != State.PLAYING:
		return
	state = State.WON if won else State.LOST
	_play_sfx("win" if won else "lose")
	_show_result(won)
```

- `_reset_round()` 必须重置：分数、计时、生命、玩家位置与朝向、敌人位置与相位、收集物可见性、门/检查点状态、相机角度、粒子/补间。
- `READY` 状态也要好看：相机对准主体、HUD 显示标题与操作说明（截图 QA 截的就是首帧或开始后画面）。

## 8. 交付前

写完/改完任何 Godot 文件后调用 `build_and_verify`，并按 `visual-qa-loop` 技能检查日志与截图，确认 `ok=true`、`errors=[]`、画面无构图/落地/可读性问题后再交付。
