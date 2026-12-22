# 造境台

Linux 本机运行的单关卡 3D 游戏工作台。前端和命令行使用同一个 Python 执行器、项目目录和 SQLite 费用账本。离线模式默认开启，使用本地规则和图像特征，不需要账号。

[桌面创作台](docs/workbench.png) · [手机布局](docs/workbench-mobile.png) · [方案编辑](docs/plan.png) · [内嵌试玩](docs/playtest.png)

## 在当前工作区启动

```bash
./run.sh
```

打开 [本地工作台](http://127.0.0.1:8741)。工作台和游戏分别监听回环地址的 8741、8742 端口。可传入 `--port 8751 --game-port 8752`。在设置里运行环境检查，回到创作台，选择示例或上传参考图，裁剪主体，描述玩法。生成方案后可以修改身份、机制、视角、目标、时间与操作说明。确认后自动制作。进入「试玩验收」点击播放，等起始画面出现后按空格或点击游戏画面开始，WASD 移动，拖动鼠标转向，滚轮缩放，R 重开。

载具用 W 加速，S 制动后倒车，A 和 D 转向，空格刹车。方向键也可驾驶。更换模型后若车头方向不对，可在对话里输入「把车头朝向改为 180 度」，无需重新生成模型。

**直接试玩示例**。解压 [星辉钥匙 Web ZIP](examples/key-web.zip)，在解压目录运行 `python3 -m http.server 8080 --bind 127.0.0.1`，访问 [本地示例](http://127.0.0.1:8080/)。从出生点向左前方寻找金色钥匙，靠近拾取，再前往对面发光的大门。用 Godot 4.4.1 导入 [源工程](examples/key-source.zip) 中的 project.godot 即可编辑。示例使用随附的原创本地 GLB 和参考图，可执行 `.venv/bin/python -m examples.build_demo` 离线重新生成。示例没有使用在线生成服务。

## 在新机器安装

环境为 Linux x86_64、Python 3.10 或以上、bubblewrap（需允许非特权用户命名空间）、Chromium 或 Chrome、curl 和 unzip。Godot 编辑器和 Web 模板锁定为 4.4.1 stable。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
# 如果系统没有 Chrome 或 Chromium
.venv/bin/python -m playwright install chromium
# 已有匹配编辑器和模板时可以跳过下载
./scripts/install-godot.sh
.venv/bin/python -m harness check
./run.sh
```

安装脚本校验固定的 SHA-512 后解压到项目的 .tools，首次下载约 1.27 GB。已有工具可设置 GODOT_BIN、GODOT_TEMPLATES（包含 web_nothreads_release.zip 的目录）和 CHROME_BIN。构建和启动验证缺少依赖时会留下错误记录，不自动关闭隔离。Web 目标需要 WebAssembly 和 WebGL 2，测试环境使用桌面 Chrome 155。部署时保持文件名和相对路径，服务器应为 .wasm 返回 application/wasm。参见 [Godot Web 导出文档](https://docs.godotengine.org/en/4.4/tutorials/export/exporting_for_web.html)。

## 费用和数据

- 离线模式支持收集、开锁、竞速和躲避。看图只计算色彩、占比等信息，语义通过文字和手动选择补充。缺少 GLB 时以参考图和程序几何生成可试玩代理，明确标为草稿。离线不会根据任意一句话创建全新机制。
- 在线模式使用 [OpenAI Chat Completions](https://platform.openai.com/docs/api-reference/chat/create) 和 [Meshy Image to 3D v2](https://docs.meshy.ai/en/api/v2/image-to-3d)。在设置中分别授权看图与规划、编程和建模，填入自己的密钥和项目默认限额。看图发送裁剪后的图片和描述，规划使用提取的特征和描述，编程接收方案、指令和规则接口说明，Meshy 接收裁剪图。新建时可单独改限额，清空某项即阻止相应服务的付费请求。
- 看图、规划和编程默认使用 gpt-4o，可更换兼容的模型。输入、输出价格按每百万 token 的美元数设置，应覆盖所选模型的最高适用单价。预留基于请求规模限制、图像余量和最大输出，返回用量按配置费率折算。多模型价格不同、优惠或缓存折扣可能造成与账单的差异。服务检查只验证本地依赖、凭据和非付费列表接口，不能保证模型权限或锁定单价。
- Meshy 使用 meshy-7.5 和 meshy-7 贴图。按 [定价表](https://docs.meshy.ai/en/api/pricing) 核实积分上界，默认报价 30 积分，项目限额没有预设数值。按 [任务回执](https://docs.meshy.ai/en/api/v2/tasks) 的 consumed_credits 对账。项目预算只覆盖本工作台请求。超额回执会暂停新增请求，核实价格后重新保存该项目限额。
- 关闭页面不影响执行器。停止会阻止下一次派发，已经提交的任务可能仍计费。Web 服务运行时每 30 秒对非运行项目中带任务 ID 的在途记录发起免费查询。CLI 也可以手动对账。回执不明且没有任务 ID 时需在供应商后台确认净额再手工入账。没有原结果的操作不能靠结算恢复输出。
- 当前服务授权和项目累计账本独立于版本。密钥以本机私有 SQLite 明文保存，设置页不回显。请使用个人系统账户，保护数据目录，不向外分享。切换回离线模式不会删除密钥，通过 CLI 设置文件将相应 key 字段设为 null 可清除。

## 命令行

```bash
source .venv/bin/activate
python -m harness create examples/key.png '拾取这把钥匙，打开出口的大门'
# 将上一条返回的项目 id 赋给 PID
python -m harness plan "$PID"
python -m harness confirm "$PID" --model examples/key.glb
python -m harness status "$PID"
python -m harness edit "$PID" '只把移速提高 20%'
python -m harness edit "$PID" '只换主体，保留地图' --image examples/key.png
python -m harness edit "$PID" '只重做动作，增加悬浮摆动'
python -m harness export "$PID"
python -m harness download "$PID" 1 web /tmp/zaojing-web.zip
python -m harness download "$PID" 1 source /tmp/zaojing-source.zip
python -m harness rollback "$PID" 1
```

普通确认省略 --model。已有本地 GLB 可通过离线确认复用。save 和 confirm 支持 --plan 指定方案 JSON。settings --file 接受私有 JSON 补丁，避免在命令行写密钥。其余命令通过 `python -m harness --help` 查看。恢复可用 resume、reconcile 或 resolve，冲突可整体选择 mine、ai 或 cancel。

## 项目、导出和恢复

默认根目录为 ~/.local/share/zaojingtai，可用 HARNESS_HOME 或全局 --root 指定专用私有目录。每个项目存于 projects 下，work 是可直接编辑的工程，runs 保存请求和改前快照，cache 保存原图及模型，versions 按版本保存独立源文件、Web 文件和 ZIP。地图布局在 map.gd，规则扩展在 rules.gd。模型按 GLB 二进制保存为 assets/subject_model.bin，由 Godot GLTFDocument 加载。

- 每个项目同一时刻允许一个制作任务。生成流程使用副本，发布前再比对文件指纹。外部手改和 AI 写入同一文件时先显示差异。恢复改前目录可用 `python -m harness restore_snapshot "$PID" RUN_ID`，RUN_ID 取版本记录中的 run。恢复工作目录后重新导出即可保存为新版本。
- 构建在 bubblewrap 中运行，隔离网络、用户目录和环境变量。预览使用独立来源和内容安全策略。只在工程内放置允许交付的游戏资产，工程会包含手动添加的受支持资源和脚本，未知文件格式不会自动纳入快照。自行编写的脚本和二进制请在分享前检查。
- 编程模型只可编写受限的逐帧 GDScript 规则。自定义规则导致导入失败时至多进行一次免费回退修复，修复后的降级版本标为草稿。动作采用程序运动和部件运动，未接入付费骨骼绑定或独立动作生成。要求独立骨骼能力的项目保留草稿。
- 系统只验证工程导入、主场景启动和浏览器首帧。启动信号比对版本号、机制和移速。模型相似度、玩法、难度与是否发布由创作者逐版判断。版本下载不以人工验收为前提。

## 测试

```bash
.venv/bin/python -m pip install pytest httpx
.venv/bin/python -m pytest -q
REAL_GODOT=1 .venv/bin/python -m pytest -q
node --check static/app.js
```

付费接口使用模拟响应。浏览器测试使用临时项目，检查裁剪、玩法预填、模型朝向和限额保存、项目库与设置，缺少 Chrome 或 Chromium 时跳过该项。启用 REAL_GODOT 后还会解压独立交付物、导入和启动工程，用真实 Chromium 加载 Web 版，并验证示例中的钥匙拾取、开门、重开和超时状态。详见 [验收记录](ACCEPTANCE.md)。

## 界面素材

创作台的水彩风景与纸张纹理取自 [Matsu Theme](https://github.com/mateusz-wierzbicki/matsu-theme)，作者 Matt Wierzbicki，随应用本地分发，见 [MIT 许可](static/assets/matsu-LICENSE.txt)。
