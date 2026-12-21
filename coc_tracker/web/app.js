'use strict';

/* =====================================================================
   Utilità
   ===================================================================== */

const ROLES = { leader: 'Capo', coLeader: 'Co-capo', admin: 'Anziano', member: 'Membro' };
const ROLE_ORDER = { leader: 0, coLeader: 1, admin: 2, member: 3 };
const RESULTS = { win: ['Vittoria', 'good'], lose: ['Sconfitta', 'bad'], tie: ['Pareggio', 'neutral'] };
const WAR_STATES = { preparation: 'In preparazione', inWar: 'In corso', warEnded: 'Conclusa' };
const EVENT_TYPES = {
  join: ['Entrato', 'good'], leave: ['Uscito', 'bad'],
  role_change: ['Cambio ruolo', 'neutral'], name_change: ['Cambio nome', 'neutral'],
};
const SVG_NS = 'http://www.w3.org/2000/svg';
const DASH = '—';
const nf = new Intl.NumberFormat('it-IT');
const nf1 = new Intl.NumberFormat('it-IT', { maximumFractionDigits: 1 });
const idx1 = new Intl.NumberFormat('it-IT', { minimumFractionDigits: 1, maximumFractionDigits: 1 });

/** Crea un elemento. I testi diventano sempre nodi di testo: i nomi dei giocatori non sono fidati. */
function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'style' && typeof v === 'object') {
      for (const [p, val] of Object.entries(v)) {
        if (p.startsWith('--')) el.style.setProperty(p, val); else el.style[p] = val;
      }
    } else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? '' : v);
  }
  return append(el, children);
}
function append(el, children) {
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}
function s(tag, attrs) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, v);
  return el;
}

const fmt = (n) => (n === null || n === undefined ? DASH : nf.format(n));
const parseTs = (ts) => new Date(ts);
const fmtDate = (ts) => (ts ? parseTs(ts).toLocaleDateString('it-IT', { day: '2-digit', month: '2-digit', year: 'numeric' }) : DASH);
const fmtDateTime = (ts) => (ts ? parseTs(ts).toLocaleString('it-IT', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : DASH);
const fmtShort = (d) => d.toLocaleDateString('it-IT', { day: 'numeric', month: 'short' });

function ago(ts) {
  if (!ts) return DASH;
  const hrs = (Date.now() - parseTs(ts).getTime()) / 36e5;
  if (hrs < 1) return 'meno di un\'ora fa';
  if (hrs < 24) return `${Math.floor(hrs)} h fa`;
  const d = Math.floor(hrs / 24);
  return d === 1 ? 'ieri' : `${d} giorni fa`;
}
/** Giorni di calendario trascorsi (ora locale): oggi = 0, ieri = 1. */
function calendarDaysAgo(ts) {
  const d = parseTs(ts), now = new Date();
  const a = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const b = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.round((b - a) / 864e5);
}
const ggAgo = (ts) => (ts ? `${calendarDaysAgo(ts)} gg fa` : DASH);
const daysSince = (ts) => (ts ? (Date.now() - parseTs(ts).getTime()) / 864e5 : Infinity);
const ratio = (k, n) => (n ? k / n : null);

/** "ultimi 30 giorni" solo se lo storico copre davvero il periodo, altrimenti "dal 11/12/2026". */
function periodLabel(firstSnapshot, days) {
  const covered = firstSnapshot && (Date.now() - parseTs(firstSnapshot).getTime()) / 864e5 >= days;
  return covered ? `ultimi ${days} giorni` : `dal ${fmtDate(firstSnapshot)}`;
}
/* ---------- livello di attività (ultime 48 ore) ---------- */
const LEVEL = {
  very_active: { label: 'Top 10', cls: 'tier t10', order: 0 },
  active: { label: 'Attivo', cls: 'lv-ok', order: 1 },
  at_risk: { label: 'Potenzialmente inattivo', cls: 'lv-warn', order: 2 },
  inactive: { label: 'Inattivo', cls: 'lv-bad', order: 3 },
};

/** Dettaglio per il passaggio del mouse: stagione (classifica) e ultime 48 ore (livello). */
function activityDetail(a) {
  const line = (x) => `${nf.format(x.don)} donate · ${nf.format(x.rec)} ricevute · ${x.war} attacchi in guerra · ${nf.format(x.loot)} oro capitale`;
  const s = a.season ? `Stagione dal ${fmtDate(a.season_start)}: ${line(a.season)}\n` : '';
  return `${s}Ultime 48 ore: ${line(a)}`;
}

/* scheda "indici di attività": una sola, fluttuante, riposizionata accanto all'etichetta */
const SCORE_ROWS = [
  ['don', 'Truppe donate'], ['war', 'Attacchi in guerra'], ['rec', 'Truppe ricevute'], ['loot', 'Oro capitale'],
];
let scoreCardEl = null;
function scoreCard(a) {
  const pts = a.points || {};
  const fmtP = (p) => (p === null || p === undefined ? DASH : idx1.format(p));
  const bar = (p) => h('span', { class: 'sc-bar' }, h('i', { style: { width: `${p ? (p / 10) * 100 : 0}%` } }));
  const head = a.level === 'very_active' ? `${a.rank}° della stagione · Top ${a.tier}` : LEVEL[a.level].label;
  return [
    h('div', { class: 'sc-head' }, h('span', {}, 'Indice attività'), h('b', {}, `${idx1.format(a.points_total)}`, h('small', {}, ' / 10'))),
    h('div', { class: 'sc-sub' }, `${head} · stagione dal ${fmtDate(a.season_start)}`),
    h('div', { class: 'sc-rows' }, SCORE_ROWS.map(([k, label]) => h('div', { class: 'sc-row' },
      h('span', { class: 'sc-l' }, label, h('small', {}, ` ${Math.round((a.weights?.[k] || 0) * 100)}%`)),
      h('span', { class: 'sc-v' }, nf.format(a.season[k])),
      bar(pts[k]),
      h('b', { class: 'sc-p' }, fmtP(pts[k]))))),
    h('div', { class: 'pop-note' }, '10 = il migliore del clan, 1 = niente. L\'indice totale è la media pesata (percentuali accanto alle voci). ',
      `Ultime 48 ore: ${nf.format(a.don)} donate · ${nf.format(a.rec)} ricevute · ${a.war} attacchi · ${nf.format(a.loot)} oro.`),
  ];
}
/** Scheda dell'indice CWL: stessi elementi della scheda attività. */
const CWL_ROWS = [
  ['reliability', 'Affidabilità', (m) => (m.available ? `${m.attacks}/${m.available} attacchi` : 'nessuna guerra')],
  ['efficacy', 'Efficacia (3⭐)', (m) => (m.attacks ? `${m.s3}/${m.attacks} da 3⭐` : 'nessun attacco')],
  ['strength', 'Forza villaggio', (m) => (m.town_hall ? `TH ${m.town_hall}` : DASH)],
  ['activity', 'Attività', (m) => (m.activity ? `indice ${idx1.format(m.activity.points_total)}` : DASH)],
];
function cwlCard(m) {
  const c = m.cwl;
  const bar = (p) => h('span', { class: 'sc-bar' }, h('i', { style: { width: `${p ? (p / 10) * 100 : 0}%` } }));
  return [
    h('div', { class: 'sc-head' }, h('span', {}, 'Indice CWL'), h('b', {}, idx1.format(c.total), h('small', {}, ' / 10'))),
    h('div', { class: 'sc-sub' }, `${m.name} · ${c.rank}° del clan${c.partial ? ' · stima parziale' : ''}`),
    h('div', { class: 'sc-rows' }, CWL_ROWS.map(([k, label, value]) => h('div', { class: 'sc-row' },
      h('span', { class: 'sc-l' }, label, h('small', {}, ` ${Math.round(c.weights[k] * 100)}%`)),
      h('span', { class: 'sc-v' }, value(m)),
      bar(c.points[k]),
      h('b', { class: 'sc-p' }, c.points[k] === null ? DASH : idx1.format(c.points[k]))))),
    h('div', { class: 'pop-note' },
      'Affidabilità = attacchi usati sul totale; efficacia = % di 3 stelle; forza = municipio dal più basso (1) al più alto (10) del clan; ',
      'attività = indice di stagione rapportato al migliore. Il totale è la media pesata.',
      c.partial ? ' Senza guerre registrate i parametri mancanti non entrano nel calcolo: è una stima parziale.' : ''),
  ];
}

function showScoreCard(el, a, build = scoreCard) {
  if (!scoreCardEl) { scoreCardEl = h('div', { class: 'pop score-card', role: 'tooltip' }); document.body.append(scoreCardEl); }
  scoreCardEl.replaceChildren(...build(a).flat());
  scoreCardEl.style.display = 'block';
  const r = el.getBoundingClientRect(), c = scoreCardEl.getBoundingClientRect();
  let left = r.right - c.width, top = r.bottom + 8;
  if (left < 8) left = 8;
  if (top + c.height > window.innerHeight - 8) top = r.top - c.height - 8;
  scoreCardEl.style.left = `${left}px`;
  scoreCardEl.style.top = `${Math.max(8, top)}px`;
}
const hideScoreCard = () => { if (scoreCardEl) scoreCardEl.style.display = 'none'; };
window.addEventListener('scroll', hideScoreCard, true);
window.addEventListener('hashchange', hideScoreCard);

function levelPill(a, big = false) {
  if (!a) return DASH;
  const sz = big ? ' big' : '';
  const el = a.level === 'very_active'
    ? h('span', { class: `level tier t${a.tier}${sz}`, tabindex: '0' }, icon(a.tier === 1 ? 'crown' : 'trophy'), `Top ${a.tier}`)
    : h('span', { class: `level ${LEVEL[a.level].cls}${sz}`, tabindex: '0' }, LEVEL[a.level].label);
  if (a.season) {
    el.addEventListener('mouseenter', () => showScoreCard(el, a));
    el.addEventListener('focus', () => showScoreCard(el, a));
    el.addEventListener('mouseleave', hideScoreCard);
    el.addEventListener('blur', hideScoreCard);
  }
  return el;
}

/** Anteprima: come si calcola il livello di attività (ed eventualmente chi è in ogni gruppo). */
function inactiveInfo(members) {
  const names = (list) => h('div', { class: 'pop-names' }, list.slice(0, 14).map((m) => h('span', {}, m.name)),
    list.length > 14 ? h('span', { class: 'dim' }, `+${list.length - 14}`) : null);
  const of = (lv) => (members ? members.filter((m) => m.level === lv) : []);
  const row = (lv, text) => h('div', {}, h('span', { class: `level ${LEVEL[lv].cls}` }, LEVEL[lv].label), h('span', {}, text));
  const tiers = h('div', {}, h('span', { class: 'tier-set' },
    [1, 3, 5, 10].map((t) => h('span', { class: `level tier t${t}` }, icon(t === 1 ? 'crown' : 'trophy'), `Top ${t}`))),
  h('span', {}, 'i 10 con il punteggio più alto su tutta la stagione (esclusi gli inattivi), per posizione: 1°, 2°–3°, 4°–5°, 6°–10°'));
  const bad = of('inactive'), warn = of('at_risk');
  return [
    h('div', { class: 'pop-title' }, 'Livello di attività'),
    h('p', {}, 'Le fasce Top guardano ', h('b', {}, 'tutta la stagione'), '; gli altri livelli le ', h('b', {}, 'ultime 48 ore'), '.'),
    h('div', { class: 'pop-levels' },
      tiers,
      row('active', '100+ truppe tra donate e ricevute, oppure almeno un attacco in guerra o oro capitale'),
      row('at_risk', 'tra 1 e 99 truppe tra donate e ricevute, nessun attacco né oro capitale'),
      row('inactive', '0 donate, 0 ricevute, 0 attacchi in guerra, 0 oro capitale')),
    h('p', { class: 'pop-note' }, 'L\'oro capitale conta durante il weekend raid e fino a 48 ore dopo. ',
      'Punteggio di stagione: ogni voce è rapportata al migliore del clan (il migliore = 100%), poi si fa la media pesata: ',
      'donate 50%, attacchi in guerra 20%, ricevute 20%, oro capitale 10%. ',
      'L\'API non dice quando un giocatore si collega: misuriamo cosa fa, a ogni apertura e aggiornamento della pagina.'),
    bad.length ? [h('div', { class: 'pop-title', style: { marginTop: '10px' } }, `Inattivi (${bad.length})`), names(bad)] : null,
    warn.length ? [h('div', { class: 'pop-title', style: { marginTop: '10px' } }, `Potenzialmente inattivi (${warn.length})`), names(warn)] : null,
  ];
}

/* ---------- icone (tracciati in stile Feather, MIT) ---------- */

const ICONS = {
  home: '<path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/>',
  sun: '<circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/>',
  moon: '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
  monitor: '<rect x="2" y="3" width="20" height="14" rx="2" ry="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/>',
  arrow: '<line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/>',
  grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/>',
  users: '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
  target: '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
  coins: '<circle cx="9" cy="9" r="6"/><path d="M15.5 9.3a6 6 0 1 1-6.2 6.2"/>',
  repeat: '<polyline points="17 1 21 5 17 9"/><path d="M3 11V9a4 4 0 0 1 4-4h14"/><polyline points="7 23 3 19 7 15"/><path d="M21 13v2a4 4 0 0 1-4 4H3"/>',
  refresh: '<polyline points="23 4 23 10 17 10"/><polyline points="1 20 1 14 7 14"/><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"/>',
  search: '<circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
  gift: '<polyline points="20 12 20 22 4 22 4 12"/><rect x="2" y="7" width="20" height="5"/><line x1="12" y1="22" x2="12" y2="7"/><path d="M12 7H7.5a2.5 2.5 0 0 1 0-5C11 2 12 7 12 7z"/><path d="M12 7h4.5a2.5 2.5 0 0 0 0-5C13 2 12 7 12 7z"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
  clock: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
  zap: '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
  award: '<circle cx="12" cy="8" r="7"/><polyline points="8.21 13.89 7 23 12 20 17 23 15.79 13.88"/>',
  star: '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>',
  x: '<circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/>',
  check: '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>',
  activity: '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>',
  crown: '<path d="M2 18h20l-2-11-5 4-3-7-3 7-5-4z"/><path d="M2 21h20"/>',
  trend: '<polyline points="23 6 13.5 15.5 8.5 10.5 1 18"/><polyline points="17 6 23 6 23 12"/>',
  userPlus: '<path d="M16 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="8.5" cy="7" r="4"/><line x1="20" y1="8" x2="20" y2="14"/><line x1="23" y1="11" x2="17" y2="11"/>',
  userMinus: '<path d="M16 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="8.5" cy="7" r="4"/><line x1="23" y1="11" x2="17" y2="11"/>',
  trophy: '<path d="M8 21h8M12 17v4M7 4h10v5a5 5 0 0 1-10 0V4z"/><path d="M17 5h3v2a3 3 0 0 1-3 3M7 5H4v2a3 3 0 0 0 3 3"/>',
  flag: '<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><line x1="4" y1="22" x2="4" y2="15"/>',
};
/** Icona SVG da tracciati costanti (mai da dati esterni). */
function icon(name) {
  const el = document.createElementNS(SVG_NS, 'svg');
  el.setAttribute('viewBox', '0 0 24 24');
  el.setAttribute('class', 'i');
  el.setAttribute('aria-hidden', 'true');
  el.innerHTML = ICONS[name] || '';
  return el;
}

/* ---------- piccoli componenti in linea ---------- */

const status = (label, kind) => h('span', { class: `status ${kind}` }, label);
const badge = (text, cls = '') => h('span', { class: `badge ${cls}`.trim() }, text);
const thPill = (n) => (n ? badge(String(n), 'th') : DASH);
const ROLE_TONES = { leader: 'tone-amber', coLeader: 'tone-violet', admin: 'tone-blue', member: 'tone-slate' };
const roleBadge = (role) => badge(ROLES[role] || role || DASH, ROLE_TONES[role] || 'tone-slate');
const AVATAR_TONES = ['tone-blue', 'tone-teal', 'tone-violet', 'tone-amber', 'tone-rose', 'tone-green'];
function avatar(m) {
  let hsh = 0;
  for (const ch of m.tag || '') hsh = (hsh * 31 + ch.charCodeAt(0)) >>> 0;
  const first = Array.from((m.name || '?').trim())[0] || '?';
  return h('span', { class: `avatar ${AVATAR_TONES[hsh % AVATAR_TONES.length]}`, 'aria-hidden': 'true' }, first.toUpperCase());
}
const memberHref = (tag) => `#/membro/${encodeURIComponent(tag)}`;
const tagLink = (tag, name) => h('a', { href: memberHref(tag) }, name || tag);

/** Nome del giocatore con tag e (facoltativo) ruolo sotto. */
function player(m, { role = true } = {}) {
  const r = role && m.role ? ROLES[m.role] || m.role : null;
  return h('div', { class: 'player' }, avatar(m),
    h('div', { class: 'who' },
      tagLink(m.tag, m.name),
      h('span', { class: 'meta' }, m.tag, r ? ` · ${r}` : null)));
}

function stars(n) {
  return h('span', { class: 'stars', 'aria-label': `${n} stelle su 3` },
    h('span', { class: 'on' }, '★'.repeat(n)), h('span', { class: 'off' }, '★'.repeat(3 - n)));
}

/** Percentuale con barretta e campione: 4/6  67%. */
function pct(k, n) {
  if (!n) return DASH;
  const p = Math.round((100 * k) / n);
  return h('div', { class: `meter${k ? '' : ' zero'}`, title: `${k} su ${n} attacchi` },
    h('div', { class: 'top' }, h('span', { class: 'k' }, `${k}/${n}`), h('span', { class: 'val' }, `${p}%`)),
    h('div', { class: 'track' }, h('span', { style: { width: `${p}%` } })));
}


/* =====================================================================
   Stato, API, router
   ===================================================================== */

const state = {
  days: Number(localStorage.getItem('days')) || 30,
  charts: [],
  token: 0,
  clanName: null,
};

/** Sito statico (GitHub Pages): i dati sono file JSON generati da "python -m coc_tracker export". */
const STATIC = document.documentElement.hasAttribute('data-static');
const STATIC_DAYS = [7, 30, 90];
/** Stessa regola di safe_name() in static_site.py. */
const safeName = (v) => String(v).replace(/[^A-Za-z0-9_-]/g, '_');
function staticPath(path, params) {
  const [name, ...rest] = path.split('/');
  const arg = rest.length ? decodeURIComponent(rest.join('/')) : null;
  const days = STATIC_DAYS.includes(Number(params.days)) ? Number(params.days)
    : STATIC_DAYS.includes(state.days) ? state.days : 30;
  if (name === 'member') return `member/${safeName(arg)}-${days}.json`;
  if (name === 'war') return `war/${safeName(arg)}.json`;
  if (name === 'raids') return params.start ? `raids/${safeName(params.start)}.json` : 'raids.json';
  if (name === 'wars' || name === 'site' || name === 'roster') return `${name}.json`;
  return `${name}-${days}.json`;
}

async function api(path, params = {}) {
  const q = new URLSearchParams({ days: state.days, tz: -new Date().getTimezoneOffset(), ...params });
  if (STATIC) {
    const res = await fetch(`data/${staticPath(path, params)}`, { cache: 'no-cache' });
    if (res.status === 404) throw new Error(path.startsWith('member/') ? 'Giocatore non trovato nello storico del clan.' : 'Dati non disponibili.');
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }
  const res = await fetch(`/api/${path}?${q}`);
  const body = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
  if (!res.ok) throw new Error(body.error || `HTTP ${res.status}`);
  return body;
}

const ROUTES = {
  '': viewHome,
  panoramica: viewOverview,
  membri: viewMembers,
  membro: viewMember,
  statistiche: viewStats,
  guerre: viewWars,
  guerra: viewWar,
  raid: viewRaids,
  movimenti: viewEvents,
  cwl: viewCwl,
  privacy: viewPrivacy,
};
const PARENT = { membro: 'membri', guerra: 'guerre' };

/** Ogni vista restituisce { title, sub, back: [href, testo], body }. */
async function render() {
  const raw = location.hash.replace(/^#\/?/, '');
  const [route, ...rest] = raw.split('/');
  const arg = rest.length ? decodeURIComponent(rest.join('/')) : null;
  const fn = ROUTES[route] || viewHome;
  document.body.dataset.route = ROUTES[route] ? route : '';
  const nav = PARENT[route] || route;
  document.querySelectorAll('#nav a').forEach((a) => {
    const on = a.dataset.route === nav;
    a.classList.toggle('active', on);
    if (on) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  document.querySelectorAll('[data-days]').forEach((b) => b.setAttribute('aria-checked', String(Number(b.dataset.days) === state.days)));

  const main = document.getElementById('view');
  const token = ++state.token;
  main.classList.add('loading');
  try {
    const v = await fn(arg);
    if (token !== state.token) return;
    document.getElementById('page-title').textContent = v.title;
    document.getElementById('page-sub').replaceChildren(...[v.sub || []].flat().filter((x) => x !== null && x !== undefined)
      .map((x) => (x instanceof Node ? x : document.createTextNode(String(x)))));
    document.getElementById('page-back').replaceChildren(v.back ? h('a', { class: 'back', href: v.back[0] }, `← ${v.back[1]}`) : '');
    main.replaceChildren(...[v.body].flat(Infinity).filter(Boolean));
    state.charts = [...main.querySelectorAll('.chart')].filter((el) => el._chart);
    drawCharts();
    animatePage(main);
    document.title = `${v.title} · ${state.clanName || 'Clan tracker'}`;
    if (!STATIC) document.getElementById('updated').textContent = `Aggiornato alle ${new Date().toLocaleTimeString('it-IT', { hour: '2-digit', minute: '2-digit' })}`;
  } catch (e) {
    if (token !== state.token) return;
    document.getElementById('page-title').textContent = 'Impossibile caricare i dati';
    document.getElementById('page-sub').textContent = '';
    main.replaceChildren(h('section', { class: 'card error' }, h('div', { class: 'card-body' }, h('p', { class: 'muted' }, e.message))));
  } finally {
    if (token === state.token) main.classList.remove('loading');
  }
}

/* =====================================================================
   Animazioni: ingresso della pagina, comparsa allo scorrimento, contatori.
   Con "riduci animazioni" del sistema (o senza IntersectionObserver) tutto è visibile subito.
   ===================================================================== */

const REDUCED = window.matchMedia('(prefers-reduced-motion: reduce)');
const CAN_ANIMATE = () => !REDUCED.matches && 'IntersectionObserver' in window;
const NUMBER_RE = /^(-?)([\d.]+)(?:,(\d+))?(%?)$/;

/** Fa salire un numero formattato all'italiana ("1.234", "9,4", "87%") da 0 al valore; alla fine il testo è identico all'originale. */
function countUp(el) {
  const text = el.textContent.trim();
  const m = NUMBER_RE.exec(text);
  if (!m || el.dataset.counted) return;
  el.dataset.counted = '1';
  const decimals = m[3] ? m[3].length : 0;
  const target = Number(`${m[1]}${m[2].replace(/\./g, '')}.${m[3] || 0}`);
  if (!Number.isFinite(target) || target === 0) return;
  const f = new Intl.NumberFormat('it-IT', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  const start = performance.now(), dur = 700;
  const step = (now) => {
    const k = Math.min(1, (now - start) / dur);
    if (k >= 1 || !el.isConnected) { el.textContent = text; return; }
    el.textContent = `${f.format(target * (1 - (1 - k) ** 3))}${m[4]}`;
    requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

let revealObserver = null;
function animatePage(root) {
  root.classList.remove('enter');
  void root.offsetWidth; // riavvia l'animazione di ingresso
  root.classList.add('enter');
  if (revealObserver) revealObserver.disconnect();
  if (!CAN_ANIMATE()) return;
  const items = root.querySelectorAll('.home-hero, .home-block, .tile, .card');
  let batch = 0, resetTimer = null; // elementi che compaiono insieme entrano a scalare (40 ms l'uno, massimo 8)
  revealObserver = new IntersectionObserver((entries) => {
    clearTimeout(resetTimer);
    resetTimer = setTimeout(() => { batch = 0; }, 150);
    entries.filter((e) => e.isIntersecting).forEach((e) => {
      const el = e.target;
      el.style.setProperty('--delay', `${Math.min(batch++, 8) * 40}ms`);
      el.classList.add('in');
      el.querySelectorAll('[data-count], .tile .v:not(.text)').forEach(countUp);
      if (el.matches('[data-count], .tile .v:not(.text)')) countUp(el);
      revealObserver.unobserve(el);
    });
  }, { rootMargin: '0px 0px -6% 0px' });
  items.forEach((el) => { el.classList.add('reveal'); revealObserver.observe(el); });
}

/* Header: ombra più marcata e stemma più piccolo quando la pagina scorre. */
const topBar = document.querySelector('header.top');
let scrolledTick = false;
window.addEventListener('scroll', () => {
  if (scrolledTick) return;
  scrolledTick = true;
  requestAnimationFrame(() => { topBar.classList.toggle('scrolled', window.scrollY > 8); scrolledTick = false; });
}, { passive: true });

async function loadHeader() {
  try {
    const o = await api('overview', { days: 1 });
    const c = o.clan;
    state.clanName = c.name;
    document.getElementById('clan-name').textContent = c.name;
    document.getElementById('clan-meta').textContent = `${c.clan_tag} · livello ${c.level} · dati di ${ago(c.taken_at)}`;
    const badge = document.getElementById('badge');
    if (c.badge_url) {
      badge.src = c.badge_url; badge.hidden = false;
      // favicon = stemma del clan: segue lo stemma attuale anche se cambia
      let fav = document.querySelector('link[rel="icon"]');
      if (!fav) { fav = document.createElement('link'); fav.rel = 'icon'; document.head.appendChild(fav); }
      fav.type = 'image/png';
      fav.href = c.badge_url;
    }
  } catch (e) { /* la vista mostra già l'errore */ }
}

/* =====================================================================
   Componenti
   ===================================================================== */

/** Card: intestazione facoltativa, contenuto a filo (tabelle, grafici) o in .card-body. */
function card({ title, sub, right, foot, cls = '' } = {}, ...content) {
  return h('section', { class: `card ${cls}`.trim() },
    title ? h('div', { class: 'card-head' }, h('h2', {}, title), right || null, sub ? h('div', { class: 'sub' }, sub) : null) : null,
    ...content,
    foot ? h('div', { class: 'card-foot' }, foot) : null);
}
const body = (...c) => h('div', { class: 'card-body' }, ...c);
const empty = (text) => h('p', { class: 'empty' }, text);

/** Tessere: [{ l, v, note, text, icon, tone }] in una griglia di `cols` colonne. */
function tiles(items, cols = 4) {
  return h('div', { class: 'tiles', style: { '--cols': String(cols) } },
    items.map((t) => h('div', { class: `tile tone-${t.tone || 'blue'}${t.info ? ' has-info' : ''}`, tabindex: t.info ? '0' : null },
      h('div', { class: 'head' }, h('span', { class: 'ico' }, icon(t.icon || 'activity')), h('div', { class: 'l' }, t.l),
        t.info ? h('span', { class: 'info-dot', 'aria-hidden': 'true' }, 'i') : null),
      t.info ? h('div', { class: 'pop', role: 'tooltip' }, t.info) : null,
      h('div', { class: `v${t.text ? ' text' : ''}`, title: typeof t.v === 'string' ? t.v : null }, t.v),
      t.note ? h('div', { class: 'note' }, t.note) : null)));
}

/**
 * Tabella ordinabile.
 * columns: { label, sort(r), cell(r), num, group, sep, title }
 */
function dataTable({ columns, rows, sortIndex = 0, desc = false, href, rowClass, emptyText = 'Nessun dato.' }) {
  if (!rows.length) return empty(emptyText);
  let idx = sortIndex, dir = desc ? -1 : 1;
  const tbody = h('tbody');
  const colClass = (c) => [c.num ? 'n' : '', c.sep ? 'sep' : ''].join(' ').trim() || null;

  const ths = columns.map((c, i) => h('th', {
    class: [colClass(c), c.sort ? 'sortable' : ''].filter(Boolean).join(' ') || null,
    title: c.title, scope: 'col', tabindex: c.sort ? '0' : null,
    onclick: () => c.sort && sortBy(i),
    onkeydown: (e) => { if (c.sort && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); sortBy(i); } },
  }, c.label));

  // riga dei gruppi di colonne
  let groupRow = null;
  if (columns.some((c) => c.group)) {
    const cells = [];
    for (let i = 0; i < columns.length;) {
      const g = columns[i].group;
      let span = 1;
      while (i + span < columns.length && columns[i + span].group === g) span++;
      cells.push(h('th', { colspan: span, class: g ? `g${columns[i].sep ? ' sep' : ''}` : null }, g ? h('span', {}, g) : ''));
      i += span;
    }
    groupRow = h('tr', { class: 'groups' }, cells);
  }

  function sortBy(i) {
    if (idx === i) dir = -dir; else { idx = i; dir = columns[i].num ? -1 : 1; }
    paint();
  }
  function cellContent(v) { return v === DASH || v === '' || v === null || v === undefined ? h('span', { class: 'dim' }, DASH) : v; }
  function paint() {
    const c = columns[idx];
    const sorted = c && c.sort ? [...rows].sort((a, b) => {
      const va = c.sort(a), vb = c.sort(b);
      if (va === vb) return 0;
      if (va === null || va === undefined) return 1;   // i valori mancanti vanno sempre in fondo
      if (vb === null || vb === undefined) return -1;
      return (typeof va === 'string' ? va.localeCompare(vb, 'it', { sensitivity: 'base' }) : va - vb) * dir;
    }) : rows;
    ths.forEach((th, i) => {
      if (i === idx && columns[i].sort) th.setAttribute('aria-sort', dir === 1 ? 'ascending' : 'descending');
      else th.removeAttribute('aria-sort');
    });
    tbody.replaceChildren(...sorted.map((r) => {
      const link = href ? href(r) : null;
      return h('tr', {
        class: [link ? 'link' : '', rowClass ? rowClass(r) : ''].join(' ').trim() || null,
        tabindex: link ? '0' : null,
        onclick: link ? (e) => { if (!e.target.closest('a')) location.hash = link; } : null,
        onkeydown: link ? (e) => { if (e.key === 'Enter') location.hash = link; } : null,
      }, columns.map((col) => h('td', { class: colClass(col) }, cellContent(col.cell(r)))));
    }));
  }
  paint();
  return h('div', { class: 'table-wrap' }, h('table', {}, h('thead', {}, groupRow, h('tr', {}, ths)), tbody));
}

/** Barra di ricerca + filtri sopra una tabella. */
function toolbar(onSearch, chips, count) {
  return h('div', { class: 'toolbar' },
    onSearch ? h('label', { class: 'search' }, icon('search'),
      h('input', { type: 'search', placeholder: 'Cerca nome o tag…', 'aria-label': 'Cerca', oninput: (e) => onSearch(e.target.value) })) : null,
    chips, count ? h('span', { class: 'count' }, count) : null);
}
function chip(label, pressed, onToggle) {
  const el = h('button', { type: 'button', class: 'chip', 'aria-pressed': String(pressed),
    onclick: () => { pressed = !pressed; el.setAttribute('aria-pressed', String(pressed)); onToggle(pressed); } }, label);
  return el;
}

/* =====================================================================
   Grafici (SVG, una serie, crosshair + tooltip, accessibili da tastiera)
   ===================================================================== */

const tip = () => document.getElementById('tooltip');
function showTip(value, label, x, y) {
  const t = tip();
  t.replaceChildren(h('div', { class: 'tv' }, value), h('div', { class: 'tl' }, label));
  t.hidden = false;
  const r = t.getBoundingClientRect();
  let left = x + 14, top = y - r.height - 10;
  if (left + r.width > window.innerWidth - 8) left = x - r.width - 14;
  if (top < 8) top = y + 14;
  t.style.left = `${left}px`;
  t.style.top = `${top}px`;
}
const hideTip = () => { tip().hidden = true; };

function niceStep(range, count) {
  const raw = range / Math.max(1, count);
  const p = 10 ** Math.floor(Math.log10(raw || 1));
  const m = raw / p;
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p;
}
function yScale(values, { zero = false, ticks = 4 } = {}) {
  let lo = Math.min(...values), hi = Math.max(...values);
  if (zero) lo = Math.min(0, lo);
  if (lo === hi) { hi = lo + 1; if (!zero) lo -= 1; }
  const step = Math.max(niceStep(hi - lo, ticks), Number.isInteger(lo) && Number.isInteger(hi) ? 1 : 0);
  lo = Math.floor(lo / step) * step;
  hi = Math.ceil(hi / step) * step;
  const out = [];
  for (let v = lo; v <= hi + step / 2; v += step) out.push(Math.round(v * 1e6) / 1e6);
  return { lo, hi, ticks: out };
}

function chart(kind, spec) {
  const el = h('div', { class: 'chart' });
  el._chart = { kind, spec };
  return el;
}
function drawCharts() {
  for (const el of state.charts) {
    if (!el.isConnected) continue;
    const { kind, spec } = el._chart;
    el.replaceChildren();
    if (kind === 'line') drawLine(el, spec); else drawBars(el, spec);
  }
}

function frame(el, height) {
  const cs = getComputedStyle(el);
  const width = Math.max(260, el.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight));
  const m = { top: 16, right: 12, bottom: 26, left: 46 };
  const svg = s('svg', { width, height, viewBox: `0 0 ${width} ${height}`, tabindex: '0', role: 'img' });
  el.append(svg);
  return { svg, width, height, m, iw: width - m.left - m.right, ih: height - m.top - m.bottom };
}
function axisY(f, sc, fmtY) {
  const y = (v) => f.m.top + f.ih - ((v - sc.lo) / (sc.hi - sc.lo)) * f.ih;
  for (const t of sc.ticks) {
    f.svg.append(s('line', { class: t === sc.lo ? 'baseline' : 'gridline', x1: f.m.left, x2: f.m.left + f.iw, y1: y(t), y2: y(t) }));
    const label = s('text', { class: 'tick', x: f.m.left - 10, y: y(t) + 4, 'text-anchor': 'end' });
    label.textContent = fmtY(t);
    f.svg.append(label);
  }
  return y;
}
function xLabels(f, n, x, labelOf) {
  const maxLabels = Math.max(2, Math.floor(f.iw / 80));
  const every = Math.max(1, Math.ceil(n / maxLabels));
  for (let i = 0; i < n; i += every) {
    const t = s('text', { class: 'tick', x: x(i), y: f.height - 6, 'text-anchor': 'middle' });
    t.textContent = labelOf(i);
    f.svg.append(t);
  }
}

/** Linea con crosshair. spec: { points:[{t, v}], label, fmtY, zero, hourly } */
function drawLine(el, { points, label, fmtY = fmt, zero = false, hourly = false }) {
  const pts = points.filter((p) => p.v !== null && p.v !== undefined);
  if (pts.length < 2) { el.append(empty('Servono altri dati per disegnare l\'andamento: si accumulano a ogni apertura e aggiornamento.')); return; }
  const f = frame(el, 220);
  f.svg.setAttribute('aria-label', `${label}: da ${fmtY(pts[0].v)} a ${fmtY(pts[pts.length - 1].v)}`);
  const sc = yScale(pts.map((p) => p.v), { zero });
  const t0 = parseTs(pts[0].t).getTime(), t1 = parseTs(pts[pts.length - 1].t).getTime();
  const x = (i) => f.m.left + ((parseTs(pts[i].t).getTime() - t0) / Math.max(1, t1 - t0)) * f.iw;
  const y = axisY(f, sc, fmtY);
  const dateLabel = (i) => {
    const d = parseTs(pts[i].t);
    return hourly ? d.toLocaleString('it-IT', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : fmtShort(d);
  };
  xLabels(f, pts.length, x, (i) => fmtShort(parseTs(pts[i].t)));
  const last = pts.length - 1;
  const linePath = pts.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p.v).toFixed(1)}`).join('');
  if (zero) f.svg.append(s('path', { class: 'area', d: `${linePath}L${x(last)},${y(sc.lo)}L${x(0)},${y(sc.lo)}Z` }));
  f.svg.append(s('path', { class: 'line', d: linePath }));
  const end = s('text', { class: 'endlabel', x: x(last), y: Math.max(12, y(pts[last].v) - 10), 'text-anchor': 'end' });
  end.textContent = fmtY(pts[last].v);
  f.svg.append(end, s('circle', { class: 'dot', cx: x(last), cy: y(pts[last].v), r: 4 }));

  const cross = s('line', { class: 'cross', y1: f.m.top, y2: f.m.top + f.ih, visibility: 'hidden' });
  const dot = s('circle', { class: 'dot', r: 4.5, visibility: 'hidden' });
  f.svg.append(cross, dot);
  let cur = -1;
  function focusAt(i, clientX, clientY) {
    cur = Math.max(0, Math.min(last, i));
    const cx = x(cur), cy = y(pts[cur].v);
    cross.setAttribute('x1', cx); cross.setAttribute('x2', cx);
    dot.setAttribute('cx', cx); dot.setAttribute('cy', cy);
    cross.setAttribute('visibility', 'visible'); dot.setAttribute('visibility', 'visible');
    const box = f.svg.getBoundingClientRect();
    showTip(fmtY(pts[cur].v), `${label} · ${dateLabel(cur)}`, clientX ?? box.left + cx, clientY ?? box.top + cy);
  }
  function clear() { cross.setAttribute('visibility', 'hidden'); dot.setAttribute('visibility', 'hidden'); hideTip(); }
  const hit = s('rect', { x: f.m.left, y: 0, width: f.iw, height: f.height, fill: 'transparent' });
  f.svg.append(hit);
  hit.addEventListener('pointermove', (e) => {
    const px = e.clientX - f.svg.getBoundingClientRect().left;
    let best = 0;
    for (let i = 1; i <= last; i++) if (Math.abs(x(i) - px) < Math.abs(x(best) - px)) best = i;
    focusAt(best, e.clientX, e.clientY);
  });
  hit.addEventListener('pointerleave', clear);
  f.svg.addEventListener('blur', clear);
  f.svg.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault();
      focusAt(cur < 0 ? last : cur + (e.key === 'ArrowRight' ? 1 : -1));
    }
  });
}

/** Colonne. spec: { items:[{label, v, tip}], label, fmtY } */
function drawBars(el, { items, label, fmtY = fmt }) {
  if (!items.length) { el.append(empty('Nessun dato nel periodo.')); return; }
  const f = frame(el, 220);
  const sc = yScale(items.map((d) => d.v), { zero: true });
  const y = axisY(f, sc, fmtY);
  const band = f.iw / items.length;
  const bw = Math.max(1, Math.min(28, band - Math.max(2, band * 0.25)));
  const x = (i) => f.m.left + i * band + band / 2;
  f.svg.setAttribute('aria-label', `${label}: ${items.length} colonne`);
  xLabels(f, items.length, x, (i) => items[i].label);

  const bars = items.map((d, i) => {
    const top = y(d.v), base = y(0), hgt = base - top;
    const r = Math.min(4, bw / 2, hgt);
    const x0 = x(i) - bw / 2, x1 = x0 + bw;
    const path = hgt <= 0 ? '' :
      `M${x0},${base}V${top + r}Q${x0},${top} ${x0 + r},${top}H${x1 - r}Q${x1},${top} ${x1},${top + r}V${base}Z`;
    const bar = s('path', { class: 'bar', d: path });
    f.svg.append(bar);
    return bar;
  });
  let cur = -1;
  function focusAt(i, cx, cy) {
    cur = Math.max(0, Math.min(items.length - 1, i));
    bars.forEach((b, j) => b.classList.toggle('hl', j === cur));
    const box = f.svg.getBoundingClientRect();
    showTip(fmtY(items[cur].v), items[cur].tip || items[cur].label, cx ?? box.left + x(cur), cy ?? box.top + y(items[cur].v));
  }
  function clear() { bars.forEach((b) => b.classList.remove('hl')); hideTip(); }
  items.forEach((d, i) => {
    const hit = s('rect', { x: f.m.left + i * band, y: f.m.top, width: band, height: f.ih, fill: 'transparent' });
    hit.addEventListener('pointermove', (e) => focusAt(i, e.clientX, e.clientY));
    hit.addEventListener('pointerleave', clear);
    f.svg.append(hit);
  });
  f.svg.addEventListener('blur', clear);
  f.svg.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault();
      focusAt(cur < 0 ? items.length - 1 : cur + (e.key === 'ArrowRight' ? 1 : -1));
    }
  });
}

/* =====================================================================
   Blocchi condivisi
   ===================================================================== */

function scoreboard(w) {
  const total = (w.team_size || 0) * (w.attacks_per_member || 0);
  const bar = (label, value, max, text, cls = '') => h('div', { class: 'bar-row' },
    h('div', { class: 'lbl' }, h('span', {}, label), h('b', {}, text)),
    h('div', { class: `track ${cls}`.trim() }, h('span', { style: { width: `${max ? Math.min(100, (100 * value) / max) : 0}%` } })));
  return [
    h('div', { class: 'scoreboard' },
      h('div', { class: 'side us' }, h('div', { class: 'who' }, state.clanName || 'Il nostro clan'), h('div', { class: 'what' }, `${w.team_size} giocatori`)),
      h('div', {},
        h('div', { class: 'score' }, String(w.clan_stars ?? 0), h('span', { class: 'sep' }, ':'), String(w.opponent_stars ?? 0)),
        h('div', { class: 'score-sub' }, 'stelle')),
      h('div', { class: 'side them' }, h('div', { class: 'who' }, w.opponent_name || '?'), h('div', { class: 'what' }, w.war_type === 'cwl' ? 'Lega guerre tra clan' : 'Guerra tra clan'))),
    h('div', { class: 'bars' },
      bar('Distruzione', w.clan_destruction || 0, 100, `${nf1.format(w.clan_destruction || 0)}%`),
      bar('Distruzione avversario', w.opponent_destruction || 0, 100, `${nf1.format(w.opponent_destruction || 0)}%`, 'them')),
    h('div', { class: 'bars' },
      bar('Attacchi usati', w.clan_attacks || 0, total, `${w.clan_attacks ?? 0} / ${total}`),
      w.opponent_attacks === null && w.partial ? null : bar('Attacchi avversari', w.opponent_attacks || 0, total, `${w.opponent_attacks ?? 0} / ${total}`, 'them')),
  ];
}

function liveWarCard(w, missing) {
  if (!w) return null;
  const when = w.state === 'preparation' ? `inizia ${fmtDateTime(w.start_time)}` : `finisce ${fmtDateTime(w.end_time)}`;
  return card({
    cls: 'live',
    title: h('span', { class: 'live-badge' }, w.state === 'preparation' ? 'In preparazione' : 'Guerra in corso'),
    right: h('a', { class: 'right', href: `#/guerra/${encodeURIComponent(w.war_key)}` }, 'Dettaglio guerra →'),
    sub: when,
  },
  scoreboard(w),
  w.state === 'inWar' ? body(missing.length
    ? [h('div', { class: 'muted small' }, `Devono ancora attaccare (${missing.length})`),
       h('ul', { class: 'pill-list' }, missing.map((m) =>
         h('li', {}, h('span', { class: 'dim' }, `#${m.map_position} `), m.name, h('span', { class: 'dim' }, `  ${m.attacks_used}/${w.attacks_per_member}`))))]
    : status('Tutti hanno usato i loro attacchi', 'good')) : h('div', { style: { height: '14px' } }));
}

function eventsTable(events, { withPlayer = true } = {}) {
  return dataTable({
    rows: events, emptyText: 'Nessun movimento nel periodo.', desc: true,
    columns: [
      { label: 'Quando', sort: (e) => e.ts, cell: (e) => fmtDateTime(e.ts) },
      { label: 'Evento', sort: (e) => e.type, cell: (e) => status(...(EVENT_TYPES[e.type] || [e.type, 'neutral'])) },
      withPlayer && { label: 'Giocatore', sort: (e) => (e.name || '').toLowerCase(), cell: (e) => player(e, { role: false }) },
      { label: 'Dettaglio', cell: (e) => e.detail || DASH },
    ].filter(Boolean),
  });
}

/* =====================================================================
   Viste
   ===================================================================== */

async function viewOverview() {
  const o = await api('overview');
  const c = o.clan;
  const rec = o.totals.recent_record;
  const played = (c.war_wins || 0) + (c.war_losses || 0) + (c.war_ties || 0);
  const hourly = state.days <= 7;
  return {
    title: 'Panoramica',
    sub: `storico dal ${fmtDate(o.first_snapshot)} · grafici: ${periodLabel(o.first_snapshot, state.days)}`,
    body: [
      tiles([
        { icon: 'users', tone: 'blue', l: 'Membri', v: `${c.members_count}`, note: 'su 50 posti' },
        { icon: 'gift', tone: 'teal', l: 'Truppe donate', v: fmt(o.totals.season_donations), note: `stagione in corso · ${o.totals.season_donors} donatori` },
        { icon: 'clock', tone: 'rose', l: 'Inattivi', v: fmt(o.totals.inactive), note: `ultime 48 ore · ${o.totals.at_risk} potenzialmente inattivi`, info: inactiveInfo() },
        { icon: 'shield', tone: 'violet', l: 'Guerre vinte', v: fmt(c.war_wins), note: played && c.war_losses !== null ? `${Math.round((100 * c.war_wins) / played)}% di ${nf.format(played)}` : null },
        { icon: 'zap', tone: 'green', l: 'Serie di vittorie', v: fmt(c.war_win_streak ?? 0), note: rec.win + rec.lose + rec.tie ? `tracciate: ${rec.win}V ${rec.lose}S ${rec.tie}P` : null },
        { icon: 'trophy', tone: 'amber', l: 'Leghe', v: [c.war_league || DASH, h('br'), h('span', { class: 'muted' }, c.capital_league || DASH)], text: true },
      ], 6),
      liveWarCard(o.live_war, o.live_missing),
      h('div', { class: 'grid-3' },
        card({ title: 'Truppe donate al giorno', sub: `somma di tutti i membri · rilevate ${periodLabel(o.first_snapshot, state.days)}` },
          chart('bars', {
            label: 'Truppe donate',
            items: o.daily_donations.map((d) => {
              const dt = new Date(`${d.day}T12:00:00`);
              return { label: fmtShort(dt), v: d.donations, tip: dt.toLocaleDateString('it-IT', { weekday: 'long', day: 'numeric', month: 'long' }) };
            }),
          })),
        card({ title: 'Più generosi', sub: `truppe donate ${periodLabel(o.first_snapshot, state.days)}` },
          body(o.top_donors.some((d) => d.value)
            ? h('ol', { class: 'ranking' }, o.top_donors.filter((d) => d.value).map((d) =>
              h('li', {}, player(d, { role: false }), h('span', { class: 'v' }, fmt(d.value)))))
            : empty('Ancora nessuna donazione registrata.')))),
      h('div', { class: 'grid-2' },
        card({ title: 'Membri nel clan' }, chart('line', {
          label: 'Membri', hourly, points: o.trend.map((p) => ({ t: p.t, v: p.members_count })),
        })),
        card({ title: 'Punti clan' }, chart('line', {
          label: 'Punti clan', hourly, points: o.trend.map((p) => ({ t: p.t, v: p.points })),
        }))),
      card({ title: 'Ultimi movimenti', right: h('a', { class: 'right', href: '#/movimenti' }, 'Tutti i movimenti →') },
        eventsTable(o.events)),
    ],
  };
}

async function viewMembers() {
  const d = await api('members');
  let query = '', onlyInactive = false;
  const holder = h('div');
  const count = h('span');
  // classifica per livello di attività: prima le fasce Top (per posizione), poi Attivo,
  // Potenzialmente inattivo, Inattivo; dentro ogni livello per indice di stagione (pari merito = stessa posizione)
  const activityKey = (m) => (m.activity && m.activity.rank ? m.activity.rank - 100
    : LEVEL[m.level].order * 10 - (m.activity ? m.activity.score : 0));
  const rank = new Map();
  [...d.members].sort((a, b) => activityKey(a) - activityKey(b)).forEach((m, i, arr) => {
    rank.set(m.tag, i > 0 && activityKey(arr[i - 1]) === activityKey(m) ? rank.get(arr[i - 1].tag) : i + 1);
  });
  const columns = [
    { label: '#', num: true, title: 'Posizione per livello di attività: fasce Top, poi Attivo, Potenzialmente inattivo, Inattivo',
      sort: (m) => rank.get(m.tag), cell: (m) => h('span', { class: `rank r${rank.get(m.tag)}` }, String(rank.get(m.tag))) },
    { label: 'Giocatore', sort: (m) => (m.name || '').toLowerCase(), cell: (m) => player(m, { role: false }) },
    { label: 'Ruolo', sort: (m) => ROLE_ORDER[m.role] ?? 9, cell: (m) => roleBadge(m.role) },
    { label: 'TH', num: true, sort: (m) => m.town_hall, cell: (m) => thPill(m.town_hall) },
    { label: 'Donate', num: true, group: 'Truppe', sep: true, title: 'Stagione in corso', sort: (m) => m.donations, cell: (m) => fmt(m.donations) },
    { label: 'Ricevute', num: true, group: 'Truppe', title: 'Stagione in corso', sort: (m) => m.received, cell: (m) => fmt(m.received) },
    { label: 'Attacchi in guerra', num: true, sep: true, title: 'Attacchi fatti / a disposizione nelle guerre della stagione (normali e CWL, compresa quella in corso)',
      sort: (m) => { const x = m.activity && m.activity.season; return x && x.war_avail ? x.war / x.war_avail : -1; },
      cell: (m) => { const x = m.activity && m.activity.season;
        return x && x.war_avail ? h('b', { class: x.war < x.war_avail ? 'missing' : null }, `${x.war}/${x.war_avail}`) : DASH; } },
    { label: 'Oro capitale', num: true, sep: true, title: 'Oro della capitale saccheggiato nell\'ultimo weekend raid', sort: (m) => m.raid_loot, cell: (m) => fmt(m.raid_loot) },
    { label: 'Livello attività', num: true, title: 'Top 1/3/5/10: classifica della stagione. Altri livelli: ultime 48 ore. Passa sopra un valore per il dettaglio',
      sort: activityKey, cell: (m) => levelPill(m.activity) },
  ];
  function paint() {
    const q = query.trim().toLowerCase();
    const rows = d.members.filter((m) =>
      (!q || (m.name || '').toLowerCase().includes(q) || m.tag.toLowerCase().includes(q)) && (!onlyInactive || m.inactive || m.at_risk));
    count.textContent = `${rows.length} di ${d.members.length} membri`;
    holder.replaceChildren(dataTable({ columns, rows, sortIndex: 0, href: (m) => memberHref(m.tag), emptyText: 'Nessun membro corrisponde ai filtri.' }));
  }
  paint();
  const ths = d.members.map((m) => m.town_hall).filter(Boolean);
  const avgTh = ths.length ? ths.reduce((a, b) => a + b, 0) / ths.length : null;
  const donated = d.members.reduce((a, m) => a + (m.donations || 0), 0);
  const received = d.members.reduce((a, m) => a + (m.received || 0), 0);
  const donors = d.members.filter((m) => m.donations > 0).length;
  const loot = d.members.reduce((a, m) => a + (m.raid_loot || 0), 0);
  const raiders = d.members.filter((m) => m.raid_loot !== null && m.raid_loot !== undefined).length;
  const inactive = d.members.filter((m) => m.inactive).length;
  const atRisk = d.members.filter((m) => m.at_risk).length;
  return {
    title: 'Membri',
    sub: `${d.members.length} giocatori · classifica per livello di attività · clicca un nome per la sua scheda`,
    body: [
      tiles([
        { icon: 'users', tone: 'blue', l: 'Membri', v: fmt(d.members.length),
          note: avgTh ? `su 50 posti · TH medio ${nf1.format(avgTh)}` : 'su 50 posti' },
        { icon: 'gift', tone: 'teal', l: 'Truppe donate', v: fmt(donated),
          note: `stagione in corso · ${donors} donatori · ${fmt(received)} ricevute` },
        { icon: 'coins', tone: 'amber', l: 'Oro capitale', v: fmt(loot),
          note: raiders ? `ultimo weekend raid · ${raiders} partecipanti` : 'ultimo weekend raid' },
        { icon: 'clock', tone: 'rose', l: 'Inattivi', v: fmt(inactive), note: `ultime 48 ore · ${atRisk} potenzialmente inattivi`, info: inactiveInfo(d.members) },
      ]),
      card({},
        toolbar((v) => { query = v; paint(); }, chip('Inattivi e potenzialmente inattivi', false, (on) => { onlyInactive = on; paint(); }), count),
        holder),
    ],
  };
}

/** Valore dell'indice CWL con barra; al passaggio del mouse, il dettaglio dei parametri. */
function cwlPill(m) {
  const c = m.cwl;
  const tone = c.total >= 7.5 ? 'hi' : c.total >= 5 ? 'mid' : 'lo';
  const el = h('span', { class: `cwl-idx ${tone}${c.partial ? ' partial' : ''}`, tabindex: '0' },
    h('b', {}, idx1.format(c.total)),
    h('span', { class: 'sc-bar' }, h('i', { style: { width: `${(c.total / 10) * 100}%` } })));
  el.addEventListener('mouseenter', () => showScoreCard(el, m, cwlCard));
  el.addEventListener('focus', () => showScoreCard(el, m, cwlCard));
  el.addEventListener('mouseleave', hideScoreCard);
  el.addEventListener('blur', hideScoreCard);
  return el;
}

/** Attacchi fatti / a disposizione, con i mancati sotto. */
const attacksCell = (m) => (m.available
  ? [h('b', {}, `${m.attacks}/${m.available}`), m.missed ? h('div', { class: 'tag' }, `${m.missed} mancati`) : null] : DASH);

async function viewStats() {
  const d = await api('stats');
  let query = '', onlyAttackers = true;
  const holder = h('div');
  const count = h('span');
  const G1 = 'Esito degli attacchi';
  const columns = [
    { label: 'Giocatore', sort: (m) => (m.name || '').toLowerCase(), cell: (m) => player(m) },
    { label: 'TH', num: true, sort: (m) => m.town_hall, cell: (m) => thPill(m.town_hall) },
    { label: 'Indice CWL', num: true, title: 'Chi dovrebbe partecipare alla CWL, da 1 a 10: passa sopra il valore per il dettaglio',
      sort: (m) => m.cwl.total, cell: (m) => cwlPill(m) },
    { label: 'Attacchi', num: true, sep: true, title: 'Attacchi fatti / attacchi a disposizione nel periodo (guerre normali e CWL)',
      sort: (m) => (m.available ? m.attacks / m.available : null),
      cell: attacksCell },
    { label: '3⭐', num: true, group: G1, sep: true, title: '% di attacchi da 3 stelle', sort: (m) => ratio(m.s3, m.attacks), cell: (m) => pct(m.s3, m.attacks) },
    { label: '2⭐', num: true, group: G1, title: '% di attacchi da 2 stelle', sort: (m) => ratio(m.s2, m.attacks), cell: (m) => pct(m.s2, m.attacks) },
    { label: '1⭐', num: true, group: G1, title: '% di attacchi da 1 stella', sort: (m) => ratio(m.s1, m.attacks), cell: (m) => pct(m.s1, m.attacks) },
    { label: 'TH medio', num: true, group: G1, title: 'Livello medio del municipio attaccato', sort: (m) => m.avg_def_th,
      cell: (m) => (m.avg_def_th === null ? DASH : nf1.format(m.avg_def_th)) },
  ];
  function paint() {
    const q = query.trim().toLowerCase();
    const rows = d.members.filter((m) =>
      (!q || (m.name || '').toLowerCase().includes(q) || m.tag.toLowerCase().includes(q)) && (!onlyAttackers || m.available > 0));
    count.textContent = `${rows.length} di ${d.members.length} membri`;
    holder.replaceChildren(dataTable({
      columns, rows, sortIndex: 2, desc: true, href: (m) => memberHref(m.tag),
      emptyText: d.wars ? 'Nessun membro corrisponde ai filtri.'
        : 'Ancora nessuna guerra registrata nel periodo: le percentuali compaiono dopo i primi attacchi.',
    }));
  }
  paint();
  const totalAttacks = d.members.reduce((a, m) => a + m.attacks, 0);
  const total3 = d.members.reduce((a, m) => a + m.s3, 0);
  return {
    title: 'Statistiche attacchi',
    sub: `${d.wars} ${d.wars === 1 ? 'guerra' : 'guerre'} negli ultimi ${d.days} giorni · normali e CWL`,
    body: [
      tiles([
        { icon: 'target', tone: 'blue', l: 'Attacchi', v: fmt(totalAttacks), note: `in ${d.wars} ${d.wars === 1 ? 'guerra' : 'guerre'}` },
        { icon: 'star', tone: 'amber', l: 'Attacchi da 3⭐', v: totalAttacks ? `${Math.round((100 * total3) / totalAttacks)}%` : DASH, note: `${total3} su ${totalAttacks} attacchi` },
        { icon: 'x', tone: 'rose', l: 'Attacchi mancati', v: fmt(d.members.reduce((a, m) => a + m.missed, 0)), note: 'nelle guerre concluse' },
        { icon: 'check', tone: 'teal', l: 'Attacchi usati', v: `${fmt(totalAttacks)}/${fmt(d.members.reduce((a, m) => a + m.available, 0))}`, note: 'fatti / a disposizione' },
      ]),
      card({
        foot: 'Accanto a ogni percentuale c\'è il campione (attacchi con quel risultato / attacchi fatti). Il TH medio attaccato è noto per le guerre registrate dal 12/12/2026. Indice CWL: verde da 7,5, giallo da 5, rosso sotto; * = stima parziale (nessuna guerra registrata).',
      },
      toolbar((v) => { query = v; paint(); }, chip('Solo chi era in guerra', true, (on) => { onlyAttackers = on; paint(); }), count),
      holder),
    ],
  };
}

async function viewMember(tag) {
  const d = await api(`member/${encodeURIComponent(tag)}`);
  const i = d.info, l = d.latest || {};
  const ws = d.war_stats;
  const hourly = state.days <= 7;
  return {
    title: i.name,
    back: ['#/membri', 'Membri'],
    sub: [badge(`TH ${l.town_hall ?? '?'}`, 'th'), roleBadge(i.role), h('span', {}, `${i.tag} · livello ${l.exp_level ?? '?'}`),
      i.in_clan ? h('span', {}, `· nel clan dal ${fmtDate(i.first_seen)}`) : status(`uscito il ${fmtDate(i.last_seen)}`, 'bad')],
    body: [
      tiles([
        { icon: 'gift', tone: 'teal', l: 'Truppe donate', v: fmt(l.donations), note: 'stagione in corso' },
        { icon: 'download', tone: 'blue', l: 'Truppe ricevute', v: fmt(l.donations_received), note: 'stagione in corso' },
        { icon: 'trophy', tone: 'amber', l: 'Trofei', v: fmt(l.trophies) },
        { icon: 'activity', tone: 'green', l: 'Livello attività', v: levelPill(d.activity, true), text: true,
          note: d.activity ? activityDetail(d.activity) : 'non è più nel clan', info: inactiveInfo() },
        { icon: 'target', tone: 'blue', l: 'Attacchi in guerra', v: ws.wars ? `${ws.used}/${ws.available}` : DASH, note: ws.wars ? `${ws.wars} guerre concluse` : 'nessuna guerra conclusa' },
        { icon: 'x', tone: 'rose', l: 'Attacchi mancati', v: ws.wars ? fmt(ws.available - ws.used) : DASH },
        { icon: 'star', tone: 'amber', l: 'Stelle per attacco', v: ws.avg_stars !== null ? nf1.format(ws.avg_stars) : DASH, note: ws.used ? `${ws.three_stars} da 3 stelle` : null },
        { icon: 'activity', tone: 'violet', l: 'Distruzione media', v: ws.avg_destruction !== null ? `${Math.round(ws.avg_destruction)}%` : DASH },
      ]),
      h('div', { class: 'grid-2' },
        card({ title: 'Truppe donate', sub: `contatore della stagione · ultimi ${state.days} giorni` }, chart('line', {
          label: 'Donate', hourly, zero: true, points: d.series.map((p) => ({ t: p.t, v: p.donations })),
        })),
        card({ title: 'Trofei', sub: `ultimi ${state.days} giorni` }, chart('line', {
          label: 'Trofei', hourly, points: d.series.map((p) => ({ t: p.t, v: p.trophies })),
        }))),
      card({ title: 'Guerre' }, dataTable({
        rows: d.wars, desc: true, emptyText: 'Nessuna guerra registrata per questo giocatore.',
        href: (w) => `#/guerra/${encodeURIComponent(w.war_key)}`,
        columns: [
          { label: 'Inizio', sort: (w) => w.start_time, cell: (w) => fmtDate(w.start_time) },
          { label: 'Avversario', cell: (w) => [h('b', {}, w.opponent_name || ''), h('div', { class: 'tag' }, w.war_type === 'cwl' ? 'CWL' : 'Guerra normale')] },
          { label: 'Pos.', num: true, cell: (w) => `#${w.map_position}` },
          { label: 'Attacchi', cell: (w) => (w.attacks.length
            ? w.attacks.map((a) => h('span', { style: { marginRight: '18px' } }, stars(a.stars), h('b', {}, ` ${Math.round(a.destruction)}%`)))
            : (w.state === 'warEnded' && !w.partial ? status('nessun attacco', 'bad') : DASH)) },
          { label: 'Usati', num: true, cell: (w) => `${w.attacks_used}/${w.attacks_per_member}` },
          { label: 'Esito', cell: (w) => (w.result ? status(...RESULTS[w.result]) : status(WAR_STATES[w.state] || w.state, 'warn')) },
        ],
      })),
      h('div', { class: 'grid-2' },
        card({ title: 'Raid della capitale' }, dataTable({
          rows: d.raids, desc: true, emptyText: 'Nessun raid registrato.',
          columns: [
            { label: 'Weekend', sort: (r) => r.start_time, cell: (r) => fmtDate(r.start_time) },
            { label: 'Attacchi', num: true, cell: (r) => `${r.attacks}/${(r.attack_limit || 0) + (r.bonus_attack_limit || 0)}` },
            { label: 'Oro saccheggiato', num: true, sort: (r) => r.loot, cell: (r) => fmt(r.loot) },
          ],
        })),
        card({ title: 'Movimenti' }, eventsTable(d.events, { withPlayer: false }))),
    ],
  };
}

async function viewWars() {
  const d = await api('wars');
  const r = d.record;
  return {
    title: 'Guerre',
    sub: 'guerre normali e della Lega guerre tra clan registrate dal tracker',
    body: [
      tiles([
        { icon: 'shield', tone: 'blue', l: 'Guerre tracciate', v: fmt(d.wars.length) },
        { icon: 'check', tone: 'green', l: 'Vittorie', v: fmt(r.win) }, { icon: 'x', tone: 'rose', l: 'Sconfitte', v: fmt(r.lose) }, { icon: 'flag', tone: 'slate', l: 'Pareggi', v: fmt(r.tie) },
      ]),
      card({}, dataTable({
        rows: d.wars, desc: true, href: (w) => `#/guerra/${encodeURIComponent(w.war_key)}`,
        emptyText: 'Nessuna guerra registrata finora.',
        columns: [
          { label: 'Inizio', sort: (w) => w.start_time, cell: (w) => fmtDateTime(w.start_time) },
          { label: 'Avversario', sort: (w) => (w.opponent_name || '').toLowerCase(),
            cell: (w) => [h('b', {}, w.opponent_name || ''), h('div', { class: 'tag' }, w.war_type === 'cwl' ? 'CWL' : 'Guerra normale')] },
          { label: 'Formato', num: true, sort: (w) => w.team_size, cell: (w) => `${w.team_size} vs ${w.team_size}` },
          { label: 'Stelle', num: true, sort: (w) => w.clan_stars, cell: (w) => h('b', {}, `${w.clan_stars ?? 0} : ${w.opponent_stars ?? 0}`) },
          { label: 'Distruzione', num: true, sort: (w) => w.clan_destruction,
            cell: (w) => `${nf1.format(w.clan_destruction || 0)}% : ${nf1.format(w.opponent_destruction || 0)}%` },
          { label: 'Attacchi usati', num: true, sort: (w) => w.clan_attacks,
            cell: (w) => `${w.clan_attacks ?? 0}/${(w.team_size || 0) * (w.attacks_per_member || 0)}` },
          { label: 'Esito', sort: (w) => w.result || w.state,
            cell: (w) => (w.result ? status(...RESULTS[w.result]) : status(WAR_STATES[w.state] || w.state, 'warn')) },
        ],
      })),
    ],
  };
}

async function viewWar(key) {
  const d = await api(`war/${encodeURIComponent(key)}`);
  const w = d.war;
  const apm = w.attacks_per_member;
  const attackCols = Array.from({ length: apm }, (_, k) => ({
    label: `Attacco ${k + 1}`, group: 'Attacchi', sep: k === 0,
    sort: (m) => (m.attacks[k] ? m.attacks[k].stars * 1000 + m.attacks[k].destruction : -1),
    cell: (m) => {
      const a = m.attacks[k];
      if (!a) {
        if (w.state === 'warEnded') return w.partial ? h('span', { class: 'dim' }, 'non registrato') : status('mancato', 'bad');
        return w.state === 'inWar' ? status('da fare', 'warn') : DASH;
      }
      const dur = a.duration || 0;
      return [stars(a.stars), h('b', {}, ` ${Math.round(a.destruction)}%`), h('span', { class: 'tag' }, `  ${Math.floor(dur / 60)}:${String(dur % 60).padStart(2, '0')}`)];
    },
  }));
  return {
    title: `${w.war_type === 'cwl' ? 'CWL' : 'Guerra'} contro ${w.opponent_name || '?'}`,
    back: ['#/guerre', 'Guerre'],
    sub: [w.result ? status(...RESULTS[w.result]) : status(WAR_STATES[w.state] || w.state, 'warn'),
      `${w.team_size} vs ${w.team_size} · ${fmtDateTime(w.start_time)} – ${fmtDateTime(w.end_time)}`],
    body: [
      card({}, scoreboard(w), h('div', { style: { height: '14px' } })),
      w.partial ? card({}, body(h('p', { class: 'muted', style: { margin: 0 } },
        'Risultato preso dal registro guerre del clan: il tracker non ha visto la guerra fino alla fine, ',
        'quindi gli attacchi dei singoli giocatori sono incompleti e non vengono contati come mancati.'))) : null,
      card({ title: 'Schieramento', sub: 'clicca un giocatore per la sua scheda' }, dataTable({
        rows: d.lineup, href: (m) => memberHref(m.tag), emptyText: 'Schieramento non registrato.',
        columns: [
          { label: 'Pos.', num: true, sort: (m) => m.map_position, cell: (m) => h('span', { class: 'dim' }, `#${m.map_position}`) },
          { label: 'Giocatore', sort: (m) => (m.name || '').toLowerCase(), cell: (m) => player(m, { role: false }) },
          { label: 'TH', num: true, sort: (m) => m.town_hall, cell: (m) => thPill(m.town_hall) },
          ...attackCols,
          { label: 'Stelle', num: true, sep: true, sort: (m) => m.stars, cell: (m) => h('b', {}, String(m.stars)) },
        ],
      })),
    ],
  };
}

async function viewRaids(start) {
  const d = await api('raids', start ? { start } : {});
  const sel = d.seasons.find((x) => x.start_time === d.selected);
  return {
    title: 'Raid della capitale',
    sub: sel ? `weekend del ${fmtDate(sel.start_time)} · ${sel.state === 'ongoing' ? 'in corso' : 'concluso'}` : null,
    body: [
      sel ? tiles([
        { icon: 'coins', tone: 'amber', l: 'Oro saccheggiato', v: fmt(sel.capital_total_loot) },
        { icon: 'target', tone: 'blue', l: 'Attacchi', v: fmt(sel.total_attacks) },
        { icon: 'check', tone: 'teal', l: 'Raid completati', v: fmt(sel.raids_completed) },
        { icon: 'zap', tone: 'violet', l: 'Distretti distrutti', v: fmt(sel.districts_destroyed) },
      ]) : null,
      h('div', { class: 'grid-3' },
        card({ title: 'Giocatori', sub: d.members.length ? 'ordinati per oro saccheggiato' : null },
          sel && !d.members.length
            ? empty('Per questo weekend l\'API fornisce solo i totali del clan: il dettaglio per giocatore si registra durante il weekend in corso.')
            : dataTable({
              rows: d.members, sortIndex: 3, desc: true, href: (m) => memberHref(m.tag),
              emptyText: 'Nessun raid registrato.',
              columns: [
                { label: 'Giocatore', sort: (m) => (m.name || '').toLowerCase(), cell: (m) => player(m, { role: false }) },
                { label: 'Attacchi', num: true, sort: (m) => m.attacks, cell: (m) => `${m.attacks}/${(m.attack_limit || 0) + (m.bonus_attack_limit || 0)}` },
                { label: 'Oro per attacco', num: true, sort: (m) => ratio(m.loot, m.attacks), cell: (m) => (m.attacks ? fmt(Math.round(m.loot / m.attacks)) : DASH) },
                { label: 'Oro saccheggiato', num: true, sort: (m) => m.loot, cell: (m) => h('b', {}, fmt(m.loot)) },
              ],
            }),
          d.not_raided.length ? body(
            h('div', { class: 'muted small' }, `Membri senza attacchi in questo weekend (${d.not_raided.length})`),
            h('ul', { class: 'pill-list' }, d.not_raided.map((m) => h('li', {}, tagLink(m.tag, m.name))))) : null),
        card({ title: 'Weekend', sub: 'clicca per il dettaglio' }, dataTable({
          rows: d.seasons, desc: true, href: (x) => `#/raid/${encodeURIComponent(x.start_time)}`,
          rowClass: (x) => (x.start_time === d.selected ? 'current' : ''),
          columns: [
            { label: 'Inizio', sort: (x) => x.start_time, cell: (x) => fmtDate(x.start_time) },
            { label: 'Oro', num: true, sort: (x) => x.capital_total_loot, cell: (x) => fmt(x.capital_total_loot) },
            { label: 'Dettaglio', num: true, cell: (x) => (x.tracked ? `${x.tracked} giocatori` : DASH) },
          ],
        }))),
    ],
  };
}

async function viewEvents() {
  const d = await api('events');
  let filter = null;
  const holder = h('div');
  const chips = [[null, 'Tutti'], ['join', 'Entrate'], ['leave', 'Uscite'], ['role_change', 'Ruoli'], ['name_change', 'Nomi']]
    .map(([k, label]) => h('button', { type: 'button', class: 'chip', 'aria-pressed': String(k === filter),
      onclick: (e) => {
        filter = k;
        chips.forEach((c) => c.setAttribute('aria-pressed', String(c === e.currentTarget)));
        paint();
      } }, label));
  function paint() { holder.replaceChildren(eventsTable(filter ? d.events.filter((e) => e.type === filter) : d.events)); }
  paint();
  const joins = d.events.filter((e) => e.type === 'join').length;
  const leaves = d.events.filter((e) => e.type === 'leave').length;
  return {
    title: 'Movimenti',
    sub: `entrate, uscite e cambi negli ultimi ${d.days} giorni`,
    body: [
      tiles([
        { icon: 'userPlus', tone: 'green', l: 'Entrati', v: fmt(joins) }, { icon: 'userMinus', tone: 'rose', l: 'Usciti', v: fmt(leaves) },
        { icon: 'trend', tone: 'blue', l: 'Saldo', v: joins - leaves > 0 ? `+${joins - leaves}` : String(joins - leaves) },
        { icon: 'award', tone: 'violet', l: 'Cambi di ruolo', v: fmt(d.events.filter((e) => e.type === 'role_change').length) },
      ]),
      card({}, toolbar(null, chips), holder),
    ],
  };
}

/* =====================================================================
   CWL: titolari, sostituti e convocati (salvati solo nel browser)
   ===================================================================== */

const CWL_STATUS = {
  t: { label: 'Titolari', one: 'Titolare', note: 'Schierati in guerra', key: '1' },
  s: { label: 'Sostituti', one: 'Sostituto', note: 'Pronti a entrare', key: '2' },
  c: { label: 'Convocati', one: 'Convocato', note: 'Nel gruppo della Lega', key: '3' },
};
const CWL_ORDER = ['t', 's', 'c'];
const ROSTER_KEY = 'cwl-roster-v2';
ICONS.chevron = '<polyline points="6 9 12 15 18 9"/>';
ICONS.tick = '<polyline points="20 6 9 17 4 12"/>';

/** Roster: { tag: 't' | 's' | 'c' }. Le spunte della versione precedente diventano convocati. */
function loadRoster() {
  try {
    const v = JSON.parse(localStorage.getItem(ROSTER_KEY) || 'null');
    if (v && typeof v === 'object' && !Array.isArray(v)) {
      return Object.fromEntries(Object.entries(v).filter(([, k]) => CWL_STATUS[k]));
    }
    const old = JSON.parse(localStorage.getItem('cwl-roster') || '[]');
    return Array.isArray(old) ? Object.fromEntries(old.filter((t) => typeof t === 'string').map((t) => [t, 'c'])) : {};
  } catch (e) { return {}; }
}
function saveRoster(r) {
  localStorage.setItem(ROSTER_KEY, JSON.stringify(r));
  localStorage.removeItem('cwl-roster');
}
/** Roster in un link: t:#A,#B|s:#C|c:#D */
const encodeRoster = (r) => CWL_ORDER.map((k) => `${k}:${Object.keys(r).filter((t) => r[t] === k).join(',')}`).join('|');
function decodeRoster(text) {
  const r = {};
  for (const part of text.split('|')) {
    const [k, list] = part.split(':');
    if (!CWL_STATUS[k] || !list) continue;
    for (const t of list.split(',')) if (t) r[t] = k;
  }
  return r;
}
const rosterLink = (r) => `${location.href.split('#')[0]}#/cwl/roster/${encodeURIComponent(encodeRoster(r))}`;
const stClass = (k) => (CWL_STATUS[k] ? `st-${k}` : 'st-none');

/* ---------- menu a tendina del ruolo ---------- */

let openMenu = null;
function closeStatusMenu(focusBack = true) {
  if (!openMenu) return;
  const { el, button } = openMenu;
  openMenu = null;
  el.remove();
  button.setAttribute('aria-expanded', 'false');
  if (focusBack) button.focus();
}
document.addEventListener('mousedown', (e) => {
  if (openMenu && !openMenu.el.contains(e.target) && !openMenu.button.contains(e.target)) closeStatusMenu(false);
});
window.addEventListener('scroll', () => closeStatusMenu(false), true);
window.addEventListener('resize', () => closeStatusMenu(false));
window.addEventListener('hashchange', () => closeStatusMenu(false));

/** Pulsante con menu: Titolare / Sostituto / Convocato / Nessuno. Tasti rapidi 1, 2, 3 e 0. */
function statusSelect(value, onChange, who) {
  const button = h('button', { type: 'button', 'aria-haspopup': 'listbox', 'aria-expanded': 'false', title: 'Ruolo in CWL (tasti 1, 2, 3, 0)' });
  function paint() {
    const st = CWL_STATUS[value];
    button.className = `st-select ${stClass(value)}${st ? ' set' : ''}`;
    button.setAttribute('aria-label', `Ruolo in CWL di ${who}: ${st ? st.one : 'non assegnato'}`);
    button.replaceChildren(h('span', { class: 'st-dot' }), h('span', { class: 'st-label' }, st ? st.one : 'Non assegnato'), icon('chevron'));
  }
  function choose(k) {
    const v = k || null;
    if (v !== value) { value = v; paint(); onChange(v, button); }
  }
  const shortcut = (key) => (key === '0' ? '' : CWL_ORDER.find((k) => CWL_STATUS[k].key === key));

  function open() {
    if (openMenu && openMenu.button === button) { closeStatusMenu(); return; }
    closeStatusMenu(false);
    const opts = [...CWL_ORDER, ''];
    const items = opts.map((k) => {
      const st = CWL_STATUS[k];
      const on = (value || '') === k;
      return h('li', {
        role: 'option', tabindex: '-1', 'aria-selected': String(on), 'data-k': k,
        class: `st-opt ${stClass(k)}`,
        onclick: () => { choose(k); closeStatusMenu(); },
      },
      h('span', { class: 'st-dot' }),
      h('span', { class: 'st-text' }, h('b', {}, st ? st.one : 'Nessuno'), h('small', {}, st ? st.note : 'Fuori dalla Lega')),
      on ? icon('tick') : h('kbd', {}, st ? st.key : '0'));
    });
    const focusAt = (i) => items[(i + items.length) % items.length].focus();
    const el = h('ul', {
      class: 'st-menu', role: 'listbox', 'aria-label': `Ruolo in CWL di ${who}`,
      onkeydown: (e) => {
        const i = items.indexOf(document.activeElement);
        if (e.key === 'ArrowDown') focusAt(i + 1);
        else if (e.key === 'ArrowUp') focusAt(i - 1);
        else if (e.key === 'Home') focusAt(0);
        else if (e.key === 'End') focusAt(items.length - 1);
        else if (e.key === 'Enter' || e.key === ' ') { if (i >= 0) { choose(opts[i]); closeStatusMenu(); } }
        else if (e.key === 'Escape') closeStatusMenu();
        else if (e.key === 'Tab') { closeStatusMenu(); return; }
        else if (shortcut(e.key) !== undefined) { choose(shortcut(e.key)); closeStatusMenu(); }
        else return;
        e.preventDefault();
        e.stopPropagation();
      },
    }, items);
    document.body.append(el);
    const r = button.getBoundingClientRect();
    const mh = el.offsetHeight, mw = Math.max(el.offsetWidth, r.width);
    el.style.minWidth = `${Math.max(230, r.width)}px`;
    el.style.left = `${Math.min(r.left, window.innerWidth - mw - 8)}px`;
    el.style.top = `${r.bottom + 6 + mh > window.innerHeight && r.top - 6 - mh > 0 ? r.top - 6 - mh : r.bottom + 6}px`;
    button.setAttribute('aria-expanded', 'true');
    openMenu = { el, button };
    focusAt(Math.max(0, opts.indexOf(value || '')));
  }

  button.addEventListener('click', (e) => { e.stopPropagation(); open(); });
  button.addEventListener('keydown', (e) => {
    const k = shortcut(e.key);
    if (k !== undefined) choose(k);
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') open();
    else if (e.key !== 'Enter' && e.key !== ' ') return;
    if (k !== undefined || e.key.startsWith('Arrow')) e.preventDefault();
    e.stopPropagation();   // la riga della tabella non deve aprire la scheda del giocatore
  });
  paint();
  return button;
}

/** Etichetta colorata di sola lettura. */
const statusPill = (k) => h('span', { class: `st-pill ${stClass(k)}` }, h('span', { class: 'st-dot' }), CWL_STATUS[k] ? CWL_STATUS[k].one : 'Non assegnato');

/** Schede CWL: Ufficiale · Crea un roster (con le sotto-schede Selezione e Roster). active: 'official' | 'sel' | 'roster' | null. */
function cwlTabs(active) {
  const tab = (href, label, on) => h('a', { class: `tab${on ? ' on' : ''}`, href, 'aria-current': on ? 'page' : null }, label);
  const creating = active === 'sel' || active === 'roster';
  return h('div', { class: 'cwl-nav' },
    h('nav', { class: 'tabs', 'aria-label': 'CWL' },
      tab('#/cwl', 'Ufficiale', active === 'official'),
      tab('#/cwl/selezione', 'Crea un roster', creating)),
    creating ? h('nav', { class: 'tabs sub', 'aria-label': 'Crea un roster' },
      tab('#/cwl/selezione', 'Selezione', active === 'sel'),
      tab('#/cwl/roster', 'Roster', active === 'roster')) : null);
}

async function viewCwl(arg) {
  const [sub, shared] = (arg || '').split(/\/(.*)/s);
  if (sub === 'selezione') return cwlSelect(await api('stats'));
  if (sub === 'roster') return cwlRoster(await api('stats'), shared ? decodeRoster(shared) : null);
  const [d, official] = await Promise.all([api('stats'), api('roster').catch(() => null)]);
  return cwlRoster(d, null, official || { roster: {}, published_at: null, error: true });
}

const ROW_ST = ['st-row', 'st-t', 'st-s', 'st-c'];
const rowStatus = (tr, k) => { tr.classList.remove(...ROW_ST); if (k) tr.classList.add('st-row', `st-${k}`); };

function cwlSelect(d) {
  const roster = loadRoster();
  const tags = new Set(d.members.map((m) => m.tag));
  let query = '', filter = 'all';
  const holder = h('div');
  const filters = h('div', { class: 'st-filters', role: 'group', 'aria-label': 'Filtra per ruolo' });

  function paintFilters() {
    const n = { t: 0, s: 0, c: 0 };
    for (const [t, k] of Object.entries(roster)) if (tags.has(t)) n[k]++;
    const free = d.members.length - n.t - n.s - n.c;
    const f = (key, label, count, cls) => h('button', {
      type: 'button', class: `chip st-chip ${cls}`, 'aria-pressed': String(filter === key),
      onclick: () => { filter = key; paintFilters(); paint(); },
    }, cls ? h('span', { class: 'st-dot' }) : null, label, h('span', { class: 'st-count' }, String(count)));
    filters.replaceChildren(
      f('all', 'Tutti', d.members.length, ''),
      ...CWL_ORDER.map((k) => f(k, CWL_STATUS[k].label, n[k], stClass(k))),
      f('none', 'Non assegnati', free, 'st-none'));
  }

  const columns = [
    { label: 'Giocatore', sort: (m) => (m.name || '').toLowerCase(), cell: (m) => player(m) },
    { label: 'Ruolo in CWL', title: 'Titolare, sostituto o convocato (tasti rapidi 1, 2, 3; 0 per togliere)',
      sort: (m) => (roster[m.tag] ? CWL_ORDER.indexOf(roster[m.tag]) : 3),
      cell: (m) => statusSelect(roster[m.tag] || null, (k, btn) => {
        if (k) roster[m.tag] = k; else delete roster[m.tag];
        saveRoster(roster);
        paintFilters();
        rowStatus(btn.closest('tr'), k);
      }, m.name || m.tag) },
    { label: 'TH', num: true, sort: (m) => m.town_hall, cell: (m) => thPill(m.town_hall) },
    { label: 'Indice CWL', num: true, title: 'Da 1 a 10: passa sopra il valore per il dettaglio', sort: (m) => m.cwl.total, cell: (m) => cwlPill(m) },
    { label: 'Attacchi', num: true, sep: true, title: 'Attacchi fatti / a disposizione nel periodo (guerre normali e CWL)',
      sort: (m) => (m.available ? m.attacks / m.available : null), cell: attacksCell },
  ];
  function paint() {
    const q = query.trim().toLowerCase();
    const rows = d.members.filter((m) => (!q || (m.name || '').toLowerCase().includes(q) || m.tag.toLowerCase().includes(q))
      && (filter === 'all' || (filter === 'none' ? !roster[m.tag] : roster[m.tag] === filter)));
    holder.replaceChildren(dataTable({ columns, rows, sortIndex: 3, desc: true, href: (m) => memberHref(m.tag),
      rowClass: (m) => (roster[m.tag] ? `st-row st-${roster[m.tag]}` : ''),
      emptyText: filter === 'all' ? 'Nessun membro corrisponde alla ricerca.' : 'Nessun giocatore con questo ruolo.' }));
  }
  paintFilters();
  paint();
  return {
    title: 'CWL',
    sub: `Assegna titolari, sostituti e convocati · indice e attacchi degli ultimi ${d.days} giorni`,
    body: [
      cwlTabs('sel'),
      card({ foot: 'I ruoli restano salvati solo in questo browser. Per condividerli usa "Copia link" nella scheda Roster. Con il pulsante del ruolo selezionato puoi usare i tasti 1 (titolare), 2 (sostituto), 3 (convocato) e 0 (togli).' },
        toolbar((v) => { query = v; paint(); }, filters,
          h('button', { type: 'button', class: 'chip', onclick: () => {
            for (const t of Object.keys(roster)) delete roster[t];
            saveRoster(roster); paintFilters(); paint();
          } }, 'Azzera')),
        holder),
    ],
  };
}

/** official: { roster, published_at } dal file del repository (scheda Ufficiale), in sola lettura. */
function cwlRoster(d, sharedRoster, official = null) {
  const isOfficial = official !== null;
  const shared = sharedRoster !== null || isOfficial;
  const roster = isOfficial ? official.roster : sharedRoster !== null ? sharedRoster : loadRoster();
  const byTag = new Map(d.members.map((m) => [m.tag, m]));
  const all = Object.keys(roster).map((t) => byTag.get(t) || { tag: t, name: null, gone: true, cwl: null });
  const cwlAvg = (rows) => {
    const r = rows.filter((m) => !m.gone);
    return r.length ? r.reduce((a, m) => a + m.cwl.total, 0) / r.length : null;
  };
  const thText = (rows) => {
    const ths = {};
    for (const m of rows) if (!m.gone && m.town_hall) ths[m.town_hall] = (ths[m.town_hall] || 0) + 1;
    return Object.keys(ths).sort((a, b) => b - a).map((t) => `TH${t} ×${ths[t]}`).join(' · ') || DASH;
  };
  const group = (k) => all.filter((m) => roster[m.tag] === k)
    .sort((a, b) => (b.town_hall || 0) - (a.town_hall || 0) || (b.cwl ? b.cwl.total : 0) - (a.cwl ? a.cwl.total : 0));

  const columns = [
    { label: 'Giocatore', sort: (m) => (m.name || m.tag).toLowerCase(),
      cell: (m) => (m.gone ? h('div', {}, h('b', {}, m.tag), h('div', { class: 'tag' }, 'non più nel clan')) : player(m)) },
    { label: 'TH', num: true, sort: (m) => m.town_hall ?? null, cell: (m) => (m.gone ? DASH : thPill(m.town_hall)) },
    { label: 'Indice CWL', num: true, sort: (m) => (m.cwl ? m.cwl.total : null), cell: (m) => (m.gone ? DASH : cwlPill(m)) },
    { label: 'Attacchi', num: true, sep: true, sort: (m) => (m.available ? m.attacks / m.available : null), cell: (m) => (m.gone ? DASH : attacksCell(m)) },
    shared
      ? { label: 'Ruolo', cell: (m) => statusPill(roster[m.tag]) }
      : { label: 'Ruolo', cell: (m) => statusSelect(roster[m.tag], (k) => {
        const r = loadRoster();
        if (k) r[m.tag] = k; else delete r[m.tag];
        saveRoster(r);
        render();
      }, m.name || m.tag) },
  ];

  const sections = CWL_ORDER.map((k) => {
    const rows = group(k);
    const avg = cwlAvg(rows);
    return card({
      cls: `st-card ${stClass(k)}`,
      title: [h('span', { class: 'st-dot' }), CWL_STATUS[k].label, h('span', { class: 'st-count' }, String(rows.length))],
      sub: rows.length ? `${thText(rows)}${avg === null ? '' : ` · indice medio ${idx1.format(avg)}`}` : null,
    }, rows.length
      ? dataTable({ columns, rows, sortIndex: -1, href: (m) => (m.gone ? null : memberHref(m.tag)) })
      : h('p', { class: 'empty' }, `Nessun ${CWL_STATUS[k].one.toLowerCase()}.`));
  });

  const actions = shared
    ? h('button', { type: 'button', class: 'btn', disabled: !all.length, onclick: () => { saveRoster(roster); location.hash = '#/cwl/roster'; flash('Roster salvato in questo browser', 'ok'); } }, 'Salva come mio roster')
    : h('button', { type: 'button', class: 'btn', disabled: !all.length, onclick: async () => {
      try { await navigator.clipboard.writeText(rosterLink(roster)); flash('Link del roster copiato', 'ok'); }
      catch (e) { flash(`Copia questo link: ${rosterLink(roster)}`, 'warn'); }
    } }, 'Copia link');

  const n = (k) => group(k).length;
  const gone = all.filter((m) => m.gone).length;
  if (isOfficial && !all.length) {
    return {
      title: 'Roster ufficiale',
      sub: official.error ? 'Roster ufficiale non disponibile al momento' : 'Il roster scelto dai capi per la CWL',
      body: [
        h('div', { class: 'tabs-row' }, cwlTabs('official')),
        card({}, h('p', { class: 'empty' }, official.error ? 'Non è stato possibile caricare il roster ufficiale. Riprova più tardi.' : 'Nessun roster ufficiale pubblicato. ',
          official.error ? null : h('a', { href: '#/cwl/roster' }, 'Prepara il tuo roster'), official.error ? null : '.')),
      ],
    };
  }
  return {
    title: isOfficial ? 'Roster ufficiale' : shared ? 'Roster condiviso' : 'Roster CWL',
    sub: isOfficial ? `Pubblicato il ${fmtDateTime(official.published_at)} · indice e attacchi degli ultimi ${d.days} giorni`
      : shared ? 'Roster ricevuto con un link: non modifica il tuo' : `Indice e attacchi degli ultimi ${d.days} giorni`,
    body: [
      h('div', { class: 'tabs-row' }, cwlTabs(isOfficial ? 'official' : shared ? null : 'roster'), actions),
      tiles([
        { icon: 'shield', tone: 'green', l: 'Titolari', v: fmt(n('t')), note: cwlAvg(group('t')) === null ? null : `indice medio ${idx1.format(cwlAvg(group('t')))}` },
        { icon: 'repeat', tone: 'amber', l: 'Sostituti', v: fmt(n('s')) },
        { icon: 'users', tone: 'blue', l: 'Convocati', v: fmt(n('c')) },
        { icon: 'award', tone: 'violet', l: 'Totale', v: fmt(all.length),
          note: [all.length && cwlAvg(all) !== null ? `indice medio ${idx1.format(cwlAvg(all))}` : null, gone ? `${gone} non più nel clan` : null].filter(Boolean).join(' · ') || null },
      ]),
      all.length ? sections
        : card({}, h('p', { class: 'empty' }, 'Nessun giocatore assegnato. ', h('a', { href: '#/cwl/selezione' }, 'Vai alla selezione'), '.')),
      shared ? null : h('p', { class: 'small' }, 'Per renderlo ufficiale, copia il link con "Copia link" e mandalo a chi gestisce il sito.'),
    ],
  };
}

/* =====================================================================
   Home: pagina di benvenuto per chi arriva (dati aggregati del clan, nessun nome)
   ===================================================================== */

async function viewHome() {
  const c = (await api('overview')).clan;
  const stat = (value, label, count = false) => (value === null || value === undefined || value === '' ? null
    : h('div', { class: 'home-stat' },
      h('b', count ? { 'data-count': String(value) } : { class: 'text' }, count ? fmt(value) : value),
      h('span', {}, label)));
  const war = [stat(c.war_wins, 'guerre vinte', true), stat(c.war_win_streak, 'vittorie di fila', true), stat(c.war_league, 'lega CWL')].filter(Boolean);
  const capital = [stat(c.capital_league, 'lega della capitale')].filter(Boolean);
  const block = (iconName, text, stats) => h('section', { class: 'home-block reveal' },
    h('div', { class: 'home-icon' }, icon(iconName)),
    h('div', { class: 'home-copy' }, h('p', { class: 'home-text' }, text),
      stats.length ? h('div', { class: 'home-stats' }, ...stats) : null));
  return {
    title: 'Home',
    body: [
      h('section', { class: 'home-hero' },
        c.badge_url ? h('img', { class: 'home-badge', src: c.badge_url, alt: '' }) : null,
        h('div', { class: 'home-eyebrow' }, 'Clan · Clash of Clans'),
        h('h1', { class: 'home-title' }, c.name),
        h('p', { class: 'home-lead' }, 'Un clan attivo, sempre in guerra.'),
        h('a', { class: 'btn primary home-cta', href: '#/panoramica' }, 'Entra nel tracker', icon('arrow'))),
      h('div', { class: 'home-grid' },
        block('shield', 'Facciamo ogni mese CWL e guerre tutti i giorni.', war),
        block('trophy', 'Completiamo sempre i Giochi del Clan e gli assalti della capitale.', capital)),
    ],
  };
}

/* =====================================================================
   Informativa privacy
   ===================================================================== */

async function viewPrivacy() {
  const site = await api('site').catch(() => ({}));
  const keep = site.keep_days || 90;
  const contact = site.contact
    ? (site.contact.includes('@') ? h('a', { href: `mailto:${site.contact}` }, site.contact) : site.contact)
    : 'un capo o co-capo del clan';
  const sec = (title, ...ps) => [h('h2', {}, title), ...ps.map((p) => h('p', {}, p))];
  return {
    title: 'Privacy',
    sub: 'Informativa sul trattamento dei dati (art. 13-14 GDPR)',
    body: card({}, h('div', { class: 'card-body prose' },
      sec('Chi gestisce i dati', ['Il sito è gestito dagli amministratori del clan per organizzare le attività del clan. Per qualsiasi richiesta: ', contact, '.']),
      sec('Quali dati',
        'Solo dati di gioco pubblici forniti dall\'API ufficiale di Clash of Clans: nome e tag del giocatore, ruolo nel clan, livello del municipio e dell\'esperienza, trofei, truppe donate e ricevute, attacchi in guerra, in Lega guerre tra clan e nei raid della capitale, data di entrata e di uscita dal clan.',
        'Non raccogliamo nomi reali, email, indirizzi IP o altri dati personali dei visitatori.'),
      sec('Perché e su quale base',
        'Per seguire la partecipazione dei membri e scegliere chi schierare nelle guerre. La base giuridica è il legittimo interesse del clan a organizzarsi (art. 6, par. 1, lett. f GDPR).'),
      sec('Per quanto tempo',
        `I dati vengono cancellati automaticamente dopo ${keep} giorni. Chi lascia il clan viene cancellato del tutto ${keep} giorni dopo l'ultima volta in cui è stato visto.`),
      sec('Cookie e memoria del browser',
        `Il roster CWL ufficiale contiene solo tag di giocatori, è pubblicato dai gestori del sito e non viene mostrato oltre i ${keep} giorni. Il sito non usa cookie, statistiche di visita, pubblicità o servizi di terze parti. Nella memoria locale del tuo browser restano solo il periodo scelto (7, 30 o 90 giorni), il tema scelto e il roster CWL che hai preparato: non vengono mai inviati a nessuno e puoi cancellarli dalle impostazioni del browser.`),
      sec('Hosting',
        'Il sito è ospitato da GitHub Pages (GitHub, Inc.), che per motivi di sicurezza può registrare l\'indirizzo IP di chi visita. Vedi l\'informativa privacy di GitHub.'),
      sec('I tuoi diritti',
        ['Puoi chiedere l\'accesso ai tuoi dati, la rettifica, la cancellazione o opporti al trattamento: scrivi a ', contact, '. Se lo chiedi, il tuo tag viene escluso e i tuoi dati vengono cancellati al successivo aggiornamento. Puoi anche presentare reclamo al Garante per la protezione dei dati personali (garanteprivacy.it).']),
      site.generated_at ? h('p', { class: 'muted small' }, `Dati aggiornati il ${fmtDateTime(site.generated_at)}.`) : null,
    )),
  };
}

/* =====================================================================
   Avvio
   ===================================================================== */

document.querySelectorAll('[data-icon]').forEach((el) => el.prepend(icon(el.dataset.icon)));
/* Tema: automatico (sistema), chiaro o scuro; scelta salvata nella memoria locale del browser. */
const THEMES = { auto: ['monitor', 'Tema automatico'], light: ['sun', 'Tema chiaro'], dark: ['moon', 'Tema scuro'] };
const NEXT_THEME = { auto: 'light', light: 'dark', dark: 'auto' };
function currentTheme() {
  try { const t = localStorage.getItem('theme'); return THEMES[t] ? t : 'auto'; } catch (e) { return 'auto'; }
}
function applyTheme(t) {
  if (t === 'auto') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
  const btn = document.getElementById('theme');
  const [ic, label] = THEMES[t];
  btn.replaceChildren(icon(ic));
  btn.title = `${label} · clic per cambiare`;
  btn.setAttribute('aria-label', `${label}. Cambia tema`);
}
document.getElementById('theme').addEventListener('click', () => {
  const t = NEXT_THEME[currentTheme()];
  try { if (t === 'auto') localStorage.removeItem('theme'); else localStorage.setItem('theme', t); } catch (e) { /* memoria non disponibile */ }
  applyTheme(t);
  drawCharts();
});
applyTheme(currentTheme());

document.querySelectorAll('[data-days]').forEach((b) => b.addEventListener('click', () => {
  state.days = Number(b.dataset.days);
  localStorage.setItem('days', state.days);
  render();
}));
/* Dati sempre freschi: alla apertura della pagina e con "Aggiorna" il server chiama l'API
   di Clash of Clans, salva i dati (servono per lo storico e l'attività) e la pagina si ridisegna. */
const refreshBtn = document.getElementById('refresh');
let refreshing = null;
function refreshFromApi({ quiet = false } = {}) {
  if (refreshing) return refreshing;
  refreshBtn.classList.add('busy');
  refreshBtn.disabled = true;
  const label = refreshBtn.querySelector('span');
  if (label) label.textContent = 'Aggiorno…';
  refreshing = (async () => {
    try {
      const res = await fetch('/api/refresh', { method: 'POST', headers: { 'X-Coc-Tracker': '1' } });
      const body = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
      if (!res.ok) throw new Error(body.error || `HTTP ${res.status}`);
      const warn = body.warnings && body.warnings.length;
      if (warn) flash(`Aggiornato, con avvisi: ${body.warnings.join(' · ')}`, 'warn');
      else if (!quiet) flash('Dati aggiornati da Clash of Clans', 'ok');
    } catch (e) {
      flash(`Impossibile scaricare i dati da Clash of Clans: ${e.message}. Mostro gli ultimi salvati.`, 'bad');
    } finally {
      refreshBtn.classList.remove('busy');
      refreshBtn.disabled = false;
      if (label) label.textContent = 'Aggiorna';
      refreshing = null;
      await loadHeader();
      render();
    }
  })();
  return refreshing;
}
refreshBtn.addEventListener('click', () => refreshFromApi());
if (STATIC) refreshBtn.hidden = true;

/** Avviso temporaneo in basso a destra. */
function flash(text, kind = 'ok') {
  let el = document.getElementById('flash');
  if (!el) { el = h('div', { id: 'flash', role: 'status' }); document.body.append(el); }
  el.className = `flash ${kind}`;
  el.textContent = text;
  el.hidden = false;
  clearTimeout(flash.t);
  flash.t = setTimeout(() => { el.hidden = true; }, kind === 'bad' ? 8000 : 3500);
}
window.addEventListener('hashchange', () => { hideTip(); render(); window.scrollTo(0, 0); });
let resizeTimer;
window.addEventListener('resize', () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(drawCharts, 150); });
// apertura della pagina: chiamata all'API (solo con il server locale), poi si mostra tutto
if (STATIC) { loadHeader(); render(); } else refreshFromApi({ quiet: true });
