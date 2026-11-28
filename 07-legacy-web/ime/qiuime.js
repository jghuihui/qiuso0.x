/**
 * QIU IME 输入法 UI 控制器
 * 挂载到输入框：拦截拼音输入，显示候选栏，选词后回填。
 * 用法: QIUIME.attach(inputElement) 或 QIUIME.attachAll()
 */
(function (global) {
  'use strict';

  const engine = new global.QIUInputEngine(global.QIUDict);

  // 从 localStorage 恢复学习数据
  try {
    const saved = localStorage.getItem('qiuime.learning');
    if (saved) engine.importLearning(saved);
  } catch (e) {}

  let activeInput = null;
  let panel = null;

  function saveLearning() {
    try { localStorage.setItem('qiuime.learning', engine.exportLearning()); } catch (e) {}
  }

  /** 创建候选面板 */
  function ensurePanel() {
    if (panel) return panel;
    panel = document.createElement('div');
    panel.className = 'qiuime-panel';
    panel.innerHTML = `
      <div class="qiuime-pinyin" id="qiuime-pinyin"></div>
      <div class="qiuime-candidates" id="qiuime-candidates"></div>
      <div class="qiuime-hint">数字选词 · 空格确认 · Esc 取消 · +/- 翻页</div>`;
    document.body.appendChild(panel);
    return panel;
  }

  /** 渲染候选栏 */
  function render() {
    if (!engine.active || !activeInput) { hidePanel(); return; }
    ensurePanel();
    panel.classList.remove('hidden');

    const pinyinEl = panel.querySelector('#qiuime-pinyin');
    const candEl = panel.querySelector('#qiuime-candidates');
    pinyinEl.textContent = engine.buffer;

    const page = engine.currentPage();
    candEl.innerHTML = '';
    page.forEach((word, i) => {
      const btn = document.createElement('button');
      btn.className = 'qiuime-cand';
      btn.innerHTML = `<span class="qiuime-num">${i + 1}</span>${word}`;
      btn.addEventListener('mousedown', (e) => {
        e.preventDefault();
        commit(word);
      });
      candEl.appendChild(btn);
    });

    // 定位到输入框下方
    const rect = activeInput.getBoundingClientRect();
    panel.style.left = Math.max(8, rect.left) + 'px';
    panel.style.top = (rect.bottom + window.scrollY + 6) + 'px';
  }

  function hidePanel() {
    if (panel) panel.classList.add('hidden');
  }

  /** 提交候选词到输入框 */
  function commit(word) {
    if (!activeInput) return;
    const start = activeInput.selectionStart ?? activeInput.value.length;
    const end = activeInput.selectionEnd ?? activeInput.value.length;
    activeInput.value = activeInput.value.slice(0, start) + word + activeInput.value.slice(end);
    const pos = start + word.length;
    activeInput.setSelectionRange(pos, pos);
    activeInput.dispatchEvent(new Event('input', { bubbles: true }));
    engine.clear();
    saveLearning();
    hidePanel();
  }

  /** 绑定单个输入框 */
  function attach(input) {
    if (input.dataset.qiuimeAttached) return;
    input.dataset.qiuimeAttached = '1';

    input.addEventListener('keydown', (e) => {
      if (engine.active) {
        // 候选状态下的按键处理
        if (/^[0-9]$/.test(e.key)) {
          e.preventDefault();
          const idx = Number(e.key) - 1;
          const start = engine.page * engine.pageSize;
          const word = engine.candidates[start + idx];
          if (word) commit(word);
          return;
        }
        if (e.key === ' ') {
          e.preventDefault();
          const page = engine.currentPage();
          if (page.length) commit(page[0]);
          return;
        }
        if (e.key === 'Escape') {
          e.preventDefault();
          engine.clear();
          hidePanel();
          return;
        }
        if (e.key === '=' || e.key === '+') {
          e.preventDefault();
          if (engine.nextPage()) render();
          return;
        }
        if (e.key === '-') {
          e.preventDefault();
          if (engine.prevPage()) render();
          return;
        }
        if (e.key === 'Backspace') {
          e.preventDefault();
          engine.backspace();
          render();
          return;
        }
      }
      // 拼音字母：拦截并进入输入状态（仅在英文模式下）
      if (/^[a-z]$/i.test(e.key) && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault();
        activeInput = input;
        engine.input(e.key);
        render();
      }
    });

    input.addEventListener('blur', () => {
      setTimeout(() => { engine.clear(); hidePanel(); }, 150);
    });
  }

  /** 批量绑定 */
  function attachAll(selector) {
    document.querySelectorAll(selector || 'input[type=text], textarea, [contenteditable=true]').forEach(attach);
  }

  global.QIUIME = { attach, attachAll, engine, hidePanel };
})(window);
