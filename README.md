<p align="center">
  <img src="./assets/readme/hero.svg" width="100%" alt="Meshloom：面向 3D 游戏创作的智能体工作室，用中文描述玩法或上传参考图，由 Agent 自动编写 Godot 4.4 工程、生成 3D 模型、构建自检并在右侧舞台即点即玩。">
</p>

<p align="center">
  <a href="#所见即所玩">实机作品</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#核心能力与-3d-资产管线">3D 资产管线</a> ·
  <a href="./ARCHITECTURE.md">架构与 API 契约</a> ·
  <a href="./report/main.pdf">项目报告 PDF</a>
</p>

<p align="center">
  <img src="./assets/readme/studio-proof.png" width="100%" alt="Meshloom 桌面工作室同屏实机画面：左侧为项目列表与自然语言对话流，右侧为 Godot 4.4 实时导出的 3D WebGL 游戏《奶龙古堡大冒险》v7 版本。">
</p>

**Meshloom** 是一个本地运行的 Agent 原生 3D 游戏创作工作室。不需要先学会建模、材质校准或 Godot 引擎配置——用中文描述想做的玩法，或者拖入一张参考图，智能体就会自己挑素材、写场景与脚本、在沙箱里编译导出并看首帧截图调画面，完成后直接在右侧 3D 舞台开玩。

<a id="所见即所玩"></a>

<p align="center">
  <img src="./assets/readme/section-showcase.svg" width="100%" alt="01 所见即所玩：三轮迭代与跨品类实机作品">
</p>

<p align="center">
  <img src="./assets/readme/showcase-games.png" width="100%" alt="上行展示《奶龙古堡大冒险》三轮局部迭代演化（从初版原型到实时图生金晶巨龙圣像再到战斗充能联动），下行展示太空肉鸽割草、糖果岛物理乱斗、赛博摩托漂移竞速与 Vault 3D 检视器实机画面。">
</p>

- **可验证的多轮局部修改**：试玩之后直接提反馈（换光照、加机制、接入刚生成的 3D 神器），Agent 优先通过局部补丁改写已有工程，不重写无关代码；每次成功构建自动落盘 Git 检查点，随时一键非破坏回退。
- **跨玩法稳定跑通**：在涵盖动作夺宝、肉鸽割草、物理派对、街机漂移竞速、策略塔防与平台跳跃的 8 组三轮测试中（使用半结构化提示词），56 次自动构建单次通过率 **89.3%（50/56）**，6 次报错均在同轮自动修通，8 组最终全部导出可玩的 1280×720 WebGL 3D 原型。
- **看见画面再交付**：构建通过后会用无头浏览器截取首帧画面回传给多模态模型自检，自动修正过曝、雾气发闷、主体对比度不足等静态视觉问题。

<p align="center">
  <img src="./assets/readme/workflow.svg" width="100%" alt="Meshloom 四步创作闭环：描述玩法或贴参考图、智能体检索资产并推送方案审批、获批后编写 Godot 脚本或实时生成 3D 模型、沙箱构建导出并回传首帧截图自检。">
</p>

<a id="快速开始"></a>

<p align="center">
  <img src="./assets/readme/section-quickstart.svg" width="100%" alt="02 三步启动本地 3D 创作工作室">
</p>

> **前置环境**：Python 3.10+、Node.js 20+（`pnpm`）以及本地 Chromium / Chrome（用于首帧截图自检）。

### 1. 安装依赖与 Godot 4.4.1

```bash
git clone https://github.com/luorome31/meshloom.git
cd meshloom

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
(cd desktop && pnpm install)
./scripts/install-godot.sh
```

### 2. 启动桌面工作室

```bash
./start.sh
```

启动后会自动拉起本地 Python 后端与 Electron 桌面端。若在无沙箱容器环境运行，可加上 `STUDIO_NO_SANDBOX=1 ./start.sh`；开发调试热更新使用 `./start.sh --dev`。

### 3. 配置模型并开始第一局创作

点击左下角 **设置**，填入任意兼容 OpenAI（`/chat/completions`）或 Anthropic（`/v1/messages`）协议的多模态大语言模型（本地配置保存在 `<数据目录>/settings.json`，权限 `0600`，接口不回显密钥）。如果只需先体验完整流程而不连线上 API，可用离线模式启动：

```bash
STUDIO_MOCK_LLM=1 STUDIO_MOCK_MESHY=1 ./start.sh
```

新建项目后，直接像这样和 Agent 对话即可：

- **从零搭建原型**：`帮我做一个第三人称 3D 古堡动作夺宝游戏，用奶龙当主角，按空格旋风冲撞击退巡逻石傀儡，沿路收集回血药水和皇家圣杯。`
- **贴参考图现场生 3D 神器**：拖入一张白底参考图，发送 `用这张参考图实时生成带 PBR 材质的 3D 金晶巨龙圣像，悬浮在中央祭坛上方 2.5 米，保留原来的广场和战斗逻辑。`
- **继续局部迭代**：`把整体光照调成通透温暖的奇幻晨光，击倒石傀儡或拾取圣杯时向巨龙圣像注入充能光束，集满 5 次触发觉醒胜利横幅。`

<a id="核心能力与-3d-资产管线"></a>

<p align="center">
  <img src="./assets/readme/section-capabilities.svg" width="100%" alt="03 核心能力、内置资产库与实时 3D 管线">
</p>

<p align="center">
  <img src="./assets/readme/asset-pipeline-proof.png" width="100%" alt="内置 151 件资产中 4 件代表性 Hunyuan3D-2.1 资产的 2D 参考图与 3D PBR 渲染实景对照：城堡石拱门、蒸汽扳手战斧、月球漫游车与棉花糖小恐龙。">
</p>

### 151 件内置 3D 资产 + 实时按需生成

- **开箱即用资产库（`assets_library/`）**：收录 **151 件**自包含 `.glb` 模型与缩略图，包含 **96 件**由自部署双卡 Hunyuan3D-2.1 批产的 8 主题 PBR 资产（中世纪奇幻、暗黑奇幻、太空科幻、赛博朋克、蒸汽朋克、太阳朋克、治愈田园、Q 版潮玩）与 **55 件**开源/演示角色道具（KayKit、Quaternius、VRM 与萌宠角色）。
- **可插拔实时 3D 服务**：需要库里没有的核心地标或主角神器时，交互内直接触发图生 3D 或文生 3D，产物自动归档进个人 **Vault** 跨项目复用。支持 **自部署腾讯混元 3D（Hunyuan3D-2 / 2.1，本地算力 0 积分）**、**Meshy v2**、**Tripo3D** 与自定义 HTTP 端点；实时生成前设有代码级方案审批门控，避免误触浪费算力或积分。
- **开箱防穿模与 3C 动效模板（`AssetKit`）**：自动归一化模型高度与贴地原点，按包围盒生成静态建筑碰撞体避免穿模，并为无骨骼萌宠或 AI 生成角色提供程序化弹性步态、挤压拉伸与贴地投影。

### 5 套内置示范游戏（一键预览或二次改造）

打开工作室可直接体验以下内置示范项目，也可以在任意一套基础上继续用自然语言改玩法：

- **《消灭奶龙：全网保卫战》** — 3D 肉鸽割草射击，屏蔽词激光与物理击飞。
- **《肚皮相扑：抽象萌宠擂台》** — 缩圈浮空冰面上的多萌宠物理碰撞乱斗（1–5 键切换角色）。
- **《圣殿遗迹寻宝》** — 第三人称动作冒险，收集金币、躲避巡逻骷髅并开启祭坛宝箱。
- **《都市巡警竞速》** — 黄昏城市 3D 街机漂移驾驶与检查点计时。
- **《星际前哨柴犬大冒险》** — 低重力月球前哨平台跳跃探索。

---

## 更多文档与许可

- 系统模块拆分、API 契约与目录说明见 [ARCHITECTURE.md](./ARCHITECTURE.md)
- 完整设计实现、96 资产统计与 8 组案例实测评估见课程报告 [report/main.pdf](./report/main.pdf)
- 资产来源与授权边界见 [assets_library/LICENSE-CC0.txt](./assets_library/LICENSE-CC0.txt) 与 [assets_library/LICENSES.md](./assets_library/LICENSES.md)（其中 KayKit / Quaternius 等开源素材为 CC0；96 件 Hunyuan3D-2.1 批产资产与萌宠/奶龙演示模型遵循非商用许可，仅限个人学习与非商业演示）
