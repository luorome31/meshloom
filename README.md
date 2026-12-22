# 造境台 Studio v2

> 面向 3D 游戏创作的 Agent 原生桌面工作室：用自然语言描述玩法，Agent 直接读写 Godot 4.4.1 工程、检索 CC0 3D 素材、调用 Meshy 生成自定义模型、在沙箱中构建并截图自检，右侧 3D 舞台即点即玩。

## 架构概览

- **Electron 桌面工作室**（`desktop/`）：Electron + React 19 + TypeScript + Vite + Tailwind CSS v4 + Three.js。左侧项目列表与设置入口，中间对话流（`ToolTraceGroup` 工具轨迹、`PitchApprovalCard` 方案确认卡片、支持参考图与 `@asset` 的输入框），右侧可调整工作台（3D 舞台、素材与角色库、工程文件与 Git Diff、构建日志）。Electron 主进程会自动拉起 Python sidecar。
- **Python Tool-Use Harness**（`backend/`，FastAPI，默认 `127.0.0.1:8741`）：统一兼容 OpenAI-compatible（`/chat/completions`）与 Anthropic（`/v1/messages`）工具调用；通过 SSE 推送 `run_start`、`tool_start`、`tool_end`、`pitch_card`、`build_update`、`run_done` 等事件，支持方案确认、拒绝与随时停止。
- **6 个 Godot 4.4 领域技能**（`skills/`）：`godot44-webgl-craft`、`glb-asset-integration`、`game-feel-juice`、`archetype-adventure`、`archetype-driving`、`visual-qa-loop`，由 Agent 按需通过 `load_skill` 加载。
- **39 个 CC0 3D 素材**（`assets_library/`）：来自 KayKit 与 Quaternius 的自包含 `.glb` 模型及统一 512×512 影棚缩略图，支持按分类 / 主题 / 关键词 / 来源搜索；用户上传与 Meshy 生成的模型会进入用户素材库（User Vault），可跨项目复用。
- **Git 检查点**：每个项目的 `work/` 自动初始化 Git 仓库，Agent 每次构建或手动修改都会生成版本提交；支持查看 Diff 与非破坏性回滚（回滚会生成新提交，历史永不丢失）。
- **Meshy v2**：支持 Image-to-3D 与 Text-to-3D 生成自定义模型，带本地点数台账与额度上限；未配置 Key 或设置 `STUDIO_MOCK_MESHY=1` 时自动使用离线 Mock。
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

## 素材库刷新与 CC0 署名

内置素材清单为 `assets_library/catalog.json`（共 39 个模型）。需要更新或重新生成时：

```bash
.venv/bin/python scripts/fetch_assets.py                      # 拉取并校验 KayKit / Quaternius 的 CC0 GLB，重建 catalog.json
.venv/bin/python scripts/fetch_assets.py --force              # 强制重新下载全部素材
.venv/bin/python scripts/render_thumbnails.py                 # 用 Playwright + Three.js 重新渲染 512×512 缩略图
.venv/bin/python scripts/render_thumbnails.py --ids knight mage  # 仅渲染指定素材
```

所有内置模型均以 **CC0 1.0 Universal** 公共领域许可发布，完整来源与署名见 `assets_library/LICENSE-CC0.txt`：

- **KayKit**（Kay Lousberg，<https://kaylousberg.itch.io/>）：Adventures、Skeletons、Dungeon Remastered、Space Base Bits、City Builder Bits。
- **Quaternius**（<https://quaternius.com/>）：Animals、Mech、Spaceships、Simple Nature、Platformer Game。

CC0 不要求署名，我们仍在此致谢原作者。用户上传与 Meshy 生成的模型保存在本地用户素材库中，遵循各自的授权。
