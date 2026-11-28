'use strict';

/**
 * QIU 云 · 我的 QIUOS
 * 单端口 Node 服务：账号注册/登录、实例配置持久化、Web 桌面托管、ISO 分发跳转。
 * 零外部依赖。
 */

const http = require('http');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const VM = require('./vm-manager');
const WSBridge = require('./ws-bridge');

const ROOT = path.resolve(__dirname);
const PUBLIC_DIR = path.join(ROOT, 'public');
const OS_DIR = path.join(ROOT, 'os');
const DATA_DIR = path.join(ROOT, 'data');
const DB_FILE = path.join(DATA_DIR, 'db.json');

const PORT = Number(process.env.PORT) || 3000;
const ISO_URL = process.env.ISO_URL || '/QIUOS-0.2.0.iso';
const DOWNLOAD_PAGE = process.env.DOWNLOAD_PAGE || '/download';

const SECRET = process.env.QIU_SECRET || crypto.randomBytes(32).toString('hex');
const SESSION_TTL = 7 * 24 * 3600 * 1000;

/* ------------------------------------------------------------------ 存储 */

let db = { users: [], createdAt: new Date().toISOString() };

function loadDB() {
  try {
    fs.mkdirSync(DATA_DIR, { recursive: true });
    if (fs.existsSync(DB_FILE)) {
      const parsed = JSON.parse(fs.readFileSync(DB_FILE, 'utf8'));
      if (parsed && Array.isArray(parsed.users)) db = parsed;
    }
  } catch (err) {
    console.error('[db] 载入失败，使用内存存储:', err.message);
  }
}

let saveTimer = null;
function saveDB() {
  if (saveTimer) return;
  saveTimer = setTimeout(() => {
    saveTimer = null;
    try {
      fs.mkdirSync(DATA_DIR, { recursive: true });
      const tmp = DB_FILE + '.tmp';
      fs.writeFileSync(tmp, JSON.stringify(db, null, 2));
      fs.renameSync(tmp, DB_FILE);
    } catch (err) {
      console.error('[db] 写入失败（内存态继续服务）:', err.message);
    }
  }, 80);
}

/* ------------------------------------------------------------- 密码与会话 */

function hashPassword(password, salt) {
  return crypto.scryptSync(String(password), salt, 64).toString('hex');
}

function safeEqual(a, b) {
  const ba = Buffer.from(String(a));
  const bb = Buffer.from(String(b));
  if (ba.length !== bb.length) return false;
  return crypto.timingSafeEqual(ba, bb);
}

function b64url(buf) {
  return Buffer.from(buf).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function sign(payload) {
  const body = b64url(JSON.stringify(payload));
  const mac = b64url(crypto.createHmac('sha256', SECRET).update(body).digest());
  return body + '.' + mac;
}

function verify(token) {
  if (!token || token.indexOf('.') < 0) return null;
  const [body, mac] = token.split('.');
  const expect = b64url(crypto.createHmac('sha256', SECRET).update(body).digest());
  if (!mac || !safeEqual(mac, expect)) return null;
  try {
    const payload = JSON.parse(Buffer.from(body.replace(/-/g, '+').replace(/_/g, '/'), 'base64').toString('utf8'));
    if (!payload || !payload.exp || payload.exp < Date.now()) return null;
    return payload;
  } catch (_) {
    return null;
  }
}

function parseCookies(req) {
  const out = {};
  const raw = req.headers.cookie || '';
  raw.split(';').forEach((part) => {
    const idx = part.indexOf('=');
    if (idx < 0) return;
    out[part.slice(0, idx).trim()] = decodeURIComponent(part.slice(idx + 1).trim());
  });
  return out;
}

function currentUser(req) {
  const token = parseCookies(req).qiu_sid;
  const payload = verify(token);
  if (!payload) return null;
  return db.users.find((u) => u.id === payload.u) || null;
}

/* --------------------------------------------------------------- 输入校验 */

const ACCENTS = ['#7FB6F5', '#8FB8A8', '#C6A9E8', '#E0A98F', '#9DB4C0', '#E8EEF7'];
const WALLPAPERS = [
  'Theme/Picture/qiu-night.png',
  'Theme/Picture/Fluent-1.png',
  'Theme/Picture/Fluent-2.png',
  'Theme/Picture/Fluent-3.jpg',
  'Theme/Picture/Fluent-4.jpg',
  'Theme/Picture/Fluent-5.png',
  'Theme/Picture/Fluent-6.jpg',
];
const AVATARS = [
  'Theme/Profile_img/qiu-avatar.svg',
  'Theme/Profile_img/1.jpg',
  'Theme/Profile_img/2.jpg',
  'Theme/Profile_img/3.jpg',
  'Theme/Profile_img/4.jpg',
  'Theme/Profile_img/5.jpg',
];
const APPS = ['files', 'terminal', 'browser', 'notes', 'settings', 'calculator', 'appshop', 'photos', 'media', 'clock', 'weather'];

function str(value, max = 40) {
  return String(value == null ? '' : value).replace(/[\u0000-\u001f\u007f]/g, '').trim().slice(0, max);
}

function defaultInstance(name) {
  return {
    rev: 1,
    hostname: 'qiuos-' + crypto.randomBytes(2).toString('hex'),
    username: 'qiu',
    displayName: name || 'QIU 用户',
    avatar: AVATARS[0],
    accent: '#7FB6F5',
    wallpaper: WALLPAPERS[0],
    language: 'zh',
    apps: ['files', 'terminal', 'browser', 'notes', 'settings'],
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
  };
}

function sanitizeInstance(input, base) {
  const out = Object.assign({}, base);
  if (!input || typeof input !== 'object') return out;
  if (input.hostname !== undefined) {
    const h = str(input.hostname, 24).toLowerCase().replace(/[^a-z0-9-]/g, '-').replace(/^-+|-+$/g, '');
    if (h) out.hostname = h;
  }
  if (input.username !== undefined) {
    const u = str(input.username, 24).toLowerCase().replace(/[^a-z0-9._-]/g, '');
    if (u) out.username = u;
  }
  if (input.displayName !== undefined) {
    const d = str(input.displayName, 32);
    if (d) out.displayName = d;
  }
  if (input.avatar !== undefined && AVATARS.includes(input.avatar)) out.avatar = input.avatar;
  if (input.accent !== undefined && ACCENTS.includes(String(input.accent).toUpperCase())) {
    out.accent = String(input.accent).toUpperCase();
  }
  if (input.wallpaper !== undefined && WALLPAPERS.includes(input.wallpaper)) out.wallpaper = input.wallpaper;
  if (input.language !== undefined && ['zh', 'en'].includes(input.language)) out.language = input.language;
  if (Array.isArray(input.apps)) {
    const list = input.apps.filter((a) => APPS.includes(a)).slice(0, 8);
    if (list.length) out.apps = Array.from(new Set(list));
  }
  return out;
}

/* --------------------------------------------------------------- 静态服务 */

const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.gif': 'image/gif',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.ttf': 'font/ttf',
  '.mp3': 'audio/mpeg',
  '.mp4': 'video/mp4',
  '.webm': 'video/webm',
  '.wasm': 'application/wasm',
  '.md': 'text/markdown; charset=utf-8',
  '.txt': 'text/plain; charset=utf-8',
  '.map': 'application/json; charset=utf-8',
};

function resolveInside(base, urlPath) {
  const target = path.resolve(base, '.' + urlPath);
  if (target !== base && !target.startsWith(base + path.sep)) return null;
  return target;
}

function serveFile(req, res, filePath, { immutable = false } = {}) {
  let stat;
  try {
    stat = fs.statSync(filePath);
  } catch (_) {
    return false;
  }
  if (stat.isDirectory()) return false;

  const ext = path.extname(filePath).toLowerCase();
  const type = TYPES[ext] || 'application/octet-stream';
  const etag = 'W/"' + stat.size.toString(16) + '-' + stat.mtimeMs.toString(16) + '"';
  const lastMod = stat.mtime.toUTCString();

  if (req.headers['if-none-match'] === etag) {
    res.writeHead(304, { ETag: etag });
    res.end();
    return true;
  }

  const headers = {
    'Content-Type': type,
    'Last-Modified': lastMod,
    ETag: etag,
    'Accept-Ranges': 'bytes',
    'Cache-Control': immutable ? 'public, max-age=604800, immutable' : 'public, max-age=60',
  };

  const range = req.headers.range;
  if (range && /^bytes=\d*-\d*$/.test(range)) {
    const [startRaw, endRaw] = range.replace('bytes=', '').split('-');
    let start = startRaw === '' ? null : parseInt(startRaw, 10);
    let end = endRaw === '' ? null : parseInt(endRaw, 10);
    if (start === null && end !== null) {
      start = Math.max(0, stat.size - end);
      end = stat.size - 1;
    } else {
      end = end === null ? stat.size - 1 : Math.min(end, stat.size - 1);
    }
    if (start === null || start > end || start >= stat.size) {
      res.writeHead(416, { 'Content-Range': 'bytes */' + stat.size });
      res.end();
      return true;
    }
    headers['Content-Range'] = `bytes ${start}-${end}/${stat.size}`;
    headers['Content-Length'] = end - start + 1;
    res.writeHead(206, headers);
    if (req.method === 'HEAD') return res.end(), true;
    fs.createReadStream(filePath, { start, end }).pipe(res);
    return true;
  }

  headers['Content-Length'] = stat.size;
  res.writeHead(200, headers);
  if (req.method === 'HEAD') return res.end(), true;
  fs.createReadStream(filePath).pipe(res);
  return true;
}

/* ------------------------------------------------------------------ HTTP */

const buckets = new Map();
function rateLimited(ip, limit = 30, windowMs = 5 * 60 * 1000) {
  const now = Date.now();
  const b = buckets.get(ip) || { count: 0, reset: now + windowMs };
  if (now > b.reset) {
    b.count = 0;
    b.reset = now + windowMs;
  }
  b.count += 1;
  buckets.set(ip, b);
  return b.count > limit;
}

function json(res, code, data, extraHeaders = {}) {
  const body = JSON.stringify(data);
  res.writeHead(code, Object.assign({
    'Content-Type': 'application/json; charset=utf-8',
    'Content-Length': Buffer.byteLength(body),
    'Cache-Control': 'no-store',
  }, extraHeaders));
  res.end(body);
}

function readBody(req, limit = 32 * 1024) {
  return new Promise((resolve, reject) => {
    let size = 0;
    const chunks = [];
    req.on('data', (chunk) => {
      size += chunk.length;
      if (size > limit) {
        reject(new Error('payload_too_large'));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on('end', () => {
      try {
        resolve(chunks.length ? JSON.parse(Buffer.concat(chunks).toString('utf8')) : {});
      } catch (_) {
        reject(new Error('invalid_json'));
      }
    });
    req.on('error', reject);
  });
}

function publicUser(user) {
  return {
    id: user.id,
    email: user.email,
    name: user.name,
    createdAt: user.createdAt,
    lastLogin: user.lastLogin || null,
    instance: user.instance,
  };
}

function cookieHeader(token) {
  return `qiu_sid=${encodeURIComponent(token)}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${Math.floor(SESSION_TTL / 1000)}`;
}

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[a-z]{2,}$/i;

async function handleAPI(req, res, pathname) {
  const ip = (req.headers['x-forwarded-for'] || '').split(',')[0].trim() || req.socket.remoteAddress || '-';

  if (pathname === '/api/register' && req.method === 'POST') {
    if (rateLimited(ip, 12)) return json(res, 429, { error: '请求过于频繁，请稍后再试' });
    const body = await readBody(req);
    const email = str(body.email, 120).toLowerCase();
    const password = String(body.password || '');
    const name = str(body.name, 32) || email.split('@')[0];

    if (!EMAIL_RE.test(email)) return json(res, 400, { error: '邮箱格式不正确' });
    if (password.length < 8) return json(res, 400, { error: '密码至少 8 位' });
    if (password.length > 128) return json(res, 400, { error: '密码过长' });
    if (db.users.some((u) => u.email === email)) return json(res, 409, { error: '该邮箱已注册' });

    const salt = crypto.randomBytes(16).toString('hex');
    const user = {
      id: crypto.randomUUID(),
      email,
      name,
      salt,
      pw: hashPassword(password, salt),
      createdAt: new Date().toISOString(),
      lastLogin: new Date().toISOString(),
      instance: defaultInstance(name),
    };
    db.users.push(user);
    saveDB();

    const token = sign({ u: user.id, exp: Date.now() + SESSION_TTL });
    return json(res, 201, { user: publicUser(user) }, { 'Set-Cookie': cookieHeader(token) });
  }

  if (pathname === '/api/login' && req.method === 'POST') {
    if (rateLimited(ip, 20)) return json(res, 429, { error: '尝试次数过多，请稍后再试' });
    const body = await readBody(req);
    const email = str(body.email, 120).toLowerCase();
    const password = String(body.password || '');
    const user = db.users.find((u) => u.email === email);

    if (!user || !safeEqual(hashPassword(password, user.salt), user.pw)) {
      return json(res, 401, { error: '邮箱或密码不正确' });
    }
    user.lastLogin = new Date().toISOString();
    saveDB();
    const token = sign({ u: user.id, exp: Date.now() + SESSION_TTL });
    return json(res, 200, { user: publicUser(user) }, { 'Set-Cookie': cookieHeader(token) });
  }

  if (pathname === '/api/logout' && req.method === 'POST') {
    return json(res, 200, { ok: true }, { 'Set-Cookie': 'qiu_sid=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0' });
  }

  if (pathname === '/api/me' && req.method === 'GET') {
    const user = currentUser(req);
    if (!user) return json(res, 401, { error: '未登录' });
    return json(res, 200, { user: publicUser(user) });
  }

  if (pathname === '/api/instance' && req.method === 'PUT') {
    const user = currentUser(req);
    if (!user) return json(res, 401, { error: '未登录' });
    const body = await readBody(req);
    const next = sanitizeInstance(body, user.instance || defaultInstance(user.name));
    next.rev = (Number(user.instance && user.instance.rev) || 0) + 1;
    next.updatedAt = new Date().toISOString();
    user.instance = next;
    saveDB();
    return json(res, 200, { instance: next });
  }

  if (pathname === '/api/instance/reset' && req.method === 'POST') {
    const user = currentUser(req);
    if (!user) return json(res, 401, { error: '未登录' });
    user.instance = defaultInstance(user.name);
    user.instance.rev = (Number(user.instance.rev) || 1) + 1;
    saveDB();
    return json(res, 200, { instance: user.instance });
  }

  if (pathname === '/api/account' && req.method === 'DELETE') {
    const user = currentUser(req);
    if (!user) return json(res, 401, { error: '未登录' });
    db.users = db.users.filter((u) => u.id !== user.id);
    saveDB();
    return json(res, 200, { ok: true }, { 'Set-Cookie': 'qiu_sid=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0' });
  }

  if (pathname === '/api/update/latest' && req.method === 'GET') {
    // 版本信息：优先读 public/update.json（构建脚本生成），并用实际 ISO 文件校正大小与哈希
    let info = {
      version: '0.2.0',
      isoUrl: '/QIUOS-0.2.0.iso',
      sha256: '',
      size: 0,
      releasedAt: '',
      notes: '原生 GTK3 桌面 · 显卡/无线/蓝牙驱动与固件 · 首次启动向导 · 在线更新与重装',
      minVersion: '0.1.0',
    };
    try {
      const raw = fs.readFileSync(path.join(PUBLIC_DIR, 'update.json'), 'utf8');
      info = Object.assign(info, JSON.parse(raw));
    } catch (e) { /* 无 update.json 时用默认 */ }
    try {
      const isoName = path.basename(String(info.isoUrl || '').split('?')[0]);
      const isoPath = path.join(PUBLIC_DIR, isoName);
      if (isoName && fs.existsSync(isoPath)) {
        info.size = fs.statSync(isoPath).size;
        const shaFile = isoPath + '.sha256';
        if (fs.existsSync(shaFile)) {
          info.sha256 = fs.readFileSync(shaFile, 'utf8').trim().split(/\s+/)[0];
        }
        if (!info.releasedAt) info.releasedAt = fs.statSync(isoPath).mtime.toISOString().slice(0, 10);
      }
    } catch (e) { /* 忽略 */ }
    return json(res, 200, info, { 'Cache-Control': 'no-store' });
  }

  if (pathname === '/api/meta' && req.method === 'GET') {
    return json(res, 200, {
      version: '0.2.0',
      accounts: db.users.length,
      kernel: 'Linux 6.12 LTS',
      isoUrl: '/download/iso',
      downloadPage: DOWNLOAD_PAGE,
      accents: ACCENTS,
      wallpapers: WALLPAPERS,
      avatars: AVATARS,
      apps: APPS,
    });
  }

  // ---- QEMU 虚拟机：全局单例，需登录，非 owner 只能看状态
  if (pathname === '/api/vm/status' && req.method === 'GET') {
    const user = currentUser(req);
    if (!user) return json(res, 401, { error: '未登录' });
    const s = VM.status();
    return json(res, 200, {
      ...s,
      canControl: !s.owner || s.owner === user.id,
      wsPath: '/vm/ws',
    });
  }

  if (pathname === '/api/vm/start' && req.method === 'POST') {
    const user = currentUser(req);
    if (!user) return json(res, 401, { error: '未登录' });
    if (rateLimited(ip, 10, 60 * 1000)) return json(res, 429, { error: '启动请求过于频繁' });
    const result = await VM.start(user.id);
    if (!result.ok) return json(res, 409, { error: result.error, state: VM.status() });
    return json(res, 200, { state: VM.status(), wsPath: '/vm/ws' });
  }

  if (pathname === '/api/vm/stop' && req.method === 'POST') {
    const user = currentUser(req);
    if (!user) return json(res, 401, { error: '未登录' });
    const s = VM.status();
    if (s.owner && s.owner !== user.id) return json(res, 403, { error: '虚拟机由其他用户占用' });
    const result = VM.stop();
    return json(res, 200, { state: result.state });
  }

  return json(res, 404, { error: '接口不存在' });
}

// WebSocket 升级：noVNC → 本地 QEMU VNC（同源 wss，网关负责 TLS 终结）
function handleVmUpgrade(req, socket, head) {
  WSBridge.handleUpgrade(
    req, socket, head,
    (r) => Boolean(currentUser(r)),
    () => VM.vncPort()
  );
}

const server = http.createServer(async (req, res) => {  const started = Date.now();
  let pathname = '/';
  try {
    pathname = decodeURIComponent(new URL(req.url, 'http://localhost').pathname);
  } catch (_) {
    res.writeHead(400);
    return res.end('bad request');
  }

  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('Referrer-Policy', 'no-referrer');
  res.setHeader('X-Frame-Options', 'SAMEORIGIN');

  if (req.method === 'OPTIONS') {
    res.writeHead(204, { Allow: 'GET, HEAD, POST, PUT, DELETE, OPTIONS' });
    return res.end();
  }

  try {
    if (pathname.startsWith('/api/')) {
      if (!['GET', 'POST', 'PUT', 'DELETE', 'HEAD'].includes(req.method)) {
        return json(res, 405, { error: '方法不允许' });
      }
      return await handleAPI(req, res, pathname);
    }

    if (pathname === '/download/iso') {
      res.writeHead(302, { Location: ISO_URL, 'Cache-Control': 'no-store' });
      return res.end();
    }

    if (req.method !== 'GET' && req.method !== 'HEAD') {
      res.writeHead(405, { Allow: 'GET, HEAD' });
      return res.end('method not allowed');
    }

    // Web 桌面
    if (pathname === '/os' || pathname.startsWith('/os/')) {
      const rel = pathname === '/os' || pathname === '/os/' ? '/index.html' : pathname.slice(3);
      const file = resolveInside(OS_DIR, rel);
      if (file && serveFile(req, res, file, { immutable: /\.(png|jpg|jpeg|svg|woff2?)$/i.test(file) })) return;
      const fallback = path.join(OS_DIR, 'index.html');
      if (serveFile(req, res, fallback)) return;
      res.writeHead(404);
      return res.end('not found');
    }

    // 站点页面
    const rel = pathname === '/' ? '/index.html' : pathname.replace(/\/$/, '/index.html');
    const candidates = [rel];
    if (!path.extname(rel)) candidates.push(rel + '.html');
    for (const candidate of candidates) {
      const file = resolveInside(PUBLIC_DIR, candidate);
      if (file && serveFile(req, res, file)) return;
    }

    const notFound = path.join(PUBLIC_DIR, '404.html');
    if (fs.existsSync(notFound)) {
      res.statusCode = 404;
      if (serveFile(req, res, notFound)) return;
    }
    res.writeHead(404, { 'Content-Type': 'text/html; charset=utf-8' });
    res.end('<h1>404</h1>');
  } catch (err) {
    console.error('[req]', pathname, err);
    if (!res.headersSent) {
      res.writeHead(500, { 'Content-Type': 'application/json; charset=utf-8' });
      res.end(JSON.stringify({ error: '服务器内部错误' }));
    }
  } finally {
    if (process.env.QIU_LOG !== '0') {
      console.log(`${req.method} ${pathname} ${res.statusCode} ${Date.now() - started}ms`);
    }
  }
});

loadDB();
server.on('upgrade', handleVmUpgrade);

server.listen(PORT, '0.0.0.0', () => {
  console.log(`QIU 云已启动 · http://0.0.0.0:${PORT} · 账户 ${db.users.length}`);
});

process.on('SIGTERM', () => {
  try {
    fs.writeFileSync(DB_FILE, JSON.stringify(db, null, 2));
  } catch (_) {}
  process.exit(0);
});
