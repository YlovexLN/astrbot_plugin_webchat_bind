import asyncio, base64, shutil, struct, sys, tempfile, zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.store import Store, sniff_media_mime

def png_1x1() -> bytes:
    sig = b'\x89PNG\r\n\x1a\n'
    ihdr = struct.pack('>IIBBBBB', 1, 1, 8, 6, 0, 0, 0)
    chunk = lambda t, d: t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    idat = zlib.compress(b'\x00\xff\x00\x00\xff')
    return sig + chunk(b'IHDR', ihdr) + chunk(b'IDAT', idat) + chunk(b'IEND', b'')

PNG = png_1x1()
GIF = base64.b64decode('R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==')

async def main():
    base = ROOT / 'tests' / '.tmp'
    base.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='media-', dir=str(base)))
    media = tmp / 'media'
    media.mkdir()
    ok = []
    def check(n, c, extra=''):
        ok.append(c)
        print(('ok   ' if c else 'FAIL ') + n + ('' if c else '  ' + str(extra)))
    try:
        check('sniff png', sniff_media_mime(PNG) == 'image/png', sniff_media_mime(PNG))
        check('sniff gif', sniff_media_mime(GIF) == 'image/gif', sniff_media_mime(GIF))
        check('sniff unknown', sniff_media_mime(b'hello') == '', sniff_media_mime(b'hello'))

        store = Store(tmp / 'x.db', media)
        png_info = await store.save_media(PNG, '')
        check('new png gets .png', str(png_info['media_id']).endswith('.png'), png_info)
        check('new png mime', png_info['mime'] == 'image/png', png_info)
        read_png = await store.read_media(png_info['media_id'])
        check('read png mime', read_png is not None and read_png[1] == 'image/png', read_png and read_png[1])

        gif_info = await store.save_media(GIF, '')
        check('new gif gets .gif', str(gif_info['media_id']).endswith('.gif'), gif_info)
        check('new gif mime', gif_info['mime'] == 'image/gif', gif_info)

        (media / 'legacy.bin').write_bytes(PNG)
        legacy = await store.read_media('legacy.bin')
        check('legacy .bin sniffs png', legacy is not None and legacy[1] == 'image/png', legacy and legacy[1])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    failed = [i for i, v in enumerate(ok) if not v]
    print('RESULT ' + ('ALL PASS' if not failed else f'FAILED {len(failed)}') + f' ({len(ok)} checks)')
    return 1 if failed else 0

sys.exit(asyncio.run(main()))
