#!/usr/bin/env python3
"""Import the 16 curated local 3D character assets into ``assets_library/``.

Idempotent: re-running replaces the imported entries in-place (matched by id)
while leaving every existing KayKit / Quaternius catalog entry untouched.

For each source model it:
  * validates the GLB v2 header (VRM files are glTF 2.0 binary under the hood)
    and copies it to ``assets_library/models/<id>.glb``;
  * parses the JSON chunk to extract real animation names, world-space
    dimensions (node transforms applied) and file size;
  * normalizes the preview image to a crisp 512x512 RGB PNG on a dark studio
    background at ``assets_library/thumbnails/<id>.png``;
  * merges a rich bilingual catalog entry into ``assets_library/catalog.json``;
  * writes ``assets_library/LICENSES.md`` with attribution / non-commercial
    notices and verifies every catalog asset on disk.

Usage:
    .venv/bin/python scripts/import_local_characters.py
    .venv/bin/python scripts/import_local_characters.py --source /path/to/pack
"""
from __future__ import annotations

import argparse
import json
import math
import os
import struct
import sys
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageStat

ROOT = Path(__file__).resolve().parent.parent
LIB_DIR = ROOT / "assets_library"
CATALOG_PATH = LIB_DIR / "catalog.json"
MODELS_DIR = LIB_DIR / "models"
THUMBS_DIR = LIB_DIR / "thumbnails"
DEFAULT_SOURCE = Path("/home/luorome/Documents/godot-character-assets")

GLB_MAGIC = b"glTF"
JSON_CHUNK_TYPE = 0x4E4F534A
THUMB_SIZE = 512
STUDIO_BG = (16, 18, 23)

# Canonical order: featured anime VRM avatars, meme/classic pets, animated heroes.
CHARACTERS: list[dict[str, Any]] = [
    {
        "src": "01_anime_vrm/01_godette_godot_chan.vrm",
        "id": "godette",
        "name": "Godette (Godot-chan)",
        "zh_name": "Godot 娘",
        "theme": "anime",
        "source": "vrm-community",
        "license": "CC-BY-4.0",
        "author": "SirRichard94 / V-Sekai godot-vrm",
        "tags": ["Godot娘", "godette", "godot-chan", "看板娘", "引擎吉祥物", "VRM", "二次元", "anime", "character"],
        "description": "Godot 引擎社区吉祥物 Godot 娘（Godette）VRM 模型，体积仅约 577 KB，带标准人形骨骼、17 个表情与头发弹簧骨，加载极快，适合做引擎演示向导 NPC 与轻量二次元主角。",
    },
    {
        "src": "01_anime_vrm/02_alicia_solid.vrm",
        "id": "alicia_solid",
        "name": "Alicia Solid",
        "zh_name": "立体娘 Alicia",
        "theme": "anime",
        "source": "vrm-community",
        "license": "DWANGO Niconi Solid License",
        "author": "DWANGO / NicoNico",
        "tags": ["立体娘", "Alicia Solid", "alicia", "ニコニ立体", "虚拟偶像", "VRM", "二次元", "anime", "character"],
        "description": "NicoNico 经典立体娘 Alicia Solid VRM 角色，约 3.2 万三角面、272 根骨骼、17 个表情与丰富 Morph Target，是二次元卡通渲染、VTuber 驱动与舞蹈展示的标准测试角色。",
    },
    {
        "src": "01_anime_vrm/03_seed_san.vrm",
        "id": "seed_san",
        "name": "Seed-san",
        "zh_name": "机械臂少女 Seed-san",
        "theme": "sci-fi",
        "source": "vrm-community",
        "license": "VRM Public License 1.0",
        "author": "VirtualCast / VRM Consortium",
        "tags": ["机械臂少女", "Seed-san", "seed_san", "VRM 1.0", "科幻", "机械臂", "VRM", "二次元", "sci-fi", "anime", "character"],
        "description": "VRM 官方规范的 VRM 1.0 示例角色 Seed-san，自带科幻辅助机械臂与约束节点、弹簧骨，约 4.5 万三角面、132 根骨骼、18 个表情，适合展示科幻二次元风格与新版 VRM 特性。",
    },
    {
        "src": "01_anime_vrm/04_yui_ai_companion.vrm",
        "id": "yui_companion",
        "name": "Yui AI Companion",
        "zh_name": "二次元伴侣 Yui",
        "theme": "anime",
        "source": "vrm-community",
        "license": "VRoid License (Permissive)",
        "author": "yw0nam / VRoid AvatarSample_A",
        "tags": ["Yui", "yui", "AI伴侣", "桌宠", "虚拟助手", "VRoid", "AvatarSample_A", "二次元", "anime", "character"],
        "description": "现代日系休闲风 AI 伴侣少女 Yui（基于 VRoid 官方 AvatarSample_A），约 2.9 万三角面、273 根骨骼、14 组表情与 10 组弹簧骨，适合做 AI 桌宠、语音对话虚拟助手与校园风主角。",
    },
    {
        "src": "01_anime_vrm/05_vroid_52blendshapes_girl.vrm",
        "id": "vroid_52blendshapes",
        "name": "VRoid 52 Blendshapes Girl",
        "zh_name": "面捕表情少女",
        "theme": "anime",
        "source": "vrm-community",
        "license": "Free Use (Author Permission)",
        "author": "hinzka / 52blendshapes-for-VRoid-face",
        "tags": ["面捕", "52 blendshapes", "ARKit", "PerfectSync", "口型同步", "LipSync", "VRoid", "二次元", "anime", "character"],
        "description": "内置完整 ARKit 52 个 PerfectSync 面捕表情与辅助口型的面捕表情少女（共 70 个 BlendShape 组、1116 个 Morph Target），约 3.3 万三角面、354 根骨骼，适合 AI 语音口型同步与摄像头面捕互动。",
    },
    {
        "src": "01_anime_vrm/06_sendagaya_shino.vrm",
        "id": "sendagaya_shino",
        "name": "Sendagaya Shino",
        "zh_name": "千駄谷志乃",
        "theme": "anime",
        "source": "vrm-community",
        "license": "CC0-1.0",
        "author": "VRoid / madjin vrm-samples",
        "tags": ["千駄谷志乃", "Sendagaya Shino", "shino", "VRoid", "CC0", "学院风", "二次元", "anime", "character"],
        "description": "VRoid 官方纯 CC0 学院风少女千駄谷志乃，约 3.1 万三角面、444 根骨骼、15 个表情与 17 组弹簧骨，零版权负担，适合作为开源项目与商业原型中可自由换装的基础女角色。",
    },
    {
        "src": "01_anime_vrm/07_darkness_shibu.vrm",
        "id": "darkness_shibu",
        "name": "Darkness Shibu",
        "zh_name": "暗黑紫发少女",
        "theme": "anime",
        "source": "vrm-community",
        "license": "CC0-1.0",
        "author": "VRoid / madjin vrm-samples",
        "tags": ["暗黑紫发少女", "Darkness Shibu", "shibu", "VRoid", "CC0", "哥特", "赛博", "二次元", "anime", "character"],
        "description": "VRoid 官方纯 CC0 暗黑赛博/哥特风紫发少女，约 3.4 万三角面、447 根骨骼、15 个表情与 17 组弹簧骨，适合做动作 RPG 主角、反派 NPC 与暗黑题材剧情角色。",
    },
    {
        "src": "02_game_anime_glb/08_pikachu.glb",
        "id": "pikachu",
        "name": "Pikachu",
        "zh_name": "皮卡丘",
        "theme": "meme",
        "source": "meme-collection",
        "license": "Non-Commercial / Personal Demo",
        "author": "Pokemon-3D-api community (Nintendo / The Pokémon Company IP)",
        "tags": ["皮卡丘", "pikachu", "宝可梦", "pokemon", "十万伏特", "电击", "萌宠", "meme", "character"],
        "description": "经典萌宠皮卡丘低模 GLB，约 4.5k 三角面、45 根骨骼，自带 1 条「Impactrueno」十万伏特技能动画，适合做技能特效测试与宠物跟随演示（仅限个人非商用）。",
    },
    {
        "src": "02_game_anime_glb/09_dragonite.glb",
        "id": "dragonite",
        "name": "Dragonite",
        "zh_name": "快龙",
        "theme": "meme",
        "source": "meme-collection",
        "license": "Non-Commercial / Personal Demo",
        "author": "Mariokart07 / Pokemon-3D-api (Nintendo / The Pokémon Company IP)",
        "tags": ["快龙", "dragonite", "宝可梦", "pokemon", "黄胖萌龙", "62 动画", "萌宠", "meme", "character"],
        "description": "圆润讨喜的黄色大胖龙快龙，约 5.7k 三角面、80 根骨骼，内置 62 条完整游戏动画（待机、走跑跳、睡觉、吃东西、咆哮、攻击、受击、倒地），可直接搭建第三人称跑酷与宠物养成 Demo（仅限个人非商用）。",
    },
    {
        "src": "02_game_anime_glb/10_magikarp.glb",
        "id": "magikarp",
        "name": "Magikarp",
        "zh_name": "鲤鱼王",
        "theme": "meme",
        "source": "meme-collection",
        "license": "Non-Commercial / Personal Demo",
        "author": "Pokemon-3D-api community (Nintendo / The Pokémon Company IP)",
        "tags": ["鲤鱼王", "magikarp", "宝可梦", "pokemon", "咸鱼", "大肥鱼", "扑腾", "整活", "meme", "character"],
        "description": "呆萌大肥鱼鲤鱼王，约 3.7k 三角面、23 根鱼身/鱼鳍/胡须骨骼，无预设动画但可用程序化摆尾做出魔性岸上扑腾效果，适合整活物理游戏与钓鱼弹跳小游戏（仅限个人非商用）。",
    },
    {
        "src": "02_game_anime_glb/11_psyduck.glb",
        "id": "psyduck",
        "name": "Psyduck",
        "zh_name": "可达鸭",
        "theme": "meme",
        "source": "meme-collection",
        "license": "Non-Commercial / Personal Demo",
        "author": "Pokemon-3D-api community (Nintendo / The Pokémon Company IP)",
        "tags": ["可达鸭", "psyduck", "宝可梦", "pokemon", "表情包", "捂头", "搞笑", "meme", "character"],
        "description": "表情包担当可达鸭，约 4.7k 三角面、33 根四肢与头部骨骼，适合做整活桌宠、搞笑 NPC 与配音互动玩偶，手动 K 帧即可复刻经典捂头晃脑动作（仅限个人非商用）。",
    },
    {
        "src": "02_game_anime_glb/12_snorlax.glb",
        "id": "snorlax",
        "name": "Snorlax",
        "zh_name": "卡比兽",
        "theme": "meme",
        "source": "meme-collection",
        "license": "Non-Commercial / Personal Demo",
        "author": "pereiraandrei889 / Pokemon-3D-api (Nintendo / The Pokémon Company IP)",
        "tags": ["卡比兽", "snorlax", "宝可梦", "pokemon", "睡觉", "路障", "萌宠", "轻量", "meme", "character"],
        "description": "超轻量静态低模卡比兽，仅 800 三角面、约 47 KB、无骨骼，适合做拦路睡觉的路障道具、物理滚球整活物或同屏渲染性能测试（仅限个人非商用）。",
    },
    {
        "src": "02_game_anime_glb/13_gengar.glb",
        "id": "gengar",
        "name": "Gengar",
        "zh_name": "耿鬼",
        "theme": "meme",
        "source": "meme-collection",
        "license": "Non-Commercial / Personal Demo",
        "author": "Pokemon-3D-api community (Nintendo / The Pokémon Company IP)",
        "tags": ["耿鬼", "gengar", "宝可梦", "pokemon", "幽灵", "反派", "万圣节", "搞怪", "meme", "character"],
        "description": "经典紫胖幽灵耿鬼，约 4.3k 三角面、31 根四肢与表情骨骼，适合做迷宫追逐小怪、幽灵漂浮宠物与奇幻关卡敌人（仅限个人非商用）。",
    },
    {
        "src": "03_stylized_animated_glb/14_sophia_godot_heroine.glb",
        "id": "sophia_heroine",
        "name": "Sophia",
        "zh_name": "冒险女主 Sophia",
        "theme": "adventure",
        "source": "gdquest",
        "license": "CC-BY-NC-SA-4.0",
        "author": "GDQuest (godot-4-3d-characters)",
        "tags": ["Sophia", "sophia", "冒险女主", "GDQuest", "Godot 4", "平台跳跃", "女主角", "adventure", "character"],
        "description": "GDQuest 为 Godot 4 打造的动画电影质感冒险女主 Sophia，约 1.9 万三角面、93 根骨骼，内置 Idle、Run、RunTiltL/R、Jump、Fall、EdgeGrab、WallSlide 共 8 条平台跳跃动画，可直接用于第三人称探索与 AnimationTree 混合树模板（CC-BY-NC-SA 4.0 仅限非商用）。",
    },
    {
        "src": "03_stylized_animated_glb/15_robot_expressive.glb",
        "id": "robot_expressive",
        "name": "Expressive Robot",
        "zh_name": "表情萌机器人",
        "theme": "sci-fi",
        "source": "threejs",
        "license": "CC0-1.0",
        "author": "Tomás Laulhé & Don McCurdy / Three.js",
        "tags": ["表情萌机器人", "Expressive Robot", "robot", "Three.js", "机器人", "萌", "表情", "sci-fi", "character"],
        "description": "Three.js 官方示例表情萌机器人，仅约 453 KB、3.2k 三角面、86 根骨骼，内置 14 条高表现力动画（Idle、Walking、Running、Jump、Dance、Wave、ThumbsUp、Yes、No、Punch、Sitting、Death 等）与 9 个面部 Morph 表情，CC0 可自由商用。",
    },
    {
        "src": "02_game_anime_glb/16_nailong.glb",
        "id": "nailong",
        "name": "Nailong",
        "zh_name": "奶龙",
        "theme": "meme",
        "source": "meme-collection",
        "license": "Non-Commercial / Personal Demo",
        "author": "RED ANGRY BIRDS / Sketchfab (Nailong commercial IP)",
        "tags": ["奶龙", "nailong", "热梗", "萌宠", "黄胖龙", "character", "meme"],
        "description": "超人气热梗萌宠黄胖龙奶龙 Nailong，约 1.0 万三角面、3 张内嵌贴图、高约 1.83 米，带完整 Blender Rigify 人形骨骼（225 根关节），可直接映射人形骨架驱动跑跳舞蹈或 K 帧做搞笑摇摆肚皮弹跳（仅限个人非商用）。",
    },
]

LICENSE_TEXT = """# assets_library 授权与署名说明 (Licenses & Attribution)

本目录包含两类资产：

1. **原有 39 个 KayKit / Quaternius 模型**（`source` 为 `kaykit` / `quaternius`）：
   全部采用 **CC0 1.0 Universal** 公有领域贡献，可自由商用、修改与分发，
   详见 `LICENSE-CC0.txt`。
2. **新导入的 16 个精选角色模型**（`source` 为 `vrm-community` / `meme-collection` /
   `gdquest` / `threejs`）：授权各不相同，请逐项核对下表。

> 注意：`.vrm` 文件本质上是 glTF 2.0 二进制容器，导入时已统一复制为
> `models/<id>.glb`，因此 Three.js GLTFLoader 与 Godot 4.4 均可原生加载
> （材质回退为标准 PBR，不含 VRM 专属弹簧骨物理与 MToon 着色）。

## 新导入角色授权速查

| ID | 角色 | 来源 | 授权 / 商用限制 | 署名要求 |
| :--- | :--- | :--- | :--- | :--- |
| `godette` | Godot 娘 (Godette) | V-Sekai/godot-vrm (`vrm_samples`) | CC-BY-4.0，允许商用 | 署名 SirRichard94 |
| `alicia_solid` | 立体娘 Alicia Solid | V-Sekai/godot-vrm (`vrm_samples`) | DWANGO ニコニ立体规约，允许商用须遵守条款 | 遵守 [官方规约](https://3d.nicovideo.jp/alicia/rule.html) |
| `seed_san` | 机械臂少女 Seed-san | vrm-c/vrm-specification (`samples/Seed-san`) | VRM Public License 1.0，允许个人与企业商用 | 遵守 [VRM 1.0 条款](https://vrm.dev/en/licenses/1.0/index) |
| `yui_companion` | 二次元伴侣 Yui | yw0nam/YUI (VRoid AvatarSample_A) | VRoid 官方宽松授权，可商用/改模/再分发 | 无需署名 |
| `vroid_52blendshapes` | 面捕表情少女 | hinzka/52blendshapes-for-VRoid-face | 作者明确允许免费/商用、改模与再分发 | 无需署名 |
| `sendagaya_shino` | 千駄谷志乃 | madjin/vrm-samples (VRoid 官方) | CC0-1.0，公有领域 | 无需署名 |
| `darkness_shibu` | 暗黑紫发少女 | madjin/vrm-samples (VRoid 官方) | CC0-1.0，公有领域 | 无需署名 |
| `pikachu` | 皮卡丘 | Pokemon-3D-api community | **Non-Commercial / Personal Demo**（任天堂 / The Pokémon Company IP） | 仅限个人学习与本地测试 |
| `dragonite` | 快龙 | Mariokart07 / Pokemon-3D-api | **Non-Commercial / Personal Demo**（任天堂 / The Pokémon Company IP） | 仅限个人学习与本地测试 |
| `magikarp` | 鲤鱼王 | Pokemon-3D-api community | **Non-Commercial / Personal Demo**（任天堂 / The Pokémon Company IP） | 仅限个人学习与本地测试 |
| `psyduck` | 可达鸭 | Pokemon-3D-api community | **Non-Commercial / Personal Demo**（任天堂 / The Pokémon Company IP） | 仅限个人学习与本地测试 |
| `snorlax` | 卡比兽 | pereiraandrei889 / Pokemon-3D-api | **Non-Commercial / Personal Demo**（任天堂 / The Pokémon Company IP） | 仅限个人学习与本地测试 |
| `gengar` | 耿鬼 | Pokemon-3D-api community | **Non-Commercial / Personal Demo**（任天堂 / The Pokémon Company IP） | 仅限个人学习与本地测试 |
| `nailong` | 奶龙 Nailong | RED ANGRY BIRDS / Sketchfab | **Non-Commercial / Personal Demo**（奶龙为商业版权 IP） | 仅限个人学习与非商用二创 |
| `sophia_heroine` | 冒险女主 Sophia | GDQuest `godot-4-3d-characters` | **CC-BY-NC-SA-4.0**，非商用、需署名、相同方式共享 | 署名 GDQuest |
| `robot_expressive` | 表情萌机器人 | mrdoob/three.js (`RobotExpressive.glb`) | CC0-1.0，可自由商用 | 无需署名（致谢 Tomás Laulhé & Don McCurdy） |

## 非商用与 IP 合规提醒

- **宝可梦系列（pikachu / dragonite / magikarp / psyduck / snorlax / gengar）**
  与 **奶龙（nailong）** 属于第三方知名商业 IP，仅限个人学习、本地技术测试与
  非商用同人 Demo 使用，**严禁用于任何商业发行、公开商店上架或公开二次分发**。
- **Sophia (`sophia_heroine`)** 采用 CC-BY-NC-SA 4.0：仅限非商业用途，发布时
  须署名 GDQuest，并以相同方式共享。
- 其余角色（CC0 / CC-BY / 作者宽松授权 / VRM 官方许可）可商用，但须遵守各自
  署名与条款要求。

## 缩略图说明

`thumbnails/*.png` 均为 512x512 预览图，来自原始资产包 `previews/`，仅用于资产
库浏览与识别展示。
"""


# ---------------------------------------------------------------------------
# GLB parsing & world-space dimensions
# ---------------------------------------------------------------------------

def _mat_identity() -> list[list[float]]:
    return [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]


def _mat_mul(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    return [[sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4)] for r in range(4)]


def _node_local_matrix(node: dict[str, Any]) -> list[list[float]]:
    if isinstance(node.get("matrix"), list) and len(node["matrix"]) == 16:
        m = [float(v) for v in node["matrix"]]
        # glTF stores column-major matrices.
        return [[m[c * 4 + r] for c in range(4)] for r in range(4)]
    tx, ty, tz = (node.get("translation") or [0.0, 0.0, 0.0])[:3]
    qx, qy, qz, qw = (node.get("rotation") or [0.0, 0.0, 0.0, 1.0])[:4]
    sx, sy, sz = (node.get("scale") or [1.0, 1.0, 1.0])[:3]
    norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw) or 1.0
    qx, qy, qz, qw = qx / norm, qy / norm, qz / norm, qw / norm
    r00 = 1 - 2 * (qy * qy + qz * qz)
    r01 = 2 * (qx * qy - qz * qw)
    r02 = 2 * (qx * qz + qy * qw)
    r10 = 2 * (qx * qy + qz * qw)
    r11 = 1 - 2 * (qx * qx + qz * qz)
    r12 = 2 * (qy * qz - qx * qw)
    r20 = 2 * (qx * qz - qy * qw)
    r21 = 2 * (qy * qz + qx * qw)
    r22 = 1 - 2 * (qx * qx + qy * qy)
    return [
        [r00 * sx, r01 * sy, r02 * sz, float(tx)],
        [r10 * sx, r11 * sy, r12 * sz, float(ty)],
        [r20 * sx, r21 * sy, r22 * sz, float(tz)],
        [0.0, 0.0, 0.0, 1.0],
    ]


def _transform_point(m: list[list[float]], p: tuple[float, float, float]) -> tuple[float, float, float]:
    x, y, z = p
    return (
        m[0][0] * x + m[0][1] * y + m[0][2] * z + m[0][3],
        m[1][0] * x + m[1][1] * y + m[1][2] * z + m[1][3],
        m[2][0] * x + m[2][1] * y + m[2][2] * z + m[2][3],
    )


def parse_glb_file(path: Path) -> dict[str, Any]:
    """Validate GLB v2 magic, parse JSON chunk, compute world-space bounds."""
    raw = path.read_bytes()
    if len(raw) < 20 or raw[:4] != GLB_MAGIC:
        raise ValueError(f"{path.name}: missing glTF magic (not a valid GLB/VRM)")
    version, total_length = struct.unpack_from("<II", raw, 4)
    if version != 2:
        raise ValueError(f"{path.name}: expected GLB v2, got v{version}")
    if total_length != len(raw):
        raise ValueError(f"{path.name}: header length {total_length} != file size {len(raw)}")
    chunk_length, chunk_type = struct.unpack_from("<II", raw, 12)
    if chunk_type != JSON_CHUNK_TYPE:
        raise ValueError(f"{path.name}: first chunk is not JSON")
    json_bytes = raw[20 : 20 + chunk_length]
    gltf = json.loads(json_bytes.decode("utf-8").rstrip("\x00 \t\r\n"))
    if not isinstance(gltf, dict):
        raise ValueError(f"{path.name}: GLB JSON chunk is not an object")

    accessors = gltf.get("accessors") if isinstance(gltf.get("accessors"), list) else []
    meshes = gltf.get("meshes") if isinstance(gltf.get("meshes"), list) else []
    nodes = gltf.get("nodes") if isinstance(gltf.get("nodes"), list) else []

    mins = [math.inf] * 3
    maxs = [-math.inf] * 3
    found = False

    def visit(node_index: int, parent: list[list[float]], stack: set[int]) -> None:
        nonlocal found
        if node_index in stack or not (0 <= node_index < len(nodes)):
            return
        node = nodes[node_index]
        if not isinstance(node, dict):
            return
        world = _mat_mul(parent, _node_local_matrix(node))
        mesh_index = node.get("mesh")
        if isinstance(mesh_index, int) and 0 <= mesh_index < len(meshes):
            mesh = meshes[mesh_index]
            primitives = mesh.get("primitives") if isinstance(mesh, dict) else None
            for primitive in primitives or []:
                if not isinstance(primitive, dict):
                    continue
                attrs = primitive.get("attributes") if isinstance(primitive.get("attributes"), dict) else {}
                pos_index = attrs.get("POSITION")
                if not (isinstance(pos_index, int) and 0 <= pos_index < len(accessors)):
                    continue
                acc = accessors[pos_index]
                lo, hi = acc.get("min"), acc.get("max")
                if not (
                    isinstance(lo, list) and isinstance(hi, list) and len(lo) >= 3 and len(hi) >= 3
                ):
                    continue
                try:
                    x0, y0, z0 = float(lo[0]), float(lo[1]), float(lo[2])
                    x1, y1, z1 = float(hi[0]), float(hi[1]), float(hi[2])
                except (TypeError, ValueError):
                    continue
                for cx in (x0, x1):
                    for cy in (y0, y1):
                        for cz in (z0, z1):
                            wx, wy, wz = _transform_point(world, (cx, cy, cz))
                            if not (math.isfinite(wx) and math.isfinite(wy) and math.isfinite(wz)):
                                continue
                            mins[0] = min(mins[0], wx)
                            mins[1] = min(mins[1], wy)
                            mins[2] = min(mins[2], wz)
                            maxs[0] = max(maxs[0], wx)
                            maxs[1] = max(maxs[1], wy)
                            maxs[2] = max(maxs[2], wz)
                            found = True
        next_stack = stack | {node_index}
        for child in node.get("children") or []:
            if isinstance(child, int):
                visit(child, world, next_stack)

    scenes = gltf.get("scenes") if isinstance(gltf.get("scenes"), list) else []
    scene_index = gltf.get("scene", 0)
    roots: list[int] = []
    if isinstance(scene_index, int) and 0 <= scene_index < len(scenes):
        scene = scenes[scene_index]
        if isinstance(scene, dict):
            roots = [n for n in scene.get("nodes") or [] if isinstance(n, int)]
    if not roots:
        child_ids = {
            c
            for n in nodes
            if isinstance(n, dict)
            for c in (n.get("children") or [])
            if isinstance(c, int)
        }
        roots = [i for i in range(len(nodes)) if i not in child_ids]
    identity = _mat_identity()
    for root in roots:
        visit(root, identity, set())
    if not found:
        # Fallback: raw accessor bounds without transforms.
        for mesh in meshes:
            if not isinstance(mesh, dict):
                continue
            for primitive in mesh.get("primitives") or []:
                if not isinstance(primitive, dict):
                    continue
                attrs = primitive.get("attributes") if isinstance(primitive.get("attributes"), dict) else {}
                pos_index = attrs.get("POSITION")
                if isinstance(pos_index, int) and 0 <= pos_index < len(accessors):
                    acc = accessors[pos_index]
                    lo, hi = acc.get("min"), acc.get("max")
                    if isinstance(lo, list) and isinstance(hi, list) and len(lo) >= 3 and len(hi) >= 3:
                        for axis in range(3):
                            mins[axis] = min(mins[axis], float(lo[axis]))
                            maxs[axis] = max(maxs[axis], float(hi[axis]))
                        found = True

    dimensions = (
        {
            "width": round(maxs[0] - mins[0], 3),
            "height": round(maxs[1] - mins[1], 3),
            "depth": round(maxs[2] - mins[2], 3),
        }
        if found
        else {"width": 0.0, "height": 0.0, "depth": 0.0}
    )
    animations: list[str] = []
    for index, animation in enumerate(gltf.get("animations") or []):
        if isinstance(animation, dict) and animation.get("name"):
            animations.append(str(animation["name"]))
        else:
            animations.append(f"animation_{index}")
    return {
        "gltf": gltf,
        "dimensions": dimensions,
        "animations": animations,
        "size_kb": round(len(raw) / 1024.0, 1),
    }


# ---------------------------------------------------------------------------
# Thumbnail normalization
# ---------------------------------------------------------------------------

def normalize_thumbnail(src: Path, dest: Path) -> None:
    """Write a crisp 512x512 RGB PNG on a dark studio background."""
    with Image.open(src) as im:
        im.load()
        if im.size == (THUMB_SIZE, THUMB_SIZE) and im.mode == "RGB":
            out = im.copy()
        else:
            has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
            if has_alpha:
                rgba = im.convert("RGBA")
                scale = min(THUMB_SIZE / rgba.width, THUMB_SIZE / rgba.height)
                new_size = (max(1, round(rgba.width * scale)), max(1, round(rgba.height * scale)))
                resized = rgba.resize(new_size, Image.Resampling.LANCZOS)
                canvas = Image.new("RGB", (THUMB_SIZE, THUMB_SIZE), STUDIO_BG)
                canvas.paste(
                    resized,
                    ((THUMB_SIZE - new_size[0]) // 2, (THUMB_SIZE - new_size[1]) // 2),
                    resized,
                )
                out = canvas
            else:
                rgb = im.convert("RGB")
                scale = min(THUMB_SIZE / rgb.width, THUMB_SIZE / rgb.height)
                new_size = (max(1, round(rgb.width * scale)), max(1, round(rgb.height * scale)))
                resized = rgb.resize(new_size, Image.Resampling.LANCZOS)
                if new_size == (THUMB_SIZE, THUMB_SIZE):
                    out = resized
                else:
                    canvas = Image.new("RGB", (THUMB_SIZE, THUMB_SIZE), STUDIO_BG)
                    canvas.paste(
                        resized,
                        ((THUMB_SIZE - new_size[0]) // 2, (THUMB_SIZE - new_size[1]) // 2),
                    )
                    out = canvas
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".png.tmp")
    out.save(tmp, format="PNG", optimize=True)
    os.replace(tmp, dest)


def thumbnail_is_nonblank(path: Path) -> tuple[bool, float]:
    with Image.open(path) as im:
        if im.size != (THUMB_SIZE, THUMB_SIZE) or im.mode != "RGB":
            return False, 0.0
        stat = ImageStat.Stat(im)
        spread = max(stat.stddev)
        lo, hi = im.getextrema()[0]
        return spread > 5.0 and hi > lo, round(spread, 2)


# ---------------------------------------------------------------------------
# Catalog merge
# ---------------------------------------------------------------------------

def _write_json_atomic(path: Path, payload: Any) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".catalog-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def build_entry(spec: dict[str, Any], source_root: Path) -> dict[str, Any]:
    src_path = source_root / spec["src"]
    if not src_path.is_file():
        raise FileNotFoundError(f"Missing source model: {src_path}")
    preview_path = source_root / "previews" / f"{src_path.stem}.png"
    if not preview_path.is_file():
        raise FileNotFoundError(f"Missing preview image: {preview_path}")

    info = parse_glb_file(src_path)
    asset_id = spec["id"]
    model_dest = MODELS_DIR / f"{asset_id}.glb"
    thumb_dest = THUMBS_DIR / f"{asset_id}.png"
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    THUMBS_DIR.mkdir(parents=True, exist_ok=True)

    # Copy raw bytes (VRM is already glTF 2.0 binary) atomically.
    model_tmp = model_dest.with_suffix(".glb.tmp")
    model_tmp.write_bytes(src_path.read_bytes())
    os.replace(model_tmp, model_dest)
    normalize_thumbnail(preview_path, thumb_dest)

    return {
        "id": asset_id,
        "name": spec["name"],
        "zh_name": spec["zh_name"],
        "category": "character",
        "theme": spec["theme"],
        "tags": list(spec["tags"]),
        "source": spec["source"],
        "file": f"models/{asset_id}.glb",
        "thumbnail": f"thumbnails/{asset_id}.png",
        "license": spec["license"],
        "animations": info["animations"],
        "dimensions": info["dimensions"],
        "description": spec["description"],
        "size_kb": info["size_kb"],
    }


def verify_library(expected_total: int) -> list[str]:
    errors: list[str] = []
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    if not isinstance(catalog, list):
        return ["catalog.json is not a list"]
    ids = [item.get("id") for item in catalog]
    if len(ids) != len(set(ids)):
        errors.append("duplicate ids in catalog.json")
    if len(catalog) != expected_total:
        errors.append(f"expected {expected_total} catalog items, found {len(catalog)}")
    for item in catalog:
        asset_id = item.get("id", "?")
        model_path = LIB_DIR / str(item.get("file") or f"models/{asset_id}.glb")
        thumb_path = LIB_DIR / str(item.get("thumbnail") or f"thumbnails/{asset_id}.png")
        if not model_path.is_file():
            errors.append(f"{asset_id}: missing model {model_path}")
        else:
            try:
                parse_glb_file(model_path)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{asset_id}: invalid GLB ({exc})")
        if not thumb_path.is_file():
            errors.append(f"{asset_id}: missing thumbnail {thumb_path}")
        else:
            ok, spread = thumbnail_is_nonblank(thumb_path)
            if not ok:
                errors.append(f"{asset_id}: blank or malformed thumbnail (stddev={spread})")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE, help="Source character pack directory")
    args = parser.parse_args()
    source_root: Path = args.source.expanduser().resolve()
    if not source_root.is_dir():
        print(f"ERROR: source directory not found: {source_root}", file=sys.stderr)
        return 1

    existing: list[dict[str, Any]] = []
    if CATALOG_PATH.is_file():
        raw = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("assets"), list):
            raw = raw["assets"]
        if not isinstance(raw, list):
            raise SystemExit("assets_library/catalog.json is not a JSON list")
        existing = [dict(item) for item in raw if isinstance(item, dict)]

    new_entries: list[dict[str, Any]] = []
    imported_ids: list[str] = []
    for spec in CHARACTERS:
        entry = build_entry(spec, source_root)
        new_entries.append(entry)
        imported_ids.append(entry["id"])
        anims = len(entry["animations"])
        dims = entry["dimensions"]
        print(
            f"[import] {entry['id']:22s} {entry['zh_name']:<14s} "
            f"{entry['size_kb']:8.1f} KB  anims={anims:2d}  "
            f"dims={dims['width']}x{dims['height']}x{dims['depth']}"
        )

    imported_set = set(imported_ids)
    preserved = [item for item in existing if str(item.get("id")) not in imported_set]
    merged = new_entries + preserved
    _write_json_atomic(CATALOG_PATH, merged)

    # Document attribution and non-commercial notices.
    licenses_path = LIB_DIR / "LICENSES.md"
    licenses_path.write_text(LICENSE_TEXT, encoding="utf-8")
    cc0_path = LIB_DIR / "LICENSE-CC0.txt"
    if cc0_path.is_file():
        cc0_text = cc0_path.read_text(encoding="utf-8")
        marker = "Scope note (imported character pack):"
        if marker not in cc0_text:
            addition = (
                "\n\nScope note (imported character pack):\n"
                "  The CC0 dedication above applies to the original KayKit and Quaternius\n"
                "  assets. 16 additional curated characters imported from a local pack\n"
                "  carry their own licenses (CC-BY, CC-BY-NC-SA, VRM licenses, and\n"
                "  non-commercial third-party IP notices). See LICENSES.md for details.\n"
            )
            cc0_path.write_text(cc0_text.rstrip() + addition, encoding="utf-8")

    errors = verify_library(expected_total=len(merged))
    if errors:
        print("\nVERIFICATION FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    new_anim_total = sum(len(e["animations"]) for e in new_entries)
    print(
        f"\nOK: imported {len(new_entries)} characters; catalog now has {len(merged)} unique assets "
        f"(preserved {len(preserved)} existing); {new_anim_total} animations on new characters."
    )
    print("Verification: all models pass GLB v2 header check; all thumbnails are 512x512 non-blank RGB PNGs.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
