"""仮想敵データを作る。

使用率取得アプリ（C:/Users/yt/usage-fetch）のキャッシュと、pokechan-calc の図鑑・技データから、
使用率上位100種を「仮想敵」として data/threats.json に書き出す。

  上位 1〜30位 … 重み3
  上位31〜50位 … 重み2
  上位51〜100位… 重み1

1匹をメガシンカの有無で分け（メガストーンの採用率で按分）、採用率10%以上の攻撃技を持たせる。
攻撃パターン（特化・無振り・こだわり・積み・珠）は JS 側（engine.js）と tune.py がこのデータから組み立てる。

使い方:  python build_data.py            （最新シーズン・シングル）
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
USAGE = Path("C:/Users/yt/usage-fetch/data/usage")
CALC = Path("C:/Users/yt/pokechan-calc/data")
OUT = ROOT / "data"

TIERS = [  # (上限順位, 重み, 名前)
    (30, 3, "上位1〜30位"),
    (50, 2, "31〜50位"),
    (100, 1, "51〜100位"),
]
MOVE_MIN_RATE = 10.0     # これ未満の採用率の技は仮想敵の技として持たせない
MEGA_MIN_SHARE = 10.0    # メガストーンの採用率がこれ未満ならメガ形態を作らない
SETUP_MOVES = {"つるぎのまい": 2, "りゅうのまい": 1}  # 積み技 → 攻撃ランク上昇
SETUP_MIN_RATE = 5.0

TYPE_JA = {
    "ノーマル": "Normal", "かくとう": "Fighting", "ひこう": "Flying", "どく": "Poison",
    "じめん": "Ground", "いわ": "Rock", "むし": "Bug", "ゴースト": "Ghost", "はがね": "Steel",
    "ほのお": "Fire", "みず": "Water", "くさ": "Grass", "でんき": "Electric",
    "エスパー": "Psychic", "こおり": "Ice", "ドラゴン": "Dragon", "あく": "Dark",
    "フェアリー": "Fairy",
}
CAT_JA = {"物理": "Physical", "特殊": "Special"}

#: 連続技（1発あたりの威力, 想定ヒット数）。2〜5回技は3回で数える（期待値3.1回）。
#: スキルリンクなら5回にする（engine 側）。
MULTI_HIT = {
    "みずしゅりけん": (15, 3, "2-5"), "スケイルショット": (25, 3, "2-5"),
    "つららばり": (25, 3, "2-5"), "ロックブラスト": (25, 3, "2-5"),
    "タネマシンガン": (25, 3, "2-5"), "ミサイルばり": (25, 3, "2-5"),
    "スイープビンタ": (25, 3, "2-5"), "ダブルウイング": (40, 2, "2"),
    "ドラゴンアロー": (50, 2, "2"), "ダブルアタック": (35, 2, "2"),
    "ダブルパンツァー": (60, 2, "2"), "ギアソーサー": (50, 2, "2"),
    "すいりゅうれんだ": (25, 3, "3"), "トリプルダイブ": (30, 3, "3"),
}
#: トリプルアクセルは 20/40/60 の3発
TRIPLE_AXEL = {"トリプルアクセル": [20, 40, 60]}
#: 体重で威力が決まる技（engine 側で計算）
WEIGHT_MOVES = {"くさむすび": "target", "けたぐり": "target",
                "ヘビーボンバー": "ratio", "ヒートスタンプ": "ratio"}
#: 威力を決め打ちできない・ダメージ固定の技は仮想敵から外す
SKIP_MOVES = {"ミラーコート", "カウンター", "メタルバースト", "がむしゃら", "いのちがけ",
              "ハサミギロチン", "じわれ", "つのドリル", "ぜったいれいど", "エレキボール",
              "ジャイロボール", "ちきゅうなげ", "ナイトヘッド", "いかりのまえば", "カタストロフィ",
              "イカサマ", "ボディプレス"}
#: 反動技（すてみ の対象）
RECOIL = {"すてみタックル", "フレアドライブ", "ブレイブバード", "ウッドハンマー", "ワイルドボルト",
          "もろはのずつき", "ウェーブタックル", "とびひざげり", "とびげり", "アフロブレイク",
          "ボルテッカー", "ウェーブタックル"}



# 攻撃側として使う姿（本人の指摘・2026-12-08「シールドフォルムで攻撃することはなく、ブレードフォルムでしか攻撃しない」）
# バトルスイッチ：攻撃技を出すとブレードフォルムになってから殴る
ATTACK_FORM = {"0681-00": "0681-01"}   # ギルガルド（シールド）→ ギルガルド（ブレード）

def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def current_season() -> int:
    return int(load(USAGE / "_season.json")["season"])


def mega_for(stone: str, base_ja: str, megas: list[dict]) -> dict | None:
    """メガストーン名 → メガ形態。Ｘ/Ｙ/Ｚ は末尾の文字で合わせる。"""
    cands = [m for m in megas if m["base_ja"] == base_ja]
    if not cands:
        return None
    suf = stone[-1] if stone[-1] in "ＸＹＺ" else ""
    if suf:
        hit = [m for m in cands if m["name_ja"].endswith(suf)]
        return hit[0] if hit else None
    plain = [m for m in cands if m["name_ja"][-1] not in "ＸＹＺ"]
    return plain[0] if plain else None


def main() -> int:
    season = current_season()
    rule = 0
    ranking = load(USAGE / f"_ranking_s{season}_r{rule}.json")["rank"]
    species = load(CALC / "species.json")
    by_key = {s["key"]: s for s in species}
    megas = [s for s in species if s["is_mega"]]
    rom = {m["name_ja"]: m for m in load(CALC / "moves_rom.json").values()}

    keys = sorted(ranking, key=ranking.get)[: TIERS[-1][0]]
    attackers = []
    unknown: list[str] = []
    data_date = None
    for key in keys:
        rank = ranking[key]
        weight, tier = next((w, n) for lim, w, n in TIERS if rank <= lim)
        f = USAGE / f"{key}_s{season}_r{rule}.json"
        if not f.exists():
            unknown.append(f"使用率なし {key}")
            continue
        u = load(f)
        data_date = data_date or u.get("data_date")
        base = by_key.get(key)
        if not base:
            unknown.append(f"図鑑なし {key} {u['name_ja']}")
            continue

        items = {i["name"]: i["rate"] for i in u.get("items", [])}
        abilities = [(a["name"], a["rate"]) for a in u.get("abilities", [])]
        moves = []
        setup = {}
        for m in u.get("moves", []):
            name = m["name"]
            if name in SETUP_MOVES and m["rate"] >= SETUP_MIN_RATE:
                setup[name] = {"stages": SETUP_MOVES[name], "rate": m["rate"]}
            if m["category"] not in CAT_JA or m["rate"] < MOVE_MIN_RATE or name in SKIP_MOVES:
                continue
            r = rom.get(name, {})
            mv = {
                "name": name, "rate": m["rate"],
                "type": TYPE_JA.get(m["type"], r.get("type")),
                "cat": CAT_JA[m["category"]],
                "power": m["power"] or r.get("power") or 0,
                "contact": bool(r.get("contact")), "flag": r.get("flag", ""),
                "recoil": name in RECOIL,
            }
            if name in MULTI_HIT:
                p, hits, label = MULTI_HIT[name]
                mv.update(power=p, hits=hits, hitsLabel=label)
            if name in TRIPLE_AXEL:
                mv.update(power=20, powers=TRIPLE_AXEL[name])
            if name in WEIGHT_MOVES:
                mv["weightMove"] = WEIGHT_MOVES[name]
            if name == "はたきおとす":
                mv["knockOff"] = True  # 相手が持ち物ありなら1.5倍
            if not mv["power"] and "weightMove" not in mv:
                unknown.append(f"威力不明 {u['name_ja']} {name}")
                continue
            moves.append(mv)
        if not moves:
            continue

        spreads = u.get("spreads", [])

        def share(stat: str) -> float:
            return round(sum(s["rate"] for s in spreads
                             if any(c["stat"] == stat and c["value"] == "32" for c in s["chips"])), 1)

        # 形態の振り分け：メガストーン（採用率で按分）と、それ以外の持ち物
        variants = []
        stone_total = 0.0
        for item, rate in items.items():
            if "ナイト" not in item or rate < MEGA_MIN_SHARE:
                continue
            mg = mega_for(item, base["base_ja"], megas)
            if not mg:
                unknown.append(f"メガ対応なし {u['name_ja']} {item}")
                continue
            stone_total += rate
            variants.append({"form": mg, "share": rate, "mega": True,
                             "ability": mg["abilities_ja"][0], "abilityRate": 100.0})
        rest = max(0.0, 100.0 - sum(r for i, r in items.items() if "ナイト" in i))
        if rest >= MEGA_MIN_SHARE or not variants:
            ab, ar = abilities[0] if abilities else (base["abilities_ja"][0], 100.0)
            variants.append({"form": base, "share": round(rest, 1), "mega": False,
                             "ability": ab, "abilityRate": ar})

        for v in variants:
            form = v["form"]
            # 攻撃するときだけ姿が変わる種は、攻撃側の数値をその姿にする（ギルガルドはブレードフォルムでしか殴らない）
            if form["key"] in ATTACK_FORM:
                form = next(s2 for s2 in species if s2["key"] == ATTACK_FORM[form["key"]])
            entry = {
                "id": form["key"], "baseKey": key, "name": form["name_ja"],
                "rank": rank, "tier": tier, "tierWeight": weight,
                "share": v["share"], "weight": round(weight * v["share"] / 100, 3),
                "mega": v["mega"], "types": form["types"], "stats": form["stats"],
                "weightKg": form.get("weight_kg"),
                "ability": v["ability"], "abilityRate": v["abilityRate"],
                "shareA32": share("A"), "shareC32": share("C"),
                "moves": moves, "setup": setup,
                "items": {} if v["mega"] else {
                    k: items[k] for k in ("こだわりハチマキ", "こだわりメガネ", "いのちのたま")
                    if items.get(k, 0) >= 3.0},
            }
            attackers.append(entry)

    # 防御側として選べるのは図鑑の全種（ギルガルドは受けるときシールドフォルムのまま）（メガ含む）。使用率データにある種は第1特性を採用率順に。
    defenders = []
    for s in species:
        uf = USAGE / f"{s['key']}_s{season}_r{rule}.json"
        abl = list(s["abilities_ja"])
        if uf.exists() and not s["is_mega"]:
            ua = [a["name"] for a in load(uf).get("abilities", []) if a["rate"] > 0]
            abl = ua + [a for a in abl if a not in ua]
        defenders.append({"key": s["key"], "name": s["name_ja"], "types": s["types"],
                          "stats": s["stats"], "abilities": abl, "weightKg": s.get("weight_kg"),
                          "rank": ranking.get(s["key"])})

    OUT.mkdir(exist_ok=True)
    meta = {"season": season, "rule": "シングル", "dataDate": data_date,
            "built": time.strftime("%Y-%m-%d %H:%M"),
            "tiers": [{"max": a, "weight": w, "name": n} for a, w, n in TIERS],
            "moveMinRate": MOVE_MIN_RATE, "megaMinShare": MEGA_MIN_SHARE}
    (OUT / "threats.json").write_text(
        json.dumps({"meta": meta, "attackers": attackers, "defenders": defenders},
                   ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    abil = sorted({a["ability"] for a in attackers})
    print(f"season {season} / {data_date} / 仮想敵 {len(attackers)}体（{len(keys)}種）")
    print("攻撃側の特性:", " ".join(abil))
    for x in unknown:
        print("  !", x)
    return 0


if __name__ == "__main__":
    sys.exit(main())
