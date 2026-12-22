/* ==========================================================================
   造境台 · 本地 3D 游戏工坊 前端逻辑
   原生 JS，无外部依赖；所有用户数据均通过 textContent / 属性安全渲染。
   ========================================================================== */
(function () {
  'use strict';

  /* ------------------------------------------------------------------------
     基础工具
     ------------------------------------------------------------------------ */

  const SVG_NS = 'http://www.w3.org/2000/svg';
  const BASE = (function () {
    try {
      const src = (document.currentScript && document.currentScript.src) || location.href;
      return new URL('.', src).href;
    } catch (e) {
      return location.origin + '/static/';
    }
  })();

  function asset(name) {
    return BASE + 'assets/' + name;
  }

  function deepCopy(obj) {
    return JSON.parse(JSON.stringify(obj));
  }

  function clamp(v, lo, hi) {
    return Math.min(hi, Math.max(lo, v));
  }

  function numOr(v, d) {
    if (v === null || v === undefined || v === '') return d;
    const n = Number(v);
    return isFinite(n) ? n : d;
  }

  function fmtNum(v, maxDec) {
    const n = Number(v);
    if (!isFinite(n)) return '—';
    let s = n.toFixed(maxDec == null ? 4 : maxDec);
    if (s.indexOf('.') >= 0) s = s.replace(/0+$/, '').replace(/\.$/, '');
    if (s === '-0') s = '0';
    return s;
  }

  function truncate(str, n) {
    const s = String(str == null ? '' : str);
    return s.length > n ? s.slice(0, n - 1) + '…' : s;
  }

  function fmtTime(s) {
    if (!s) return '—';
    const str = String(s);
    const d = new Date(str);
    if (isNaN(d.getTime())) return str;
    const pad = function (n) { return String(n).padStart(2, '0'); };
    return (d.getMonth() + 1) + '-' + pad(d.getDate()) + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes());
  }

  function fmtInputNum(v) {
    return v === null || v === undefined ? '' : String(v);
  }

  function cssEscape(s) {
    if (window.CSS && typeof window.CSS.escape === 'function') return window.CSS.escape(String(s));
    return String(s).replace(/["\\\]]/g, '\\$&');
  }

  function withQuery(url, key, val) {
    const u = String(url || '');
    return u + (u.indexOf('?') >= 0 ? '&' : '?') + encodeURIComponent(key) + '=' + encodeURIComponent(val);
  }

  /* ------------------------------------------------------------------------
     DOM 构造（安全：不拼接 HTML）
     ------------------------------------------------------------------------ */

  function applyProps(el, props) {
    if (!props) return;
    for (const k of Object.keys(props)) {
      const v = props[k];
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') {
        el.className = v;
      } else if (k === 'dataset') {
        for (const dk of Object.keys(v)) el.dataset[dk] = v[dk];
      } else if (k === 'style') {
        if (typeof v === 'string') el.style.cssText = v;
        else Object.assign(el.style, v);
      } else if (k === 'text') {
        el.textContent = v;
      } else if (k === 'value') {
        el.value = v;
      } else if (k === 'checked' || k === 'disabled' || k === 'selected' || k === 'open' || k === 'hidden') {
        el[k] = !!v;
      } else if (k.slice(0, 2) === 'on' && typeof v === 'function') {
        el.addEventListener(k.slice(2).toLowerCase(), v);
      } else {
        el.setAttribute(k, v === true ? '' : String(v));
      }
    }
  }

  function appendChildren(el, children) {
    for (const c of children.flat(Infinity)) {
      if (c === null || c === undefined || c === false || c === true) continue;
      el.appendChild(c instanceof Node ? c : document.createTextNode(String(c)));
    }
  }

  function h(tag, props) {
    const el = document.createElement(tag);
    applyProps(el, props);
    appendChildren(el, Array.prototype.slice.call(arguments, 2));
    return el;
  }

  function icon(name, cls) {
    const svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('class', 'ic' + (cls ? ' ' + cls : ''));
    svg.setAttribute('aria-hidden', 'true');
    const use = document.createElementNS(SVG_NS, 'use');
    use.setAttribute('href', '#i-' + name);
    svg.appendChild(use);
    return svg;
  }

  /* ------------------------------------------------------------------------
     Toast
     ------------------------------------------------------------------------ */

  function toast(msg, type, ms) {
    const root = document.getElementById('toast-root');
    if (!root) return;
    const t = type || 'info';
    const ic = t === 'success' ? 'check' : t === 'error' ? 'alert' : 'info';
    const el = h('div', { class: 'toast toast-' + t, role: t === 'error' ? 'alert' : 'status' }, icon(ic), h('div', null, String(msg)));
    root.appendChild(el);
    const remove = function () {
      if (!el.parentNode) return;
      el.classList.add('out');
      setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 230);
    };
    const timer = setTimeout(remove, ms || 3600);
    el.addEventListener('click', function () { clearTimeout(timer); remove(); });
  }

  /* ------------------------------------------------------------------------
     Modal
     ------------------------------------------------------------------------ */

  let modalState = { onClose: null, busy: false, dismissible: true };

  function closeModal() {
    const root = document.getElementById('modal-root');
    if (root) root.replaceChildren();
    modalState = { onClose: null, busy: false, dismissible: true };
  }

  function openModal(opts) {
    const root = document.getElementById('modal-root');
    closeModal();
    const dismissible = opts.dismissible !== false;
    const onClose = opts.onClose || null;
    const backdrop = h('div', { class: 'modal-backdrop' });
    const closeBtn = h('button', {
      class: 'modal-close', type: 'button', 'aria-label': '关闭对话框',
      onclick: function () {
        if (!dismissible || modalState.busy) return;
        closeModal();
        if (onClose) onClose();
      }
    }, icon('x'));
    const modal = h('div', {
      class: 'modal' + (opts.wide ? ' modal-wide' : ''),
      role: 'dialog', 'aria-modal': 'true', 'aria-label': opts.title || '对话框'
    },
      h('div', { class: 'modal-head' }, h('h3', { class: 'modal-title' }, opts.title || ''), opts.closable === false ? null : closeBtn),
      h('div', { class: 'modal-body' }, opts.body),
      opts.footer ? h('div', { class: 'modal-foot' }, opts.footer) : null
    );
    backdrop.appendChild(modal);
    if (dismissible) {
      backdrop.addEventListener('mousedown', function (e) {
        if (e.target === backdrop && !modalState.busy) {
          closeModal();
          if (onClose) onClose();
        }
      });
    }
    root.replaceChildren(backdrop);
    modalState = { onClose: onClose, busy: false, dismissible: dismissible };
    const focusable = modal.querySelector('input, textarea, select, button.btn-primary, button');
    if (focusable) setTimeout(function () { try { focusable.focus(); } catch (e) {} }, 40);
    return { modal: modal, close: function () { closeModal(); } };
  }

  function confirmDialog(opts) {
    return new Promise(function (resolve) {
      let done = false;
      const finish = function (val) {
        if (done) return;
        done = true;
        closeModal();
        resolve(val);
      };
      const okBtn = h('button', {
        class: 'btn ' + (opts.danger ? 'btn-danger-solid' : 'btn-primary'), type: 'button',
        onclick: function () { finish(true); }
      }, opts.confirmText || '确认');
      const cancelBtn = h('button', {
        class: 'btn btn-secondary', type: 'button',
        onclick: function () { finish(false); }
      }, opts.cancelText || '取消');
      const body = h('div', null,
        h('p', { class: 'modal-msg' }, opts.message || ''),
        opts.note ? h('p', { class: 'modal-note' }, opts.note) : null
      );
      openModal({ title: opts.title || '请确认', body: body, footer: [cancelBtn, okBtn], onClose: function () { finish(false); } });
    });
  }

  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    const root = document.getElementById('modal-root');
    if (!root || !root.children.length) return;
    if (!modalState.dismissible || modalState.busy) return;
    const cb = modalState.onClose;
    closeModal();
    if (cb) cb();
  });

  /* ------------------------------------------------------------------------
     API
     ------------------------------------------------------------------------ */

  async function api(path, opts) {
    opts = opts || {};
    const init = { method: opts.method || 'GET', headers: {} };
    if (opts.body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(opts.body);
    }
    let res;
    try {
      res = await fetch(path, init);
    } catch (e) {
      const err = new Error('无法连接本地工作台服务，请确认工作台仍在运行。');
      err.network = true;
      throw err;
    }
    const ct = res.headers.get('content-type') || '';
    let data = null;
    try {
      if (ct.indexOf('json') >= 0) data = await res.json();
      else data = await res.text();
    } catch (e) {
      data = null;
    }
    if (!res.ok) {
      let detail = '';
      if (data && typeof data === 'object' && data.detail !== null && data.detail !== undefined) {
        detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
      } else if (typeof data === 'string' && data.trim() && data.trim().charAt(0) !== '<') {
        detail = data.trim().slice(0, 400);
      }
      const err = new Error(detail || ('请求失败（HTTP ' + res.status + '）'));
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  /* ------------------------------------------------------------------------
     常量
     ------------------------------------------------------------------------ */

  const STATUS_LABELS = {
    new: '新建', running: '生成中', planned: '待确认方案', paused: '已暂停',
    blocked: '已阻塞', conflict: '手改冲突', ready: '可试玩', draft: '草稿', cancelled: '已取消'
  };

  const ROLE_OPTIONS = [
    { value: 'player', label: '玩家角色', icon: 'user', desc: '由玩家操控的主角' },
    { value: 'item', label: '关键道具', icon: 'key', desc: '参与互动或解谜的物品' },
    { value: 'vehicle', label: '可驾驶载具', icon: 'car', desc: '按描述驾驶的交通工具' },
    { value: 'enemy', label: '敌人 / 对手', icon: 'ghost', desc: '制造威胁或阻碍' }
  ];

  const MECHANIC_OPTIONS = [
    { value: 'collect', label: '收集', icon: 'gem', desc: '拾取目标物达成数量' },
    { value: 'unlock', label: '开锁', icon: 'key', desc: '用道具解开机关或门' },
    { value: 'race', label: '竞速', icon: 'flag', desc: '在时限内到达终点' },
    { value: 'avoid', label: '躲避', icon: 'shield', desc: '避开巡逻者，抵达出口' }
  ];

  const CAMERA_OPTIONS = [
    { value: 'follow', label: '跟随镜头', icon: 'camera', desc: '第三人称跟随主体' },
    { value: 'top', label: '俯视镜头', icon: 'map', desc: '俯视全局，便于观察目标' }
  ];

  const ROLE_LABELS = { player: '玩家角色', item: '关键道具', vehicle: '可驾驶载具', enemy: '敌人 / 对手' };
  const MECHANIC_LABELS = { collect: '收集', unlock: '开锁', race: '竞速', avoid: '躲避' };
  const CAMERA_LABELS = { follow: '跟随镜头', top: '俯视镜头' };
  const DEFAULT_MECHANIC = { player: 'collect', item: 'unlock', vehicle: 'race', enemy: 'avoid' };

  const TABS = [
    { key: 'overview', label: '总览与进度', icon: 'layers' },
    { key: 'play', label: '试玩验收', icon: 'gamepad' },
    { key: 'chat', label: '对话修改', icon: 'chat' },
    { key: 'versions', label: '版本', icon: 'history' },
    { key: 'budget', label: '预算与账目', icon: 'wallet' }
  ];

  const STEPS = [
    { label: '资产准备', sub: '模型、贴图与动作', re: /资产|模型|贴图|绑定|动画|参考|准备|素材/ },
    { label: '工程搭建', sub: '场景、关卡与玩法逻辑', re: /搭建|工程|代码|逻辑|关卡|脚本|场景|编程/ },
    { label: '导入检查', sub: '资源导入与依赖', re: /导入/ },
    { label: 'Web 导出与启动', sub: '导出、加载与首帧', re: /导出|web|启动|试玩|检查|构建/i }
  ];

  const PROMPT_EXAMPLES = [
    { icon: 'car', label: '竞速', text: '驾驶小车，在 60 秒内依次通过 3 个检查点' },
    { icon: 'key', label: '开锁', text: '拾取这把钥匙，打开出口的大门' },
    { icon: 'gem', label: '收集', text: '控制机器人收集 5 颗能量晶体' },
    { icon: 'shield', label: '躲避', text: '躲避巡逻敌人，40 秒内到达出口' }
  ];

  const SAMPLES = [
    { file: 'sample-rover.svg', label: '小探险车' },
    { file: 'sample-key.svg', label: '星辉钥匙' },
    { file: 'sample-bot.svg', label: '苔藓机器人' }
  ];

  /* ------------------------------------------------------------------------
     状态
     ------------------------------------------------------------------------ */

  const state = {
    ready: false,
    loadError: '',
    view: 'home',
    settings: null,
    projects: [],
    projectsError: '',
    projectId: null,
    project: null,
    projectError: '',
    tab: 'overview',
    selectedVersion: null,
    played: new Set(),
    previewLoaded: false,
    previewVersion: null,
    previewReloadKey: 0,
    planDraft: null,
    planBase: null,
    planDirty: false,
    replanText: '',
    actionBusy: '',
    actionError: '',
    composer: {
      image: null, imageName: '', prompt: '',
      limits: { openai: '', meshy: '' }, limitsTouched: false,
      busy: false, error: ''
    },
    chat: { text: '', image: null, imageName: '', busy: false, error: '', scrollBottom: false, msgCount: -1 },
    budgetDraft: { openai: '', meshy: '', touched: false },
    homeFilter: 'all',
    homeQuery: '',
    settingsDraft: null,
    settingsDirty: false,
    checkResults: null,
    checking: false,
    settingsError: '',
    focusAfter: null,
    segPaint: {}
  };

  let pollTimer = null;
  let homeTimer = null;

  /* ------------------------------------------------------------------------
     格式化：金额、单位、状态
     ------------------------------------------------------------------------ */

  function svcUnit(service, budget) {
    const b = (budget && budget[service]) || {};
    const raw = b.unit === null || b.unit === undefined ? '' : String(b.unit).trim();
    if (service === 'openai') {
      if (!raw || /usd|美元|\$/i.test(raw)) return { kind: 'usd', label: 'USD' };
      return { kind: 'other', label: raw };
    }
    if (!raw || /credit|积分/i.test(raw)) return { kind: 'credits', label: '积分' };
    return { kind: 'other', label: raw };
  }

  function fmtSvc(service, v, budget) {
    if (v === null || v === undefined || v === '') return '—';
    const n = Number(v);
    if (!isFinite(n)) return '—';
    const u = svcUnit(service, budget);
    if (u.kind === 'usd') return '$' + fmtNum(n, 4);
    if (u.kind === 'credits') return fmtNum(n, 2) + ' 积分';
    return fmtNum(n, 4) + ' ' + u.label;
  }

  function statusLabel(s) {
    return STATUS_LABELS[s] || (s ? String(s) : '未知');
  }

  function statusPill(status) {
    const known = Object.prototype.hasOwnProperty.call(STATUS_LABELS, status);
    return h('span', { class: 'pill pill-' + (known ? status : 'new') }, h('span', { class: 'dot' }), statusLabel(status));
  }

  function assetStatusMeta(status) {
    const s = String(status || '').toLowerCase();
    if (/fail|error|失败|缺失|missing/.test(s)) return { label: '失败', tone: 'rose' };
    if (/simplif|简化|降级/.test(s)) return { label: '已简化', tone: 'violet' };
    if (/reuse|复用|reused/.test(s)) return { label: '复用', tone: 'sky' };
    if (/proc|程序|procedural/.test(s)) return { label: '程序生成', tone: 'mint' };
    if (/pending|queued|排队|待处理|waiting/.test(s)) return { label: '排队中', tone: 'slate' };
    if (/run|进行|生成中|processing|active/.test(s)) return { label: '生成中', tone: 'ember' };
    if (/done|ok|ready|generated|完成|已生成|成功|built|generated_offline/.test(s)) return { label: '已生成', tone: 'mint' };
    return { label: status ? String(status) : '未知', tone: 'slate' };
  }

  function ledgerStatusMeta(status) {
    const s = String(status || '').toLowerCase();
    if (/unknown|待核对/.test(s)) return { label: '待核对', cls: 'st-unknown' };
    if (/reserved|预留|在途|in_flight/.test(s)) return { label: '在途预留', cls: 'st-reserved' };
    if (/refund|退款|revers/.test(s)) return { label: '已退款', cls: 'st-refunded' };
    if (/fail|error|失败/.test(s)) return { label: '失败', cls: 'st-failed' };
    if (/unsettled|pending|待结算|未结算|未确认|待处理/.test(s)) return { label: '待核对', cls: 'st-unknown' };
    if (/settled|已结算|完成|charged/.test(s)) return { label: '已结算', cls: 'st-settled' };
    return { label: status ? String(status) : '未知', cls: 'st-other' };
  }

  function checkTone(text) {
    const s = String(text == null ? '' : text).toLowerCase();
    if (!s) return 'warn';
    if (/未|缺|失败|不可用|错误|异常|not |no |missing|fail|error|offline|未配置|未授权|未设置|不可|找不到/.test(s)) return 'warn';
    if (/正常|可用|就绪|通过|已安装|已找到|ok|ready|pass|available|online|已配置|已授权|已检测|已锁定/.test(s)) return 'ok';
    return 'info';
  }

  /* ------------------------------------------------------------------------
     计划草稿与设置草稿辅助
     ------------------------------------------------------------------------ */

  function normalizeSettings(s) {
    s = s && typeof s === 'object' ? s : {};
    const numOrNull = function (v) {
      if (v === null || v === undefined || v === '') return null;
      const n = Number(v);
      return isFinite(n) ? n : null;
    };
    return {
      mode: s.mode === 'live' ? 'live' : 'offline',
      openai_key: typeof s.openai_key === 'string' ? s.openai_key : '',
      meshy_key: typeof s.meshy_key === 'string' ? s.meshy_key : '',
      has_openai_key: !!s.has_openai_key,
      has_meshy_key: !!s.has_meshy_key,
      vision_model: s.vision_model || '',
      plan_model: s.plan_model || '',
      code_model: s.code_model || '',
      allow_plan: !!s.allow_plan,
      allow_code: !!s.allow_code,
      allow_meshy: !!s.allow_meshy,
      openai_limit: numOrNull(s.openai_limit),
      meshy_limit: numOrNull(s.meshy_limit),
      meshy_price: numOrNull(s.meshy_price),
      input_price: numOrNull(s.input_price),
      output_price: numOrNull(s.output_price)
    };
  }

  function makeSettingsDraft(s) {
    return {
      mode: s.mode || 'offline',
      openai_key: '', meshy_key: '',
      vision_model: s.vision_model || '', plan_model: s.plan_model || '', code_model: s.code_model || '',
      allow_plan: !!s.allow_plan, allow_code: !!s.allow_code, allow_meshy: !!s.allow_meshy,
      openai_limit: s.openai_limit == null ? '' : String(s.openai_limit),
      meshy_limit: s.meshy_limit == null ? '' : String(s.meshy_limit),
      meshy_price: s.meshy_price == null ? '' : String(s.meshy_price),
      input_price: s.input_price == null ? '' : String(s.input_price),
      output_price: s.output_price == null ? '' : String(s.output_price)
    };
  }

  function parseNumOrNull(raw) {
    const s = String(raw == null ? '' : raw).trim();
    if (s === '') return null;
    return Number(s);
  }

  function buildSettingsPatch() {
    const s = state.settings || normalizeSettings({});
    const d = state.settingsDraft || makeSettingsDraft(s);
    const patch = {};
    if ((d.mode === 'live' ? 'live' : 'offline') !== s.mode) patch.mode = d.mode === 'live' ? 'live' : 'offline';
    ['vision_model', 'plan_model', 'code_model'].forEach(function (k) {
      const v = String(d[k] || '').trim();
      if (v !== (s[k] || '')) patch[k] = v;
    });
    ['allow_plan', 'allow_code', 'allow_meshy'].forEach(function (k) {
      if (!!d[k] !== !!s[k]) patch[k] = !!d[k];
    });
    ['openai_limit', 'meshy_limit', 'meshy_price', 'input_price', 'output_price'].forEach(function (k) {
      const n = parseNumOrNull(d[k]);
      if (n !== s[k]) patch[k] = n;
    });
    if (String(d.openai_key || '').trim()) patch.openai_key = String(d.openai_key).trim();
    if (String(d.meshy_key || '').trim()) patch.meshy_key = String(d.meshy_key).trim();
    return patch;
  }

  function parseLimitInput(raw, label) {
    const s = String(raw == null ? '' : raw).trim();
    if (s === '') return null;
    const n = Number(s);
    if (!isFinite(n) || n < 0) throw new Error(label + '需要是不小于 0 的数字；留空会阻止付费请求');
    return n;
  }

  function syncComposerLimits() {
    const s = state.settings;
    if (!s || state.composer.limitsTouched) return;
    state.composer.limits.openai = fmtInputNum(s.openai_limit);
    state.composer.limits.meshy = fmtInputNum(s.meshy_limit);
  }

  function projectImageUrl(p) {
    if (!p || !p.id) return '';
    return '/api/projects/' + encodeURIComponent(p.id) + '/image?u=' + encodeURIComponent(p.updated || '');
  }

  function versionsOf(p) {
    return Array.isArray(p && p.versions) ? p.versions.slice().sort(function (a, b) { return Number(a.n) - Number(b.n); }) : [];
  }

  function currentVersion(p) {
    const vs = versionsOf(p);
    if (!vs.length) return null;
    if (p && p.current !== null && p.current !== undefined) {
      const found = vs.find(function (v) { return Number(v.n) === Number(p.current); });
      if (found) return found;
    }
    return vs[vs.length - 1];
  }

  function resolveSelectedVersion(p) {
    const vs = versionsOf(p);
    if (!vs.length) return null;
    if (state.selectedVersion !== null && state.selectedVersion !== undefined) {
      const found = vs.find(function (v) { return Number(v.n) === Number(state.selectedVersion); });
      if (found) return found;
    }
    return currentVersion(p);
  }

  function versionPill(v) {
    if (v.draft) return h('span', { class: 'pill pill-draft' }, h('span', { class: 'dot' }), '草稿');
    if (v.web && v.started) return h('span', { class: 'pill pill-ready' }, h('span', { class: 'dot' }), '可试玩');
    if (v.web && !v.started) return h('span', { class: 'pill pill-blocked' }, h('span', { class: 'dot' }), '启动未通过');
    if (!v.web) return h('span', { class: 'pill pill-paused' }, h('span', { class: 'dot' }), '无 Web 成品');
    return h('span', { class: 'pill pill-planned' }, h('span', { class: 'dot' }), '已构建');
  }

  function acceptTag(v) {
    if (v.accepted === true) return h('span', { class: 'tag tone-mint' }, icon('check'), '玩法已通过');
    if (v.accepted === false) return h('span', { class: 'tag tone-rose' }, icon('x'), '玩法需修改');
    return h('span', { class: 'tag tone-slate' }, icon('clock'), '玩法待验收');
  }

  function validHex(color) {
    return /^#[0-9a-fA-F]{6}$/.test(String(color || '')) ? String(color) : '#ff8a3d';
  }

  /* ------------------------------------------------------------------------
     渲染调度（保留焦点、滚动与输入状态）
     ------------------------------------------------------------------------ */

  function render(opts) {
    opts = opts || {};
    const app = document.getElementById('app');
    if (!app) return;
    const active = document.activeElement;
    let fkey = null;
    let selStart = null;
    let selEnd = null;
    if (active && active.dataset && active.dataset.fkey && app.contains(active)) {
      fkey = active.dataset.fkey;
      try {
        if (typeof active.selectionStart === 'number') {
          selStart = active.selectionStart;
          selEnd = active.selectionEnd;
        }
      } catch (e) { /* ignore */ }
    }
    const scrolls = {};
    app.querySelectorAll('[data-skey]').forEach(function (el) { scrolls[el.dataset.skey] = el.scrollTop; });
    const pageY = window.scrollY;
    const openFolds = Array.from(app.querySelectorAll('details[data-fold][open]'), el => el.dataset.fold);

    let node;
    if (!state.ready || state.loadError) node = renderBoot();
    else if (state.view === 'settings') node = renderSettings();
    else if (state.view === 'project') node = renderProject();
    else node = renderHome();

    app.replaceChildren(node);
    app.querySelectorAll('details[data-fold]').forEach(el => { el.open = openFolds.includes(el.dataset.fold); });
    app.classList.toggle('app-wide', state.view === 'project' || state.view === 'settings');

    app.querySelectorAll('[data-skey]').forEach(function (el) {
      const v = scrolls[el.dataset.skey];
      if (typeof v === 'number') el.scrollTop = v;
    });

    let target = null;
    if (state.focusAfter) {
      target = app.querySelector('[data-fkey="' + cssEscape(state.focusAfter) + '"]');
      state.focusAfter = null;
    }
    if (!target && fkey) target = app.querySelector('[data-fkey="' + cssEscape(fkey) + '"]');
    if (target && typeof target.focus === 'function') {
      const fold = target.closest('details');
      if (fold) fold.open = true;
      try {
        target.focus({ preventScroll: true });
        if (selStart !== null && typeof target.setSelectionRange === 'function') {
          target.setSelectionRange(selStart, selEnd);
        }
      } catch (e) { /* ignore */ }
    }

    if (state.view === 'project' && state.tab === 'chat' && state.chat.scrollBottom) {
      const list = app.querySelector('[data-skey="chat-list"]');
      if (list) list.scrollTop = list.scrollHeight;
      state.chat.scrollBottom = false;
    }

    if (opts.scrollTo === 'top') window.scrollTo(0, 0);
    else if (typeof opts.scrollTo === 'number') window.scrollTo(0, opts.scrollTo);
    else if (opts.scrollTo !== 'keep') window.scrollTo(0, pageY);

    updateNav();
    updateModePill();
  }

  function updateNav() {
    document.querySelectorAll('.nav-link').forEach(function (a) {
      const key = a.dataset.nav;
      const active = key === (state.view === 'project' || (state.view === 'home' && state.libraryOnly) ? 'library' : state.view);
      if (active) a.setAttribute('aria-current', 'page');
      else a.removeAttribute('aria-current');
      a.classList.toggle('active', active);
    });
  }

  function updateModePill() {
    const pill = document.getElementById('mode-pill');
    const text = document.getElementById('mode-pill-text');
    if (!pill || !text) return;
    const s = state.settings;
    if (!s) {
      text.textContent = '正在读取配置…';
      pill.classList.remove('live');
      return;
    }
    const live = s.mode === 'live';
    pill.classList.toggle('live', live);
    text.textContent = live ? '在线计费' : '离线模式';
  }

  function renderBoot() {
    if (state.loadError) {
      return h('div', { class: 'boot' },
        h('div', { class: 'boot-error' },
          icon('alert'),
          h('b', null, '无法打开工作台'),
          h('div', { class: 'muted' }, state.loadError),
          h('button', { class: 'btn btn-primary', type: 'button', onclick: function () { location.reload(); } }, icon('refresh'), '重新加载')
        )
      );
    }
    return h('div', { class: 'boot' }, h('span', { class: 'spinner spinner-lg', 'aria-hidden': 'true' }), h('p', null, '正在打开工作台…'));
  }

  /* ------------------------------------------------------------------------
     路由与数据加载
     ------------------------------------------------------------------------ */

  function parseHash() {
    const raw = location.hash.replace(/^#\/?/, '');
    if (raw === 'settings') return { view: 'settings' };
    const m = raw.match(/^p\/([^/]+)(?:\/(overview|play|chat|versions|budget))?$/);
    if (m) return { view: 'project', id: decodeURIComponent(m[1]), tab: m[2] || 'overview' };
    return { view: 'home', libraryOnly: raw === 'library' };
  }

  function navigate(hash) {
    if (location.hash === hash) handleRoute();
    else location.hash = hash;
  }

  function applyProject(p) {
    if (!p || typeof p !== 'object') return;
    if (state.projectId && p.id && p.id !== state.projectId) return;
    state.project = p;
    if (!state.projectId) state.projectId = p.id;

    const versions = versionsOf(p);
    if (state.selectedVersion !== null && state.selectedVersion !== undefined) {
      if (!versions.some(function (v) { return Number(v.n) === Number(state.selectedVersion); })) state.selectedVersion = null;
    }
    if (state.previewLoaded && state.previewVersion !== null) {
      const pv = versions.find(function (v) { return Number(v.n) === Number(state.previewVersion); });
      if (!pv) { state.previewLoaded = false; state.previewVersion = null; }
    }

    if (p.confirmed) {
      state.planDraft = null;
      state.planBase = null;
      state.planDirty = false;
    } else if (!state.planDirty) {
      const planStr = p.plan ? JSON.stringify(p.plan) : null;
      if (!state.planDraft || state.planBase !== planStr) {
        state.planDraft = p.plan ? deepCopy(p.plan) : null;
        state.planBase = planStr;
      }
    }

    if (!state.budgetDraft.touched) {
      const b = p.budget || {};
      state.budgetDraft.openai = fmtInputNum(b.openai && b.openai.limit);
      state.budgetDraft.meshy = fmtInputNum(b.meshy && b.meshy.limit);
    }

    const msgs = Array.isArray(p.messages) ? p.messages : [];
    if (state.tab === 'chat' && msgs.length !== state.chat.msgCount) state.chat.scrollBottom = true;
    state.chat.msgCount = msgs.length;
  }

  function schedulePoll() {
    clearTimeout(pollTimer);
    pollTimer = null;
    if (state.view !== 'project' || !state.project) return;
    if (state.project.status !== 'running') return;
    pollTimer = setTimeout(pollOnce, 900);
  }

  async function pollOnce() {
    pollTimer = null;
    if (state.view !== 'project' || !state.project || state.project.status !== 'running') return;
    const id = state.projectId;
    try {
      const p = await api('/api/projects/' + encodeURIComponent(id));
      if (state.view !== 'project' || state.projectId !== id) return;
      applyProject(p);
      if (state.project && state.project.status !== 'running') {
        if (state.project.status === 'conflict') toast('检测到手改冲突，请选择保留方式', 'info', 4200);
        else if (state.project.status === 'blocked') toast('本轮已阻塞：' + (state.project.error || '请查看原因'), 'error', 5200);
        else if (state.project.status === 'ready') toast('新版本已可试玩', 'success');
        else if (state.project.status === 'draft') toast('已生成草稿版本：存在已知缺失', 'info', 4200);
      }
      if (!isPreviewLive()) render({ preserve: true });
      schedulePoll();
    } catch (e) {
      if (state.view === 'project' && state.projectId === id) pollTimer = setTimeout(pollOnce, 2200);
    }
  }

  function isPreviewLive() {
    if (state.view !== 'project' || state.tab !== 'play' || !state.previewLoaded) return false;
    return !!document.querySelector('#play-frame');
  }

  async function refreshProjects() {
    try {
      const list = await api('/api/projects');
      state.projects = Array.isArray(list) ? list : [];
      state.projectsError = '';
    } catch (e) {
      state.projectsError = e.message || '无法读取项目列表';
    }
    if (state.view === 'home') render({ preserve: true });
  }

  async function homeTick() {
    if (state.view !== 'home' || document.hidden || state.composer.busy) return;
    if (document.querySelector('#modal-root') && document.querySelector('#modal-root').children.length) return;
    try {
      const list = await api('/api/projects');
      const arr = Array.isArray(list) ? list : [];
      const changed = JSON.stringify(arr) !== JSON.stringify(state.projects);
      state.projects = arr;
      state.projectsError = '';
      if (changed && state.view === 'home') render({ preserve: true });
    } catch (e) { /* 静默重试 */ }
  }

  async function refreshSettings(resetDraft) {
    try {
      const s = normalizeSettings(await api('/api/settings'));
      state.settings = s;
      state.settingsError = '';
      syncComposerLimits();
      if (resetDraft || !state.settingsDirty) {
        state.settingsDraft = makeSettingsDraft(s);
        state.settingsDirty = false;
      }
      if (state.view === 'settings') render({ preserve: true });
    } catch (e) {
      if (state.view === 'settings') {
        state.settingsError = e.message || '无法读取设置';
        render({ preserve: true });
      }
    }
    updateModePill();
  }

  async function handleRoute() {
    clearTimeout(pollTimer);
    pollTimer = null;
    clearInterval(homeTimer);
    homeTimer = null;
    closeModal();
    const r = parseHash();
    if (r.view === 'home') {
      state.view = 'home';
      state.libraryOnly = r.libraryOnly;
      state.projectId = null;
      state.project = null;
      state.projectError = '';
      state.actionBusy = '';
      state.actionError = '';
      state.previewLoaded = false;
      state.previewVersion = null;
      updateNav();
      render({ scrollTo: 'top' });
      refreshProjects();
      homeTimer = setInterval(homeTick, 9000);
    } else if (r.view === 'settings') {
      state.view = 'settings';
      state.projectId = null;
      state.project = null;
      state.actionBusy = '';
      state.actionError = '';
      state.settingsDirty = false;
      state.settingsDraft = state.settings ? makeSettingsDraft(state.settings) : null;
      updateNav();
      render({ scrollTo: 'top' });
      refreshSettings(true);
    } else {
      await openProject(r.id, r.tab);
    }
  }

  function resetChatState() {
    state.chat = { text: '', image: null, imageName: '', busy: false, error: '', scrollBottom: true, msgCount: -1 };
  }

  async function openProject(id, tab) {
    const same = state.projectId === id && !!state.project;
    clearTimeout(pollTimer);
    pollTimer = null;
    state.view = 'project';
    state.tab = tab || 'overview';
    state.actionError = '';
    if (!same) {
      state.projectId = id;
      state.project = null;
      state.projectError = '';
      state.selectedVersion = null;
      state.previewLoaded = false;
      state.previewVersion = null;
      state.previewReloadKey = 0;
      state.planDraft = null;
      state.planBase = null;
      state.planDirty = false;
      state.replanText = '';
      state.actionBusy = '';
      state.budgetDraft = { openai: '', meshy: '', touched: false };
      resetChatState();
    } else {
      state.previewLoaded = false;
      state.previewVersion = null;
    }
    updateNav();
    render({ scrollTo: same ? 'keep' : 'top' });
    try {
      const p = await api('/api/projects/' + encodeURIComponent(id));
      if (state.projectId !== id || state.view !== 'project') return;
      applyProject(p);
      if (!same && !state.replanText) state.replanText = p.prompt || '';
      render({ preserve: true });
      schedulePoll();
    } catch (e) {
      if (state.projectId !== id) return;
      state.projectError = e.message || '无法读取项目';
      render({ preserve: true });
    }
  }

  /* ------------------------------------------------------------------------
     裁剪对话框
     ------------------------------------------------------------------------ */

  function cropToDataUrl(imgEl, natural, rect, srcType) {
    const sx = Math.round(rect.x * natural.w);
    const sy = Math.round(rect.y * natural.h);
    const sw = Math.max(1, Math.round(rect.w * natural.w));
    const sh = Math.max(1, Math.round(rect.h * natural.h));
    const maxSide = 1024;
    const scale = Math.min(1, maxSide / Math.max(sw, sh));
    const outW = Math.max(1, Math.round(sw * scale));
    const outH = Math.max(1, Math.round(sh * scale));
    const canvas = document.createElement('canvas');
    canvas.width = outW;
    canvas.height = outH;
    const ctx = canvas.getContext('2d');
    const png = /png/i.test(srcType || '');
    if (!png) {
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(0, 0, outW, outH);
    }
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(imgEl, sx, sy, sw, sh, 0, 0, outW, outH);
    return {
      dataUrl: png ? canvas.toDataURL('image/png') : canvas.toDataURL('image/jpeg', 0.9),
      w: outW, h: outH
    };
  }

  function openCropModal(opts) {
    let rect = { x: 0.06, y: 0.06, w: 0.88, h: 0.88 };
    let natural = { w: 0, h: 0 };
    let okBtn = null;

    const infoEl = h('div', { class: 'crop-info' });
    const rectBox = h('div', { class: 'crop-rect', role: 'group', 'aria-label': '裁剪选区' });
    const grid = h('div', { class: 'crop-grid' });
    rectBox.appendChild(grid);

    const imgEl = h('img', { class: 'crop-img', alt: '待裁剪的参考图', draggable: 'false' });
    const stageEl = h('div', { class: 'crop-stage' }, imgEl, rectBox);

    function outputSize() {
      if (!natural.w) return { w: 0, h: 0 };
      const sw = Math.max(1, Math.round(rect.w * natural.w));
      const sh = Math.max(1, Math.round(rect.h * natural.h));
      const scale = Math.min(1, 1024 / Math.max(sw, sh));
      return { w: Math.max(1, Math.round(sw * scale)), h: Math.max(1, Math.round(sh * scale)) };
    }

    function paint() {
      rectBox.style.left = (rect.x * 100).toFixed(3) + '%';
      rectBox.style.top = (rect.y * 100).toFixed(3) + '%';
      rectBox.style.width = (rect.w * 100).toFixed(3) + '%';
      rectBox.style.height = (rect.h * 100).toFixed(3) + '%';
      const o = outputSize();
      infoEl.replaceChildren(
        document.createTextNode('选区 ' + Math.round(rect.w * 100) + '% × ' + Math.round(rect.h * 100) + '% · 输出约 '),
        h('b', null, o.w + ' × ' + o.h + ' px'),
        document.createTextNode('（长边不超过 1024px，仅框内区域会发送给看图服务）')
      );
    }

    function startDrag(e, mode) {
      e.preventDefault();
      e.stopPropagation();
      if (!natural.w) return;
      const stageRect = stageEl.getBoundingClientRect();
      if (!stageRect.width || !stageRect.height) return;
      const start = { x: e.clientX, y: e.clientY, rect: { x: rect.x, y: rect.y, w: rect.w, h: rect.h }, sw: stageRect.width, sh: stageRect.height };
      const minW = Math.min(0.08, 44 / stageRect.width);
      const minH = Math.min(0.08, 44 / stageRect.height);
      try { rectBox.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }

      function onMove(ev) {
        const dx = (ev.clientX - start.x) / start.sw;
        const dy = (ev.clientY - start.y) / start.sh;
        const r = start.rect;
        if (mode === 'move') {
          rect.x = clamp(r.x + dx, 0, 1 - r.w);
          rect.y = clamp(r.y + dy, 0, 1 - r.h);
        } else {
          let x1 = r.x, y1 = r.y, x2 = r.x + r.w, y2 = r.y + r.h;
          if (mode.indexOf('w') >= 0) x1 = clamp(r.x + dx, 0, x2 - minW);
          if (mode.indexOf('e') >= 0) x2 = clamp(r.x + r.w + dx, x1 + minW, 1);
          if (mode.indexOf('n') >= 0) y1 = clamp(r.y + dy, 0, y2 - minH);
          if (mode.indexOf('s') >= 0) y2 = clamp(r.y + r.h + dy, y1 + minH, 1);
          rect.x = x1; rect.y = y1; rect.w = x2 - x1; rect.h = y2 - y1;
        }
        paint();
      }
      function onUp() {
        try { rectBox.releasePointerCapture(e.pointerId); } catch (err) { /* ignore */ }
        window.removeEventListener('pointermove', onMove);
        window.removeEventListener('pointerup', onUp);
        window.removeEventListener('pointercancel', onUp);
      }
      window.addEventListener('pointermove', onMove);
      window.addEventListener('pointerup', onUp);
      window.addEventListener('pointercancel', onUp);
    }

    rectBox.addEventListener('pointerdown', function (e) {
      if (e.target === rectBox || e.target === grid) startDrag(e, 'move');
    });
    ['nw', 'ne', 'sw', 'se'].forEach(function (pos) {
      const hd = h('div', { class: 'crop-handle ' + pos, dataset: { pos: pos } });
      hd.addEventListener('pointerdown', function (e) { startDrag(e, pos); });
      rectBox.appendChild(hd);
    });

    imgEl.addEventListener('load', function () {
      natural = { w: imgEl.naturalWidth || imgEl.clientWidth, h: imgEl.naturalHeight || imgEl.clientHeight };
      if (okBtn) okBtn.disabled = !natural.w;
      paint();
    });
    imgEl.addEventListener('error', function () {
      natural = { w: 0, h: 0 };
      if (okBtn) okBtn.disabled = true;
      infoEl.replaceChildren(document.createTextNode('无法读取这张图片，请关闭后换一张试试。'));
    });
    imgEl.src = opts.src;

    function setWhole() { rect = { x: 0, y: 0, w: 1, h: 1 }; paint(); }
    function setSquare() {
      if (!natural.w) return;
      const side = Math.min(natural.w, natural.h);
      const rw = side / natural.w, rh = side / natural.h;
      rect = { x: (1 - rw) / 2, y: (1 - rh) / 2, w: rw, h: rh };
      paint();
    }
    function setReset() { rect = { x: 0.06, y: 0.06, w: 0.88, h: 0.88 }; paint(); }

    const cancelBtn = h('button', { class: 'btn btn-secondary', type: 'button', onclick: function () { closeModal(); } }, '取消');
    okBtn = h('button', {
      class: 'btn btn-primary', type: 'button',
      onclick: function () {
        if (!natural.w) return;
        let out;
        try {
          out = cropToDataUrl(imgEl, natural, rect, opts.type);
        } catch (err) {
          toast('裁剪失败：' + (err.message || '图片无法导出'), 'error');
          return;
        }
        closeModal();
        if (typeof opts.onConfirm === 'function') opts.onConfirm(out.dataUrl, out);
      }
    }, icon('crop'), '使用选区');

    const body = h('div', { class: 'crop-layout' },
      h('div', { class: 'crop-viewport' }, stageEl),
      h('div', { class: 'crop-tools' },
        h('button', { class: 'btn btn-secondary btn-sm', type: 'button', onclick: setWhole }, icon('image'), '整张图片'),
        h('button', { class: 'btn btn-secondary btn-sm', type: 'button', onclick: setSquare }, icon('crop'), '居中 1:1'),
        h('button', { class: 'btn btn-ghost btn-sm', type: 'button', onclick: setReset }, icon('refresh'), '重置选区')
      ),
      infoEl
    );

    openModal({
      title: '选取主体',
      body: h('div', null,
        h('p', { class: 'modal-msg', style: 'margin-bottom:12px;font-size:13px' }, '图中有多个对象时，拖动或调整选框，只保留要用于游戏的那一个。只有框内区域会发送给看图服务。'),
        body
      ),
      footer: [cancelBtn, okBtn],
      wide: true,
      onClose: opts.onCancel || null
    });
    paint();
  }

  /* ------------------------------------------------------------------------
     文件选择 / 示例图 / 粘贴
     ------------------------------------------------------------------------ */

  let fileInputEl = null;

  function pickFile(handler) {
    if (!fileInputEl) {
      fileInputEl = h('input', {
        type: 'file', accept: 'image/*', 'aria-hidden': 'true', tabindex: '-1',
        style: 'position:fixed;left:-9999px;top:-9999px;opacity:0'
      });
      document.body.appendChild(fileInputEl);
    }
    fileInputEl.value = '';
    fileInputEl.onchange = function () {
      const f = fileInputEl.files && fileInputEl.files[0];
      if (f) handler(f);
    };
    fileInputEl.click();
  }

  function handleFile(file, target) {
    if (!file) return;
    if (!/^image\//.test(file.type || '')) {
      toast('请选择图片文件（PNG、JPG、WebP 等）', 'error');
      return;
    }
    if (file.size > 20 * 1024 * 1024) {
      toast('图片过大（超过 20MB），请压缩后再试', 'error');
      return;
    }
    const reader = new FileReader();
    reader.onload = function () {
      const dataUrl = String(reader.result || '');
      const name = file.name || '粘贴的图片';
      const type = file.type || 'image/png';
      openCropModal({
        src: dataUrl, name: name, type: type,
        onConfirm: function (out) {
          if (target === 'chat') {
            state.chat.image = out;
            state.chat.imageName = name;
            state.chat.error = '';
            render({ preserve: true });
            toast('已附上新主体图，发送后将替换主角并保留地图', 'info', 3000);
          } else {
            state.composer.image = out;
            state.composer.imageName = name;
            state.composer.error = '';
            render({ preserve: true });
          }
        }
      });
    };
    reader.onerror = function () { toast('读取图片失败，请重试', 'error'); };
    reader.readAsDataURL(file);
  }

  async function loadSample(file, label) {
    try {
      const img = new Image();
      img.decoding = 'async';
      await new Promise(function (resolve, reject) {
        img.onload = resolve;
        img.onerror = function () { reject(new Error('示例图加载失败，请直接选择本地图片')); };
        img.src = asset(file);
      });
      const w = img.naturalWidth || 640;
      const hgt = img.naturalHeight || 480;
      const canvas = document.createElement('canvas');
      canvas.width = w;
      canvas.height = hgt;
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(0, 0, w, hgt);
      ctx.drawImage(img, 0, 0, w, hgt);
      const dataUrl = canvas.toDataURL('image/jpeg', 0.9);
      openCropModal({
        src: dataUrl, name: label + '.jpg', type: 'image/jpeg',
        onConfirm: function (out) {
          state.composer.image = out;
          state.composer.imageName = label + '.jpg';
          state.composer.error = '';
          render({ preserve: true });
        }
      });
    } catch (e) {
      toast(e.message || '示例图加载失败', 'error');
    }
  }

  /* ------------------------------------------------------------------------
     首页：创作台
     ------------------------------------------------------------------------ */

  function renderHome() {
    if (state.libraryOnly) return renderLibrary();
    return h('div', { class: 'home' }, renderHero(), renderLibrary());
  }

  function renderHero() {
    const c = state.composer;
    const s = state.settings || normalizeSettings({});
    const live = s.mode === 'live';
    const bothEmpty = String(c.limits.openai).trim() === '' && String(c.limits.meshy).trim() === '';

    const section = h('section', { class: 'hero' });
    section.appendChild(h('div', { class: 'hero-head' },
      h('h1', null, '从一张图，', h('em', null, '开始冒险')),
      h('p', { class: 'lede' }, '选一张图，写下玩法，生成可试玩的 3D 游戏。')
    ));

    // ---- 左侧：选图与裁剪 ----
    const media = h('div', { class: 'composer-media' },
      h('h2', { class: 'step-title' }, h('span', null, '1'), '选择参考图'));
    const inner = h('div', { class: 'media-inner' });
    if (c.image) {
      const stage = h('div', {
        class: 'preview-stage', role: 'button', tabindex: '0', 'aria-label': '调整主体裁剪',
        onclick: function () { reopenComposerCrop(); },
        onkeydown: function (e) { if (e.target === e.currentTarget && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); reopenComposerCrop(); } }
      },
        h('img', { src: c.image, alt: '已选取的主体预览', draggable: 'false' }),
        h('span', { class: 'preview-badge' }, icon('crop'), '主体预览 · 点击可重新裁剪'),
        h('div', { class: 'preview-bar' },
          h('span', { class: 'file-name', title: c.imageName }, c.imageName || '参考图'),
          h('button', { class: 'btn btn-secondary btn-sm', type: 'button', onclick: function (e) { e.stopPropagation(); reopenComposerCrop(); } }, icon('crop'), '调整裁剪'),
          h('button', { class: 'btn btn-ghost btn-sm', type: 'button', onclick: function (e) { e.stopPropagation(); pickFile(function (f) { handleFile(f, 'composer'); }); } }, icon('refresh'), '换一张')
        )
      );
      inner.appendChild(stage);
    } else {
      const dz = h('div', {
        class: 'dropzone', role: 'button', tabindex: '0', 'aria-label': '选择或拖入参考图',
        onclick: function () { pickFile(function (f) { handleFile(f, 'composer'); }); },
        onkeydown: function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pickFile(function (f) { handleFile(f, 'composer'); }); } },
        ondragover: function (e) { e.preventDefault(); dz.classList.add('dragover'); },
        ondragleave: function () { dz.classList.remove('dragover'); },
        ondrop: function (e) {
          e.preventDefault();
          dz.classList.remove('dragover');
          const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
          if (f) handleFile(f, 'composer');
        }
      },
        h('img', { class: 'drop-art', src: asset('upload.svg'), alt: '', draggable: 'false' }),
        h('div', { class: 'drop-title' }, h('strong', null, '点击上传'), ' 或将图片拖到这里'),
        h('div', { class: 'drop-sub' }, '支持粘贴图片，上传后可裁剪主体')
      );
      inner.appendChild(dz);
      inner.appendChild(h('div', { class: 'sample-row' },
        h('span', null, '试试示例'),
        SAMPLES.map(function (sm) {
          return h('button', {
            class: 'sample-chip', type: 'button',
            onclick: function () { loadSample(sm.file, sm.label); }
          }, h('span', { class: 'sample-thumb' }, h('img', { src: asset(sm.file), alt: '', draggable: 'false' })), sm.label);
        })
      ));
    }
    media.appendChild(inner);
    section.appendChild(h('div', { class: 'composer' }, media, renderComposerForm(live, bothEmpty)));
    return section;
  }

  function reopenComposerCrop() {
    const c = state.composer;
    if (!c.image) return;
    openCropModal({
      src: c.image, name: c.imageName || '参考图', type: /png/i.test(c.image.slice(0, 30)) ? 'image/png' : 'image/jpeg',
      onConfirm: function (out) {
        state.composer.image = out;
        render({ preserve: true });
      }
    });
  }

  function renderComposerForm(live, bothEmpty) {
    const c = state.composer;
    const form = h('div', { class: 'composer-form' });
    form.appendChild(h('div', { class: 'field' },
      h('label', { class: 'step-title', for: 'prompt-input' }, h('span', null, '2'), '描述玩法'),
      h('textarea', {
        id: 'prompt-input', class: 'textarea prompt-area', 'data-fkey': 'composer-prompt',
        placeholder: '例如：驾驶这辆探险车穿过沙丘，在 60 秒内到达终点，途中躲开滚石。',
        value: c.prompt,
        oninput: function (e) { c.prompt = e.target.value; if (c.error) { c.error = ''; } },
        onkeydown: function (e) { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); submitComposer(); } }
      }),
      h('div', { class: 'chip-row' },
        h('span', null, '玩法灵感'),
        PROMPT_EXAMPLES.map(function (ex) {
          return h('button', {
            class: 'chip', type: 'button', title: ex.text,
            onclick: function () { c.prompt = ex.text; state.focusAfter = 'composer-prompt'; render({ preserve: true }); }
          }, icon(ex.icon), ex.label);
        })
      )
    ));

    const limitsRow = h('div', { class: 'limits-row' },
      h('div', { class: 'field' },
        h('label', { class: 'field-label' }, h('span', null, '本项目模型服务限额'), h('small', null, 'USD')),
        h('div', { class: 'input-affix has-prefix' },
          h('span', { class: 'prefix' }, '$'),
          h('input', {
            class: 'input', type: 'number', min: '0', step: '0.01', placeholder: '未设置',
            'aria-label': '本项目模型服务限额（USD）', 'data-fkey': 'composer-limit-openai',
            value: c.limits.openai,
            oninput: function (e) { c.limits.openai = e.target.value; c.limitsTouched = true; if (c.error) c.error = ''; }
          })
        )
      ),
      h('div', { class: 'field' },
        h('label', { class: 'field-label' }, h('span', null, '本项目 Meshy 限额'), h('small', null, '积分')),
        h('div', { class: 'input-affix has-suffix' },
          h('input', {
            class: 'input', type: 'number', min: '0', step: '1', placeholder: '未设置',
            'aria-label': '本项目 Meshy 限额（积分）', 'data-fkey': 'composer-limit-meshy',
            value: c.limits.meshy,
            oninput: function (e) { c.limits.meshy = e.target.value; c.limitsTouched = true; if (c.error) c.error = ''; }
          }),
          h('span', { class: 'suffix' }, '积分')
        )
      )
    );
    if (live) form.appendChild(limitsRow);
    else form.appendChild(h('details', {
      class: 'composer-budget', open: c.budgetOpen,
      ontoggle: function (e) { c.budgetOpen = e.target.open; }
    }, h('summary', null, icon('wallet'), '项目预算', h('small', null, '离线免费'), icon('chevron')), limitsRow));

    if (live && bothEmpty) {
      form.appendChild(h('div', { class: 'limits-note warn' }, icon('alert'),
        h('span', null, '尚未设置限额：在线模式下未设限的付费步骤会被拦截。请填写本项目限额，或前往 ',
          h('button', { class: 'link-btn', type: 'button', onclick: function () { navigate('#/settings'); } }, '设置'),
          ' 配置默认值。')));
    } else if (live) {
      form.appendChild(h('div', { class: 'limits-note' }, icon('info'),
        h('span', null, '仅对本项目生效。留空会阻止该服务的付费调用。')));
    }

    if (c.error) {
      form.appendChild(h('div', { class: 'form-error', role: 'alert' }, icon('alert'), h('span', null, c.error)));
    }

    form.appendChild(h('div', { class: 'cta-row' },
      h('button', {
        class: 'btn btn-primary' + (c.busy ? ' btn-busy' : ''), type: 'button', disabled: c.busy,
        onclick: submitComposer
      }, c.busy ? null : icon('wand'), c.busy ? '正在创建项目…' : '生成方案')
    ));

    if (live) form.appendChild(h('div', { class: 'fineprint' }, icon('shield'),
      h('span', null, '看图和规划将产生费用。你确认方案后才会开始制作游戏。')
    ));
    return form;
  }

  function renderLibrary() {
    const section = h('section', { class: 'library' });
    const projects = Array.isArray(state.projects) ? state.projects : [];
    const countOf = function (fn) { return projects.filter(fn).length; };
    const filters = [
      { key: 'all', label: '全部', n: projects.length },
      { key: 'todo', label: '待确认', n: countOf(function (p) { return p.status === 'planned' || p.status === 'new'; }) },
      { key: 'running', label: '进行中 / 异常', n: countOf(function (p) { return ['running', 'paused', 'blocked', 'conflict'].includes(p.status); }) },
      { key: 'ready', label: '可试玩 / 草稿', n: countOf(function (p) { return p.status === 'ready' || p.status === 'draft'; }) }
    ];

    section.appendChild(h('div', { class: 'lib-head' },
      h('div', { class: 'lib-title-row' }, icon('folder'), h(state.libraryOnly ? 'h1' : 'h2', null, '我的项目'),
        projects.length ? h('span', { class: 'count-badge' }, String(projects.length)) : null),
      h('div', { class: 'lib-tools' },
        projects.length > 0 && h('div', { class: 'search-box' }, icon('search'),
          h('input', {
            class: 'input', type: 'search', placeholder: '搜索标题或玩法描述', 'aria-label': '搜索项目',
            'data-fkey': 'home-search', value: state.homeQuery,
            oninput: function (e) { state.homeQuery = e.target.value; paintGrid(); }
          })
        ),
        state.libraryOnly && h('a', { class: 'btn btn-primary', href: '#/' }, icon('plus'), '新建项目')
      )
    ));

    if (projects.length) section.appendChild(h('div', { class: 'filter-row' }, filters.map(function (f) {
      return h('button', {
        class: 'filter-chip' + (state.homeFilter === f.key ? ' active' : ''), type: 'button', 'aria-pressed': state.homeFilter === f.key ? 'true' : 'false',
        onclick: function () { state.homeFilter = f.key; render({ preserve: true }); }
      }, f.label, h('span', { class: 'n' }, String(f.n)));
    })));

    if (state.projectsError) {
      section.appendChild(h('div', { class: 'banner banner-danger', style: 'margin-top:18px' },
        h('div', { class: 'banner-ic' }, icon('alert')),
        h('div', { class: 'banner-body' },
          h('div', { class: 'banner-title' }, '项目列表读取失败'),
          h('div', { class: 'banner-text' }, state.projectsError),
          h('div', { class: 'banner-actions' }, h('button', { class: 'btn btn-secondary btn-sm', type: 'button', onclick: refreshProjects }, icon('refresh'), '重试'))
        )
      ));
    }

    const gridWrap = h('div', null);
    section.appendChild(gridWrap);

    function paintGrid() {
      const q = state.homeQuery.trim().toLowerCase();
      const filter = state.homeFilter;
      const matchFilter = function (p) {
        if (filter === 'all') return true;
        if (filter === 'todo') return p.status === 'planned' || p.status === 'new';
        if (filter === 'running') return ['running', 'paused', 'blocked', 'conflict'].includes(p.status);
        if (filter === 'ready') return p.status === 'ready' || p.status === 'draft';
        return true;
      };
      const filtered = projects.filter(function (p) {
        if (!matchFilter(p)) return false;
        if (!q) return true;
        return ((p.title || '') + ' ' + (p.prompt || '')).toLowerCase().indexOf(q) >= 0;
      });
      if (!projects.length) {
        gridWrap.replaceChildren(h('div', { class: 'empty-state' },
          h('img', { src: asset('empty.svg'), alt: '' }),
          h('b', null, '还没有项目'),
          h('span', null, '生成方案后，你的游戏会保存在这里。')
        ));
      } else if (!filtered.length) {
        gridWrap.replaceChildren(h('div', { class: 'empty-state' },
          h('b', null, '没有符合条件的项目'),
          h('span', null, '换个关键词或筛选条件试试。')
        ));
      } else {
        gridWrap.replaceChildren(h('div', { class: 'project-grid' }, filtered.map(projectCard)));
      }
    }
    paintGrid();
    return section;
  }

  function projectCard(p) {
    const card = h('button', {
      class: 'project-card', type: 'button',
      onclick: function () { navigate('#/p/' + encodeURIComponent(p.id)); }
    });
    const thumb = h('div', { class: 'pc-thumb' });
    const im = h('img', { alt: '', loading: 'lazy', draggable: 'false', src: projectImageUrl(p) });
    im.addEventListener('error', function () {
      if (im.parentNode) im.parentNode.removeChild(im);
      if (!thumb.querySelector('.pc-thumb-fallback')) thumb.prepend(h('div', { class: 'pc-thumb-fallback' }, String(p.title || '项').slice(0, 1)));
    });
    thumb.appendChild(im);
    const sp = statusPill(p.status);
    sp.classList.add('pc-status');
    thumb.appendChild(sp);
    thumb.appendChild(h('span', { class: 'pc-mode' }, p.mode === 'live' ? '在线' : '离线'));
    card.appendChild(thumb);

    const budget = p.budget || {};
    const spend = [];
    if (budget.openai) spend.push('模型 ' + fmtSvc('openai', budget.openai.spent || 0, p.budget));
    if (budget.meshy) spend.push('Meshy ' + fmtSvc('meshy', budget.meshy.spent || 0, p.budget));
    const versions = versionsOf(p);
    const cur = currentVersion(p);

    card.appendChild(h('div', { class: 'pc-body' },
      h('div', { class: 'pc-title' }, p.title || '未命名项目'),
      h('div', { class: 'pc-prompt' }, p.prompt || '（未填写玩法描述）'),
      h('div', { class: 'pc-foot' },
        h('span', { class: 'pc-spend' }, (spend.length ? spend.join(' · ') : '尚无花费') + (cur ? ' · v' + cur.n : '')),
        h('span', { class: 'pc-time' }, fmtTime(p.updated))
      )
    ));
    return card;
  }

  async function submitComposer() {
    const c = state.composer;
    if (c.busy) return;
    c.error = '';
    const prompt = c.prompt.trim();
    if (!c.image) {
      c.error = '请先选择一张参考图（点击左侧区域、拖入图片，或使用示例图）。';
      render({ preserve: true });
      return;
    }
    if (prompt.length < 2) {
      c.error = '请写一句玩法描述，例如：驾驶它穿过沙丘，在 60 秒内到达终点。';
      state.focusAfter = 'composer-prompt';
      render({ preserve: true });
      return;
    }
    let limits;
    try {
      limits = {
        openai: parseLimitInput(c.limits.openai, '模型服务限额'),
        meshy: parseLimitInput(c.limits.meshy, 'Meshy 限额')
      };
    } catch (e) {
      c.error = e.message;
      render({ preserve: true });
      return;
    }
    c.busy = true;
    c.error = '';
    render({ preserve: true });
    let project;
    try {
      project = await api('/api/projects', { method: 'POST', body: { image: c.image, prompt: prompt, limits: limits } });
    } catch (e) {
      c.busy = false;
      c.error = e.message || '创建项目失败，请稍后重试。';
      render({ preserve: true });
      return;
    }
    // 创建成功：清空创作台，进入项目并自动触发首次规划
    c.busy = false;
    c.image = null;
    c.imageName = '';
    c.prompt = '';
    c.error = '';
    c.limitsTouched = false;
    syncComposerLimits();

    history.replaceState(null, '', '#/p/' + encodeURIComponent(project.id) + '/overview');
    state.view = 'project';
    state.tab = 'overview';
    state.projectId = project.id;
    state.project = project;
    state.projectError = '';
    state.selectedVersion = null;
    state.previewLoaded = false;
    state.previewVersion = null;
    state.planDraft = null;
    state.planBase = null;
    state.planDirty = false;
    state.replanText = project.prompt || prompt;
    state.actionBusy = 'plan';
    state.actionError = '';
    state.budgetDraft = { openai: '', meshy: '', touched: false };
    resetChatState();
    applyProject(project);
    updateNav();
    render({ scrollTo: 'top' });
    runPlan(null);
  }

  /* ------------------------------------------------------------------------
     项目视图：通用部件
     ------------------------------------------------------------------------ */

  function banner(kind, iconName, title, text, actions) {
    return h('div', { class: 'banner banner-' + kind },
      h('div', { class: 'banner-ic' }, icon(iconName)),
      h('div', { class: 'banner-body' },
        h('div', { class: 'banner-title' }, title),
        text ? h('div', { class: 'banner-text' }, text) : null,
        actions && actions.length ? h('div', { class: 'banner-actions' }, actions) : null
      )
    );
  }

  function gapWarn(text) {
    return h('div', { class: 'gap-warn' }, icon('alert'), h('span', null, text));
  }

  function kvRow(k, v, cls) {
    return h('div', { class: 'kv-row' + (cls ? ' ' + cls : '') }, h('span', null, k), h('b', null, v));
  }

  function renderBar(budget, service) {
    const b = (budget && budget[service]) || {};
    const limit = b.limit === null || b.limit === undefined ? null : Number(b.limit);
    const spent = Math.max(0, numOr(b.spent, 0));
    const reserved = Math.max(0, numOr(b.reserved, 0));
    const bar = h('div', { class: 'bar' });
    if (limit !== null && limit > 0) {
      const pctS = clamp(spent / limit * 100, 0, 100);
      const pctR = clamp(reserved / limit * 100, 0, 100 - pctS);
      if (pctS > 0) bar.appendChild(h('div', { class: 'bar-spent', style: { width: pctS + '%' } }));
      if (pctR > 0) bar.appendChild(h('div', { class: 'bar-reserved', style: { width: pctR + '%' } }));
      if (spent + reserved > limit + 1e-9) bar.classList.add('over');
    } else if (limit !== null && spent + reserved > 0) {
      bar.classList.add('over');
      bar.appendChild(h('div', { class: 'bar-spent', style: { width: '100%' } }));
    }
    return bar;
  }

  function shareNote() {
    return h('div', { class: 'share-note' },
      h('b', null, '数据去向：'),
      '参考图与玩法文字 → 模型服务（看图 / 规划）；主体参考图 → Meshy（3D 制作）；方案与工程上下文 → 模型服务（编程）。仅发送给已授权的服务，撤销授权后停止发送新内容。'
    );
  }

  function serviceBlock(service, budget, estimate, estimateLabel) {
    const b = (budget && budget[service]) || {};
    const name = service === 'openai' ? '模型服务' : 'Meshy 3D';
    const unit = svcUnit(service, budget);
    const limit = b.limit === null || b.limit === undefined ? null : Number(b.limit);
    const spent = numOr(b.spent, 0);
    const reserved = numOr(b.reserved, 0);
    const available = b.available === null || b.available === undefined
      ? (limit !== null ? Math.max(0, limit - spent - reserved) : null)
      : Number(b.available);
    const est = Number(estimate) || 0;

    const block = h('div', { class: 'svc-block' });
    block.appendChild(h('div', { class: 'svc-head' },
      h('span', { class: 'svc-name' }, icon(service === 'openai' ? 'spark' : 'cube'), name),
      h('span', { class: 'svc-unit' }, unit.label)
    ));
    block.appendChild(h('div', { class: 'svc-amount' }, fmtSvc(service, available, budget), h('small', null, '可用余额')));
    block.appendChild(renderBar(budget, service));

    const kv = h('div', { class: 'kv' });
    kv.appendChild(kvRow('限额', limit === null ? '未设置' : fmtSvc(service, limit, budget)));
    kv.appendChild(kvRow('已结算', fmtSvc(service, spent, budget)));
    kv.appendChild(kvRow('在途预留', fmtSvc(service, reserved, budget)));
    kv.appendChild(kvRow('可用余额', fmtSvc(service, available, budget)));
    kv.appendChild(kvRow('本次预计', estimateLabel, 'total'));
    block.appendChild(kv);

    if (b.blocked) block.appendChild(gapWarn('该服务当前处于阻塞状态，新的付费请求会被拦截。'));
    if (limit === null) block.appendChild(gapWarn('尚未设置本项目限额，付费调用会被拦截。'));
    else if (est > numOr(available, 0) + 1e-9) {
      block.appendChild(gapWarn('预计超出可用余额，还差 ' + fmtSvc(service, est - numOr(available, 0), budget) + '。'));
    }
    return block;
  }

  function renderBudgetMini(p) {
    const budget = p.budget || {};
    const quote = p.quote || {};
    const isLive = (p.mode || 'offline') === 'live';
    if (!isLive) return h('div', { class: 'offline-note' }, icon('shield'), '离线制作，素材保存在本机，不产生费用。');
    const planCost = numOr(quote.plan, 0);
    const codeCost = numOr(quote.code, 0);
    const meshCost = numOr(quote.meshy, 0);

    const card = h('div', { class: 'card tight' });
    card.appendChild(h('div', { class: 'card-head' },
      h('h3', null, icon('wallet'), '费用与数据'),
      h('span', { class: 'spacer' }),
      h('span', { class: 'tag tone-ember' }, '在线计费')
    ));
    card.appendChild(serviceBlock('openai', budget, codeCost,
      '编程 ' + fmtSvc('openai', codeCost, budget) + ' · 重规划 ' + fmtSvc('openai', planCost, budget)));
    card.appendChild(serviceBlock('meshy', budget, meshCost,
      '3D 制作 ' + fmtSvc('meshy', meshCost, budget)));

    const openai = budget.openai || {};
    const meshy = budget.meshy || {};
    const oa = numOr(openai.available, 0);
    const ma = numOr(meshy.available, 0);
    const shortO = codeCost > oa + 1e-9;
    const shortM = meshCost > ma + 1e-9;
    if (shortO || shortM) {
      const tips = h('div', { class: 'gap-warn', style: 'flex-direction:column;gap:6px' },
        h('div', { style: 'display:flex;gap:8px;align-items:flex-start' }, icon('alert'),
          h('span', null, '当前估算超出可用余额，直接确认可能被预算拦截。可调整项目限额或取消本轮。')),
        h('ul', { class: 'suggest-list' },
          h('li', null, '布景、目标物、动作和音效已在本地生成，不占 Meshy 积分。'),
          h('li', null, '在线制作仅提交一次主体建模和一次编程请求。'),
          h('li', null, '减少目标数量或时长不会降低单次预留。'),
          p.plan && p.plan.reductions ? h('li', null, '按方案缩减说明执行：' + truncate(p.plan.reductions, 70)) : null
        )
      );
      card.appendChild(tips);
    }
    card.appendChild(shareNote());
    return card;
  }

  function secHead(num, title, desc) {
    return h('div', { class: 'sec-head' },
      h('div', { class: 'sec-num' }, Number(num)),
      h('div', null, h('div', { class: 'sec-title' }, title), desc ? h('div', { class: 'sec-desc' }, desc) : null)
    );
  }

  function field(label, control, opts) {
    opts = opts || {};
    return h('div', { class: 'field' + (opts.span ? ' span-' + opts.span : '') },
      h('label', { class: 'field-label' }, h('span', null, label), opts.hintLabel ? h('small', null, opts.hintLabel) : null),
      control,
      opts.hint ? h('div', { class: 'field-hint' }, opts.hint) : null
    );
  }

  function inputAffix(input, prefix, suffix) {
    return h('div', { class: 'input-affix' + (prefix ? ' has-prefix' : '') + (suffix ? ' has-suffix' : '') },
      prefix ? h('span', { class: 'prefix' }, prefix) : null,
      input,
      suffix ? h('span', { class: 'suffix' }, suffix) : null
    );
  }

  function toggleRow(label, desc, checked, onchange, fkey) {
    const input = h('input', {
      type: 'checkbox', checked: !!checked, 'aria-label': label, 'data-fkey': fkey || null,
      onchange: function (e) { onchange(e.target.checked); }
    });
    return h('div', { class: 'toggle-row' },
      h('div', { class: 'toggle-text' }, h('b', null, label), desc ? h('span', null, desc) : null),
      h('label', { class: 'switch' }, input, h('span', { class: 'switch-track' }))
    );
  }

  /* ------------------------------------------------------------------------
     项目视图：外壳
     ------------------------------------------------------------------------ */

  function renderProject() {
    if (!state.project) {
      if (state.projectError) {
        return h('div', { class: 'card' },
          h('div', { class: 'planning-card' },
            h('div', { class: 'planning-art' }, icon('alert')),
            h('h3', null, '无法打开这个项目'),
            h('p', null, state.projectError),
            h('div', { class: 'run-actions', style: 'justify-content:center' },
              h('button', { class: 'btn btn-primary', type: 'button', onclick: function () { openProject(state.projectId, state.tab); } }, icon('refresh'), '重试'),
              h('a', { class: 'btn btn-secondary', href: '#/' }, icon('back'), '返回创作台')
            )
          )
        );
      }
      return h('div', { class: 'boot' }, h('span', { class: 'spinner spinner-lg', 'aria-hidden': 'true' }), h('p', null, '正在读取项目…'));
    }
    const p = state.project;
    const wrap = h('div', { class: 'project-view' });
    wrap.appendChild(renderProjectHeader(p));
    if (p.confirmed) {
      appendChildren(wrap, [renderBanners(p, state.tab !== 'chat')]);
      wrap.appendChild(renderTabs(p));
      let panel;
      if (state.tab === 'play') panel = renderPlayTab(p);
      else if (state.tab === 'chat') panel = renderChatTab(p);
      else if (state.tab === 'versions') panel = renderVersionsTab(p);
      else if (state.tab === 'budget') panel = renderBudgetTab(p);
      else panel = renderOverviewTab(p);
      wrap.appendChild(h('div', { class: 'tab-panel', role: 'tabpanel' }, panel));
    } else {
      appendChildren(wrap, [renderBanners(p, true)]);
      wrap.appendChild(renderPreConfirm(p));
    }
    return wrap;
  }

  function renderProjectHeader(p) {
    const plan = p.plan || {};
    const title = p.title || plan.title || '未命名项目';
    const cur = currentVersion(p);
    const wrap = h('div', { class: 'phead' });

    wrap.appendChild(h('a', { class: 'btn btn-ghost btn-sm', href: '#/' }, icon('back'), '创作台'));

    const thumb = h('div', { class: 'phead-thumb' });
    const im = h('img', { src: projectImageUrl(p), alt: '参考主体' });
    im.addEventListener('error', function () {
      if (im.parentNode) im.parentNode.removeChild(im);
      thumb.appendChild(icon('image', 'ic-lg'));
    });
    thumb.appendChild(im);
    wrap.appendChild(thumb);

    const sub = h('div', { class: 'phead-sub' });
    if (p.confirmed) sub.appendChild(h('span', { class: 'meta-item' }, icon('layers'), h('span', null, '阶段：' + (p.stage || '—'))));
    if (cur) sub.appendChild(h('span', { class: 'meta-item' }, icon('history'), h('span', null, '当前版本 v' + cur.n)));
    sub.appendChild(h('span', { class: 'meta-item' }, icon('clock'), h('span', null, '更新于 ' + fmtTime(p.updated))));
    if (p.workdir) sub.appendChild(h('span', { class: 'meta-item', title: p.workdir }, icon('folder'), '已保存到本机'));

    wrap.appendChild(h('div', { class: 'phead-info' },
      h('div', { class: 'phead-title-row' },
        h('h1', { class: 'phead-title' }, !p.confirmed && p.plan ? '游戏方案' : title),
        statusPill(p.status),
        h('span', { class: 'tag ' + (p.mode === 'live' ? 'tone-ember' : 'tone-slate') }, p.mode === 'live' ? '在线模式' : '离线模式')
      ),
      sub
    ));

    const actions = h('div', { class: 'phead-actions' });
    const busy = !!state.actionBusy;
    if (p.confirmed) {
      actions.appendChild(h('button', {
        class: 'btn btn-secondary btn-sm', type: 'button', disabled: busy,
        onclick: reconcileProject
      }, icon('refresh'), '对账'));
      actions.appendChild(h('button', {
        class: 'btn btn-secondary btn-sm', type: 'button', disabled: busy || p.status === 'running',
        title: p.status === 'running' ? '当前正在生成，请先停止或等待本轮结束' : '基于当前工作目录重新构建并导出一个新版本',
        onclick: exportProject
      }, icon('cube'), '重新导出'));
    }
    if (p.workdir) {
      actions.appendChild(h('button', {
        class: 'btn btn-secondary btn-sm', type: 'button', disabled: busy, title: p.workdir,
        onclick: openWorkdir
      }, icon('folder'), '打开工程目录'));
    }
    if (p.confirmed && state.tab === 'play') {
      wrap.appendChild(h('details', { class: 'project-tools' },
        h('summary', null, '工程操作', icon('chevron')), actions));
    } else wrap.appendChild(actions);
    return wrap;
  }

  function renderBanners(p, includeConflict) {
    const nodes = [];
    const busy = !!state.actionBusy;

    if (includeConflict && ((Array.isArray(p.conflicts) && p.conflicts.length) || p.status === 'conflict')) {
      nodes.push(renderConflictCard(p));
    }

    if (state.actionError) {
      nodes.push(banner('danger', 'alert', '上一步操作未完成', state.actionError, [
        h('button', { class: 'btn btn-ghost btn-sm', type: 'button', onclick: function () { state.actionError = ''; render({ preserve: true }); } }, '知道了'),
        p.confirmed ? h('button', { class: 'btn btn-secondary btn-sm', type: 'button', onclick: function () { setTab('budget'); } }, icon('wallet'), '查看预算与账目') : null
      ].filter(Boolean)));
    }

    if (p.status === 'blocked') {
      const acts = [
        h('button', { class: 'btn btn-soft btn-sm', type: 'button', disabled: busy, onclick: openLimitsModal }, icon('target'), '调整本项目限额'),
        p.confirmed ? h('button', { class: 'btn btn-secondary btn-sm', type: 'button', onclick: function () { setTab('budget'); } }, icon('wallet'), '查看预算与账目') : null,
        h('button', { class: 'btn btn-secondary btn-sm', type: 'button', disabled: busy, onclick: reconcileProject }, icon('refresh'), '对账'),
        h('button', { class: 'btn btn-secondary btn-sm', type: 'button', disabled: busy, onclick: function () { navigate('#/settings'); } }, icon('gear'), '去设置授权 / 限额'),
        h('button', { class: 'btn btn-primary btn-sm', type: 'button', disabled: busy, onclick: resumeRun }, icon('play'), '继续本轮')
      ].filter(Boolean);
      nodes.push(banner('danger', 'alert', '本轮已阻塞', p.error || '预算、授权或账目需要处理，新的付费请求已停止。已完成的工作与在途任务均已保留；处理后可继续本轮。', acts));
    } else if (p.status === 'paused') {
      nodes.push(banner('warn', 'clock', '本轮已暂停', p.error || '新任务已停止；已发出的远端任务仍会继续并结算费用。可继续本轮，或回退到历史版本。', [
        h('button', { class: 'btn btn-primary btn-sm', type: 'button', disabled: busy, onclick: resumeRun }, icon('play'), '继续本轮'),
        p.confirmed ? h('button', { class: 'btn btn-secondary btn-sm', type: 'button', onclick: function () { setTab('versions'); } }, icon('history'), '查看版本') : null,
        h('button', { class: 'btn btn-secondary btn-sm', type: 'button', disabled: busy, onclick: reconcileProject }, icon('refresh'), '对账')
      ].filter(Boolean)));
    } else if (p.status === 'cancelled') {
      nodes.push(banner('muted', 'x', '项目已取消', p.error || '后续步骤已停止，已发生的费用保留在账目中，不会退回。', [
        p.confirmed ? h('button', { class: 'btn btn-secondary btn-sm', type: 'button', onclick: function () { setTab('budget'); } }, icon('wallet'), '查看账目') : null
      ].filter(Boolean)));
    } else if (p.status === 'draft') {
      const cur = currentVersion(p);
      nodes.push(banner('warn', 'alert', '草稿版本 · 存在已知核心缺失',
        (cur && cur.reason) || p.error || '本版保留了可检查与试玩的草稿，但核心机制或主体尚未满足玩法要求，不能视为可交付成品。',
        [
          h('button', { class: 'btn btn-secondary btn-sm', type: 'button', onclick: function () { setTab('play'); } }, icon('gamepad'), '查看试玩与差异'),
          h('button', { class: 'btn btn-soft btn-sm', type: 'button', onclick: function () { setTab('chat'); } }, icon('chat'), '去对话修改')
        ]));
    } else if (p.error) {
      nodes.push(banner('danger', 'alert', '需要处理', p.error, [
        p.confirmed ? h('button', { class: 'btn btn-secondary btn-sm', type: 'button', onclick: function () { setTab('budget'); } }, icon('wallet'), '查看预算与账目') : null,
        h('button', { class: 'btn btn-secondary btn-sm', type: 'button', disabled: busy, onclick: reconcileProject }, icon('refresh'), '对账'),
        h('button', { class: 'btn btn-secondary btn-sm', type: 'button', disabled: busy, onclick: openLimitsModal }, icon('target'), '调整限额'),
        h('button', { class: 'btn btn-secondary btn-sm', type: 'button', disabled: busy, onclick: function () { navigate('#/settings'); } }, icon('gear'), '去设置')
      ].filter(Boolean)));
    }
    return nodes;
  }

  function renderTabs(p) {
    const conflicts = Array.isArray(p.conflicts) ? p.conflicts.length : 0;
    const versions = versionsOf(p).length;
    const ledger = Array.isArray(p.ledger) ? p.ledger : [];
    const pending = ledger.filter(function (e) { return ledgerStatusMeta(e.status).label === '待核对'; }).length;
    return h('div', { class: 'tabs', role: 'tablist', 'aria-label': '项目视图' }, TABS.map(function (t) {
      let badge = null;
      if (t.key === 'versions' && versions) badge = { text: String(versions) };
      if (t.key === 'chat' && (conflicts || p.status === 'conflict')) badge = { text: '冲突', alert: true };
      if (t.key === 'budget' && pending) badge = { text: String(pending), alert: true };
      const active = state.tab === t.key;
      return h('button', {
        class: 'tab' + (active ? ' active' : ''), type: 'button', role: 'tab', 'aria-selected': active ? 'true' : 'false',
        onclick: function () { setTab(t.key); }
      }, icon(t.icon), h('span', null, t.label), badge ? h('span', { class: 'tab-badge' + (badge.alert ? ' alert' : '') }, badge.text) : null);
    }));
  }

  function setTab(tab) {
    if (state.tab === tab) return;
    const prev = state.tab;
    state.tab = tab;
    if (prev === 'play') {
      state.previewLoaded = false;
      state.previewVersion = null;
    }
    if (state.projectId) history.replaceState(null, '', '#/p/' + encodeURIComponent(state.projectId) + '/' + tab);
    if (tab === 'chat') state.chat.scrollBottom = true;
    if (tab === 'budget') state.budgetDraft.touched = false;
    render({ preserve: true });
  }

  /* ------------------------------------------------------------------------
     项目操作
     ------------------------------------------------------------------------ */

  async function runPlan(promptOverride) {
    const p = state.project;
    if (!p) return;
    const id = p.id;
    state.actionBusy = 'plan';
    state.actionError = '';
    render({ preserve: true });
    try {
      const body = promptOverride !== null && promptOverride !== undefined ? { prompt: promptOverride } : {};
      const updated = await api('/api/projects/' + encodeURIComponent(id) + '/plan', { method: 'POST', body: body });
      if (state.projectId !== id) return;
      state.actionBusy = '';
      state.planDraft = null;
      state.planBase = null;
      state.planDirty = false;
      applyProject(updated);
      render({ preserve: true });
      schedulePoll();
      if (updated.status === 'blocked') toast('规划被阻塞：' + (updated.error || '请查看原因'), 'error', 5200);
      else if (updated.status === 'planned') toast('方案已生成，请核对后确认', 'success');
    } catch (e) {
      if (state.projectId !== id) return;
      state.actionBusy = '';
      state.actionError = e.message || '规划失败';
      try {
        const fresh = await api('/api/projects/' + encodeURIComponent(id));
        if (state.projectId === id) {
          state.planDraft = null;
          state.planBase = null;
          state.planDirty = false;
          applyProject(fresh);
        }
      } catch (e2) { /* ignore */ }
      render({ preserve: true });
      toast('规划未完成：' + state.actionError, 'error', 5600);
    }
  }

  async function doAction(action, body, opts) {
    opts = opts || {};
    const p = state.project;
    if (!p) return null;
    if (state.actionBusy) return null;
    const pid = p.id;
    state.actionBusy = action;
    state.actionError = '';
    render({ preserve: true });
    try {
      const updated = await api('/api/projects/' + encodeURIComponent(pid) + '/' + action, { method: 'POST', body: body || {} });
      if (state.projectId !== pid) return null;
      state.actionBusy = '';
      if (action === 'save' || action === 'plan') {
        state.planDirty = false;
        state.planDraft = null;
        state.planBase = null;
      }
      if (action === 'limits') state.budgetDraft.touched = false;
      if (updated && typeof updated === 'object') applyProject(updated);
      if (opts.tab) {
        state.tab = opts.tab;
        if (state.projectId) history.replaceState(null, '', '#/p/' + encodeURIComponent(pid) + '/' + opts.tab);
      }
      render({ preserve: true });
      schedulePoll();
      if (opts.success) toast(typeof opts.success === 'function' ? opts.success(updated) : opts.success, 'success');
      if (updated && updated.status === 'blocked') toast('已阻塞：' + (updated.error || '请查看原因'), 'error', 5200);
      else if (updated && updated.status === 'conflict') toast('检测到手改冲突，请选择保留方式', 'info', 4200);
      return updated;
    } catch (e) {
      if (state.projectId !== pid) return null;
      state.actionBusy = '';
      state.actionError = e.message || '操作失败';
      try {
        const fresh = await api('/api/projects/' + encodeURIComponent(pid));
        if (state.projectId === pid) applyProject(fresh);
      } catch (e2) { /* ignore */ }
      render({ preserve: true });
      toast((opts.errorPrefix || '操作未完成：') + (e.message || '未知错误'), 'error', 5600);
      return null;
    }
  }

  async function savePlan() {
    const plan = collectPlan();
    if (!plan) return;
    await doAction('save', { plan: plan }, { success: '方案已保存，估算已更新', errorPrefix: '保存失败：' });
  }

  async function confirmPlan() {
    const plan = collectPlan();
    if (!plan) return;
    const updated = await doAction('confirm', { plan: plan }, { errorPrefix: '无法确认：' });
    if (updated) {
      state.tab = 'overview';
      if (state.projectId) history.replaceState(null, '', '#/p/' + encodeURIComponent(state.projectId) + '/overview');
      render({ scrollTo: 'top' });
      toast(updated.status === 'running' ? '已确认方案，开始生成…' : '已确认方案', 'success');
    }
  }

  async function cancelProject() {
    const p = state.project;
    if (!p) return;
    const ok = await confirmDialog({
      title: '取消这个项目？',
      message: '取消后将停止后续步骤。',
      note: '已发生的看图和规划费用会保留在账目中，不会退回；已提交的远端任务仍会继续结算。',
      confirmText: '确认取消项目', cancelText: '再想想', danger: true
    });
    if (!ok) return;
    await doAction('cancel', {}, { success: '项目已取消，已发生费用保留在账目中' });
  }

  async function stopRun() {
    const ok = await confirmDialog({
      title: '停止本轮生成？',
      message: '停止后将不再派发新任务。远端已提交任务请通过对账核实。',
      note: '已提交的远端任务会继续跟踪并结算费用；草稿与已完成资产都会保留，之后可继续本轮或切回历史版本。',
      confirmText: '停止本轮', cancelText: '继续生成', danger: true
    });
    if (!ok) return;
    await doAction('stop', {}, { success: '已停止本轮；已提交的远端任务仍会跟踪与结算' });
  }

  async function resumeRun() {
    await doAction('resume', {}, { success: '已继续本轮，从未完成步骤恢复' });
  }

  async function reconcileProject() {
    await doAction('reconcile', {}, { success: '对账完成，账目已更新', errorPrefix: '对账失败：' });
  }

  async function exportProject() {
    const ok = await confirmDialog({
      title: '从工作目录重新导出？',
      message: '将基于当前工作目录重新构建工程并导出一个新版本，复用已有资产。',
      note: '不会触发付费重生成；工作目录中的手改会被检查并保留。',
      confirmText: '重新导出'
    });
    if (!ok) return;
    await doAction('export', {}, { success: '已提交重新导出', errorPrefix: '重新导出失败：' });
  }

  async function openWorkdir() {
    await doAction('open', {}, { success: '已请求在文件管理器中打开工程目录', errorPrefix: '打开失败：' });
  }

  async function rollbackTo(v) {
    const p = state.project;
    if (!p) return;
    const ok = await confirmDialog({
      title: '回退到 v' + v.n + '？',
      message: '工作目录将恢复为 v' + v.n + ' 的工程、游戏配置与资产引用；被回退的版本仍保留，可再次查看。',
      note: '累计费用、在途预留、当前服务授权与项目限额不会回退；回退本身不触发付费重生成。',
      confirmText: '确认回退'
    });
    if (!ok) return;
    state.selectedVersion = null;
    state.previewLoaded = false;
    state.previewVersion = null;
    await doAction('rollback', { version: Number(v.n) }, { success: '已回退到 v' + v.n, errorPrefix: '回退失败：' });
  }

  function openLimitsModal() {
    const p = state.project;
    if (!p) return;
    const budget = p.budget || {};
    const oIn = h('input', {
      class: 'input', type: 'number', min: '0', step: '0.01', placeholder: '未设置',
      value: budget.openai && budget.openai.limit !== null && budget.openai.limit !== undefined ? String(budget.openai.limit) : ''
    });
    const mIn = h('input', {
      class: 'input', type: 'number', min: '0', step: '1', placeholder: '未设置',
      value: budget.meshy && budget.meshy.limit !== null && budget.meshy.limit !== undefined ? String(budget.meshy.limit) : ''
    });
    let busy = false;
    const ok = h('button', { class: 'btn btn-primary', type: 'button' }, icon('check'), '更新限额');
    const cancel = h('button', { class: 'btn btn-secondary', type: 'button', onclick: function () { if (!busy) closeModal(); } }, '取消');
    ok.addEventListener('click', async function () {
      if (busy) return;
      let o, m;
      try {
        o = parseLimitInput(oIn.value, '模型服务限额');
        m = parseLimitInput(mIn.value, 'Meshy 限额');
      } catch (e) {
        toast(e.message, 'error');
        return;
      }
      busy = true;
      modalState.busy = true;
      ok.classList.add('btn-busy');
      ok.disabled = true;
      cancel.disabled = true;
      const res = await doAction('limits', { openai: o, meshy: m }, { success: '本项目限额已更新', errorPrefix: '更新限额失败：' });
      busy = false;
      modalState.busy = false;
      if (res) {
        closeModal();
      } else {
        ok.classList.remove('btn-busy');
        ok.disabled = false;
        cancel.disabled = false;
      }
    });
    openModal({
      title: '调整本项目限额',
      body: h('div', null,
        h('p', { class: 'modal-msg' }, '只影响当前项目；美元与积分分开计算，不相加、不互相借用。留空会阻止付费请求。'),
        h('div', { class: 'grid-2', style: 'margin-top:14px' },
          h('div', { class: 'field' }, h('label', { class: 'field-label' }, '模型服务限额（USD）'), oIn),
          h('div', { class: 'field' }, h('label', { class: 'field-label' }, 'Meshy 限额（积分）'), mIn)
        ),
        h('p', { class: 'modal-note' }, '提高限额后，如果项目因预算阻塞，可回到进度页点击「继续本轮」。')
      ),
      footer: [cancel, ok]
    });
  }

  /* ------------------------------------------------------------------------
     确认前：规划中 / 阻塞 / 方案编辑
     ------------------------------------------------------------------------ */

  function renderPreConfirm(p) {
    const busy = state.actionBusy;
    if (!p.plan) {
      if (p.status === 'running' || busy === 'plan') return renderPlanning(p);
      return renderPlanBlocked(p);
    }
    return renderPlanEditor(p);
  }

  function renderPlanning(p) {
    const card = h('div', { class: 'card' },
      h('div', { class: 'planning-card' },
        h('div', { class: 'planning-art' }, h('span', { class: 'spinner spinner-lg', 'aria-hidden': 'true' })),
        h('h3', null, '正在看图并规划玩法…'),
        h('p', null, '正在提取主体的轮廓、主色与标志部件，结合你的玩法描述匹配身份、核心机制与关卡布局，并估算资产与费用。'),
        h('div', { class: 'planning-steps' },
          h('span', { class: 'planning-step active' }, h('span', { class: 'spinner', style: 'width:12px;height:12px;border-width:2px' }), '提取主体特征'),
          h('span', { class: 'planning-step' }, icon('target'), '匹配身份与玩法'),
          h('span', { class: 'planning-step' }, icon('wallet'), '估算资产与费用')
        ),
        p.prompt ? h('div', { class: 'quote-prompt', style: 'max-width:520px;width:100%;text-align:left' }, p.prompt) : null,
        h('p', { style: 'margin-top:10px;font-size:12.5px;color:var(--faint)' }, '关闭页面不会丢失项目；稍后可在「我的项目」中回到这里继续查看。')
      )
    );
    return h('div', { class: 'plan-layout' }, h('div', { class: 'plan-main' }, card), h('div', { class: 'plan-side' }, renderSubjectCard(p)));
  }

  function renderPlanBlocked(p) {
    const err = state.actionError || p.error || '规划尚未完成。请检查服务授权与项目限额后重试。';
    const busy = !!state.actionBusy;
    const main = h('div', { class: 'plan-main' });

    main.appendChild(h('div', { class: 'card' },
      h('div', { class: 'plan-intro', style: 'margin-bottom:14px' },
        h('div', { class: 'plan-intro-ic', style: 'background:var(--rose-soft);border-color:rgba(255,99,119,.35);color:var(--rose)' }, icon('alert')),
        h('div', { class: 'plan-intro-body' },
          h('div', { style: 'font-size:18px;font-weight:800;color:var(--text)' }, '还不能开始规划'),
          h('div', { class: 'plan-intro-sub' }, '项目已保存，但规划没有完成。未授权的图片不会发送，未设限的付费调用也不会发出。')
        )
      ),
      h('div', { class: 'form-error', role: 'alert' }, icon('alert'), h('span', null, err)),
      h('div', { class: 'run-actions' },
        h('button', { class: 'btn btn-primary' + (busy ? ' btn-busy' : ''), type: 'button', disabled: busy, onclick: function () { state.planDraft = null; state.planDirty = false; runPlan(null); } }, busy ? '正在重新规划…' : '重新规划', busy ? null : icon('refresh')),
        h('button', { class: 'btn btn-secondary', type: 'button', disabled: busy, onclick: openLimitsModal }, icon('target'), '调整本项目限额'),
        h('button', { class: 'btn btn-secondary', type: 'button', onclick: function () { navigate('#/settings'); } }, icon('gear'), '去设置授权 / 限额'),
        h('button', { class: 'btn btn-ghost', type: 'button', disabled: busy, onclick: cancelProject, style: 'color:var(--rose)' }, icon('x'), '取消项目')
      )
    ));

    main.appendChild(h('div', { class: 'card' },
      h('div', { class: 'card-head' }, h('h3', null, icon('image'), '参考图与玩法描述')),
      h('div', { style: 'display:flex;gap:14px;align-items:flex-start;flex-wrap:wrap' },
        h('div', { style: 'width:150px;flex:none;border-radius:12px;overflow:hidden;border:1px solid var(--line);background:var(--panel-2)' },
          h('img', { src: projectImageUrl(p), alt: '参考主体', style: 'display:block;width:100%;height:auto', onerror: function (e) { e.target.style.display = 'none'; } })
        ),
        h('div', { style: 'flex:1;min-width:200px;font-size:13.5px;line-height:1.7;color:var(--text);white-space:pre-wrap;word-break:break-word' }, p.prompt || '（未填写玩法描述）')
      )
    ));

    main.appendChild(h('div', { class: 'card' },
      h('div', { class: 'card-head' }, h('h3', null, icon('target'), '本项目限额'), h('span', { class: 'spacer' }), h('span', { class: 'card-sub' }, '按服务分别设置，留空会阻止付费请求')),
      renderLimitEditor(p)
    ));

    return h('div', { class: 'plan-layout' }, main, h('div', { class: 'plan-side' }, renderSubjectCard(p), renderBudgetMini(p)));
  }

  function ensurePlanDraft(p) {
    const planStr = p.plan ? JSON.stringify(p.plan) : null;
    if (!state.planDraft || (!state.planDirty && state.planBase !== planStr)) {
      state.planDraft = deepCopy(p.plan || {});
      state.planBase = planStr;
      state.planDirty = false;
    }
    const d = state.planDraft;
    if (!Array.isArray(d.checks)) d.checks = [];
    if (!d.checks.length) d.checks = [''];
    if (d.speed === undefined || d.speed === null) d.speed = 5;
    if (d.duration === undefined || d.duration === null) d.duration = 60;
    if (d.count === undefined || d.count === null) d.count = 3;
    if (!d.color) d.color = '#ff8a3d';
  }

  function markPlanDirty() {
    state.planDirty = true;
    const hint = document.querySelector('[data-plan-dirty]');
    if (hint) hint.hidden = false;
    const d = state.planDraft;
    if (!d) return;
    const summary = document.querySelector('.subject-meta');
    if (summary) {
      const goal = document.querySelector('[data-goal]');
      if (goal) goal.textContent = d.goal || '待填写';
      summary.querySelector('b').textContent = d.subject || '未命名主体';
      summary.querySelector('.subject-color').style.backgroundColor = validHex(d.color);
      summary.querySelector('[data-role]').textContent = ROLE_LABELS[d.role] || d.role;
      summary.querySelector('[data-mechanic]').textContent = MECHANIC_LABELS[d.mechanic] || d.mechanic;
    }
  }

  function draftInput(key, label, type, attrs) {
    const d = state.planDraft;
    const props = {
      class: 'input', type: type || 'text', 'aria-label': label, 'data-fkey': 'plan-' + key,
      value: d[key] === null || d[key] === undefined ? '' : String(d[key]),
      oninput: function (e) { d[key] = e.target.value; markPlanDirty(); }
    };
    if (attrs) {
      for (const k of Object.keys(attrs)) {
        if (k === 'class') props.class = 'input ' + attrs[k];
        else props[k] = attrs[k];
      }
    }
    return h('input', props);
  }

  function draftTextarea(key, label, placeholder, rows) {
    const d = state.planDraft;
    return h('textarea', {
      class: 'textarea', rows: rows || 2, placeholder: placeholder || '', 'aria-label': label, 'data-fkey': 'plan-' + key,
      value: d[key] === null || d[key] === undefined ? '' : String(d[key]),
      oninput: function (e) { d[key] = e.target.value; markPlanDirty(); }
    });
  }

  function segControl(key, options) {
    const d = state.planDraft;
    const wrap = h('div', { class: 'seg', role: 'group', 'aria-label': key });
    const buttons = [];
    function paint() {
      buttons.forEach(function (b) {
        const on = d[key] === b.dataset.val;
        b.classList.toggle('active', on);
        b.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
    }
    options.forEach(function (opt) {
      const b = h('button', {
        class: 'seg-opt', type: 'button', dataset: { val: opt.value }, 'data-fkey': 'plan-' + key + '-' + opt.value,
        onclick: function () {
          const old = d[key];
          d[key] = opt.value;
          if (key === 'role' && (old === 'vehicle' || opt.value === 'vehicle')) {
            d.controls = opt.value === 'vehicle' ? '空格开局，W 加速，S 制动或倒车，A/D 转向，行驶中空格刹车，R 重开' : '空格开始，WASD 移动，鼠标拖动旋转视角，滚轮缩放，R 重开';
            const field = document.querySelector('[data-fkey="plan-controls"]');
            if (field) field.value = d.controls;
          }
          markPlanDirty(); paint();
        }
      }, opt.icon ? icon(opt.icon) : null, h('b', null, opt.label), opt.desc ? h('small', null, opt.desc) : null);
      buttons.push(b);
      wrap.appendChild(b);
    });
    state.segPaint[key] = paint;
    paint();
    return wrap;
  }

  function colorField() {
    const d = state.planDraft;
    const initial = validHex(d.color);
    const pick = h('input', {
      class: 'color-pick', type: 'color', 'aria-label': '选择主体主色', value: initial,
      oninput: function (e) { d.color = e.target.value; hex.value = e.target.value; markPlanDirty(); }
    });
    const hex = h('input', {
      class: 'input', type: 'text', maxlength: '7', 'aria-label': '主体主色（十六进制）', 'data-fkey': 'plan-color-text',
      value: d.color === null || d.color === undefined ? '' : String(d.color),
      oninput: function (e) {
        d.color = e.target.value;
        if (/^#[0-9a-fA-F]{6}$/.test(e.target.value)) pick.value = e.target.value.toLowerCase();
        markPlanDirty();
      }
    });
    return h('div', { class: 'color-field' }, pick, hex);
  }

  function renderChecksEditor() {
    const d = state.planDraft;
    const list = h('div', { class: 'check-list' });
    d.checks.forEach(function (item, i) {
      const input = h('input', {
        class: 'input', type: 'text', 'aria-label': '试玩检查项 ' + (i + 1), 'data-fkey': 'plan-check-' + i,
        value: item === null || item === undefined ? '' : String(item),
        placeholder: '例如：靠近能量晶体时能被拾取并计数',
        oninput: function (e) { d.checks[i] = e.target.value; markPlanDirty(); }
      });
      const del = h('button', {
        class: 'btn btn-ghost btn-icon btn-sm', type: 'button', title: '删除这一条', 'aria-label': '删除检查项 ' + (i + 1),
        onclick: function () {
          d.checks.splice(i, 1);
          if (!d.checks.length) d.checks.push('');
          state.focusAfter = 'plan-check-' + Math.min(i, d.checks.length - 1);
          markPlanDirty();
          render({ preserve: true });
        }
      }, icon('trash'));
      list.appendChild(h('div', { class: 'check-row' }, h('span', { class: 'check-idx' }, String(i + 1)), input, del));
    });
    const add = h('button', {
      class: 'btn btn-secondary btn-sm', type: 'button', style: 'align-self:flex-start;margin-top:2px',
      onclick: function () {
        d.checks.push('');
        state.focusAfter = 'plan-check-' + (d.checks.length - 1);
        markPlanDirty();
        render({ preserve: true });
      }
    }, icon('plus'), '添加检查项');
    return h('div', null, list, add);
  }

  function collectPlan() {
    const d = state.planDraft || {};
    function fail(msg, fkey) {
      toast(msg, 'error', 4200);
      if (fkey) state.focusAfter = fkey;
      render({ preserve: true });
      if (fkey) document.querySelector('[data-fkey="' + cssEscape(fkey) + '"]')?.scrollIntoView({block: 'center'});
      return null;
    }
    const title = String(d.title || '').trim();
    if (!title) return fail('请填写方案标题', 'plan-title');
    const subject = String(d.subject || '').trim();
    if (!subject) return fail('请填写主体名称', 'plan-subject');
    const color = String(d.color || '').trim();
    if (!/^#[0-9a-fA-F]{6}$/.test(color)) return fail('主体主色需要是 #rrggbb 格式，例如 #ff8a3d', 'plan-color-text');
    const yaw = Number(d.yaw_degrees || 0);
    if (!isFinite(yaw) || Math.abs(yaw) > 360) return fail('模型朝向请填写 -360 到 360 度', 'plan-yaw_degrees');
    const speed = Number(d.speed);
    if (!isFinite(speed) || speed < 1 || speed > 25) return fail('移动速度需要是 1–25 之间的数字（m/s）', 'plan-speed');
    const duration = Number(d.duration);
    if (!isFinite(duration) || duration < 5 || duration > 600) return fail('单局时长需要是 5–600 之间的秒数', 'plan-duration');
    const count = Number(d.count);
    if (!isFinite(count) || count < 1 || count > 12 || Math.floor(count) !== count) return fail('目标数量需要是 1–12 的整数', 'plan-count');
    const checks = (Array.isArray(d.checks) ? d.checks : []).map(function (x) { return String(x == null ? '' : x).trim(); }).filter(Boolean);
    if (!checks.length) return fail('至少保留一条人工试玩检查项', 'plan-check-0');
    return {
      title: title,
      subject: subject,
      features: String(d.features || '').trim(),
      color: color.toLowerCase(),
      role: ['player', 'item', 'vehicle', 'enemy'].indexOf(d.role) >= 0 ? d.role : 'player',
      actions: String(d.actions || '').trim(),
      core_action: !!d.core_action,
      mechanic: ['collect', 'unlock', 'race', 'avoid'].indexOf(d.mechanic) >= 0 ? d.mechanic : 'collect',
      camera: d.camera === 'top' ? 'top' : 'follow',
      world: String(d.world || '').trim(),
      controls: String(d.controls || '').trim(),
      goal: String(d.goal || '').trim(),
      rules: String(d.rules || '').trim(),
      success: String(d.success || '').trim(),
      failure: String(d.failure || '').trim(),
      restart: String(d.restart || '').trim(),
      speed: speed,
      yaw_degrees: yaw,
      duration: Math.round(duration),
      count: Math.round(count),
      checks: checks,
      reductions: String(d.reductions || '').trim()
    };
  }

  function planAssetItems(plan) {
    const role = plan.role || 'player';
    const subject = String(plan.subject || '参考主体').trim() || '参考主体';
    const features = String(plan.features || '').trim();
    const count = numOr(plan.count, 1);
    const mech = MECHANIC_LABELS[plan.mechanic] || '核心';
    const items = [];
    const live = state.project.mode === 'live';
    items.push({
      icon: 'cube', kind: live ? 'paid' : 'proc', source: live ? '付费新建 · 3D' : '本地参考图代理', name: subject + ' 模型',
      detail: !live ? '原图贴在简化的三维物体上。此版本可试玩，将标为草稿。' : 'Meshy 单图转 3D，保留' + (features ? '「' + truncate(features, 44) + '」' : '轮廓、主色与标志部件') + '；优先分配生成预算，并承担「' + mech + '」玩法功能。'
    });
    let actionDetail = '';
    if (role === 'player') actionDetail = '程序动作提供移动、转向与拾取反馈';
    else if (role === 'vehicle') actionDetail = '载具姿态与驾驶反馈：加速、转向与碰撞';
    else if (role === 'enemy') actionDetail = '巡逻与追击的部件运动或程序动画';
    else actionDetail = '道具程序动画：悬浮、旋转与使用反馈';
    items.push({
      icon: 'wand', kind: 'simplify',
      source: plan.core_action ? '需独立动作 · 草稿' : '程序动画',
      name: '主体动作',
      detail: actionDetail + (plan.core_action
        ? '；属于核心动作，缺失会让玩法失效，将保留为草稿。'
        : '；可按需降级为部件运动或程序动画，并在版本中标出原计划、实际效果及影响，可单独重做。')
    });
    items.push({
      icon: 'target', kind: 'proc', source: '程序生成', name: '目标物 × ' + fmtNum(count, 0),
      detail: '与「' + mech + '」机制配套的可交互物件，使用程序几何与材质，摆放位置按方案布局生成。'
    });
    items.push({
      icon: 'map', kind: 'reuse', source: '程序生成 / 复用', name: '场景与关键布景',
      detail: '地形、灯光与模块化构件复用模板；出生点、镜头与目标物位置按玩法摆放，材质与主体协调。'
    });
    items.push({
      icon: 'code', kind: live ? 'paid' : 'proc', source: live ? '付费新建 · 代码' : '离线规则模板', name: '玩法逻辑与界面',
      detail: '复用移动、镜头、交互与状态管理，按描述编写差异化规则；显示操作提示与必要信息，结算时给出结果与重开方式。'
    });
    items.push({
      icon: 'zap', kind: 'proc', source: '程序生成 · 免费', name: '基础音效',
      detail: '操作、关键行为、结算与重开提示音，使用程序合成，不产生外部费用。'
    });
    return items;
  }

  function planAssetList(plan) {
    return h('div', { class: 'asset-list' }, planAssetItems(plan).map(function (it) {
      const tone = it.kind === 'paid' ? 'tone-ember' : it.kind === 'reuse' ? 'tone-sky' : it.kind === 'simplify' ? 'tone-violet' : 'tone-mint';
      return h('div', { class: 'asset-row ' + it.kind },
        h('div', { class: 'asset-ic' }, icon(it.icon)),
        h('div', { class: 'asset-info' },
          h('div', { class: 'asset-name' }, it.name, h('span', { class: 'tag ' + tone }, it.source)),
          h('div', { class: 'asset-detail' }, it.detail)
        )
      );
    }));
  }

  function renderSubjectCard(p) {
    const d = state.planDraft || p.plan || {};
    const plan = p.plan || {};
    const name = d.subject || plan.subject || p.title || '主体';
    const role = d.role || plan.role || 'player';
    const mech = d.mechanic || plan.mechanic || 'collect';
    const color = validHex(d.color || plan.color);
    const card = h('div', { class: 'card tight' });
    card.appendChild(h('div', { class: 'card-head' }, h('h3', null, icon('image'), '参考主体')));
    const imgBox = h('div', { class: 'subject-img' });
    const im = h('img', { src: projectImageUrl(p), alt: '参考主体' });
    im.addEventListener('error', function () {
      if (im.parentNode) im.parentNode.removeChild(im);
      imgBox.appendChild(icon('image', 'ic-lg'));
    });
    imgBox.appendChild(im);
    card.appendChild(imgBox);
    card.appendChild(h('div', { class: 'subject-meta' },
      h('div', { class: 'subject-line' },
        h('span', { class: 'subject-color', style: { background: color } }),
        h('b', null, name)
      ),
      h('div', { class: 'subject-line' },
        h('span', { class: 'tag tone-mint', 'data-role': '' }, ROLE_LABELS[role] || role),
        h('span', { class: 'tag tone-amber', 'data-mechanic': '' }, MECHANIC_LABELS[mech] || mech)
      )
    ));
    card.appendChild(h('div', { class: 'quote-prompt' }, p.prompt || '（未填写玩法描述）'));
    if (d.goal) card.appendChild(h('div', { class: 'goal-summary' }, h('b', null, '通关目标'), h('span', { 'data-goal': '' }, d.goal)));
    return card;
  }

  async function replanFromInput() {
    const text = String(state.replanText || '').trim();
    if (text.length < 2) {
      toast('请先写下调整后的玩法描述', 'error');
      state.focusAfter = 'replan-prompt';
      render({ preserve: true });
      return;
    }
    const offline = (state.project && state.project.mode) !== 'live';
    const ok = await confirmDialog({
      title: '重新规划方案？',
      message: '将按新的描述重新调用看图与规划，并用新方案替换当前方案（未保存的修改会被覆盖）。',
      note: offline ? '当前为离线模式，重新规划免费。' : '在线模式会按模型服务计费并记入本项目账目；已发生费用不会清除。',
      confirmText: '重新规划'
    });
    if (!ok) return;
    state.planDirty = false;
    state.planDraft = null;
    state.planBase = null;
    runPlan(text);
  }

  function renderPlanEditor(p) {
    ensurePlanDraft(p);
    state.segPaint = {};
    const d = state.planDraft;
    const busy = state.actionBusy;
    const offline = (p.mode || 'offline') !== 'live';
    const main = h('div', { class: 'plan-main' });

    // 使用顶部操作条，避免遮住下方的编辑内容。
    main.appendChild(h('div', { class: 'plan-actions' },
      h('span', { class: 'plan-action-title' }, icon('file'), '审阅方案'),
      h('span', { class: 'spacer' }),
      h('span', { class: 'tag tone-amber', 'data-plan-dirty': '', hidden: !state.planDirty }, '待保存'),
      h('button', {
        class: 'btn btn-secondary' + (busy === 'save' ? ' btn-busy' : ''), type: 'button', disabled: !!busy, 'data-save-btn': '',
        onclick: savePlan
      }, busy === 'save' ? '保存中…' : '保存方案', busy === 'save' ? null : icon('check')),
      h('button', {
        class: 'btn btn-primary btn-lg' + (busy === 'confirm' ? ' btn-busy' : ''), type: 'button', disabled: !!busy,
        onclick: confirmPlan
      }, busy === 'confirm' ? '正在确认…' : '确认并生成', busy === 'confirm' ? null : icon('arrow'))
    ));

    main.appendChild(h('div', { class: 'plan-summary' },
      h('label', { class: 'field-label', for: 'plan-title' }, '游戏名称'),
      draftInput('title', '方案标题', 'text', { class: 'title-input', id: 'plan-title', placeholder: '给游戏起个名字' }),
      h('div', { class: 'plan-intro-sub' }, '确认后开始制作游戏。你可以先调整下方选项。')
    ));

    // 01 主体
    main.appendChild(h('div', { class: 'card' },
      secHead('01', '主体与玩法'),
      h('details', { class: 'fold subject-options', 'data-fold': 'subject' },
        h('summary', null, icon('chevron'), '主体名称、颜色与模型朝向'),
        h('div', { class: 'grid-3 fold-body' },
          field('主体名称', draftInput('subject', '主体名称', 'text', { placeholder: '例如：小探险车' })),
          field('主体主色', colorField()),
          field('模型朝向（度）', draftInput('yaw_degrees', '模型朝向', 'number', { min: '-360', max: '360', step: '1', placeholder: '0' }), { hint: '车头反向时可设为 180°' })
        )
      ),
      h('div', { class: 'field', style: 'margin-top:14px' },
        h('label', { class: 'field-label' }, '玩法身份'),
        segControl('role', ROLE_OPTIONS)
      ),
      h('div', { class: 'field', style: 'margin-top:14px' },
        h('label', { class: 'field-label' }, '核心机制'),
        segControl('mechanic', MECHANIC_OPTIONS),
        h('div', { class: 'field-hint' },
          h('button', {
            class: 'link-btn', type: 'button', style: 'margin-left:6px',
            onclick: function () {
              d.mechanic = DEFAULT_MECHANIC[d.role] || 'collect';
              if (state.segPaint.mechanic) state.segPaint.mechanic();
              markPlanDirty();
            }
          }, '按身份填入推荐机制')
        )
      ),
      h('div', { class: 'field', style: 'margin-top:14px' },
        h('label', { class: 'field-label' }, '保留的识别特征'),
        draftTextarea('features', '保留的识别特征', '轮廓、主色、标志部件，例如：圆润橙色车身、透明穹顶与天线', 2)
      ),
      h('div', { class: 'field', style: 'margin-top:14px' },
        h('label', { class: 'field-label' }, '动作设计'),
        draftTextarea('actions', '动作设计', '例如：车轮滚动前进、转向倾斜、碰到滚石时弹起反馈', 2)
      ),
      h('div', { style: 'margin-top:14px' },
        toggleRow('核心动作不可简化', '开启后，若该动作无法实现，版本会保留为草稿并标明核心缺失；关闭时允许降级为部件运动或程序动画，并在版本中标注差异与影响。', !!d.core_action, function (v) { d.core_action = v; markPlanDirty(); }, 'plan-core_action')
      )
    ));

    // 02 一局游戏
    main.appendChild(h('div', { class: 'card' },
      secHead('02', '一局游戏', '玩家如何开始、用什么操作、反复做什么、何时结束、如何重开。'),
      h('div', { class: 'grid-2' },
        field('操作方式', draftTextarea('controls', '操作方式', '例如：WASD / 方向键驾驶，空格刹车，R 重开', 2)),
        field('目标', draftTextarea('goal', '目标', '例如：60 秒内到达沙丘尽头的终点旗', 2))
      ),
      h('div', { class: 'field', style: 'margin-top:14px' },
        h('label', { class: 'field-label' }, '玩法规则'),
        draftTextarea('rules', '玩法规则', '反复进行的核心循环与反馈，例如：沿路收集加速齿轮，撞到滚石会减速', 2)
      ),
      h('div', { class: 'grid-2', style: 'margin-top:14px' },
        field('成功条件', draftTextarea('success', '成功条件', '例如：倒计时结束前冲过终点线', 2)),
        field('失败条件', draftTextarea('failure', '失败条件', '例如：倒计时归零或耐久归零', 2))
      ),
      h('div', { class: 'field', style: 'margin-top:14px' },
        h('label', { class: 'field-label' }, '重开方式'),
        draftInput('restart', '重开方式', 'text', { placeholder: '例如：按 R 键或点击结算界面的「再来一局」' })
      ),
      h('div', { class: 'grid-3', style: 'margin-top:14px' },
        field('移动速度', inputAffix(draftInput('speed', '移动速度', 'number', { min: '0', step: '0.1' }), null, 'm/s')),
        field('单局时长', inputAffix(draftInput('duration', '单局时长', 'number', { min: '5', step: '1' }), null, '秒')),
        field('目标数量', inputAffix(draftInput('count', '目标数量', 'number', { min: '1', step: '1' }), null, '个'))
      )
    ));

    // 03 世界
    main.appendChild(h('div', { class: 'card' },
      secHead('03', '世界', '采用什么镜头、场景风格和空间布局？关键物件放在哪里，如何与主体互动？'),
      h('div', { class: 'field' },
        h('label', { class: 'field-label' }, '镜头'),
        segControl('camera', CAMERA_OPTIONS)
      ),
      h('div', { class: 'field', style: 'margin-top:14px' },
        h('label', { class: 'field-label' }, '场景与布局'),
        draftTextarea('world', '场景与布局', '例如：暖色沙丘环绕的圆形场地，终点在正前方 80 米处，滚石从两侧滚落', 3)
      )
    ));

    // 04 资产清单
    main.appendChild(h('div', { class: 'card' },
      secHead('04', '资产清单', '哪些需要付费新建、哪些复用或程序生成？哪些动作可以简化，哪些缺失会让玩法失效？'),
      planAssetList(d),
      h('div', { class: 'field-hint', style: 'margin-top:12px' }, '估算随方案保存更新；每次实际请求前仍会按当前价格与参数逐笔校验预算。')
    ));

    // 05 人工试玩清单
    main.appendChild(h('div', { class: 'card' },
      secHead('05', '人工试玩清单', '用几条短句列出试玩时要检查的行为和预期结果，供你亲自判断玩法是否成立。'),
      renderChecksEditor()
    ));

    // 06 缩减与范围
    main.appendChild(h('div', { class: 'card' },
      secHead('06', '缩减与范围', '描述超出单关卡范围时先给出可行的缩减方案，明确删减内容；没有缩减可留空。'),
      draftTextarea('reductions', '缩减说明', '例如：不做多关卡与成长系统，仅保留单关卡计时赛', 2)
    ));

    // 重新规划
    main.appendChild(h('div', { class: 'card' },
      h('div', { class: 'card-head' },
        h('h3', null, icon('refresh'), '重新规划'),
        h('span', { class: 'spacer' }),
        h('span', { class: 'tag ' + (offline ? 'tone-slate' : 'tone-amber') }, offline ? '离线 · 免费' : '按模型服务计费')
      ),
      h('div', { class: 'replan-box' },
        h('textarea', {
          class: 'textarea', rows: 2, placeholder: '修改玩法描述后重新规划…', 'aria-label': '重新规划的描述', 'data-fkey': 'replan-prompt',
          value: state.replanText,
          oninput: function (e) { state.replanText = e.target.value; }
        }),
        h('div', { class: 'replan-row' },
          h('div', { class: 'field-hint', style: 'flex:1;min-width:200px;margin-top:0' }, '修改描述并重新调用看图与规划；' + (offline ? '离线模式免费。' : '在线模式会按模型服务计费并记入本项目账目。') + '已有账目与已发生费用不会清除。'),
          h('button', { class: 'btn btn-secondary', type: 'button', disabled: !!busy, onclick: replanFromInput }, icon('refresh'), '重新规划')
        )
      )
    ));

    main.appendChild(h('div', { class: 'cancel-plan' },
      h('button', { class: 'btn btn-ghost', type: 'button', disabled: !!busy, onclick: cancelProject, style: 'color:var(--rose)' }, icon('x'), '取消项目')
    ));
    const side = h('div', { class: 'plan-side' }, renderSubjectCard(p), renderBudgetMini(p));
    return h('div', { class: 'plan-layout' }, main, side);
  }

  /* ------------------------------------------------------------------------
     确认后：总览与进度
     ------------------------------------------------------------------------ */

  function assetIconForName(name) {
    const s = String(name || '');
    if (/动作|动画|绑定/.test(s)) return 'wand';
    if (/目标|物件/.test(s)) return 'target';
    if (/逻辑|界面|代码|脚本|规则|hud/i.test(s)) return 'code';
    if (/音效|声音|音乐/.test(s)) return 'zap';
    if (/场景|布景|世界|关卡|地形|灯光/.test(s)) return 'map';
    if (/模型|主体|角色|载具|道具/.test(s)) return 'cube';
    return 'layers';
  }

  function assetRow(a) {
    const meta = assetStatusMeta(a && a.status);
    const name = a && a.name ? String(a.name) : '未命名资产';
    return h('div', { class: 'asset-row' },
      h('div', { class: 'asset-ic' }, icon(assetIconForName(name))),
      h('div', { class: 'asset-info' },
        h('div', { class: 'asset-name' }, name, h('span', { class: 'tag tone-' + meta.tone }, meta.label)),
        a && a.detail ? h('div', { class: 'asset-detail' }, String(a.detail)) : null
      )
    );
  }

  function computeSteps(p) {
    const versions = versionsOf(p);
    const latest = versions.length ? versions[versions.length - 1] : null;
    const stage = String(p.stage || '');
    const status = p.status;
    let states = ['pending', 'pending', 'pending', 'pending'];
    if (status === 'running') {
      let idx = /导入/.test(stage) ? 2 : /导出|启动|核对/.test(stage) ? 3 : STEPS.findIndex(function (s) { return s.re.test(stage); });
      if (idx < 0) idx = latest && latest.imported ? 3 : 0;
      states = states.map(function (_, i) { return i < idx ? 'done' : i === idx ? 'active' : 'pending'; });
    } else if (latest) {
      states[0] = 'done';
      states[1] = 'done';
      states[2] = latest.imported ? 'done' : 'error';
      if (latest.web && latest.started) states[3] = 'done';
      else if (latest.imported) states[3] = 'error';
      else states[3] = 'pending';
    } else if (status !== 'new' && status !== 'planned') {
      let idx = /导入/.test(stage) ? 2 : /导出|启动|核对/.test(stage) ? 3 : STEPS.findIndex(function (s) { return s.re.test(stage); });
      if (idx < 0) idx = 0;
      states = states.map(function (_, i) { return i < idx ? 'done' : i === idx ? 'error' : 'pending'; });
    }
    return states;
  }

  function renderStageCard(p) {
    const status = p.status;
    const states = computeSteps(p);
    const cur = currentVersion(p);
    const running = status === 'running';
    const busy = !!state.actionBusy;
    const card = h('div', { class: 'card' });
    card.appendChild(h('div', { class: 'card-head' },
      h('h3', null, icon('layers'), '制作进度'),
      h('span', { class: 'spacer' }),
      running ? h('span', { class: 'run-pill' }, h('span', { class: 'spinner' }), '实时更新中') : statusPill(status)
    ));
    const stepper = h('div', { class: 'stepper' });
    STEPS.forEach(function (st, i) {
      const stt = states[i];
      const dot = h('div', { class: 'step-dot' }, stt === 'done' ? icon('check') : stt === 'error' ? icon('alert') : String(i + 1));
      const subText = stt === 'active' ? '进行中' : stt === 'done' ? '已完成' : stt === 'error' ? '未通过 / 已中断' : st.sub;
      stepper.appendChild(h('div', { class: 'step ' + stt }, dot, h('div', { class: 'step-label' }, st.label), h('div', { class: 'step-sub' }, subText)));
    });
    card.appendChild(stepper);
    card.appendChild(h('div', { class: 'stage-now' },
      icon('clock'),
      h('span', null, '当前阶段：', h('b', null, p.stage || '等待开始')),
      h('span', null, '状态：', h('b', null, statusLabel(status))),
      cur ? h('span', null, '当前版本：', h('b', null, 'v' + cur.n)) : null,
      p.workdir ? h('span', { title: p.workdir, style: 'max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap' }, '工作目录：', h('b', null, p.workdir)) : null
    ));
    const acts = h('div', { class: 'run-actions' });
    if (running) acts.appendChild(h('button', { class: 'btn btn-danger', type: 'button', disabled: busy, onclick: stopRun }, icon('stop'), '停止本轮'));
    if (status === 'paused' || status === 'blocked') acts.appendChild(h('button', { class: 'btn btn-primary', type: 'button', disabled: busy, onclick: resumeRun }, icon('play'), '继续本轮'));
    acts.appendChild(h('button', { class: 'btn btn-secondary', type: 'button', disabled: busy, onclick: reconcileProject }, icon('refresh'), '对账'));
    if (p.workdir) acts.appendChild(h('button', { class: 'btn btn-secondary', type: 'button', disabled: busy, onclick: openWorkdir }, icon('folder'), '打开工程目录'));
    acts.appendChild(h('button', { class: 'btn btn-secondary', type: 'button', disabled: busy || running, title: running ? '正在生成中，请先停止或等待本轮结束' : '基于当前工作目录重新构建并导出新版本', onclick: exportProject }, icon('cube'), '重新导出'));
    card.appendChild(acts);
    return card;
  }

  function renderRunAssetsCard(p) {
    const cur = currentVersion(p);
    let assets = Array.isArray(p.assets) ? p.assets : [];
    let note = '';
    if (!assets.length && cur && Array.isArray(cur.assets) && cur.assets.length) {
      assets = cur.assets;
      note = '来自当前版本 v' + cur.n;
    }
    const card = h('div', { class: 'card' });
    card.appendChild(h('div', { class: 'card-head' },
      h('h3', null, icon('cube'), '资产清单'),
      h('span', { class: 'count-badge' }, String(assets.length)),
      h('span', { class: 'spacer' }),
      note ? h('span', { class: 'card-sub' }, note) : null
    ));
    if (!assets.length) {
      card.appendChild(h('p', { class: 'card-sub' }, p.status === 'running'
        ? '本轮尚未产出资产；生成后会在这里实时标出已生成、复用或简化。'
        : '尚无资产记录。确认方案并开始生成后，这里会列出模型、动作、关卡与音效的状态。'));
    } else {
      card.appendChild(h('div', { class: 'asset-list assets-run' }, assets.map(assetRow)));
    }
    return card;
  }

  function renderEventsCard(p) {
    const events = Array.isArray(p.events) ? p.events : [];
    const card = h('div', { class: 'card events-card' });
    card.appendChild(h('div', { class: 'card-head' },
      h('h3', null, icon('list'), '事件记录'),
      h('span', { class: 'count-badge' }, String(events.length)),
      h('span', { class: 'spacer' }),
      h('span', { class: 'card-sub' }, '最新在前')
    ));
    const list = h('div', { class: 'event-list', 'data-skey': 'events' });
    if (!events.length) list.appendChild(h('div', { class: 'card-sub' }, '暂无事件记录。'));
    else events.slice().reverse().forEach(function (ev, i) {
      list.appendChild(h('div', { class: 'event' + (i === 0 ? ' latest' : '') }, String(ev)));
    });
    card.appendChild(list);
    return card;
  }

  function renderSummaryCard(p) {
    const plan = p.plan || {};
    const cur = currentVersion(p);
    const card = h('div', { class: 'card' });
    card.appendChild(h('div', { class: 'card-head' },
      h('h3', null, icon('flag'), '已确认方案'),
      h('span', { class: 'spacer' }),
      cur ? h('span', { class: 'tag tone-ember' }, '当前 v' + cur.n) : null
    ));
    card.appendChild(h('div', { style: 'font-size:15px;font-weight:700;color:var(--text);line-height:1.5' }, plan.title || p.title || '未命名方案'));
    const grid = h('div', { class: 'brief-grid' });
    function bi(label, value, wide) {
      return h('div', { class: 'brief-item' + (wide ? ' wide' : '') }, h('small', null, label), h('div', null, value || '—'));
    }
    grid.appendChild(bi('主体与身份', (plan.subject || '—') + ' · ' + (ROLE_LABELS[plan.role] || plan.role || '—')));
    grid.appendChild(bi('核心机制', MECHANIC_LABELS[plan.mechanic] || plan.mechanic || '—'));
    grid.appendChild(bi('目标', plan.goal));
    grid.appendChild(bi('操作方式', plan.controls));
    grid.appendChild(bi('成功 / 失败', (plan.success || '—') + ' / ' + (plan.failure || '—'), true));
    grid.appendChild(bi('重开方式', plan.restart, true));
    card.appendChild(grid);
    if (cur) {
      card.appendChild(h('div', { class: 'mini-preview-link' },
        icon('gamepad'),
        h('div', null,
          h('b', null, 'v' + cur.n + ' · ' + (cur.draft ? '草稿版本' : (cur.web && cur.started ? '可试玩' : '待完成构建'))),
          h('div', { style: 'font-size:12px;color:var(--muted);margin-top:2px' }, cur.summary || cur.instruction || '初始生成')
        ),
        h('button', { class: 'btn btn-soft btn-sm', type: 'button', onclick: function () { setTab('play'); } }, icon('play'), '去试玩')
      ));
    }
    return card;
  }

  function renderOverviewTab(p) {
    const left = h('div', { class: 'stack' }, renderStageCard(p), renderRunAssetsCard(p), renderEventsCard(p));
    const right = h('div', { class: 'stack' }, renderSummaryCard(p), renderBudgetMini(p));
    return h('div', { class: 'overview-grid' }, left, right);
  }

  /* ------------------------------------------------------------------------
     确认后：试玩验收
     ------------------------------------------------------------------------ */

  function previewSrc(v) {
    let src = withQuery(v.preview, 'embedded', 1);
    if (state.previewReloadKey > 0) src = withQuery(src, '_r', state.previewReloadKey);
    return src;
  }

  function startPreview(v) {
    if (!(v.web && v.preview)) {
      toast('本版暂无可试玩的 Web 成品', 'info');
      return;
    }
    state.previewLoaded = true;
    state.previewVersion = Number(v.n);
    state.previewReloadKey = 0;
    render({ preserve: true });
    document.querySelector('.preview-topbar')?.scrollIntoView({ block: 'start' });
  }

  function reloadPreview() {
    state.previewReloadKey += 1;
    render({ preserve: true });
  }

  function stopPreview() {
    state.previewLoaded = false;
    state.previewVersion = null;
    render({ preserve: true });
    toast('已退出试玩，回到项目', 'info', 2200);
  }

  function acceptVersion(v, passed) {
    return doAction('accept', { version: Number(v.n), passed: !!passed }, {
      success: passed ? '已记录：v' + v.n + ' 玩法通过' : '已记录：v' + v.n + ' 玩法未通过，可回到对话修改',
      errorPrefix: '记录验收结论失败：'
    });
  }

  function checkCard(tone, ic, title, desc) {
    return h('div', { class: 'check-card ' + tone },
      h('div', { class: 'check-ic' }, icon(ic)),
      h('div', null, h('b', null, title), h('span', null, desc))
    );
  }

  function renderPlayTab(p) {
    const versions = versionsOf(p);
    const wrap = h('div', null);
    if (!versions.length) {
      wrap.appendChild(h('div', { class: 'card' },
        h('div', { class: 'planning-card' },
          h('div', { class: 'planning-art' }, icon('gamepad')),
          h('h3', null, '还没有可试玩的版本'),
          h('p', null, p.status === 'running' ? '首个版本正在生成中，完成后会出现在这里。' : '确认方案并生成完成后，当前版本的试玩、检查结果与下载会出现在这里。'),
          h('div', { class: 'run-actions', style: 'justify-content:center' },
            h('button', { class: 'btn btn-primary', type: 'button', onclick: function () { setTab('overview'); } }, icon('layers'), '查看进度')
          )
        )
      ));
      return wrap;
    }
    const v = resolveSelectedVersion(p);
    const cur = currentVersion(p);
    const isCurrent = cur && Number(cur.n) === Number(v.n);
    if (state.previewLoaded && state.previewVersion !== Number(v.n)) {
      state.previewLoaded = false;
      state.previewVersion = null;
    }
    const canPlay = !!(v.web && v.preview);
    const key = state.projectId + ':' + v.n;
    const playedHere = state.played.has(key);
    const busy = !!state.actionBusy;

    // 版本切换
    const pills = h('div', { class: 'ver-switch' }, versions.map(function (x) {
      const dotCls = x.draft ? 'warn' : (x.web && x.started ? 'ok' : (x.web ? 'warn' : 'bad'));
      return h('button', {
        class: 'ver-pill' + (Number(x.n) === Number(v.n) ? ' active' : ''), type: 'button', title: '查看 v' + x.n,
        onclick: function () {
          if (Number(x.n) === Number(v.n)) return;
          state.selectedVersion = Number(x.n);
          state.previewLoaded = false;
          state.previewVersion = null;
          state.previewReloadKey = 0;
          render({ preserve: true });
        }
      }, h('span', { class: 'dot ' + dotCls }), 'v' + x.n);
    }));
    wrap.appendChild(h('div', { class: 'play-head' },
      h('span', { class: 'play-head-label' }, versions.length === 1 ? '当前版本' : '选择版本'),
      pills,
      h('span', { class: 'spacer' }),
      !isCurrent ? h('span', { class: 'tag tone-sky' }, '历史版本') : null,
      !isCurrent && cur ? h('button', {
        class: 'btn btn-secondary btn-sm', type: 'button',
        onclick: function () {
          state.selectedVersion = null;
          state.previewLoaded = false;
          state.previewVersion = null;
          state.previewReloadKey = 0;
          render({ preserve: true });
        }
      }, icon('undo'), '回到当前版本 v' + cur.n) : null
    ));

    // 状态横幅
    let statusBanner;
    if (v.draft) {
      statusBanner = banner('warn', 'alert', '草稿版本 · 已知核心缺失',
        (v.reason || '本版保留了可检查与试玩的草稿，但核心机制或主体未达到玩法要求。') + ' 人工验收结论只代表你对玩法的判断，草稿标识会保留。',
        [
          h('button', { class: 'btn btn-soft btn-sm', type: 'button', onclick: function () { setTab('chat'); } }, icon('chat'), '去对话修改'),
          h('button', { class: 'btn btn-secondary btn-sm', type: 'button', disabled: busy || p.status === 'running', onclick: exportProject }, icon('cube'), '重新导出')
        ]);
    } else if (!v.web) {
      statusBanner = banner('warn', 'alert', '本版尚无可试玩的 Web 成品',
        (v.reason ? v.reason + ' ' : '') + 'Godot 源工程仍可下载；可重新导出（复用已有资产），或查看日志修复后重试。',
        [
          h('button', { class: 'btn btn-soft btn-sm', type: 'button', disabled: busy || p.status === 'running', onclick: exportProject }, icon('cube'), '重新导出'),
          h('button', { class: 'btn btn-secondary btn-sm', type: 'button', onclick: function () { setTab('chat'); } }, icon('chat'), '去对话修改')
        ]);
    } else if (!v.started) {
      statusBanner = banner('danger', 'alert', 'Web 成品已导出，但启动检查未通过',
        (v.reason ? v.reason + ' ' : '') + '内嵌试玩可能无法进入起始画面；可查看日志修复后重新导出，上一个可启动版本仍保留。',
        [
          h('button', { class: 'btn btn-soft btn-sm', type: 'button', disabled: busy || p.status === 'running', onclick: exportProject }, icon('cube'), '重新导出'),
          h('button', { class: 'btn btn-secondary btn-sm', type: 'button', onclick: function () { setTab('chat'); } }, icon('chat'), '去对话修改')
        ]);
    } else if (v.accepted === true) {
      statusBanner = banner('success', 'check', '可试玩 · 玩法已通过',
        '你已确认 v' + v.n + ' 的主体相似度、操作、核心机制、结局与体验。人工结论只属于这一版本，新版本会重新显示「玩法待验收」。', []);
    } else if (v.accepted === false) {
      statusBanner = banner('warn', 'flag', '可试玩 · 玩法需修改',
        '你已标记 v' + v.n + ' 的玩法未通过，启动检查结果仍然保留。可回到对话里修正，新版不继承本次结论。',
        [h('button', { class: 'btn btn-soft btn-sm', type: 'button', onclick: function () { setTab('chat'); } }, icon('chat'), '去对话修改')]);
    } else {
      statusBanner = banner('info', 'info', '可试玩 · 玩法待验收',
        '系统已完成工程导入、游戏启动与 Web 导出检查；请亲自试玩，判断主体相似度、操作、核心机制、结局、重开与体验，再给出「通过」或「返回修改」。', []);
    }
    const needsAttention = !v.web || !v.started || v.draft || v.accepted === false;
    if (needsAttention) wrap.appendChild(statusBanner);

    // 检查结果
    const checks = h('div', { class: 'check-grid' },
      checkCard(v.imported ? 'ok' : 'bad', v.imported ? 'check' : 'x', '工程导入', v.imported ? '资源导入完成，无阻断错误' : '未通过，查看日志'),
      checkCard(v.started ? 'ok' : (v.imported ? 'bad' : 'idle'), v.started ? 'check' : (v.imported ? 'x' : 'clock'), '游戏启动', v.started ? '已进入主场景并完成首帧' : (v.imported ? '未通过，查看日志' : '等待导入通过')),
      checkCard(v.web ? 'ok' : 'bad', v.web ? 'check' : 'x', 'Web 成品', v.web ? '已导出可加载的 Web 构建' : '本版尚无 Web 成品'),
      checkCard(v.accepted === true ? 'ok' : v.accepted === false ? 'bad' : 'warn', v.accepted === true ? 'check' : v.accepted === false ? 'x' : 'clock', '玩法验收', v.accepted === true ? '已通过（由你判断）' : v.accepted === false ? '需修改（由你判断）' : '待验收（由你判断）')
    );

    // 内嵌试玩
    const frame = h('div', { class: 'preview-frame' });
    const loaded = state.previewLoaded && state.previewVersion === Number(v.n) && canPlay;
    if (loaded) {
      const iframe = h('iframe', {
        id: 'play-frame', title: 'v' + v.n + ' 内嵌试玩', src: previewSrc(v),
        sandbox: 'allow-scripts allow-same-origin allow-pointer-lock',
        allow: 'autoplay; fullscreen; gamepad'
      });
      frame.appendChild(iframe);
      wrap.appendChild(h('div', { class: 'preview-topbar' },
        h('span', { class: 'preview-chip' }, h('span', { class: 'dot' }), 'v' + v.n + ' · 试玩中'),
        h('div', { class: 'preview-chip-actions' },
          h('button', { class: 'btn btn-sm', type: 'button', onclick: reloadPreview }, icon('refresh'), '重新加载'),
          h('button', { class: 'btn btn-sm', type: 'button', onclick: stopPreview }, icon('x'), '退出试玩')
        )
      ));
    } else {
      const ph = h('div', { class: 'preview-placeholder' });
      ph.appendChild(h('button', {
        class: 'play-big', type: 'button', disabled: !canPlay,
        title: canPlay ? '开始试玩 v' + v.n : '本版暂无可试玩的 Web 成品',
        'aria-label': '开始试玩 v' + v.n,
        onclick: function () { startPreview(v); }
      }, icon('play')));
      ph.appendChild(h('h3', null, canPlay
        ? (v.started ? '开始试玩 v' + v.n : '尝试加载 v' + v.n + '（启动检查未通过）')
        : (v.web ? '缺少预览地址' : '本版暂无可试玩的 Web 成品')));
      ph.appendChild(h('p', null, canPlay
        ? '点击播放，再点击游戏画面即可使用键盘和鼠标。'
        : (v.reason || '可重新导出（复用已有资产），或回到对话修改后再试。')));
      if (v.plan && v.plan.controls) {
        ph.appendChild(h('div', { class: 'play-controls-hint' }, icon('gamepad'), h('span', null, '操作提示：' + v.plan.controls)));
      }
      if (v.web && v.preview) {
        ph.appendChild(h('a', { class: 'btn btn-ghost btn-sm', href: v.preview, target: '_blank', rel: 'noopener noreferrer', style: 'margin-top:4px' }, icon('external'), '在新标签页试玩'));
      }
      frame.appendChild(ph);
    }
    wrap.appendChild(frame);
    if (!needsAttention) wrap.appendChild(statusBanner);
    wrap.appendChild(checks);

    // 验收 + 已知差异
    const canAccept = canPlay && (playedHere || (v.accepted !== null && v.accepted !== undefined));
    const acceptCard = h('div', { class: 'card' });
    acceptCard.appendChild(h('div', { class: 'card-head' },
      h('h3', null, icon('flag'), '玩法验收（由你判断）'),
      h('span', { class: 'spacer' }),
      acceptTag(v)
    ));
    acceptCard.appendChild(h('p', { class: 'card-sub' }, '亲自试玩 v' + v.n + ' 后选择结论。结论只属于试玩过的版本，新版本会重新标记为「玩法待验收」；人工验收不阻止下载工程或构建产物。'));
    acceptCard.appendChild(h('div', { class: 'accept-state' },
      v.accepted === true ? [icon('check'), h('span', null, '已记录：v' + v.n + ' 玩法通过')] :
      v.accepted === false ? [icon('alert'), h('span', null, '已记录：v' + v.n + ' 玩法未通过，需返回修改')] :
      [icon('clock'), h('span', null, '尚未给出结论：玩法待验收')]
    ));
    acceptCard.appendChild(h('div', { class: 'accept-actions' },
      h('button', {
        class: 'btn btn-mint' + (busy === 'accept' ? ' btn-busy' : ''), type: 'button', disabled: busy || !canAccept || v.accepted === true,
        'data-await-play': !canAccept,
        onclick: function () { acceptVersion(v, true); }
      }, icon('check'), '玩法通过'),
      h('button', {
        class: 'btn btn-danger' + (busy === 'accept' ? ' btn-busy' : ''), type: 'button', disabled: busy || !canAccept || v.accepted === false,
        'data-await-play': !canAccept,
        onclick: function () { acceptVersion(v, false); }
      }, icon('x'), '未通过，返回修改')
    ));
    if (!canAccept) {
      acceptCard.appendChild(h('div', { class: 'card-sub', 'data-accept-hint': '', style: 'margin-top:10px' }, canPlay
        ? '请先在上方游戏画面中用键盘或鼠标试玩，再给出结论。'
        : '本版暂不可试玩，暂时无法给出玩法结论。'));
    }

    const kd = h('div', { class: 'card' });
    kd.appendChild(h('div', { class: 'card-head' },
      h('h3', null, icon('info'), '已知差异与资产'),
      h('span', { class: 'spacer' }),
      h('span', { class: 'card-sub' }, 'v' + v.n + (v.summary ? ' · ' + truncate(v.summary, 26) : ''))
    ));
    const notes = [];
    if (v.draft) notes.push('本版为草稿：' + (v.reason || '存在已知核心缺失'));
    else if (v.reason) notes.push(v.reason);
    if (v.plan && v.plan.reductions) notes.push('缩减说明：' + v.plan.reductions);
    if (notes.length) {
      kd.appendChild(h('div', { class: 'form-error', style: 'background:rgba(255,196,87,.08);border-color:rgba(255,196,87,.28);color:var(--amber);margin-bottom:12px' },
        icon('alert'), h('span', null, notes.join('\n'))));
    }
    const va = Array.isArray(v.assets) ? v.assets : [];
    if (va.length) kd.appendChild(h('div', { class: 'asset-list assets-run' }, va.map(assetRow)));
    else if (!notes.length) kd.appendChild(h('p', { class: 'card-sub' }, '本版未记录简化、缺失或差异。'));
    if (Array.isArray(v.ops) && v.ops.length) {
      kd.appendChild(h('div', { class: 'ver-meta', style: 'margin-top:10px' }, h('span', null, '改动范围：', h('b', null, v.ops.join('、')))));
    }

    // 交付物 + 日志
    const sourceHref = '/api/projects/' + encodeURIComponent(p.id) + '/versions/' + encodeURIComponent(v.n) + '/source.zip';
    const webHref = '/api/projects/' + encodeURIComponent(p.id) + '/versions/' + encodeURIComponent(v.n) + '/web.zip';
    const deliver = h('div', { class: 'card' });
    deliver.appendChild(h('div', { class: 'card-head' },
      h('h3', null, icon('download'), '交付物'),
      h('span', { class: 'spacer' }),
      h('span', { class: 'tag tone-ember' }, '同一版本 v' + v.n)
    ));
    deliver.appendChild(h('p', { class: 'card-sub', style: 'margin-bottom:12px' }, 'Godot 源工程、内嵌试玩与 Web ZIP 指向同一版本 v' + v.n + '。'));
    deliver.appendChild(h('div', { class: 'deliver-grid' },
      h('div', { class: 'deliver-card' },
        h('b', null, icon('cube'), 'Godot 源工程'),
        h('span', null, '可编辑工程，含项目入口、场景、脚本、资产、导出配置与打开说明；换目录后仍可用约定版本的 Godot 导入并启动。'),
        h('a', { class: 'btn btn-secondary btn-sm', href: sourceHref, download: '' }, icon('download'), '下载 source.zip')
      ),
      h('div', { class: 'deliver-card' },
        h('b', null, icon('external'), 'Web ZIP'),
        h('span', null, v.web
          ? '包含网页入口与全部运行文件，附静态托管、操作与素材来源说明；玩家无需 Godot、工作台或生成服务密钥。'
          : '本版尚无可试玩的 Web 成品；源工程仍可下载，修复模板、配置或兼容性问题后可重新导出。'),
        h('a', {
          class: 'btn btn-secondary btn-sm' + (v.web ? '' : ' disabled'), href: v.web ? webHref : '#', download: v.web ? '' : null,
          onclick: v.web ? null : function (e) { e.preventDefault(); toast('本版尚无可试玩的 Web 成品', 'info'); }
        }, icon('download'), '下载 web.zip')
      )
    ));
    deliver.appendChild(h('div', { class: 'deploy-note' }, '部署步骤：将 Web ZIP 解压到任意静态 HTTP(S) 站点目录（不要用 file:// 直接打开），用兼容的桌面浏览器访问入口页即可运行。下载与本地试玩都不会把游戏发布到公网。'));

    const logCard = h('div', { class: 'card' },
      h('details', { class: 'fold', open: (!v.started || !v.web || !!v.draft) },
        h('summary', null, icon('chevron'), '导出与启动日志 · v' + v.n),
        h('div', { class: 'fold-body' }, h('pre', { class: 'log-pre' }, v.log ? String(v.log) : '暂无日志。'))
      )
    );

    wrap.appendChild(h('div', { class: 'play-meta' },
      h('div', { class: 'stack' }, acceptCard, kd),
      h('div', { class: 'stack' }, deliver, logCard)
    ));
    return wrap;
  }

  /* ------------------------------------------------------------------------
     确认后：对话修改与手改冲突
     ------------------------------------------------------------------------ */

  function renderDiff(diff) {
    const text = String(diff === null || diff === undefined ? '' : diff);
    const lines = text.split(/\r?\n/);
    if (lines.length && lines[lines.length - 1] === '') lines.pop();
    const view = h('div', { class: 'diff-view' });
    if (!lines.length) {
      view.appendChild(h('span', { class: 'diff-line meta' }, '（无差异内容）'));
      return view;
    }
    lines.forEach(function (line) {
      let cls = '';
      if (line.indexOf('+++') === 0 || line.indexOf('---') === 0 || line.indexOf('diff ') === 0 || line.indexOf('index ') === 0 || line.indexOf('===') === 0) cls = ' meta';
      else if (line.indexOf('@@') === 0) cls = ' hunk';
      else if (line.charAt(0) === '+') cls = ' add';
      else if (line.charAt(0) === '-') cls = ' del';
      view.appendChild(h('span', { class: 'diff-line' + cls }, line));
    });
    return view;
  }

  function renderConflictCard(p) {
    const conflicts = Array.isArray(p.conflicts) ? p.conflicts : [];
    const busy = !!state.actionBusy;
    const card = h('div', { class: 'conflict-card' });
    card.appendChild(h('div', { class: 'conflict-head' }, icon('alert'), h('div', { class: 'conflict-title' }, '检测到手改冲突：需要你决定保留哪一份')));
    card.appendChild(h('p', { class: 'conflict-desc' }, '你在 Godot 中手动修改了以下文件，同时本轮修改也要写入同一文件。在你选择之前，冲突文件不会被覆盖；改动前的工程快照已保存，可恢复改前状态。'));
    conflicts.forEach(function (c) {
      const item = h('div', { class: 'conflict-item' });
      item.appendChild(h('div', { class: 'conflict-path' }, icon('file'), String(c && c.path ? c.path : '未知文件')));
      item.appendChild(renderDiff(c && c.diff));
      card.appendChild(item);
    });
    card.appendChild(h('div', { class: 'conflict-actions' },
      h('button', { class: 'btn btn-secondary', type: 'button', disabled: busy, onclick: function () { resolveConflict('mine'); } }, icon('user'), '保留我的手改'),
      h('button', { class: 'btn btn-soft', type: 'button', disabled: busy, onclick: function () { resolveConflict('ai'); } }, icon('spark'), '采用 AI 版本'),
      h('button', { class: 'btn btn-ghost', type: 'button', disabled: busy, onclick: function () { resolveConflict('cancel'); } }, icon('x'), '取消本轮')
    ));
    card.appendChild(h('div', { class: 'conflict-note' }, '「保留我的手改」以你的 Godot 修改为准继续本轮；「采用 AI 版本」以本轮修改为准覆盖冲突文件；「取消本轮」放弃本轮写入，不影响已有版本与已发生费用。写回前会再次检测运行期间新增的改动。'));
    return card;
  }

  function resolveConflict(choice) {
    const map = {
      mine: '已保留你的手改，本轮修改将在此基础上继续',
      ai: '已采用 AI 版本，手改前的快照仍可恢复',
      cancel: '已取消本轮修改，已有版本与账目不受影响'
    };
    doAction('resolve', { choice: choice }, { success: map[choice] || '已处理手改冲突', errorPrefix: '处理冲突失败：' });
  }

  async function sendEdit() {
    const p = state.project;
    if (!p) return;
    if (state.chat.busy || p.status === 'running' || state.actionBusy) return;
    let instruction = String(state.chat.text || '').trim();
    const img = state.chat.image;
    if (!instruction && !img) {
      state.chat.error = '请输入想修改的内容，或附上一张新主体图。';
      state.focusAfter = 'chat-input';
      render({ preserve: true });
      return;
    }
    if (!instruction && img) instruction = '用这张新图替换主角，其余保持不变。';
    state.chat.error = '';
    state.chat.busy = true;
    state.actionError = '';
    state.chat.scrollBottom = true;
    render({ preserve: true });
    const pid = p.id;
    try {
      const body = { instruction: instruction };
      if (img) body.image = img;
      const updated = await api('/api/projects/' + encodeURIComponent(pid) + '/edit', { method: 'POST', body: body });
      if (state.projectId !== pid) return;
      state.chat.busy = false;
      state.chat.text = '';
      state.chat.image = null;
      state.chat.imageName = '';
      if (updated && typeof updated === 'object') applyProject(updated);
      state.chat.scrollBottom = true;
      render({ preserve: true });
      schedulePoll();
      if (updated && updated.status === 'conflict') toast('检测到手改冲突，请选择保留方式', 'info', 4200);
      else if (updated && updated.status === 'blocked') toast('本轮已阻塞：' + (updated.error || '请查看原因'), 'error', 5200);
      else if (updated && updated.status === 'running') toast('已开始执行修改，预算内会自动完成并重新导出…', 'info', 2600);
      else toast('修改已完成', 'success', 2400);
    } catch (e) {
      if (state.projectId !== pid) return;
      state.chat.busy = false;
      state.chat.error = e.message || '修改未执行';
      try {
        const fresh = await api('/api/projects/' + encodeURIComponent(pid));
        if (state.projectId === pid) applyProject(fresh);
      } catch (e2) { /* ignore */ }
      render({ preserve: true });
      toast('修改未执行：' + (e.message || '未知错误'), 'error', 5600);
    }
  }

  function renderChatTab(p) {
    const wrap = h('div', { class: 'chat-layout' });
    if ((Array.isArray(p.conflicts) && p.conflicts.length) || p.status === 'conflict') {
      wrap.appendChild(renderConflictCard(p));
    }
    const running = p.status === 'running';
    const msgs = Array.isArray(p.messages) ? p.messages : [];
    const list = h('div', { class: 'chat-list', 'data-skey': 'chat-list' });
    if (!msgs.length) {
      list.appendChild(h('div', { class: 'chat-empty' }, icon('chat'),
        h('b', null, '说出你想改的地方'),
        h('div', null, '例如「只把移速提高 20%」或「用这张新图换掉主角，别动地图」。预算内的修改会直接执行并生成可回退的新版本；单纯提问只会回答，不会改变工程。')
      ));
    } else {
      msgs.forEach(function (m) {
        const isUser = m && m.role === 'user';
        list.appendChild(h('div', { class: 'msg ' + (isUser ? 'user' : 'assistant') },
          h('div', { class: 'msg-avatar', 'aria-hidden': 'true' }, isUser ? '我' : '造'),
          h('div', { class: 'msg-bubble' },
            h('div', { class: 'msg-role' }, isUser ? '你' : '造境助手'),
            h('div', { class: 'msg-text' }, String(m && m.text !== null && m.text !== undefined ? m.text : ''))
          )
        ));
      });
    }

    const busy = state.chat.busy;
    const composer = h('div', { class: 'chat-composer' });
    const quicks = ['只把移速提高 20%', '用这张新图换掉主角，别动地图', '把倒计时改为 45 秒', '增加收集目标的数量', '把镜头改成俯视视角'];
    composer.appendChild(h('div', { class: 'chip-row' }, quicks.map(function (q) {
      return h('button', {
        class: 'chip', type: 'button',
        onclick: function () { state.chat.text = q; state.chat.error = ''; state.focusAfter = 'chat-input'; render({ preserve: true }); }
      }, icon('wand'), q);
    })));

    if (running) {
      composer.appendChild(h('div', { class: 'chat-status-strip' },
        h('span', { class: 'spinner' }),
        h('span', { style: 'flex:1;min-width:160px' }, '正在执行修改并生成新版本… 当前阶段：' + (p.stage || '处理中')),
        h('button', { class: 'btn btn-soft btn-sm', type: 'button', onclick: function () { setTab('overview'); } }, icon('layers'), '查看进度')
      ));
    }
    if (state.chat.image) {
      composer.appendChild(h('div', { class: 'attach-chip' },
        h('img', { src: state.chat.image, alt: '新主体图预览' }),
        h('span', null, '新主体图' + (state.chat.imageName ? ' · ' + state.chat.imageName : '') + '（将替换主角，地图保持不变）'),
        h('button', {
          class: 'btn btn-ghost btn-icon btn-sm', type: 'button', title: '移除附图', 'aria-label': '移除附图', disabled: busy,
          onclick: function () { state.chat.image = null; state.chat.imageName = ''; render({ preserve: true }); }
        }, icon('x'))
      ));
    }
    if (state.chat.error) {
      composer.appendChild(h('div', { class: 'form-error', role: 'alert' }, icon('alert'), h('span', null, state.chat.error)));
    }
    const ta = h('textarea', {
      class: 'textarea', rows: 2, 'aria-label': '修改指令', 'data-fkey': 'chat-input',
      placeholder: '描述你想改的地方，例如：只把移速提高 20%。Ctrl + Enter 发送',
      value: state.chat.text,
      oninput: function (e) { state.chat.text = e.target.value; if (state.chat.error) state.chat.error = ''; },
      onkeydown: function (e) { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); sendEdit(); } }
    });
    composer.appendChild(h('div', { class: 'chat-input-wrap' },
      h('button', {
        class: 'btn btn-secondary btn-icon', type: 'button', title: '附上一张新主体图（会先让你裁剪）', 'aria-label': '附上新主体图', disabled: busy || running,
        onclick: function () { pickFile(function (f) { handleFile(f, 'chat'); }); }
      }, icon('paperclip')),
      ta,
      h('button', {
        class: 'btn btn-primary' + (busy ? ' btn-busy' : ''), type: 'button', disabled: busy || running, onclick: sendEdit
      }, busy ? '执行中…' : '发送修改', busy ? null : icon('send'))
    ));
    composer.appendChild(h('div', { class: 'chat-hint' }, icon('info'),
      h('span', null, '首次确认后，后续指令默认在预算内直接执行，不再逐轮审批。手改冲突、额度不足或授权缺失时会暂停并说明恢复方式；预算内的纯玩法修改不会新增 3D 费用。')
    ));

    wrap.appendChild(h('div', { class: 'card chat-card' }, list, composer));
    return wrap;
  }

  /* ------------------------------------------------------------------------
     确认后：版本
     ------------------------------------------------------------------------ */

  function checkTag(label, ok) {
    return h('span', { class: 'tag ' + (ok ? 'tone-mint' : 'tone-rose') }, icon(ok ? 'check' : 'x'), label + (ok ? ' · 通过' : ' · 未通过'));
  }

  function renderVersionsTab(p) {
    const versions = versionsOf(p).slice().reverse();
    const cur = currentVersion(p);
    const sel = resolveSelectedVersion(p);
    const selectedN = sel ? Number(sel.n) : null;
    const wrap = h('div', null);
    wrap.appendChild(h('div', { class: 'ver-note' }, icon('info'),
      h('div', null, '工作目录是可直接用 Godot 打开的本地源工程，来自 Godot 的手改与工作台改动都能成为下一次修改的起点。回退只恢复工程、游戏配置与资产引用，不倒退累计费用、在途预留、当前授权与项目限额，也不触发付费重生成。')
    ));
    if (!versions.length) {
      wrap.appendChild(h('div', { class: 'card' },
        h('div', { class: 'planning-card' },
          h('div', { class: 'planning-art' }, icon('history')),
          h('h3', null, '还没有版本'),
          h('p', null, '确认方案并完成生成后，每个版本都会记录来源版本、指令、变更摘要、资产引用、费用明细与检查结果。'),
          h('div', { class: 'run-actions', style: 'justify-content:center' },
            h('button', { class: 'btn btn-primary', type: 'button', onclick: function () { setTab('overview'); } }, icon('layers'), '查看进度')
          )
        )
      ));
      return wrap;
    }
    const busy = !!state.actionBusy;
    const list = h('div', { class: 'ver-list' });
    versions.forEach(function (v) {
      const n = Number(v.n);
      const isCur = cur && Number(cur.n) === n;
      const isSel = selectedN === n;
      const card = h('div', { class: 'ver-card' + (isCur ? ' current' : '') + (isSel ? ' selected' : '') });
      const body = h('div', { class: 'ver-body' });

      const tags = h('div', { class: 'ver-head' });
      if (isCur) tags.appendChild(h('span', { class: 'tag tone-ember' }, '当前版本'));
      const vp = versionPill(v);
      vp.classList.remove('pill');
      vp.classList.add('tag');
      tags.appendChild(vp);
      tags.appendChild(acceptTag(v));
      if (isSel && !isCur) tags.appendChild(h('span', { class: 'tag tone-sky' }, '正在查看'));
      body.appendChild(tags);

      body.appendChild(h('div', { class: 'ver-summary' }, v.summary || v.instruction || (n === 1 ? '初始生成' : '版本 v' + n)));

      const meta = h('div', { class: 'ver-meta' });
      meta.appendChild(h('span', null, '来源：', h('b', null, v.parent !== null && v.parent !== undefined ? 'v' + v.parent : '初始')));
      meta.appendChild(h('span', null, '指令：', h('b', null, v.instruction ? truncate(v.instruction, 90) : '—')));
      if (Array.isArray(v.ops) && v.ops.length) meta.appendChild(h('span', null, '范围：', h('b', null, v.ops.join('、'))));
      if (v.plan && v.plan.title) meta.appendChild(h('span', null, '方案：', h('b', null, v.plan.title)));
      body.appendChild(meta);

      if (v.reason) body.appendChild(h('div', { class: 'ver-meta', style: 'color:var(--amber)' }, '说明：' + String(v.reason)));

      body.appendChild(h('div', { class: 'ver-checks' },
        checkTag('工程导入', !!v.imported),
        checkTag('游戏启动', !!v.started),
        checkTag('Web 成品', !!v.web)
      ));

      if (Array.isArray(v.assets) && v.assets.length) {
        body.appendChild(h('div', { class: 'ver-checks' }, v.assets.map(function (a) {
          const am = assetStatusMeta(a && a.status);
          return h('span', { class: 'tag tone-' + am.tone, title: a && a.detail ? String(a.detail) : '' }, String(a && a.name ? a.name : '资产') + ' · ' + am.label);
        })));
      }

      const sourceHref = '/api/projects/' + encodeURIComponent(p.id) + '/versions/' + encodeURIComponent(n) + '/source.zip';
      const webHref = '/api/projects/' + encodeURIComponent(p.id) + '/versions/' + encodeURIComponent(n) + '/web.zip';
      body.appendChild(h('div', { class: 'ver-actions' },
        h('button', {
          class: 'btn btn-soft btn-sm', type: 'button',
          onclick: function () {
            state.selectedVersion = n;
            state.previewLoaded = false;
            state.previewVersion = null;
            state.previewReloadKey = 0;
            setTab('play');
          }
        }, icon('play'), '查看与试玩'),
        h('a', { class: 'btn btn-secondary btn-sm', href: sourceHref, download: '' }, icon('download'), '源工程'),
        h('a', {
          class: 'btn btn-secondary btn-sm' + (v.web ? '' : ' disabled'), href: v.web ? webHref : '#', download: v.web ? '' : null,
          onclick: v.web ? null : function (e) { e.preventDefault(); toast('本版尚无可试玩的 Web 成品', 'info'); }
        }, icon('download'), 'Web ZIP'),
        h('button', {
          class: 'btn btn-ghost btn-sm', type: 'button', disabled: busy || isCur,
          title: isCur ? '已是当前版本' : '把工作目录恢复到这一版本',
          onclick: function () { rollbackTo(v); }
        }, icon('undo'), isCur ? '当前使用中' : '回退到此版本')
      ));

      card.appendChild(h('div', { class: 'ver-rail' }, h('div', { class: 'ver-badge' }, 'v' + n)));
      card.appendChild(body);
      list.appendChild(card);
    });
    wrap.appendChild(list);
    return wrap;
  }

  /* ------------------------------------------------------------------------
     确认后：预算与账目
     ------------------------------------------------------------------------ */

  function renderLimitEditor(p) {
    const budget = p.budget || {};
    const d = state.budgetDraft;
    const busy = !!state.actionBusy;
    const ou = svcUnit('openai', budget);
    const mu = svcUnit('meshy', budget);
    const oPrefix = ou.kind === 'usd' ? '$' : null;
    const oSuffix = ou.kind === 'usd' ? null : ou.label;
    const mSuffix = mu.kind === 'credits' ? '积分' : mu.label;
    const oIn = h('input', {
      class: 'input', type: 'number', min: '0', step: '0.01', placeholder: '未设置（付费将被拦截）',
      'aria-label': '本项目模型服务限额', 'data-fkey': 'limit-openai', value: d.openai,
      oninput: function (e) { d.openai = e.target.value; d.touched = true; }
    });
    const mIn = h('input', {
      class: 'input', type: 'number', min: '0', step: '1', placeholder: '未设置（付费将被拦截）',
      'aria-label': '本项目 Meshy 限额', 'data-fkey': 'limit-meshy', value: d.meshy,
      oninput: function (e) { d.meshy = e.target.value; d.touched = true; }
    });
    return h('div', { class: 'limit-editor' },
      h('div', { class: 'field' },
        h('label', { class: 'field-label' }, h('span', null, '模型服务限额'), h('small', null, ou.label)),
        inputAffix(oIn, oPrefix, oSuffix),
        h('div', { class: 'field-hint' }, 'USD 计费；留空会阻止付费请求。')
      ),
      h('div', { class: 'field' },
        h('label', { class: 'field-label' }, h('span', null, 'Meshy 限额'), h('small', null, mu.label)),
        inputAffix(mIn, null, mSuffix),
        h('div', { class: 'field-hint' }, '按积分记录，与模型服务余额互不借用。')
      ),
      h('button', { class: 'btn btn-primary', type: 'button', disabled: busy, onclick: saveLimitsFromDraft }, icon('check'), '更新本项目限额')
    );
  }

  function saveLimitsFromDraft() {
    const d = state.budgetDraft;
    let o, m;
    try {
      o = parseLimitInput(d.openai, '模型服务限额');
      m = parseLimitInput(d.meshy, 'Meshy 限额');
    } catch (e) {
      toast(e.message, 'error');
      return;
    }
    doAction('limits', { openai: o, meshy: m }, { success: '本项目限额已更新', errorPrefix: '更新限额失败：' });
  }

  function renderServiceCard(service, p) {
    const b = (p.budget && p.budget[service]) || {};
    const quote = p.quote || {};
    const isLive = (p.mode || 'offline') === 'live';
    const unit = svcUnit(service, p.budget);
    const limit = b.limit === null || b.limit === undefined ? null : Number(b.limit);
    const spent = numOr(b.spent, 0);
    const reserved = numOr(b.reserved, 0);
    const available = b.available === null || b.available === undefined
      ? (limit !== null ? Math.max(0, limit - spent - reserved) : null)
      : Number(b.available);
    const est = service === 'openai' ? numOr(quote.plan, 0) + numOr(quote.code, 0) : numOr(quote.meshy, 0);
    const estLabel = service === 'openai' ? '规划 + 编程' : '3D 制作';
    const name = service === 'openai' ? '模型服务' : 'Meshy 3D';
    const sub = service === 'openai' ? '看图 · 规划 · 编程 · 按用量计费' : '模型 · 贴图 · 绑定 · 动画 · 按积分计费';

    let tag;
    if (!isLive) tag = h('span', { class: 'tag tone-slate' }, '离线 · 免费');
    else if (b.blocked) tag = h('span', { class: 'tag tone-rose' }, icon('alert'), '已阻塞');
    else if (limit === null) tag = h('span', { class: 'tag tone-amber' }, icon('alert'), '未设限额');
    else tag = h('span', { class: 'tag tone-mint' }, icon('check'), '正常');

    const card = h('div', { class: 'card svc-card' });
    card.appendChild(h('div', { class: 'svc-card-head' },
      h('div', { class: 'svc-card-title' },
        h('div', { class: 'svc-badge-ic' + (service === 'meshy' ? ' meshy' : '') }, icon(service === 'openai' ? 'spark' : 'cube')),
        h('div', null, h('b', null, name), h('small', null, sub))
      ),
      tag
    ));
    card.appendChild(h('div', { class: 'svc-big' }, fmtSvc(service, available, p.budget), h('small', null, '可用余额 · ' + unit.label)));
    card.appendChild(renderBar(p.budget, service));
    const kv = h('div', { class: 'kv' });
    kv.appendChild(kvRow('累计限额', limit === null ? '未设置' : fmtSvc(service, limit, p.budget)));
    kv.appendChild(kvRow('已结算净额', fmtSvc(service, spent, p.budget)));
    kv.appendChild(kvRow('在途预留', fmtSvc(service, reserved, p.budget)));
    kv.appendChild(kvRow('可用余额（限额 − 已结算 − 预留）', fmtSvc(service, available, p.budget)));
    kv.appendChild(kvRow('下一步预计（' + estLabel + '）', fmtSvc(service, est, p.budget), 'total'));
    card.appendChild(kv);
    if (isLive) {
      if (b.blocked) card.appendChild(gapWarn('该服务已阻塞：新的付费请求会被拦截，已完成资产与在途任务仍保留。可对账、调高限额或缩减需求后继续。'));
      if (limit === null) card.appendChild(gapWarn('尚未设置本项目限额：无法确定可用余额，付费调用会被拦截。请在下方设置限额。'));
      else if (est > numOr(available, 0) + 1e-9) card.appendChild(gapWarn('按当前估算，下一步还差 ' + fmtSvc(service, est - numOr(available, 0), p.budget) + '；可在下方调高限额或缩减方案。'));
    }
    const strip = h('div', { class: 'quote-strip' });
    if (service === 'openai') {
      strip.appendChild(h('div', { class: 'quote-item' }, h('span', null, '规划报价（上界）'), h('b', null, fmtSvc('openai', numOr(quote.plan, 0), p.budget))));
      strip.appendChild(h('div', { class: 'quote-item' }, h('span', null, '编程报价（上界）'), h('b', null, fmtSvc('openai', numOr(quote.code, 0), p.budget))));
    } else {
      strip.appendChild(h('div', { class: 'quote-item' }, h('span', null, '3D 制作报价（上界）'), h('b', null, fmtSvc('meshy', numOr(quote.meshy, 0), p.budget))));
    }
    card.appendChild(strip);
    return card;
  }

  function renderLedger(p) {
    const ledger = Array.isArray(p.ledger) ? p.ledger : [];
    if (!ledger.length) {
      return h('div', { class: 'ledger-empty' }, '暂无账目。看图和规划、代码、3D 制作等付费调用会逐笔记录在这里。');
    }
    const table = h('table', { class: 'ledger' },
      h('thead', null, h('tr', null,
        h('th', null, '操作'), h('th', null, '服务'), h('th', null, '状态'),
        h('th', { class: 'num' }, '净额'), h('th', { class: 'num' }, '预留'),
        h('th', null, '任务标识'), h('th', null, '备注 / 操作')
      )),
      h('tbody', null, ledger.map(function (e) {
        const sm = ledgerStatusMeta(e && e.status);
        const svc = e && e.service;
        const svcName = svc === 'meshy' ? 'Meshy 3D' : svc === 'openai' ? '模型服务' : String(svc || '—');
        const noteText = e && (e.note || e.error || e.detail) ? String(e.note || e.error || e.detail) : '';
        const pendingLike = sm.label === '待核对' || sm.label === '在途预留';
        return h('tr', null,
          h('td', null, h('span', { class: 'mono' }, String(e && e.op ? e.op : '—'))),
          h('td', null, svcName),
          h('td', null, h('span', { class: 'status-badge ' + sm.cls }, sm.label)),
          h('td', { class: 'num' }, e && e.amount !== null && e.amount !== undefined ? fmtSvc(svc, e.amount, p.budget) : '—'),
          h('td', { class: 'num' }, e && e.reserved !== null && e.reserved !== undefined ? fmtSvc(svc, e.reserved, p.budget) : '—'),
          h('td', null, e && e.task_id ? h('span', { class: 'mono', title: String(e.task_id) }, truncate(String(e.task_id), 26)) : '—'),
          h('td', null,
            noteText ? h('div', { style: 'margin-bottom:4px;color:var(--muted);font-size:12px' }, noteText) : null,
            pendingLike ? h('button', {
              class: 'btn btn-ghost btn-sm', type: 'button', disabled: !!state.actionBusy,
              onclick: function () { openSettleModal(p, e.op); }
            }, icon('receipt'), '确认账单') : null
          )
        );
      }))
    );
    return h('div', { class: 'ledger-wrap' }, table);
  }

  function openSettleModal(p, preselectOp) {
    const ledger = Array.isArray(p.ledger) ? p.ledger : [];
    if (!ledger.length) {
      toast('暂无账目可确认', 'info');
      return;
    }
    const select = h('select', { class: 'select', 'aria-label': '选择要确认的账目' });
    ledger.forEach(function (e, i) {
      const svc = e.service === 'meshy' ? 'Meshy' : e.service === 'openai' ? '模型服务' : String(e.service || '—');
      const sm = ledgerStatusMeta(e.status);
      const label = String(e.op || '操作 ' + (i + 1)) + ' · ' + svc + ' · ' + sm.label + (e.reserved !== null && e.reserved !== undefined ? ' · 预留 ' + fmtSvc(e.service, e.reserved, p.budget) : '');
      select.appendChild(h('option', { value: String(i) }, label));
    });
    let pre = -1;
    if (preselectOp) pre = ledger.findIndex(function (e) { return e.op === preselectOp; });
    if (pre < 0) pre = ledger.findIndex(function (e) { const l = ledgerStatusMeta(e.status).label; return l === '待核对' || l === '在途预留'; });
    if (pre >= 0) select.value = String(pre);

    const amountInput = h('input', { class: 'input', type: 'number', min: '0', step: '0.01', placeholder: '供应商账单的净扣费', 'aria-label': '确认金额' });
    const info = h('div', { class: 'modal-note' });
    function sync() {
      const e = ledger[Number(select.value)] || {};
      const svcName = e.service === 'meshy' ? 'Meshy（积分）' : e.service === 'openai' ? '模型服务（USD）' : String(e.service || '—');
      info.textContent = '服务：' + svcName + ' · 当前状态：' + ledgerStatusMeta(e.status).label +
        ' · 预留：' + (e.reserved !== null && e.reserved !== undefined ? fmtSvc(e.service, e.reserved, p.budget) : '—') +
        (e.task_id ? ' · 任务：' + e.task_id : '');
      if (amountInput.value === '') {
        amountInput.value = e.amount !== null && e.amount !== undefined ? String(e.amount) : (e.reserved !== null && e.reserved !== undefined ? String(e.reserved) : '');
      }
    }
    select.addEventListener('change', function () { amountInput.value = ''; sync(); });
    sync();

    let busy = false;
    const okBtn = h('button', { class: 'btn btn-primary', type: 'button' }, icon('check'), '确认入账');
    const cancelBtn = h('button', { class: 'btn btn-secondary', type: 'button', onclick: function () { if (!busy) closeModal(); } }, '取消');
    okBtn.addEventListener('click', async function () {
      if (busy) return;
      const e = ledger[Number(select.value)];
      if (!e) return;
      const raw = String(amountInput.value || '').trim();
      const n = Number(raw);
      if (raw === '' || !isFinite(n) || n < 0) {
        toast('请输入不小于 0 的净扣费金额', 'error');
        amountInput.focus();
        return;
      }
      busy = true;
      modalState.busy = true;
      okBtn.classList.add('btn-busy');
      okBtn.disabled = true;
      cancelBtn.disabled = true;
      try {
        const updated = await api('/api/projects/' + encodeURIComponent(p.id) + '/settle', { method: 'POST', body: { op: e.op, amount: n } });
        busy = false;
        modalState.busy = false;
        closeModal();
        if (state.projectId === p.id && updated && typeof updated === 'object') {
          applyProject(updated);
          render({ preserve: true });
          schedulePoll();
        }
        toast('已按你确认的账单入账', 'success');
      } catch (err) {
        busy = false;
        modalState.busy = false;
        okBtn.classList.remove('btn-busy');
        okBtn.disabled = false;
        cancelBtn.disabled = false;
        toast('入账失败：' + (err.message || '未知错误'), 'error', 5200);
      }
    });

    openModal({
      title: '手动确认账单',
      body: h('div', null,
        h('div', { class: 'field' }, h('label', { class: 'field-label' }, '选择账目'), select),
        h('div', { class: 'field', style: 'margin-top:14px' }, h('label', { class: 'field-label' }, '净扣费金额'), amountInput),
        info,
        h('p', { class: 'modal-note' }, '仅在供应商回执缺失或状态不明时使用：以你核对后的实际净扣费替换预留；同一笔结算重复提交只记一次，失败与取消按实际扣费或退款入账。')
      ),
      footer: [cancelBtn, okBtn]
    });
  }

  function renderBudgetTab(p) {
    const wrap = h('div', null);
    wrap.appendChild(h('div', { class: 'budget-note' }, icon('shield'),
      h('div', null, '每个项目按服务分别设累计上限，覆盖规划、代码、模型、贴图、绑定、动画、重试、修复与后续所有修改，跨月、重开、切换模型或回退版本都不会重置。不同单位不相加、不互相借用；本地限额只拦截工作台发出的请求，不构成供应商锁价承诺。')
    ));
    wrap.appendChild(h('div', { class: 'budget-grid' },
      renderServiceCard('openai', p),
      renderServiceCard('meshy', p)
    ));
    wrap.appendChild(h('div', { class: 'card', style: 'margin-bottom:18px' },
      h('div', { class: 'card-head' },
        h('h3', null, icon('target'), '调整本项目限额'),
        h('span', { class: 'spacer' }),
        h('span', { class: 'card-sub' }, '只影响本项目，不追溯其他项目')
      ),
      renderLimitEditor(p)
    ));
    const ledger = Array.isArray(p.ledger) ? p.ledger : [];
    wrap.appendChild(h('div', { class: 'card' },
      h('div', { class: 'card-head' },
        h('h3', null, icon('receipt'), '账目明细'),
        h('span', { class: 'count-badge' }, String(ledger.length)),
        h('span', { class: 'spacer' }),
        h('button', { class: 'btn btn-secondary btn-sm', type: 'button', disabled: !!state.actionBusy, onclick: reconcileProject }, icon('refresh'), '对账'),
        h('button', { class: 'btn btn-secondary btn-sm', type: 'button', disabled: !!state.actionBusy || !ledger.length, onclick: function () { openSettleModal(p); } }, icon('receipt'), '手动确认账单')
      ),
      renderLedger(p)
    ));
    return wrap;
  }

  /* ------------------------------------------------------------------------
     设置
     ------------------------------------------------------------------------ */

  function settingsTextInput(key, opts) {
    opts = opts || {};
    const d = state.settingsDraft;
    const props = {
      class: 'input', type: opts.type || 'text', placeholder: opts.placeholder || '',
      autocomplete: opts.autocomplete || 'off', 'aria-label': opts.label || key, 'data-fkey': 'set-' + key,
      value: d[key] === null || d[key] === undefined ? '' : String(d[key]),
      oninput: function (e) { d[key] = e.target.value; markSettingsDirty(); }
    };
    if (opts.min !== undefined) props.min = opts.min;
    if (opts.step !== undefined) props.step = opts.step;
    return h('input', props);
  }

  function markSettingsDirty() {
    const patch = buildSettingsPatch();
    const dirty = Object.keys(patch).length > 0;
    state.settingsDirty = dirty;
    const st = document.querySelector('[data-save-state]');
    if (st) {
      st.classList.toggle('dirty', dirty);
      st.replaceChildren(h('span', { class: 'dot' }), document.createTextNode(dirty ? '有未保存的更改' : '所有更改已保存'));
    }
    const btn = document.querySelector('[data-save-settings]');
    if (btn) btn.disabled = !dirty || !!state.actionBusy;
    const giveup = document.querySelector('[data-settings-reset]');
    if (giveup) giveup.disabled = !dirty || !!state.actionBusy;
  }

  async function saveSettings() {
    const d = state.settingsDraft;
    if (!d) return;
    const labels = {
      openai_limit: '默认模型服务限额', meshy_limit: '默认 Meshy 限额', meshy_price: 'Meshy 单任务积分',
      input_price: '输入价格', output_price: '输出价格'
    };
    for (const k of ['openai_limit', 'meshy_limit', 'meshy_price', 'input_price', 'output_price']) {
      const raw = String(d[k] === null || d[k] === undefined ? '' : d[k]).trim();
      if (raw !== '' && (!isFinite(Number(raw)) || Number(raw) < 0)) {
        toast(labels[k] + '需要是不小于 0 的数字；留空表示未设置', 'error', 4200);
        state.focusAfter = 'set-' + k;
        render({ preserve: true });
        return;
      }
    }
    const patch = buildSettingsPatch();
    if (!Object.keys(patch).length) {
      toast('没有需要保存的更改', 'info');
      return;
    }
    if (state.actionBusy) return;
    state.actionBusy = 'settings';
    state.settingsError = '';
    render({ preserve: true });
    try {
      const resp = normalizeSettings(await api('/api/settings', { method: 'POST', body: patch }));
      state.actionBusy = '';
      state.settings = resp;
      state.settingsDraft = makeSettingsDraft(resp);
      state.settingsDirty = false;
      syncComposerLimits();
      render({ preserve: true });
      toast('设置已保存', 'success');
    } catch (e) {
      state.actionBusy = '';
      render({ preserve: true });
      toast('保存失败：' + (e.message || '未知错误'), 'error', 5600);
    }
  }

  async function runCheck() {
    if (state.checking) return;
    state.checking = true;
    render({ preserve: true });
    try {
      const res = await api('/api/check', { method: 'POST', body: {} });
      state.checkResults = res && typeof res === 'object' ? res : {};
    } catch (e) {
      toast('环境检查失败：' + (e.message || '未知错误'), 'error', 4800);
    }
    state.checking = false;
    if (state.view === 'settings') render({ preserve: true });
  }

  function renderSettings() {
    if (!state.settings || !state.settingsDraft) {
      return h('div', { class: 'boot' }, h('span', { class: 'spinner spinner-lg', 'aria-hidden': 'true' }), h('p', null, '正在读取设置…'));
    }
    const s = state.settings;
    const d = state.settingsDraft;
    const busy = !!state.actionBusy;
    const dirty = Object.keys(buildSettingsPatch()).length > 0;
    const wrap = h('div', { class: 'settings-layout' });

    wrap.appendChild(h('div', { class: 'page-head' },
      h('h1', null, '设置'),
      h('p', null, '管理生成服务、数据授权和默认预算，检查本地 Godot 环境。')
    ));

    if (state.settingsError) {
      wrap.appendChild(h('div', { class: 'form-error', role: 'alert' }, icon('alert'), h('span', null, '读取设置失败：' + state.settingsError)));
    }

    // 运行模式
    function modeCard(value, ic, title, desc) {
      const active = d.mode === value;
      return h('button', {
        class: 'mode-card' + (active ? ' active' : ''), type: 'button', 'aria-pressed': active ? 'true' : 'false',
        onclick: function () {
          d.mode = value;
          state.settingsDirty = Object.keys(buildSettingsPatch()).length > 0;
          render({ preserve: true });
        }
      },
        h('span', { class: 'mode-check' }, icon('check')),
        h('b', null, icon(ic), title),
        h('span', null, desc)
      );
    }
    wrap.appendChild(h('div', { class: 'set-card' },
      h('div', { class: 'set-head' },
        h('div', { class: 'set-ic' }, icon('zap')),
        h('div', null,
          h('h2', { class: 'set-title' }, '运行模式'),
          h('p', { class: 'set-desc' }, '在线生成前，请先配置密钥、授权和预算。')
        )
      ),
      h('div', { class: 'mode-cards' },
        modeCard('offline', 'shield', '离线模式（免费）', '用本地规则生成方案和 3D 占位模型，无需密钥，素材保留在本机。'),
        modeCard('live', 'zap', '在线模式（按量计费）', '看图、规划和编程按 token 计费，Meshy 制作 3D 模型消耗积分。')
      )
    ));

    // 模型服务
    wrap.appendChild(h('div', { class: 'set-card' },
      h('div', { class: 'set-head' },
        h('div', { class: 'set-ic' }, icon('spark')),
        h('div', null,
          h('h2', { class: 'set-title' }, '模型服务 · 看图 / 规划 / 编程'),
          h('p', { class: 'set-desc' }, '分别指定看图、规划和编程使用的模型；同一计费服务的多个模型共用本项目对它的限额。密钥仅保存在本机，不会写入游戏工程、导出包或日志。')
        )
      ),
      h('div', { class: 'field' },
        h('label', { class: 'field-label' }, h('span', null, 'API Key'), s.has_openai_key ? h('small', null, '已保存，留空保持不变') : h('small', null, '尚未配置')),
        h('div', { class: 'key-wrap' },
          settingsTextInput('openai_key', { type: 'password', label: '模型服务 API Key', placeholder: s.has_openai_key ? '已保存密钥，留空保持不变' : 'sk-…', autocomplete: 'new-password' }),
          s.has_openai_key ? h('span', { class: 'key-badge tag tone-mint' }, '已配置') : h('span', { class: 'key-badge tag tone-slate' }, '未配置')
        )
      ),
      h('div', { class: 'set-sub' }, icon('layers'), '模型分配'),
      h('div', { class: 'set-grid' },
        h('div', { class: 'field' }, h('label', { class: 'field-label' }, '看图模型'), settingsTextInput('vision_model', { label: '看图模型', placeholder: '例如：视觉模型名称' })),
        h('div', { class: 'field' }, h('label', { class: 'field-label' }, '规划模型'), settingsTextInput('plan_model', { label: '规划模型', placeholder: '例如：规划模型名称' })),
        h('div', { class: 'field' }, h('label', { class: 'field-label' }, '编程模型'), settingsTextInput('code_model', { label: '编程模型', placeholder: '例如：代码模型名称' }))
      ),
      h('div', { class: 'set-sub' }, icon('wallet'), '价格（用于计算预留上界）'),
      h('div', { class: 'set-grid two' },
        h('div', { class: 'field' },
          h('label', { class: 'field-label' }, h('span', null, '输入价格'), h('small', null, 'USD / 1M tokens')),
          settingsTextInput('input_price', { type: 'number', min: '0', step: '0.01', label: '输入价格（USD / 1M tokens）', placeholder: '0.00' }),
          h('div', { class: 'field-hint' }, '请填写你核实过的保守价格，用于预留本次支出上界。')
        ),
        h('div', { class: 'field' },
          h('label', { class: 'field-label' }, h('span', null, '输出价格'), h('small', null, 'USD / 1M tokens')),
          settingsTextInput('output_price', { type: 'number', min: '0', step: '0.01', label: '输出价格（USD / 1M tokens）', placeholder: '0.00' }),
          h('div', { class: 'field-hint' }, '价格随模型与选项变化，请按服务商计价页核实后填写。')
        )
      ),
      h('div', { class: 'set-sub' }, icon('shield'), '数据授权'),
      h('div', { class: 'toggle-stack' },
        toggleRow('看图与规划', '允许将参考图（仅裁剪后的主体区域）与玩法文字发送给模型服务，用于识别主体与生成方案。未授权时图片不会发送，也不会发生未受限的付费调用。', !!d.allow_plan, function (v) { d.allow_plan = v; markSettingsDirty(); }, 'set-allow_plan'),
        toggleRow('编程与修改', '允许将方案与必要的工程上下文发送给模型服务，用于生成与修改 Godot 代码。', !!d.allow_code, function (v) { d.allow_code = v; markSettingsDirty(); }, 'set-allow_code')
      )
    ));

    // Meshy
    wrap.appendChild(h('div', { class: 'set-card' },
      h('div', { class: 'set-head' },
        h('div', { class: 'set-ic violet' }, icon('cube')),
        h('div', null,
          h('h2', { class: 'set-title' }, '3D 服务 · Meshy'),
          h('p', { class: 'set-desc' }, '独立配置，使用你自己的 Meshy API Key（需 Pro 或以上套餐）。当前使用 Meshy 7.5 和 Meshy 7 贴图。请核实单次报价，至少预留 30 积分。')
        )
      ),
      h('div', { class: 'field' },
        h('label', { class: 'field-label' }, h('span', null, 'Meshy API Key'), s.has_meshy_key ? h('small', null, '已保存，留空保持不变') : h('small', null, '尚未配置')),
        h('div', { class: 'key-wrap' },
          settingsTextInput('meshy_key', { type: 'password', label: 'Meshy API Key', placeholder: s.has_meshy_key ? '已保存密钥，留空保持不变' : 'msy_…', autocomplete: 'new-password' }),
          s.has_meshy_key ? h('span', { class: 'key-badge tag tone-mint' }, '已配置') : h('span', { class: 'key-badge tag tone-slate' }, '未配置')
        )
      ),
      h('div', { class: 'set-grid two', style: 'margin-top:14px' },
        h('div', { class: 'field' },
          h('label', { class: 'field-label' }, h('span', null, '单任务预计积分'), h('small', null, '积分 / 任务')),
          settingsTextInput('meshy_price', { type: 'number', min: '0', step: '1', label: 'Meshy 单任务预计积分', placeholder: '例如：30' }),
          h('div', { class: 'field-hint' }, '用于预留每次 3D 任务的积分上界；实际以供应商账单为准。')
        )
      ),
      h('div', { class: 'set-sub' }, icon('shield'), '数据授权'),
      h('div', { class: 'toggle-stack' },
        toggleRow('3D 资产制作', '允许将主体参考图与必要素材发送给 Meshy，用于生成模型、贴图与绑定动画。换服务或扩大上传范围前需要重新授权；撤销后停止发送新内容。', !!d.allow_meshy, function (v) { d.allow_meshy = v; markSettingsDirty(); }, 'set-allow_meshy')
      )
    ));

    // 默认限额
    wrap.appendChild(h('div', { class: 'set-card' },
      h('div', { class: 'set-head' },
        h('div', { class: 'set-ic mint' }, icon('target')),
        h('div', null,
          h('h2', { class: 'set-title' }, '新项目默认限额'),
          h('p', { class: 'set-desc' }, '在 Settings 中设置各服务的默认限额，新项目创建时复制。项目可单独调整，修改默认值不追溯已有项目。没有预设固定金额或积分数；留空会阻止付费请求。')
        )
      ),
      h('div', { class: 'set-grid two' },
        h('div', { class: 'field' },
          h('label', { class: 'field-label' }, h('span', null, '模型服务默认限额'), h('small', null, 'USD')),
          inputAffix(settingsTextInput('openai_limit', { type: 'number', min: '0', step: '0.01', label: '模型服务默认限额（USD）', placeholder: '留空会阻止付费请求' }), '$', null),
          h('div', { class: 'field-hint' }, '同一项目的看图、规划、编程共用这一限额。')
        ),
        h('div', { class: 'field' },
          h('label', { class: 'field-label' }, h('span', null, 'Meshy 默认限额'), h('small', null, '积分')),
          inputAffix(settingsTextInput('meshy_limit', { type: 'number', min: '0', step: '1', label: 'Meshy 默认限额（积分）', placeholder: '留空会阻止付费请求' }), null, '积分'),
          h('div', { class: 'field-hint' }, '与美元余额分开记录，不相加、不互相借用。')
        )
      )
    ));

    // 本地检查
    const checkRows = [];
    if (state.checkResults && typeof state.checkResults === 'object') {
      [['openai', '模型服务'], ['meshy', '3D 服务（Meshy）'], ['godot', 'Godot 引擎'], ['template', 'Web 导出模板'], ['browser', '浏览器环境']].forEach(function (pair) {
        const raw = state.checkResults[pair[0]];
        const text = raw === null || raw === undefined || raw === '' ? '未返回结果' : String(raw);
        const tone = checkTone(text);
        const ic = tone === 'ok' ? 'check' : tone === 'warn' ? 'alert' : 'info';
        checkRows.push(h('div', { class: 'check-item ' + tone },
          h('div', { class: 'check-dot' }, icon(ic)),
          h('div', { class: 'check-item-body' }, h('b', null, pair[1]), h('span', null, text))
        ));
      });
    }
    wrap.appendChild(h('div', { class: 'set-card' },
      h('div', { class: 'set-head' },
        h('div', { class: 'set-ic sky' }, icon('shield')),
        h('div', null,
          h('h2', { class: 'set-title' }, '服务能力与本地环境检查'),
          h('p', { class: 'set-desc' }, '在产生费用前检查服务配置、本地 Godot 引擎、Web 导出模板与浏览器环境。检查本身不产生费用；如需付费检查，必须明确归属项目并走预算检查。')
        )
      ),
      h('div', { class: 'run-actions', style: 'margin-top:0;margin-bottom:14px' },
        h('button', { class: 'btn btn-primary' + (state.checking ? ' btn-busy' : ''), type: 'button', disabled: state.checking, onclick: runCheck },
          state.checking ? '正在检查…' : '运行检查', state.checking ? null : icon('shield'))
      ),
      checkRows.length ? h('div', { class: 'check-list-static' }, checkRows) : h('p', { class: 'card-sub' }, '尚未运行检查。点击「运行检查」查看服务可用性、计费单位与本地依赖状态。')
    ));

    // 数据流向
    const privacyItems = [
      { ic: 'eye', title: '规划阶段 → 模型服务', text: '发送裁剪后的主体参考图与玩法文字，用于识别主体、生成方案与估算；仅在开启「看图与规划」授权且在线模式下发送。' },
      { ic: 'cube', title: '制作阶段 → Meshy', text: '发送主体参考图与必要素材，用于生成带贴图的模型；按积分计费，使用你自己的 Key。' },
      { ic: 'code', title: '制作与修改 → 模型服务', text: '发送方案与必要的工程上下文，用于生成与修改 Godot 代码；按 token 用量计费。' },
      { ic: 'shield', title: '始终留在本机', text: '工程、账本、版本快照、导出包与密钥保存在本地；游戏运行时不需要工作台、Godot 或任何生成服务密钥。' },
      { ic: 'wallet', title: '哪些步骤会收费', text: '看图、规划、编程、3D 建模、付费重试与修复，以及付费重规划。离线模式全部免费；预览、下载、回退、对账与本地试玩不收费。' }
    ];
    wrap.appendChild(h('div', { class: 'set-card' },
      h('div', { class: 'set-head' },
        h('div', { class: 'set-ic mint' }, icon('info')),
        h('div', null,
          h('h2', { class: 'set-title' }, '数据去向与费用说明'),
          h('p', { class: 'set-desc' }, '工作台只把必要内容发送给已授权的服务；撤销授权后停止发送新内容，换服务或扩大上传范围前会先补充授权。')
        )
      ),
      h('div', { class: 'privacy-grid' }, privacyItems.map(function (it) {
        return h('div', { class: 'privacy-item' }, icon(it.ic), h('div', null, h('b', null, it.title), h('span', null, it.text)));
      }))
    ));

    // 保存条
    const saveBar = h('div', { class: 'save-bar' },
      h('div', { class: 'save-state' + (dirty ? ' dirty' : ''), 'data-save-state': '' }, h('span', { class: 'dot' }), dirty ? '有未保存的更改' : '所有更改已保存'),
      h('span', { class: 'spacer' }),
      h('button', {
        class: 'btn btn-ghost btn-sm', type: 'button', disabled: !dirty || busy, 'data-settings-reset': '',
        onclick: function () { state.settingsDraft = makeSettingsDraft(state.settings); state.settingsDirty = false; render({ preserve: true }); }
      }, '放弃更改'),
      h('button', {
        class: 'btn btn-primary' + (busy === 'settings' ? ' btn-busy' : ''), type: 'button', disabled: !dirty || busy, 'data-save-settings': '', onclick: saveSettings
      }, busy === 'settings' ? '保存中…' : '保存设置', busy === 'settings' ? null : icon('check'))
    );
    wrap.querySelector('.page-head').after(saveBar);

    return wrap;
  }

  /* ------------------------------------------------------------------------
     全局事件与启动
     ------------------------------------------------------------------------ */

  function bindGlobalEvents() {
    window.addEventListener('hashchange', handleRoute);
    // Keep the canvas focused. Only the active game frame can unlock its review.
    window.addEventListener('message', function (event) {
      if (event.data !== 'harness:play-input' || !isPreviewLive()) return;
      const iframe = document.getElementById('play-frame');
      if (event.source !== iframe.contentWindow || event.origin !== new URL(iframe.src).origin) return;
      state.played.add(state.projectId + ':' + state.previewVersion);
      document.querySelectorAll('[data-await-play]').forEach(function (btn) {
        btn.disabled = !!state.actionBusy;
      });
      document.querySelector('[data-accept-hint]')?.remove();
    });
    window.addEventListener('paste', function (e) {
      if (!state.ready || state.loadError) return;
      const mr = document.getElementById('modal-root');
      if (mr && mr.children.length) return;
      const cd = e.clipboardData;
      if (!cd || !cd.items) return;
      let file = null;
      for (let i = 0; i < cd.items.length; i++) {
        const it = cd.items[i];
        if (it.type && it.type.indexOf('image/') === 0) {
          file = it.getAsFile();
          if (file) break;
        }
      }
      if (!file) return;
      if (state.view === 'home' && !state.libraryOnly && !state.composer.busy) {
        e.preventDefault();
        handleFile(file, 'composer');
      } else if (state.view === 'project' && state.project && state.project.confirmed && state.tab === 'chat' && !state.chat.busy) {
        e.preventDefault();
        handleFile(file, 'chat');
      }
    });
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden && state.view === 'project' && state.project && state.project.status === 'running' && !pollTimer) schedulePoll();
    });
  }

  async function init() {
    bindGlobalEvents();
    try {
      const s = await api('/api/settings');
      state.settings = normalizeSettings(s);
      state.settingsDraft = makeSettingsDraft(state.settings);
      syncComposerLimits();
    } catch (e) {
      state.loadError = e.message || '初始化失败';
      state.ready = true;
      render();
      return;
    }
    state.ready = true;
    try {
      const list = await api('/api/projects');
      state.projects = Array.isArray(list) ? list : [];
    } catch (e) {
      state.projectsError = e.message || '无法读取项目列表';
    }
    await handleRoute();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
