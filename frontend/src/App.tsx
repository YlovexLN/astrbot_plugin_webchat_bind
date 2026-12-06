import { useEffect, useState } from 'react';
import { useChat } from '@/hooks/useChat';
import { useTheme } from '@/hooks/useTheme';
import { usePrefs } from '@/hooks/usePrefs';
import { LoginPage } from '@/components/LoginPage';
import { Sidebar } from '@/components/Sidebar';
import { Thread } from '@/components/Thread';
import { SettingsPage } from '@/components/SettingsPage';
import { ThreadPanel } from '@/components/ThreadPanel';
import { api, type Thread as ThreadInfo } from '@/lib/api';
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog';
import { cn } from '@/lib/utils';

export default function App() {
  const chat = useChat();
  const { mode, theme, setMode, toggle: toggleTheme } = useTheme();
  const { prefs, setPref } = usePrefs();
  const [view, setView] = useState<'chat' | 'settings'>('chat');
  const [drawer, setDrawer] = useState(false);
  const [thread, setThread] = useState<ThreadInfo | null>(null);

  async function createThread(args: { seq: number; selectedText: string }) {
    if (!chat.conv) return;
    try {
      const created = await api.createThread({
        conv: chat.conv,
        parent_seq: args.seq,
        selected_text: args.selectedText,
      });
      setThread(created);
      setView('chat');
    } catch {
      /* 失败时静默：用户可以重试选中 */
    }
  }

  // 抽屉打开时锁住背景滚动，Esc 关闭（Dialog 自带 Esc 与焦点管理）
  useEffect(() => {
    document.body.style.overflow = drawer ? 'hidden' : '';
    return () => {
      document.body.style.overflow = '';
    };
  }, [drawer]);

  if (chat.loading) {
    return (
      <div className="app-frame flex items-center justify-center">
        <span className="font-mono text-xs tracking-wide text-muted-foreground">加载中…</span>
      </div>
    );
  }

  if (!chat.signedIn) {
    return (
      <div className="app-frame gutter-both overflow-y-auto">
        <LoginPage onLogin={chat.login} />
      </div>
    );
  }

  return (
    <div className="app-frame flex overflow-hidden">
      <aside
        className={cn(
          'hidden shrink-0 border-r border-border transition-[width] duration-200 lg:flex lg:flex-col',
          prefs.sidebarCollapsed ? 'w-16' : 'w-[var(--sidebar-w)]',
        )}
      >
        <Sidebar
          chat={chat}
          collapsed={prefs.sidebarCollapsed}
          onToggleCollapsed={() => setPref('sidebarCollapsed', !prefs.sidebarCollapsed)}
          onSettings={() => setView('settings')}
          theme={theme}
          themeMode={mode}
          onSetThemeMode={setMode}
          onToggleTheme={toggleTheme}
        />
      </aside>

      <Dialog open={drawer} onOpenChange={setDrawer}>
        <DialogContent
          className="left-0 top-0 h-full w-screen max-w-none translate-x-0 translate-y-0 gap-0 overflow-hidden rounded-none border-0 p-0 sm:w-[min(20rem,85vw)] sm:max-w-[min(20rem,85vw)] sm:border-y-0 sm:border-l-0 lg:hidden"
          showCloseButton={false}
        >
          <DialogTitle className="sr-only">会话列表</DialogTitle>
          <Sidebar
            chat={chat}
            onPicked={() => setDrawer(false)}
            onSettings={() => {
              setDrawer(false);
              setView('settings');
            }}
            theme={theme}
            themeMode={mode}
            onSetThemeMode={setMode}
            onToggleTheme={toggleTheme}
          />
        </DialogContent>
      </Dialog>

      <main className="flex min-w-0 flex-1 flex-col">
        {view === 'settings' ? (
          <SettingsPage
            chat={chat}
            prefs={prefs}
            setPref={setPref}
            theme={theme}
            themeMode={mode}
            onSetThemeMode={setMode}
            onBack={() => setView('chat')}
            onLogout={() => void chat.logout()}
          />
        ) : (
          <Thread
          chat={chat}
          onMenu={() => setDrawer(true)}
          prefs={prefs}
          onToggleTheme={toggleTheme}
          theme={theme}
          onCreateThread={createThread}
        />
        )}
      </main>

      {thread && view === 'chat' && (
        <div className="fixed inset-0 z-30 bg-background md:static md:z-auto md:bg-transparent">
          <ThreadPanel
            thread={thread}
            onClose={() => setThread(null)}
            onDeleted={() => setThread(null)}
          />
        </div>
      )}
    </div>
  );
}