import { useState } from 'react';
import { ApiError } from '@/lib/api';
import { staticBase } from '@/lib/staticBase';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

export function LoginPage({ onLogin }: { onLogin: (a: string, p: string) => Promise<void> }) {
  const [account, setAccount] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    if (!account.trim() || !password) {
      setError('请填写账号和密码');
      return;
    }
    setBusy(true);
    setError('');
    try {
      await onLogin(account.trim(), password);
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) setError('尝试过于频繁，请稍后再试一分钟');
      else if (err instanceof ApiError) setError(err.message || '账号或密码错误');
      else setError('网络异常，请检查连接');
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="flex min-h-full items-center justify-center px-5 py-10">
      <div className="w-full max-w-sm">
        {/* 头像在上，标题居中在下；无边框，直接是圆形头像本身 */}
        <div className="mb-8 flex flex-col items-center text-center">
          {/* 直接显示原图，不加边框、不做裁切形状 */}
          <img
            src={staticBase('/icon-192.png')}
            alt=""
            aria-hidden="true"
            className="size-36 object-contain"
          />
          <h1 className="mt-4 text-xl leading-tight tracking-tight">WebChat 独立前端</h1>
          <p className="mt-1.5 text-xs text-muted-foreground">与绑定的 QQ 号共享同一份记忆</p>
        </div>

        <form onSubmit={submit} className="space-y-3" noValidate>
          <div className="space-y-1.5">
            <Label htmlFor="account" className="text-xs text-muted-foreground">账号</Label>
            <Input
              id="account"
              name="account"
              autoComplete="username"
              autoCapitalize="off"
              autoCorrect="off"
              spellCheck={false}
              value={account}
              onChange={(e) => setAccount(e.target.value)}
              className="h-10 bg-card"
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="password" className="text-xs text-muted-foreground">密码</Label>
            <Input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="h-10 bg-card"
            />
          </div>

          {error && (
            <p className="rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive" role="alert">
              {error}
            </p>
          )}

          <Button type="submit" disabled={busy} className="h-10 w-full text-sm font-medium">
            {busy ? '登录中…' : '登录'}
          </Button>
        </form>
      </div>
    </main>
  );
}