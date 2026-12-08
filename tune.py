"""耐久調整のコマンド版。Claude が調整を頼まれたときに使う。

例:
  python tune.py ハッサム --nature わんぱく --h 32 --b 2 --budget 34
  python tune.py メガカイリュー --nature いじっぱり --h 32 --budget 34 --item その他 --opt
  python tune.py ガブリアス --nature ようき --budget 34 --opt --require メガボーマンダ:max

  --mode sure  確定耐え（既定） / half  乱数半分以上で耐える
  --opt        振り方の候補を出す（耐えられる仮想敵の重み順）
  --require    必ず耐えたい仮想敵（名前:パターン, パターンは base/max/choice/orb/setup）
  --all        重み1（51〜100位）も一覧に出す（既定は出す）
"""

from __future__ import annotations

import argparse
import sys

import engine as E


def find_species(data, name):
    for s in data["defenders"]:
        if s["name"] == name:
            return s
    hits = [s for s in data["defenders"] if name in s["name"]]
    if len(hits) == 1:
        return hits[0]
    raise SystemExit(f"見つからない/曖昧: {name} → {[s['name'] for s in hits][:10]}")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("species")
    ap.add_argument("--nature", default="まじめ")
    ap.add_argument("--h", type=int, default=0)
    ap.add_argument("--b", type=int, default=0)
    ap.add_argument("--d", type=int, default=0)
    ap.add_argument("--budget", type=int, default=34, help="H/B/Dに使える合計pt")
    ap.add_argument("--ability", default=None)
    ap.add_argument("--item", default="その他",
                    help="その他 / なし / とつげきチョッキ / しんかのきせき / 半減実:タイプ英名")
    ap.add_argument("--mode", default="sure", choices=["sure", "half"])
    ap.add_argument("--opt", action="store_true")
    ap.add_argument("--patterns", default="max", help="最適化で数えるパターン（カンマ区切り）")
    ap.add_argument("--require", action="append", default=[])
    ap.add_argument("--min-weight", type=int, default=1)
    ap.add_argument("--only-fail", action="store_true", help="今の振りで耐えないものだけ出す")
    a = ap.parse_args()

    data = E.load_data()
    sp = find_species(data, a.species)
    item, berry = a.item, None
    if item.startswith("半減実"):
        item, berry = "半減実", item.split(":")[1]
    de = E.Defender(stats=sp["stats"], types=sp["types"], nature=a.nature, h=a.h, b=a.b, d=a.d,
                    ability=a.ability or (sp["abilities"][0] if sp["abilities"] else ""),
                    item=item, berry_type=berry, weight_kg=sp.get("weightKg") or 50)
    m = data["meta"]
    print(f"# {sp['name']}（{'/'.join(E.TYPE_JA[t] for t in sp['types'])}）{a.nature} "
          f"H{a.h} B{a.b} D{a.d} 特性:{de.ability} 持ち物:{a.item}")
    print(f"  実数値 H{de.hp()} B{de.bstat()} D{de.dstat()}  耐久指数 HB{de.hp()*de.bstat():,} "
          f"HD{de.hp()*de.dstat():,}  / データ: シーズン{m['season']} {m['dataDate']}")
    rows = E.evaluate(data, de, a.budget, a.mode, a.min_weight)
    rows.sort(key=lambda r: (-r["att"]["weight"], r["att"]["rank"], -r["hi"]))
    print("\n重み 順位 仮想敵 / パターン / 技 → ダメージ% 判定 / 耐えるのに必要な追加pt")
    for r in rows:
        nd = r["need"]
        if a.only_fail and nd.get("now"):
            continue
        hp = r["hp"]
        pct = f"{r['lo']*100/hp:.1f}-{r['hi']*100/hp:.1f}%"
        ko = r["ko"]
        verdict = "確定耐え" if r["hi"] < hp else ("確1" if ko >= 1 else f"乱1 {ko*100:.1f}%")
        if nd.get("now"):
            need = "-"
        else:
            st = nd["stat"]
            parts = []
            parts.append(f"H+{nd['onlyH']}" if nd["onlyH"] is not None else "Hのみ✗")
            parts.append(f"{st}+{nd['onlyX']}" if nd["onlyX"] is not None else f"{st}のみ✗")
            bst = nd["best"]
            parts.append(f"最小 H{bst['h']} {st}{bst['x']}(+{bst['cost']})" if bst else "予算内では無理")
            need = " / ".join(parts)
        mv = r["move"]
        hits = f"×{len(r['move'].get('powers', [])) or r['move'].get('hits', 1)}" if (mv.get('hits') or mv.get('powers')) else ""
        print(f"{r['att']['weight']:.2f} {r['att']['rank']:>3} {r['att']['name']} / {r['pat'].label} / "
              f"{mv['name']}{hits}({E.TYPE_JA[r['type']]}{'' if r['eff']==1 else ' ×%g' % r['eff']}) "
              f"→ {pct} {verdict} / {need}")

    if a.opt or a.require:
        req = set()
        for x in a.require:
            n, p = x.split(":") if ":" in x else (x, "max")
            ids = [t["id"] for t in data["attackers"] if t["name"] == n]
            if not ids:
                raise SystemExit(f"仮想敵にいない: {n}")
            req |= {(i, p) for i in ids}
        res = E.optimize(data, de, a.budget, a.mode, tuple(a.patterns.split(",")), req or None)
        print(f"\n## 振り方の候補（{a.patterns} を数える・予算{a.budget}pt）")
        if not res:
            print("  要求をすべて満たす振りは予算内にない")
        for o in res:
            print(f"  H{o['h']} B{o['b']} D{o['d']}（{o['cost']}pt）→ 実数値 {o['hp']}-{o['B']}-{o['D']} "
                  f"耐える重み {o['rate']*100:.1f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
