import asyncio, base64, importlib, logging, shutil, sys, types
from pathlib import Path

def mkm(name):
    m = types.ModuleType(name); sys.modules[name] = m; return m

astrbot = mkm('astrbot')
api = mkm('astrbot.api'); api.logger = logging.getLogger('stub'); astrbot.api = api

evmod = mkm('astrbot.api.event')
class AstrMessageEvent:
    def __init__(self, message_str='', message_obj=None, platform_meta=None, session_id='', **kw):
        self.message_str = message_str
        self.message_obj = message_obj
        self.platform_meta = platform_meta
        self.session_id = session_id
        self.unified_msg_origin = ''
        self._extras = {}
        self.is_wake = False
        self.is_at_or_wake_command = False
    def set_extra(self, k, v): self._extras[k] = v
    def get_extra(self, k, default=None): return self._extras.get(k, default)
class MessageChain:
    def __init__(self, chain=None): self.chain = chain or []
class MessageEventResult:
    def __init__(self): self.chain = []
    def message(self, text): self.chain.append(Plain(text)); return self
class _Filter:
    class EventMessageType:
        PRIVATE_MESSAGE = 'PRIVATE_MESSAGE'
    def event_message_type(self, *a, **k): return lambda fn: fn
    def on_llm_request(self, *a, **k): return lambda fn: fn
    def on_decorating_result(self, *a, **k): return lambda fn: fn
    def after_message_sent(self, *a, **k): return lambda fn: fn
    def on_llm_response(self, *a, **k): return lambda fn: fn
    def command(self, *a, **k): return lambda fn: fn
evmod.AstrMessageEvent = AstrMessageEvent; evmod.MessageChain = MessageChain
evmod.MessageEventResult = MessageEventResult; evmod.filter = _Filter(); api.event = evmod

mc = mkm('astrbot.api.message_components')
class Plain:
    def __init__(self, text=''): self.text = text
class Image:
    def __init__(self, file=''): self.file = file
    @staticmethod
    def fromFileSystem(path): return Image(path)
class Record:
    def __init__(self, file='', url=''): self.file = file; self.url = url
mc.Plain = Plain; mc.Image = Image; mc.Record = Record

plat = mkm('astrbot.api.platform')
class AstrBotMessage:
    def __init__(self):
        self.self_id = ''; self.sender = None; self.type = None
        self.session_id = ''; self.message_id = ''; self.message_str = ''
        self.timestamp = 0; self.group = None; self.raw_message = None; self.message = []
class MessageMember:
    def __init__(self, user_id='', nickname=''): self.user_id = user_id; self.nickname = nickname
class MessageType:
    FRIEND_MESSAGE = 'FriendMessage'
class PlatformMetadata:
    def __init__(self, **kw): self.__dict__.update(kw)
plat.AstrBotMessage = AstrBotMessage; plat.MessageMember = MessageMember
plat.MessageType = MessageType; plat.PlatformMetadata = PlatformMetadata

star = mkm('astrbot.api.star')
class Context:
    def __init__(self): pass
class Star:
    def __init__(self, context=None): self.context = context
star.Context = Context; star.Star = Star
util = mkm('astrbot.api.util')
util.get_astrbot_data_path = lambda: r'C:\tmp\data'

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.store import Store
from core.http_api import WebApi

UID, CONV = "123456", "demo"
BOT_TEXT = "本周完成了三项主要工作：一是补齐图片类型识别；二是站内弹层查看；三是补回归测试。"
EXCERPT = "一是补齐图片类型识别"
QUESTION = "这段具体改了哪些文件？"

class FakeAuth:
    def read_cookie(self, v): return None
    def origin_ok(self, origin, host): return True

class FakeBroadcaster:
    def publish(self, items): pass

class FakePlugin:
    def __init__(self, store):
        self.store = store
        self.logger = logging.getLogger("stub")
        self.config = {}
        self.auth = FakeAuth()
        self.broadcaster = FakeBroadcaster()
        self.web_dir = Path(r"E:/Code/astrbot/astrbot-plugin-webchat-bind/web")
        self.captured = []
        self.qq = False
    def cfg(self, key, default=None): return 16 if key == "max_upload_mb" else default
    def is_qq_conv(self, uid, conv): return self.qq
    def inject_parts(self, uid, conv, parts, seq): self.captured.append(parts)

class FakeRequest:
    can_read_body = True
    def __init__(self, body): self._body = body
    async def json(self): return self._body

async def main():
    tmp = Path(__file__).resolve().parents[1] / "tests" / ".tmp" / "quote"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    store = Store(tmp / "q.db", tmp / "media")
    await store.init()
    ok = []
    def check(n, c, extra=""):
        ok.append(bool(c))
        print(("ok   " if c else "FAIL ") + n + ("" if c else "  " + str(extra)))

    bot = await store.append(UID, CONV, "bot", [{"type": "text", "text": BOT_TEXT}], None)
    plugin = FakePlugin(store)
    api = WebApi(plugin)
    api._require_user = lambda request: {"uid": UID}
    api._check_origin = lambda request: True

    body = {"conv": CONV, "text": QUESTION, "quote": {"seq": bot["seq"], "selectedText": EXCERPT}}
    resp = await api.h_post_message(FakeRequest(body))
    check("post ok", resp.status == 200, resp.status)
    parts = plugin.captured[-1] if plugin.captured else []
    text = next((p.get("text", "") for p in parts if p.get("type") == "text"), "")
    check("pipeline gets excerpt", EXCERPT in text, text)
    check("pipeline gets question", QUESTION in text, text)
    check("pipeline marks quote", "引用" in text, text)
    print("PIPELINE " + repr(text))

    rows = await store.history(CONV, None, 5)
    last_user = next((r for r in rows if r["role"] == "user"), None)
    shown = "".join(p.get("text", "") for p in (last_user or {}).get("parts", []))
    check("bubble keeps only user text", shown == QUESTION, shown)
    check("bubble hides excerpt", EXCERPT not in shown, shown)

    plugin.captured.clear()
    await api.h_post_message(FakeRequest({"conv": CONV, "text": "那第二点呢", "quote": {"seq": bot["seq"]}}))
    text2 = next((p.get("text", "") for p in plugin.captured[-1] if p.get("type") == "text"), "")
    check("fallback quotes message", "引用" in text2 and "三项主要工作" in text2, text2)

    failed = [i for i, v in enumerate(ok) if not v]
    print("RESULT " + ("ALL PASS" if not failed else f"FAILED {len(failed)}") + f" ({len(ok)} checks)")
    await store.close()
    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if failed else 0

sys.exit(asyncio.run(main()))
