// Munaqasa AI — the web interface. Arabic (RTL) and English (LTR); every word the server sends comes as "ar␞en" and is
// shown in the chosen language. All data comes from the server API; nothing is invented here.
const $ = (s) => document.querySelector(s);
const SEP = '␞';
let LANG = localStorage.getItem('lang') === 'en' ? 'en' : 'ar';
const pk = (s) => { s = String(s ?? ''); if (!s.includes(SEP)) return s; const [a, e] = s.split(SEP); return LANG === 'en' ? e : a; };
const esc = (s) => pk(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const T = (ar, en) => (LANG === 'en' ? en : ar);              // interface text (trusted, written here)
let S = null;          // /api/status
let ME = null;         // /api/me
let timer = null;
let wiz = { step: 0, data: { entity_type: 'standalone', sectors: [], regions: [], excluded_regions: [], never_send: [], capabilities: [], plan: 'trial' } };

function applyLang() { document.documentElement.lang = LANG; document.documentElement.dir = LANG === 'ar' ? 'rtl' : 'ltr'; document.title = T('مناقصة AI — منصة ذكاء المناقصات', 'Munaqasa AI — tender intelligence'); }
applyLang();

// ------------------------------------------------------------------ icons (inline SVG, no external files)
const P = {
  home: '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/>', search: '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/>',
  building: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M9 7h2M13 7h2M9 11h2M13 11h2M9 15h2M13 15h2"/>',
  cpu: '<rect x="5" y="5" width="14" height="14" rx="2"/><path d="M9 9h6v6H9zM9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3"/>',
  users: '<circle cx="9" cy="8" r="4"/><path d="M2 21c0-4 3-6 7-6s7 2 7 6"/><path d="M16 4a4 4 0 010 8M22 21c0-3-2-5-4-5.5"/>',
  bell: '<path d="M6 8a6 6 0 1112 0c0 7 3 8 3 8H3s3-1 3-8"/><path d="M10 21a2 2 0 004 0"/>', layers: '<path d="M12 2l10 5-10 5L2 7z"/><path d="M2 12l10 5 10-5M2 17l10 5 10-5"/>',
  pen: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 013 3L7 19l-4 1 1-4z"/>', shield: '<path d="M12 2l8 4v6c0 5-3.5 9-8 10-4.5-1-8-5-8-10V6z"/><path d="M9 12l2 2 4-4"/>',
  globe: '<circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15 15 0 010 20M12 2a15 15 0 000 20"/>', file: '<path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><path d="M14 2v6h6"/>',
  upload: '<path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4"/><path d="M17 8l-5-5-5 5M12 3v12"/>', download: '<path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4"/><path d="M7 10l5 5 5-5M12 15V3"/>',
  check: '<path d="M20 6L9 17l-5-5"/>', x: '<path d="M18 6L6 18M6 6l12 12"/>', clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
  star: '<path d="M12 2l2.4 7.4H22l-6.2 4.5 2.4 7.4L12 16.8 5.8 21.3l2.4-7.4L2 9.4h7.6z"/>', crown: '<path d="M2 18h20M3 7l5 5 4-7 4 7 5-5-2 11H5z"/>',
  logout: '<path d="M9 21H5a2 2 0 01-2-2V5a2 2 0 012-2h4M16 17l5-5-5-5M21 12H9"/>', arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>', activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  ext: '<path d="M18 13v6a2 2 0 01-2 2H5a2 2 0 01-2-2V8a2 2 0 012-2h6M15 3h6v6M10 14L21 3"/>', key: '<circle cx="7.5" cy="15.5" r="5.5"/><path d="M21 2l-9.6 9.6M15.5 7.5l3 3L22 7l-3-3"/>',
  refresh: '<path d="M23 4v6h-6M1 20v-6h6"/><path d="M3.5 9a9 9 0 0114.9-3.4L23 10M1 14l4.6 4.4A9 9 0 0020.5 15"/>', play: '<path d="M6 4l14 8-14 8z"/>',
  task: '<path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 01-2 2H5a2 2 0 01-2-2V5a2 2 0 012-2h11"/>', card: '<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20"/>',
  logo: '<path d="M6 3h9l4 4v14H6z"/><path d="M9 13l2.5 2.5L16 11"/>', alert: '<path d="M10.3 3.9L1.8 18a2 2 0 001.7 3h17a2 2 0 001.7-3L13.7 3.9a2 2 0 00-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>', eye: '<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8S1 12 1 12z"/><circle cx="12" cy="12" r="3"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 018 0v4"/>', target: '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
  zap: '<path d="M13 2L3 14h9l-1 8 10-12h-9z"/>', api: '<path d="M16 18l6-6-6-6M8 6l-6 6 6 6"/>',
};
const ic = (n, cls = '') => `<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true">${P[n] || P.info}</svg>`;
const AG_ICON = { search: 'search', analysis: 'layers', writer: 'pen', review: 'shield' };

// ------------------------------------------------------------------ helpers
async function api(path, opts = {}) {
  const init = { credentials: 'same-origin', ...opts, headers: { ...(opts.headers || {}) } };
  if (opts.json !== undefined) { init.method = init.method || 'POST'; init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.json); }
  let r;
  try { r = await fetch(path, init); } catch {
    throw new Error(T('تعذر الوصول للسيرفر — تأكد أن نافذة التيرمينال التي شغّلت منها start.sh ما زالت مفتوحة، ثم حاول مرة أخرى (بياناتك في النموذج محفوظة).',
      'Cannot reach the server — make sure the terminal running start.sh is still open, then try again (your form data is kept).'));
  }
  if (r.status === 401 && !path.startsWith('/api/login') && !path.startsWith('/api/admin')) {
    ME = null; if (!['register', 'login', '', 'admin'].includes(location.hash.replace(/^#\/?/, '').split('/')[0])) location.hash = '#/login';
  }
  const ct = r.headers.get('content-type') || '';
  const body = ct.includes('json') ? await r.json() : null;
  if (!r.ok) {
    const err = new Error(body?.detail ? (Array.isArray(body.detail) ? body.detail.map((d) => d.msg).join(' · ') : pk(body.detail)) : `${T('خطأ', 'Error')} ${r.status}`);
    err.status = r.status; err.upgrade = !!body?.upgrade; throw err;
  }
  return body;
}
function toast(msg, err = false) { const d = document.createElement('div'); d.textContent = pk(msg); if (err) d.className = 'err'; $('#toast').appendChild(d); setTimeout(() => d.remove(), err ? 7000 : 3800); }
const can = (p) => ME?.perms?.includes(p);
const btn = (label, act, { perm, cls = '', data = '', disabled = false, icon = '' } = {}) => `<button class="${cls}" data-act="${act}" ${data} ${(perm && !can(perm)) || disabled ? 'disabled' : ''} ${perm && !can(perm) ? `title="${T('دورك لا يملك هذه الصلاحية', 'Your role cannot do this')}"` : ''}>${icon ? ic(icon) : ''}${label}</button>`;
const STATUS_CLS = { met: 'met', partial: 'partial', notmet: 'notmet', unproven: 'unproven', action: 'action' };
const STATUS_IC = { met: 'check', partial: 'clock', notmet: 'x', unproven: 'info', action: 'task' };
const chip = (s) => (S.statuses[s] ? `<span class="chip ${STATUS_CLS[s]}">${ic(STATUS_IC[s])}${esc(S.statuses[s])}</span>` : `<span class="chip">${esc(s)}</span>`);
const STATE = { queued: ['في الطابور', 'Queued', ''], running: ['قيد التنفيذ', 'Running', 'blue'], delayed: ['إعادة محاولة', 'Retrying', 'amber'], done: ['مكتمل', 'Done', 'green'],
  failed: ['لم يكتمل', 'Did not finish', 'red'], stopped: ['متوقف', 'Stopped', 'amber'], stopped_budget: ['توقف عند الحد', 'Budget reached', 'amber'], waiting_booklet: ['بانتظار الكراسة', 'Waiting for booklet', 'amber'],
  interrupted: ['سيُستأنف', 'Will resume', 'amber'] };
const stChip = (s) => `<span class="chip ${STATE[s]?.[2] || ''}">${running(s) ? '<span class="spin" style="width:11px;height:11px"></span>' : ''}${STATE[s] ? T(STATE[s][0], STATE[s][1]) : esc(s)}</span>`;
const DST = { writing: ['قيد الكتابة', 'Writing', ''], awaiting_approval: ['بانتظار الاعتماد', 'Awaiting approval', 'blue'], approved: ['معتمدة', 'Approved', 'green'],
  blocked: ['غير جاهزة — مانع استبعادي', 'Not ready — knock-out blocker', 'red'], needs_rereview: ['تحتاج إعادة توليد', 'Needs regenerating', 'amber'] };
const dChip = (s) => `<span class="chip ${DST[s]?.[2] || ''}">${DST[s] ? T(DST[s][0], DST[s][1]) : esc(s)}</span>`;
const running = (s) => ['queued', 'running', 'delayed', 'interrupted', 'extracting'].includes(s);
const num = (n) => (n || n === 0 ? Number(n).toLocaleString('en-US') : '—');
const daysLeft = (d) => (d ? Math.round((new Date(d) - new Date(new Date().toISOString().slice(0, 10))) / 86400000) : null);
const leftTxt = (d) => { const l = daysLeft(d); return l === null ? '' : l >= 0 ? T(`بعد ${l} يومًا`, `in ${l} days`) : T('انتهى', 'closed'); };
const regionName = (r) => esc(S.regions[r] || r);
const srcName = (s) => { s = s || ''; if (s === 'sczone') return T('المنطقة الاقتصادية لقناة السويس', 'SCZone'); if (s === 'worldbank') return T('البنك الدولي', 'World Bank');
  if (s.startsWith('page:')) return s.slice(5); if (s.startsWith('web:')) return `${T('ويب', 'web')} · ${s.slice(4)}`; return s; };
const ring = (v) => `<div class="ring ${v >= 70 ? 'hi' : v >= 45 ? 'mid' : 'lo'}" style="--p:${v}"><b>${v}</b></div>`;
const head = (title, sub = '', right = '') => `<div class="page-head"><div><h1>${title}</h1>${sub ? `<p>${sub}</p>` : ''}</div><div class="row">${right}</div></div>`;
const lim = (x) => (x.limit === null || x.limit === undefined ? '∞' : x.limit);
const meterRow = (label, x) => { const pct = x.limit ? Math.min(100, Math.round((x.used / x.limit) * 100)) : 4;
  return `<div class="m"><div class="row"><span>${label}</span><b class="ltr">${x.used} / ${lim(x)}</b></div><div class="bar ${x.limit && x.used >= x.limit ? 'full' : ''}"><i style="width:${pct}%"></i></div></div>`; };
const meter = (u) => `<div class="meter">${meterRow(T('تحليلات الكراسات', 'Booklet analyses'), u.analyses)}${meterRow(T('مسودات العروض', 'Offer drafts'), u.drafts)}${meterRow(T('المستخدمون', 'Users'), u.users)}</div>`;
const price = (p) => (p.price_egp === null ? (p.price_from_egp ? `<div class="price"><small>${T('من', 'from')}</small> ${num(p.price_from_egp)} <small>${T('ج.م', 'EGP')} / ${esc(p.period)}</small></div>` : `<div class="price">${T('بالاتفاق', 'Custom')}</div>`) : p.price_egp === 0 ? `<div class="price">${T('مجانًا', 'Free')} <small>· ${esc(p.period)}</small></div>`
  : `<div class="price">${num(p.price_egp)} <small>${T('ج.م', 'EGP')} / ${esc(p.period)}</small></div>`);

// ------------------------------------------------------------------ router
const PUBLIC = { '': landing, login: landing, register: registerPage, admin: adminPage };
const NAV_OF = { tender: 'opportunities', analysis: 'opportunities', analyses: 'opportunities', drafts: 'opportunities', draft: 'opportunities', tasks: 'opportunities', doc: 'company', plan: 'account', team: 'account' };
async function render() {
  clearTimeout(timer);
  const [page = '', id = ''] = location.hash.replace(/^#\/?/, '').split('/').map(decodeURIComponent);
  try { if (!S) S = await api('/api/status'); } catch (e) { $('#app').innerHTML = `<div class="boot"><div class="alert red">${esc(e.message)}</div></div>`; return; }
  if (page === 'admin') { $('#app').innerHTML = await adminPage(); return; }
  if (!ME) { try { ME = await api('/api/me'); } catch { ME = null; } }
  if (!ME) {
    const view = PUBLIC[page] || landing;
    $('#app').innerHTML = await view(id);
    if (page === 'login') document.getElementById('login')?.scrollIntoView();
    return;
  }
  if (['register', 'onboarding'].includes(page) && wiz.step < 3) wiz.step = 3;   // a signed-in company only has the documents steps left
  const views = { '': home, home, register: registerPage, onboarding: registerPage, company, doc: docPage, opportunities, tender: tenderPage, analyses, analysis: analysisPage,
    drafts, draft: draftPage, tasks, agents, account, plan: account, team: account, activity };
  const view = views[page] || home;
  let body;
  try { body = await view(id, page); } catch (e) { body = `<div class="alert red">${ic('alert')}${esc(e.message)}</div>`; }
  try { ME = await api('/api/me'); } catch { /* keep */ }
  shell(NAV_OF[page] || page || 'home', body);
}
function shell(page, body) {
  const c = ME.company, ob = ME.onboarding, u = ME.usage;
  const N = (p, icon, label, extra = '') => `<a href="#/${p}" class="nav ${page === p ? 'on' : ''}">${ic(icon)}<span>${label}</span>${extra}</a>`;
  const ua = u.analyses;
  $('#app').innerHTML = `<div class="shell"><nav class="side">
    <a class="brand" href="#/home"><span class="mark">${ic('logo')}</span><span><b>Munaqasa <span>AI</span></b><small>${T('ذكاء المناقصات للشركات المصرية', 'Tender intelligence for Egypt')}</small></span></a>
    ${!ob.ready ? N('onboarding', 'upload', T('إكمال التسجيل', 'Finish onboarding'), '<span class="badge">!</span>') : ''}
    ${N('home', 'home', T('الرئيسية', 'Home'))}
    ${N('opportunities', 'target', T('مناقصاتي', 'Opportunities'), ME.open_tasks ? `<span class="badge">${ME.open_tasks}</span>` : '')}
    ${N('company', 'building', T('ملف الشركة', 'Company file'))}
    ${N('agents', 'cpu', T('الوكلاء', 'AI agents'), S.ai_enabled ? '' : `<span class="badge">${T('معطل', 'off')}</span>`)}
    ${N('account', 'users', T('الفريق والباقة', 'Team & plan'))}
    ${N('activity', 'activity', T('النشاط والتنبيهات', 'Activity'), ME.unread ? `<span class="badge">${ME.unread}</span>` : '')}
    <div class="plan-box"><div class="row between"><span>${T('باقتكم', 'Your plan')}</span><b>${esc(u.plan_name)}</b></div>
      <div class="small" style="color:#9fb0d6;margin-top:6px">${T('التحليلات', 'Analyses')} <span class="ltr">${ua.used} / ${lim(ua)}</span></div>
      <div class="bar goldbar"><i style="width:${ua.limit ? Math.min(100, (ua.used / ua.limit) * 100) : 4}%"></i></div>
      ${u.plan === 'trial' ? `<div class="tiny" style="margin-top:6px;color:#8d9cc0">${T('التجربة حتى', 'Trial until')} ${esc(u.plan_ends || '')}</div>` : ''}
      <div style="margin-top:8px"><a href="#/plan">${T('ترقية الباقة', 'Upgrade plan')} →</a></div></div>
  </nav><div class="main"><div class="topbar"><div><div class="co">${esc(c.legal_name)}</div><div class="who">${esc(ME.user.name)} · ${esc(S.roles[ME.user.role])}</div></div>
    <span class="grow"></span>
    <a class="pill" href="#/agents"><span class="dot ${S.ai_enabled ? 'on' : 'off'}"></span>${S.ai_enabled ? T('الوكلاء الأربعة يعملون', '4 agents online') : T('الوكلاء معطلون', 'Agents off')}</a>
    <button class="langbtn" data-act="lang">${LANG === 'ar' ? 'EN' : 'ع'}</button>
    <a class="iconbtn" href="#/activity" title="${T('التنبيهات', 'Notifications')}">${ic('bell')}${ME.unread ? `<span class="badge">${ME.unread}</span>` : ''}</a>
    <button class="iconbtn" data-act="logout" title="${T('خروج', 'Sign out')}">${ic('logout', 'flip')}</button></div>
    ${body}</div></div>`;
}
// Re-render while work runs, but never while the user has picked a file that is not uploaded yet: a re-render would clear it.
const pendingFile = () => [...document.querySelectorAll('input[type=file]')].some((i) => i.files.length);
const typing = () => document.activeElement && ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName) && document.activeElement.type !== 'file';
function poll(cond, ms = 2500) { if (cond) timer = setTimeout(() => (pendingFile() || typing() ? poll(true, ms) : render()), ms); }

// ------------------------------------------------------------------ public: landing
const langBtn = () => `<button class="langbtn" data-act="lang">${LANG === 'ar' ? 'English' : 'العربية'}</button>`;
const brand = () => `<a class="brand" href="#/" style="padding:0"><span class="mark">${ic('logo')}</span><span><b>Munaqasa <span>AI</span></b></span></a>`;
function plansHtml(mode) {
  const cur = ME?.usage?.plan;
  return `<div class="plans">${Object.entries(S.plans).map(([k, p]) => `<div class="plan ${p.popular ? 'popular' : ''} ${cur === k ? 'current' : ''}" data-badge="${T('الأكثر اختيارًا', 'Most popular')}">
    <h3>${esc(p.name)}</h3><div class="for">${esc(p.for)}</div>${price(p)}
    <ul>${p.features.map((f) => `<li>${ic('check')}<span>${esc(f)}</span></li>`).join('')}</ul>
    ${mode === 'public' ? `<a class="btn ${p.popular ? 'gold' : 'sec'}" href="#/register/${k}">${k === 'trial' ? T('ابدأ التجربة المجانية', 'Start free trial') : k === 'enterprise' ? T('تواصل معنا', 'Talk to us') : T('ابدأ بالتجربة ثم رقِّ', 'Start trial, then upgrade')}</a>`
    : cur === k ? `<button class="sec" disabled>${ic('check')}${T('باقتكم الحالية', 'Current plan')}</button>`
    : k === 'trial' ? '' : btn(k === 'enterprise' ? T('اطلب عرضًا', 'Request a quote') : T('اطلب الترقية', 'Request upgrade'), 'reqPlan', { perm: 'billing', cls: p.popular ? 'gold' : 'sec', data: `data-plan="${k}"` })}
  </div>`).join('')}</div>
  <p class="small" style="text-align:center;margin-top:16px">${ic('star')} ${esc(S.annual)} · ${T(`باقة إضافية: ${S.extra_pack.analyses} تحليلات بـ ${num(S.extra_pack.price_egp)} ج.م`, `Extra pack: ${S.extra_pack.analyses} analyses for EGP ${num(S.extra_pack.price_egp)}`)} · ${T('البحث والتنبيهات مجانية في كل الباقات', 'Search and alerts are free on every plan')}</p>`;
}
async function landing() {
  const nSources = S.sources.length;
  const how = [['building', T('سجّل شركتك', 'Register your company'), T('ارفع السجل التجاري والبطاقة الضريبية وسوابق أعمالك مرة واحدة. وكيل التحليل يقرأها ويقترح بياناتها، وأنت تؤكد.', 'Upload your commercial register, tax card and track record once. The analysis agent reads them and proposes the data; you confirm.')],
    ['search', T('مناقصات تصلك', 'Tenders come to you'), T(`نراقب ${nSources} مصدرًا رسميًا ونحدّثها كل ${S.refresh_hours} ساعات، ونرتب كل مناقصة جديدة حسب نشاطك المثبت وننبهك بالأنسب.`, `We watch ${nSources} official sources, refresh every ${S.refresh_hours} hours, rank each new tender against your proven activity and alert you to the best.`)],
    ['layers', T('الكراسة شرطًا شرطًا', 'The booklet, condition by condition'), T('يستخرج الوكيل كل شرط بنصه ورقم صفحته، والكود يطابقه بمستنداتك: محقق، جزئي، غير محقق، غير مثبت.', 'The agent extracts every condition with its text and page; code matches it to your documents: met, partial, not met, not proven.')],
    ['pen', T('عرض فني بلا ادعاءات', 'An offer without false claims'), T('وكيل الكتابة يكتب من المؤكد فقط، ووكيل المراجعة يفحص كل رقم ومرجع، والاعتماد لشخص مخوّل.', 'The writer uses confirmed facts only, the reviewer checks every number and reference, and a named approver signs off.')]];
  return `<div class="land">
  <header class="land-nav"><div class="in">${brand()}<nav class="links"><a href="#how">${T('كيف تعمل', 'How it works')}</a><a href="#agents">${T('الوكلاء', 'Agents')}</a><a href="#sources">${T('المصادر', 'Sources')}</a><a href="#pricing">${T('الأسعار', 'Pricing')}</a></nav>
    <span class="grow"></span>${langBtn()}<a class="btn sec sm" href="#login">${T('دخول', 'Sign in')}</a><a class="btn gold sm" href="#/register">${T('سجّل شركتك', 'Register')}</a></div></header>
  <section class="hero"><div class="in"><div>
    <div class="eyebrow">${ic('zap')}${T('أربعة وكلاء ذكاء اصطناعي · مصادر رسمية · قرار الشركة', 'Four AI agents · official sources · your decision')}</div>
    <h1>${T('من إعلان المناقصة إلى <em>عرض فني جاهز</em> — بأدلة شركتك', 'From tender notice to a <em>ready technical offer</em> — backed by your own documents')}</h1>
    <p class="lead">${T('منصة تبحث لشركتك في المناقصات العامة المصرية، وتقرأ كراسة الشروط شرطًا شرطًا، وتطابقها بمستنداتك المؤكدة، وتكتب مسودة العرض الفني — دون أن تدّعي ما لا تستطيع إثباته.', 'A platform that finds Egyptian public tenders for your company, reads the booklet condition by condition, matches it to your confirmed documents and drafts the technical offer — without claiming anything you cannot prove.')}</p>
    <div class="row"><a class="btn gold lg" href="#/register">${T('ابدأ تجربة 14 يومًا مجانًا', 'Start a free 14-day trial')} ${ic('arrow', 'flip')}</a><a class="btn sec lg" style="background:transparent;color:#fff;border-color:rgba(255,255,255,.25)" href="#how">${T('شاهد كيف تعمل', 'See how it works')}</a></div>
    <div class="stats"><div><b>${num(S.open_tenders)}</b><span>${T('مناقصة مفتوحة الآن', 'open tenders now')}</span></div><div><b>${nSources}</b><span>${T('مصدرًا رسميًا مراقبًا', 'official sources watched')}</span></div>
      <div><b>4</b><span>${T('وكلاء متخصصون', 'specialist agents')}</span></div><div><b>${S.refresh_hours}h</b><span>${T('تحديث تلقائي', 'auto refresh')}</span></div></div></div>
    <div class="hero-visual">${Object.entries(S.agents).map(([k, a], i) => `<div class="step ${i === 1 ? 'lit' : ''}"><span class="av">${ic(AG_ICON[k], 's24')}</span><div><b>${esc(a.name)}</b><span>${esc(a.role).slice(0, 96)}…</span></div><span class="n">0${i + 1}</span></div>`).join('')}</div>
  </div></section>
  <section class="band" id="how"><div class="in"><div class="sec-head"><div class="kicker">${T('كيف تعمل', 'How it works')}</div><h2>${T('أربع خطوات من التسجيل إلى العرض', 'Four steps from sign-up to offer')}</h2><p>${T('القواعد يحسمها الكود، والوكلاء يقرؤون ويكتبون فقط — فكل نتيجة لها مصدر تستطيع فتحه.', 'Code decides the rules; the agents only read and write — so every result has a source you can open.')}</p></div>
    <div class="how">${how.map(([i, h, p], k) => `<div class="card"><div class="num">0${k + 1}</div><div class="ic">${ic(i, 's24')}</div><h3>${h}</h3><p>${p}</p></div>`).join('')}</div></div></section>
  <section class="band dark" id="agents"><div class="in"><div class="sec-head"><div class="kicker">${T('الوكلاء', 'The agents')}</div><h2>${T('فريق ذكاء اصطناعي يعمل لشركتك', 'An AI team working for your company')}</h2><p>${T('كل وكيل له دور واحد وحدود مكتوبة، وكل ما يفعله ظاهر لكم خطوة بخطوة.', 'Each agent has one role and written limits, and everything it does is visible to you step by step.')}</p></div>
    <div class="ag-grid">${Object.entries(S.agents).map(([k, a]) => `<div class="ag-card"><span class="av">${ic(AG_ICON[k], 's24')}</span><div><h3>${esc(a.name)}</h3><p>${esc(a.role)}</p><div class="lim">${ic('shield')}<span>${esc(a.limits)}</span></div></div></div>`).join('')}</div></div></section>
  <section class="band alt" id="sources"><div class="in"><div class="sec-head"><div class="kicker">${T('المصادر', 'Sources')}</div><h2>${T('مناقصات حقيقية من مصادر رسمية', 'Real tenders from official sources')}</h2><p>${T('واجهات رسمية وصفحات مناقصات الجهات الحكومية، تُقرأ وفق robots.txt وشروط كل موقع. وكلما وجد البحث صفحة مناقصات رسمية جديدة أضيفت للمراقبة.', 'Official APIs and government tender pages, read within each site’s robots.txt and terms. Whenever search finds another official tender page, it joins the watch list.')}</p></div>
    <div class="src-grid">${S.sources.map((s) => `<div class="src-card"><span class="ic">${ic(s.kind === 'api' ? 'api' : s.kind === 'watch' ? 'eye' : 'globe')}</span><div><b>${esc(s.name)}</b><div class="tiny ltr">${esc((s.url || '').replace(/^https?:\/\//, '').slice(0, 48))}</div>
      <div class="small">${s.kind === 'api' ? T('واجهة رسمية', 'Official API') : s.kind === 'watch' ? T('صفحة مراقبة', 'Watched page') : T('صفحة رسمية', 'Official page')}${s.last_count ? ` · ${s.last_count} ${T('إعلان', 'notices')}` : ''}</div></div></div>`).join('')}</div></div></section>
  <section class="band" id="pricing"><div class="in"><div class="sec-head"><div class="kicker">${T('الأسعار', 'Pricing')}</div><h2>${T('تدفع مقابل التحليل والعرض — لا مقابل البحث', 'Pay for analyses and offers — never for search')}</h2><p>${T('ابدأ بتجربة مجانية 14 يومًا. بالجنيه المصري، ويمكن الإلغاء في أي وقت.', 'Start with a free 14-day trial. Priced in Egyptian pounds; cancel any time.')}</p></div>${plansHtml('public')}</div></section>
  <section class="band alt"><div class="in"><div class="trust">
    <div>${ic('shield', 's30')}<h3>${T('لا أرقام مخترعة', 'No invented numbers')}</h3><p>${T('كل رقم في المسودة له مستند أكدتموه، وكل شرط له نصه وصفحته في الكراسة. الناقص يظهر خانةَ «للتأكيد».', 'Every number in a draft traces to a document you confirmed, and every condition to its text and page. Gaps show as “to confirm”.')}</p></div>
    <div>${ic('lock', 's30')}<h3>${T('بيانات كل شركة لها وحدها', 'Each company’s data is its own')}</h3><p>${T('حساب منفصل لكل شركة بأدوار (مدير، موظف عطاءات، معتمد، مشاهد)، وسجل تدقيق لكل عملية.', 'A separate account per company with roles (admin, bid officer, approver, viewer) and an audit trail of every action.')}</p></div>
    <div>${ic('target', 's30')}<h3>${T('القرار لكم', 'The decision is yours')}</h3><p>${T('لا «احتمال فوز» ولا تقديم آلي: نوضح الملاءمة والامتثال والمخاطر، والشركة تقرر وتعتمد وتقدّم.', 'No “win probability” and no auto-submission: we show fit, compliance and risk; your company decides, approves and submits.')}</p></div></div></div></section>
  <section class="band dark" id="login"><div class="cta-band"><div><h2 style="font-size:34px">${T('جاهزون لأول مناقصة؟', 'Ready for your first tender?')}</h2><p style="color:#b8c5e3;font-size:17px">${T('سجّلوا الشركة في دقائق، وأول بحث يبدأ تلقائيًا بمجرد تأكيد مستنداتكم.', 'Register in minutes; the first search starts by itself as soon as your documents are confirmed.')}</p>
      <a class="btn gold lg" href="#/register">${ic('building')}${T('سجّل شركتك الآن', 'Register your company')}</a></div>
    <div class="login-card"><h3>${T('دخول الشركات', 'Company sign-in')}</h3><p class="small">${T('كل بريد مرتبط بشركة واحدة، ويفتح ملفها وبياناتها كاملة.', 'Each email belongs to one company and opens its full file and data.')}</p>
      <form data-form="login"><label>${T('البريد', 'Email')}</label><input name="email" type="email" required class="w100" autocomplete="username">
      <label>${T('كلمة المرور', 'Password')}</label><input name="password" type="password" required class="w100" autocomplete="current-password">
      <button class="w100" style="margin-top:16px;justify-content:center">${T('دخول', 'Sign in')}</button></form></div></div></section>
  <footer class="foot"><div class="in"><span>© Munaqasa AI · ${T('مسودات العروض ليست عروضًا مالية ولا ضمانًا للفوز. الشراء والتقديم لدى الجهة مسؤولية الشركة.', 'Drafts are not financial offers or a guarantee of winning. Buying the booklet and submitting are the company’s responsibility.')}</span>
    <a href="#/admin">${T('لوحة المنصة', 'Platform console')}</a></div></footer></div>`;
}

// ------------------------------------------------------------------ register / onboarding
const STEPS = () => [T('بيانات الشركة', 'Company'), T('النشاط والحدود', 'Activity & limits'), T('الحساب والسياسة', 'Account & policy'), T('المستندات المطلوبة', 'Required documents')];
async function registerPage(id) {
  if (!ME && id && S.plans[id]) wiz.data.plan = id;
  const d = wiz.data;
  const box = (name, val, label, list) => `<label><input type="checkbox" name="${name}" value="${esc(val)}" ${list.includes(val) ? 'checked' : ''}> ${esc(label)}</label>`;
  const steps = `<div class="steps">${STEPS().map((s, i) => `<span class="${i === wiz.step ? 'on' : i < wiz.step ? 'done' : ''}"><i>${i < wiz.step ? '✓' : i + 1}</i>${s}</span>`).join('')}</div>`;
  if (wiz.step >= 3 && ME) return head(T('إكمال تسجيل الشركة', 'Finish onboarding'), T('آخر خطوة: المستندات المطلوبة. بعد تأكيدها يبدأ البحث تلقائيًا.', 'Last step: the required documents. Once they are confirmed, search starts by itself.')) + steps + await docsStep();
  const body = [
    () => `<label>${T('الاسم القانوني للشركة (كما في السجل التجاري) *', 'Legal company name (as on the commercial register) *')}</label><input name="legal_name" value="${esc(d.legal_name || '')}" class="w100" required>
      <label>${T('رقم السجل التجاري', 'Commercial register number')}</label><input name="cr_number" value="${esc(d.cr_number || '')}">
      <label>${T('الكيان', 'Entity')}</label><div class="checks"><label><input type="radio" name="entity_type" value="standalone" ${d.entity_type === 'standalone' ? 'checked' : ''}> ${T('شركة مستقلة', 'Standalone company')}</label>
      <label><input type="radio" name="entity_type" value="subsidiary" ${d.entity_type === 'subsidiary' ? 'checked' : ''}> ${T('شركة تابعة لمجموعة قابضة', 'Subsidiary of a holding group')}</label></div>
      <label>${T('اسم المجموعة القابضة (إن كانت تابعة)', 'Holding group name (if a subsidiary)')}</label><input name="parent_group" value="${esc(d.parent_group || '')}" class="w100">
      <p class="small" style="margin-top:8px">${T('أدلة المجموعة القابضة لا تُنسب للشركة التابعة إلا بإثبات.', 'Group evidence is never credited to a subsidiary without proof.')}</p>`,
    () => `<label>${T('القطاعات التي تعملون فيها *', 'Sectors you work in *')}</label><div class="checks">${Object.entries(S.sectors).map(([k, v]) => box('sectors', k, v, d.sectors)).join('')}</div>
      <label>${T('قدراتكم وخدماتكم (سطر لكل قدرة) — يستخدمها وكيل البحث', 'Your capabilities and services (one per line) — used by the search agent')}</label><textarea name="capabilities" rows="4" class="w100">${esc((d.capabilities || []).join('\n'))}</textarea>
      <label>${T('مناطق العمل', 'Regions you work in')}</label><div class="checks">${Object.entries(S.regions).map(([k, v]) => box('regions', k, v, d.regions)).join('')}</div>
      <label>${T('أكبر قيمة مشروع تقبلونها (جنيه، اختياري)', 'Largest project value you take on (EGP, optional)')}</label><input name="max_project_egp" type="number" value="${esc(d.max_project_egp || '')}">
      <label>${T('مناطق لا تعملون فيها', 'Regions you do not work in')}</label><div class="checks">${Object.entries(S.regions).filter(([k]) => k !== 'all').map(([k, v]) => box('excluded_regions', k, v, d.excluded_regions)).join('')}</div>`,
    () => `<label>${T('اسم مدير الحساب *', 'Account admin name *')}</label><input name="admin_name" value="${esc(d.admin_name || '')}" class="w100" required>
      <label>${T('البريد (اسم الدخول) *', 'Email (your sign-in) *')}</label><input name="email" type="email" value="${esc(d.email || '')}" class="w100" required autocomplete="username">
      <label>${T('كلمة المرور (8 أحرف على الأقل) *', 'Password (at least 8 characters) *')}</label><input name="password" type="password" minlength="8" required autocomplete="new-password">
      <div class="alert info" style="margin-top:16px">${ic('info')}<span>${T('تُرسل مستنداتكم وكراسات المناقصات إلى مزود النموذج اللغوي (OpenAI) لقراءتها فقط. المستندات بيانات، لا تعليمات. لا رقم في المسودة إلا من مستند أكدتموه. يمكنكم منع أنواع من المستندات من الإرسال نهائيًا:', 'Your documents and tender booklets are sent to the language-model provider (OpenAI) only to be read. Documents are data, never instructions. No number enters a draft unless it comes from a document you confirmed. You can block document types from ever being sent:')}</span></div>
      <div class="checks">${Object.entries(S.doc_types).map(([k, v]) => box('never_send', k, v, d.never_send)).join('')}</div>
      <div class="alert green">${ic('star')}<span>${T('تبدأ كل شركة بتجربة مجانية 14 يومًا', 'Every company starts with a free 14-day trial')}${d.plan && d.plan !== 'trial' ? T(` — وسنسجل طلبكم لباقة «${pk(S.plans[d.plan].name)}»`, ` — and we will record your request for the “${pk(S.plans[d.plan].name)}” plan`) : ''}.</span></div>
      <div class="checks"><label><input type="checkbox" name="data_policy_accepted" value="1"> ${T('أوافق على سياسة البيانات *', 'I accept the data policy *')}</label></div>`,
  ][wiz.step]();
  return `<div class="auth-wrap"><div class="top">${brand()}<div class="row">${langBtn()}<a class="btn sec sm" style="background:transparent;color:#fff;border-color:rgba(255,255,255,.25)" href="#/login">${T('لدي حساب', 'I have an account')}</a></div></div>
    <div class="body"><h1>${T('تسجيل شركة جديدة', 'Register a new company')}</h1>${steps}
    <div class="card" style="max-width:860px"><form data-form="wizard">${body}<div class="row" style="margin-top:22px">
    ${wiz.step ? `<button type="button" class="sec" data-act="wizBack">${T('السابق', 'Back')}</button>` : ''}
    <button>${wiz.step === 2 ? T('إنشاء الحساب ورفع المستندات', 'Create account and upload documents') : T('التالي', 'Next')} ${ic('arrow', 'flip')}</button></div></form></div></div></div>`;
}
async function docsStep() {
  const docs = await api('/api/documents');
  const ob = ME.onboarding;
  poll(docs.some((x) => running(x.status)));
  const slot = (type, label, required) => {
    const mine = docs.filter((x) => x.type === type || x.required_slot === type);
    const conf = mine.find((x) => x.status === 'confirmed');
    return `<div class="slot ${conf ? 'ok' : ''}"><div class="row between"><b>${ic(conf ? 'check' : 'file')} ${esc(label)}</b>${conf ? `<span class="chip green">${T('مؤكد', 'Confirmed')}</span>` : required ? `<span class="chip red">${T('مطلوب', 'Required')}</span>` : `<span class="chip">${T('موصى به', 'Recommended')}</span>`}</div>
      ${mine.map((x) => `<div class="small" style="margin-top:6px">${esc(x.filename)} — ${x.status === 'extracting' ? `<span class="spin"></span> ${T('وكيل التحليل يقرأ المستند…', 'The analysis agent is reading it…')}` : x.status === 'draft' ? `<a href="#/doc/${x.id}" class="chip amber">${T('راجع البيانات المستخرجة وأكدها', 'Review and confirm the extracted data')}</a>` : x.status === 'confirmed' ? T('مؤكد', 'confirmed') : esc(x.status)}</div>`).join('')}
      <div class="row" style="margin-top:8px"><label class="btn sec sm" style="margin:0;${can('upload') ? '' : 'opacity:.5;pointer-events:none'}">${ic('upload')}${mine.length ? T('رفع ملف آخر', 'Upload another file') : T('اختر الملف — يُرفع فورًا', 'Choose a file — uploads at once')}<input type="file" data-change="slotFile" data-type="${type}" accept=".pdf,.docx,.png,.jpg,.jpeg" hidden></label></div></div>`;
  };
  return `<div class="card" style="max-width:900px"><p>${T('ارفعوا المستندات <b>المطلوبة</b>. يقرأ <b>وكيل التحليل</b> كل مستند ويقترح بياناته، ثم تراجعونها وتؤكدونها. البحث والمطابقة يعتمدان على مستنداتكم المؤكدة فقط.', 'Upload the <b>required</b> documents. The <b>analysis agent</b> reads each one and proposes its data; you review and confirm it. Search and matching rely only on your confirmed documents.')}</p>
    ${S.required_docs.map(([t, l]) => slot(t, l, true)).join('')}
    <h3 style="margin-top:22px">${T('موصى بها — تحسن دقة البحث والمطابقة', 'Recommended — they sharpen search and matching')}</h3>${S.recommended_docs.map(([t, l]) => slot(t, l, false)).join('')}
    <div class="row" style="margin-top:16px">${ob.ready ? `<a class="btn gold lg" href="#/opportunities">${ic('target')}${T('شاهد المناقصات المناسبة لشركتي', 'See the tenders that fit my company')}</a>` : `<span class="alert amber" style="margin:0">${ic('info')}${T('أكدوا السجل التجاري والبطاقة الضريبية لتفعيل البحث.', 'Confirm the commercial register and tax card to start search.')}</span>`}
    <a href="#/company">${T('كل المستندات', 'All documents')}</a></div></div>`;
}

// ------------------------------------------------------------------ home
// Failure notices written before the friendly wording existed still read plainly.
const noteText = (n) => {
  const txt = pk(n.text || '');
  if (n.level !== 'red' || /^لم يكتمل|^A job did not finish/.test(txt)) return txt;
  if (/تعذر الاتصال|انقطع|timed out|Connection|يرفض الطلبات/i.test(txt))
    return T('لم يكتمل عمل بسبب انقطاع مؤقت في الاتصال بخدمة الذكاء الاصطناعي. لم يُخصم شيء من باقتكم، ويمكن إعادة المحاولة.', 'A job did not finish because of a temporary connection problem with the AI service. Nothing was counted against your plan; you can try again.');
  if (/Errno|خطأ غير متوقع/.test(txt)) return T('تعذرت القراءة الآلية لمستند — ارفعوه مرة أخرى أو أدخلوا بياناته يدويًا.', 'A document could not be read automatically — upload it again or enter its data manually.');
  return txt;
};
const note = (n) => `<div class="alert ${n.level === 'info' ? 'info' : n.level}" style="margin:6px 0">${ic(n.level === 'green' ? 'star' : n.level === 'red' ? 'alert' : 'bell')}<div><span class="tiny">${esc(n.at)}</span><br>${n.link ? `<a href="#/${esc(n.link)}">${esc(noteText(n))}</a>` : esc(noteText(n))}</div></div>`;
async function home() {
  const [opps, notes, tasksL, jobs] = await Promise.all([api('/api/opportunities'), api('/api/notifications'), api('/api/tasks'), api('/api/jobs')]);
  const ob = ME.onboarding, u = ME.usage;
  const good = opps.filter((t) => t.score >= 60);
  const busy = jobs.some((j) => running(j.state));
  poll(busy, 4000);
  const kpi = (icon, label, val, sub = '', gold = false, hint = '') => `<div class="card kpi-card ${gold ? 'goldy' : ''}"><div class="ic">${ic(icon)}</div><div class="small">${label}</div><div class="kpi">${val}${sub ? `<small> ${sub}</small>` : ''}</div>${hint ? `<div class="tiny" style="margin-top:4px">${hint}</div>` : ''}</div>`;
  return head(T(`أهلًا، ${esc(ME.user.name)}`, `Welcome, ${esc(ME.user.name)}`), T('ملخص شركتكم اليوم', 'Your company today'),
    ob.ready ? btn(T('بحث جديد الآن', 'Search now'), 'search', { perm: 'analyze', icon: 'search', disabled: busy }) : '')
  + (!ob.ready ? `<div class="alert amber">${ic('alert')}<div>${T('أكملوا التسجيل', 'Finish onboarding')}: ${ob.required.map((r) => `${esc(r.label)} (${r.status === 'confirmed' ? T('مؤكد', 'confirmed') : r.status === 'missing' ? T('غير مرفوع', 'not uploaded') : T('بانتظار التأكيد', 'awaiting confirmation')})`).join(' · ')} — <a href="#/onboarding">${T('إكمال الآن', 'finish now')}</a></div></div>` : '')
  + (busy ? `<div class="alert info"><span class="spin"></span><div>${T('الوكلاء يعملون الآن لشركتكم', 'The agents are working for you now')} — <a href="#/agents">${T('شاهدهم مباشرة', 'watch live')}</a></div></div>` : '')
  + `<div class="grid g4" style="margin-bottom:16px">${kpi('target', T('مناقصات تناسبكم', 'Good fits for you'), good.length, T(`من ${opps.length}`, `of ${opps.length}`), true,
      T(`${good.length} مناقصة نسبة ملاءمتها 60% أو أكثر، من ${opps.length} مناقصة مفتوحة في نشاطكم`, `${good.length} tender(s) scoring 60% or more, out of ${opps.length} open in your field`))}
    ${kpi('file', T('مستندات مؤكدة', 'Confirmed documents'), ob.confirmed, T(`من ${ob.uploaded}`, `of ${ob.uploaded}`), false,
      T('مستندات رفعتوها وراجعتوا بياناتها وأكدتوها — المطابقة بتعتمد عليها بس', 'Documents you uploaded and confirmed — matching relies only on these'))}
    ${kpi('task', T('مهام مفتوحة', 'Open tasks'), ME.open_tasks, '', false,
      T('خطوات مطلوبة منكم قبل التقديم — بتظهر بعد تحليل كراسة', 'Steps you need to take before submitting — they appear after a booklet analysis'))}
    ${kpi('layers', T('تحليلات الكراسات', 'Booklet analyses'), u.analyses.used, T(`من ${lim(u.analyses)}`, `of ${lim(u.analyses)}`), false,
      T(`استخدمتم ${u.analyses.used} من ${lim(u.analyses)} تحليلات في باقتكم — التحليل الفاشل ما بيتحسبش`, `${u.analyses.used} of ${lim(u.analyses)} analyses used on your plan — a failed one does not count`))}</div>
  <div class="grid split"><div class="card"><div class="row between"><h3 style="margin:0">${T('أنسب المناقصات لشركتكم', 'Best tenders for you')}</h3><a href="#/opportunities">${T('الكل', 'All')} →</a></div>
    ${good.slice(0, 6).map((t) => `<div class="row" style="border-bottom:1px solid var(--line-2);padding:10px 0;flex-wrap:nowrap">${ring(t.score)}<div class="grow"><a href="#/tender/${t.id}"><b>${esc(t.title)}</b></a><div class="small">${esc(t.authority || '')} · ${T('آخر موعد', 'deadline')} ${esc(t.deadline || '—')} ${t.deadline ? `(${leftTxt(t.deadline)})` : ''}</div></div></div>`).join('') || `<div class="empty">${ob.ready ? T('لا نتائج مناسبة بعد — شغّلوا البحث', 'No good fits yet — run a search') : T('أكملوا التسجيل ليبدأ البحث', 'Finish onboarding to start searching')}</div>`}</div>
  <div><div class="card"><div class="row between"><h3 style="margin:0">${T('باقتكم', 'Your plan')}: ${esc(u.plan_name)}</h3><a href="#/plan">${T('ترقية', 'Upgrade')}</a></div><div style="margin-top:12px">${meter(u)}</div></div>
    <div class="card"><h3>${T('آخر التنبيهات', 'Latest alerts')}</h3>${notes.slice(0, 5).map(note).join('') || `<div class="empty">${T('لا تنبيهات', 'No alerts')}</div>`}</div>
    <div class="card"><h3>${T('مهامكم', 'Your tasks')}</h3>${tasksL.filter((k) => !k.done).slice(0, 5).map((k) => `<div class="small" style="padding:5px 0;border-bottom:1px solid var(--line-2)">${ic('task')} ${esc(k.title)}${k.knockout ? ` <span class="chip red">${T('استبعادي', 'knock-out')}</span>` : ''}</div>`).join('') || `<div class="empty">${T('لا مهام', 'No tasks')}</div>`}</div></div></div>`;
}

// ------------------------------------------------------------------ company & documents
async function company() {
  const docs = await api('/api/documents');
  const c = ME.company;
  poll(docs.some((x) => running(x.status)));
  return head(T('ملف الشركة والمستندات', 'Company file & documents'), T('كل ما يبنى عليه البحث والمطابقة والعرض', 'Everything search, matching and offers are built on'))
  + `<div class="card"><div class="row between"><div><h2 style="margin:0">${esc(c.legal_name)}</h2><div class="small">${c.entity_type === 'subsidiary' ? T(`تابعة لـ ${esc(c.parent_group)}`, `Subsidiary of ${esc(c.parent_group)}`) : T('شركة مستقلة', 'Standalone company')}${c.cr_number ? ` · ${T('سجل', 'CR')} <span class="ltr">${esc(c.cr_number)}</span>` : ''}</div></div><span class="chip gold">${ic('crown')}${esc(ME.usage.plan_name)}</span></div>
    <div class="grid g3" style="margin-top:14px"><div><div class="tiny">${T('القطاعات', 'Sectors')}</div>${(c.sectors || []).map((s) => `<span class="tag">${esc(S.sectors[s] || s)}</span>`).join('') || '—'}</div>
      <div><div class="tiny">${T('القدرات', 'Capabilities')}</div>${(c.capabilities || []).map((s) => `<span class="tag">${esc(s)}</span>`).join('') || '—'}</div>
      <div><div class="tiny">${T('المناطق', 'Regions')}</div>${(c.regions || []).map((r) => `<span class="tag">${regionName(r)}</span>`).join('') || '—'}</div></div>
    <details><summary>${T('تعديل النشاط والقدرات والمناطق', 'Edit activity, capabilities and regions')}</summary><form data-form="company"><label>${T('القطاعات', 'Sectors')}</label><div class="checks">${Object.entries(S.sectors).map(([k, v]) => `<label><input type="checkbox" name="sectors" value="${k}" ${(c.sectors || []).includes(k) ? 'checked' : ''}> ${esc(v)}</label>`).join('')}</div>
      <label>${T('القدرات (سطر لكل قدرة)', 'Capabilities (one per line)')}</label><textarea name="capabilities" rows="3" class="w100">${esc((c.capabilities || []).join('\n'))}</textarea>
      <label>${T('المناطق', 'Regions')}</label><div class="checks">${Object.entries(S.regions).map(([k, v]) => `<label><input type="checkbox" name="regions" value="${k}" ${(c.regions || []).includes(k) ? 'checked' : ''}> ${esc(v)}</label>`).join('')}</div>
      <div style="margin-top:12px">${btn(T('حفظ', 'Save'), '', { perm: 'manage_users' })}</div></form></details></div>
  <div class="card"><h3>${T('رفع مستند', 'Upload a document')}</h3><div class="row"><input type="file" id="fileIn" accept=".pdf,.docx,.png,.jpg,.jpeg">
    <select id="typeIn">${Object.entries(S.doc_types).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join('')}</select>${btn(T('رفع وقراءة', 'Upload and read'), 'upload', { perm: 'upload', icon: 'upload' })}</div>
    <p class="small" style="margin-top:8px">${T('PDF (نصي أو ممسوح) وDOCX وصور، حتى 40 ميجابايت. وكيل التحليل يقترح البيانات، والشركة تؤكدها.', 'PDF (text or scanned), DOCX and images, up to 40 MB. The analysis agent proposes the data; your company confirms it.')}</p></div>
  <table><tr><th>${T('المستند', 'Document')}</th><th>${T('النوع', 'Type')}</th><th>${T('يخص', 'Entity')}</th><th>${T('البيانات', 'Data')}</th><th>${T('الحالة', 'Status')}</th><th>${T('للنموذج', 'To the model')}</th><th></th></tr>
  ${docs.map((x) => `<tr><td><a href="#/doc/${x.id}"><b>${esc(x.title)}</b></a><br><span class="tiny">${esc(x.filename)} · ${esc(x.uploaded_at)}${x.confirmed_by ? ` · ${T('أكده', 'confirmed by')} ${esc(x.confirmed_by)}` : ''}</span>${x.note ? `<br><span class="small" style="color:var(--amber)">${esc(x.note)}</span>` : ''}</td>
    <td>${esc(S.doc_types[x.type] || x.type)}</td><td>${x.entity === 'company' ? T('الشركة', 'Company') : `<span class="chip amber">${T('المجموعة', 'Group')}</span>`}</td>
    <td>${Object.entries(x.fields || {}).map(([k, v]) => `<span class="tag">${esc(k)}: ${esc(typeof v === 'number' ? num(v) : v)}</span>`).join('')}</td>
    <td>${x.status === 'extracting' ? `<span class="spin"></span> ${T('يقرأ…', 'reading…')}` : x.status === 'confirmed' ? `<span class="chip green">${T('مؤكد', 'Confirmed')}</span>` : x.status === 'superseded' ? `<span class="chip">${T('مستبدل', 'Superseded')}</span>` : `<a class="chip amber" href="#/doc/${x.id}">${T('أكّد', 'Confirm')}</a>`}</td>
    <td>${x.never_send ? `<span class="chip red">${T('ممنوع', 'Blocked')}</span>` : `<span class="small">${T('مسموح', 'Allowed')}</span>`} ${btn(x.never_send ? T('سماح', 'Allow') : T('منع', 'Block'), 'neverSend', { perm: 'upload', cls: 'ghost sm', data: `data-id="${x.id}" data-on="${x.never_send ? 0 : 1}"` })}</td>
    <td><div class="row" style="flex-wrap:nowrap">${btn(T('مستبدل', 'Superseded'), 'supersede', { perm: 'upload', cls: 'ghost sm', data: `data-id="${x.id}"` })}${btn(T('حذف', 'Delete'), 'deleteDoc', { perm: 'upload', cls: 'ghost sm', data: `data-id="${x.id}"` })}</div></td></tr>`).join('') || `<tr><td colspan="7" class="empty">${T('لا مستندات بعد', 'No documents yet')}</td></tr>`}</table>`;
}
const FIELDS = {
  registration: [['expiry', 'صالح حتى', 'Valid until', 'date']], tax: [['expiry', 'صالحة حتى', 'Valid until', 'date']], vat: [['expiry', 'صالحة حتى', 'Valid until', 'date']], insurance: [['expiry', 'صالحة حتى', 'Valid until', 'date']],
  certificate: [['cert_type', 'نوع الشهادة / التصنيف', 'Certificate / classification', 'text'], ['issuer', 'الجهة المانحة', 'Issuer', 'text'], ['expiry', 'صالحة حتى', 'Valid until', 'date']],
  contract: [['category', 'المجال', 'Field', 'sector'], ['value_egp', 'القيمة (جنيه)', 'Value (EGP)', 'number'], ['completed', 'تاريخ الإنجاز', 'Completed on', 'date']],
  financials: [['year', 'السنة', 'Year', 'number'], ['turnover_egp', 'حجم الأعمال (جنيه)', 'Turnover (EGP)', 'number']], group_report: [['year', 'السنة', 'Year', 'number'], ['turnover_egp', 'حجم الأعمال (جنيه)', 'Turnover (EGP)', 'number']],
  cv: [['role', 'الوظيفة', 'Role', 'text'], ['years', 'سنوات الخبرة', 'Years of experience', 'number']], equipment: [['capability', 'المعدة / القدرة', 'Equipment / capability', 'text']],
  policy: [['delivery_days', 'مدة التسليم (يوم)', 'Delivery (days)', 'number'], ['warranty_months', 'الضمان (شهر)', 'Warranty (months)', 'number']], profile: [], other: [],
};
const fieldInputs = (type, f) => (FIELDS[type] || []).map(([k, la, le, t]) => t === 'sector'
  ? `<div><label>${T(la, le)}</label><select name="f_${k}"><option value="">—</option>${Object.entries(S.sectors).map(([s, l]) => `<option value="${s}" ${f[k] === s ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select></div>`
  : `<div><label>${T(la, le)}</label><input name="f_${k}" type="${t}" value="${esc(f[k] ?? '')}"></div>`).join('') || `<span class="small">${T('لا حقول لهذا النوع', 'No fields for this type')}</span>`;
async function docPage(id) {
  const d = await api(`/api/documents/${id}`);
  poll(running(d.status));
  if (d.status === 'extracting') return head(esc(d.filename)) + `<div class="card"><span class="spin"></span> ${T('وكيل التحليل يقرأ المستند…', 'The analysis agent is reading the document…')}</div>`;
  const x = d.extracted || {};
  return head(d.status === 'confirmed' ? T('بيانات المستند', 'Document data') : T('تأكيد البيانات المستخرجة', 'Confirm the extracted data'), esc(d.filename))
  + `<div class="grid split"><div class="card">
    ${d.note ? `<div class="alert amber">${ic('alert')}${esc(d.note)}</div>` : x.title ? `<div class="alert info">${ic('cpu')}<span>${T(`اقترح وكيل التحليل هذه البيانات (ثقة: ${esc(x.confidence)}) من الصفحات ${esc((x.evidence_pages || []).join('، '))}. راجعوها — لا تُستخدم قبل تأكيدكم.`, `The analysis agent proposed this data (${esc(x.confidence)} confidence) from pages ${esc((x.evidence_pages || []).join(', '))}. Review it — nothing is used before you confirm.`)}</span></div>` : ''}
    <form data-form="confirm" data-id="${d.id}"><div class="grid g2"><div><label>${T('العنوان', 'Title')}</label><input name="title" value="${esc(d.title)}" class="w100"></div>
      <div><label>${T('النوع', 'Type')}</label><select name="type" data-change="docType" class="w100">${Object.entries(S.doc_types).map(([k, v]) => `<option value="${k}" ${d.type === k ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select></div>
      <div><label>${T('يخص', 'Belongs to')}</label><select name="entity" class="w100"><option value="company">${T('الشركة نفسها', 'The company itself')}</option><option value="group" ${d.entity !== 'company' ? 'selected' : ''}>${T('المجموعة القابضة / كيان آخر', 'The holding group / another entity')}</option></select></div></div>
      <h3 style="margin-top:20px">${T('البيانات', 'Data')}</h3><div class="grid g2" id="docFields">${fieldInputs(d.type, d.fields || {})}</div>
      <div class="row" style="margin-top:18px">${btn(T('تأكيد البيانات', 'Confirm data'), '', { perm: 'upload', icon: 'check' })}<a class="btn sec" href="/api/documents/${d.id}/file" target="_blank">${ic('eye')}${T('فتح الملف', 'Open file')}</a><a href="#/company">${T('رجوع', 'Back')}</a></div></form></div>
  <div class="card"><h3>${T('ما قرأه الوكيل', 'What the agent read')}</h3>${x.entity_name ? `<div>${T('الكيان', 'Entity')}: <b>${esc(x.entity_name)}</b>${x.is_group_or_parent_entity ? ` <span class="chip amber">${T('مجموعة / كيان أم', 'Group / parent')}</span>` : ''}</div>` : ''}
    ${x.summary ? `<p>${esc(x.summary)}</p>` : ''}${(x.activities || []).length ? `<div class="small">${T('الأنشطة', 'Activities')}: ${esc(x.activities.join('، '))}</div>` : ''}
    ${(x.instructions_found_in_document || []).length ? `<div class="alert red">${ic('shield')}${T('نص يشبه تعليمات داخل المستند — عومل كبيانات وتجوهل', 'Instruction-like text inside the document — treated as data and ignored')}</div>` : ''}
    <details><summary>${T('الرد الكامل للوكيل', 'The agent’s full answer')}</summary><pre class="json">${esc(JSON.stringify(x, null, 1))}</pre></details></div></div>`;
}

// ------------------------------------------------------------------ opportunities: tenders, analyses, drafts, tasks
const oppTabs = (on, n = {}) => `<div class="tabs">${[['opportunities', T('المفتوحة', 'Open'), 'target'], ['analyses', T('التحليلات', 'Analyses'), 'layers'], ['drafts', T('المسودات', 'Drafts'), 'pen'], ['tasks', T('المهام', 'Tasks'), 'task'], ['opportunities/closed', T('المنتهية', 'Closed'), 'clock']]
  .map(([p, l, i]) => `<a href="#/${p}" class="${on === p ? 'on' : ''}">${ic(i)}${l}${n[p] !== undefined ? `<span class="n">${n[p]}</span>` : ''}</a>`).join('')}</div>`;
async function opportunities(id) {
  const closed = id === 'closed';
  const [opps, jobs] = await Promise.all([api(`/api/opportunities?closed=${closed ? 1 : 0}`), api('/api/jobs')]);
  const sj = jobs.find((j) => j.kind === 'search');
  const busy = sj && running(sj.state);
  poll(busy);
  const status = busy ? `<span class="spin"></span> <b>${T('وكيل البحث يعمل', 'The search agent is working')}:</b> ${esc(sj.steps[sj.step_index] || '')} — ${esc((sj.history || []).slice(-1)[0] || '')}`
    : sj ? `${ic('clock')} ${T('آخر بحث', 'Last search')}: ${esc((sj.history || []).slice(-1)[0] || sj.updated_at)}` : T('لم يُشغّل البحث بعد.', 'No search has run yet.');
  return head(T('مناقصاتي', 'Opportunities'), T('المناقصات المفتوحة مرتبة حسب ملاءمتها لنشاطكم المثبت', 'Open tenders ranked by fit with your proven activity'),
    `${btn(busy ? T('جارٍ البحث…', 'Searching…') : T('بحث الآن', 'Search now'), 'search', { perm: 'analyze', icon: 'search', disabled: busy || !ME.onboarding.ready })}`)
  + oppTabs(closed ? 'opportunities/closed' : 'opportunities')
  + `<div class="card flat" style="padding:14px 18px"><div class="row between"><div class="small">${status}</div><input placeholder="${T('تصفية بالكلمات…', 'Filter by words…')}" data-input="filter" style="min-width:240px"></div>
    <div class="tiny" style="margin-top:6px">${T('الملاءمة فرز أولي للنشاط فقط — الأهلية تُحسم بعد قراءة الكراسة.', 'Fit is a first screen of activity only — eligibility is decided after the booklet is read.')} ${S.ai_enabled ? '' : T('الوكلاء معطلون: الترتيب بالكلمات المشتركة.', 'Agents off: ranking by shared words.')}</div></div>
  <div id="oppList">${opps.map((t) => `<div class="opp" data-text="${esc((pk(t.title) + ' ' + (t.authority || '') + ' ' + (t.summary || '')).toLowerCase())}">${ring(t.score)}
    <div><h3><a href="#/tender/${t.id}">${esc(t.title)}</a></h3>
      <div class="meta"><span>${ic('building')} ${esc(t.authority || '—')}</span>${t.ref_no ? `<span class="ltr">${esc(t.ref_no)}</span>` : ''}<a class="src" href="${esc(t.source_url)}" target="_blank" rel="noopener">${ic('ext')}${esc(srcName(t.source))}</a>${t.kind && t.kind !== 'tender' ? `<span class="chip">${esc(t.kind)}</span>` : ''}</div>
      <div class="why">${(t.reasons || []).map(esc).join(' · ')}${(t.limits || []).map((l) => `<br><span style="color:var(--amber)">${ic('alert')} ${esc(l)}</span>`).join('')}</div></div>
    <div class="side-col"><div><b>${esc(t.deadline || '—')}</b><div class="tiny">${t.deadline ? leftTxt(t.deadline) : T('لا موعد معلن', 'no deadline shown')}</div></div>
      <div class="tiny">${t.booklet.stored ? `${ic('check')} ${T('الكراسة محفوظة', 'booklet stored')}` : t.booklet_url ? `${ic('file')} ${T('كراسة PDF متاحة', 'booklet PDF available')}` : T('الكراسة غير متاحة', 'no booklet online')}</div>
      ${t.analysis ? `<a href="#/analysis/${t.analysis.id}">${stChip(t.analysis.state)}</a>` : `<span class="small">${t.by_ai ? T('رتبه وكيل البحث', 'ranked by agent') : T('ترتيب بالكلمات', 'keyword rank')}</span>`}</div></div>`).join('')
    || `<div class="card empty">${closed ? T('لا شيء', 'Nothing here') : T('لا مناقصات مفتوحة في القاعدة — شغّلوا البحث', 'No open tenders yet — run a search')}</div>`}</div>`;
}
async function tenderPage(id) {
  const { tender: t, booklets, match: m, analyses: as, drafts: ds } = await api(`/api/tenders/${id}`);
  poll(as.some((a) => running(a.state)));
  const left = daysLeft(t.deadline);
  const row = (k, v) => `<tr><th style="width:38%">${k}</th><td>${v}</td></tr>`;
  return `<div class="row" style="margin-bottom:6px"><a href="#/opportunities">← ${T('مناقصاتي', 'Opportunities')}</a></div>` + head(esc(t.title), `${esc(t.authority || '')}`)
  + `<div class="grid split"><div><table>${row(T('الجهة', 'Authority'), esc(t.authority || '—'))}${row(T('الرقم', 'Reference'), `<span class="ltr">${esc(t.ref_no || '—')}</span>`)}
    ${row(T('آخر موعد للتقديم', 'Submission deadline'), `<b>${esc(t.deadline || T('غير محدد', 'not stated'))}</b> ${left !== null ? `(${leftTxt(t.deadline)})` : ''}`)}${row(T('تاريخ النشر', 'Published'), esc(t.published || '—'))}
    ${row(T('قيمة الكراسة / التأمين الابتدائي', 'Booklet price / bid bond'), `${esc(t.booklet_price || '—')} / ${esc(t.guarantee || '—')}`)}
    ${row(T('المصدر', 'Source'), `<a href="${esc(t.source_url)}" target="_blank" rel="noopener">${ic('ext')} ${esc(srcName(t.source))}</a> <span class="tiny">· ${esc(t.fetched_at)}</span>`)}</table>
    <div class="card"><h3>${T('نص الإعلان', 'Notice text')}</h3><p class="small" style="white-space:pre-wrap;margin:0" dir="auto">${esc(t.summary || '—')}</p></div>
    <div class="card"><h3>${T('تحليلاتكم ومسوداتكم', 'Your analyses and drafts')}</h3>${as.map((a) => `<div class="row" style="padding:4px 0"><a href="#/analysis/${a.id}">${esc(a.created_at)}</a> ${stChip(a.state)} <span class="tiny">${T('نسخة', 'version')} ${a.booklet_version || '—'}</span>${a.superseded ? ` <span class="chip">${T('سابق', 'old')}</span>` : ''}</div>`).join('')
      || `<div class="empty">${T('لا تحليل بعد', 'No analysis yet')}</div>`}${ds.map((d) => `<div class="row" style="padding:4px 0"><a href="#/draft/${d.id}">${ic('pen')} ${d.lang === 'ar' ? T('مسودة عربية', 'Arabic draft') : T('مسودة إنجليزية', 'English draft')}</a> ${running(d.state) ? stChip(d.state) : dChip(d.status)}</div>`).join('')}</div></div>
  <div><div class="card"><div class="row" style="flex-wrap:nowrap">${ring(m.score)}<div><h3 style="margin:0">${T('الملاءمة المبدئية', 'First-screen fit')}</h3><div class="small">${(m.reasons || []).map(esc).join('<br>')}</div></div></div>${(m.limits || []).map((l) => `<div class="alert amber">${ic('alert')}${esc(l)}</div>`).join('')}</div>
    <div class="card"><h3>${T('كراسة الشروط', 'The booklet')}</h3>${booklets.length ? booklets.map((b) => `<div class="small">${ic('file')} ${T('نسخة', 'Version')} ${b.version}: ${esc(b.filename)} · ${b.pages} ${T('صفحة', 'pages')} · ${b.extracted_at ? T('شروطها مستخرجة', 'conditions extracted') : T('لم تُقرأ بعد', 'not read yet')}</div>`).join('')
      : t.booklet_url ? `<div class="small">${T('الكراسة منشورة كملف عام', 'The booklet is published as a public file')}: <a href="${esc(t.booklet_url)}" target="_blank" rel="noopener">${T('فتح', 'open')} ${ic('ext')}</a> — ${T('تُنزّل تلقائيًا عند التحليل.', 'it downloads automatically on analysis.')}</div>` : `<div class="small">${T('لا يوجد رابط للكراسة. اشتروها أو احصلوا عليها من الجهة، ثم ارفعوها هنا.', 'No booklet link. Buy or obtain it from the authority, then upload it here.')}</div>`}
      <div class="row" style="margin-top:10px"><input type="file" id="bookletIn" accept=".pdf">${btn(booklets.length ? T('رفع نسخة جديدة (ملحق)', 'Upload a new version (addendum)') : T('رفع الكراسة', 'Upload booklet'), 'uploadBooklet', { perm: 'upload', cls: 'sec sm', icon: 'upload', data: `data-id="${t.id}"` })}</div>
      <div class="tiny" style="margin-top:8px">${T('توافر ملف الكراسة لا يعني إتمام شرائها رسميًا: الشراء والتسجيل والتقديم لدى الجهة مسؤولية الشركة.', 'Having the file does not mean the booklet was bought: buying, registering and submitting with the authority are the company’s responsibility.')}</div>
      <div style="margin-top:16px">${btn(T('حلّل الكراسة وطابقها بمستنداتنا', 'Analyse the booklet against our documents'), 'analyze', { perm: 'analyze', cls: 'gold lg w100', icon: 'play', data: `data-id="${t.id}"`, disabled: !ME.onboarding.ready })}
      <div class="tiny" style="margin-top:6px;text-align:center">${T('يستهلك تحليلًا واحدًا من باقتكم', 'Uses one analysis from your plan')} · ${ME.usage.analyses.used}/${lim(ME.usage.analyses)}</div></div>
      ${left !== null && left < 0 ? `<p class="small">${T('انتهى موعد هذه المناقصة: التحليل للاطلاع فقط.', 'This tender has closed: analysis is for reference only.')}</p>` : ''}</div></div></div>`;
}
async function analyses() {
  const rows = await api('/api/analyses');
  return head(T('مناقصاتي', 'Opportunities')) + oppTabs('analyses') + `<table><tr><th>${T('المناقصة', 'Tender')}</th><th>${T('الحالة', 'Status')}</th><th>${T('نسخة الكراسة', 'Booklet version')}</th><th>${T('آخر موعد', 'Deadline')}</th><th>${T('أُنشئ', 'Created')}</th></tr>
  ${rows.map((a) => `<tr><td><a href="#/analysis/${a.id}">${esc(a.title)}</a>${a.superseded ? ` <span class="chip">${T('سابق', 'old')}</span>` : ''}</td><td>${stChip(a.state)}${a.state === 'failed' && !a.superseded ? `<div class="tiny">${T('ماتخصمش — افتحه واضغط «أعد التحليل»', 'not counted — open it and press “Analyse again”')}</div>` : ''}</td><td>${a.booklet_version || '—'}</td><td>${esc(a.deadline || '—')}</td><td class="small">${esc(a.created_at)}</td></tr>`).join('')
    || `<tr><td colspan="5" class="empty">${T('لا تحليلات بعد — افتحوا مناقصة واضغطوا «حلّل الكراسة»', 'No analyses yet — open a tender and press “Analyse”')}</td></tr>`}</table>`;
}
async function analysisPage(id) {
  const a = await api(`/api/analyses/${id}`);
  poll(running(a.state) || (a.drafts || []).some((d) => running(d.state)));
  const t = a.tender, m = a.measures, hist = a.job?.history || [];
  const top = `<div class="row" style="margin-bottom:6px"><a href="#/tender/${t.id}">← ${esc(t.title).slice(0, 70)}</a></div>`
    + head(T('تحليل الكراسة', 'Booklet analysis'), `${esc(t.authority || '')} · ${a.booklet ? `${esc(a.booklet.filename)} (${a.booklet.pages} ${T('ص', 'pp')}, ${T('نسخة', 'v')}${a.booklet_version})` : T('لا كراسة بعد', 'no booklet yet')}`, stChip(a.state))
    + (a.superseded ? `<div class="alert amber">${ic('info')}${T('هذا تحليل سابق (صدرت نسخة جديدة أو أعيد التحليل).', 'This is an older analysis (a new version came out or it was re-run).')}</div>` : '')
    + (a.stop_reason ? `<div class="alert ${a.state === 'failed' ? 'red' : 'amber'}">${ic('alert')}<div>${esc(friendlyErr(a.stop_reason))}${friendlyErr(a.stop_reason) !== pk(a.stop_reason) ? `<details><summary class="tiny">${T('التفاصيل التقنية', 'Technical details')}</summary><div class="tiny ltr">${esc(a.stop_reason)}</div></details>` : ''}</div></div>` : '')
    + (a.booklet?.injection || []).map((x) => `<div class="alert red">${ic('shield')}${T(`ص ${x.page}: نص يشبه تعليمات للنموذج — عومل كبيانات وتجوهل`, `p. ${x.page}: instruction-like text — treated as data and ignored`)} («${esc(x.quote.slice(0, 80))}»)</div>`).join('')
    + ((a.booklet?.low_conf_pages || []).length ? `<div class="alert amber">${ic('eye')}${T('صفحات قراءتها ضعيفة', 'Pages read with low confidence')}: ${a.booklet.low_conf_pages.join(', ')}</div>` : '');
  const steps = `<details ${running(a.state) ? 'open' : ''}><summary>${T('خطوات العمل (محفوظة خطوة بخطوة)', 'Work steps (saved step by step)')}</summary><div class="log">${hist.map(esc).join('\n') || T('في الطابور…', 'Queued…')}</div></details>`;
  if (!m) return top + `<div class="card">${running(a.state) ? `<div class="row"><span class="spin"></span> ${T('وكيل التحليل يقرأ الكراسة ويستخرج الشروط…', 'The analysis agent is reading the booklet and extracting conditions…')} <a href="#/agents">${T('شاهد مباشرة', 'watch live')}</a></div>` : ''}${steps}
    ${a.state === 'failed' && !a.superseded ? `<div class="alert amber">${ic('info')}<div>${T('التحليل ده ماكملش، و<b>ماتخصمش من رصيد باقتكم</b>. غالبًا السبب انقطاع مؤقت في الاتصال بخدمة الذكاء الاصطناعي. جرّبوا تاني:', 'This analysis did not finish and <b>did not count against your plan</b>. The usual cause is a temporary connection problem with the AI service. Try again:')}</div></div>
      <div style="margin:10px 0">${btn(T('أعد التحليل الآن', 'Analyse again now'), 'analyze', { perm: 'analyze', cls: 'gold', icon: 'refresh', data: `data-id="${t.id}"` })}</div>` : ''}
    ${a.state === 'waiting_booklet' ? `<p><a href="#/tender/${t.id}">${T('ارفعوا الكراسة من صفحة المناقصة', 'Upload the booklet on the tender page')}</a> ${T('ثم أعيدوا التحليل — لم يُحتسب هذا التحليل من باقتكم.', 'then analyse again — this attempt did not count against your plan.')}</p>` : ''}</div>`;
  const res = Object.fromEntries((a.results || []).map((r) => [r.cond_id, r]));
  const sug = a.suggestions || {};
  const rows = a.conds.map((c) => { const r = res[c.id] || {}; const s = sug[c.id]; return `<tr class="${c.knockout ? 'ko' : ''}"><td><b class="ltr">${esc(c.id)}</b>${c.knockout ? `<br><span class="chip red">${T('استبعادي', 'knock-out')}</span>` : ''}${c.mandatory ? '' : `<br><span class="tiny">${T('اختياري', 'optional')}</span>`}</td>
    <td dir="auto">${esc(c.text)}<br><span class="tiny">${T('ص', 'p.')} ${esc(c.page)}${c.section ? ` · ${T('بند', 'clause')} ${esc(c.section)}` : ''}${c.negation ? ` · ${T('صيغة نفي', 'negation')}` : ''}${c.from_table ? ` · ${T('من جدول', 'from a table')}` : ''}${c.low_confidence ? ` · <span style="color:var(--amber)">${esc(c.low_confidence_reason || T('قراءة غير مؤكدة', 'uncertain reading'))}</span>` : ''}</span></td>
    <td>${chip(r.status)}${r.manual ? `<br><span class="tiny">${T('تأكيد يدوي', 'manual')}</span>` : ''}</td>
    <td class="small">${(r.evidence || []).map((x) => esc(a.docs[x]?.title || x)).join('<br>') || '—'}</td><td class="small">${esc(r.reason || '')}${s && s.doc_ids.length ? `<br>${ic('cpu')} <i>${T('اقتراح الوكيل', 'Agent suggests')}: ${s.doc_ids.map((x) => esc(a.docs[x]?.title || x)).join(', ')} — ${esc(s.note)}</i>` : ''}</td>
    <td class="small">${esc(r.action || '')}${r.alternative ? `<br><span class="chip blue">${T('بديل للدراسة', 'alternative to consider')}</span>` : ''}${can('analyze') && r.status !== 'action' ? `<details><summary>${T('تأكيد يدوي', 'Confirm manually')}</summary><form data-form="override" data-a="${a.id}" data-c="${esc(c.id)}"><select name="status">${['met', 'partial', 'notmet', 'unproven'].map((x) => `<option value="${x}">${esc(S.statuses[x])}</option>`).join('')}</select><input name="note" placeholder="${T('السبب / المرجع', 'Reason / reference')}" required style="margin:6px 0"><button class="sm">${T('حفظ', 'Save')}</button></form></details>` : ''}</td></tr>`; }).join('');
  const WL = { fit: T('الملاءمة', 'fit'), compliance: T('الامتثال', 'compliance'), time: T('الوقت', 'time'), effort: T('الجهد', 'effort'), risk: T('المخاطر', 'risk') };
  return top + `<div class="alert ${m.blockers.length ? 'red' : 'green'}">${ic(m.blockers.length ? 'alert' : 'check')}<b>${esc(m.verdict)}</b>${m.blockers.length ? `: <span class="ltr">${m.blockers.map(esc).join(', ')}</span>` : ''}</div>
  <div class="grid g3" style="margin-bottom:16px"><div class="card kpi-card"><div class="ic">${ic('target')}</div><div class="small">${T('ملاءمة النشاط', 'Activity fit')}</div><div class="kpi">${m.fit}%</div></div>
    <div class="card kpi-card"><div class="ic">${ic('check')}</div><div class="small">${T('الامتثال المثبت', 'Proven compliance')}</div><div class="kpi">${m.met}<small> / ${m.total}</small></div><div class="tiny">${T('جزئي', 'partial')} ${m.partial} · ${T('غير محقق', 'not met')} ${m.notmet} · ${T('غير مثبت', 'not proven')} ${m.unproven} · ${T('إجراءات', 'steps')} ${m.actions}</div></div>
    <div class="card kpi-card goldy"><div class="ic">${ic('star')}</div><div class="small">${T('أولوية العمل', 'Work priority')}</div><div class="kpi">${m.priority}</div><div class="tiny">${Object.entries(m.weights).map(([k, w]) => `${WL[k]} ${Math.round(w * 100)}%×${Math.round(m.parts[k] * 100)}`).join(' + ')}</div></div></div>
  <p class="small">${T('لا «احتمال فوز». الحالة يحسمها الكود من مستنداتكم المؤكدة؛ الوكيل يستخرج الشروط ويقترح الأدلة فقط.', 'No “win probability”. Code decides each status from your confirmed documents; the agent only extracts conditions and suggests evidence.')}</p>
  <div class="row" style="margin:12px 0">${btn(T('مسودة عرض فني (عربي)', 'Technical offer draft (Arabic)'), 'draft', { perm: 'draft', icon: 'pen', data: `data-id="${a.id}" data-lang="ar"`, disabled: a.state !== 'done' || a.superseded })}
    ${btn(T('مسودة بالإنجليزية', 'Draft in English'), 'draft', { perm: 'draft', cls: 'sec', icon: 'pen', data: `data-id="${a.id}" data-lang="en"`, disabled: a.state !== 'done' || a.superseded })}
    <a class="btn sec" href="/api/analyses/${a.id}/matrix.csv?lang=${LANG}">${ic('download')}${T('مصفوفة الامتثال CSV', 'Compliance matrix CSV')}</a>${btn(T('إعادة التحليل', 'Re-analyse'), 'analyze', { perm: 'analyze', cls: 'ghost', icon: 'refresh', data: `data-id="${t.id}"` })}
    ${(a.drafts || []).map((d) => `<a href="#/draft/${d.id}">${d.lang === 'ar' ? T('مسودة عربية', 'Arabic draft') : T('مسودة إنجليزية', 'English draft')} ${running(d.state) ? stChip(d.state) : dChip(d.status)}</a>`).join(' ')}</div>
  <table><tr><th>#</th><th>${T('الشرط (نص الكراسة)', 'Condition (booklet text)')}</th><th>${T('الحالة', 'Status')}</th><th>${T('الدليل', 'Evidence')}</th><th>${T('السبب', 'Reason')}</th><th>${T('الإجراء', 'Action')}</th></tr>${rows}</table>${steps}`;
}
async function drafts() {
  const rows = await api('/api/drafts');
  return head(T('مناقصاتي', 'Opportunities')) + oppTabs('drafts') + `<table><tr><th>${T('المناقصة', 'Tender')}</th><th>${T('اللغة', 'Language')}</th><th>${T('الحالة', 'Status')}</th><th>${T('أُنشئت', 'Created')}</th></tr>
  ${rows.map((d) => `<tr><td><a href="#/draft/${d.id}">${esc(d.title)}</a></td><td>${d.lang === 'ar' ? 'عربي' : 'English'}</td><td>${running(d.state) ? stChip(d.state) : dChip(d.status)}</td><td class="small">${esc(d.created_at)}</td></tr>`).join('') || `<tr><td colspan="4" class="empty">${T('لا مسودات بعد', 'No drafts yet')}</td></tr>`}</table>`;
}
async function draftPage(id) {
  const d = await api(`/api/drafts/${id}`);
  poll(running(d.state));
  const rtl = d.lang === 'ar';
  const body = (d.sections || []).map((s) => `<h3>${esc(s.title)}</h3>${s.paragraphs.map((p) => `<p>${p.placeholder ? `<span class="placeholder">${esc(p.text)}</span>` : esc(p.text)} ${(p.doc_refs || []).map((x) => `<span class="tag" title="${esc(d.docs[x] || x)}">K: ${esc(d.docs[x] || x)}</span>`).join('')}${(p.cond_refs || []).map((x) => `<span class="tag">R-${esc(x)}</span>`).join('')}</p>`).join('')}`).join('');
  return `<div class="row" style="margin-bottom:6px"><a href="#/analysis/${d.analysis_id}">← ${T('التحليل', 'Analysis')}</a></div>` + head(T('مسودة العرض الفني', 'Technical offer draft'), esc(d.tender.title), running(d.state) ? stChip(d.state) : dChip(d.status))
  + (d.status === 'blocked' ? `<div class="alert red">${ic('alert')}${T('الحزمة غير جاهزة: شروط استبعادية غير محققة أو غير مثبتة', 'The package is not ready: knock-out conditions not met or not proven')} (<span class="ltr">${(d.blockers || []).map(esc).join(', ')}</span>).</div>` : '')
  + (d.status === 'needs_rereview' ? `<div class="alert amber">${ic('refresh')}${T('تغيرت الأدلة أو الكراسة بعد كتابة المسودة — أعيدوا توليدها من التحليل.', 'Evidence or the booklet changed after this draft — regenerate it from the analysis.')}</div>` : '')
  + (d.status === 'approved' ? `<div class="alert green">${ic('check')}${T(`اعتمدها ${esc(d.approved_by)} في ${esc(d.approved_at)}.`, `Approved by ${esc(d.approved_by)} on ${esc(d.approved_at)}.`)}</div>` : '')
  + `<div class="row" style="margin:12px 0">${btn(T('اعتماد', 'Approve'), 'approve', { perm: 'approve', icon: 'check', data: `data-id="${d.id}"`, disabled: d.status !== 'awaiting_approval' })}
    <a class="btn sec" href="/api/drafts/${d.id}/docx?kind=internal">${ic('download')}${T('Word — نسخة داخلية', 'Word — internal copy')}</a>${d.status === 'approved' && can('export_final') ? `<a class="btn gold" href="/api/drafts/${d.id}/docx?kind=final">${ic('download')}${T('Word — النسخة المقدمة', 'Word — submission copy')}</a>` : ''}
    <span class="small">${T('تصحيحات', 'Corrections')}: ${d.corrections}/1</span></div>
  ${running(d.state) ? `<div class="card"><div class="row"><span class="spin"></span> ${T('وكيل الكتابة ثم وكيل المراجعة يعملان…', 'The writer, then the reviewer, are working…')} <a href="#/agents">${T('شاهد مباشرة', 'watch live')}</a></div><div class="log">${(d.job?.history || []).map(esc).join('\n')}</div></div>` : `
  <div class="grid split"><div class="card" dir="${rtl ? 'rtl' : 'ltr'}" style="text-align:start">${body || `<div class="empty">${T('فارغة', 'Empty')}</div>`}</div>
  <div class="card"><h3>${ic('shield')} ${T('وكيل المراجعة', 'Review agent')}</h3>${(d.review || []).map((r) => `<div class="alert ${r.round === 1 ? 'amber' : 'red'}"><div><b>${T('جولة', 'Round')} ${r.round}: ${esc(r.kind)}</b><br><span class="small">${esc(r.where)} — ${esc(r.detail)}</span></div></div>`).join('') || `<div class="alert green">${ic('check')}${T('لا أخطاء: كل رقم ومرجع موجود في مستند مؤكد، وكل شرط إلزامي مغطى.', 'No errors: every number and reference is in a confirmed document, and every mandatory condition is covered.')}</div>`}
    <p class="small">${T('فحص بالكود (المراجع، الأرقام، التغطية) + مراجعة الوكيل للتناقضات. محاولة تصحيح واحدة، ثم يُحال الباقي إليكم كخانة «للتأكيد».', 'Code checks (references, numbers, coverage) plus the agent’s contradiction review. One correction attempt; anything left comes to you as “to confirm”.')}</p>
    <details><summary>${T('خطوات العمل', 'Work steps')}</summary><div class="log">${(d.job?.history || []).map(esc).join('\n')}</div></details></div></div>`}`;
}
async function tasks() {
  const rows = await api('/api/tasks');
  return head(T('مناقصاتي', 'Opportunities')) + oppTabs('tasks') + `<table><tr><th></th><th>${T('المهمة', 'Task')}</th><th>${T('المناقصة', 'Tender')}</th><th>${T('المسؤول', 'Owner')}</th><th>${T('الموعد', 'Due')}</th></tr>
  ${rows.map((k) => `<tr style="${k.done ? 'opacity:.5' : ''}"><td><input type="checkbox" data-change="taskDone" data-id="${k.id}" ${k.done ? 'checked' : ''}></td>
    <td>${esc(k.title)}${k.knockout ? ` <span class="chip red">${T('استبعادي', 'knock-out')}</span>` : ''}<br><span class="small">${esc(k.action || '')}</span></td><td><a href="#/analysis/${k.analysis_id}">${esc(k.tender || '')}</a></td><td>${esc(k.owner || '—')}</td><td>${esc(k.due || '—')}</td></tr>`).join('') || `<tr><td colspan="5" class="empty">${T('لا مهام', 'No tasks')}</td></tr>`}</table>`;
}

// ------------------------------------------------------------------ agents (live)
// Turns a technical model error into a sentence a company user can act on; the raw text stays under "details".
function friendlyErr(raw) {
  const txt = pk(raw || '');
  if (/تعذر الاتصال|انقطع|timed out|Connection|يرفض الطلبات|rate-limit|reach the model/i.test(txt))
    return T('انقطاع مؤقت في الاتصال بخدمة الذكاء الاصطناعي (مش مشكلة في بياناتكم).', 'A temporary connection problem with the AI service (not a problem with your data).');
  return txt;
}
const STEP_AGENT = { extract: 'analysis', sources: 'search', pages: 'search', web: 'search', rank: 'search', booklet: 'analysis', conditions: 'analysis', match: 'analysis', suggest: 'analysis', write: 'writer', review: 'review', finalize: 'review' };
const PURPOSE = { read_company_document: ['قراءة مستند شركة', 'Reading a company document'], read_tender_page: ['قراءة صفحة مناقصات رسمية', 'Reading an official tender page'], web_search_tenders: ['بحث في الويب الحكومي', 'Searching government websites'],
  rank_tenders: ['ترتيب المناقصات لشركتكم', 'Ranking tenders for you'], extract_booklet_conditions: ['استخراج شروط الكراسة', 'Extracting booklet conditions'], suggest_evidence: ['اقتراح الأدلة لكل شرط', 'Suggesting evidence per condition'],
  write_draft: ['كتابة المسودة', 'Writing the draft'], correct_draft: ['تصحيح المسودة', 'Correcting the draft'], review_draft: ['مراجعة المسودة', 'Reviewing the draft'] };
async function agents() {
  const ag = await api('/api/agents');
  const live = ag.active.filter((j) => j.state === 'running' || j.state === 'queued');
  const activeAgents = new Set(live.map((j) => STEP_AGENT[j.steps[j.step_index]]).filter(Boolean));
  poll(ag.active.length > 0, 2500);
  const byKey = Object.fromEntries(ag.agents.map((a) => [a.key, a]));
  return head(T('الوكلاء الأربعة', 'The four agents'), T('كل ما يفعله الوكلاء لشركتكم، مباشرة وخطوة بخطوة', 'Everything the agents do for your company, live and step by step'),
    `<span class="pill"><span class="dot ${ag.active.length ? 'on' : ''}"></span>${ag.active.length ? T(`${ag.active.length} عمل جارٍ`, `${ag.active.length} job(s) running`) : T('في انتظار عمل', 'Idle')}</span>`)
  + (ag.enabled ? '' : `<div class="alert amber">${ic('alert')}${T('الوكلاء معطلون: لا يوجد OPENAI_API_KEY في ملف .env. الرفع والإدخال اليدوي والمصادر والمطابقة بالكود تعمل.', 'Agents are off: no OPENAI_API_KEY in .env. Uploads, manual entry, sources and code matching still work.')}</div>`)
  + `<div class="card"><div class="flow">${['search', 'analysis', 'writer', 'review'].map((k) => `<div class="node ${activeAgents.has(k) ? 'active' : ''}"><div class="bubble">${ic(AG_ICON[k], 's30')}</div><b>${esc(byKey[k].name)}</b><div class="small">${activeAgents.has(k) ? `<span class="spin" style="width:11px;height:11px"></span> ${T('يعمل الآن', 'working now')}` : `${byKey[k].totals?.calls || 0} ${T('مهمة', 'tasks')}`}</div></div>`).join('')}</div>
    ${live.map((j) => `<div class="small" style="text-align:center">${ic('activity')} ${esc(j.kind)} → <b>${esc(j.steps[j.step_index])}</b> (${j.step_index + 1}/${j.steps.length})</div>`).join('')}</div>
  <div class="grid g2" style="margin-bottom:16px">${ag.agents.map((a) => `<div class="card agent-card"><div class="head"><span class="av">${ic(AG_ICON[a.key], 's24')}</span><div><b>${esc(a.name)}</b>${activeAgents.has(a.key) ? ` <span class="chip blue">${T('يعمل', 'working')}</span>` : ''}</div></div>
    <p style="margin:0 0 6px">${esc(a.role)}</p><div class="small">${ic('shield')} ${esc(a.limits)}</div>
    <div class="stats"><div><b>${a.totals?.calls || 0}</b>${T('مهمة لشركتكم', 'tasks for you')}</div>${a.totals?.shared_calls ? `<div><b>${a.totals.shared_calls}</b>${T('قراءة مشتركة للمصادر', 'shared source reads')}</div>` : ''}<div><b>${a.totals?.errors || 0}</b>${T('أخطاء لم تُحل', 'unresolved errors')}</div><div><b class="small" style="font-size:13px">${esc(a.totals?.last || '—')}</b>${T('آخر عمل', 'last active')}</div></div></div>`).join('')}</div>
  <div class="card"><h3>${T('سجل أعمال الوكلاء لشركتكم', 'Agent activity for your company')}</h3><div class="timeline">${ag.runs.map((r) => `<div class="it ${r.status === 'error' ? 'err' : ''}"><span class="av">${ic(AG_ICON[r.agent])}</span>
    <div><b>${PURPOSE[r.purpose] ? T(...PURPOSE[r.purpose]) : esc(r.purpose)}</b> <span class="tiny">· ${esc(byKey[r.agent]?.name || r.agent)}</span><div class="small">${esc(r.input_summary)}</div>
      ${r.status === 'error' ? `<div class="small" style="color:var(${r.resolved ? '--amber' : '--red'})">${esc(friendlyErr(r.error))} ${r.resolved ? T('— اتحلت: الوكيل نجح في نفس المهمة بعدها.', '— resolved: the agent did the same job successfully afterwards.') : T('— الوكيل بيعيد المحاولة لوحده، ولو فضلت فاشلة اضغطوا «إعادة» من صفحة العملية نفسها.', '— the agent retries by itself; if it still fails, press “retry” on that page.')}</div><details><summary class="tiny">${T('التفاصيل التقنية', 'Technical details')}</summary><div class="tiny ltr">${esc(r.error)}</div></details>` : `<details><summary>${T('النتيجة', 'Result')}</summary><pre class="json">${esc(r.output_summary)}</pre></details>`}</div>
    <div class="tiny" style="text-align:end">${esc(r.at)}<br>${(r.ms / 1000).toFixed(1)} ${T('ث', 's')}</div></div>`).join('') || `<div class="empty">${T('لم يعمل أي وكيل بعد', 'No agent has run yet')}</div>`}</div></div>`;
}

// ------------------------------------------------------------------ team & plan
async function account(id, page) {
  const tab = page === 'team' ? 'team' : 'plan';
  const tabs = `<div class="tabs"><a href="#/plan" class="${tab === 'plan' ? 'on' : ''}">${ic('card')}${T('الباقة والاستهلاك', 'Plan & usage')}</a><a href="#/team" class="${tab === 'team' ? 'on' : ''}">${ic('users')}${T('الفريق', 'Team')}</a></div>`;
  if (tab === 'team') {
    const users = await api('/api/users');
    return head(T('الفريق والباقة', 'Team & plan')) + tabs + `<table><tr><th>${T('الاسم', 'Name')}</th><th>${T('البريد', 'Email')}</th><th>${T('الدور', 'Role')}</th></tr>${users.map((u) => `<tr><td>${esc(u.name)}</td><td class="ltr">${esc(u.email)}</td><td><span class="chip blue">${esc(S.roles[u.role])}</span></td></tr>`).join('')}</table>
    <div class="card"><h3>${T('إضافة مستخدم لشركتكم', 'Add a user to your company')}</h3><form data-form="addUser" class="row"><input name="name" placeholder="${T('الاسم', 'Name')}" required><input name="email" type="email" placeholder="${T('البريد', 'Email')}" required>
      <input name="password" type="password" placeholder="${T('كلمة مرور مؤقتة (8+)', 'Temporary password (8+)')}" minlength="8" required><select name="role">${Object.entries(S.roles).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join('')}</select>${btn(T('إضافة', 'Add'), '', { perm: 'manage_users' })}</form>
      <p class="small" style="margin-top:10px">${T('مدير الحساب: كل شيء · موظف عطاءات: رفع وتحليل ومسودات · معتمد: الاعتماد وتصدير النسخة المقدمة · مشاهد: قراءة فقط.', 'Admin: everything · Bid officer: upload, analyse, draft · Approver: approve and export the submission copy · Viewer: read only.')}</p></div>
    <div class="card"><h3>${T('إغلاق الحساب', 'Close the account')}</h3><p class="small">${T('يحذف مستندات الشركة وتحليلاتها ومسوداتها ومستخدميها وملفاتها نهائيًا.', 'Permanently deletes the company’s documents, analyses, drafts, users and files.')}</p><form data-form="close" class="row"><input name="password" type="password" placeholder="${T('كلمة المرور للتأكيد', 'Password to confirm')}" required>${btn(T('إغلاق الحساب نهائيًا', 'Close account permanently'), '', { perm: 'delete', cls: 'warn' })}</form></div>`;
  }
  const b = await api('/api/billing');
  const u = b.usage;
  const RS = { open: [T('قيد المراجعة', 'Pending'), 'amber'], done: [T('مفعّل', 'Activated'), 'green'] };
  return head(T('الفريق والباقة', 'Team & plan')) + tabs + `<div class="grid split" style="margin-bottom:22px"><div class="card"><div class="row between"><div><div class="tiny">${T('الباقة الحالية', 'Current plan')}</div><h2 style="margin:0">${esc(u.plan_name)}</h2></div><span class="chip gold">${ic('crown')}${u.plan === 'trial' ? T(`حتى ${esc(u.plan_ends || '')}`, `until ${esc(u.plan_ends || '')}`) : T('شهريًا', 'monthly')}</span></div>
    ${u.expired ? `<div class="alert red">${ic('alert')}${T('انتهت التجربة المجانية — البحث والتنبيهات مستمرة، والتحليل والمسودات تحتاج باقة.', 'Your trial has ended — search and alerts continue; analyses and drafts need a plan.')}</div>` : ''}
    <div style="margin-top:14px">${meter(u)}</div><p class="tiny" style="margin-top:12px">${T(`تُحسب الفترة من ${esc(u.since)}. تحليل لم تُقرأ كراسته (بانتظار الكراسة أو فشل) لا يُحتسب.`, `Counted from ${esc(u.since)}. An analysis whose booklet was never read (waiting or failed) does not count.`)}</p></div>
    <div class="card"><h3>${T('تحتاجون تحليلات أكثر هذا الشهر؟', 'Need more analyses this month?')}</h3><p class="small">${T(`باقة إضافية: ${S.extra_pack.analyses} تحليلات بـ ${num(S.extra_pack.price_egp)} ج.م، تضاف لباقتكم الحالية.`, `Extra pack: ${S.extra_pack.analyses} analyses for EGP ${num(S.extra_pack.price_egp)}, added to your current plan.`)}</p>
      ${btn(T('اطلب باقة إضافية', 'Request an extra pack'), 'reqPack', { perm: 'billing', cls: 'sec', icon: 'zap' })}
      <h3 style="margin-top:20px">${T('طلباتكم', 'Your requests')}</h3>${b.requests.map((r) => `<div class="row small" style="padding:3px 0"><span class="chip ${RS[r.status]?.[1] || ''}">${RS[r.status]?.[0] || esc(r.status)}</span>${r.kind === 'pack' ? T('باقة إضافية', 'Extra pack') : esc(S.plans[r.plan]?.name || r.plan)} · ${esc(r.created_at)}</div>`).join('') || `<div class="small">${T('لا طلبات', 'No requests')}</div>`}
      <p class="tiny" style="margin-top:10px">${T('الدفع الإلكتروني (Paymob / Fawry) قادم؛ الآن نتواصل معكم لإتمام الاشتراك ثم نفعّله.', 'Online payment (Paymob / Fawry) is coming; for now we contact you to complete the subscription, then activate it.')}</p></div></div>
  ${plansHtml('app')}`;
}

// ------------------------------------------------------------------ activity
async function activity() {
  const [notes, jobs, log] = await Promise.all([api('/api/notifications'), api('/api/jobs'), api('/api/audit')]);
  poll(jobs.some((j) => running(j.state)), 3000);
  const K = { doc_extract: T('قراءة مستند', 'Reading a document'), search: T('بحث', 'Search'), analysis: T('تحليل', 'Analysis'), draft: T('مسودة', 'Draft') };
  return head(T('النشاط والتنبيهات', 'Activity & alerts'), T('التنبيهات، الأعمال الجارية، وسجل التدقيق', 'Alerts, running jobs and the audit trail'))
  + `<div class="grid g2"><div class="card"><h3>${T('التنبيهات', 'Alerts')}</h3>${notes.slice(0, 30).map(note).join('') || `<div class="empty">${T('لا تنبيهات', 'No alerts')}</div>`}</div>
  <div><div class="card"><h3>${T('الأعمال (طابور يتحمل إعادة التشغيل)', 'Jobs (a queue that survives restarts)')}</h3>${jobs.slice(0, 15).map((j) => `<div style="padding:8px 0;border-bottom:1px solid var(--line-2)"><div class="row between"><b>${K[j.kind] || j.kind}</b>${stChip(j.state)}</div>
      <div class="tiny">${j.steps.map((s, i) => (i < j.step_index ? `✓ ${s}` : i === j.step_index && j.state !== 'done' ? `<b>▶ ${s}</b>` : s)).join(' → ')}</div><div class="tiny">${esc((j.history || []).slice(-1)[0] || '')}</div></div>`).join('') || `<div class="empty">—</div>`}</div>
    <div class="card"><h3>${T('أحداث الأمان', 'Security events')}</h3>${log.security.map((s) => `<div class="small">${esc(s.at)} · ${s.kind === 'cross-tenant' ? T('محاولة وصول لبيانات شركة أخرى', 'Attempt to reach another company’s data') : T('نص يشبه تعليمات داخل مستند', 'Instruction-like text inside a document')} · ${esc(s.detail)}</div>`).join('') || `<div class="small">${T('لا أحداث', 'None')}</div>`}</div></div></div>
  <h2 style="margin-top:10px">${T('سجل التدقيق', 'Audit trail')}</h2><table><tr><th>${T('الوقت', 'Time')}</th><th>${T('من', 'Who')}</th><th>${T('العملية', 'Action')}</th><th>${T('التفاصيل', 'Details')}</th></tr>${log.audit.map((x) => `<tr><td class="small">${esc(x.at)}</td><td>${esc(x.actor)}</td><td>${esc(x.action)}</td><td class="small">${esc(x.detail)}</td></tr>`).join('')}</table>`;
}

// ------------------------------------------------------------------ platform owner console (ADMIN_KEY)
const adminKey = () => sessionStorage.getItem('adminKey') || '';
async function adminPage() {
  const frame = (inner) => `<div class="auth-wrap"><div class="top">${brand()}<div class="row">${langBtn()}<a class="btn sec sm" style="background:transparent;color:#fff;border-color:rgba(255,255,255,.25)" href="#/">${T('الموقع', 'Website')}</a></div></div><div class="body" style="max-width:1240px">${inner}</div></div>`;
  const keyForm = (err = '') => frame(`<h1>${T('لوحة المنصة', 'Platform console')}</h1><div class="card" style="max-width:480px"><p class="small">${T('للمنصة فقط: التكلفة لكل شركة ولكل وكيل، والباقات، والمصادر. المفتاح هو ADMIN_KEY في ملف .env.', 'Platform only: cost per company and per agent, plans and sources. The key is ADMIN_KEY in .env.')}</p>
    ${err ? `<div class="alert red">${ic('alert')}${esc(err)}</div>` : ''}<form data-form="adminKey"><label>${T('مفتاح الإدارة', 'Admin key')}</label><input name="key" type="password" class="w100" required><button style="margin-top:14px">${ic('key')}${T('دخول', 'Enter')}</button></form></div>`);
  if (!adminKey()) return keyForm();
  let o;
  try { o = await api('/api/admin/overview', { headers: { 'X-Admin-Key': adminKey() } }); } catch (e) { sessionStorage.removeItem('adminKey'); return keyForm(e.message); }
  const usd = (v) => (v || v === 0 ? `$${Number(v).toFixed(v < 1 ? 4 : 2)}` : '—');
  const tok = (a) => num((a?.tin || 0) + (a?.tout || 0));
  const AG = ['search', 'analysis', 'writer', 'review'];
  const coCost = (ags) => Object.values(ags).reduce((s, a) => s + (a.cost || 0), 0);
  const tot = o.totals || {};
  return frame(`<div class="page-head"><div><h1>${T('لوحة المنصة', 'Platform console')}</h1><p style="color:#b8c5e3">${T('ما لا تراه الشركات: الرموز والتكلفة لكل وكيل ولكل شركة', 'What companies never see: tokens and cost per agent and per company')}</p></div>
    <div class="row"><button class="gold" data-act="adminRefresh">${ic('refresh')}${T('تحديث المصادر الآن', 'Refresh sources now')}</button><button class="sec" data-act="adminOut">${ic('logout', 'flip')}${T('خروج', 'Leave')}</button></div></div>
  ${o.prices_set ? '' : `<div class="alert amber">${ic('info')}${T('ضعوا PRICE_INPUT_PER_M و PRICE_OUTPUT_PER_M في .env لعرض التكلفة بالدولار؛ الآن تُعرض الرموز فقط.', 'Set PRICE_INPUT_PER_M and PRICE_OUTPUT_PER_M in .env to show dollar cost; tokens only for now.')}</div>`}
  <div class="grid g4" style="margin-bottom:16px"><div class="card kpi-card"><div class="ic">${ic('building')}</div><div class="small">${T('شركات نشطة', 'Active companies')}</div><div class="kpi">${o.companies.length}</div></div>
    <div class="card kpi-card"><div class="ic">${ic('cpu')}</div><div class="small">${T('استدعاءات النموذج', 'Model calls')}</div><div class="kpi">${num(tot.calls)}</div><div class="tiny">${num((tot.tin || 0) + (tot.tout || 0))} ${T('رمز', 'tokens')}</div></div>
    <div class="card kpi-card goldy"><div class="ic">${ic('card')}</div><div class="small">${T('إجمالي التكلفة', 'Total cost')}</div><div class="kpi">${usd(tot.cost)}</div></div>
    <div class="card kpi-card"><div class="ic">${ic('layers')}</div><div class="small">${T('متوسط تكلفة التحليل', 'Average cost per analysis')}</div><div class="kpi">${usd(o.per_analysis?.cost)}</div><div class="tiny">${num(Math.round(o.per_analysis?.tokens || 0))} ${T('رمز', 'tokens')} · ${o.per_analysis?.n || 0} ${T('تحليل', 'analyses')}</div></div></div>
  <h2 style="color:var(--text)">${T('الشركات', 'Companies')}</h2><table><tr><th>${T('الشركة', 'Company')}</th><th>${T('الباقة والاستهلاك', 'Plan & usage')}</th>${AG.map((k) => `<th>${esc(S.agents[k].name)}</th>`).join('')}<th>${T('التكلفة', 'Cost')}</th><th>${T('تفعيل باقة', 'Activate plan')}</th></tr>
  ${o.companies.map((c) => `<tr><td><b>${esc(c.legal_name)}</b><div class="tiny">${esc(c.created_at)} · ${c.users} ${T('مستخدم', 'users')}</div></td><td><span class="chip gold">${esc(c.usage.plan_name)}</span><div class="tiny">${T('تحليلات', 'analyses')} ${c.usage.analyses.used}/${lim(c.usage.analyses)} · ${T('مسودات', 'drafts')} ${c.usage.drafts.used}/${lim(c.usage.drafts)}</div></td>
    ${AG.map((k) => `<td class="small">${c.agents[k] ? `${c.agents[k].calls} × · ${tok(c.agents[k])}<br>${usd(c.agents[k].cost)}` : '—'}</td>`).join('')}<td><b>${usd(coCost(c.agents))}</b></td>
    <td><form data-form="adminPlan" data-id="${c.id}" class="row" style="flex-wrap:nowrap"><select name="plan">${Object.entries(S.plans).map(([k, p]) => `<option value="${k}" ${c.usage.plan === k ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}</select><input name="extra" type="number" min="0" placeholder="+${T('تحليلات', 'analyses')}" style="width:96px"><button class="sm">${T('حفظ', 'Save')}</button></form></td></tr>`).join('') || `<tr><td colspan="8" class="empty">${T('لا شركات بعد', 'No companies yet')}</td></tr>`}</table>
  <div class="grid g2"><div class="card"><h3>${T('عمل مشترك للمنصة (قراءة المصادر)', 'Shared platform work (reading sources)')}</h3>${Object.entries(o.platform).map(([k, a]) => `<div class="row between small"><span>${esc(S.agents[k]?.name || k)}</span><span>${a.calls} × · ${tok(a)} · ${usd(a.cost)}</span></div>`).join('') || `<div class="small">—</div>`}</div>
    <div class="card"><h3>${T('طلبات الترقية', 'Upgrade requests')}</h3>${o.requests.map((r) => `<div class="row small" style="padding:3px 0"><span class="chip ${r.status === 'open' ? 'amber' : 'green'}">${esc(r.status)}</span><b>${esc(r.legal_name)}</b> → ${r.kind === 'pack' ? T('باقة إضافية', 'extra pack') : esc(S.plans[r.plan]?.name || r.plan)} · ${esc(r.requested_by)} · ${esc(r.created_at)}</div>`).join('') || `<div class="small">${T('لا طلبات', 'No requests')}</div>`}</div></div>
  <h2 style="color:var(--text)">${T('المصادر وصفحات المراقبة', 'Sources and watched pages')}</h2><table><tr><th>${T('المصدر', 'Source')}</th><th>${T('النوع', 'Kind')}</th><th>${T('آخر نجاح', 'Last success')}</th><th>${T('إعلانات', 'Notices')}</th><th>${T('أضافه', 'Added by')}</th></tr>
  ${o.sources.map((s) => `<tr><td><b>${esc(s.name)}</b><div class="tiny ltr">${esc(s.url)}</div></td><td>${esc(s.kind)}</td><td class="small">${esc(s.last_ok || '—')}${s.error ? ` <span class="chip red">${T('خطأ', 'error')}</span>` : ''}</td><td>${s.last_count ?? '—'}</td><td class="small">${esc(s.added_by || '—')}</td></tr>`).join('')}</table>
  <div class="card"><h3>${T('إضافة صفحة مناقصات رسمية للمراقبة', 'Add an official tender page to watch')}</h3><form data-form="adminPage" class="row"><input name="url" placeholder="https://….gov.eg/tenders" required style="min-width:320px" class="ltr"><input name="name" placeholder="${T('اسم الجهة', 'Authority name')}" required><button>${ic('eye')}${T('إضافة', 'Add')}</button></form>
    <p class="tiny" style="margin-top:8px">${T('تُقرأ فقط إن سمح robots.txt، ويُستدعى الوكيل فقط عند تغيّر نص الصفحة.', 'Read only where robots.txt allows; the agent is called only when the page text changes.')}</p></div>`);
}

// ------------------------------------------------------------------ events
function modal(html) { $('#modal').innerHTML = html ? `<div class="box">${html}</div>` : ''; }
function upgradeModal(msg) {
  modal(`<div class="ic">${ic('crown', 's24')}</div><h2>${T('وصلتم لحد باقتكم', 'You have reached your plan’s limit')}</h2><p class="muted">${esc(msg)}</p>
    <div class="row" style="margin-top:18px"><a class="btn gold" href="#/plan" data-act="closeModal">${T('عرض الباقات', 'See plans')}</a><button class="sec" data-act="closeModal">${T('لاحقًا', 'Later')}</button></div>`);
}
async function act(fn, ok) {
  try { const r = await fn(); if (ok) toast(typeof ok === 'function' ? ok(r) : ok); await render(); return r; }
  catch (e) { if (e.upgrade) upgradeModal(e.message); else toast(e.message, true); return null; }
}
async function uploadFile(input, type, slot = '') {
  const f = input?.files?.[0];
  if (!f) { toast(T('اختر ملفًا أولًا', 'Choose a file first'), true); return null; }
  const fd = new FormData(); fd.append('file', f); fd.append('type', type); fd.append('slot', slot);
  return act(() => api('/api/documents', { method: 'POST', body: fd }), T('رُفع المستند — وكيل التحليل يقرؤه الآن', 'Uploaded — the analysis agent is reading it now'));
}
const adminApi = (path, json) => api(path, { json, headers: { 'X-Admin-Key': adminKey() } });
const ACTIONS = {
  lang: () => { LANG = LANG === 'ar' ? 'en' : 'ar'; localStorage.setItem('lang', LANG); applyLang(); render(); },
  closeModal: () => modal(''),
  logout: async () => { await api('/api/logout', { method: 'POST' }); ME = null; location.hash = '#/'; render(); },
  wizBack: () => { readWizard(); wiz.step -= 1; render(); },
  upload: () => uploadFile($('#fileIn'), $('#typeIn').value),
  neverSend: (el) => act(() => api(`/api/documents/${el.dataset.id}/never_send`, { json: { on: el.dataset.on === '1' } }), (r) => T(`تم — تغيرت ${r.changed} حالة`, `Done — ${r.changed} status(es) changed`)),
  supersede: (el) => confirm(T('تعليم المستند كمستبدل (لحسم تعارض)؟', 'Mark this document as superseded (to resolve a conflict)?')) && act(() => api(`/api/documents/${el.dataset.id}/supersede`, { method: 'POST' }), T('تم', 'Done')),
  deleteDoc: (el) => confirm(T('حذف المستند نهائيًا؟ تُعاد مطابقة الشروط المرتبطة.', 'Delete this document permanently? Linked conditions are matched again.')) && act(() => api(`/api/documents/${el.dataset.id}`, { method: 'DELETE' }), (r) => T(`حُذف — تغيرت ${r.changed} حالة`, `Deleted — ${r.changed} status(es) changed`)),
  search: () => act(() => api('/api/search', { json: { force: true } }), T('بدأ وكيل البحث', 'The search agent started')).then((r) => { if (r) location.hash = '#/opportunities'; }),
  uploadBooklet: (el) => { const f = $('#bookletIn')?.files?.[0]; if (!f) return toast(T('اختر ملف PDF', 'Choose a PDF'), true); const fd = new FormData(); fd.append('file', f); return act(() => api(`/api/tenders/${el.dataset.id}/booklet`, { method: 'POST', body: fd }), T('رُفعت الكراسة', 'Booklet uploaded')); },
  analyze: (el) => act(() => api(`/api/tenders/${el.dataset.id}/analyze`, { method: 'POST' })).then((r) => { if (r) location.hash = `#/analysis/${r.id}`; }),
  draft: (el) => act(() => api(`/api/analyses/${el.dataset.id}/draft`, { json: { lang: el.dataset.lang } })).then((r) => { if (r) location.hash = `#/draft/${r.id}`; }),
  approve: (el) => act(() => api(`/api/drafts/${el.dataset.id}/approve`, { method: 'POST' }), T('اعتُمدت النسخة النهائية', 'The final version is approved')),
  reqPlan: (el) => act(() => api('/api/billing/request', { json: { kind: 'plan', plan: el.dataset.plan } }), (r) => (r.already ? T('طلبكم مسجل من قبل — سنتواصل معكم', 'Already requested — we will contact you') : T('استلمنا طلب الترقية — سنتواصل معكم', 'Upgrade request received — we will contact you'))),
  reqPack: () => act(() => api('/api/billing/request', { json: { kind: 'pack' } }), T('استلمنا طلب الباقة الإضافية', 'Extra pack request received')),
  adminOut: () => { sessionStorage.removeItem('adminKey'); render(); },
  adminRefresh: () => act(() => adminApi('/api/admin/refresh', {}), (r) => T(`أضيف ${r.queued} تحديث للطابور`, `${r.queued} refresh job(s) queued`)),
};
function readWizard() {
  const form = $('[data-form="wizard"]'); if (!form) return;
  const f = new FormData(form), d = wiz.data;
  for (const k of ['legal_name', 'cr_number', 'entity_type', 'parent_group', 'admin_name', 'email', 'password', 'max_project_egp']) if (f.has(k)) d[k] = f.get(k);
  if (f.has('capabilities')) d.capabilities = f.get('capabilities').split('\n').map((s) => s.trim()).filter(Boolean);
  for (const k of ({ 1: ['sectors', 'regions', 'excluded_regions'], 2: ['never_send'] }[wiz.step] || [])) d[k] = f.getAll(k);
  if (wiz.step === 2) d.data_policy_accepted = f.has('data_policy_accepted');
}
const FORMS = {
  login: (f) => act(() => api('/api/login', { json: { email: f.get('email'), password: f.get('password') } })).then((r) => { if (r) { ME = null; location.hash = '#/home'; } }),
  wizard: async () => {
    readWizard();
    if (wiz.step === 1 && !wiz.data.sectors.length) return toast(T('اختر قطاعًا واحدًا على الأقل', 'Choose at least one sector'), true);
    if (wiz.step < 2) { wiz.step += 1; return render(); }
    const d = { ...wiz.data, max_project_egp: wiz.data.max_project_egp ? Number(wiz.data.max_project_egp) : null };
    try { await api('/api/register', { json: d }); } catch (e) { return toast(e.message, true); }
    wiz.step = 3; ME = null; toast(T('أُنشئ حساب الشركة — ارفعوا المستندات المطلوبة', 'Company account created — upload the required documents')); location.hash = '#/onboarding'; render();
  },
  company: (f) => act(() => api('/api/company', { method: 'PATCH', json: { sectors: f.getAll('sectors'), regions: f.getAll('regions'), capabilities: f.get('capabilities').split('\n').map((s) => s.trim()).filter(Boolean) } }), T('حُفظ — ستُرتب المناقصات من جديد', 'Saved — tenders will be ranked again')),
  confirm: (f, form) => {
    const type = f.get('type'), fields = {};
    for (const [k, , , t] of FIELDS[type] || []) { const v = f.get('f_' + k); if (v !== null && v !== '') fields[k] = t === 'number' ? Number(v) : v; }
    return act(() => api(`/api/documents/${form.dataset.id}/confirm`, { json: { title: f.get('title'), type, entity: f.get('entity'), fields } }),
      (r) => (r.changed ? T(`أُكدت — تغيرت حالة ${r.changed} شرط في تحليلاتكم`, `Confirmed — ${r.changed} condition(s) changed in your analyses`) : T('أُكدت البيانات', 'Data confirmed'))).then((r) => { if (r) location.hash = ME?.onboarding?.ready ? '#/company' : '#/onboarding'; });
  },
  override: (f, form) => act(() => api(`/api/analyses/${form.dataset.a}/override`, { json: { cond_id: form.dataset.c, status: f.get('status'), note: f.get('note') } }), T('سُجل التأكيد اليدوي', 'Manual confirmation saved')),
  addUser: (f) => act(() => api('/api/users', { json: { name: f.get('name'), email: f.get('email'), password: f.get('password'), role: f.get('role') } }), T('أضيف المستخدم', 'User added')),
  close: (f) => confirm(T('إغلاق الحساب وحذف كل بياناته نهائيًا؟', 'Close the account and delete all its data permanently?')) && act(() => api('/api/company/close', { json: { password: f.get('password') } }), T('أُغلق الحساب', 'Account closed')).then(() => { ME = null; location.hash = '#/'; }),
  adminKey: (f) => { sessionStorage.setItem('adminKey', f.get('key')); render(); },
  adminPlan: (f, form) => act(() => adminApi('/api/admin/plan', { company_id: form.dataset.id, plan: f.get('plan'), extra_analyses: Number(f.get('extra') || 0) }), T('فُعّلت الباقة', 'Plan activated')),
  adminPage: (f) => act(() => adminApi('/api/admin/pages', { url: f.get('url'), name: f.get('name') }), (r) => (r.added ? T('أضيفت الصفحة للمراقبة', 'Page added to the watch list') : T('الصفحة مراقبة من قبل', 'Already watched'))),
};
const CHANGES = {
  slotFile: (el) => uploadFile(el, el.dataset.type, el.dataset.type),
  taskDone: (el) => act(() => api(`/api/tasks/${el.dataset.id}`, { json: { on: el.checked } })),
  docType: (el) => { $('#docFields').innerHTML = fieldInputs(el.value, {}); },
};
document.addEventListener('click', (e) => { const el = e.target.closest('[data-act]'); if (el && !el.disabled && ACTIONS[el.dataset.act]) { if (el.tagName !== 'A') e.preventDefault(); ACTIONS[el.dataset.act](el); } });
document.addEventListener('change', (e) => { const el = e.target.closest('[data-change]'); if (el && CHANGES[el.dataset.change]) CHANGES[el.dataset.change](el); });
document.addEventListener('input', (e) => {
  if (e.target.dataset.input !== 'filter') return;
  const q = e.target.value.trim().toLowerCase();
  document.querySelectorAll('#oppList .opp').forEach((o) => { o.style.display = !q || o.dataset.text.includes(q) ? '' : 'none'; });
});
document.addEventListener('submit', (e) => { const form = e.target.closest('[data-form]'); if (!form) return; e.preventDefault(); FORMS[form.dataset.form]?.(new FormData(form), form); });
window.addEventListener('hashchange', () => { const h = location.hash; if (/^#[a-z]+$/.test(h) && document.getElementById(h.slice(1))) return; window.scrollTo(0, 0); render(); });
render();
