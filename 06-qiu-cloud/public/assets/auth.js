/* QIU 云 · 登录 / 注册 */

(function () {
  'use strict';

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  const tabs = $$('.auth-tab');
  const formLogin = $('#form-login');
  const formRegister = $('#form-register');

  function switchTab(name) {
    tabs.forEach((t) => t.classList.toggle('active', t.dataset.tab === name));
    formLogin.style.display = name === 'login' ? 'flex' : 'none';
    formRegister.style.display = name === 'register' ? 'flex' : 'none';
    const first = name === 'login' ? $('#login-email') : $('#reg-name');
    if (first && window.matchMedia('(min-width: 981px)').matches) first.focus({ preventScroll: true });
  }

  tabs.forEach((tab) => tab.addEventListener('click', () => switchTab(tab.dataset.tab)));

  $$('[data-focus-auth]').forEach((el) => {
    el.addEventListener('click', (e) => {
      e.preventDefault();
      const auth = $('#auth');
      if (auth) auth.scrollIntoView({ behavior: 'smooth', block: 'center' });
      setTimeout(() => switchTab('login'), 240);
    });
  });

  function showError(el, message) {
    if (!el) return;
    el.textContent = message || '';
    el.classList.toggle('show', Boolean(message));
  }

  function busy(btn, on, label) {
    if (!btn) return;
    if (on) {
      btn.dataset.label = btn.textContent;
      btn.textContent = label || '处理中…';
      btn.disabled = true;
    } else {
      if (btn.dataset.label) btn.textContent = btn.dataset.label;
      btn.disabled = false;
    }
  }

  async function post(url, payload) {
    const res = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload || {}),
    });
    let data = null;
    try { data = await res.json(); } catch (_) {}
    if (!res.ok) throw new Error((data && data.error) || '请求失败（' + res.status + '）');
    return data;
  }

  formLogin.addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = $('#login-submit');
    showError($('#login-error'), '');
    const email = $('#login-email').value.trim();
    const password = $('#login-password').value;
    if (!email || !password) return showError($('#login-error'), '请填写邮箱和密码');
    busy(btn, true, '正在验证…');
    try {
      await post('/api/login', { email, password });
      btn.textContent = '已登录，正在进入…';
      location.href = '/console';
    } catch (err) {
      showError($('#login-error'), err.message);
      busy(btn, false);
    }
  });

  formRegister.addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = $('#register-submit');
    showError($('#register-error'), '');
    const name = $('#reg-name').value.trim();
    const email = $('#reg-email').value.trim();
    const password = $('#reg-password').value;
    if (!email) return showError($('#register-error'), '请填写邮箱');
    if (password.length < 8) return showError($('#register-error'), '密码至少 8 位字符');
    busy(btn, true, '正在创建实例…');
    try {
      await post('/api/register', { email, password, name });
      btn.textContent = '实例已就绪…';
      location.href = '/console?welcome=1';
    } catch (err) {
      showError($('#register-error'), err.message);
      busy(btn, false);
    }
  });

  // 已登录直接进入控制台
  fetch('/api/me', { headers: { Accept: 'application/json' } })
    .then((res) => (res.ok ? res.json() : null))
    .then((data) => {
      if (data && data.user) location.replace('/console');
    })
    .catch(() => {});
})();
