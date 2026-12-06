import { useState } from 'react';
import { Check } from 'lucide-react';
import { api, ApiError } from '@/lib/api';
import type { Chat } from '@/hooks/useChat';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

/** 账号设置：改昵称、绑定 QQ、改密码。都要求输入当前密码。 */
export function AccountForm({ chat }: { chat: Chat }) {
  const [nickname, setNickname] = useState(chat.me?.name ?? '');
  const [uid, setUid] = useState(chat.me?.uid ?? '');
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [repeat, setRepeat] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);

  const dirty =
    nickname !== (chat.me?.name ?? '') || uid !== (chat.me?.uid ?? '') || next.length > 0;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setMsg(null);
    if (!current) {
      setMsg({ kind: 'err', text: '请填写当前密码' });
      return;
    }
    if (next && next !== repeat) {
      setMsg({ kind: 'err', text: '两次输入的新密码不一致' });
      return;
    }
    setBusy(true);
    try {
      const res = await api.updateAccount({
        current_password: current,
        new_password: next || undefined,
        uid,
        nickname,
      });
      await chat.refreshMe();
      setCurrent('');
      setNext('');
      setRepeat('');
      setMsg({ kind: 'ok', text: next ? '已保存，新密码已生效' : '已保存' });
      if (res.uid) setUid(res.uid);
    } catch (err) {
      setMsg({
        kind: 'err',
        text: err instanceof ApiError ? err.message : '保存失败，请重试',
      });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} className="divide-y divide-border">
      <div className="grid gap-3 px-4 py-4 sm:grid-cols-2 sm:px-5">
        <div className="space-y-1.5">
          <Label htmlFor="nickname" className="text-[0.6875rem] text-muted-foreground">
            昵称
          </Label>
          <Input
            id="nickname"
            value={nickname}
            onChange={(e) => setNickname(e.target.value)}
            maxLength={32}
            className="h-10 text-xs"
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="uid" className="text-[0.6875rem] text-muted-foreground">
            绑定 QQ 号
          </Label>
          <Input
            id="uid"
            value={uid}
            onChange={(e) => setUid(e.target.value.replace(/\D/g, ''))}
            inputMode="numeric"
            placeholder="如 123456789"
            className="h-10 font-mono text-xs"
          />
          <p className="text-[0.625rem] leading-relaxed text-muted-foreground">
            决定这段对话在记忆插件里算作谁，改动会影响与 QQ 端的身份同一性
          </p>
        </div>
      </div>

      <div className="grid gap-3 px-4 py-4 sm:grid-cols-3 sm:px-5">
        <div className="space-y-1.5">
          <Label htmlFor="cur" className="text-[0.6875rem] text-muted-foreground">
            当前密码 <span className="text-destructive">*</span>
          </Label>
          <Input
            id="cur"
            type="password"
            autoComplete="current-password"
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
            className="h-10 text-xs"
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="new" className="text-[0.6875rem] text-muted-foreground">
            新密码（留空不改）
          </Label>
          <Input
            id="new"
            type="password"
            autoComplete="new-password"
            value={next}
            onChange={(e) => setNext(e.target.value)}
            className="h-10 text-xs"
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="rep" className="text-[0.6875rem] text-muted-foreground">
            再输一次
          </Label>
          <Input
            id="rep"
            type="password"
            autoComplete="new-password"
            value={repeat}
            onChange={(e) => setRepeat(e.target.value)}
            className="h-10 text-xs"
          />
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-5">
        {msg ? (
          <p
            role="status"
            className={
              msg.kind === 'ok'
                ? 'flex items-center gap-1.5 text-[0.6875rem] text-success'
                : 'text-[0.6875rem] text-destructive'
            }
          >
            {msg.kind === 'ok' && <Check className="size-3" strokeWidth={2.4} />}
            {msg.text}
          </p>
        ) : (
          <p className="text-[0.625rem] leading-relaxed text-muted-foreground">
            WebUI 里保存过的账号，插件重载时不会被配置表单里的旧值覆盖
          </p>
        )}
        <Button type="submit" size="sm" disabled={busy || !dirty} className="shrink-0 text-xs">
          {busy ? '保存中…' : '保存'}
        </Button>
      </div>
    </form>
  );
}
