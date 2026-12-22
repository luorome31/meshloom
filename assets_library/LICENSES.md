# assets_library 授权与署名说明 (Licenses & Attribution)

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
