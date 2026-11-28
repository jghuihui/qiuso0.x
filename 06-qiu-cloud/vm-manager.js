'use strict';

/**
 * QIU 云 · QEMU 虚拟机管理器
 * ---------------------------------------------------------------
 * 全局单例：无 KVM 的纯软件模拟环境下，同时只运行一台 VM，避免内存耗尽。
 * QEMU 的 VNC 只绑定 127.0.0.1，外部访问必须经过本站的 WebSocket 桥接，
 * 不直接暴露 VNC 端口。
 */

const fs = require('fs');
const net = require('net');
const path = require('path');
const { spawn } = require('child_process');

const ROOT = path.resolve(__dirname);
const ISO = process.env.QIU_VM_ISO || path.join(ROOT, 'public', 'QIUOS-0.2.0.iso');
const LOG_DIR = path.join(ROOT, 'data');
const QEMU = process.env.QIU_QEMU || 'qemu-system-x86_64';
const MEM_MB = Math.max(768, Math.min(2048, Number(process.env.QIU_VM_MEM) || 1024));
const SMP = Math.max(1, Math.min(4, Number(process.env.QIU_VM_SMP) || 2));

const state = {
  status: 'off', // off | starting | running | error
  pid: null,
  vncPort: null,
  startedAt: null,
  owner: null,
  error: null,
  lastProbe: null,
};

let proc = null;
let launchTimer = null;
let watchdog = null;

function log(line) {
  console.log('[vm] ' + line);
}

function ensureDir() {
  try { fs.mkdirSync(LOG_DIR, { recursive: true }); } catch (_) {}
}

function freePort() {
  return new Promise((resolve, reject) => {
    const probe = net.createServer();
    probe.once('error', reject);
    probe.listen(0, '127.0.0.1', () => {
      const port = probe.address().port;
      probe.close(() => resolve(port));
    });
  });
}

function vncReachable(port) {
  return new Promise((resolve) => {
    const sock = net.connect({ host: '127.0.0.1', port }, () => {
      sock.destroy();
      resolve(true);
    });
    sock.setTimeout(700);
    sock.once('error', () => resolve(false));
    sock.once('timeout', () => { sock.destroy(); resolve(false); });
  });
}

function reset() {
  state.status = 'off';
  state.pid = null;
  state.vncPort = null;
  state.startedAt = null;
  state.owner = null;
  state.error = null;
  proc = null;
}

async function start(owner) {
  if (state.status === 'starting' || state.status === 'running') {
    return { ok: false, error: state.status === 'starting' ? '虚拟机正在启动中' : '虚拟机已在运行', state: status() };
  }
  if (!fs.existsSync(ISO)) {
    return { ok: false, error: 'ISO 镜像不存在：' + ISO };
  }
  ensureDir();

  state.status = 'starting';
  state.error = null;
  state.owner = owner || null;

  let port;
  try {
    port = await freePort();
  } catch (err) {
    reset();
    return { ok: false, error: '分配端口失败：' + err.message };
  }

  const serialLog = path.join(LOG_DIR, 'qemu-serial.log');
  const monitorSock = path.join(LOG_DIR, 'qemu-monitor.sock');
  try { if (fs.existsSync(monitorSock)) fs.unlinkSync(monitorSock); } catch (_) {}

  const args = [
    '-machine', 'q35',
    '-m', String(MEM_MB),
    '-smp', String(SMP),
    '-cdrom', ISO,
    '-boot', 'd',
    '-vga', 'std',
    '-vnc', '127.0.0.1:' + (port - 5900),
    '-serial', 'file:' + serialLog,
    '-monitor', 'unix:' + monitorSock + ',server,nowait',
    '-display', 'none',
    '-no-reboot',
    '-netdev', 'user,id=net0',
    '-device', 'virtio-net-pci,netdev=net0',
    '-device', 'virtio-balloon-pci',
  ];

  log('启动 ' + QEMU + ' -m ' + MEM_MB + ' -smp ' + SMP + ' · VNC ' + port);

  try {
    proc = spawn(QEMU, args, { cwd: ROOT, stdio: ['ignore', 'pipe', 'pipe'] });
  } catch (err) {
    reset();
    return { ok: false, error: '启动 QEMU 失败：' + err.message };
  }

  state.pid = proc.pid;
  state.vncPort = port;
  state.startedAt = new Date().toISOString();

  const errLog = path.join(LOG_DIR, 'qemu-stderr.log');
  let errBuf = '';
  proc.stderr.on('data', (chunk) => {
    errBuf += chunk.toString();
    if (errBuf.length > 8000) errBuf = errBuf.slice(-8000);
  });
  proc.stdout.on('data', () => {});

  proc.once('error', (err) => {
    log('QEMU 进程错误：' + err.message);
    if (state.status !== 'off') {
      state.status = 'error';
      state.error = err.message;
    }
  });

  proc.once('exit', (code, signal) => {
    log('QEMU 退出 code=' + code + ' signal=' + signal);
    if (errBuf.trim()) {
      try { fs.appendFileSync(errLog, '[' + new Date().toISOString() + ']\n' + errBuf + '\n'); } catch (_) {}
    }
    reset();
  });

  // 每 2 秒探测 VNC 端口，最长 40 秒
  let attempts = 0;
  clearInterval(launchTimer);
  launchTimer = setInterval(async () => {
    attempts += 1;
    state.lastProbe = new Date().toISOString();
    if (!proc || proc.exitCode !== null) {
      clearInterval(launchTimer);
      if (state.status === 'starting') {
        state.status = 'error';
        state.error = 'QEMU 进程提前退出';
      }
      return;
    }
    if (await vncReachable(port)) {
      clearInterval(launchTimer);
      state.status = 'running';
      log('VNC 已就绪 127.0.0.1:' + port);
    } else if (attempts >= 20) {
      clearInterval(launchTimer);
      state.status = 'error';
      state.error = 'VNC 端口 40 秒内未就绪（检查 qemu-stderr.log）';
      log(state.error);
    }
  }, 2000);

  return { ok: true, state: status() };
}

function stop() {
  if (!proc) {
    reset();
    return { ok: true, state: status() };
  }
  clearInterval(launchTimer);
  const target = proc;
  proc = null;
  try { target.kill('SIGTERM'); } catch (_) {}
  const killer = setTimeout(() => {
    try { target.kill('SIGKILL'); } catch (_) {}
  }, 2500);
  target.once('exit', () => clearTimeout(killer));
  reset();
  log('已停止');
  return { ok: true, state: status() };
}

function status() {
  return {
    status: state.status,
    pid: state.pid,
    vncPort: state.vncPort,
    startedAt: state.startedAt,
    owner: state.owner,
    error: state.error,
    memoryMb: MEM_MB,
    smp: SMP,
    kvm: fs.existsSync('/dev/kvm'),
    uptimeSec: state.startedAt
      ? Math.max(0, Math.floor((Date.now() - new Date(state.startedAt).getTime()) / 1000))
      : 0,
  };
}

function vncPort() {
  return state.status === 'running' ? state.vncPort : null;
}

// 进程退出时确保关掉 VM
function shutdown() {
  clearInterval(launchTimer);
  clearInterval(watchdog);
  if (proc) {
    try { proc.kill('SIGTERM'); } catch (_) {}
  }
}

process.on('exit', shutdown);
process.on('SIGTERM', () => { shutdown(); });

module.exports = { start, stop, status, vncPort, ISO, QEMU };
