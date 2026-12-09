import asyncio, base64, importlib, logging, sys, types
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

root = Path(r'E:\Code\astrbot\astrbot-plugin-webchat-bind')
pkg = types.ModuleType('wcb'); pkg.__path__ = [str(root)]; sys.modules['wcb'] = pkg
http_api = importlib.import_module('wcb.core.http_api')
events = importlib.import_module('wcb.core.events')

PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='

class FakeStore:
    def __init__(self, media_dir):
        self.media_dir = media_dir
    async def save_media(self, data, mime=''):
        name = 'test.png'
        path = self.media_dir / name
        path.write_bytes(data)
        return {'media_id': name, 'mime': mime or 'image/png'}

class FakePlugin:
    def cfg(self, key, default=None): return 16 if key == 'max_upload_mb' else default

async def main():
    tmp = root / 'tests' / '.tmp' / 'media'
    tmp.mkdir(parents=True, exist_ok=True)
    for f in tmp.iterdir():
        if f.is_file(): f.unlink()
    ok = []
    def check(name, cond, extra=''):
        ok.append(cond)
        print(('ok   ' if cond else 'FAIL ') + name + ('' if cond else '  ' + str(extra)))

    api_obj = http_api.WebApi.__new__(http_api.WebApi)
    api_obj.store = FakeStore(tmp)
    api_obj.plugin = FakePlugin()
    api_obj.logger = logging.getLogger('p')
    parts, err = await api_obj._ingest_uploads({'images': ['data:image/png;base64,' + PNG]})
    check('ingest no error', err == '', err)
    check('one image part', len(parts) == 1 and parts[0].get('type') == 'image', parts)
    media_id = parts[0].get('media_id') if parts else ''
    path = tmp / str(media_id)
    check('media file written', path.exists() and path.stat().st_size > 0, str(path))
    check('media id has png ext', str(media_id).endswith('.png'), media_id)

    plugin = types.SimpleNamespace()
    ev = events.build_event(plugin, '123456', 'nick', 'wabc', [{'type': 'image', 'path': str(path)}], 'mid-img')
    comps = list(getattr(ev.message_obj, 'message', []))
    check('event has image component', any(isinstance(c, Image) for c in comps), [type(c).__name__ for c in comps])
    image = next((c for c in comps if isinstance(c, Image)), None)
    check('image points to media path', image is not None and str(getattr(image, 'file', '')) == str(path), getattr(image, 'file', None))
    check('image-only text fallback', ev.message_str == '[图片]', ev.message_str)
    check('web marker kept', ev.get_extra('_wcb_web') is True)

    failed = [i for i, v in enumerate(ok) if not v]
    print('RESULT ' + ('ALL PASS' if not failed else f'FAILED {len(failed)}') + f' ({len(ok)} checks)')
    for f in tmp.iterdir():
        if f.is_file(): f.unlink()
    try: tmp.rmdir()
    except OSError: pass
    try: tmp.parent.rmdir()
    except OSError: pass
    return 1 if failed else 0

sys.exit(asyncio.run(main()))
