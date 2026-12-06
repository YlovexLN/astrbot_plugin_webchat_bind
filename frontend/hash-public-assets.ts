import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/** 把 public/ 下的固定静态文件名改成内容 hash，并同步替换构建产物中的引用。 */
export function hashPublicAssets() {
  return {
    name: 'wcb-hash-public-assets',
    apply: 'build' as const,
    closeBundle() {
      const root = process.cwd();
      const outDir = path.resolve(root, '../web');
      const publicDir = path.resolve(root, 'public');
      if (!fs.existsSync(publicDir) || !fs.existsSync(outDir)) return;

      const files = fs.readdirSync(publicDir).filter((name) => {
        const p = path.join(publicDir, name);
        return fs.statSync(p).isFile() && name !== 'index.html' && !name.endsWith('.webmanifest');
      });

      const replacements = new Map<string, string>();
      for (const name of files) {
        const source = path.join(publicDir, name);
        const dest = path.join(outDir, name);
        if (!fs.existsSync(dest)) continue;
        const hash = crypto.createHash('sha256').update(fs.readFileSync(source)).digest('hex').slice(0, 10);
        const ext = path.extname(name);
        const stem = name.slice(0, name.length - ext.length);
        const hashed = `${stem}.${hash}${ext}`;
        if (hashed !== name) {
          fs.renameSync(dest, path.join(outDir, hashed));
          replacements.set(name, hashed);
        }
      }
      if (replacements.size === 0) return;

      const targets: string[] = [];
      for (const entry of fs.readdirSync(outDir)) {
        const p = path.join(outDir, entry);
        if (fs.statSync(p).isFile()) targets.push(p);
      }
      const assetsDir = path.join(outDir, 'assets');
      if (fs.existsSync(assetsDir)) {
        for (const entry of fs.readdirSync(assetsDir)) {
          const p = path.join(assetsDir, entry);
          if (fs.statSync(p).isFile()) targets.push(p);
        }
      }

      for (const target of targets) {
        if (!/\.(html|js|css|webmanifest|json)$/i.test(target)) continue;
        let text = fs.readFileSync(target, 'utf8');
        let changed = false;
        for (const [from, to] of replacements) {
          const pattern = new RegExp(escapeRegExp(from), 'g');
          if (pattern.test(text)) {
            text = text.replace(pattern, to);
            changed = true;
          }
        }
        if (changed) fs.writeFileSync(target, text, 'utf8');
      }
    },
  };
}
