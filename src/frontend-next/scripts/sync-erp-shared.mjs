// 从旧前端（../frontend）同步共用的接口、类型、权限和身份代码，并生成旧页面路由表。
// 新旧前端并行期间只在旧前端修改这些文件，再运行 pnpm sync:erp；CI 用 --check 防止两边不一致。
import { Buffer } from 'node:buffer';
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, normalize, resolve } from 'node:path';
import process from 'node:process';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const legacy = resolve(root, '../frontend');
const manifestPath = join(root, 'scripts/erp-shared.json');
const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
const check = process.argv.includes('--check');

const importPattern =
  /(?:from\s+|import\s*\(?\s*|@use\s+|@import\s+|<style[^>]*\ssrc=)['"]((?:@\/|\.{1,2}\/)[^'"]+)['"]/g;

function resolveImport(specifier, importer) {
  const base = specifier.startsWith('@/')
    ? join('src', specifier.slice(2))
    : normalize(join(dirname(importer), specifier));
  const partial = join(dirname(base), `_${base.split('/').at(-1)}.scss`);
  const candidates = [base, `${base}.ts`, `${base}.vue`, `${base}.scss`, partial, join(base, 'index.ts')];
  const found = candidates.find(file => /\.\w+$/.test(file) && existsSync(join(legacy, file)));
  if (!found) throw new Error(`${importer} 引用的 ${specifier} 在旧前端中不存在`);
  return found;
}

function collect(entries) {
  const files = new Set();
  const visit = file => {
    if (files.has(file)) return;
    files.add(file);
    if (!/\.(?:ts|vue|scss)$/.test(file)) return;
    for (const [, specifier] of readFileSync(join(legacy, file), 'utf8').matchAll(importPattern)) {
      visit(resolveImport(specifier, file));
    }
  };
  entries.forEach(visit);
  // overrides：新前端有自己的同名文件（例如样式变量），不从旧前端覆盖
  return [...files].filter(file => !manifest.overrides.includes(file)).sort();
}

function literal(node) {
  if (ts.isStringLiteralLike(node)) return node.text;
  if (ts.isArrayLiteralExpression(node)) return node.elements.map(literal);
  if (ts.isObjectLiteralExpression(node)) {
    return Object.fromEntries(
      node.properties
        .filter(ts.isPropertyAssignment)
        .map(item => [item.name.text, literal(item.initializer)])
        .filter(([, value]) => value !== undefined)
    );
  }
  return undefined;
}

/** 旧前端的命名页面：未迁移时按同名路由跳回旧前端，页签标题两边一致 */
function legacyRoutes() {
  const source = ts.createSourceFile(
    'index.ts',
    readFileSync(join(legacy, 'src/router/index.ts'), 'utf8'),
    ts.ScriptTarget.Latest,
    true
  );
  const routes = [];
  const visit = node => {
    if (ts.isPropertyAssignment(node) && node.name.getText() === 'routes') {
      for (const element of node.initializer.elements) {
        const { path, name, meta = {} } = literal(element);
        if (name && name !== 'not-found') {
          const { layout, headerTitle, breadcrumbs } = meta;
          routes.push({
            path,
            name,
            meta: { layout, headerTitle, breadcrumbs: breadcrumbs?.map(({ label }) => ({ label })) }
          });
        }
      }
      return;
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  if (routes.length < 100) throw new Error(`只读到 ${routes.length} 个旧路由，旧路由文件结构可能已变化`);
  return `// 由 pnpm sync:erp 从旧前端路由生成，请勿手改\nimport type { LegacyRoute } from './types';\n\nexport const legacyRoutes: LegacyRoute[] = [\n${routes.map(route => `  ${JSON.stringify(route)},`).join('\n')}\n];\n`;
}

const files = collect(manifest.entries);
const outputs = new Map(files.map(file => [file, readFileSync(join(legacy, file))]));
outputs.set('src/router/legacy-routes.ts', Buffer.from(legacyRoutes()));

const stale = manifest.files.filter(file => !outputs.has(file));
const changed = [...outputs].filter(([file, content]) => {
  const target = join(root, file);
  return !existsSync(target) || !readFileSync(target).equals(content);
});

if (check) {
  const problems = [
    ...changed.map(([file]) => `不一致：${file}`),
    ...stale.map(file => `旧前端已不再使用：${file}`),
    ...files.filter(file => !manifest.files.includes(file)).map(file => `未登记：${file}`)
  ];
  if (problems.length) {
    process.stderr.write(`${problems.join('\n')}\n请运行 pnpm sync:erp\n`);
    process.exit(1);
  }
  process.stdout.write(`共用文件一致：${files.length} 个\n`);
} else {
  for (const file of stale) rmSync(join(root, file), { force: true });
  for (const [file, content] of changed) {
    mkdirSync(dirname(join(root, file)), { recursive: true });
    writeFileSync(join(root, file), content);
  }
  writeFileSync(manifestPath, `${JSON.stringify({ ...manifest, files }, null, 2)}\n`);
  process.stdout.write(`已同步 ${changed.length} 个文件，共用文件共 ${files.length} 个\n`);
}
