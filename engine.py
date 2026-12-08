"""耐久調整の計算エンジン（Python版）。web/engine.js と同じ計算をする。

ダメージ式は Gen5 以降の実装に合わせている（pokechan-calc/calc.py と同じ丸め順）。

    基礎 = floor(floor(floor(22 × 威力 × 攻撃 / 防御) / 50) + 2)     ← +2 を省かない
    → 天候 → 乱数(85〜100%) → タイプ一致 → 相性 → 最終補正(4096分母)

「火力指数 × 0.44 と H×B を比べる」近似は +2 と丸めを落としているので、
ここでは仮想敵ごとに16通りの乱数をそのまま出して判定する。
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# ---------------------------------------------------------------- 丸め


def poke_round(x: float) -> int:
    """ちょうど0.5は切り捨てる丸め。"""
    return math.ceil(x) if x % 1 > 0.5 else math.floor(x)


def chain(mods) -> int:
    m = 4096
    for mod in mods:
        if mod != 4096:
            m = (m * mod + 2048) >> 12
    return m


def apply_mod(v: int, mod: int) -> int:
    return poke_round(v * mod / 4096)


# ---------------------------------------------------------------- 実数値

NATURES = {  # 名前: (上昇, 下降)  A B C D S
    "がんばりや": (None, None), "さみしがり": ("A", "B"), "ゆうかん": ("A", "S"),
    "いじっぱり": ("A", "C"), "やんちゃ": ("A", "D"), "ずぶとい": ("B", "A"),
    "すなお": (None, None), "のんき": ("B", "S"), "わんぱく": ("B", "C"),
    "のうてんき": ("B", "D"), "おくびょう": ("S", "A"), "せっかち": ("S", "B"),
    "まじめ": (None, None), "ようき": ("S", "C"), "むじゃき": ("S", "D"),
    "ひかえめ": ("C", "A"), "おっとり": ("C", "B"), "れいせい": ("C", "S"),
    "てれや": (None, None), "うっかりや": ("C", "D"), "おだやか": ("D", "A"),
    "おとなしい": ("D", "B"), "なまいき": ("D", "S"), "しんちょう": ("D", "C"),
    "きまぐれ": (None, None),
}
STAT_IDX = {"H": 0, "A": 1, "B": 2, "C": 3, "D": 4, "S": 5}


def nature_mult(nature: str, stat: str) -> float:
    up, down = NATURES.get(nature, (None, None))
    return 1.1 if up == stat else 0.9 if down == stat else 1.0


def hp_stat(base: int, pt: int) -> int:
    if base == 1:
        return 1
    return math.floor((2 * base + 31) * 50 / 100 + 60) + pt


def other_stat(base: int, pt: int, mult: float) -> int:
    return math.floor((math.floor((2 * base + 31) * 50 / 100) + 5 + pt) * mult)


def rank_stat(v: int, r: int) -> int:
    if r >= 0:
        return math.floor(v * (2 + r) / 2)
    return math.floor(v * 2 / (2 - r))


# ---------------------------------------------------------------- 相性表

TYPES = ["Normal", "Fire", "Water", "Electric", "Grass", "Ice", "Fighting", "Poison", "Ground",
         "Flying", "Psychic", "Bug", "Rock", "Ghost", "Dragon", "Dark", "Steel", "Fairy"]
TYPE_JA = {"Normal": "ノーマル", "Fire": "ほのお", "Water": "みず", "Electric": "でんき",
           "Grass": "くさ", "Ice": "こおり", "Fighting": "かくとう", "Poison": "どく",
           "Ground": "じめん", "Flying": "ひこう", "Psychic": "エスパー", "Bug": "むし",
           "Rock": "いわ", "Ghost": "ゴースト", "Dragon": "ドラゴン", "Dark": "あく",
           "Steel": "はがね", "Fairy": "フェアリー"}
# 攻撃タイプ: {防御タイプ: 倍率}（1倍は省略）
CHART = {
    "Normal": {"Rock": .5, "Ghost": 0, "Steel": .5},
    "Fire": {"Fire": .5, "Water": .5, "Grass": 2, "Ice": 2, "Bug": 2, "Rock": .5, "Dragon": .5, "Steel": 2},
    "Water": {"Fire": 2, "Water": .5, "Grass": .5, "Ground": 2, "Rock": 2, "Dragon": .5},
    "Electric": {"Water": 2, "Electric": .5, "Grass": .5, "Ground": 0, "Flying": 2, "Dragon": .5},
    "Grass": {"Fire": .5, "Water": 2, "Grass": .5, "Poison": .5, "Ground": 2, "Flying": .5, "Bug": .5,
              "Rock": 2, "Dragon": .5, "Steel": .5},
    "Ice": {"Fire": .5, "Water": .5, "Grass": 2, "Ice": .5, "Ground": 2, "Flying": 2, "Dragon": 2, "Steel": .5},
    "Fighting": {"Normal": 2, "Ice": 2, "Poison": .5, "Flying": .5, "Psychic": .5, "Bug": .5, "Rock": 2,
                 "Ghost": 0, "Dark": 2, "Steel": 2, "Fairy": .5},
    "Poison": {"Grass": 2, "Poison": .5, "Ground": .5, "Rock": .5, "Ghost": .5, "Steel": 0, "Fairy": 2},
    "Ground": {"Fire": 2, "Electric": 2, "Grass": .5, "Poison": 2, "Flying": 0, "Bug": .5, "Rock": 2, "Steel": 2},
    "Flying": {"Electric": .5, "Grass": 2, "Fighting": 2, "Bug": 2, "Rock": .5, "Steel": .5},
    "Psychic": {"Fighting": 2, "Poison": 2, "Psychic": .5, "Dark": 0, "Steel": .5},
    "Bug": {"Fire": .5, "Grass": 2, "Fighting": .5, "Poison": .5, "Flying": .5, "Psychic": 2, "Ghost": .5,
            "Dark": 2, "Steel": .5, "Fairy": .5},
    "Rock": {"Fire": 2, "Ice": 2, "Fighting": .5, "Ground": .5, "Flying": 2, "Bug": 2, "Steel": .5},
    "Ghost": {"Normal": 0, "Psychic": 2, "Ghost": 2, "Dark": .5},
    "Dragon": {"Dragon": 2, "Steel": .5, "Fairy": 0},
    "Dark": {"Fighting": .5, "Psychic": 2, "Ghost": 2, "Dark": .5, "Fairy": .5},
    "Steel": {"Fire": .5, "Water": .5, "Electric": .5, "Ice": 2, "Rock": 2, "Steel": .5, "Fairy": 2},
    "Fairy": {"Fire": .5, "Fighting": 2, "Poison": .5, "Dragon": 2, "Dark": 2, "Steel": .5},
}


def effectiveness(move_type: str, def_types: list[str]) -> float:
    e = 1.0
    for t in def_types:
        e *= CHART.get(move_type, {}).get(t, 1)
    return e


# ---------------------------------------------------------------- 特性

SKINS = {"スカイスキン": "Flying", "フェアリースキン": "Fairy", "フリーズスキン": "Ice",
         "エレキスキン": "Electric", "ドラゴンスキン": "Dragon"}
MOLD_BREAKERS = {"かたやぶり", "ターボブレイズ", "テラボルテージ"}
SUN = {"ひでり", "メガソーラー"}
RAIN = {"あめふらし"}
#: 防御側の特性で無効になるタイプ
IMMUNE = {"ふゆう": "Ground", "もらいび": "Fire", "こんがりボディ": "Fire", "ちょすい": "Water",
          "よびみず": "Water", "かんそうはだ": "Water", "ちくでん": "Electric", "ひらいしん": "Electric",
          "でんきエンジン": "Electric", "そうしょく": "Grass", "どしょく": "Ground"}
#: 防御側の特性のうち、計算に入れているもの（画面の説明用）
DEF_ABILITY_NOTE = {
    "マルチスケイル": "HP満タンなら半減", "ファントムガード": "HP満タンなら半減",
    "フィルター": "ばつぐん0.75倍", "ハードロック": "ばつぐん0.75倍", "プリズムアーマー": "ばつぐん0.75倍",
    "あついしぼう": "炎・氷の攻撃半減", "たいねつ": "炎半減", "すいほう": "炎半減",
    "ファーコート": "物理の防御2倍", "こおりのりんぷん": "特殊半減", "もふもふ": "接触半減・炎2倍",
    "はどうのぼうご": "接触半減", "パンクロック": "音技半減", "きよめのしお": "ゴースト半減",
    "てんねん": "相手の積みを無視", "かんそうはだ": "水無効・炎1.25倍",
    **{k: f"{TYPE_JA[v]}無効" for k, v in IMMUNE.items()},
}

# ---------------------------------------------------------------- データ


def load_data(path: Path | None = None) -> dict:
    return json.loads((path or ROOT / "data" / "threats.json").read_text(encoding="utf-8"))


@dataclass
class Defender:
    stats: list[int]           # 種族値 HABCDS
    types: list[str]
    nature: str = "まじめ"
    h: int = 0
    b: int = 0
    d: int = 0
    ability: str = ""
    item: str = "その他"        # とつげきチョッキ / しんかのきせき / ○○のみ(半減) / なし / その他
    berry_type: str | None = None  # 半減実のタイプ
    weight_kg: float = 50.0

    def hp(self, h=None) -> int:
        return hp_stat(self.stats[0], self.h if h is None else h)

    def bstat(self, b=None) -> int:
        return other_stat(self.stats[2], self.b if b is None else b, nature_mult(self.nature, "B"))

    def dstat(self, d=None) -> int:
        return other_stat(self.stats[4], self.d if d is None else d, nature_mult(self.nature, "D"))


@dataclass
class Pattern:
    key: str          # base / max / choice / orb / setup
    label: str
    pt: int
    nature: float
    atk_mods: list[int] = field(default_factory=list)
    final_mods: list[int] = field(default_factory=list)
    rank: int = 0


def main_categories(att: dict) -> list[str]:
    """この仮想敵が物理・特殊どちらで殴ってくるか。"""
    a, c = att["stats"][1], att["stats"][3]
    if abs(a - c) >= 0.15 * max(a, c):
        return ["Physical"] if a > c else ["Special"]
    sa, sc = att.get("shareA32", 0), att.get("shareC32", 0)
    if sa >= 25 and sc >= 25:
        return ["Physical", "Special"]
    return ["Physical"] if sa >= sc else ["Special"]


def patterns(att: dict, cat: str) -> list[Pattern]:
    """攻撃パターン：無振り・特化・こだわり・珠・積み。"""
    phys = cat == "Physical"
    s = "A" if phys else "C"
    out = [Pattern("base", f"{s}無振り", 0, 1.0), Pattern("max", f"{s}特化", 32, 1.1)]
    items = att.get("items", {})
    ch = "こだわりハチマキ" if phys else "こだわりメガネ"
    if items.get(ch, 0) >= 3:
        out.append(Pattern("choice", "ハチマキ" if phys else "メガネ", 32, 1.1, atk_mods=[6144]))
    if items.get("いのちのたま", 0) >= 3:
        out.append(Pattern("orb", "珠", 32, 1.1, final_mods=[5324]))
    if phys:
        # 剣舞と竜舞の両方があるときは段階の大きい方だけ（+2を耐えれば+1も耐える）
        setups = sorted(att.get("setup", {}).items(), key=lambda kv: (-kv[1]["stages"], -kv[1]["rate"]))[:1]
        for name, v in setups:
            out.append(Pattern("setup", ("剣舞" if name == "つるぎのまい" else "竜舞") + f"+{v['stages']}",
                               32, 1.1, rank=v["stages"]))
    return out


def weight_power(mv: dict, att_w: float, def_w: float) -> int:
    if mv.get("weightMove") == "target":
        w = def_w
        return 20 if w < 10 else 40 if w < 25 else 60 if w < 50 else 80 if w < 100 else 100 if w < 200 else 120
    r = (att_w or 1) / (def_w or 1)
    return 120 if r >= 5 else 100 if r >= 4 else 80 if r >= 3 else 60 if r >= 2 else 40


def hit_rolls(power: int, atk: int, dfn: int, stab: int, eff: float, weather: int,
              bp_mods: list[int], final_mod: int) -> list[int]:
    power = max(1, apply_mod(power, chain(bp_mods)))
    base = math.floor(math.floor(math.floor(22 * power * atk / dfn) / 50) + 2)
    if weather != 4096:
        base = poke_round(base * weather / 4096)
    out = []
    for i in range(16):
        x = math.floor(base * (85 + i) / 100)
        if stab != 4096:
            x = poke_round(x * stab / 4096)
        x = math.floor(x * eff)
        out.append(max(1, apply_mod(x, final_mod)))
    return out


def damage(att: dict, mv: dict, pat: Pattern, de: Defender, h=None, b=None, d=None) -> dict:
    """1技ぶんのダメージ。hits ごとの16乱数リストを返す（連続技は各発独立）。"""
    ability = att.get("ability", "")
    dab = "" if ability in MOLD_BREAKERS else de.ability
    mtype, cat, power = mv["type"], mv["cat"], mv["power"]
    phys = cat == "Physical"
    bp_mods: list[int] = []
    atk_mods = list(pat.atk_mods)
    final_mods = list(pat.final_mods)
    weather = None
    if ability in SUN:
        weather = "sun"
    elif ability in RAIN:
        weather = "rain"

    if mv["name"] == "ウェザーボール" and weather:
        mtype, power = ("Fire" if weather == "sun" else "Water"), 100
    if ability in SKINS and mtype == "Normal":
        mtype = SKINS[ability]
        bp_mods.append(4915)
    if mv.get("weightMove"):
        power = weight_power(mv, att.get("weightKg") or 50, de.weight_kg or 50)

    eff = effectiveness(mtype, de.types)
    if IMMUNE.get(dab) == mtype:
        eff = 0
    if eff == 0:
        return {"eff": 0, "hits": [], "type": mtype}

    # 威力補正
    contact = mv.get("contact")
    # グラスメイカー：自分で張ったグラスフィールドでくさ技1.3倍（受ける側が地面にいるかは見ない・ふゆう等も1.3倍のまま）
    if ability == "グラスメイカー" and mtype == "Grass":
        bp_mods.append(5325)
    if ability == "かたいツメ" and contact:
        bp_mods.append(5325)
    if ability == "テクニシャン" and power <= 60:
        bp_mods.append(6144)
    if ability == "きれあじ" and mv.get("flag") == "切る":
        bp_mods.append(6144)
    if ability == "てつのこぶし" and mv.get("flag") == "パンチ":
        bp_mods.append(4915)
    if ability == "がんじょうあご" and mv.get("flag") == "あご":
        bp_mods.append(6144)
    if ability == "メガランチャー" and mv.get("flag") == "波動":
        bp_mods.append(6144)
    if ability == "すてみ" and mv.get("recoil"):
        bp_mods.append(4915)
    if ability == "はがねのせいしん" and mtype == "Steel":
        bp_mods.append(6144)
    if ability == "フェアリーオーラ" and mtype == "Fairy":
        bp_mods.append(5448)
    if dab == "かんそうはだ" and mtype == "Fire":
        bp_mods.append(5120)
    if mv.get("knockOff") and de.item != "なし":
        bp_mods.append(6144)

    # 攻撃補正
    if ability in ("ちからもち", "ヨガパワー") and phys:
        atk_mods.append(8192)
    if ability in ("はりきり", "ごりむちゅう") and phys:
        atk_mods.append(6144)
    if ability == "トランジスタ" and mtype == "Electric":
        atk_mods.append(5325)
    if ability == "りゅうのあぎと" and mtype == "Dragon":
        atk_mods.append(6144)
    if ability == "すいほう" and mtype == "Water":
        atk_mods.append(8192)
    if dab == "あついしぼう" and mtype in ("Fire", "Ice"):
        atk_mods.append(2048)
    if dab in ("たいねつ", "すいほう") and mtype == "Fire":
        atk_mods.append(2048)

    # 攻撃実数値
    st = "A" if phys else "C"
    raw = other_stat(att["stats"][STAT_IDX[st]], pat.pt, pat.nature)
    rank = pat.rank
    if ability == "とくじょう" and not phys:
        rank += 1
    if dab == "てんねん":
        rank = 0
    atk = apply_mod(rank_stat(raw, rank), chain(atk_mods))

    # 防御実数値
    if phys:
        dfn = de.bstat(b)
        dmods = []
        if dab == "ファーコート":
            dmods.append(8192)
    else:
        dfn = de.dstat(d)
        dmods = []
        if de.item == "とつげきチョッキ":
            dmods.append(6144)
    if de.item == "しんかのきせき":
        dmods.append(6144)
    dfn = apply_mod(dfn, chain(dmods))

    # 天候
    wm = 4096
    if weather == "sun":
        wm = 6144 if mtype == "Fire" else 2048 if mtype == "Water" else 4096
    elif weather == "rain":
        wm = 6144 if mtype == "Water" else 2048 if mtype == "Fire" else 4096

    # タイプ一致
    stab = 4096
    if mtype in att["types"] or ability in ("へんげんじざい", "リベロ"):
        stab = 8192 if ability == "てきおうりょく" else 6144

    # 最終補正
    if dab in ("マルチスケイル", "ファントムガード"):
        final_mods.append(2048)
    if dab in ("フィルター", "ハードロック", "プリズムアーマー") and eff > 1:
        final_mods.append(3072)
    if dab == "こおりのりんぷん" and not phys:
        final_mods.append(2048)
    if dab == "もふもふ":
        if contact:
            final_mods.append(2048)
        if mtype == "Fire":
            final_mods.append(8192)
    if dab == "はどうのぼうご" and contact:
        final_mods.append(2048)
    if dab == "パンクロック" and mv.get("flag") == "音":
        final_mods.append(2048)
    if dab == "きよめのしお" and mtype == "Ghost":
        final_mods.append(2048)
    if de.item == "半減実" and de.berry_type == mtype and eff > 1:
        final_mods.append(2048)
    fm = chain(final_mods)

    # 連続技
    if mv.get("powers"):
        powers = list(mv["powers"])
    else:
        n = mv.get("hits", 1)
        if ability == "スキルリンク" and mv.get("hitsLabel") == "2-5":
            n = 5
        powers = [power] * n
    hits = [hit_rolls(p, atk, dfn, stab, eff, wm, bp_mods, fm) for p in powers]
    if ability == "おやこあい":
        hits.append(hit_rolls(power, atk, dfn, stab, eff, wm, bp_mods + [1024], fm))
    # マルチスケイルは1発目だけ。2発目以降は外して計算し直す
    if dab in ("マルチスケイル", "ファントムガード") and len(hits) > 1:
        fm2 = chain(_drop_once(final_mods, 2048))
        for i in range(1, len(hits)):
            p = powers[i] if i < len(powers) else power
            extra = [1024] if (ability == "おやこあい" and i == len(hits) - 1) else []
            hits[i] = hit_rolls(p, atk, dfn, stab, eff, wm, bp_mods + extra, fm2)
    return {"eff": eff, "hits": hits, "type": mtype, "atk": atk, "def": dfn}


def _drop_once(lst, v):
    out = list(lst)
    if v in out:
        out.remove(v)
    return out


def ko_chance(hits: list[list[int]], hp: int) -> float:
    """合計ダメージがHP以上になる確率（各発の乱数は独立）。"""
    if not hits:
        return 0.0
    dist = {0: 1.0}
    for rolls in hits:
        nd: dict[int, float] = {}
        for s, p in dist.items():
            for r in rolls:
                t = min(s + r, hp)
                nd[t] = nd.get(t, 0) + p / 16
        dist = nd
    return dist.get(hp, 0.0)


def total_range(hits) -> tuple[int, int]:
    return sum(r[0] for r in hits), sum(r[-1] for r in hits)


def survives(res: dict, hp: int, mode: str = "sure") -> bool:
    if res["eff"] == 0:
        return True
    if mode == "sure":
        return total_range(res["hits"])[1] < hp
    return ko_chance(res["hits"], hp) <= 0.5


def needed(att, mv, pat, de: Defender, budget: int, mode="sure") -> dict:
    """今の振りから、耐えるのに必要な追加pt（Hだけ / B(D)だけ / 両方の最小合計）。"""
    phys = mv["cat"] == "Physical"
    cur_h, cur_x = de.h, (de.b if phys else de.d)
    other = de.d if phys else de.b
    room = budget - other

    def ok(h, x):
        r = damage(att, mv, pat, de, h=h, **({"b": x} if phys else {"d": x}))
        return survives(r, de.hp(h), mode)

    if ok(cur_h, cur_x):
        return {"now": True}
    only_h = next((h for h in range(cur_h, 33) if h + cur_x <= room and ok(h, cur_x)), None)
    only_x = next((x for x in range(cur_x, 33) if cur_h + x <= room and ok(cur_h, x)), None)
    best = None
    for h in range(cur_h, 33):
        for x in range(cur_x, 33):
            if h + x > room:
                break
            if ok(h, x):
                cost = (h - cur_h) + (x - cur_x)
                if best is None or cost < best[0]:
                    best = (cost, h, x)
                break
    return {"now": False,
            "onlyH": None if only_h is None else only_h - cur_h,
            "onlyX": None if only_x is None else only_x - cur_x,
            "best": None if best is None else {"h": best[1], "x": best[2], "cost": best[0]},
            "stat": "B" if phys else "D"}


# ---------------------------------------------------------------- 一覧と最適化

def threat_moves(att: dict, all_categories: bool = False) -> list[dict]:
    cats = ["Physical", "Special"] if all_categories else main_categories(att)
    return [m for m in att["moves"] if m["cat"] in cats]


def kills(res: dict, hp: int, mode: str) -> bool:
    return not survives(res, hp, mode)


def min_x_table(att, mv, pat, de: Defender, mode="sure") -> list[int | None]:
    """h=0..32 ごとに、耐えるのに要る B(またはD) の最小pt。届かなければ None。"""
    phys = mv["cat"] == "Physical"
    res_by_x = [damage(att, mv, pat, de, **({"b": x} if phys else {"d": x})) for x in range(33)]
    out = []
    for h in range(33):
        hp = de.hp(h)
        out.append(next((x for x in range(33) if survives(res_by_x[x], hp, mode)), None))
    return out


def evaluate(data: dict, de: Defender, budget: int, mode="sure", min_tier_weight=1) -> list[dict]:
    """仮想敵 × パターンごとに、一番痛い技と判定・必要ptを出す。"""
    rows = []
    for att in data["attackers"]:
        if att["tierWeight"] < min_tier_weight:
            continue
        for cat in main_categories(att):
            moves = [m for m in att["moves"] if m["cat"] == cat]
            if not moves:
                continue
            for pat in patterns(att, cat):
                best = None
                for mv in moves:
                    r = damage(att, mv, pat, de)
                    if r["eff"] == 0:
                        continue
                    lo, hi = total_range(r["hits"])
                    if best is None or hi > best["hi"]:
                        best = {"move": mv, "res": r, "lo": lo, "hi": hi}
                if not best:
                    continue
                hp = de.hp()
                rows.append({
                    "att": att, "cat": cat, "pat": pat, "move": best["move"],
                    "lo": best["lo"], "hi": best["hi"], "hp": hp,
                    "ko": ko_chance(best["res"]["hits"], hp),
                    "eff": best["res"]["eff"], "type": best["res"]["type"],
                    "need": needed(att, best["move"], pat, de, budget, mode),
                })
    return rows


def optimize(data: dict, de: Defender, budget: int, mode="sure", pattern_keys=("max",),
             required: list[tuple] | None = None, top=10) -> list[dict]:
    """(H,B,D) の振りを総当たりして、耐えられる仮想敵の重みが最大になる順に返す。

    仮想敵1体（×パターン）を「その形態の主力技どれを撃たれても耐える」で数える。
    required を渡すと、その (仮想敵id, パターンkey) は必ず耐える振りだけに絞る。
    """
    threats = []
    for att in data["attackers"]:
        for cat in main_categories(att):
            if not any(m["cat"] == cat for m in att["moves"]):
                continue  # その分類の技が無い（数えると常に耐える扱いになって割合が膨らむ）
            for pat in patterns(att, cat):
                if pat.key not in pattern_keys and not (required and (att["id"], pat.key) in required):
                    continue
                need_b = [0] * 33
                need_d = [0] * 33
                for mv in [m for m in att["moves"] if m["cat"] == cat]:
                    t = min_x_table(att, mv, pat, de, mode)
                    tgt = need_b if cat == "Physical" else need_d
                    for h in range(33):
                        tgt[h] = 99 if (t[h] is None or tgt[h] == 99) else max(tgt[h], t[h])
                threats.append({"id": att["id"], "name": att["name"], "pat": pat.key, "label": pat.label,
                                "w": att["weight"] / len(main_categories(att)), "b": need_b, "d": need_d,
                                "req": bool(required and (att["id"], pat.key) in required),
                                "count": pat.key in pattern_keys})
    total_w = sum(t["w"] for t in threats if t["count"])
    results = []
    for h in range(33):
        for b in range(33):
            for d in range(33):
                if h + b + d > budget:
                    break
                if any(t["req"] and (t["b"][h] > b or t["d"][h] > d) for t in threats):
                    continue
                w = sum(t["w"] for t in threats if t["count"] and t["b"][h] <= b and t["d"][h] <= d)
                results.append((w, -(h + b + d), de.hp(h) * (de.bstat(b) + de.dstat(d)), h, b, d))
    results.sort(reverse=True)
    out = []
    seen = set()
    for w, negc, bulk, h, b, d in results:
        if (h, b, d) in seen:
            continue
        seen.add((h, b, d))
        out.append({"h": h, "b": b, "d": d, "cost": -negc, "w": w, "rate": w / total_w if total_w else 0,
                    "hp": de.hp(h), "B": de.bstat(b), "D": de.dstat(d)})
        if len(out) >= top:
            break
    return out
