import * as React from "react"
import { cn } from "@/lib/utils"

/**
 * 纵向滚动容器。
 *
 * 刻意不使用 Radix ScrollAreaPrimitive：它的 Viewport 内部包了一层 `display: table`
 * 的 div，宽度会按内容的最小宽度撑开——侧栏会话列表遇到长串 id / 长标题时会把
 * 整个侧栏顶宽（表现为卡片溢出、圆角被破坏）。这里用原生 overflow 滚动，
 * 内容宽度始终被视口约束，样式可通过 className 完全控制。
 */
function ScrollArea({
  className,
  children,
  ...props
}: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="scroll-area"
      className={cn("relative overflow-y-auto overscroll-contain", className)}
      {...props}
    >
      {children}
    </div>
  )
}

export { ScrollArea }
