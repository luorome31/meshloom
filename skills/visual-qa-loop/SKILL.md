---
name: visual-qa-loop
description: 每次调用 build_and_verify 之后的必做自检流程：读懂构建结果与日志、错误分诊表、1280×720 截图审查清单（构图/主体落地/光照对比/HUD 可读性）、按优先级精准修复与交付说明模板。
---

# 视觉 QA 自检循环

`build_and_verify` 返回 `ok=true` 只代表“能跑”，不代表“好玩、好看”。**每次构建后都要按本流程检查日志与截图，修到满意再交付。**

## 1. 读懂 `build_and_verify` 的返回

| 字段 | 含义 | 关注点 |
| --- | --- | --- |
| `ok` | 全链路通过（导入 + 启动 + Web 导出 + 浏览器验证 + 无错误） | 必须为 `true` 才能交付 |
| `imported` | Godot `--headless --import` 成功且日志无 `ERROR:` | 失败时看 `errors` |
| `started` | 无头启动 10 帧内打印了 `HARNESS_READY` 且无错误 | 失败说明主场景没起来或 `_ready` 抛错 |
| `web_ready` | Web 导出成功且 Chromium 中 canvas 可见、控制台无错误 | 截图仅在此步之后生成 |
| `errors` | 去重后的错误列表（最多 20 条） | 逐条对照第 2 节分诊 |
| `version` / `preview_url` / `screenshot_url` / `screenshot_path` | 本次提交版本、可试玩地址、1280×720 截图 | 用 `screenshot_path` 看图（或由界面展示的截图） |
| `log` | 构建日志末尾 4000 字符 | 搜索 `SCRIPT ERROR`、`ERROR:`、`WARNING:`、`HARNESS_` |

工具会提交 Git 版本并截图（首帧就绪后约 400ms，1280×720）。**每次编辑 Godot 文件后都必须重新调用 `build_and_verify`。**

## 2. 错误分诊表

| 报错 / 现象 | 根因 | 修复 |
| --- | --- | --- |
| `Parse Error: Expected indentation...` / `Unindent...` / `Used space character for indentation` | GDScript 混用 Tab 与空格，或缩进层级不齐 | 统一用 Tab 重写出错函数；不要用空格对齐 |
| `Parse Error: Identifier "xxx" not declared` | 变量/函数未定义、拼写错误、用了不存在的 API | 补声明；`AssetKit`、`HarnessBridge` 是全局可用的；核对 Godot 4.4 属性名 |
| `Parse Error: Cannot infer the type of "xxx" variable` | `:=` 右侧类型不明确（如从 `Array`/`Dictionary` 取值） | 写显式类型：`var p: Vector3 = item["pos"]`、`var s: String = str(v)` |
| `Invalid call. Nonexistent function 'xxx' in base 'Nil'` | 模型加载返回 `null` 或 `get_node` 路径/节点名不对 | `AssetKit.load_glb(...)` 后判空并回退；节点引用用成员变量，不靠字符串路径 |
| `Invalid access to property or key 'xxx' on a base object of type 'Nil'` | `_ready` 构建顺序问题（先用了后创建） | 调整顺序：env → level → player → pickups → enemies → gate → camera → audio → hud；引用前判空 |
| `主场景未报告 HARNESS_READY（首帧未就绪）` | `_ready()` 中途报错中断、死循环、在 `_ready` 里 `await` 长计时器，或删了 `HarnessBridge` autoload | 保留 `project.godot` 的 `[autoload] HarnessBridge=...`；修复 `_ready` 中的报错；重活放 `_process`；不要自己再 print `HARNESS_READY` |
| `工程导入失败`，且 `errors` 里只有 `ERROR: Parameter "t" is null.`（`texture_storage.h` 无头 dummy 渲染器） | Godot 4.4.1 无头导入带贴图 GLB 的引擎级日志，并非工程错误 | 若同时有其它 `ERROR`（如脚本解析错误、缺文件）先修那些；只有这一条时工程侧无需改动 |
| `Failed loading resource: res://assets/models/xxx.glb` | 没有先 `import_asset`，或文件名/大小写与返回的 `path` 不一致 | 重新 `import_asset(asset_id=...)` 并使用返回的 `res://assets/models/<id>.glb` |
| `Web 导出失败（缺少 index.wasm / index.pck）` / `export_presets.cfg` 报错 | 改坏了导出预设（预设名必须是 `Web`、`thread_support=false`） | 恢复模板的 `export_presets.cfg` |
| 浏览器验证失败：`SCRIPT ERROR` / `ERROR:` / 一直加载 | WebGL 不支持的节点或特性、首帧异常、超大资源 | 对照 `godot44-webgl-craft` 红线；看 `log` 中 Chromium 报错；不要在 `_ready` 里写死循环 |
| 截图黑屏 / 只有 HUD / 只有天空 | 相机未 `current = true`、相机在几何体内部或朝向错误、环境/灯光未创建 | 检查 `cam.current = true`；`_ready` 末尾 `cam.look_at(...)`；用 `AssetKit.setup_stylized_environment` |
| 角色/车辆倒着走、横着走 | `yaw_deg` 与转向公式的“前”约定不一致 | 见 `glb-asset-integration` 第 4 节：`atan2(dir.x, dir.z)` 配 `yaw_deg = 0`；`look_at`/`-Z` 配 `yaw_deg = 180` |
| 主体悬空 / 陷地 / 过大过小 | 直接用 `load().instantiate()` 没有归一化 | 改用 `AssetKit.load_glb(path, target_height, yaw_deg)` |
| 中文变成方块 `□□` / 乱码 | HUD 没有设置中文字体 | 给 HUD 根 `Control` 设置 `theme.default_font = load("res://assets/fonts/cjk.ttf")`；避免生僻字/emoji |
| 画面发白、发灰、地面过亮 | 用了 `AMBIENT_SOURCE_SKY`、哑光材质 `metallic_specular` 过高、地面颜色太浅 | 环境用 `AssetKit.setup_stylized_environment`；哑光材质 `metallic_specular = 0.15~0.25`；地面用中等偏深色 |
| 场景边缘露出空洞 / 默认深灰背景 | 地面太小或没建环境 | 外圈 `PlaneMesh` 160×160 + `AssetKit.setup_stylized_environment` |
| 物体没有影子 / 阴影斑纹条纹 | 阴影未开、`shadow_normal_bias` 太小 | `AssetKit.load_glb` 已开阴影；环境已配 `shadow_bias = 0.08`、`shadow_normal_bias = 2.2` |
| 按键没反应（Web 预览） | 依赖了 `InputEvent` 单次事件却没处理焦点；用了文本输入/鼠标捕获 | 持续按键用 `Input.is_key_pressed(...)` 轮询；单次触发放 `_unhandled_input` 并过滤 `echo`；不要用 `MOUSE_MODE_CAPTURED` / `LineEdit` |

## 3. 截图审查清单（1280×720，逐项打勾）

先整体看一眼：“如果我是玩家，第一眼想不想玩？知不知道要干什么？” 再逐项检查：

### A. 构图与相机
- [ ] 主角/车辆在画面中央或下中黄金位置，占画面高度约 **20%–45%**，不贴边、不被裁切。
- [ ] 地平线不在画面正中（约在 1/3 或 2/3 处）；天空与地面比例舒适。
- [ ] 相机没有穿墙、穿地、被树/柱/建筑挡住主体；主体前方视野开阔（能看到目标/赛道/下一个检查点）。
- [ ] 主体朝向有表现力：冒险角色露出 3/4 正面或侧前方（不是大背影）；赛车露出车尾且车头指向赛道。
- [ ] `READY`/开局状态没有大弹窗遮住主体（或弹窗本身排版精致、可读）。

### B. 主体可见性与落地
- [ ] 主体完整可见，**脚/轮子/底盘贴地**（不悬空、不陷入地面）。
- [ ] 主体比例合理：门高约 2.8m、角色 1.7m、宝箱 1m、金币 0.5m、车长 3.1m，彼此不违和。
- [ ] 使用的是精选 GLB 模型（不是清一色纯色方块/胶囊），阴影正常投射。
- [ ] 没有穿模/重叠（收集物不嵌进障碍物、敌人不站在墙里、树不压住出生点）。
- [ ] 目标物（收集物/钥匙/检查点/终点）在画面中**一眼可辨**：有自发光或强对比色，不被遮挡。

### C. 光照与对比
- [ ] 画面不惨白、不死黑：主体与地面有明暗层次，背光面仍可辨认。
- [ ] 有方向明确的柔和投影（角色/树/道具脚下有影子）。
- [ ] 天空是漂亮的渐变 ProceduralSky（不是默认纯色/纯灰），远处有轻微雾感/纵深。
- [ ] 主体颜色与地面/背景有对比（主体不“糊”在背景里）。

### D. HUD 与文字可读性
- [ ] 中文全部正常显示（无 `□` 方块、无裁切、无省略号截断）。
- [ ] 字号足够：正文 ≥ 14px、主数字 ≥ 20px、标题 ≥ 26px；与背景对比清晰。
- [ ] HUD 胶囊/面板不遮挡主体与关键目标物；布局在左上/右上/左下/右下，留边距 20–24px。
- [ ] 显示了当前目标/进度、真实操作键位提示、`R 重新开始`。
- [ ] 结算/开始界面文字与按钮对齐、不溢出面板。

### E. 场景完整度与玩法可读性
- [ ] 画面内看不到世界边缘之外的空洞；边界墙/树/岩石完整围合。
- [ ] 场景不空旷也不杂乱：有 3–5 个地标/装饰物形成层次，障碍物不堵死主路径。
- [ ] 玩家能一眼看出“从哪出发、去哪、目标是什么、危险是什么”。
- [ ] 没有明显 z-fighting 闪烁条纹、漂浮装饰、埋进地面的物件。

## 4. 修复循环规则

1. **优先级**：编译/运行错误 → 黑屏/相机 → 主体朝向/落地/比例 → 光照与对比 → HUD 可读性 → 场景细节与打磨。
2. **一轮只解决一类根因**：用 `patch_project_file` 精准改（或 `write_project_file` 重写单个函数/段落），不要动辄整文件重写。
3. 改完**立刻**再调用 `build_and_verify`，对照上一轮截图确认问题消失且没有引入新问题。
4. **最多自动修复 3 轮**；每轮结束记录“改了什么 → 结果如何”。若连续两轮同一问题未解决，换方案（例如换素材、换相机参数、简化几何体）而不是继续微调同一个数字。
5. 视觉细节建议：用 `HarnessBridge.report_state({"state": state, "score": score})` 在状态变化时上报，构建日志会打印 `HARNESS_STATE {...}`，可用于确认逻辑确实在运行（不要每帧调用）。
6. 不要在“只是小问题”时跳过验证——任何 `.gd` / `.tscn` / `project.godot` 修改都需要一次 `build_and_verify`。

## 5. 交付前最终检查（DoD）

- [ ] 最近一次 `build_and_verify` 返回 `ok=true`、`errors=[]`、`web_ready=true`。
- [ ] 最新截图通过第 3 节全部必选项（构图、主体落地、光照对比、HUD 可读性）。
- [ ] 核心循环完整：开始 → 移动/操作 → 达成/失败条件 → 结算 → `R` 重开。
- [ ] 操作提示与代码中的真实键位一致。
- [ ] 没有遗留调试文字（如 `TODO`、未完成占位按钮、测试方块）。

## 6. 给用户的交付说明模板（简洁中文）

```markdown
已完成《<游戏标题>》v<version>，构建与 Web 预览验证通过（Godot 4.4.1 / WebGL2）。

**玩法**：<一句话目标与胜负条件>
**操作**：<WASD/方向键 移动> · <空格 …> · <鼠标拖动 …> · <R 重新开始>
**画面**：<主角素材与场景主题>，<HUD 显示内容>
**验证**：导入/启动/Web 导出无报错，首帧截图检查通过（构图、主体落地、光照、中文 HUD 均正常）。

点击预览即可试玩；想调整手感、难度、素材或新增机制，直接告诉我。
```
