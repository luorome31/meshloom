#!/usr/bin/env python3
"""Fetch curated CC0 3D assets from KayKit & Quaternius GitHub repos.

Downloads models into assets_library/models/<id>.glb as self-contained GLB
files (glTF + BIN + PNG textures packed into a single binary), extracts
metadata (animations, bounding-box dimensions, size), writes
assets_library/catalog.json and assets_library/LICENSE-CC0.txt.

Idempotent: existing valid self-contained GLBs are skipped unless --force.
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import struct
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable

import requests

ROOT = Path(__file__).resolve().parent.parent
LIB_DIR = ROOT / "assets_library"
MODELS_DIR = LIB_DIR / "models"
CATALOG_PATH = LIB_DIR / "catalog.json"
LICENSE_PATH = LIB_DIR / "LICENSE-CC0.txt"

RAW_BASE = "https://raw.githubusercontent.com"
API_BASE = "https://api.github.com"
TIMEOUT = 60
RETRIES = 3

GLB_MAGIC = b"glTF"
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

KAYKIT_ADV = (
    "KayKit-Game-Assets/KayKit-Character-Pack-Adventures-1.0",
    "addons/kaykit_character_pack_adventures/Characters/gltf",
)
KAYKIT_SKEL = (
    "KayKit-Game-Assets/KayKit-Character-Pack-Skeletons-1.0",
    "addons/kaykit_character_pack_skeletons/Characters/gltf",
)
KAYKIT_DUNGEON = (
    "KayKit-Game-Assets/KayKit-Dungeon-Remastered-1.0",
    "addons/kaykit_dungeon_remastered/Assets/gltf",
)
KAYKIT_SPACE = (
    "KayKit-Game-Assets/KayKit-Space-Base-Bits-1.0",
    "addons/kaykit_space_base_bits/Assets/gltf",
)
KAYKIT_CITY = (
    "KayKit-Game-Assets/KayKit-City-Builder-Bits-1.0",
    "addons/kaykit_city_builder_bits/Assets/gltf",
)
QUATERNIUS = ("trebeljahr/quaternius-showcase", "public/glb")


def asset(
    id: str,
    name: str,
    zh_name: str,
    category: str,
    theme: str,
    tags: list[str],
    source: str,
    repo: tuple[str, str],
    filename: str,
    description: str,
) -> dict[str, Any]:
    repo_name, base_path = repo
    return {
        "id": id,
        "name": name,
        "zh_name": zh_name,
        "category": category,
        "theme": theme,
        "tags": tags,
        "source": source,
        "description": description,
        "_url": f"{RAW_BASE}/{repo_name}/main/{base_path}/{filename}",
        "_filename": filename,
    }


ASSETS: list[dict[str, Any]] = [
    # ---------------- Characters: KayKit Adventures ----------------
    asset("knight", "Knight", "骑士", "character", "adventure",
          ["骑士", "knight", "战士", "warrior", "冒险", "adventure", "角色", "character"],
          "kaykit", KAYKIT_ADV, "Knight.glb",
          "KayKit 冒险者骑士，身穿全套板甲，内置待机、行走、奔跑与近战攻击动画。"),
    asset("mage", "Mage", "法师", "character", "adventure",
          ["法师", "mage", "施法者", "caster", "冒险", "adventure", "角色", "character"],
          "kaykit", KAYKIT_ADV, "Mage.glb",
          "KayKit 冒险者法师，身着蓝色法袍并携带法杖，内置施法与移动动画。"),
    asset("rogue", "Rogue", "盗贼", "character", "adventure",
          ["盗贼", "rogue", "刺客", "assassin", "冒险", "adventure", "角色", "character"],
          "kaykit", KAYKIT_ADV, "Rogue.glb",
          "KayKit 冒险者盗贼，轻装皮甲配双匕，内置潜行、跳跃与近战动画。"),
    asset("barbarian", "Barbarian", "野蛮人", "character", "adventure",
          ["野蛮人", "barbarian", "狂战士", "berserker", "冒险", "adventure", "角色", "character"],
          "kaykit", KAYKIT_ADV, "Barbarian.glb",
          "KayKit 冒险者野蛮人，手持巨斧的强壮战士，内置挥砍与奔跑动画。"),
    # ---------------- Characters: KayKit Skeletons ----------------
    asset("skeleton_warrior", "Skeleton Warrior", "骷髅战士", "character", "dungeon",
          ["骷髅", "skeleton", "战士", "warrior", "地牢", "dungeon", "敌人", "enemy"],
          "kaykit", KAYKIT_SKEL, "Skeleton_Warrior.glb",
          "来自地牢的骷髅战士，手持利刃，内置攻击与行走动画，适合 dungeon 关卡敌人。"),
    asset("skeleton_mage", "Skeleton Mage", "骷髅法师", "character", "dungeon",
          ["骷髅", "skeleton", "法师", "mage", "地牢", "dungeon", "敌人", "enemy"],
          "kaykit", KAYKIT_SKEL, "Skeleton_Mage.glb",
          "披着破旧法袍的骷髅法师，内置施法动画，是地牢冒险中的经典远程敌人。"),
    asset("skeleton_minion", "Skeleton Minion", "骷髅小兵", "character", "dungeon",
          ["骷髅", "skeleton", "小兵", "minion", "地牢", "dungeon", "敌人", "enemy"],
          "kaykit", KAYKIT_SKEL, "Skeleton_Minion.glb",
          "体型较小的骷髅随从，内置基础移动与攻击动画，适合成群出现。"),
    # ---------------- Characters: Quaternius animals & mechs ----------------
    asset("shiba_inu", "Shiba Inu", "柴犬", "character", "nature",
          ["柴犬", "shiba inu", "狗", "dog", "动物", "animal", "自然", "nature"],
          "quaternius", QUATERNIUS, "animals_pack/ShibaInu.glb",
          "Quaternius 卡通风格柴犬，圆润可爱的低多边形动物，适合作为冒险伙伴或场景点缀。"),
    asset("fox", "Fox", "狐狸", "character", "nature",
          ["狐狸", "fox", "动物", "animal", "森林", "forest", "自然", "nature"],
          "quaternius", QUATERNIUS, "animals_pack/Fox.glb",
          "Quaternius 卡通狐狸，橙红毛色配蓬松尾巴，适合森林与自然主题场景。"),
    asset("deer", "Deer", "小鹿", "character", "nature",
          ["小鹿", "deer", "动物", "animal", "森林", "forest", "自然", "nature"],
          "quaternius", QUATERNIUS, "animals_pack/Deer.glb",
          "Quaternius 卡通小鹿，温顺优雅的森林动物，适合自然生态与冒险场景。"),
    asset("mech_george", "Mech George", "机甲 George", "character", "sci-fi",
          ["机甲", "mech", "机器人", "robot", "科幻", "sci-fi", "角色", "character"],
          "quaternius", QUATERNIUS, "mech_pack/George.glb",
          "Quaternius 卡通机甲 George，厚重装甲与双足结构，适合科幻战斗或守护者角色。"),
    asset("mech_mike", "Mech Mike", "机甲 Mike", "character", "sci-fi",
          ["机甲", "mech", "机器人", "robot", "科幻", "sci-fi", "角色", "character"],
          "quaternius", QUATERNIUS, "mech_pack/Mike.glb",
          "Quaternius 卡通机甲 Mike，轻巧敏捷的科幻机器人，适合作为玩家机体或敌人。"),
    # ---------------- Vehicles: Quaternius spaceships ----------------
    asset("spaceship_challenger", "Spaceship Challenger", "挑战者号飞船", "vehicle", "sci-fi",
          ["飞船", "spaceship", "太空", "space", "载具", "vehicle", "科幻", "sci-fi"],
          "quaternius", QUATERNIUS, "spaceships_pack/Challenger.glb",
          "Quaternius 太空飞船 Challenger，流线型机体，适合太空射击与星际探索场景。"),
    asset("spaceship_spitfire", "Spaceship Spitfire", "喷火战机", "vehicle", "sci-fi",
          ["飞船", "spaceship", "战机", "fighter", "太空", "space", "载具", "vehicle"],
          "quaternius", QUATERNIUS, "spaceships_pack/Spitfire.glb",
          "Quaternius 太空战机 Spitfire，敏捷的轻型战斗飞船，适合街机空战与护航任务。"),
    asset("spaceship_zenith", "Spaceship Zenith", "天顶号飞船", "vehicle", "sci-fi",
          ["飞船", "spaceship", "太空", "space", "载具", "vehicle", "科幻", "sci-fi"],
          "quaternius", QUATERNIUS, "spaceships_pack/Zenith.glb",
          "Quaternius 太空飞船 Zenith，均衡的多用途星际载具，适合作为主角座驾。"),
    # ---------------- Vehicles: KayKit City Builder cars ----------------
    asset("car_hatchback", "Hatchback Car", "掀背小汽车", "vehicle", "city",
          ["汽车", "car", "掀背车", "hatchback", "城市", "city", "载具", "vehicle"],
          "kaykit", KAYKIT_CITY, "car_hatchback.gltf",
          "KayKit 城市掀背车，圆润低多边形造型，适合城市街道与驾驶小游戏。"),
    asset("car_police", "Police Car", "警车", "vehicle", "city",
          ["汽车", "car", "警车", "police", "城市", "city", "载具", "vehicle"],
          "kaykit", KAYKIT_CITY, "car_police.gltf",
          "KayKit 城市警车，黑白涂装带警灯，适合追逐与城市任务场景。"),
    asset("car_taxi", "Taxi", "出租车", "vehicle", "city",
          ["汽车", "car", "出租车", "taxi", "城市", "city", "载具", "vehicle"],
          "kaykit", KAYKIT_CITY, "car_taxi.gltf",
          "KayKit 城市出租车，经典黄色涂装，为城市街道增添生活气息。"),
    asset("car_sedan", "Sedan", "轿车", "vehicle", "city",
          ["汽车", "car", "轿车", "sedan", "城市", "city", "载具", "vehicle"],
          "kaykit", KAYKIT_CITY, "car_sedan.gltf",
          "KayKit 城市四门轿车，简洁耐看的家用车型，适合城市交通场景。"),
    asset("lander_a", "Lander A", "登陆舱 A", "vehicle", "sci-fi",
          ["登陆舱", "lander", "飞船", "spaceship", "太空", "space", "科幻", "sci-fi"],
          "kaykit", KAYKIT_SPACE, "lander_A.gltf",
          "KayKit 太空基地登陆舱，可降落在停机坪上的小型运输飞船。"),
    # ---------------- Environment & Props: KayKit Dungeon ----------------
    asset("dungeon_chest", "Dungeon Chest", "地牢宝箱", "prop", "dungeon",
          ["宝箱", "chest", "战利品", "loot", "地牢", "dungeon", "道具", "prop"],
          "kaykit", KAYKIT_DUNGEON, "chest.glb",
          "KayKit 地牢宝箱，带金属包边的木质宝箱，适合放置奖励与任务目标。"),
    asset("dungeon_coin", "Dungeon Coin", "金币", "prop", "dungeon",
          ["金币", "coin", "收集物", "collectible", "地牢", "dungeon", "道具", "prop"],
          "kaykit", KAYKIT_DUNGEON, "coin.gltf.glb",
          "KayKit 地牢金币，经典圆形金币，可用于可收集物与计分道具。"),
    asset("dungeon_pillar", "Dungeon Pillar", "石柱", "environment", "dungeon",
          ["石柱", "pillar", "柱子", "column", "地牢", "dungeon", "建筑", "architecture"],
          "kaykit", KAYKIT_DUNGEON, "pillar.gltf.glb",
          "KayKit 地牢石柱，粗犷石质立柱，用于搭建地牢与遗迹空间。"),
    asset("dungeon_torch", "Dungeon Torch", "火把", "prop", "dungeon",
          ["火把", "torch", "照明", "light", "地牢", "dungeon", "道具", "prop"],
          "kaykit", KAYKIT_DUNGEON, "torch.gltf.glb",
          "KayKit 地牢火把，壁挂式照明道具，为幽暗地牢带来温暖火光。"),
    asset("dungeon_wall_arched", "Arched Wall", "拱门墙", "environment", "dungeon",
          ["拱门", "arch", "墙体", "wall", "地牢", "dungeon", "建筑", "architecture"],
          "kaykit", KAYKIT_DUNGEON, "wall_arched.gltf.glb",
          "KayKit 地牢拱形墙体，带拱形门洞的石墙模块，适合拼接走廊与房间。"),
    asset("dungeon_barrel", "Large Barrel", "大木桶", "prop", "dungeon",
          ["木桶", "barrel", "容器", "container", "地牢", "dungeon", "道具", "prop"],
          "kaykit", KAYKIT_DUNGEON, "barrel_large.gltf.glb",
          "KayKit 地牢大木桶，带铁箍的木质桶，适合作为场景陈设或可破坏物。"),
    # ---------------- Environment & Props: KayKit Space Base ----------------
    asset("space_basemodule_a", "Base Module A", "基地舱段 A", "environment", "sci-fi",
          ["基地", "base", "舱段", "module", "太空", "space", "科幻", "sci-fi"],
          "kaykit", KAYKIT_SPACE, "basemodule_A.gltf",
          "KayKit 太空基地基础舱段，模块化居住单元，可拼接成完整基地。"),
    asset("space_landingpad_small", "Small Landing Pad", "小型停机坪", "environment", "sci-fi",
          ["停机坪", "landing pad", "基地", "base", "太空", "space", "科幻", "sci-fi"],
          "kaykit", KAYKIT_SPACE, "landingpad_small.gltf",
          "KayKit 小型停机坪，带标识的着陆平台，用于停放登陆舱与飞船。"),
    asset("space_roof_solarpanels", "Solar Roof Module", "太阳能屋顶模块", "environment", "sci-fi",
          ["太阳能", "solar", "屋顶", "roof", "基地", "base", "太空", "space"],
          "kaykit", KAYKIT_SPACE, "roofmodule_solarpanels.gltf",
          "KayKit 太阳能屋顶模块，铺满光伏板的基地顶部组件，为基地提供能源。"),
    asset("space_rocks_a", "Space Rocks A", "太空岩石 A", "environment", "sci-fi",
          ["岩石", "rocks", "外星", "alien", "太空", "space", "科幻", "sci-fi"],
          "kaykit", KAYKIT_SPACE, "rocks_A.gltf",
          "KayKit 太空岩石组合，低多边形外星岩块，适合点缀星球地表。"),
    # ---------------- Environment & Props: Quaternius Nature ----------------
    asset("tree_1", "Tree 1", "阔叶树", "environment", "nature",
          ["树", "tree", "植物", "plant", "森林", "forest", "自然", "nature"],
          "quaternius", QUATERNIUS, "simple_nature_pack/Tree1.glb",
          "Quaternius 卡通阔叶树，饱满圆润的树冠，适合森林与草地场景。"),
    asset("tree_3", "Tree 3", "针叶树", "environment", "nature",
          ["树", "tree", "松树", "pine", "森林", "forest", "自然", "nature"],
          "quaternius", QUATERNIUS, "simple_nature_pack/Tree3.glb",
          "Quaternius 卡通针叶树，层叠锥形树冠，为自然场景增加层次。"),
    asset("bush_1", "Bush 1", "灌木丛", "environment", "nature",
          ["灌木", "bush", "植物", "plant", "森林", "forest", "自然", "nature"],
          "quaternius", QUATERNIUS, "simple_nature_pack/Bush1.glb",
          "Quaternius 卡通灌木，低矮茂密的绿植，适合填充地表细节。"),
    asset("rock_1", "Rock 1", "岩石", "prop", "nature",
          ["岩石", "rock", "石头", "stone", "自然", "nature", "道具", "prop"],
          "quaternius", QUATERNIUS, "simple_nature_pack/Rock1.glb",
          "Quaternius 卡通岩石，简洁的低多边形石块，适合自然场景点缀。"),
    # ---------------- Environment & Props: Quaternius Platformer ----------------
    asset("platformer_chest", "Platformer Chest", "街机宝箱", "prop", "arcade",
          ["宝箱", "chest", "奖励", "reward", "平台跳跃", "platformer", "街机", "arcade"],
          "quaternius", QUATERNIUS, "platformer_game_pack/Chest.glb",
          "Quaternius 平台跳跃游戏宝箱，色彩明快的奖励箱，适合关卡收集要素。"),
    asset("platformer_bouncer", "Bouncer", "弹跳板", "prop", "arcade",
          ["弹跳板", "bouncer", "机关", "trap", "平台跳跃", "platformer", "街机", "arcade"],
          "quaternius", QUATERNIUS, "platformer_game_pack/Bouncer.glb",
          "Quaternius 平台跳跃弹跳板，踩上即可高高弹起，是平台关卡的核心机关。"),
    asset("platformer_bomb", "Bomb", "炸弹", "prop", "arcade",
          ["炸弹", "bomb", "危险物", "hazard", "平台跳跃", "platformer", "街机", "arcade"],
          "quaternius", QUATERNIUS, "platformer_game_pack/Bomb.glb",
          "Quaternius 平台跳跃炸弹，圆滚滚的经典炸弹道具，适合作为危险物或投掷武器。"),
    asset("platformer_cannon", "Cannon", "大炮", "prop", "arcade",
          ["大炮", "cannon", "炮台", "turret", "平台跳跃", "platformer", "街机", "arcade"],
          "quaternius", QUATERNIUS, "platformer_game_pack/Cannon.glb",
          "Quaternius 平台跳跃大炮，可发射炮弹的关卡机关，适合设计炮台挑战。"),
    asset("platformer_bee", "Bee", "蜜蜂", "character", "arcade",
          ["蜜蜂", "bee", "敌人", "enemy", "动物", "animal", "平台跳跃", "platformer"],
          "quaternius", QUATERNIUS, "platformer_game_pack/Bee.glb",
          "Quaternius 卡通蜜蜂，圆润可爱的小型敌人，适合作为平台关卡中的飞行对手。"),
]


# ---------------------------------------------------------------------------
# Download helpers
# ---------------------------------------------------------------------------

def http_get(url: str) -> bytes:
    last_exc: Exception | None = None
    for attempt in range(RETRIES):
        try:
            resp = requests.get(url, timeout=TIMEOUT)
            if resp.status_code == 200:
                return resp.content
            if resp.status_code == 404:
                raise FileNotFoundError(f"404 Not Found: {url}")
            last_exc = RuntimeError(f"HTTP {resp.status_code} for {url}")
        except FileNotFoundError:
            raise
        except Exception as exc:  # network error
            last_exc = exc
        if attempt < RETRIES - 1:
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Failed to download {url}: {last_exc}")


class Downloader:
    """Caches raw downloads within one run to avoid duplicate fetches."""

    def __init__(self) -> None:
        self._cache: dict[str, bytes] = {}

    def get(self, url: str) -> bytes:
        if url not in self._cache:
            self._cache[url] = http_get(url)
        return self._cache[url]


# ---------------------------------------------------------------------------
# Pure-Python glTF (+ external .bin/.png) -> self-contained GLB packer
# ---------------------------------------------------------------------------

def _decode_data_uri(uri: str) -> tuple[str, bytes]:
    header, _, payload = uri.partition(",")
    mime = header[5:].split(";")[0] or "application/octet-stream"
    if ";base64" in header:
        return mime, base64.b64decode(payload)
    return mime, urllib.parse.unquote_to_bytes(payload)


def pack_gltf_to_glb(gltf_bytes: bytes, base_url: str, downloader: Callable[[str], bytes]) -> bytes:
    """Embed every external buffer and image into a single GLB binary."""
    doc: dict[str, Any] = json.loads(gltf_bytes.decode("utf-8"))
    chunks: list[bytes] = []
    total = 0

    def append(data: bytes, align: int = 4) -> int:
        nonlocal total
        pad = (-total) % align
        if pad:
            chunks.append(b"\x00" * pad)
            total += pad
        offset = total
        chunks.append(data)
        total += len(data)
        return offset

    def resolve(uri: str) -> tuple[str | None, bytes]:
        if uri.startswith("data:"):
            return _decode_data_uri(uri)
        full = urllib.parse.urljoin(base_url.rstrip("/") + "/", uri)
        return None, downloader(full)

    buffers = doc.get("buffers") or []
    if buffers:
        buffer_offsets: list[int] = []
        for buf in buffers:
            uri = buf.get("uri")
            if uri is None:
                # Already-embedded buffer; re-pack its bytes from bufferView-free data
                # is impossible without raw bytes, so treat as empty and let caller fail.
                buffer_offsets.append(0)
                continue
            _, data = resolve(uri)
            expected = buf.get("byteLength")
            if expected is not None and len(data) < expected:
                raise ValueError(f"buffer shorter than byteLength: {len(data)} < {expected}")
            buffer_offsets.append(append(data[:expected] if expected else data, 4))
            buf.pop("uri", None)
            buf["byteLength"] = expected if expected is not None else len(data)

        for bv in doc.get("bufferViews", []):
            bi = bv.get("buffer", 0)
            bv["byteOffset"] = bv.get("byteOffset", 0) + buffer_offsets[bi]
            bv["buffer"] = 0

        # Collapse multiple buffers into buffer 0. If there was more than one,
        # byteLength of buffer 0 must cover all concatenated regions; we rebuild
        # bufferViews to point at their data slices within the merged region.
        if len(buffers) > 1:
            merged = bytearray()
            new_bvs = []
            for bv in doc.get("bufferViews", []):
                old_bi = bv.get("buffer", 0)
                # We already rewrote buffer->0; can't recover original index here,
                # so multi-buffer glTFs are handled before rewrite instead.
                new_bvs.append(bv)
            raise ValueError("multi-buffer glTF not supported")
        doc["buffers"] = [{"byteLength": total}]

    for img in doc.get("images", []):
        uri = img.get("uri")
        if uri is None:
            continue
        mime, data = resolve(uri)
        if mime is None:
            mime = img.get("mimeType") or mimetypes.guess_type(uri)[0] or "image/png"
        if not doc.get("buffers"):
            doc["buffers"] = [{"byteLength": 0}]
        offset = append(data, 4)
        bv_index = len(doc.setdefault("bufferViews", []))
        doc["bufferViews"].append({"buffer": 0, "byteOffset": offset, "byteLength": len(data)})
        img.pop("uri", None)
        img["bufferView"] = bv_index
        img["mimeType"] = mime
        doc["buffers"][0]["byteLength"] = total

    if doc.get("buffers"):
        doc["buffers"][0]["byteLength"] = total

    bin_data = b"".join(chunks)
    return encode_glb(doc, bin_data)


def encode_glb(doc: dict[str, Any], bin_data: bytes) -> bytes:
    json_bytes = json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    json_pad = (-len(json_bytes)) % 4
    json_bytes += b" " * json_pad
    bin_pad = (-len(bin_data)) % 4
    bin_bytes = bin_data + b"\x00" * bin_pad

    has_bin = len(bin_bytes) > 0
    total = 12 + 8 + len(json_bytes) + ((8 + len(bin_bytes)) if has_bin else 0)
    out = bytearray()
    out += struct.pack("<4sII", GLB_MAGIC, 2, total)
    out += struct.pack("<II", len(json_bytes), CHUNK_JSON)
    out += json_bytes
    if has_bin:
        out += struct.pack("<II", len(bin_bytes), CHUNK_BIN)
        out += bin_bytes
    return bytes(out)


def parse_glb(data: bytes) -> tuple[dict[str, Any], bytes]:
    """Validate GLB container and return (json_doc, bin_chunk)."""
    if len(data) < 20:
        raise ValueError("GLB too short")
    magic, version, length = struct.unpack("<4sII", data[:12])
    if magic != GLB_MAGIC:
        raise ValueError(f"bad GLB magic: {magic!r}")
    if version != 2:
        raise ValueError(f"unsupported GLB version: {version}")
    if length != len(data):
        raise ValueError(f"GLB length mismatch: header {length} vs actual {len(data)}")
    offset = 12
    doc: dict[str, Any] | None = None
    bin_chunk = b""
    while offset < length:
        if offset + 8 > length:
            raise ValueError("truncated chunk header")
        chunk_len, chunk_type = struct.unpack("<II", data[offset:offset + 8])
        offset += 8
        if offset + chunk_len > length:
            raise ValueError("truncated chunk data")
        payload = data[offset:offset + chunk_len]
        offset += chunk_len
        if doc is None:
            if chunk_type != CHUNK_JSON:
                raise ValueError("first chunk is not JSON")
            doc = json.loads(payload.decode("utf-8"))
        elif chunk_type == CHUNK_BIN:
            bin_chunk = payload
    if doc is None:
        raise ValueError("missing JSON chunk")
    return doc, bin_chunk


def is_self_contained(doc: dict[str, Any]) -> bool:
    for buf in doc.get("buffers", []):
        if "uri" in buf:
            return False
    for img in doc.get("images", []):
        if "uri" in img:
            return False
    return True


def validate_glb_file(path: Path) -> tuple[bool, str, dict[str, Any] | None]:
    try:
        data = path.read_bytes()
        doc, _ = parse_glb(data)
        if not is_self_contained(doc):
            return False, "contains external uri references", doc
        if not doc.get("meshes"):
            return False, "no meshes", doc
        return True, "ok", doc
    except Exception as exc:
        return False, str(exc), None


# ---------------------------------------------------------------------------
# Metadata extraction
# ---------------------------------------------------------------------------

def _mat_mul(a: list[float], b: list[float]) -> list[float]:
    """Multiply two column-major 4x4 matrices."""
    out = [0.0] * 16
    for col in range(4):
        for row in range(4):
            out[col * 4 + row] = sum(a[k * 4 + row] * b[col * 4 + k] for k in range(4))
    return out


def _node_matrix(node: dict[str, Any]) -> list[float]:
    if "matrix" in node and len(node["matrix"]) == 16:
        return [float(v) for v in node["matrix"]]
    tx, ty, tz = (float(v) for v in node.get("translation", [0.0, 0.0, 0.0]))
    qx, qy, qz, qw = (float(v) for v in node.get("rotation", [0.0, 0.0, 0.0, 1.0]))
    sx, sy, sz = (float(v) for v in node.get("scale", [1.0, 1.0, 1.0]))
    xx, yy, zz = qx * qx, qy * qy, qz * qz
    xy, xz, yz = qx * qy, qx * qz, qy * qz
    wx, wy, wz = qw * qx, qw * qy, qw * qz
    # Column-major T * R * S
    return [
        (1 - 2 * (yy + zz)) * sx, (2 * (xy + wz)) * sx, (2 * (xz - wy)) * sx, 0.0,
        (2 * (xy - wz)) * sy, (1 - 2 * (xx + zz)) * sy, (2 * (yz + wx)) * sy, 0.0,
        (2 * (xz + wy)) * sz, (2 * (yz - wx)) * sz, (1 - 2 * (xx + yy)) * sz, 0.0,
        tx, ty, tz, 1.0,
    ]


def _transform_point(m: list[float], p: tuple[float, float, float]) -> tuple[float, float, float]:
    x, y, z = p
    return (
        m[0] * x + m[4] * y + m[8] * z + m[12],
        m[1] * x + m[5] * y + m[9] * z + m[13],
        m[2] * x + m[6] * y + m[10] * z + m[14],
    )


def extract_metadata(path: Path, doc: dict[str, Any]) -> dict[str, Any]:
    animations = [str(a.get("name", f"anim_{i}")) for i, a in enumerate(doc.get("animations", []))]
    accessors = doc.get("accessors", [])
    nodes = doc.get("nodes", [])
    mins = [float("inf")] * 3
    maxs = [float("-inf")] * 3
    found = False

    def visit(node_idx: int, parent: list[float], stack: set[int]) -> None:
        nonlocal found
        if node_idx < 0 or node_idx >= len(nodes) or node_idx in stack:
            return
        node = nodes[node_idx]
        world = _mat_mul(parent, _node_matrix(node))
        stack = stack | {node_idx}
        mesh_idx = node.get("mesh")
        if mesh_idx is not None and mesh_idx < len(doc.get("meshes", [])):
            for prim in doc["meshes"][mesh_idx].get("primitives", []):
                pos_idx = (prim.get("attributes") or {}).get("POSITION")
                if pos_idx is None or pos_idx >= len(accessors):
                    continue
                acc = accessors[pos_idx]
                if "min" not in acc or "max" not in acc or len(acc["min"]) < 3 or len(acc["max"]) < 3:
                    continue
                found = True
                ax, ay, az = (float(v) for v in acc["min"][:3])
                bx, by, bz = (float(v) for v in acc["max"][:3])
                for cx in (ax, bx):
                    for cy in (ay, by):
                        for cz in (az, bz):
                            px, py, pz = _transform_point(world, (cx, cy, cz))
                            mins[0] = min(mins[0], px)
                            mins[1] = min(mins[1], py)
                            mins[2] = min(mins[2], pz)
                            maxs[0] = max(maxs[0], px)
                            maxs[1] = max(maxs[1], py)
                            maxs[2] = max(maxs[2], pz)
        for child in node.get("children", []):
            visit(child, world, stack)

    identity = [1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0]
    roots: list[int] = []
    for scene in doc.get("scenes", []):
        if scene.get("nodes"):
            roots.extend(scene["nodes"])
            break
    if not roots:
        roots = list(range(len(nodes)))
    for root in roots:
        visit(root, identity, set())

    if not found:
        # Fallback: raw mesh accessor bounds without scene traversal
        for mesh in doc.get("meshes", []):
            for prim in mesh.get("primitives", []):
                pos_idx = (prim.get("attributes") or {}).get("POSITION")
                if pos_idx is None or pos_idx >= len(accessors):
                    continue
                acc = accessors[pos_idx]
                if "min" in acc and "max" in acc and len(acc["min"]) >= 3 and len(acc["max"]) >= 3:
                    found = True
                    for i in range(3):
                        mins[i] = min(mins[i], float(acc["min"][i]))
                        maxs[i] = max(maxs[i], float(acc["max"][i]))
    if found:
        dims = {
            "width": round(maxs[0] - mins[0], 3),
            "height": round(maxs[1] - mins[1], 3),
            "depth": round(maxs[2] - mins[2], 3),
        }
    else:
        dims = {"width": 0.0, "height": 0.0, "depth": 0.0}
    size_kb = round(path.stat().st_size / 1024.0, 1)
    return {"animations": animations, "dimensions": dims, "size_kb": size_kb}


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def process_asset(spec: dict[str, Any], downloader: Downloader, force: bool) -> tuple[dict[str, Any], str]:
    out_path = MODELS_DIR / f"{spec['id']}.glb"
    status = "skipped"

    existing_ok = False
    existing_doc: dict[str, Any] | None = None
    if out_path.exists() and not force:
        ok, _reason, doc = validate_glb_file(out_path)
        if ok and doc is not None:
            existing_ok = True
            existing_doc = doc

    if existing_ok and existing_doc is not None:
        meta = extract_metadata(out_path, existing_doc)
    else:
        status = "fetched"
        url = spec["_url"]
        filename = spec["_filename"]
        try:
            raw = downloader.get(url)
        except FileNotFoundError:
            raise RuntimeError(f"[{spec['id']}] source file not found: {url}")
        if raw[:4] == GLB_MAGIC:
            # Already a self-contained binary glTF (.glb)
            glb_bytes = raw
        else:
            # glTF JSON with external .bin / texture .png -> pack into one GLB
            base_url = url.rsplit("/", 1)[0]
            glb_bytes = pack_gltf_to_glb(raw, base_url, downloader.get)
        doc, _ = parse_glb(glb_bytes)
        if not is_self_contained(doc):
            raise RuntimeError(f"[{spec['id']}] packed GLB still references external URIs")
        if not doc.get("meshes"):
            raise RuntimeError(f"[{spec['id']}] GLB has no meshes")
        tmp_path = out_path.with_suffix(".glb.tmp")
        tmp_path.write_bytes(glb_bytes)
        tmp_path.replace(out_path)
        meta = extract_metadata(out_path, doc)

    entry = {
        "id": spec["id"],
        "name": spec["name"],
        "zh_name": spec["zh_name"],
        "category": spec["category"],
        "theme": spec["theme"],
        "tags": spec["tags"],
        "source": spec["source"],
        "file": f"models/{spec['id']}.glb",
        "thumbnail": f"thumbnails/{spec['id']}.png",
        "license": "CC0-1.0",
        "animations": meta["animations"],
        "dimensions": meta["dimensions"],
        "description": spec["description"],
        "size_kb": meta["size_kb"],
    }
    return entry, status


LICENSE_TEXT = """\
CC0 1.0 Universal (Public Domain Dedication)
===========================================

All 3D models in this library are released under the Creative Commons CC0 1.0
Universal Public Domain Dedication: https://creativecommons.org/publicdomain/zero/1.0/

You are free to copy, modify, distribute and perform the work, even for
commercial purposes, all without asking permission. No attribution is required,
but we are delighted to credit the original creators:

KayKit (Kay Lousberg) - https://kaylousberg.itch.io/
  - KayKit Character Pack: Adventures 1.0
  - KayKit Character Pack: Skeletons 1.0
  - KayKit Dungeon Remastered 1.0
  - KayKit Space Base Bits 1.0
  - KayKit City Builder Bits 1.0
  Licensed under CC0 1.0 Universal.

Quaternius - https://quaternius.com/
  - Animals Pack
  - Mech Pack
  - Spaceships Pack
  - Simple Nature Pack
  - Platformer Game Pack
  Licensed under CC0 1.0 Universal.

Source mirrors:
  https://github.com/KayKit-Game-Assets
  https://github.com/trebeljahr/quaternius-showcase

All files were normalized into self-contained binary glTF (.glb) with embedded
buffers and textures. Thumbnails were rendered for preview purposes only.
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch curated CC0 assets into assets_library/")
    parser.add_argument("--force", action="store_true", help="Re-download and rebuild every asset")
    args = parser.parse_args()

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    (LIB_DIR / "thumbnails").mkdir(parents=True, exist_ok=True)

    downloader = Downloader()
    catalog: list[dict[str, Any]] = []
    failures: list[tuple[str, str]] = []
    fetched = skipped = 0

    for spec in ASSETS:
        try:
            entry, status = process_asset(spec, downloader, args.force)
        except Exception as exc:
            failures.append((spec["id"], str(exc)))
            print(f"[FAIL] {spec['id']}: {exc}", file=sys.stderr)
            continue
        catalog.append(entry)
        if status == "fetched":
            fetched += 1
        else:
            skipped += 1
        dims = entry["dimensions"]
        print(
            f"[{status:7s}] {entry['id']:26s} {entry['size_kb']:8.1f} KB  "
            f"dims=({dims['width']:.2f}, {dims['height']:.2f}, {dims['depth']:.2f})  "
            f"anims={len(entry['animations'])}"
        )

    CATALOG_PATH.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    LICENSE_PATH.write_text(LICENSE_TEXT, encoding="utf-8")

    print(f"\nDone: {len(catalog)} assets in catalog ({fetched} fetched, {skipped} skipped, {len(failures)} failed).")
    if failures:
        for aid, reason in failures:
            print(f"  FAILED {aid}: {reason}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
