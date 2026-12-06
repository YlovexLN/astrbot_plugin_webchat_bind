# 工作区约定

## 目录边界

- 插件源码只在本仓库内。构建产物 `web/` 也提交进仓库，**部署时不需要再跑 npm**。
- 临时脚本、截图、测试数据放在仓库外的临时目录，不污染插件目录。
- 不提交 `node_modules`、`__pycache__`、`*.pyc`（见 `.gitignore`）。

## 编码

- 所有文件 UTF-8，Python 读文件显式 `encoding='utf-8'`（Windows 默认 GBK 会炸）。
- 注释与日志用中文；变量名、协议字段用英文。
- Python 目标版本 3.10+，不用 3.11+ 独占语法。

## 依赖

- 后端只用 `aiohttp`（AstrBot 自带）+ 标准库。**不新增第三方依赖**。
- 前端只用：react / react-dom / vite / @vitejs/plugin-react / typescript / tailwindcss /
  @tailwindcss/vite / shadcn 产物依赖（radix-ui、class-variance-authority、clsx、tailwind-merge）/
  lucide-react。
- 不引入 lodash、dayjs、UI 大礼包。

## 不自行做的事

- 不自行提交 / 推送、不改版本号、不部署。
- 不动 `metadata.yaml` 的 `version`，除非发版。
- 不删除历史会话数据文件。
