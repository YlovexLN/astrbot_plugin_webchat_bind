import { useState } from 'react';
import { ArrowLeft, Check, Monitor, Moon, Sun } from 'lucide-react';
import type { Chat } from '@/hooks/useChat';
import type { Prefs } from '@/hooks/usePrefs';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { AccountForm } from './AccountForm';

function Toggle({ on, onToggle, label }: { on: boolean; onToggle: () => void; label: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={label}
      onClick={onToggle}
      className={cn(
        'relative h-5 w-9 shrink-0 rounded-full border transition-colors',
        on ? 'border-primary bg-primary' : 'border-border bg-secondary',
      )}
    >
      <span
        className={cn(
          'absolute top-0.5 size-3.5 rounded-full transition-all',
          on ? 'left-4.5 bg-primary-foreground' : 'left-0.5 bg-muted-foreground',
        )}
      />
    </button>
  );
}

/** 分区：标题与说明在卡片外，内容包在卡片里，整列居中 */
function Section({ title, desc, children }: { title: string; desc?: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <div className="px-1">
        <h2 className="text-[0.8125rem] font-medium text-foreground">{title}</h2>
        {desc && <p className="mt-0.5 text-[0.6875rem] leading-relaxed text-muted-foreground">{desc}</p>}
      </div>
      <div className="overflow-hidden rounded-xl border border-border bg-card">{children}</div>
    </section>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 px-4 py-3.5 text-xs sm:px-5">
      <dt className="shrink-0 text-muted-foreground">{label}</dt>
      <dd className="min-w-0 text-right">{children}</dd>
    </div>
  );
}

export function SettingsPage({
  chat,
  prefs,
  setPref,
  theme,
  themeMode,
  onSetThemeMode,
  onBack,
  onLogout,
}: {
  chat: Chat;
  prefs: Prefs;
  setPref: <K extends keyof Prefs>(k: K, v: Prefs[K]) => void;
  theme: 'light' | 'dark';
  themeMode: 'light' | 'dark' | 'system';
  onSetThemeMode: (m: 'light' | 'dark' | 'system') => void;
  onBack: () => void;
  onLogout: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const umo =
    chat.me?.umo ||
    `webchat_bind:FriendMessage:webchat_bind!${chat.me?.uid ?? ''}!${chat.conv}`;

  async function copyUmo() {
    try {
      await navigator.clipboard.writeText(umo);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-col bg-background">
      <header className="shrink-0 border-b border-border px-4 py-3 sm:px-6">
        {/* 页头与内容列共用同一条中轴 */}
        <div className="mx-auto flex w-full max-w-[44rem] items-center gap-2">
          <Button
            variant="ghost"
            size="icon"
            onClick={onBack}
            className="-ml-1 size-8 rounded-md text-muted-foreground"
            aria-label="返回聊天"
          >
            <ArrowLeft className="size-4" strokeWidth={1.7} />
          </Button>
          <h1 className="text-sm font-medium">设置</h1>
        </div>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-6 sm:px-6">
        <div className="mx-auto flex w-full max-w-[44rem] flex-col gap-7">
          <Section title="账号" desc="当前登录身份与实时连接状态">
            <dl className="divide-y divide-border text-xs">
              <Row label="昵称">
                <span className="truncate">{chat.me?.name || '—'}</span>
              </Row>
              <Row label="绑定 QQ">
                <span className="num font-mono text-[0.6875rem]">{chat.me?.uid || '—'}</span>
              </Row>
              <Row label="实时连接">
                <span className="inline-flex items-center gap-1.5 text-[0.6875rem]">
                  <span
                    className={cn(
                      'size-1.5 rounded-full',
                      chat.connected === 'open'
                        ? 'bg-success'
                        : chat.connected === 'connecting'
                          ? 'bg-muted-foreground'
                          : 'bg-destructive',
                    )}
                  />
                  <span
                    className={cn(
                      chat.connected === 'open'
                        ? 'text-foreground'
                        : chat.connected === 'connecting'
                          ? 'text-muted-foreground'
                          : 'text-destructive',
                    )}
                  >
                    {chat.connected === 'open' ? '已连接' : chat.connected === 'connecting' ? '连接中' : '已断开，正在重连'}
                  </span>
                </span>
              </Row>
            </dl>
          </Section>

          <Section title="账号设置" desc="昵称、绑定 QQ 与密码；修改需要输入当前密码">
            <AccountForm chat={chat} />
          </Section>

          <Section title="当前会话" desc="记忆插件按这个 umo 认人，sender 是上面的 QQ 号">
            <div className="flex flex-col gap-3 px-4 py-4 sm:px-5">
              <p
                className="break-all rounded-lg border border-border bg-secondary px-3 py-2 font-mono text-[0.6875rem] leading-relaxed text-muted-foreground"
                data-testid="umo"
              >
                {umo}
              </p>
              <div className="flex items-center justify-between gap-3">
                <p className="text-[0.6875rem] leading-relaxed text-muted-foreground">
                  所以 Web 端与 QQ 端是同一个参与者。
                </p>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => void copyUmo()}
                  className="shrink-0 gap-1.5 text-[0.6875rem] text-muted-foreground"
                >
                  {copied && <Check className="size-3" strokeWidth={2.4} />}
                  {copied ? '已复制' : '复制 umo'}
                </Button>
              </div>
            </div>
          </Section>

          <Section title="外观与显示" desc="主题与回复内容的展示方式">
            <div className="divide-y divide-border">
              <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3.5 sm:px-5">
                <div className="min-w-0">
                  <p className="text-xs">主题</p>
                  <p className="mt-0.5 text-[0.6875rem] text-muted-foreground">
                    当前显示为{theme === 'dark' ? '暗色' : '亮色'}
                    {themeMode === 'system' ? '（跟随系统）' : ''}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-1 rounded-lg border border-border p-0.5">
                  {([
                    ['system', '跟随系统', Monitor],
                    ['light', '亮色', Sun],
                    ['dark', '暗色', Moon],
                  ] as const).map(([value, label, Icon]) => (
                    <button
                      key={value}
                      type="button"
                      onClick={() => onSetThemeMode(value)}
                      aria-pressed={themeMode === value}
                      className={cn(
                        'flex items-center gap-1 rounded-md px-2 py-1 text-[0.6875rem] transition-colors',
                        themeMode === value
                          ? 'bg-primary text-primary-foreground'
                          : 'text-muted-foreground hover:bg-accent',
                      )}
                    >
                      <Icon className="size-3" strokeWidth={1.7} />
                      {label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="flex items-center justify-between gap-4 px-4 py-3.5 sm:px-5">
                <div className="min-w-0">
                  <p className="text-xs">显示思考过程</p>
                  <p className="mt-0.5 text-[0.6875rem] text-muted-foreground">模型推理时输出到「思考过程」的内容</p>
                </div>
                <Toggle
                  on={prefs.showReasoning}
                  onToggle={() => setPref('showReasoning', !prefs.showReasoning)}
                  label="显示思考过程"
                />
              </div>

              <div className="flex items-center justify-between gap-4 px-4 py-3.5 sm:px-5">
                <div className="min-w-0">
                  <p className="text-xs">显示工具调用</p>
                  <p className="mt-0.5 text-[0.6875rem] text-muted-foreground">插件与模型调用工具的记录</p>
                </div>
                <Toggle
                  on={prefs.showTools}
                  onToggle={() => setPref('showTools', !prefs.showTools)}
                  label="显示工具调用"
                />
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3.5 sm:px-5">
                <div className="min-w-0">
                  <p className="text-xs">Token 单位</p>
                  <p className="mt-0.5 text-[0.6875rem] text-muted-foreground">
                    总消耗使用英文 K/M/B 或中文 万/亿；默认英文
                  </p>
                </div>
                <div
                  role="group"
                  aria-label="Token 单位"
                  className="flex shrink-0 items-center gap-1 rounded-lg border border-border p-0.5"
                >
                  {([
                    ['en', '英文'],
                    ['zh', '中文'],
                  ] as const).map(([value, label]) => (
                    <button
                      key={value}
                      type="button"
                      data-testid={`token-unit-${value}`}
                      aria-pressed={prefs.tokenUnit === value}
                      onClick={() => setPref('tokenUnit', value)}
                      className={cn(
                        'rounded-md px-2 py-1 text-[0.6875rem] transition-colors',
                        prefs.tokenUnit === value
                          ? 'bg-primary text-primary-foreground'
                          : 'text-muted-foreground hover:bg-accent',
                      )}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </Section>

          <Section title="关于" desc="当前运行的插件版本">
            <dl className="divide-y divide-border text-xs">
              <Row label="插件版本">
                <span className="num font-mono text-[0.6875rem]" data-testid="plugin-version">{chat.pluginVersion}</span>
              </Row>
            </dl>
          </Section>

          <Section title="退出登录" desc="只清掉这条浏览器的登录 cookie">
            <div className="flex items-center justify-between gap-4 px-4 py-3.5 sm:px-5">
              <p className="text-[0.6875rem] leading-relaxed text-muted-foreground">
                退出后需要重新输入账号密码，聊天记录不会删除。
              </p>
              <Button
                variant="outline"
                size="sm"
                onClick={onLogout}
                className="shrink-0 text-[0.6875rem] text-muted-foreground hover:border-destructive/40 hover:text-destructive"
              >
                退出
              </Button>
            </div>
          </Section>
        </div>
      </div>
    </div>
  );
}
