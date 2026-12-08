'use strict';
// 仮想敵一覧の画面。計算は engine.js（E）。
const PAT_COLS = [
  { key: 'base', label: '無振り' }, { key: 'max', label: '特化' }, { key: 'choice', label: 'こだわり' },
  { key: 'orb', label: '珠' }, { key: 'setup', label: '積み' },
];
const TYPE_COLOR = {
  Normal: '#a8a77a', Fire: '#ee8130', Water: '#6390f0', Electric: '#f7d02c', Grass: '#7ac74c', Ice: '#96d9d6',
  Fighting: '#c22e28', Poison: '#a33ea1', Ground: '#e2bf65', Flying: '#a98ff3', Psychic: '#f95587', Bug: '#a6b91a',
  Rock: '#b6a136', Ghost: '#735797', Dragon: '#6f35fc', Dark: '#8a7262', Steel: '#b7b7ce', Fairy: '#d685ad',
};
const STORE = 'poke-tuning-v1';
const $ = id => document.getElementById(id);
let DATA = null, DE = null, THREATS = [], SP = null;
const st = { species: '', nature: 'まじめ', ability: '', item: 'その他', berry: 'Fire', h: 0, b: 0, d: 0, budget: 34,
  mode: 'sure', req: [], tab: 'list', expanded: [], countPats: ['max'] };

const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const tp = t => `<span class="tp" style="background:${TYPE_COLOR[t] || '#888'}">${E.TYPE_JA[t] || t}</span>`;
const pct = (v, hp) => (v * 100 / hp).toFixed(1);

function save() { try { localStorage.setItem(STORE, JSON.stringify(st)); } catch (e) { /* 保存できない環境 */ } }
function load() { try { Object.assign(st, JSON.parse(localStorage.getItem(STORE) || '{}')); } catch (e) { /* 壊れていたら既定値 */ } }

async function init() {
  load();
  DATA = await (await fetch('data/threats.json', { cache: 'no-cache' })).json();
  const m = DATA.meta;
  $('meta').textContent = `シーズン${m.season}・${m.rule}／使用率 ${m.dataDate} 時点／仮想敵 ${DATA.attackers.length}体（上位100種）`;
  $('species-list').innerHTML = DATA.defenders.map(s => `<option value="${esc(s.name)}">`).join('');
  $('f-nature').innerHTML = Object.keys(E.NATURES).map(n => {
    const [u, d] = E.NATURES[n];
    return `<option value="${n}">${n}${u ? `（${u}↑${d}↓）` : ''}</option>`;
  }).join('');
  $('f-berry').innerHTML = Object.entries(E.TYPE_JA).map(([k, v]) => `<option value="${k}">${v}</option>`).join('');
  if (!st.species) st.species = DATA.defenders.find(s => s.rank === 1)?.name || DATA.defenders[0].name;
  bind();
  writeForm();
  setSpecies(st.species, false);
  showTab(st.tab);
  recalc();
}

function bind() {
  $('f-species').addEventListener('change', e => setSpecies(e.target.value, true));
  for (const k of ['h', 'b', 'd']) {
    const sync = v => { v = Math.max(0, Math.min(32, parseInt(v) || 0)); st[k] = v; $('f-' + k).value = v; $('r-' + k).value = v; recalc(); };
    $('f-' + k).addEventListener('change', e => sync(e.target.value));
    $('r-' + k).addEventListener('input', e => sync(e.target.value));
  }
  const simple = { 'f-nature': 'nature', 'f-ability': 'ability', 'f-item': 'item', 'f-berry': 'berry', 'f-mode': 'mode' };
  for (const [id, key] of Object.entries(simple)) $(id).addEventListener('change', e => { st[key] = e.target.value; recalc(); });
  $('f-budget').addEventListener('change', e => { st.budget = Math.max(0, Math.min(66, parseInt(e.target.value) || 0)); recalc(); });
  document.querySelectorAll('.tabs button').forEach(b => b.addEventListener('click', () => showTab(b.dataset.tab)));
  document.querySelectorAll('.tier').forEach(c => c.addEventListener('change', renderList));
  $('flt-cat').addEventListener('change', renderList);
  $('flt-fail').addEventListener('change', renderList);
  $('flt-q').addEventListener('input', renderList);
  $('btn-opt').addEventListener('click', renderOpt);
  $('btn-clear-req').addEventListener('click', () => { st.req = []; save(); renderList(); renderReq(); });
}

function writeForm() {
  for (const k of ['h', 'b', 'd']) { $('f-' + k).value = st[k]; $('r-' + k).value = st[k]; }
  $('f-nature').value = st.nature; $('f-item').value = st.item; $('f-berry').value = st.berry;
  $('f-budget').value = st.budget; $('f-mode').value = st.mode;
}

function setSpecies(name, resetAbility) {
  const sp = DATA.defenders.find(s => s.name === name) || DATA.defenders.find(s => s.name.includes(name));
  if (!sp) return;
  SP = sp; st.species = sp.name; $('f-species').value = sp.name;
  $('f-ability').innerHTML = sp.abilities.map(a => `<option value="${esc(a)}">${esc(a)}${E.DEF_ABILITY_NOTE[a] ? '（' + E.DEF_ABILITY_NOTE[a] + '）' : ''}</option>`).join('')
    || '<option value="">（なし）</option>';
  if (resetAbility || !sp.abilities.includes(st.ability)) st.ability = sp.abilities[0] || '';
  $('f-ability').value = st.ability;
  if (resetAbility) recalc();
}

function recalc() {
  if (!SP) return;
  $('berry-wrap').style.display = st.item === '半減実' ? '' : 'none';
  DE = E.makeDefender({ stats: SP.stats, types: SP.types, nature: st.nature, h: st.h, b: st.b, d: st.d,
    ability: st.ability, item: st.item, berryType: st.berry, weightKg: SP.weightKg || 50 });
  THREATS = E.buildThreats(DATA, DE, st.mode);
  for (const t of THREATS) { t.cur = E.current(t, DE); t.nd = E.needFrom(t, DE, st.budget); }
  save();
  renderHead(); renderList(); renderLines(); renderReq();
  if (st.tab === 'opt') renderOpt();
}

function renderHead() {
  const H = DE.hp(), B = DE.bstat(), D = DE.dstat(), used = st.h + st.b + st.d;
  $('statline').innerHTML =
    `<span>${SP.types.map(tp).join('')} 種族値 ${SP.stats.join('-')}</span>` +
    `<span>実数値 H<b>${H}</b> B<b>${B}</b> D<b>${D}</b></span>` +
    `<span>耐久指数 HB<b>${(H * B).toLocaleString()}</b> HD<b>${(H * D).toLocaleString()}</b> 合計<b>${(H * (B + D)).toLocaleString()}</b></span>` +
    `<span>H/B/Dに ${used}pt 使用（予算 ${st.budget}pt${used > st.budget ? ' <b style="color:var(--ko)">超過</b>' : ''}）</span>`;
  const chips = [];
  for (const c of PAT_COLS) {
    const ts = THREATS.filter(t => t.pat.key === c.key);
    if (!ts.length) continue;
    const tw = ts.reduce((s, t) => s + t.w, 0), ok = ts.filter(t => t.nd.now).reduce((s, t) => s + t.w, 0);
    chips.push(`<span class="chip">${c.label}で耐える: <span class="v">${(ok * 100 / tw).toFixed(1)}%</span>
      <span class="note">（${ts.filter(t => t.nd.now).length}/${ts.length}・重み付き）</span></span>`);
  }
  $('cover').innerHTML = chips.join('');
}

function needText(nd, phys) {
  if (nd.now) return '';
  const s = phys ? 'B' : 'D', p = [];
  p.push(nd.onlyH != null ? `H+${nd.onlyH}` : 'H✗');
  p.push(nd.onlyX != null ? `${s}+${nd.onlyX}` : `${s}✗`);
  if (nd.best && nd.onlyH !== nd.best.cost && nd.onlyX !== nd.best.cost) p.push(`両方+${nd.best.cost}`);
  if (!nd.best) return '予算内では無理';
  return p.join(' ');
}

function cellHtml(t) {
  const c = t.cur;
  const req = st.req.includes(E.tid(t)) ? ' req' : '';
  if (!c) return `<div class="cell imm${req}" data-tid="${esc(E.tid(t))}"><div class="pc">無効</div></div>`;
  const hp = DE.hp();
  const cls = c.hi < hp ? 'ok' : c.ko >= 1 ? 'ko' : 'risk';
  const kot = c.hi < hp ? '' : c.ko >= 1 ? ' 確1' : ` 乱1 ${(c.ko * 100).toFixed(0)}%`;
  const ok = t.nd.now && cls !== 'ok' ? ' ✓' : ''; // 半分以上耐えるモードで耐えている
  const hits = c.mv.powers ? `×${c.mv.powers.length}` : c.mv.hits ? `×${c.mv.hits}` : '';
  const eff = c.res.eff !== 1 ? `<span class="eff">×${c.res.eff}</span>` : '';
  return `<div class="cell ${cls}${req}" data-tid="${esc(E.tid(t))}" title="${esc(t.pat.label)}${t.pat.rate ? `（採用率${t.pat.rate}%）` : ''}">
    <div class="mv">${tp(c.res.type)}${esc(c.mv.name)}${hits}${eff}</div>
    <div class="pc">${pct(c.lo, hp)}〜${pct(c.hi, hp)}%${kot}${ok}</div>
    <div class="nd">${needText(t.nd, t.phys)}</div></div>`;
}

function rowGroups() {
  const tiers = new Set([...document.querySelectorAll('.tier:checked')].map(c => +c.value));
  const cat = $('flt-cat').value, q = $('flt-q').value.trim(), fail = $('flt-fail').checked;
  const groups = new Map();
  for (const t of THREATS) {
    if (!tiers.has(t.att.tierWeight)) continue;
    if (cat && t.cat !== cat) continue;
    if (q && !t.att.name.includes(q)) continue;
    const k = `${t.att.id}|${t.cat}`;
    if (!groups.has(k)) groups.set(k, { att: t.att, cat: t.cat, phys: t.phys, cells: {} });
    groups.get(k).cells[t.pat.key] = t;
  }
  let arr = [...groups.values()];
  if (fail) arr = arr.filter(g => Object.values(g.cells).some(t => !t.nd.now));
  arr.sort((a, b) => b.att.weight - a.att.weight || a.att.rank - b.att.rank);
  return arr;
}

function renderList() {
  const groups = rowGroups();
  const cols = PAT_COLS.filter(c => THREATS.some(t => t.pat.key === c.key));
  let html = `<tr><th>順位</th><th>仮想敵</th><th>重み</th>${cols.map(c => `<th>${c.label}</th>`).join('')}</tr>`;
  for (const g of groups) {
    const a = g.att, key = `${a.id}|${g.cat}`;
    html += `<tr><td class="num">${a.rank}</td>
      <td class="att" data-exp="${esc(key)}"><div class="nm">${esc(a.name)}</div>
        <div class="sub">${a.types.map(tp).join('')}${esc(a.ability)}${a.mega ? `・メガ ${a.share}%` : a.share < 100 ? `・非メガ ${a.share}%` : ''}・${g.phys ? '物理' : '特殊'}</div></td>
      <td class="num">${a.weight.toFixed(2)}</td>
      ${cols.map(c => `<td>${g.cells[c.key] ? cellHtml(g.cells[c.key]) : '<span class="empty">—</span>'}</td>`).join('')}</tr>`;
    if (st.expanded.includes(key)) html += `<tr class="detail"><td></td><td colspan="${cols.length + 2}">${detailHtml(g)}</td></tr>`;
  }
  if (!groups.length) html += `<tr><td colspan="8" class="empty">該当なし</td></tr>`;
  const tbl = $('tbl');
  tbl.innerHTML = html;
  tbl.querySelectorAll('.cell').forEach(el => el.addEventListener('click', () => toggleReq(el.dataset.tid)));
  tbl.querySelectorAll('.att').forEach(el => el.addEventListener('click', () => {
    const k = el.dataset.exp, i = st.expanded.indexOf(k);
    if (i >= 0) st.expanded.splice(i, 1); else st.expanded.push(k);
    save(); renderList();
  }));
}

function detailHtml(g) {
  const hp = DE.hp();
  const ts = PAT_COLS.map(c => g.cells[c.key]).filter(Boolean);
  const moves = ts[0].perMove.map(p => p.mv);
  let h = `<table><tr><th>技（採用率）</th>${ts.map(t => `<th>${esc(t.pat.label)}</th>`).join('')}</tr>`;
  moves.forEach((mv, i) => {
    h += `<tr><td>${tp(mv.type)}${esc(mv.name)} <span class="note">${mv.power}${mv.hits ? '×' + mv.hits : ''}・${mv.rate}%</span></td>`;
    for (const t of ts) {
      const r = t.perMove[i].byX[g.phys ? DE.b : DE.d];
      if (r.eff === 0) { h += '<td class="empty">無効</td>'; continue; }
      const [lo, hi] = E.totalRange(r.hits), ko = E.koChance(r.hits, hp);
      const col = hi < hp ? 'var(--ok)' : ko >= 1 ? 'var(--ko)' : 'var(--risk)';
      h += `<td style="color:${col};font-family:var(--mono)">${pct(lo, hp)}〜${pct(hi, hp)}%${r.eff !== 1 ? ` <span class="eff">×${r.eff}</span>` : ''}</td>`;
    }
    h += '</tr>';
  });
  return h + '</table>';
}

function toggleReq(id) {
  const i = st.req.indexOf(id);
  if (i >= 0) st.req.splice(i, 1); else st.req.push(id);
  save(); renderList(); renderReq();
}

function threatLabel(t) { return `${t.att.name} ${t.pat.label}`; }

function renderReq() {
  const map = new Map(THREATS.map(t => [E.tid(t), t]));
  const live = st.req.filter(id => map.has(id));
  $('reqlist').innerHTML = live.length
    ? live.map(id => `<span data-id="${esc(id)}">${esc(threatLabel(map.get(id)))} ✕</span>`).join('')
    : '<span class="note" style="border:none;color:var(--muted)">なし（一覧のマスを押すと入る）</span>';
  $('reqlist').querySelectorAll('span[data-id]').forEach(el => el.addEventListener('click', () => toggleReq(el.dataset.id)));
}

function patChecks(boxId, onChange) {
  const keys = PAT_COLS.filter(c => THREATS.some(t => t.pat.key === c.key));
  $(boxId).innerHTML = '数えるパターン: ' + keys.map(c =>
    `<label><input type="checkbox" value="${c.key}" ${st.countPats.includes(c.key) ? 'checked' : ''}>${c.label}</label>`).join('');
  $(boxId).querySelectorAll('input').forEach(el => el.addEventListener('change', () => {
    st.countPats = [...$(boxId).querySelectorAll('input:checked')].map(x => x.value);
    save(); onChange();
  }));
}

function renderLines() {
  patChecks('lines-pats', () => { renderLines(); });
  const pats = new Set(st.countPats);
  const out = { H: new Map(), B: new Map(), D: new Map() };
  const used = st.h + st.b + st.d;
  for (const t of THREATS) {
    if (!pats.has(t.pat.key) || t.nd.now) continue;
    const add = (stat, k) => { if (!out[stat].has(k)) out[stat].set(k, []); out[stat].get(k).push(t); };
    // Hだけ増やす（B か D は今のまま）
    const cx = t.phys ? st.b : st.d;
    for (let h = st.h; h <= 32; h++) if (t.need[h] <= cx) { add('H', h - st.h); break; }
    const x = t.need[st.h];
    if (x <= 32) add(t.phys ? 'B' : 'D', x - (t.phys ? st.b : st.d));
  }
  const names = { H: 'H を振る', B: 'B を振る（物理）', D: 'D を振る（特殊）' };
  $('lines').innerHTML = ['H', 'B', 'D'].map(s => {
    const cur = s === 'H' ? st.h : s === 'B' ? st.b : st.d;
    const ent = [...out[s].entries()].sort((a, b) => a[0] - b[0]);
    const body = ent.map(([k, ts]) => {
      const over = used + k > st.budget || cur + k > 32;
      const val = s === 'H' ? DE.hp(cur + k) : s === 'B' ? DE.bstat(cur + k) : DE.dstat(cur + k);
      ts.sort((a, b) => b.w - a.w);
      return `<div class="grp${over ? ' over' : ''}"><span class="k">+${k}pt（${s}${cur + k}・実数値${val}）</span>
        <div class="it">${ts.map(t => esc(threatLabel(t)) + (t.cur ? `<span class="note">（${esc(t.cur.mv.name)}）</span>` : '')).join('、')}</div></div>`;
    }).join('') || '<div class="empty">この能力だけでは新たに耐える相手なし</div>';
    return `<div><h3>${names[s]}<span class="note">（今 ${cur}pt）</span></h3>${body}</div>`;
  }).join('');
}

function renderOpt() {
  patChecks('opt-pats', () => {});
  const res = E.optimize(THREATS, DE, st.budget, new Set(st.countPats), new Set(st.req));
  if (!res.length) {
    const map = new Map(THREATS.map(t => [E.tid(t), t]));
    const bad = st.req.map(id => map.get(id)).filter(t => t && Math.min(...t.need.map((x, h) => (x > 32 ? 999 : h + x))) > st.budget);
    $('opt-out').innerHTML = `<p style="color:var(--ko)">要求をすべて満たす振りは予算 ${st.budget}pt 内にない。</p>` +
      (bad.length ? `<p class="note">単独でも届かない要求: ${bad.map(t => esc(threatLabel(t))).join('、')}</p>` : '<p class="note">要求どうしの組み合わせで予算が足りない。</p>');
    return;
  }
  let h = `<table><tr><th>振り</th><th>実数値</th><th>耐久指数 HB / HD</th><th>耐える重み</th><th></th></tr>`;
  for (const o of res) {
    h += `<tr><td style="font-family:var(--mono)">H${o.h} B${o.b} D${o.d}（${o.cost}pt）</td>
      <td style="font-family:var(--mono)">${o.hp}-${o.B}-${o.D}</td>
      <td style="font-family:var(--mono)">${(o.hp * o.B).toLocaleString()} / ${(o.hp * o.D).toLocaleString()}</td>
      <td style="font-family:var(--mono)">${(o.rate * 100).toFixed(1)}%</td>
      <td><button data-h="${o.h}" data-b="${o.b}" data-d="${o.d}">この振りにする</button></td></tr>`;
  }
  $('opt-out').innerHTML = h + '</table>';
  $('opt-out').querySelectorAll('button').forEach(b => b.addEventListener('click', () => {
    st.h = +b.dataset.h; st.b = +b.dataset.b; st.d = +b.dataset.d; writeForm(); recalc(); showTab('list');
  }));
}

function showTab(tab) {
  st.tab = tab; save();
  document.querySelectorAll('.tabs button').forEach(b => b.classList.toggle('on', b.dataset.tab === tab));
  for (const t of ['list', 'lines', 'opt', 'help']) $('tab-' + t).style.display = t === tab ? '' : 'none';
  if (tab === 'opt' && DE) renderOpt();
}

init().catch(e => { $('meta').textContent = '読み込みに失敗: ' + e.message; console.error(e); });
