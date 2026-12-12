# 测试

本目录只放**可复用**测试；所有测试生成物必须留在项目内。

## 规则

- 测试代码、fixture、截图、日志、Chrome profile、下载物只能生成在项目根目录内；
- 临时产物统一放 `tests/.tmp/`（已 gitignore），测试结束自动清理；
- 一次性脚本用完就删；可复用测试放本目录，并在本文件记录；
- 不得写到 `%TEMP%`、用户目录、其它项目或项目外。

## 测试

### `test_image_send.mjs`

验证粘贴/上传图片的缩略图与发送 body；包含 `crypto.randomUUID` 不存在（局域网 HTTP）场景。

```bash
node tests/test_image_send.mjs
```

- 需要本机 Chrome；路径可用 `WCB_CHROME` 覆盖。
- 使用临时 mock 后端，端口 6381 / 9391。
- 覆盖：缩略图有真实像素、POST 带 images、无 randomUUID 时回退仍可发送。

### `test_message_images.mjs`

验证消息气泡里的表情包与普通图片尺寸上限（1280 桌面 + 390 手机）。

```bash
node tests/test_message_images.mjs
```

- 使用 mock 后端返回 512×512 表情包与 1200×800 普通图；
- 断言表情包 ≤160×128、普通图 ≤240×160、两种视口无横向溢出；
- 点击缩略图打开 `image-viewer`，关闭按钮 / Esc / 点遮罩三种方式都能关闭。

### `test_quote_context.py`

验证引用选段真的进入模型上下文：调用真实 `h_post_message`，断言注入 pipeline 的文本含选段原文，气泡只留用户原话。

```bash
python tests/test_quote_context.py
```

### `test_media_types.py`

验证空 MIME 图片落盘扩展名/MIME 正确，以及历史 `.bin` 文件读取时自动嗅探。

```bash
python tests/test_media_types.py
```

### `test_image_ingest.py`

验证后端 data URL 落盘、注入路径与事件的 Image 组件。

```bash
python tests/test_image_ingest.py
```

### `test_token_detail.mjs`

验证消息底部只显示总 token、悬浮窗保留输入/输出明细。

```bash
# 需要先构建前端（web/ 由 Vite 产出）
cd frontend && npm run build && cd ..

node tests/test_token_detail.mjs
```

- 需要本机 Chrome；路径可用 `WCB_CHROME` 覆盖。
- 使用临时 mock 后端，端口 6371 / 9381。
- Chrome profile 位于 `tests/.tmp/chrome-tokendetail`，结束后自动删除。
- 本脚本不写任何项目外文件。
