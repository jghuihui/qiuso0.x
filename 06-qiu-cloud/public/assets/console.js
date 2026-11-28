/* QIU 云 · 控制台 */

(function () {
  'use strict';

  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));

  const APP_META = {
    files: { label: '文件', icon: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>' },
    terminal: { label: '终端', icon: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 9l3 3-3 3M12.5 15h4"/>' },
    browser: { label: '浏览器', icon: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.4 2.4 3.6 5.4 3.6 8.5S14.4 18.1 12 20.5C9.6 18.1 8.4 15.1 8.4 12S9.6 5.9 12 3.5z"/>' },
    notes: { label: '便签', icon: '<path d="M5 4h10l4 4v12H5z"/><path d="M15 4v4h4M8 12h8M8 16h6"/>' },
    settings: { label: '设置', icon: '<circle cx="12" cy="12" r="3"/><path d="M12 3v2.2M12 18.8V21M3 12h2.2M18.8 12H21M5.6 5.6l1.6 1.6M16.8 16.8l1.6 1.6M18.4 5.6l-1.6 1.6M7.2 16.8l-1.6 1.6"/>' },
    calculator: { label: '计算器', icon: '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M8 7h8M8 11h2M12 11h2M16 11h.01M8 15h2M12 15h2M16 15h.01"/>' },
    appshop: { label: '应用商店', icon: '<path d="M4 8h16l-1.2 11a2 2 0 0 1-2 1.8H7.2a2 2 0 0 1-2-1.8z"/><path d="M9 8V6a3 3 0 0 1 6 0v2"/>' },
    photos: { label: '照片', icon: '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="8.5" cy="10" r="1.6"/><path d="M21 16l-5-5-6 8"/>' },
    media: { label: '媒体', icon: '<circle cx="12" cy="12" r="8.5"/><path d="M10 9l6 3-6 3z"/>' },
    clock: { label: '时钟', icon: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>' },
    weather: { label: '天气', icon: '<path d="M7 15a4 4 0 0 1 .6-8 5.5 5.5 0 0 1 10.3 1.6A3.4 3.4 0 0 1 17.5 15z"/>' },
  };

  let me = null;
  let meta = { accents: [], wallpapers: [], avatars: [], apps: [] };
  let draft = null;
  let dirty = false;

  const fmt = (iso) => {
    if (!iso) return '—';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '—';
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  };

  function toast(msg, isErr) {
    const el = $('#toast');
    el.textContent = msg;
    el.classList.toggle('err', Boolean(isErr));
    el.classList.add('show');
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.remove('show'), 2600);
  }

  function svg(path, size) {
    return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"${size ? ` width="${size}" height="${size}"` : ''}>${path}</svg>`;
  }

  /* ------------------------------------------------------------ 视图切换 */

  const TITLES = { overview: '概览', profile: '个性化', image: '系统镜像' };

  function setView(name) {
    $$('.side-link').forEach((b) => b.classList.toggle('active', b.dataset.view === name));
    $$('.view').forEach((v) => v.classList.toggle('active', v.dataset.view === name));
    $('#crumb-title').textContent = TITLES[name] || '概览';
    if (location.hash !== '#' + name) history.replaceState(null, '', '#' + name);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  $$('.side-link').forEach((btn) => btn.addEventListener('click', () => setView(btn.dataset.view)));

  /* ---------------------------------------------------------------- 渲染 */

  function renderIdentity() {
    $('#me-name').textContent = me.name || 'QIU 用户';
    $('#me-email').textContent = me.email;
    $('#me-avatar').src = '/os/' + (draft.avatar || meta.avatars[0]);
    $('#acct-email').textContent = me.email;
    $('#acct-last').textContent = fmt(me.lastLogin);
    $('#account-since').textContent = '自 ' + fmt(me.createdAt).slice(0, 10);
    $('#greeting').textContent = `你好，${me.name || 'QIU 用户'}`;
    $('#kv-user').textContent = `${draft.username}@${draft.hostname}`;
    $('#kv-host').textContent = draft.hostname;
    $('#kv-created').textContent = fmt(draft.createdAt);
    $('#kv-rev').textContent = 'v' + draft.rev;
    $('#preview-host').textContent = draft.hostname;
    $('#preview-user').textContent = `${draft.username}@${draft.hostname}`;
    $('#preview-wall').style.backgroundImage = `url("/os/${draft.wallpaper}")`;
    const icons = (draft.apps.length ? draft.apps : ['files', 'terminal', 'notes', 'settings']).slice(0, 4);
    $('#preview-icons').innerHTML = icons
      .map((id) => `<div class="preview-icon">${svg((APP_META[id] || APP_META.files).icon)}</div>`)
      .join('');
    document.documentElement.style.setProperty('--blue', draft.accent);
  }

  function renderAvatarPicker() {
    $('#avatar-picker').innerHTML = meta.avatars
      .map((src) => `<button type="button" class="avatar-opt${src === draft.avatar ? ' active' : ''}" data-avatar="${src}" aria-label="选择头像"><img src="/os/${src}" alt=""></button>`)
      .join('');
    $$('#avatar-picker .avatar-opt').forEach((btn) => {
      btn.addEventListener('click', () => {
        draft.avatar = btn.dataset.avatar;
        $$('#avatar-picker .avatar-opt').forEach((b) => b.classList.toggle('active', b === btn));
        $('#me-avatar').src = '/os/' + draft.avatar;
        markDirty();
      });
    });
  }

  function renderSwatches() {
    $('#swatches').innerHTML = meta.accents
      .map((c) => `<button type="button" class="swatch${c.toUpperCase() === draft.accent.toUpperCase() ? ' active' : ''}" data-accent="${c}" style="background:${c}" aria-label="主题色 ${c}"></button>`)
      .join('');
    $$('#swatches .swatch').forEach((btn) => {
      btn.addEventListener('click', () => {
        draft.accent = btn.dataset.accent.toUpperCase();
        $$('#swatches .swatch').forEach((b) => b.classList.toggle('active', b === btn));
        document.documentElement.style.setProperty('--blue', draft.accent);
        markDirty();
      });
    });
  }

  function renderWalls() {
    $('#wal-grid').innerHTML = meta.wallpapers
      .map((src) => {
        const name = src.split('/').pop().replace(/\.(png|jpe?g)$/i, '');
        return `<button type="button" class="wall-opt${src === draft.wallpaper ? ' active' : ''}" data-wall="${src}" style="background-image:url('/os/${src}')" aria-label="壁纸 ${name}"><span>${name}</span></button>`;
      })
      .join('');
    $$('#wal-grid .wall-opt').forEach((btn) => {
      btn.addEventListener('click', () => {
        draft.wallpaper = btn.dataset.wall;
        $$('#wal-grid .wall-opt').forEach((b) => b.classList.toggle('active', b === btn));
        $('#preview-wall').style.backgroundImage = `url("/os/${draft.wallpaper}")`;
        markDirty();
      });
    });
  }

  function renderApps() {
    $('#app-grid').innerHTML = meta.apps
      .map((id) => {
        const metaInfo = APP_META[id] || { label: id, icon: APP_META.files.icon };
        const on = draft.apps.includes(id);
        return `<button type="button" class="app-opt${on ? ' on' : ''}" data-app="${id}">${svg(metaInfo.icon)}${metaInfo.label}</button>`;
      })
      .join('');
    $('#app-count').textContent = draft.apps.length + ' 个';
    $$('#app-grid .app-opt').forEach((btn) => {
      btn.addEventListener('click', () => {
        const id = btn.dataset.app;
        const idx = draft.apps.indexOf(id);
        if (idx >= 0) {
          if (draft.apps.length <= 1) return toast('至少保留一个应用', true);
          draft.apps.splice(idx, 1);
        } else {
          if (draft.apps.length >= 8) return toast('最多八个应用', true);
          draft.apps.push(id);
        }
        btn.classList.toggle('on', draft.apps.includes(id));
        $('#app-count').textContent = draft.apps.length + ' 个';
        renderIdentity();
        markDirty();
      });
    });
  }

  function renderForm() {
    $('#f-display').value = draft.displayName;
    $('#f-user').value = draft.username;
    $('#f-host').value = draft.hostname;
    $('#f-lang').value = draft.language;
    renderAvatarPicker();
    renderSwatches();
    renderWalls();
    renderApps();
  }

  function markDirty() {
    dirty = true;
    const flag = $('#save-state');
    flag.textContent = '有未保存改动';
    flag.style.color = 'var(--amber)';
  }

  function markClean() {
    dirty = false;
    const flag = $('#save-state');
    flag.textContent = '已保存';
    flag.style.color = 'var(--green)';
  }

  ['#f-display', '#f-user', '#f-host'].forEach((sel) => {
    const el = $(sel);
    el.addEventListener('input', () => {
      if (sel === '#f-display') draft.displayName = el.value;
      if (sel === '#f-user') draft.username = el.value.toLowerCase();
      if (sel === '#f-host') draft.hostname = el.value.toLowerCase();
      $('#kv-user').textContent = `${draft.username || 'qiu'}@${draft.hostname || 'qiuos'}`;
      $('#preview-user').textContent = `${draft.username || 'qiu'}@${draft.hostname || 'qiuos'}`;
      $('#kv-host').textContent = draft.hostname || '—';
      $('#preview-host').textContent = draft.hostname || 'qiuos';
      markDirty();
    });
  });
  $('#f-lang').addEventListener('change', (e) => {
    draft.language = e.target.value;
    markDirty();
  });

  /* ---------------------------------------------------------------- 保存 */

  async function api(url, options) {
    const res = await fetch(url, Object.assign({ headers: { 'Content-Type': 'application/json' } }, options || {}));
    let data = null;
    try { data = await res.json(); } catch (_) {}
    if (!res.ok) {
      const err = new Error((data && data.error) || '请求失败');
      err.status = res.status;
      throw err;
    }
    return data;
  }

  $('#save').addEventListener('click', async () => {
    const btn = $('#save');
    const displayName = $('#f-display').value.trim();
    const username = $('#f-user').value.trim().toLowerCase();
    const hostname = $('#f-host').value.trim().toLowerCase();
    if (!displayName) return toast('显示名不能为空', true);
    if (!/^[a-z0-9._-]{2,24}$/.test(username)) return toast('用户名需 2–24 位，小写字母 / 数字 / . _ -', true);
    if (!/^[a-z0-9-]{2,24}$/.test(hostname)) return toast('主机名需 2–24 位，小写字母 / 数字 / 连字符', true);

    btn.disabled = true;
    const old = btn.textContent;
    btn.textContent = '保存中…';
    try {
      const payload = {
        displayName,
        username,
        hostname,
        avatar: draft.avatar,
        accent: draft.accent,
        wallpaper: draft.wallpaper,
        language: draft.language,
        apps: draft.apps,
      };
      const data = await api('/api/instance', { method: 'PUT', body: JSON.stringify(payload) });
      draft = data.instance;
      me.instance = data.instance;
      me.name = displayName;
      markClean();
      renderIdentity();
      $('#saved-flag').classList.add('show');
      setTimeout(() => $('#saved-flag').classList.remove('show'), 2200);
      toast('配置已保存到云端');
    } catch (err) {
      toast(err.message, true);
    } finally {
      btn.disabled = false;
      btn.textContent = old;
    }
  });

  $('#revert').addEventListener('click', () => {
    draft = JSON.parse(JSON.stringify(me.instance));
    renderIdentity();
    renderForm();
    markClean();
    toast('已还原为云端配置');
  });

  /* ---------------------------------------------------------------- 启动 */

  function launch() {
    try {
      localStorage.setItem('qiucloud.instance', JSON.stringify(Object.assign({}, draft, { uid: me.id })));
    } catch (_) {
      return toast('浏览器存储不可用，请关闭隐私模式后重试', true);
    }
    location.href = '/os/?cloud=1#qiuos-autologin';
  }

  $('#launch').addEventListener('click', launch);
  $('#launch-top').addEventListener('click', launch);
  const launch2 = $('#launch-2');
  if (launch2) launch2.addEventListener('click', launch);

  /* ---------------------------------------------------------------- 重置 */

  $('#reset').addEventListener('click', async () => {
    if (!window.confirm('重置会清空桌面内的文件与设置，并把实例配置恢复为默认值。继续？')) return;
    try {
      const data = await api('/api/instance/reset', { method: 'POST' });
      draft = data.instance;
      me.instance = data.instance;
      try {
        Object.keys(localStorage)
          .filter((k) => k.startsWith('fluentos.') || k === 'qiucloud.appliedRev' || k === 'qiucloud.instance')
          .forEach((k) => localStorage.removeItem(k));
      } catch (_) {}
      renderIdentity();
      renderForm();
      markClean();
      toast('实例已重置，下次启动为全新桌面');
    } catch (err) {
      toast(err.message, true);
    }
  });

  /* ---------------------------------------------------------------- 退出 */

  $('#logout').addEventListener('click', async () => {
    try { await api('/api/logout', { method: 'POST' }); } catch (_) {}
    location.href = '/';
  });

  window.addEventListener('beforeunload', (e) => {
    if (!dirty) return;
    e.preventDefault();
    e.returnValue = '';
  });

  /* ---------------------------------------------------------------- 初始化 */

  async function boot() {
    try {
      const data = await api('/api/me', { method: 'GET' });
      me = data.user;
    } catch (err) {
      if (err.status === 401) {
        location.replace('/');
        return;
      }
      toast(err.message, true);
      return;
    }

    try {
      meta = await api('/api/meta', { method: 'GET' });
    } catch (_) {}

    draft = JSON.parse(JSON.stringify(me.instance));

    // 时钟
    const tick = () => {
      const d = new Date();
      $('#preview-clock').textContent = String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
    };
    tick();
    setInterval(tick, 30000);

    renderIdentity();
    renderForm();
    markClean();

    const view = (location.hash || '').replace('#', '');
    setView(TITLES[view] ? view : 'overview');

    if (new URLSearchParams(location.search).get('welcome') === '1') {
      setTimeout(() => toast('实例已创建，先把外观调成你喜欢的，再启动'), 300);
    }
  }

  boot();
})();
