/* QIUOS 安装程序 - 前端交互 */
const API = '';
let currentStep = 1;
let selectedDisk = null;
let pollTimer = null;

const $ = (id) => document.getElementById(id);

function goStep(n) {
  currentStep = n;
  document.querySelectorAll('.step-content').forEach((el) => el.classList.remove('active'));
  document.querySelectorAll('.step').forEach((el) => {
    const s = Number(el.dataset.step);
    el.classList.toggle('active', s === n);
    el.classList.toggle('done', s < n);
  });
  $('content-' + n).classList.add('active');
  $('btn-back').disabled = n === 1;
  $('btn-next').textContent = n === 4 ? '完成' : '下一步';
  if (n === 4) {
    $('btn-next').style.display = 'none';
  } else {
    $('btn-next').style.display = 'flex';
  }
}

async function loadDisks() {
  try {
    const r = await fetch(API + '/api/disks');
    const data = await r.json();
    const list = $('disk-list');
    list.innerHTML = '';
    if (!data.disks || data.disks.length === 0) {
      list.innerHTML = '<div class="loading">未检测到可用磁盘</div>';
      return;
    }
    data.disks.forEach((d) => {
      const item = document.createElement('div');
      item.className = 'disk-item';
      item.innerHTML = `
        <input type="radio" name="disk" value="${d.name}">
        <div class="disk-icon"><svg viewBox="0 0 24 24" width="24" height="24"><path d="M4 4h16a2 2 0 012 2v12a2 2 0 01-2 2H4a2 2 0 01-2-2V6a2 2 0 012-2zm2 4h12v2H6V8zm0 4h12v2H6v-2zm0 4h8v2H6v-2z" fill="currentColor"/></svg></div>
        <div class="disk-info"><b>/dev/${d.name}</b><span>${d.model || '未知型号'} · ${d.children.length} 个分区</span></div>
        <div class="disk-size">${d.size}</div>`;
      item.addEventListener('click', () => {
        document.querySelectorAll('.disk-item').forEach((x) => x.classList.remove('selected'));
        item.classList.add('selected');
        item.querySelector('input').checked = true;
        selectedDisk = d.name;
      });
      list.appendChild(item);
    });
    if (data.dry_run) {
      $('dry-run-badge').classList.remove('hidden');
    }
  } catch (e) {
    $('disk-list').innerHTML = '<div class="loading">扫描磁盘失败: ' + e.message + '</div>';
  }
}

function validateStep(n) {
  if (n === 1 && !selectedDisk) {
    alert('请先选择一个磁盘');
    return false;
  }
  if (n === 3) {
    const pw = $('password').value;
    const pw2 = $('password2').value;
    const user = $('username').value.trim();
    if (!user) { alert('用户名不能为空'); return false; }
    if (pw !== pw2) { alert('两次输入的密码不一致'); return false; }
    if (pw.length < 1) { alert('密码不能为空'); return false; }
  }
  return true;
}

async function startInstall() {
  const payload = {
    target_disk: selectedDisk,
    mode: document.querySelector('input[name=partition]:checked').value,
    hostname: $('hostname').value.trim() || 'qiuos',
    username: $('username').value.trim() || 'qiu',
    password: $('password').value,
    locale: 'zh_CN.UTF-8',
  };
  try {
    await fetch(API + '/api/install', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    pollStatus();
  } catch (e) {
    $('install-log').textContent = '启动安装失败: ' + e.message;
  }
}

function pollStatus() {
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(async () => {
    try {
      const r = await fetch(API + '/api/status');
      const s = await r.json();
      $('progress-fill').style.width = s.percent + '%';
      $('progress-percent').textContent = s.percent + '%';
      $('progress-phase').textContent = s.message || s.phase;
      const log = $('install-log');
      log.textContent = (s.log || []).join('\n');
      log.scrollTop = log.scrollHeight;
      if (s.done) {
        clearInterval(pollTimer);
        if (s.error) {
          $('progress-phase').textContent = '安装失败: ' + s.error;
          $('progress-fill').style.background = 'var(--danger)';
        } else {
          $('done-box').classList.remove('hidden');
        }
      }
    } catch (e) {
      clearInterval(pollTimer);
      $('install-log').textContent = '轮询状态失败: ' + e.message;
    }
  }, 800);
}

$('btn-next').addEventListener('click', () => {
  if (!validateStep(currentStep)) return;
  if (currentStep < 4) {
    goStep(currentStep + 1);
  }
});
$('btn-back').addEventListener('click', () => {
  if (currentStep > 1) goStep(currentStep - 1);
});

document.querySelectorAll('.option-card').forEach((card) => {
  card.addEventListener('click', () => {
    document.querySelectorAll('.option-card').forEach((x) => x.classList.remove('selected'));
    card.classList.add('selected');
    card.querySelector('input').checked = true;
  });
});

loadDisks();
