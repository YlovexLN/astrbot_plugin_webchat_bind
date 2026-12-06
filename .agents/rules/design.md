# Pure Neutral — UI 视觉设计规范 v1.0

> 本文件是界面改动的**唯一视觉依据**。任何配色、圆角、字号、间距的调整都必须先改这里，再改代码。
> 实现位置：`frontend/src/index.css`（CSS 变量）+ `frontend/src/components/`（只引用变量）。

## 一、设计定位

**Pure Neutral**：极简、单色、现代、干净、优雅、友好、统一。

气质参考 Linear / ChatGPT / Apple 的克制表达，但不复制它们的界面。
目标是一款**成熟精致的现代聊天应用**，不是后台管理系统，也不是有科技感的 AI SaaS 产品。

核心原则：

1. 纯粹的黑、白、灰中性色体系。
2. 用明暗层次建立层级，不依赖鲜艳颜色。
3. 用留白、排版、间距、细节体现质感。
4. 克制使用边框、阴影与装饰。
5. 内容成为视觉主体。

**禁止**：蓝/紫/橙/绿作为品牌强调色；大面积渐变；玻璃拟态；霓虹光晕；装饰性阴影；大面积彩色卡片；
过多的边框与分割线；过度圆润臃肿的组件。功能状态色可保留，但只用于语义状态。

## 二、颜色 Token

两组变量必须与下表**逐字一致**（`:root` 为亮色，`.dark` 为暗色）。

| Token | Light | Dark | 用途 |
| --- | --- | --- | --- |
| `--background` | `#F7F7F8` | `#09090B` | 页面底色（略冷的中性灰） |
| `--foreground` | `#18181B` | `#FAFAFA` | 主文字 |
| `--card` | `#FFFFFF` | `#131316` | 卡片背景 |
| `--card-foreground` | `#18181B` | `#FAFAFA` | 卡片文字 |
| `--popover` | `#FFFFFF` | `#17171A` | 浮层 |
| `--popover-foreground` | `#18181B` | `#FAFAFA` | 浮层文字 |
| `--primary` | `#18181B` | `#FAFAFA` | 主按钮底色 |
| `--primary-foreground` | `#FFFFFF` | `#18181B` | 主按钮文字 |
| `--secondary` | `#F4F4F5` | `#1B1B1F` | 次级表面 |
| `--secondary-foreground` | `#27272A` | `#E4E4E7` | 次级表面文字 |
| `--muted` | `#F4F4F5` | `#131316` | 弱化表面 |
| `--muted-foreground` | `#6B6B74` | `#A1A1AA` | 次级文字（侧栏 4.72:1） |
| `--accent` | `#EDEDF0` | `#232327` | 悬停背景 |
| `--accent-foreground` | `#18181B` | `#FAFAFA` | 悬停文字 |
| `--border` | `#E4E4E7` | `#2A2A31` | 边框 |
| `--input` | `#DCDCE0` | `#3A3A43` | 输入框边框 |
| `--ring` | `#71717A` | `#A1A1AA` | 焦点环 |
| `--sidebar` | `#F2F2F4` | `#0C0C0F` | 侧边区域（比页面深一档） |
| `--sidebar-foreground` | `#18181B` | `#FAFAFA` | 侧边文字 |
| `--sidebar-border` | `#E4E4E7` | `#26262C` | 侧边分割 |
| `--chat-user` | `#EEEEF1` | `#1A1A1F` | 用户消息底 |
| `--chat-assistant` | `transparent` | `transparent` | AI 消息底（透明） |
| `--chat-code` | `#F4F4F5` | `#101013` | 代码块底 |
| `--content-max` | `clamp(44rem, 60vw, 62rem)` | 同左 | 聊天列 / 输入区最大宽度 |
| `--sidebar-w` | `clamp(16.5rem, 17.5vw, 18.5rem)` | 同左 | 桌面侧栏宽度 |
| `--shadow-1` | 单层 6% 前景色 | 40% 黑 | 卡片/输入框轻投影 |
| `--shadow-2` | 双层 12% + 8% | 55% + 40% | 浮层投影 |
| `--success` | `#16A36A` | `#4ADE91` | 成功 |
| `--warning` | `#D18B32` | `#F2B85B` | 警告 |
| `--destructive` | `#DC5555` | `#F07878` | 错误 |
| `--info` | `#5489A8` | `#82B8D2` | 信息 |
| `--radius` | `0.75rem` | 同左 | 基础圆角 |

### 使用原则

- 亮色：黑色主按钮 + 白字；暗色：白色主按钮 + 黑字。
- 用户消息用轻灰底；**AI 消息透明无边框**。
- 普通图标一律中性灰。
- 边框低对比度，不要抢视线。
- 相邻层级只差细微明度。
- 状态色**只**用于成功/错误/警告/在线状态/系统通知；禁止用于普通按钮、导航高亮、装饰元素。

## 三、字体与排版

```css
font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI",
  "Noto Sans SC", "Microsoft YaHei", sans-serif;
```

| 用途 | 字号 |
| --- | --- |
| 正文 | 14–15px |
| 次要信息 | 12–13px |
| 小标题 | 15–16px |
| 页面标题 | 18–22px |

- 正文行高 **1.7–1.8**（实现里用 1.75）。
- 标题适度字重，避免过多粗体。
- 中英混排保持视觉协调。

## 四、圆角与阴影

| 元素 | 圆角 |
| --- | --- |
| 小按钮 / 普通按钮 | 8px |
| 卡片 | 12px |
| 输入框 | 16px |
| 用户消息气泡 | 16px |
| 代码块 | 10px |
| 弹窗 | 16px |
| 小型标签 | 6px |

阴影：默认不用；弹窗/浮层可用极轻阴影；暗色优先靠明度分层。禁止彩色阴影。

## 四点五、可访问性与对比度（modern-web-guidance 优先）

- 正文对比度 ≥ **4.5:1**，图标/组件边界 ≥ 3:1。次级文字用 `--muted-foreground`（亮色 `#6B6B6B`，
  在 `#F5F5F5` 侧栏上 4.89:1）；**不要再用 `text-muted-foreground/70` 这类半透明**，会掉到 3:1 以下。
- 默认边框 `#E5E5E5` 是刻意的低对比（1.26:1），靠留白分组；用户开了「更高对比度」时由
  `@media (prefers-contrast: more)` 提升到 `#B8B8B8` / 次级文字 `#4D4D4D`。
- Windows 强制颜色模式：`@media (forced-colors: active)` 把 token 映射到 `Canvas` / `CanvasText` /
  `GrayText` / `Highlight`，别用 `forced-color-adjust: none`。
- **媒体查询必须写在 `@layer` 外**：token 定义在无层样式里，`@layer base` 里的覆盖永远赢不了。
- 断行：标题（h1–h3）用 `text-wrap: balance`，正文/列表用 `text-wrap: pretty`。

## 五、交互与动效

- Hover：背景轻微变化；Active：适度加深；Focus：中性灰焦点环。
- Transition 150–200ms；主题切换平滑过渡；弹窗轻量淡入。
- 按钮禁止夸张缩放与弹跳。
- 必须支持 `prefers-reduced-motion`。

## 六、主题系统

三种模式：**Light / Dark / System**。

1. 默认 `system`（跟随操作系统）。
2. 用户主动切换后保存到 `localStorage`（key：`wcb.theme`）。
3. 切换不刷新页面，所有组件同步。
4. 用 `.dark` 类控制暗色。
5. 颜色统一由 CSS Variables 管理，亮暗只换变量值，**不写两套组件**。

实现：`frontend/src/hooks/useTheme.ts`；首屏在 `frontend/src/main.tsx` 同步定主题避免闪烁。

## 七、技术约束

React + TypeScript + Vite + Tailwind CSS v4 + shadcn/ui + lucide-react。

1. 颜色用 CSS Variables 定义。
2. 用 Tailwind v4 的 `@theme inline` 做映射。
3. 与 shadcn/ui 语义变量保持兼容。
4. **组件里禁止硬编码颜色**（不要出现 `#hex`、`rgb()`）。
5. 不为亮暗各写一套组件。
6. 所有组件共享同一套 token。
7. 图标统一 lucide-react。
8. 保证对比度与可读性。

## 八、交付自检

1. 亮色 / 暗色各截一张图，检查有没有只在一种主题下可读的颜色。
2. 检查组件里是否出现硬编码颜色：`grep -rn "#[0-9a-fA-F]\{3,6\}" src/components` 应只命中 `ui/` 之外的合理场景（理想为 0）。
3. 悬停、聚焦、禁用三种状态在两种主题下都可见。
4. 长时间浏览不刺眼：确认没有突兀的彩色块。
5. **侧栏/列表用最长文案检查**：会话 id 这类连续长串不得撑开容器。量一下
   `nav.scrollWidth` 是否等于 `nav.clientWidth`，不等就是溢出。
6. 滚动容器别用 Radix `ScrollAreaPrimitive`（内部 `display: table` 会按内容撑宽），
   用 `src/components/ui/scroll-area.tsx` 里的原生实现。
