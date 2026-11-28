'use strict';

// QIUOS 下载站：静态文件服务，支持 Range（断点续传）与 HEAD。
const http = require('http');
const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname);
const PORT = Number(process.env.PORT) || 3000;

const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.ico': 'image/x-icon',
  '.iso': 'application/x-iso9660-image',
  '.sha256': 'text/plain; charset=utf-8',
  '.txt': 'text/plain; charset=utf-8',
};

function sendText(res, code, text) {
  res.writeHead(code, { 'Content-Type': 'text/plain; charset=utf-8' });
  res.end(text);
}

function resolveFile(urlPath) {
  let p = decodeURIComponent(urlPath.split('?')[0]);
  if (p === '/' || p === '') p = '/index.html';
  const target = path.resolve(ROOT, '.' + p);
  if (target !== ROOT && !target.startsWith(ROOT + path.sep)) return null;
  return target;
}

const server = http.createServer((req, res) => {
  if (req.method !== 'GET' && req.method !== 'HEAD') {
    res.writeHead(405, { Allow: 'GET, HEAD' });
    return res.end();
  }

  const file = resolveFile(req.url || '/');
  if (!file) return sendText(res, 403, 'Forbidden');

  fs.stat(file, (err, st) => {
    if (err || !st.isFile()) return sendText(res, 404, 'Not found');

    const ext = path.extname(file).toLowerCase();
    const total = st.size;
    const headers = {
      'Content-Type': TYPES[ext] || 'application/octet-stream',
      'Accept-Ranges': 'bytes',
      'Cache-Control': ext === '.iso' ? 'public, max-age=86400' : 'public, max-age=300',
      'X-Content-Type-Options': 'nosniff',
    };
    if (ext === '.iso') {
      headers['Content-Disposition'] = 'attachment; filename="' + path.basename(file) + '"';
    }

    const range = req.headers.range;
    const m = range ? /^bytes=(\d*)-(\d*)$/.exec(String(range).trim()) : null;

    if (m && (m[1] !== '' || m[2] !== '')) {
      let start = m[1] === '' ? total - Number(m[2]) : Number(m[1]);
      let end = m[1] === '' ? total - 1 : (m[2] === '' ? total - 1 : Number(m[2]));
      if (!Number.isFinite(start) || !Number.isFinite(end) || start < 0 || end >= total || start > end) {
        res.writeHead(416, { 'Content-Range': 'bytes */' + total });
        return res.end();
      }
      res.writeHead(206, Object.assign({}, headers, {
        'Content-Range': 'bytes ' + start + '-' + end + '/' + total,
        'Content-Length': end - start + 1,
      }));
      if (req.method === 'HEAD') return res.end();
      return fs.createReadStream(file, { start, end }).pipe(res);
    }

    res.writeHead(200, Object.assign({}, headers, { 'Content-Length': total }));
    if (req.method === 'HEAD') return res.end();
    fs.createReadStream(file).pipe(res);
  });
});

server.listen(PORT, '0.0.0.0', () => {
  process.stdout.write('QIUOS download site on 0.0.0.0:' + PORT + '\n');
});
