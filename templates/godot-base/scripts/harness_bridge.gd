extends Node
## HarnessBridge — 自动加载单例（project.godot: [autoload] HarnessBridge="*res://scripts/harness_bridge.gd"）
##
## 对 Agent 的契约（不要删除本节点或 autoload 配置）：
## 1. 首帧渲染完成后自动打印一次 `HARNESS_READY <game_id>`（无头 / 原生 / WebGL 均有效）。
##    game_id 优先取 res://version.txt，其次 res://config.json 的 game_id/version，最后为 "dev"。
## 2. 在 Web 内嵌预览中，监听首次真实输入（pointerdown / keydown），
##    通过 JavaScriptBridge.eval 向父页面 postMessage 一次 `harness:play-input`。
## 3. 可选辅助：set_game_title(t) 修改窗口/网页标题；report_state(dict) 上报轻量运行状态
##    （打印 `HARNESS_STATE <json>` 并在 Web 上同步给父页面，建议仅在状态变化时调用）。

signal ready_emitted(id: String)
signal state_reported(state: Dictionary)

const READY_PREFIX := "HARNESS_READY "
const STATE_PREFIX := "HARNESS_STATE "
const PLAY_INPUT_MESSAGE := "harness:play-input"

var game_id: String = ""
var game_title: String = ""
var last_state: Dictionary = {}

var _ready_done: bool = false
var _input_notified: bool = false
var _js_input_callback: Variant = null


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	if game_id == "":
		game_id = _resolve_game_id()
	if game_title == "":
		game_title = str(ProjectSettings.get_setting("application/config/name", "3D Game"))
	_install_web_bridge()
	_emit_ready_when_rendered()


func _input(event: InputEvent) -> void:
	if _input_notified:
		return
	if event is InputEventKey:
		if (event as InputEventKey).pressed:
			_notify_parent_input()
	elif event is InputEventMouseButton:
		if (event as InputEventMouseButton).pressed:
			_notify_parent_input()
	elif event is InputEventScreenTouch:
		if (event as InputEventScreenTouch).pressed:
			_notify_parent_input()


## 可选：在首帧信号发出前改写 game_id（一般无需调用）。
func set_game_id(id: String) -> void:
	var cleaned := id.strip_edges()
	if cleaned != "":
		game_id = cleaned


## 可选：设置游戏标题（原生窗口标题 + Web 的 document.title）。
func set_game_title(t: String) -> void:
	game_title = t
	DisplayServer.window_set_title(t)
	if OS.has_feature("web"):
		_js_eval("document.title = %s;" % JSON.stringify(t))


## 可选：上报轻量运行状态，便于调试与 QA。
## 例：HarnessBridge.report_state({"state": "playing", "score": score})
func report_state(dict: Dictionary) -> void:
	last_state = dict.duplicate(true)
	print(STATE_PREFIX + JSON.stringify(last_state))
	state_reported.emit(last_state)
	if OS.has_feature("web"):
		var payload := JSON.stringify({"type": "harness:state", "state": last_state})
		_js_eval("window.parent && window.parent !== window && window.parent.postMessage(%s, '*');" % payload)


func is_input_notified() -> bool:
	return _input_notified


# ---------------------------------------------------------------- 内部实现


func _resolve_game_id() -> String:
	if FileAccess.file_exists("res://version.txt"):
		var f := FileAccess.open("res://version.txt", FileAccess.READ)
		if f != null:
			var v := f.get_as_text().strip_edges()
			if v != "":
				return v
	var cfg := _read_json("res://config.json")
	if not cfg.is_empty():
		var cid := str(cfg.get("game_id", cfg.get("version", ""))).strip_edges()
		if cid != "":
			return cid
	return "dev"


func _read_json(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		return {}
	var f := FileAccess.open(path, FileAccess.READ)
	if f == null:
		return {}
	var parsed: Variant = JSON.parse_string(f.get_as_text())
	if parsed is Dictionary:
		return parsed as Dictionary
	return {}


func _emit_ready_when_rendered() -> void:
	# 兜底：极端情况下（渲染信号异常）5 秒后仍保证输出一次。
	var fallback := get_tree().create_timer(5.0, true, false, true)
	fallback.timeout.connect(_print_ready)
	await get_tree().process_frame
	# 非无头环境等待首帧真正绘制完成；无头环境（--headless）没有绘制事件，直接继续。
	if DisplayServer.get_name() != "headless":
		await RenderingServer.frame_post_draw
	await get_tree().process_frame
	_print_ready()


func _print_ready() -> void:
	if _ready_done:
		return
	_ready_done = true
	if get_tree().current_scene == null:
		push_error("HarnessBridge: 没有正在运行的主场景，无法确认首帧。请检查 project.godot 的 run/main_scene。")
		return
	print(READY_PREFIX + game_id)
	ready_emitted.emit(game_id)


func _install_web_bridge() -> void:
	if not OS.has_feature("web"):
		return
	_js_input_callback = JavaScriptBridge.create_callback(_on_js_input)
	var window: Variant = JavaScriptBridge.get_interface("window")
	if window != null:
		window.__harnessBridgeInput = _js_input_callback
	# JS 侧监听：在 Godot 消费事件之前捕获 canvas 上的首次真实 pointerdown / keydown，
	# 同时把焦点还给 canvas，避免内嵌 iframe 中键盘无响应。
	_js_eval("""
(function () {
  if (window.__harnessBridgeInstalled) return;
  window.__harnessBridgeInstalled = true;
  var onInput = function (ev) {
    if (!ev || !ev.isTrusted) return;
    var t = ev.target;
    var isCanvas = !!(t && (t.id === 'canvas' || t.tagName === 'CANVAS'));
    if (ev.type === 'keydown' || isCanvas) {
      try { if (window.__harnessBridgeInput) window.__harnessBridgeInput(); } catch (e) {}
    }
    if (isCanvas && typeof t.focus === 'function') { try { t.focus(); } catch (e) {} }
  };
  window.addEventListener('pointerdown', onInput, true);
  window.addEventListener('keydown', onInput, true);
})();
""")


func _on_js_input(_args: Array) -> void:
	_notify_parent_input()


func _notify_parent_input() -> void:
	if _input_notified:
		return
	_input_notified = true
	if not OS.has_feature("web"):
		return
	_js_eval("window.parent && window.parent !== window && window.parent.postMessage('%s', '*');" % PLAY_INPUT_MESSAGE)


func _js_eval(code: String) -> void:
	if not OS.has_feature("web"):
		return
	JavaScriptBridge.eval(code, true)
