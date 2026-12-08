// 耐久調整の計算エンジン（JS版）。engine.py と同じ計算をする。
// 基礎ダメージ = floor(floor(floor(22×威力×攻撃/防御)/50)+2) … +2 を省かない。
// → 天候 → 乱数(85〜100%) → タイプ一致 → 相性 → 最終補正（4096分母）
'use strict';

const E = (() => {
  const pokeRound = x => (x - Math.floor(x) > 0.5 ? Math.ceil(x) : Math.floor(x));
  const chain = mods => {
    let m = 4096;
    for (const mod of mods) if (mod !== 4096) m = Math.floor((m * mod + 2048) / 4096);
    return m;
  };
  const applyMod = (v, mod) => pokeRound(v * mod / 4096);

  const NATURES = {
    'がんばりや': [null, null], 'さみしがり': ['A', 'B'], 'ゆうかん': ['A', 'S'], 'いじっぱり': ['A', 'C'],
    'やんちゃ': ['A', 'D'], 'ずぶとい': ['B', 'A'], 'すなお': [null, null], 'のんき': ['B', 'S'],
    'わんぱく': ['B', 'C'], 'のうてんき': ['B', 'D'], 'おくびょう': ['S', 'A'], 'せっかち': ['S', 'B'],
    'まじめ': [null, null], 'ようき': ['S', 'C'], 'むじゃき': ['S', 'D'], 'ひかえめ': ['C', 'A'],
    'おっとり': ['C', 'B'], 'れいせい': ['C', 'S'], 'てれや': [null, null], 'うっかりや': ['C', 'D'],
    'おだやか': ['D', 'A'], 'おとなしい': ['D', 'B'], 'なまいき': ['D', 'S'], 'しんちょう': ['D', 'C'],
    'きまぐれ': [null, null],
  };
  const STAT_IDX = { H: 0, A: 1, B: 2, C: 3, D: 4, S: 5 };
  const natureMult = (n, s) => { const [u, d] = NATURES[n] || [null, null]; return u === s ? 1.1 : d === s ? 0.9 : 1.0; };
  const hpStat = (base, pt) => (base === 1 ? 1 : Math.floor((2 * base + 31) * 50 / 100 + 60) + pt);
  const otherStat = (base, pt, mult) => Math.floor((Math.floor((2 * base + 31) * 50 / 100) + 5 + pt) * mult);
  const rankStat = (v, r) => (r >= 0 ? Math.floor(v * (2 + r) / 2) : Math.floor(v * 2 / (2 - r)));

  const TYPE_JA = {
    Normal: 'ノーマル', Fire: 'ほのお', Water: 'みず', Electric: 'でんき', Grass: 'くさ', Ice: 'こおり',
    Fighting: 'かくとう', Poison: 'どく', Ground: 'じめん', Flying: 'ひこう', Psychic: 'エスパー', Bug: 'むし',
    Rock: 'いわ', Ghost: 'ゴースト', Dragon: 'ドラゴン', Dark: 'あく', Steel: 'はがね', Fairy: 'フェアリー',
  };
  const CHART = {
    Normal: { Rock: .5, Ghost: 0, Steel: .5 },
    Fire: { Fire: .5, Water: .5, Grass: 2, Ice: 2, Bug: 2, Rock: .5, Dragon: .5, Steel: 2 },
    Water: { Fire: 2, Water: .5, Grass: .5, Ground: 2, Rock: 2, Dragon: .5 },
    Electric: { Water: 2, Electric: .5, Grass: .5, Ground: 0, Flying: 2, Dragon: .5 },
    Grass: { Fire: .5, Water: 2, Grass: .5, Poison: .5, Ground: 2, Flying: .5, Bug: .5, Rock: 2, Dragon: .5, Steel: .5 },
    Ice: { Fire: .5, Water: .5, Grass: 2, Ice: .5, Ground: 2, Flying: 2, Dragon: 2, Steel: .5 },
    Fighting: { Normal: 2, Ice: 2, Poison: .5, Flying: .5, Psychic: .5, Bug: .5, Rock: 2, Ghost: 0, Dark: 2, Steel: 2, Fairy: .5 },
    Poison: { Grass: 2, Poison: .5, Ground: .5, Rock: .5, Ghost: .5, Steel: 0, Fairy: 2 },
    Ground: { Fire: 2, Electric: 2, Grass: .5, Poison: 2, Flying: 0, Bug: .5, Rock: 2, Steel: 2 },
    Flying: { Electric: .5, Grass: 2, Fighting: 2, Bug: 2, Rock: .5, Steel: .5 },
    Psychic: { Fighting: 2, Poison: 2, Psychic: .5, Dark: 0, Steel: .5 },
    Bug: { Fire: .5, Grass: 2, Fighting: .5, Poison: .5, Flying: .5, Psychic: 2, Ghost: .5, Dark: 2, Steel: .5, Fairy: .5 },
    Rock: { Fire: 2, Ice: 2, Fighting: .5, Ground: .5, Flying: 2, Bug: 2, Steel: .5 },
    Ghost: { Normal: 0, Psychic: 2, Ghost: 2, Dark: .5 },
    Dragon: { Dragon: 2, Steel: .5, Fairy: 0 },
    Dark: { Fighting: .5, Psychic: 2, Ghost: 2, Dark: .5, Fairy: .5 },
    Steel: { Fire: .5, Water: .5, Electric: .5, Ice: 2, Rock: 2, Steel: .5, Fairy: 2 },
    Fairy: { Fire: .5, Fighting: 2, Poison: .5, Dragon: 2, Dark: 2, Steel: .5 },
  };
  const effectiveness = (t, defTypes) => defTypes.reduce((e, d) => e * ((CHART[t] || {})[d] ?? 1), 1);

  const SKINS = { 'スカイスキン': 'Flying', 'フェアリースキン': 'Fairy', 'フリーズスキン': 'Ice', 'エレキスキン': 'Electric', 'ドラゴンスキン': 'Dragon' };
  const MOLD = new Set(['かたやぶり', 'ターボブレイズ', 'テラボルテージ']);
  const SUN = new Set(['ひでり', 'メガソーラー']);
  const RAIN = new Set(['あめふらし']);
  const IMMUNE = {
    'ふゆう': 'Ground', 'もらいび': 'Fire', 'こんがりボディ': 'Fire', 'ちょすい': 'Water', 'よびみず': 'Water',
    'かんそうはだ': 'Water', 'ちくでん': 'Electric', 'ひらいしん': 'Electric', 'でんきエンジン': 'Electric',
    'そうしょく': 'Grass', 'どしょく': 'Ground',
  };
  const DEF_ABILITY_NOTE = {
    'マルチスケイル': 'HP満タンなら半減', 'ファントムガード': 'HP満タンなら半減',
    'フィルター': 'ばつぐん0.75倍', 'ハードロック': 'ばつぐん0.75倍', 'プリズムアーマー': 'ばつぐん0.75倍',
    'あついしぼう': '炎・氷の攻撃半減', 'たいねつ': '炎半減', 'すいほう': '炎半減',
    'ファーコート': '物理の防御2倍', 'こおりのりんぷん': '特殊半減', 'もふもふ': '接触半減・炎2倍',
    'はどうのぼうご': '接触半減', 'パンクロック': '音技半減', 'きよめのしお': 'ゴースト半減',
    'てんねん': '相手の積みを無視', 'かんそうはだ': '水無効・炎1.25倍',
  };
  for (const [k, v] of Object.entries(IMMUNE)) if (!DEF_ABILITY_NOTE[k]) DEF_ABILITY_NOTE[k] = TYPE_JA[v] + '無効';

  // ---------------------------------------------------------------- 防御側
  function makeDefender(o) {
    const d = { nature: 'まじめ', h: 0, b: 0, d: 0, ability: '', item: 'その他', berryType: null, weightKg: 50, ...o };
    d.hp = h => hpStat(d.stats[0], h ?? d.h);
    d.bstat = b => otherStat(d.stats[2], b ?? d.b, natureMult(d.nature, 'B'));
    d.dstat = x => otherStat(d.stats[4], x ?? d.d, natureMult(d.nature, 'D'));
    return d;
  }

  // ---------------------------------------------------------------- 攻撃側
  function mainCategories(att) {
    const a = att.stats[1], c = att.stats[3];
    if (Math.abs(a - c) >= 0.15 * Math.max(a, c)) return [a > c ? 'Physical' : 'Special'];
    const sa = att.shareA32 || 0, sc = att.shareC32 || 0;
    if (sa >= 25 && sc >= 25) return ['Physical', 'Special'];
    return [sa >= sc ? 'Physical' : 'Special'];
  }

  function patterns(att, cat) {
    const phys = cat === 'Physical', s = phys ? 'A' : 'C';
    const out = [
      { key: 'base', label: `${s}無振り`, pt: 0, nature: 1.0, atkMods: [], finalMods: [], rank: 0 },
      { key: 'max', label: `${s}特化`, pt: 32, nature: 1.1, atkMods: [], finalMods: [], rank: 0 },
    ];
    const items = att.items || {};
    if ((items[phys ? 'こだわりハチマキ' : 'こだわりメガネ'] || 0) >= 3)
      out.push({ key: 'choice', label: phys ? 'ハチマキ' : 'メガネ', pt: 32, nature: 1.1, atkMods: [6144], finalMods: [], rank: 0, rate: items[phys ? 'こだわりハチマキ' : 'こだわりメガネ'] });
    if ((items['いのちのたま'] || 0) >= 3)
      out.push({ key: 'orb', label: '珠', pt: 32, nature: 1.1, atkMods: [], finalMods: [5324], rank: 0, rate: items['いのちのたま'] });
    if (phys) for (const [name, v] of Object.entries(att.setup || {}).sort((a, b) => b[1].stages - a[1].stages || b[1].rate - a[1].rate).slice(0, 1))
      out.push({ key: 'setup', label: (name === 'つるぎのまい' ? '剣舞' : '竜舞') + '+' + v.stages, pt: 32, nature: 1.1, atkMods: [], finalMods: [], rank: v.stages, rate: v.rate });
    return out;
  }

  function weightPower(mv, attW, defW) {
    if (mv.weightMove === 'target') {
      const w = defW;
      return w < 10 ? 20 : w < 25 ? 40 : w < 50 ? 60 : w < 100 ? 80 : w < 200 ? 100 : 120;
    }
    const r = (attW || 1) / (defW || 1);
    return r >= 5 ? 120 : r >= 4 ? 100 : r >= 3 ? 80 : r >= 2 ? 60 : 40;
  }

  function hitRolls(power, atk, dfn, stab, eff, weather, bpMods, finalMod) {
    power = Math.max(1, applyMod(power, chain(bpMods)));
    let base = Math.floor(Math.floor(Math.floor(22 * power * atk / dfn) / 50) + 2);
    if (weather !== 4096) base = pokeRound(base * weather / 4096);
    const out = [];
    for (let i = 0; i < 16; i++) {
      let x = Math.floor(base * (85 + i) / 100);
      if (stab !== 4096) x = pokeRound(x * stab / 4096);
      x = Math.floor(x * eff);
      out.push(Math.max(1, applyMod(x, finalMod)));
    }
    return out;
  }

  const dropOnce = (lst, v) => { const o = lst.slice(); const i = o.indexOf(v); if (i >= 0) o.splice(i, 1); return o; };

  // 1技ぶんのダメージ。hits = 各発の16乱数（連続技は各発独立）
  function damage(att, mv, pat, de, h, b, d) {
    const ability = att.ability || '';
    const dab = MOLD.has(ability) ? '' : de.ability;
    let mtype = mv.type, power = mv.power;
    const cat = mv.cat, phys = cat === 'Physical';
    const bpMods = [], atkMods = pat.atkMods.slice(), finalMods = pat.finalMods.slice();
    const weather = SUN.has(ability) ? 'sun' : RAIN.has(ability) ? 'rain' : null;

    if (mv.name === 'ウェザーボール' && weather) { mtype = weather === 'sun' ? 'Fire' : 'Water'; power = 100; }
    if (SKINS[ability] && mtype === 'Normal') { mtype = SKINS[ability]; bpMods.push(4915); }
    if (mv.weightMove) power = weightPower(mv, att.weightKg || 50, de.weightKg || 50);

    let eff = effectiveness(mtype, de.types);
    if (IMMUNE[dab] === mtype) eff = 0;
    if (eff === 0) return { eff: 0, hits: [], type: mtype };

    const contact = mv.contact, flag = mv.flag;
    // グラスメイカー：自分で張ったグラスフィールドでくさ技1.3倍（engine.py と同じ）
    if (ability === 'グラスメイカー' && mtype === 'Grass') bpMods.push(5325);
    if (ability === 'かたいツメ' && contact) bpMods.push(5325);
    if (ability === 'テクニシャン' && power <= 60) bpMods.push(6144);
    if (ability === 'きれあじ' && flag === '切る') bpMods.push(6144);
    if (ability === 'てつのこぶし' && flag === 'パンチ') bpMods.push(4915);
    if (ability === 'がんじょうあご' && flag === 'あご') bpMods.push(6144);
    if (ability === 'メガランチャー' && flag === '波動') bpMods.push(6144);
    if (ability === 'すてみ' && mv.recoil) bpMods.push(4915);
    if (ability === 'はがねのせいしん' && mtype === 'Steel') bpMods.push(6144);
    if (ability === 'フェアリーオーラ' && mtype === 'Fairy') bpMods.push(5448);
    if (dab === 'かんそうはだ' && mtype === 'Fire') bpMods.push(5120);
    if (mv.knockOff && de.item !== 'なし') bpMods.push(6144);

    if ((ability === 'ちからもち' || ability === 'ヨガパワー') && phys) atkMods.push(8192);
    if ((ability === 'はりきり' || ability === 'ごりむちゅう') && phys) atkMods.push(6144);
    if (ability === 'トランジスタ' && mtype === 'Electric') atkMods.push(5325);
    if (ability === 'りゅうのあぎと' && mtype === 'Dragon') atkMods.push(6144);
    if (ability === 'すいほう' && mtype === 'Water') atkMods.push(8192);
    if (dab === 'あついしぼう' && (mtype === 'Fire' || mtype === 'Ice')) atkMods.push(2048);
    if ((dab === 'たいねつ' || dab === 'すいほう') && mtype === 'Fire') atkMods.push(2048);

    const st = phys ? 'A' : 'C';
    const raw = otherStat(att.stats[STAT_IDX[st]], pat.pt, pat.nature);
    let rank = pat.rank;
    if (ability === 'とくじょう' && !phys) rank += 1;
    if (dab === 'てんねん') rank = 0;
    const atk = applyMod(rankStat(raw, rank), chain(atkMods));

    let dfn; const dmods = [];
    if (phys) { dfn = de.bstat(b); if (dab === 'ファーコート') dmods.push(8192); }
    else { dfn = de.dstat(d); if (de.item === 'とつげきチョッキ') dmods.push(6144); }
    if (de.item === 'しんかのきせき') dmods.push(6144);
    dfn = applyMod(dfn, chain(dmods));

    let wm = 4096;
    if (weather === 'sun') wm = mtype === 'Fire' ? 6144 : mtype === 'Water' ? 2048 : 4096;
    else if (weather === 'rain') wm = mtype === 'Water' ? 6144 : mtype === 'Fire' ? 2048 : 4096;

    let stab = 4096;
    if (att.types.includes(mtype) || ability === 'へんげんじざい' || ability === 'リベロ')
      stab = ability === 'てきおうりょく' ? 8192 : 6144;

    if (dab === 'マルチスケイル' || dab === 'ファントムガード') finalMods.push(2048);
    if ((dab === 'フィルター' || dab === 'ハードロック' || dab === 'プリズムアーマー') && eff > 1) finalMods.push(3072);
    if (dab === 'こおりのりんぷん' && !phys) finalMods.push(2048);
    if (dab === 'もふもふ') { if (contact) finalMods.push(2048); if (mtype === 'Fire') finalMods.push(8192); }
    if (dab === 'はどうのぼうご' && contact) finalMods.push(2048);
    if (dab === 'パンクロック' && flag === '音') finalMods.push(2048);
    if (dab === 'きよめのしお' && mtype === 'Ghost') finalMods.push(2048);
    if (de.item === '半減実' && de.berryType === mtype && eff > 1) finalMods.push(2048);
    const fm = chain(finalMods);

    let powers;
    if (mv.powers) powers = mv.powers.slice();
    else {
      let n = mv.hits || 1;
      if (ability === 'スキルリンク' && mv.hitsLabel === '2-5') n = 5;
      powers = Array(n).fill(power);
    }
    const hits = powers.map(p => hitRolls(p, atk, dfn, stab, eff, wm, bpMods, fm));
    if (ability === 'おやこあい') hits.push(hitRolls(power, atk, dfn, stab, eff, wm, bpMods.concat([1024]), fm));
    if ((dab === 'マルチスケイル' || dab === 'ファントムガード') && hits.length > 1) {
      const fm2 = chain(dropOnce(finalMods, 2048));
      for (let i = 1; i < hits.length; i++) {
        const p = i < powers.length ? powers[i] : power;
        const extra = (ability === 'おやこあい' && i === hits.length - 1) ? [1024] : [];
        hits[i] = hitRolls(p, atk, dfn, stab, eff, wm, bpMods.concat(extra), fm2);
      }
    }
    return { eff, hits, type: mtype, atk, def: dfn };
  }

  function koChance(hits, hp) {
    if (!hits.length) return 0;
    if (hits.length === 1) return hits[0].filter(r => r >= hp).length / 16;
    let dist = new Map([[0, 1]]);
    for (const rolls of hits) {
      const nd = new Map();
      for (const [s, p] of dist) for (const r of rolls) {
        const t = Math.min(s + r, hp);
        nd.set(t, (nd.get(t) || 0) + p / 16);
      }
      dist = nd;
    }
    return dist.get(hp) || 0;
  }
  const totalRange = hits => [hits.reduce((s, r) => s + r[0], 0), hits.reduce((s, r) => s + r[15], 0)];
  function survives(res, hp, mode) {
    if (res.eff === 0) return true;
    if (mode === 'sure') return totalRange(res.hits)[1] < hp;
    return koChance(res.hits, hp) <= 0.5;
  }

  // ---------------------------------------------------------------- 仮想敵テーブル
  // 1行 = 仮想敵（形態）× 物理/特殊 × パターン。その形態の主力技どれを撃たれても耐えるか、で数える。
  // need[h] = Hにh振ったとき、耐えるのに要るB(またはD)の最小pt（届かなければ99）
  function buildThreats(data, de, mode) {
    const threats = [];
    for (const att of data.attackers) {
      const cats = mainCategories(att);
      for (const cat of cats) {
        const moves = att.moves.filter(m => m.cat === cat);
        if (!moves.length) continue;
        const phys = cat === 'Physical';
        for (const pat of patterns(att, cat)) {
          const need = Array(33).fill(0);
          const perMove = [];
          let immuneAll = true;
          for (const mv of moves) {
            const byX = [];
            for (let x = 0; x <= 32; x++) byX.push(phys ? damage(att, mv, pat, de, undefined, x, undefined) : damage(att, mv, pat, de, undefined, undefined, x));
            if (byX[0].eff !== 0) immuneAll = false;
            const mneed = [];
            for (let h = 0; h <= 32; h++) {
              const hp = de.hp(h);
              let found = 99;
              for (let x = 0; x <= 32; x++) if (survives(byX[x], hp, mode)) { found = x; break; }
              mneed.push(found);
              need[h] = Math.max(need[h], found);
            }
            perMove.push({ mv, byX, need: mneed });
          }
          threats.push({ att, cat, phys, pat, need, perMove, immuneAll, w: att.weight / cats.length });
        }
      }
    }
    return threats;
  }

  // 今の振りで一番痛い技
  function current(t, de) {
    const x = t.phys ? de.b : de.d, hp = de.hp();
    let best = null;
    for (const pm of t.perMove) {
      const r = pm.byX[x];
      if (r.eff === 0) continue;
      const [lo, hi] = totalRange(r.hits);
      if (!best || hi > best.hi) best = { mv: pm.mv, res: r, lo, hi, ko: koChance(r.hits, hp) };
    }
    return best;
  }

  // 今の振りから耐えるまでに要る追加pt
  function needFrom(t, de, budget) {
    const cx = t.phys ? de.b : de.d, other = t.phys ? de.d : de.b, ch = de.h;
    const room = budget - other;
    if (t.need[ch] <= cx) return { now: true };
    let onlyH = null, onlyX = null, best = null;
    for (let h = ch; h <= 32; h++) if (t.need[h] <= cx && h + cx <= room) { onlyH = h - ch; break; }
    if (t.need[ch] <= 32 && ch + t.need[ch] <= room) onlyX = t.need[ch] - cx;
    for (let h = ch; h <= 32; h++) {
      const x = Math.max(cx, t.need[h]);
      if (x > 32 || h + x > room) continue;
      const cost = (h - ch) + (x - cx);
      if (!best || cost < best.cost) best = { h, x, cost };
    }
    return { now: false, onlyH, onlyX, best };
  }

  // (H,B,D) 総当たり。required を全部満たす振りのうち、counted の重みが大きい順
  function optimize(threats, de, budget, countKeys, requiredSet, top = 12) {
    const counted = threats.filter(t => countKeys.has(t.pat.key));
    const req = threats.filter(t => requiredSet.has(tid(t)));
    const totalW = counted.reduce((s, t) => s + t.w, 0);
    const res = [];
    for (let h = 0; h <= 32; h++) {
      let reqB = 0, reqD = 0;
      for (const t of req) { if (t.immuneAll) continue; if (t.phys) reqB = Math.max(reqB, t.need[h]); else reqD = Math.max(reqD, t.need[h]); }
      if (reqB > 32 || reqD > 32) continue;
      for (let b = reqB; b <= 32; b++) for (let d = reqD; d <= 32; d++) {
        if (h + b + d > budget) break;
        let w = 0;
        for (const t of counted) if (t.immuneAll || (t.phys ? t.need[h] <= b : t.need[h] <= d)) w += t.w;
        res.push({ h, b, d, cost: h + b + d, w, rate: totalW ? w / totalW : 0,
          hp: de.hp(h), B: de.bstat(b), D: de.dstat(d) });
      }
    }
    res.sort((p, q) => (q.w - p.w) || (p.cost - q.cost) || (q.hp * (q.B + q.D) - p.hp * (p.B + p.D)));
    return res.slice(0, top);
  }
  const tid = t => `${t.att.id}|${t.cat}|${t.pat.key}`;

  return {
    NATURES, TYPE_JA, DEF_ABILITY_NOTE, IMMUNE, hpStat, otherStat, natureMult, effectiveness,
    makeDefender, mainCategories, patterns, damage, hitRolls, chain, koChance, totalRange, survives,
    buildThreats, current, needFrom, optimize, tid,
  };
})();
if (typeof window !== 'undefined') window.E = E;
