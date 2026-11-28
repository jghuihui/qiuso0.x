'use strict';

/**
 * 最小 WebSocket ↔ TCP 反向代理（无第三方依赖）
 * ---------------------------------------------------------------
 * noVNC 通过 /vm/ws 连接本站（同源 wss），本模块完成握手后把
 * WebSocket 二进制帧与本地 QEMU VNC 的字节流双向转发。
 * VNC 端口不对外暴露，外部只见 HTTPS 域名。
 */

const crypto = require('crypto');
const net = require('net');

const GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11';

function sendFrame(socket, opcode, payload) {
  if (!socket || socket.destroyed) return;
  const len = payload.length;
  let header;
  if (len < 126) {
    header = Buffer.alloc(2);
    header[0] = 0x80 | opcode;
    header[1] = len;
  } else if (len < 65536) {
    header = Buffer.alloc(4);
    header[0] = 0x80 | opcode;
    header[1] = 126;
    header.writeUInt16BE(len, 2);
  } else {
    header = Buffer.alloc(10);
    header[0] = 0x80 | opcode;
    header[1] = 127;
    header.writeBigUInt64BE(BigInt(len), 2);
  }
  try { socket.write(Buffer.concat([header, payload])); } catch (_) {}
}

function attachBridge(wsSocket, vncPort) {
  let upstream = null;
  let buffer = Buffer.alloc(0);
  let connected = false;
  let closed = false;

  function cleanup() {
    if (closed) return;
    closed = true;
    if (upstream) { try { upstream.destroy(); } catch (_) {} }
    if (wsSocket && !wsSocket.destroyed) { try { wsSocket.destroy(); } catch (_) {} }
  }

  upstream = net.connect({ host: '127.0.0.1', port: vncPort }, () => {
    connected = true;
    // 缓冲可能在连接建立前就到达的帧
    if (buffer.length) { processFrames(); }
  });

  upstream.on('data', (chunk) => {
    if (!closed) sendFrame(wsSocket, 0x2, chunk);
  });
  upstream.on('error', () => cleanup());
  upstream.on('close', () => {
    if (!closed) sendFrame(wsSocket, 0x8, Buffer.alloc(0));
    cleanup();
  });

  wsSocket.on('data', (chunk) => {
    if (closed) return;
    buffer = Buffer.concat([buffer, chunk]);
    processFrames();
  });
  wsSocket.on('error', () => cleanup());
  wsSocket.on('close', () => cleanup());

  function processFrames() {
    while (buffer.length >= 2) {
      const b0 = buffer[0];
      const b1 = buffer[1];
      const fin = (b0 & 0x80) !== 0;
      const opcode = b0 & 0x0f;
      const masked = (b1 & 0x80) !== 0;
      let len = b1 & 0x7f;
      let offset = 2;

      if (len === 126) {
        if (buffer.length < 4) return;
        len = buffer.readUInt16BE(2);
        offset = 4;
      } else if (len === 127) {
        if (buffer.length < 10) return;
        const big = buffer.readBigUInt64BE(2);
        if (big > BigInt(16 * 1024 * 1024)) { cleanup(); return; }
        len = Number(big);
        offset = 10;
      }

      let mask = null;
      if (masked) {
        if (buffer.length < offset + 4) return;
        mask = buffer.slice(offset, offset + 4);
        offset += 4;
      }
      if (buffer.length < offset + len) return;

      let payload = buffer.slice(offset, offset + len);
      if (masked) {
        const unmasked = Buffer.allocUnsafe(len);
        for (let i = 0; i < len; i += 1) unmasked[i] = payload[i] ^ mask[i % 4];
        payload = unmasked;
      }
      buffer = buffer.slice(offset + len);

      if (opcode === 0x8) {
        sendFrame(wsSocket, 0x8, Buffer.alloc(0));
        cleanup();
        return;
      }
      if (opcode === 0x9) {
        sendFrame(wsSocket, 0xA, payload);
        continue;
      }
      if (opcode === 0xA) continue;
      if (opcode === 0x2 && connected && !closed) {
        try { upstream.write(payload); } catch (_) {}
      }
      // noVNC 可能在初始握手时发送文本帧（RFC 协议约定），同样透传
      if (opcode === 0x1 && connected && !closed) {
        try { upstream.write(payload); } catch (_) {}
      }
      void fin;
    }
  }
}

function handleUpgrade(req, socket, head, authorize, getVncPort) {
  let pathname = '';
  try { pathname = new URL(req.url, 'http://localhost').pathname; } catch (_) {}
  if (pathname !== '/vm/ws') {
    socket.write('HTTP/1.1 404 Not Found\r\nConnection: close\r\n\r\n');
    socket.destroy();
    return;
  }

  if (!authorize(req)) {
    socket.write('HTTP/1.1 401 Unauthorized\r\nConnection: close\r\nContent-Length: 0\r\n\r\n');
    socket.destroy();
    return;
  }

  const vncPort = getVncPort();
  if (!vncPort) {
    socket.write('HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\nContent-Length: 0\r\n\r\n');
    socket.destroy();
    return;
  }

  const key = req.headers['sec-websocket-key'];
  if (!key) {
    socket.write('HTTP/1.1 400 Bad Request\r\nConnection: close\r\nContent-Length: 0\r\n\r\n');
    socket.destroy();
    return;
  }
  const accept = crypto.createHash('sha1').update(key + GUID).digest('base64');
  socket.write(
    'HTTP/1.1 101 Switching Protocols\r\n' +
    'Upgrade: websocket\r\n' +
    'Connection: Upgrade\r\n' +
    'Sec-WebSocket-Accept: ' + accept + '\r\n' +
    '\r\n'
  );

  attachBridge(socket, vncPort);
  if (head && head.length) socket.emit('data', head);
}

module.exports = { handleUpgrade };
