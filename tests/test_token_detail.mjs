import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const WEB = path.join(ROOT, 'web');
const PORT = 6371, CDP = 9381;
const CHROME = process.env.WCB_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const UID = '123456', CONV = 'wabc';
const types = { '.html':'text/html; charset=utf-8', '.js':'text/javascript; charset=utf-8', '.css':'text/css; charset=utf-8', '.json':'application/json; charset=utf-8', '.png':'image/png', '.svg':'image/svg+xml', '.ico':'image/x-icon' };
const sendJson = (res, code, data) => { res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' }); res.end(JSON.stringify(data)); };
const msgs = [{ seq: 1, uid: UID, conv: CONV, role: 'user', parts: [{ type: 'text', text: '你好' }], ts: Date.now() - 60000 },
  { seq: 2, uid: UID, conv: CONV, role: 'bot', parts: [{ type: 'text', text: '你好呀' }, { type: 'usage', model: 'stub', input: 37793, cached: 0, other: 37793, output: 41, total: 37834, duration: 5.54, first_token: 0.6 }], ts: Date.now() - 55000 }];
const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://127.0.0.1');
  const p = url.pathname;
  const conv = url.searchParams.get('conv') || CONV;
  if (p === '/api/me') return sendJson(res, 200, { uid: UID, name: '测试用户', account: 'alice', persona_id: 'p', persona_name: '测试人格', umo: 'webchat_bind:FriendMessage:webchat_bind!' + UID + '!' + conv, source: 'web' });
  if (p === '/api/config') return sendJson(res, 200, { max_upload_mb: 16, platform: 'webchat_bind', version: '0.1.3' });
  if (p === '/api/conversations') return sendJson(res, 200, { items: [{ conv: CONV, last_seq: 2, ts: Date.now(), role: 'bot', preview: '你好呀', title: '', source: 'web' }] });
  if (p === '/api/messages') return sendJson(res, 200, { items: msgs, has_more: false });
  if (p === '/api/commands') return sendJson(res, 200, { items: [] });
  if (p === '/api/config/profile') return sendJson(res, 200, { supported: true, items: [{ id: 'default', name: '默认配置' }], selected: { id: 'default', name: '默认配置' } });
  if (p === '/api/events') { res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', Connection: 'keep-alive' }); res.write('event: ready\ndata: {"last_seq":2}\n\n'); const t = setInterval(() => res.write(': ping\n\n'), 15000); req.on('close', () => clearInterval(t)); return; }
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
  await new Promise(r => server.listen(PORT, '127.0.0.1', r));
  const TMP = path.join(ROOT, 'tests', '.tmp');
  const profile = path.join(TMP, 'chrome-tokendetail');
  fs.mkdirSync(TMP, { recursive: true });
  fs.rmSync(profile, { recursive: true, force: true });
  const chrome = spawn(CHROME, ['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--window-size=1280,800','--remote-debugging-port='+CDP,'--user-data-dir='+profile,'about:blank'], { stdio: 'ignore' });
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
    check('app booted', await waitFor("document.querySelector('[data-testid=token-total]')", 15000));

    await waitFor("document.querySelector('[data-testid=token-total]')?.parentElement?.textContent?.includes('0.038M')", 5000);
    const meta = await evalJs("(() => { const el = document.querySelector('[data-testid=token-total]'); return el && el.parentElement ? el.parentElement.textContent : ''; })()");
    check('meta shows total only', meta.includes('0.038M'), meta);
    check('meta has no input label', !meta.includes('入'), meta);
    check('meta has no output label', !meta.includes('出'), meta);
    check('info toggle ready', await waitFor("document.querySelector('[data-testid=info-toggle]')", 5000));

    await evalJs("document.querySelector('[data-testid=info-toggle]').click()");
    check('popover opens', await waitFor("document.querySelector('[popover]')", 5000));
    const pop = await evalJs("document.querySelector('[popover]')?.textContent || ''");
    check('popover has total', pop.includes('37,834'), pop);
    check('popover has cached', pop.includes('输入（缓存）'), pop);
    check('popover has other', pop.includes('输入（其他）'), pop);
    check('popover has output', pop.includes('输出 Token'), pop);
    check('popover has duration', pop.includes('耗时'), pop);

    const failed = results.filter(x => !x).length;
    console.log('RESULT ' + (failed ? 'FAILED '+failed : 'ALL PASS') + ' (' + results.length + ' checks)');
    process.exitCode = failed ? 1 : 0;
  } finally {
    try { chrome.kill(); } catch {}
    await sleep(400);
    try { fs.rmSync(profile, { recursive: true, force: true }); } catch {}
    try { fs.rmdirSync(TMP); } catch {}
    server.close();
  }
}
main().catch(e => { console.error('ERROR', e); process.exitCode = 1; try { server.close(); } catch {} });