import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const WEB = path.join(ROOT, 'web');
const PORT = Number(process.env.WCB_MOCK_PORT || 6211);
const UID = '123456';
const CONV = 'demo';
const types = { '.html':'text/html; charset=utf-8', '.js':'text/javascript; charset=utf-8', '.css':'text/css; charset=utf-8', '.json':'application/json; charset=utf-8', '.png':'image/png', '.svg':'image/svg+xml', '.ico':'image/x-icon' };
const sendJson = (res, code, data) => { res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' }); res.end(JSON.stringify(data)); };
const body = (req) => new Promise(r => { let s=''; req.on('data', c => s += c); req.on('end', () => { try { r(JSON.parse(s||'{}')); } catch { r({}); } }); });
let lastPost = null;
const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://127.0.0.1');
  const p = url.pathname;
  const conv = url.searchParams.get('conv') || CONV;
  if (p === '/api/me') return sendJson(res, 200, { uid: UID, name: '测试用户', account: 'demo', persona_id: 'p', persona_name: '测试人格', umo: 'webchat_bind:FriendMessage:webchat_bind!' + UID + '!' + conv, source: 'web' });
  if (p === '/api/config') return sendJson(res, 200, { max_upload_mb: 16, platform: 'webchat_bind', version: '0.0.9' });
  if (p === '/api/conversations') return sendJson(res, 200, { items: [{ conv: CONV, last_seq: 0, ts: Date.now(), role: 'bot', preview: '', title: '图片测试', source: 'web' }] });
  if (p === '/api/messages' && req.method === 'GET') return sendJson(res, 200, { items: [], has_more: false });
  if (p === '/api/messages' && req.method === 'POST') {
    lastPost = await body(req);
    const imgs = Array.isArray(lastPost.images) ? lastPost.images.length : 0;
    const recs = Array.isArray(lastPost.records) ? lastPost.records.length : 0;
    console.log('[mock] POST images=' + imgs + ' records=' + recs + ' text=' + JSON.stringify(String(lastPost.text || '').slice(0, 40)));
    return sendJson(res, 200, { seq: 1, ts: Date.now() });
  }
  if (p === '/api/commands') return sendJson(res, 200, { items: [] });
  if (p === '/api/config/profile') return sendJson(res, 200, { supported: true, items: [{ id: 'default', name: '默认配置' }], selected: { id: 'default', name: '默认配置' } });
  if (p === '/api/events') { res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', Connection: 'keep-alive' }); res.write('event: ready\ndata: {"last_seq":0}\n\n'); const t = setInterval(() => res.write(': ping\n\n'), 15000); req.on('close', () => clearInterval(t)); return; }
  let file = path.join(WEB, decodeURIComponent(p));
  if (!fs.existsSync(file) || fs.statSync(file).isDirectory()) file = path.join(WEB, 'index.html');
  res.writeHead(200, { 'Content-Type': types[path.extname(file).toLowerCase()] || 'application/octet-stream', 'Cache-Control': 'no-store' });
  res.end(fs.readFileSync(file));
});
server.listen(PORT, '127.0.0.1', () => console.log('[mock] ready http://127.0.0.1:' + PORT + '/'));
