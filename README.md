# 造境台 Studio v2

> 面向 3D 游戏创作的 Agent 原生桌面工作室：用自然语言描述玩法，Agent 直接读写 Godot 4.4.1 工程、检索 CC0 3D 素材、调用 Meshy 生成自定义模型、在沙箱中构建并截图自检，右侧 3D 舞台即点即玩。

## 架构概览

- **Electron 桌面工作室**（`desktop/`）：Electron + React 19 + TypeScript + Vite + Tailwind CSS v4 + Radix UI + `prompt-kit` Agent 原语 + Three.js。克制暗色/亮色工作室风格，左侧可折叠项目栏，中间对话流（`ChainOfThought` / `Tool` / `TextShimmer` / `PitchApprovalCard` / `@asset` 输入框），右侧可拖拽工作台（3D 舞台 + 一键原生 Godot 试玩、资产与角色库 3D 检视器、工程文件与 Git Diff、构建日志）。Electron 主进程自动拉起 Python sidecar。
- **Python Tool-Use Harness**（`backend/`，FastAPI，默认 `127.0.0.1:8741`）：统一兼容 OpenAI-compatible（`/chat/completions`）与 Anthropic（`/v1/messages`）工具调用；通过 SSE 推送 `run_start`、`tool_start`、`tool_end`、`pitch_card`、`build_update`、`run_done` 等事件，支持内联方案修订、确认与随时停止。
- **6 个 Godot 4.4 领域技能**（`skills/`）：`godot44-webgl-craft`、`glb-asset-integration`、`game-feel-juice`、`archetype-adventure`、`archetype-driving`、`visual-qa-loop`，由 Agent 按需通过 `load_skill` 加载。
- **55 个精选 3D 角色与资产**（`assets_library/`）：包含 39 个 KayKit / Quaternius CC0 模型与 16 个精选二次元 VRM、风格化动画角色与热门萌宠/奶龙模型（统一自包含 `.glb` + 512×512 缩略图），支持按分类 / 主题 / 关键词搜索及 3D 旋转预览；用户上传与 Meshy 生成的模型自动沉淀进个人资产库跨项目复用。
- **5 套开箱即玩的 3D 示范游戏**（`templates/starters/`）：
  - **《消灭奶龙：全网保卫战》**（`nailong-defense`）：3D 肉鸽割草射击，屏蔽词激光 / 奥特光线 / 静音手雷 + 满屏物理击飞。
  - **《肚皮相扑：抽象萌宠擂台》**（`belly-sumo`）：奶龙、卡比兽、可达鸭、鲤鱼王、耿鬼在缩圈浮空冰面擂台上的物理大肚皮乱斗（支持 1–5 键切换萌宠）。
  - **《圣殿遗迹寻宝》**（`dungeon-knight`）：第三人称动作冒险，KayKit 骑士收集金币、躲避巡逻骷髅并开启祭坛宝箱。
  - **《都市巡警竞速》**（`city-drift`）：黄昏城市街机 3D 驾驶，加速/倒车/手刹漂移与发光检查点计时。
  - **《星际前哨柴犬大冒险》**（`space-outpost`）：低重力月球前哨平台跳跃探索，收集能量核登舰。

[桌面端首页](docs/studio-home.png) · [实时 3D 舞台](docs/studio-belly-sumo.png) · [Agent 轨迹与方案修订](docs/studio-agent-loop.png) · [55 项 3D 资产库](docs/studio-asset-library.png)
- **Git 检查点**：每个项目的 `work/` 自动初始化 Git 仓库，Agent 每次构建或手动修改都会生成版本提交；支持查看 Diff 与非破坏性回滚（回滚会生成新提交，历史永不丢失）。
- **多 3D 生成服务（可插拔）**（`backend/providers_3d.py`）：支持 **自部署腾讯混元 3D（Hunyuan3D-2 / 2.1 `api_server.py`，异步 `/send`+`/status` 与同步 `/generate` 自动回退，本地算力 0 积分）**、**Meshy v2**、**Tripo3D** 与 **自定义 HTTP 3D 端点（TRELLIS / ComfyUI / 网关）**，支持环境连通性探活，生成模型自动入库复用。
- **Godot 4.4.1 构建与视觉验证**（`backend/godot_builder.py`）：优先在 `bwrap` 沙箱中执行资源导入、首帧启动检查与单线程 Web 导出（隔离预览服务 `127.0.0.1:8742`），再用 Chromium 截图并检查控制台错误；沙箱不可用时自动回退为隔离 HOME 直接运行。

完整目录结构与 API 契约见 [ARCHITECTURE.md](ARCHITECTURE.md)。

## 快速开始

### 环境要求

- Python 3.10+（使用仓库内 `.venv`）
- Node.js 20+ 与 `pnpm`
- Godot 4.4.1 与单线程 Web 导出模板（运行 `./scripts/install-godot.sh` 安装到 `.tools/`）
- Chromium / Google Chrome（用于构建后的视觉验证与截图）

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
(cd desktop && pnpm install)
./scripts/install-godot.sh   # 若 .tools/godot 尚未安装
```

### 启动桌面工作室

```bash
./start.sh
```

启动脚本会：

1. `unset ELECTRON_RUN_AS_NODE`（避免在 Electron 系终端中被当作纯 Node 进程启动）；
2. 检查 `.venv/bin/python`，并在 `desktop/dist-electron/main.cjs` 缺失时自动执行 `cd desktop && pnpm run build`；
3. 默认以生产桌面模式启动（`cd desktop && unset ELECTRON_RUN_AS_NODE && pnpm start`），Electron 会自动拉起 Python sidecar（主服务 8741，预览服务 8742）。

```bash
./start.sh --dev           # 开发模式：Python 后端 + Vite + Electron 热更新
./start.sh --backend-only  # 仅启动 Python 后端，便于调试或浏览器访问 API
```

无沙箱环境（如容器）可使用 `STUDIO_NO_SANDBOX=1 ./start.sh`。数据默认保存在 `~/.local/share/zaojingtai-studio/`，可通过 `STUDIO_DATA_DIR` 覆盖；端口可通过 `STUDIO_PORT`、`STUDIO_PREVIEW_PORT` 覆盖。

## 配置 LLM 与 Meshy

在桌面端左侧边栏底部打开「设置」进行配置。设置保存在 `<数据目录>/settings.json`（文件权限 `0600`），API Key 不会通过任何接口回显，只返回 `has_llm_key` / `has_meshy_key` 状态。

- **LLM**：协议支持 `openai`（OpenAI 兼容，`/chat/completions`）、`anthropic`（`/v1/messages`）与 `mock`；填写 `base_url`、`api_key`、`model`。OpenAI 兼容服务只需将 `base_url` 指向对应的 `/v1` 地址。
- **Meshy**：填写 Meshy API Key，并设置 `meshy_limit_credits`（点数上限，留空或 `null` 表示不限）。每次生成前会检查项目已消耗点数，超额时直接拒绝并给出提示；生成台账保存在 `<数据目录>/meshy_ledger.json`。
- **离线 Mock**：设置 `STUDIO_MOCK_LLM=1` 与 `STUDIO_MOCK_MESHY=1` 后无需任何 API Key 即可跑通完整 Agent 流程（测试套件默认启用）。

## 运行测试与构建桌面端

```bash
.venv/bin/python -m pytest -q     # 运行全部自动化测试
.venv/bin/ruff check tests/       # 检查测试代码风格
(cd desktop && pnpm run build)    # 构建桌面端渲染进程与 Electron 主进程
```

`tests/test_godot_build.py` 会真实执行 Godot 4.4.1 导入、首帧启动、Web 导出与 Chromium 截图验证，仅在 `.tools/godot` 不存在时自动跳过；请先运行 `./scripts/install-godot.sh`。

## 素材库刷新与许可说明

内置素材清单为 `assets_library/catalog.json`（共 55 个自包含 `.glb` 模型）。需要更新或重新生成时：

```bash
.venv/bin/python scripts/fetch_assets.py                      # 拉取并校验 KayKit / Quaternius 的 CC0 GLB
.venv/bin/python scripts/import_local_characters.py           # 导入本地二次元 VRM / 萌宠 / 奶龙角色
.venv/bin/python scripts/render_thumbnails.py                 # 用 Playwright + Three.js 渲染 512×512 缩略图
```

完整来源与授权合规说明见 [assets_library/LICENSE-CC0.txt](assets_library/LICENSE-CC0.txt) 与 [assets_library/LICENSES.md](assets_library/LICENSES.md)（其中 KayKit / Quaternius 39 个模型及 Expressive Robot、千駄谷志乃、暗黑紫发少女为 CC0；宝可梦与奶龙模型仅限个人学习与非商用本地二创演示）。
