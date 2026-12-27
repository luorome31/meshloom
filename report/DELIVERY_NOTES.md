# Meshloom 课程项目报告交付核验说明

> 本文档为独立交付核验说明，不编译进入正式报告正文。

## 一、编译与排版验收结果

- **交付文件**：`report/main.pdf`（共 **11 页**，A4 `595.28 × 841.89 pt`，正文 10 页 + 附录与参考文献 1 页，体积约 `5.1 MB`）
- **一键复现编译**：在 `report/` 目录执行 `make`（调用 TeX Live 2026 `latexmk -xelatex`，`report/latexmkrc` 已固定 XeLaTeX + BibTeX 链路）；执行 `make figures` 可通过系统 `/usr/bin/python3` 重新生成所有统计图与脱敏截图（实时 3D 耗时均动态读取自各项目 `project.json`）。
- **编译器日志核验**：
  - 编译错误：**0**
  - Overfull 警告：**0**
  - Underfull `\hbox` 警告：**0**
  - 缺字警告（Missing character）：**0**
  - 未定义交叉引用/文献引用：**0**
  - 页眉高度警告（fancyhdr）：**0**
- **嵌入字体核验（`pdffonts report/main.pdf`）**：
  - 中文正文与加粗标题：`FandolSong-Regular`、`FandolSong-Bold`（全部嵌入）
  - 英文、数字与行内标识：`TeXGyreTermes-Regular`、`TeXGyreTermes-Bold`、`TeXGyreTermes-Italic`（Times 风格，全部嵌入）
  - 数学公式：`TeXGyreTermesMath-Regular`、`STIXGeneral-Regular`（全部嵌入）
  - 统计插图内嵌字体：`TimesNewRomanPSMT` / `Bold` / `Italic`（全部嵌入）
- **逐页视觉审查**：已通过 `pdftoppm -png -r 140 report/main.pdf` 转为 11 张图像并逐页目视复核，确认无文字溢出、无流程图连线遮字、图 3 双终端截图等高裁剪放大且全部用户名/主机名/内部路径/NFS 地址均已脱敏、图 5 2D/3D 影棚对照清晰统一、第 5.3 节列表完整不跨页拆分。

## 二、提交前待填个人信息提醒

请在提交前编辑以下两处占位符后执行 `cd report && make` 重新编译：

1. `report/config/metadata.tex`：替换 `\authorname`（`【待填：姓名】`）、`\studentid`（`【待填：学号】`）、`\teammembers`（`【待填：小组成员】`）。
2. `report/main.tex` 附录「表 6 课程项目小组成员分工与贡献表」：按实际组队情况填写成员姓名、学号、分工与贡献比例。

## 三、关键数据来源与证据核对

报告正文中所有数字、表格与统计图表均严格源自以下本地真实记录（无任何编造或估计值）：

1. **96 件离线批产 3D 资产台账**：`pipelines/manifests/batch_01..04*.json`、`pipelines/outputs/ref_images/*.png`、`pipelines/outputs/hunyuan3d/ledger.json`、`pipelines/outputs/hunyuan3d/models/*.glb`（计划 96 件、生成 96 件、去重成功率 100%、平均耗时 `85.1 s`、中位数 `85.1 s`、体积均值 `4.87 MB`）。
2. **本地资产库与个人 Vault**：`assets_library/catalog.json`（共 151 件内置 GLB = 96 件自建 `Hunyuan3D-2.1` + 55 件开源/演示模型，缩略图 151/151 齐全）、`.harness_data/demo_e2e/vault/catalog.json`（4 件实时生成 PBR 模型）。
3. **8 组实验工程与交互记录**：`.harness_data/demo_e2e/projects/<project_id>/project.json`、各项目 `work/` Git 历史、`pipelines/demos/raw/*_meta.json` 与 `*_timeline.json`（共 56 次 `build_and_verify`，50/56 单次通过，6/6 失败均在同轮自动修复，8/8 最终可运行；案例 5–8 客户端端到端实时 3D 耗时依次为 `100.4 s / 103.3 s / 100.3 s / 68.1 s`；案例 4 控制台告警为 76 条 / 152 行日志；单案例 Token 消耗 `1.19M–3.12M`，估算费用 `$0.38–$0.99`；96 件批产资产中 53 件实际导入并呈现于 8 组游戏场景）。
4. **源码核实**：`backend/agent.py`、`tools.py`、`providers_3d.py`、`godot_builder.py`、`git_store.py`、`assets.py`、`llm.py`、`templates/godot-base/scripts/asset_kit.gd`、`desktop/src/`。
5. **前期课程综述衔接**：`report/references/三维场景生成与Blender_Agent综述.pdf`（保持原文件不动）。

## 四、尚未验证或待补充测试范围说明

- 案例 8（《奶龙古堡大冒险》，`exp2d`）第三轮的“集满 5 点充能触发冲天金光觉醒与胜利横幅”在终版 `scripts/main.gd`（`v7 12bb59f`）中代码逻辑完整，但短时试玩中尚未打满 5/5 能量，报告表 2 已如实标为“代码已实现”，终局触发留待更长时间手玩复测。
- 离线批产 8 主题中的 `dark_fantasy`（12 件资产）已完成生成、校验与入库，但本轮 8 组演示游戏未选用该主题，故实际入场统计按实记为 53/96（覆盖 7 个主题）。
- 本项目未开展外部多用户对照实验，报告未推断一般用户主观满意度或相对手工开发的效率提升倍数。

## 五、报告案例编号与候选演示视频对应清单

| 报告编号 | 实验工程编号 | 对应工程与版本 | 精剪成片（`< 5 min`） | 1× 原录屏 | 报告对应位置 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **案例 8（图生 3D 主线）** | `exp2d_fantasy_nailong_i23d_live_hy3d` | `3add4daa` / `v7 12bb59f` | `pipelines/demos/exp2d_fantasy_nailong_i23d_live_hy3d.mp4` (`275.1s`) | `pipelines/demos/raw/exp2d_fantasy_nailong_i23d_live_hy3d_raw.webm` | 首页主图、第 2.2/3.2/4.1/5.1 节、图 1/3/6、表 2/3 |
| **案例 6（文生 3D）** | `exp2b_scifi_t23d_live_hy3d` | `6f84d4b4` / `v7 ad1b7f1` | `pipelines/demos/exp2b_scifi_t23d_live_hy3d.mp4` (`274.9s`) | `pipelines/demos/raw/exp2b_scifi_t23d_live_hy3d_raw.webm` | 第 4.2 节、图 7a/8、表 3 |
| **案例 3（纯本地库）** | `exp1c_chibi_party` | `a2f27d05` / `v9 9636a8c` | `pipelines/demos/exp1c_chibi_party.mp4` (`289.5s`) | `pipelines/demos/raw/exp1c_chibi_party_raw.webm` | 第 4.2 节、图 7b/8、表 3 |
| **案例 2（纯本地库）** | `exp1b_cyberpunk` | `71f0d091` / `v10 5d3154f` | `pipelines/demos/exp1b_cyberpunk.mp4` (`288.7s`) | `pipelines/demos/raw/exp1b_cyberpunk_raw.webm` | 第 4.2 节、图 7c/8、表 3 |
| 案例 7（文生 3D） | `exp2c_solarpunk_t23d_live_hy3d` | `15993d4f` / `v8 9aa9e44` | `pipelines/demos/exp2c_solarpunk_t23d_live_hy3d.mp4` (`285.4s`) | `pipelines/demos/raw/exp2c_solarpunk_t23d_live_hy3d_raw.webm` | 第 5.2 节、图 8、表 3 |
| 案例 4（纯本地库） | `exp1d_cozy_nailong_td` | `8463bd4f` / `v8 3ab43cd` | `pipelines/demos/exp1d_cozy_nailong_td.mp4` (`277.9s`) | `pipelines/demos/raw/exp1d_cozy_nailong_td_raw.webm` | 第 5.2/5.3 节、图 8、表 3 |
| 案例 5（图生 3D 初版） | `exp2a_fantasy_i23d_live_hy3d` | `296e72e0` / `v8 c94e68f` | `pipelines/demos/exp2a_fantasy_i23d_live_hy3d.mp4` (`275.0s`) | `pipelines/demos/raw/exp2a_fantasy_i23d_live_hy3d_raw.webm` | 第 2.4/5.3 节、图 8、表 3 |
| 案例 1（纯本地库） | `exp1a_steampunk` | `8613b027` / `v7 b74cfcc` | `pipelines/demos/exp1a_steampunk.mp4` (`285.0s`) | `pipelines/demos/raw/exp1a_steampunk_raw.webm` | 第 5.2 节、图 8、表 3 |
