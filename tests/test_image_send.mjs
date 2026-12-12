import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const WEB = path.join(ROOT, 'web');
const TMP = path.join(ROOT, 'tests', '.tmp');
const PROFILE = path.join(TMP, 'chrome-image-send');
const CHROME = process.env.WCB_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const PORT = 6381, CDP = 9391;
const UID = '123456', CONV = 'wabc';
const types = { '.html':'text/html; charset=utf-8', '.js':'text/javascript; charset=utf-8', '.css':'text/css; charset=utf-8', '.json':'application/json; charset=utf-8', '.png':'image/png', '.svg':'image/svg+xml', '.ico':'image/x-icon' };
const sendJson = (res, code, data) => { res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' }); res.end(JSON.stringify(data)); };
const body = (req) => new Promise(r => { let s=''; req.on('data', c => s += c); req.on('end', () => { try { r(JSON.parse(s||'{}')); } catch { r({}); } }); });
let lastPost = null;
const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://127.0.0.1');
  const p = url.pathname;
  const conv = url.searchParams.get('conv') || CONV;
  if (p === '/api/me') return sendJson(res, 200, { uid: UID, name: '测试用户', account: 'alice', persona_id: 'p', persona_name: '测试人格', umo: 'webchat_bind:FriendMessage:webchat_bind!' + UID + '!' + conv, source: 'web' });
  if (p === '/api/config') return sendJson(res, 200, { max_upload_mb: 16, platform: 'webchat_bind', version: '0.1.3' });
  if (p === '/api/conversations') return sendJson(res, 200, { items: [{ conv: CONV, last_seq: 0, ts: Date.now(), role: 'bot', preview: '', title: '', source: 'web' }] });
  if (p === '/api/messages' && req.method === 'GET') return sendJson(res, 200, { items: [], has_more: false });
  if (p === '/api/messages' && req.method === 'POST') { lastPost = await body(req); return sendJson(res, 200, { seq: 1, ts: Date.now() }); }
  if (p === '/api/commands') return sendJson(res, 200, { items: [] });
  if (p === '/api/config/profile') return sendJson(res, 200, { supported: true, items: [{ id: 'default', name: '默认配置' }], selected: { id: 'default', name: '默认配置' } });
  if (p === '/api/events') { res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', Connection: 'keep-alive' }); res.write('event: ready\ndata: {"last_seq":0}\n\n'); const t = setInterval(() => res.write(': ping\n\n'), 15000); req.on('close', () => clearInterval(t)); return; }
  let file = path.join(WEB, decodeURIComponent(p));
  if (!fs.existsSync(file) || fs.statSync(file).isDirectory()) file = path.join(WEB, 'index.html');
  res.writeHead(200, { 'Content-Type': types[path.extname(file).toLowerCase()] || 'application/octet-stream', 'Cache-Control': 'no-store' });
  res.end(fs.readFileSync(file));
});
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
async function waitHttp(u, t = 15000) { const s = Date.now(); while (Date.now() - s < t) { try { const r = await fetch(u); if (r.ok) return await r.json(); } catch {} await sleep(150); } throw new Error('timeout ' + u); }
class Cdp { constructor(ws){this.ws=ws;this.id=0;this.p=new Map();ws.onmessage=e=>{const m=JSON.parse(e.data);if(m.id&&this.p.has(m.id)){const{resolve,reject}=this.p.get(m.id);this.p.delete(m.id);m.error?reject(new Error(JSON.stringify(m.error))):resolve(m.result);}};} send(method,params={}){return new Promise((resolve,reject)=>{const id=++this.id;this.p.set(id,{resolve,reject});this.ws.send(JSON.stringify({id,method,params}));});} }
const results = [];
const check = (n, ok, extra='') => { results.push(ok); console.log(ok?'ok  ':'FAIL', n, ok?'':extra); };

async function main() {
  fs.mkdirSync(TMP, { recursive: true });
  fs.rmSync(PROFILE, { recursive: true, force: true });
  await new Promise(r => server.listen(PORT, '127.0.0.1', r));
  const chrome = spawn(CHROME, ['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--window-size=1280,800','--remote-debugging-port='+CDP,'--user-data-dir='+PROFILE,'about:blank'], { stdio: 'ignore' });
  try {
    await waitHttp('http://127.0.0.1:'+CDP+'/json/version');
    const target = await (await fetch('http://127.0.0.1:'+CDP+'/json/new?'+encodeURIComponent('http://127.0.0.1:'+PORT+'/'), { method:'PUT' })).json();
    const ws = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});
    const cdp = new Cdp(ws);
    await cdp.send('Page.enable'); await cdp.send('Runtime.enable');
    const evalJs = async (e) => { const o = await cdp.send('Runtime.evaluate', { expression: e, returnByValue: true, awaitPromise: true }); if (o.exceptionDetails) throw new Error(JSON.stringify(o.exceptionDetails)); return o.result && o.result.value; };
    const waitFor = async (expr, t=12000) => { const s=Date.now(); while(Date.now()-s<t){ if (await evalJs('!!('+expr+')')) return true; await sleep(120);} return false; };
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
    check('app booted', await waitFor("document.querySelector('textarea[aria-label=消息输入框]')", 15000));

    const pasted = await evalJs(`(async () => {
      const c = document.createElement('canvas'); c.width = 4; c.height = 4;
      const ctx = c.getContext('2d'); ctx.fillStyle = '#111'; ctx.fillRect(0, 0, 4, 4);
      const blob = await new Promise(r => c.toBlob(r, 'image/png'));
      const dt = new DataTransfer(); dt.items.add(new File([blob], 'paste.png', { type: 'image/png' }));
      const ev = new Event('paste', { bubbles: true, cancelable: true });
      Object.defineProperty(ev, 'clipboardData', { value: dt });
      document.querySelector('textarea[aria-label="消息输入框"]').dispatchEvent(ev);
      return true;
    })()`);
    check('paste dispatched', pasted === true);
    check('thumbnail rendered', await waitFor("document.querySelector('[data-testid=composer] img')", 5000));
    const img = await evalJs("(() => { const i = document.querySelector('[data-testid=composer] img'); return i ? { src: i.getAttribute('src'), w: i.naturalWidth, h: i.naturalHeight } : null; })()");
    check('thumbnail has data url', !!img && String(img.src || '').startsWith('data:image/png;base64,'), JSON.stringify(img));
    check('thumbnail has pixels', !!img && img.w > 0 && img.h > 0, JSON.stringify(img));

    const inside = await evalJs("(() => { const c = document.querySelector('[data-testid=composer-card]').getBoundingClientRect(); const i = document.querySelector('[data-testid=composer] img').getBoundingClientRect(); return { c: { t: c.top, b: c.bottom, l: c.left, r: c.right }, i: { t: i.top, b: i.bottom, l: i.left, r: i.right }, ok: i.top >= c.top - 0.5 && i.bottom <= c.bottom + 0.5 && i.left >= c.left - 0.5 && i.right <= c.right + 0.5 }; })()");
    check('thumbnail inside composer card', !!inside && inside.ok === true, JSON.stringify(inside));

    await evalJs("document.querySelector('button[aria-label=发送]').click()");
    for (let i = 0; i < 40 && !lastPost; i++) await sleep(150);
    check('send posted', !!lastPost, JSON.stringify(lastPost));
    const imgs = (lastPost && Array.isArray(lastPost.images)) ? lastPost.images : [];
    check('post carries one image', imgs.length === 1, JSON.stringify(lastPost));
    check('post image is data url', imgs.length === 1 && String(imgs[0]).startsWith('data:image/png;base64,'), JSON.stringify(imgs));
    await sleep(300);
    check('attachment cleared after send', (await evalJs("!document.querySelector('[data-testid=composer] img')")) === true);

    // 模拟局域网 HTTP：crypto.randomUUID 在非安全上下文不存在
    const overridden = await evalJs("(() => { try { Object.defineProperty(globalThis.crypto, 'randomUUID', { configurable: true, value: undefined }); return globalThis.crypto.randomUUID === undefined; } catch { return false; } })()");
    check('insecure context simulated', overridden === true);
    lastPost = null;
    await evalJs(`(async () => {
      const c = document.createElement('canvas'); c.width = 4; c.height = 4;
      const ctx = c.getContext('2d'); ctx.fillStyle = '#333'; ctx.fillRect(0, 0, 4, 4);
      const blob = await new Promise(r => c.toBlob(r, 'image/png'));
      const dt = new DataTransfer(); dt.items.add(new File([blob], 'insecure.png', { type: 'image/png' }));
      const ev = new Event('paste', { bubbles: true, cancelable: true });
      Object.defineProperty(ev, 'clipboardData', { value: dt });
      document.querySelector('textarea[aria-label="消息输入框"]').dispatchEvent(ev);
      return true;
    })()`);
    check('paste works without randomUUID', await waitFor("document.querySelector('[data-testid=composer] img')", 5000));
    const img2 = await evalJs("(() => { const i = document.querySelector('[data-testid=composer] img'); return i ? { w: i.naturalWidth, h: i.naturalHeight } : null; })()");
    check('fallback thumbnail has pixels', !!img2 && img2.w > 0 && img2.h > 0, JSON.stringify(img2));
    await evalJs("document.querySelector('button[aria-label=发送]').click()");
    for (let i = 0; i < 40 && !lastPost; i++) await sleep(150);
    check('send works without randomUUID', !!lastPost, JSON.stringify(lastPost));
    const imgs2 = (lastPost && Array.isArray(lastPost.images)) ? lastPost.images : [];
    check('fallback post carries image', imgs2.length === 1 && String(imgs2[0]).startsWith('data:image/png;base64,'), JSON.stringify(imgs2));

    const failed = results.filter(x => !x).length;
    console.log('RESULT ' + (failed ? 'FAILED '+failed : 'ALL PASS') + ' (' + results.length + ' checks)');
    process.exitCode = failed ? 1 : 0;
  } finally {
    try { chrome.kill(); } catch {}
    await sleep(400);
    try { fs.rmSync(PROFILE, { recursive: true, force: true }); } catch {}
    try { fs.rmdirSync(TMP); } catch {}
    server.close();
  }
}
main().catch(e => { console.error('ERROR', e); process.exitCode = 1; try { server.close(); } catch {} });