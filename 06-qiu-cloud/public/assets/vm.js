/* QIU 云 · QEMU 虚拟机控制台（noVNC 客户端） */

(function () {
  'use strict';

  const $ = (s) => document.querySelector(s);
  const statusEl = $('#vm-status');
  const statusText = $('#vm-status-text');
  const meta = $('#vm-meta');
  const overlay = $('#overlay');
  const overlayTitle = $('#overlay-title');
  const overlayText = $('#overlay-text');
  const overlaySteps = $('#overlay-steps');
  const overlayAction = $('#overlay-action');
  const alertEl = $('#vm-alert');
  const stage = $('#stage');

  let rfb = null;
  let pollTimer = null;
  let canControl = false;

  function alertMsg(msg) {
    alertEl.textContent = msg;
    alertEl.classList.add('show');
    clearTimeout(alertMsg._t);
    alertMsg._t = setTimeout(() => alertEl.classList.remove('show'), 4000);
  }

  function fmtUptime(sec) {
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return m + ' 分 ' + String(s).padStart(2, '0') + ' 秒';
  }

  function showOverlay(title, text, withAction) {
    overlay.classList.remove('hidden');
    overlayTitle.textContent = title;
    overlayText.textContent = text;
    overlaySteps.classList.add('hidden');
    overlayAction.style.display = withAction ? 'inline-flex' : 'none';
  }

  async function api(url, method) {
    const res = await fetch(url, {
      method: method || 'GET',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    });
    let data = null;
    try { data = await res.json(); } catch (_) {}
    if (!res.ok) throw new Error((data && data.error) || ('请求失败 ' + res.status));
    return data;
  }

  function disconnect() {
    if (rfb) {
      try { rfb.disconnect(); } catch (_) {}
      rfb = null;
    }
  }

  function connectVNC() {
    disconnect();
    const scheme = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const url = scheme + '//' + location.host + '/vm/ws';
    showOverlay('正在连接虚拟机画面', 'WebSocket 已建立，正在同步 RFB 协议…', false);

    rfb = new RFB(document.getElementById('screen'), url, {
      credentials: {},
      focusOnClick: true,
      scaleMode: 0, // none
    });
    rfb.viewOnly = false;

    rfb.addEventListener('connect', () => {
      overlay.classList.add('hidden');
      statusText.textContent = '已连接 · 运行中';
      statusEl.className = 'vm-status running';
    });
    rfb.addEventListener('disconnect', () => {
      if (!document.hidden) alertMsg('画面连接已断开，正在尝试恢复…');
      showOverlay('画面已断开', '虚拟机仍在运行，点击下面按钮或刷新页面重新连接。', true);
      overlayAction.textContent = '重新连接';
    });
    rfb.addEventListener('credentialsrequired', () => {
      alertMsg('虚拟机未设置 VNC 密码，无需输入');
    });
  }

  async function poll() {
    try {
      const data = await api('/api/vm/status');
      canControl = data.canControl;
      const st = data.status;

      if (st === 'off') {
        statusEl.className = 'vm-status';
        statusText.textContent = '未启动';
        meta.textContent = '无运行中实例';
        showOverlay('启动你的 QIUOS 虚拟机',
          '后端将启动 QEMU（无 KVM，纯软件模拟，首次进桌面约需数分钟）。同一时刻全局只运行一台。', true);
        overlayAction.textContent = '启动虚拟机';
        overlayAction.dataset.act = 'start';
        return;
      }

      if (st === 'error') {
        statusEl.className = 'vm-status error';
        statusText.textContent = '启动失败';
        meta.textContent = data.error || '';
        showOverlay('虚拟机启动失败', data.error || '未知错误，请查看服务端日志后重试。', canControl);
        overlayAction.textContent = '重新启动';
        overlayAction.dataset.act = 'start';
        return;
      }

      statusEl.className = 'vm-status ' + st;
      statusText.textContent = st === 'starting' ? 'QEMU 正在启动…' : '运行中';
      meta.textContent = 'PID ' + data.pid + ' · ' + data.memoryMb + 'MB · SMP ' + data.smp
        + (data.kvm ? ' · KVM' : ' · TCG') + (data.uptimeSec ? ' · ' + fmtUptime(data.uptimeSec) : '');

      if (st === 'starting') {
        showOverlay('正在启动 QEMU',
          '正在等待 VNC 端口就绪。首次启动需加载内核与桌面，画面稍后自动出现。', false);
        overlaySteps.classList.remove('hidden');
        if (!rfb) setTimeout(poll, 2000);
        return;
      }

      if (st === 'running' && !rfb) {
        connectVNC();
      }
    } catch (err) {
      statusEl.className = 'vm-status error';
      statusText.textContent = '状态获取失败';
      showOverlay('无法获取虚拟机状态', err.message, false);
    }
  }

  overlayAction.addEventListener('click', async () => {
    const act = overlayAction.dataset.act || (canControl ? 'reconnect' : 'start');
    overlayAction.disabled = true;
    try {
      if (act === 'start') {
        const res = await api('/api/vm/start', 'POST');
        statusText.textContent = 'QEMU 正在启动…';
        meta.textContent = 'PID ' + res.state.pid + ' · 等待 VNC 就绪';
        setTimeout(poll, 1500);
      } else {
        connectVNC();
      }
    } catch (err) {
      alertMsg(err.message);
    } finally {
      overlayAction.disabled = false;
    }
  });

  $('#power').addEventListener('click', async () => {
    if (!canControl) return alertMsg('虚拟机由其他用户占用，无法关机');
    if (!window.confirm('确定关闭虚拟机？未保存的桌面数据将丢失。')) return;
    try {
      await api('/api/vm/stop', 'POST');
      disconnect();
      poll();
    } catch (err) {
      alertMsg(err.message);
    }
  });

  $('#cad').addEventListener('click', () => {
    if (!rfb) return alertMsg('尚未连接虚拟机画面');
    rfb.sendKey(0xffe3, true); // Ctrl
    rfb.sendKey(0xffe9, true); // Alt
    rfb.sendKey(0xffff, true); // Delete
    rfb.sendKey(0xffff, false);
    rfb.sendKey(0xffe9, false);
    rfb.sendKey(0xffe3, false);
  });

  $('#fullscreen').addEventListener('click', () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else stage.requestFullscreen && stage.requestFullscreen();
  });

  document.addEventListener('keydown', (e) => {
    // 浏览器保留组合键不拦截，其余交给 noVNC
    if (e.ctrlKey && e.altKey) return;
  });

  window.addEventListener('beforeunload', disconnect);
  setInterval(poll, 10000);
  poll();
})();
