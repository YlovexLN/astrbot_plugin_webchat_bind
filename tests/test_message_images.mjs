import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const WEB = path.join(ROOT, 'web');
const TMP = path.join(ROOT, 'tests', '.tmp');
const SHOTS = path.join(TMP, 'shots');
const PROFILE = path.join(TMP, 'chrome-message-images');
const CHROME = process.env.WCB_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const PORT = 6391, CDP = 9411;
const UID = '123456', CONV = 'wabc';
const types = { '.html':'text/html; charset=utf-8', '.js':'text/javascript; charset=utf-8', '.css':'text/css; charset=utf-8', '.json':'application/json; charset=utf-8', '.png':'image/png', '.svg':'image/svg+xml', '.ico':'image/x-icon' };
const sendJson = (res, code, data) => { res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' }); res.end(JSON.stringify(data)); };
const svg = (w, h, fill) => '<svg xmlns="http://www.w3.org/2000/svg" width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + ' ' + h + '"><rect width="' + w + '" height="' + h + '" fill="' + fill + '"/><circle cx="' + (w / 2) + '" cy="' + (h / 2) + '" r="' + (Math.min(w, h) / 4) + '" fill="#fff" opacity="0.85"/></svg>';
const msgs = [{ seq: 1, uid: UID, conv: CONV, role: 'bot', parts: [{ type: 'image', media_id: 'sticker.svg' }, { type: 'image', media_id: 'photo.svg' }], ts: Date.now() }];
const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://127.0.0.1');
  const p = url.pathname;
  const conv = url.searchParams.get('conv') || CONV;
  if (p === '/api/me') return sendJson(res, 200, { uid: UID, name: '测试用户', account: 'alice', persona_id: 'p', persona_name: '测试人格', umo: 'webchat_bind:FriendMessage:webchat_bind!' + UID + '!' + conv, source: 'web' });
  if (p === '/api/config') return sendJson(res, 200, { max_upload_mb: 16, platform: 'webchat_bind', version: '0.1.2' });
  if (p === '/api/conversations') return sendJson(res, 200, { items: [{ conv: CONV, last_seq: 1, ts: Date.now(), role: 'bot', preview: '[图片]', title: '图片测试', source: 'web' }] });
  if (p === '/api/messages') return sendJson(res, 200, { items: msgs, has_more: false });
  if (p === '/api/commands') return sendJson(res, 200, { items: [] });
  if (p === '/api/config/profile') return sendJson(res, 200, { supported: true, items: [{ id: 'default', name: '默认配置' }], selected: { id: 'default', name: '默认配置' } });
  if (p === '/api/events') { res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', Connection: 'keep-alive' }); res.write('event: ready\ndata: {"last_seq":1}\n\n'); const t = setInterval(() => res.write(': ping\n\n'), 15000); req.on('close', () => clearInterval(t)); return; }
  if (p === '/media/sticker.svg') { res.writeHead(200, { 'Content-Type': 'image/svg+xml', 'Cache-Control': 'no-store' }); return res.end(svg(1024, 1024, '#f59e0b')); }
  if (p === '/media/photo.svg') { res.writeHead(200, { 'Content-Type': 'image/svg+xml', 'Cache-Control': 'no-store' }); return res.end(svg(1200, 800, '#0ea5e9')); }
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
  fs.mkdirSync(SHOTS, { recursive: true });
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
    const measure = async () => evalJs(`(() => { const imgs = [...document.querySelectorAll('[data-testid=message-image]')]; return { imgs: imgs.map(i => ({ s: i.getAttribute('data-sticker'), w: Math.round(i.getBoundingClientRect().width), h: Math.round(i.getBoundingClientRect().height) })), scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth }; })()`);
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
    check('page booted', await waitFor("document.querySelectorAll('[data-testid=message-image]').length === 2", 15000));
    check('sticker classified', await waitFor("document.querySelector('[data-testid=message-image]')?.getAttribute('data-sticker') === '1'", 8000));
    const desktop = await measure();
    console.log('DESKTOP ' + JSON.stringify(desktop));
    check('desktop two images', desktop && desktop.imgs.length === 2, JSON.stringify(desktop));
    check('desktop sticker capped', desktop && desktop.imgs[0].s === '1' && desktop.imgs[0].w <= 160 && desktop.imgs[0].h <= 128, JSON.stringify(desktop));
    check('desktop photo capped', desktop && desktop.imgs[1].s === '0' && desktop.imgs[1].h <= 160 && desktop.imgs[1].w <= 240, JSON.stringify(desktop));
    check('desktop no horizontal overflow', desktop && desktop.scrollWidth <= desktop.innerWidth + 1, JSON.stringify(desktop));
    const shot1 = await cdp.send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
    fs.writeFileSync(path.join(SHOTS, 'message-images-desktop.png'), Buffer.from(shot1.data, 'base64'));
    console.log('SHOT ' + path.join(SHOTS, 'message-images-desktop.png'));

    // 原图弹层：点击缩略图打开
    await evalJs("document.querySelector('[data-testid=message-image]').closest('button').click()");
    check('viewer opens', await waitFor("document.querySelector('[data-testid=image-viewer]')?.open === true", 5000));
    const viewerSrc = await evalJs("document.querySelector('[data-testid=image-viewer] img')?.getAttribute('src') || ''");
    check('viewer shows same image', viewerSrc === '/media/sticker.svg', viewerSrc);
    const shotV = await cdp.send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
    fs.writeFileSync(path.join(SHOTS, 'image-viewer-desktop.png'), Buffer.from(shotV.data, 'base64'));
    console.log('SHOT ' + path.join(SHOTS, 'image-viewer-desktop.png'));

    // 关闭按钮
    await evalJs("document.querySelector('[data-testid=image-viewer] button[aria-label=关闭]').click()");
    check('viewer closes by button', await waitFor("document.querySelector('[data-testid=image-viewer]')?.open === false", 5000));

    // Esc
    await evalJs("document.querySelector('[data-testid=message-image]').closest('button').click()");
    await waitFor("document.querySelector('[data-testid=image-viewer]')?.open === true", 5000);
    await cdp.send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27, nativeVirtualKeyCode: 27 });
    await cdp.send('Input.dispatchKeyEvent', { type: 'keyUp', key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27, nativeVirtualKeyCode: 27 });
    check('viewer closes by Escape', await waitFor("document.querySelector('[data-testid=image-viewer]')?.open === false", 5000));

    // 点图片外空白处（真实鼠标事件）
    await evalJs("document.querySelector('[data-testid=message-image]').closest('button').click()");
    await waitFor("document.querySelector('[data-testid=image-viewer]')?.open === true", 5000);
    await cdp.send('Input.dispatchMouseEvent', { type: 'mousePressed', x: 20, y: 20, button: 'left', clickCount: 1 });
    await cdp.send('Input.dispatchMouseEvent', { type: 'mouseReleased', x: 20, y: 20, button: 'left', clickCount: 1 });
    check('viewer closes by outside click', await waitFor("document.querySelector('[data-testid=image-viewer]')?.open === false", 5000));

    await cdp.send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
    await sleep(500);
    const mobile = await measure();
    console.log('MOBILE ' + JSON.stringify(mobile));
    check('mobile two images', mobile && mobile.imgs.length === 2, JSON.stringify(mobile));
    check('mobile sticker capped', mobile && mobile.imgs[0].s === '1' && mobile.imgs[0].w <= 160 && mobile.imgs[0].h <= 128, JSON.stringify(mobile));
    check('mobile photo capped', mobile && mobile.imgs[1].s === '0' && mobile.imgs[1].h <= 160 && mobile.imgs[1].w <= 240, JSON.stringify(mobile));
    check('mobile no horizontal overflow', mobile && mobile.scrollWidth <= mobile.innerWidth + 1, JSON.stringify(mobile));
    const shot2 = await cdp.send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
    fs.writeFileSync(path.join(SHOTS, 'message-images-mobile.png'), Buffer.from(shot2.data, 'base64'));
    console.log('SHOT ' + path.join(SHOTS, 'message-images-mobile.png'));

    // 手机原图弹层
    await evalJs("document.querySelector('[data-testid=message-image]').closest('button').click()");
    check('mobile viewer opens', await waitFor("document.querySelector('[data-testid=image-viewer]')?.open === true", 5000));
    const mv = await evalJs("(() => { const d = document.querySelector('[data-testid=image-viewer]'); const b = d.querySelector('button[aria-label=关闭]'); const i = d.querySelector('img'); const dr = d.getBoundingClientRect(); const br = b.getBoundingClientRect(); const ir = i.getBoundingClientRect(); return { dw: Math.round(dr.width), dh: Math.round(dr.height), dl: Math.round(dr.left), dt: Math.round(dr.top), dright: Math.round(dr.right), dbottom: Math.round(dr.bottom), bx: Math.round(br.left), by: Math.round(br.top), bw: Math.round(br.width), bh: Math.round(br.height), iw: Math.round(ir.width), ih: Math.round(ir.height), vw: innerWidth, vh: innerHeight }; })()");
    check('mobile viewer fits viewport', !!mv && mv.dw <= mv.vw + 1 && mv.dh <= mv.vh + 1 && mv.iw <= mv.vw + 1 && mv.ih <= mv.vh + 1, JSON.stringify(mv));
    check('mobile close button visible', !!mv && mv.bx >= 0 && mv.by >= 0 && mv.bx + mv.bw <= mv.vw + 1 && mv.by + mv.bh <= mv.vh + 1, JSON.stringify(mv));
    check('mobile close button at screen top-right', !!mv && mv.bx + mv.bw >= mv.vw - 32 && mv.bx + mv.bw <= mv.vw && mv.by >= 0 && mv.by <= 32, JSON.stringify(mv));
    const shotVM = await cdp.send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
    fs.writeFileSync(path.join(SHOTS, 'image-viewer-mobile.png'), Buffer.from(shotVM.data, 'base64'));
    console.log('SHOT ' + path.join(SHOTS, 'image-viewer-mobile.png'));
    await evalJs("document.querySelector('[data-testid=image-viewer] button[aria-label=关闭]').click()");
    check('mobile viewer closes', await waitFor("document.querySelector('[data-testid=image-viewer]')?.open === false", 5000));

    const failed = results.filter(x => !x).length;
    console.log('RESULT ' + (failed ? 'FAILED '+failed : 'ALL PASS') + ' (' + results.length + ' checks)');
    process.exitCode = failed ? 1 : 0;
  } finally {
    try { chrome.kill(); } catch {}
    await sleep(400);
    try { fs.rmSync(PROFILE, { recursive: true, force: true }); } catch {}
    server.close();
  }
}
main().catch(e => { console.error('ERROR', e); process.exitCode = 1; try { server.close(); } catch {} });