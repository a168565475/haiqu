import { existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import process from 'node:process';
import { createMemoryHistory, createRouter } from 'vue-router';
import { describe, expect, it } from 'vitest';
import { routes } from '@/router/routes';
import { placementGuide } from '@/views/inventory/finished-inbound-records/placement-docs';
import { outboundGuide } from '@/views/inventory/finished-list/outbound-docs';
import { receivingGuide } from '@/views/inventory/purchase-inbound-list/receiving-docs';
import { outsourcingQualityGuide, qualityGuide } from '@/views/inventory/purchase-receipt-records/quality-docs';
import { semiConfirmGuide } from '@/views/inventory/semi-records/confirm-docs';
import { outsourcingGuides } from '@/views/outsourcing/order-list/outsourcing-docs';
import { guideTopics } from '@/views/workshop/guide/guide-topics';
import { reviewGuide } from '@/views/workshop/issue-list/review-guide';
import type { MenuItem } from './sidebarMenu';
import { sidebarMenuItems } from './sidebarMenu';

/** 智能体的带路清单在后端登记；菜单加了页面、改了地址或权限，那边要跟着改，不然它会带错路 */
const backend = resolve(process.cwd(), '../backend/apps/assistant/menu_pages.py');
const access = resolve(process.cwd(), 'src/router/pageAccess.ts');
/** 甲方暂不使用的板块，菜单里不显示，智能体也不带 */
const HIDDEN = new Set(['customer-management', 'sample-management']);

interface Page {
  name: string;
  menu: string;
  path: string;
  permissions: string[];
  flags: string;
}

function readPages(source: string): Page[] {
  const constants = new Map<string, string[]>();
  for (const [, name, value] of source.matchAll(/^([A-Z]+) = (\(?".*)$/gm)) {
    constants.set(
      name,
      [...value.matchAll(/"([^"]+)"/g)].map(found => found[1])
    );
  }
  const table = source.slice(source.indexOf('LIST_PAGES = {'), source.indexOf('\n}\n')).replace(/,\n\s{8,}/g, ', ');
  return [...table.matchAll(/^ {4}"([^"]+)": _list\("([^"]+)", "([^"]+)"(.*)\),$/gm)].map(
    ([, name, menu, path, rest]) => {
      const flagAt = rest.search(/[a-z_]+=/);
      const list = flagAt < 0 ? rest : rest.slice(0, flagAt);
      const permissions = [...list.matchAll(/"([^"]+)"|\*?([A-Z]+)/g)].flatMap(found =>
        found[1] ? [found[1]] : (constants.get(found[2]) ?? [`没有常量 ${found[2]}`])
      );
      return { name, menu, path, permissions, flags: flagAt < 0 ? '' : rest.slice(flagAt) };
    }
  );
}

function needs(item: MenuItem): string[] {
  return item.allPermissions ?? item.anyPermissions ?? (item.permission ? [item.permission] : []);
}

describe.skipIf(!existsSync(backend))('智能体带路清单和菜单', () => {
  const pages = existsSync(backend) ? readPages(readFileSync(backend, 'utf8')) : [];
  const router = createRouter({ history: createMemoryHistory(), routes });
  const items = sidebarMenuItems.filter(group => !HIDDEN.has(group.key)).flatMap(group => group.children ?? []);

  it('读得出清单', () => {
    expect(pages.length).toBeGreaterThan(70);
    expect(new Set(pages.map(page => page.name)).size).toBe(pages.length);
  });

  it.each(items.map(item => [item.label, item] as const))('%s', (_, item) => {
    const found = pages.filter(page => page.menu === item.key);
    expect(found, '菜单里有，智能体的 menu_pages.py 里没有登记').not.toHaveLength(0);
    if (item.key !== 'workshop-internal-plan') {
      expect([...new Set(found.map(page => page.path))]).toEqual([router.resolve({ name: item.to!.name }).path]);
    }
    // 员工管理只认岗位给的整个模块的管理权，菜单里没有写成权限项
    if (item.key !== 'employee-list') {
      found.forEach(page => expect([...page.permissions].sort()).toEqual([...new Set(needs(item))].sort()));
    }
    found.forEach(page => expect(page.flags.includes('every=True')).toBe((item.allPermissions?.length ?? 0) > 1));
  });

  it('仓库板块有哪几页，两边要一致', () => {
    // 只看本车间又不能收料的人，整个仓库板块都不给；仓库加了菜单而那边没加，他就会多出入口
    const block = readFileSync(backend, 'utf8').match(/WAREHOUSE = frozenset\(\(([^)]+)\)\)/)![1];
    const listed = [...block.matchAll(/"([^"]+)"/g)].map(found => found[1]);
    const warehouse = sidebarMenuItems.find(group => group.key === 'warehouse-management')!.children!;
    expect(listed.sort()).toEqual(warehouse.map(item => item.key).sort());
  });

  it('没有登记菜单里已经没有的页面', () => {
    const keys = new Set([...items.map(item => item.key), 'settings']);
    expect(pages.filter(page => !keys.has(page.menu)).map(page => page.name)).toEqual([]);
    pages.forEach(page => expect(router.resolve(page.path).matched, page.name).not.toHaveLength(0));
  });

  it('只因跟单才看得到的人，两边都不给入口', () => {
    const listed = readFileSync(access, 'utf8').match(/relatedReadOnly = \[([^\]]+)\]/)![1];
    const related = [...listed.matchAll(/'([^']+)'/g)]
      .map(found => found[1])
      .filter(key => items.some(item => item.key === key));
    const ours = [...new Set(pages.filter(page => page.flags.includes('own_only=True')).map(page => page.menu))];
    expect(ours.sort()).toEqual(related.sort());
  });

  it('能接上的操作引导和页面上的“教我……”一项不差', () => {
    const source = readFileSync(resolve(backend, '../page_guides.py'), 'utf8');
    const keys = [...source.matchAll(/^ {4}"[^"]+": Guide\("([^"]+)"/gm)].map(([, key]) => key);
    const docs = [
      receivingGuide,
      qualityGuide,
      outsourcingQualityGuide,
      semiConfirmGuide,
      placementGuide,
      outboundGuide
    ];
    const onPages = [...docs, ...outsourcingGuides, reviewGuide].map(({ key }) => key);
    // 退料没有选单窗口，直接进填写页
    expect(keys.sort()).toEqual([...onPages, 'material-return', ...Object.keys(guideTopics)].sort());
  });
});
