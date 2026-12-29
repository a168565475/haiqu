import { existsSync, readFileSync, readdirSync } from 'node:fs';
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
import { createGuides } from '@/views/outsourcing/order-list/create-docs';
import { outsourcingGuides } from '@/views/outsourcing/order-list/outsourcing-docs';
import { guideTopics } from '@/views/workshop/guide/guide-topics';
import { fixGuide, reviewGuide } from '@/views/workshop/issue-list/review-guide';
import { changeGuide, returnedGuide } from '@/views/workshop/wage-list/returned-docs';
import type { MenuItem } from './sidebarMenu';
import { sidebarMenuItems } from './sidebarMenu';

/** 智能体的带路清单在后端登记；菜单加了页面、改了地址或权限，那边要跟着改，不然它会带错路 */
const backend = resolve(process.cwd(), '../backend/apps/assistant/menu_pages.py');
const access = resolve(process.cwd(), 'src/router/pageAccess.ts');
/** 甲方暂不使用的板块，菜单里不显示，智能体也不带；业务采购还没接智能体 */
const HIDDEN = new Set(['customer-management', 'sample-management', 'business-purchasing-management']);

/** 页面上“教我……”入口的字，和引导的名字；两处“确认入库”分别在车间入库和成品汇总 */
const ENTRIES: Record<string, string[]> = {
  教我收货: ['receiving'],
  教我检验供应商的货: ['quality'],
  教我检验加工厂的货: ['outsourcing-quality'],
  教我退料: ['material-return'],
  教我确认入库: ['semi-confirm', 'finished-confirm'],
  教我出库: ['finished-outbound'],
  教我发给加工厂: ['dispatch'],
  教我收加工厂的货: ['return'],
  教我发料: ['review'],
  教我收发材料: ['material-transfer'],
  教我耗材入库: ['consumable-in'],
  教我耗材出库: ['consumable-out'],
  教我领料: ['issue'],
  教我报工: ['report'],
  教我做工价: ['wage'],
  教我半成品入库: ['semi'],
  教我成品入库: ['finished'],
  教我开喷塑外发单: ['powder-order'],
  教我开车缝外发单: ['sewing-order'],
  教我开丝印外发单: ['printing-order'],
  教我派工: ['assign'],
  '教我加人、设岗位': ['roster'],
  教我核实打卡报工: ['pending'],
  教我改报工: ['edit'],
  教我删报工: ['delete'],
  教我改退回的工价: ['wage-returned'],
  教我改已批准的工价: ['wage-change'],
  教我改领料单: ['issue-fix'],
  教我删填错的入库: ['semi-remove', 'finished-remove']
};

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

  it('菜单以外的页面，地址也要真有，而且确实不在菜单里', () => {
    const source = readFileSync(backend, 'utf8');
    const block = source.slice(source.indexOf('ELSEWHERE = {'), source.indexOf('LIST_PAGES |= ELSEWHERE'));
    const elsewhere = [...block.matchAll(/^ {4}"([^"]+)": ListPage\("([^"]+)", "([^"]+)"/gm)];
    expect(elsewhere).not.toHaveLength(0);
    elsewhere.forEach(([, name, menu, path]) => {
      expect(router.resolve(path).name, name).toBe(menu);
      expect(
        items.map(item => item.key),
        `${name}在菜单里了，要挪到 LIST_PAGES`
      ).not.toContain(menu);
    });
  });

  it('写着“ERP 里没有”的，菜单里真的没有', () => {
    const source = readFileSync(backend, 'utf8');
    const block = source.slice(source.indexOf('NOT_IN_ERP'), source.indexOf('WAREHOUSE = frozenset'));
    const missing = [...block.matchAll(/^ {4}"([^"]+)": \(/gm)].flatMap(([, names]) => names.split('、'));
    expect(missing.length).toBeGreaterThan(8);
    expect(items.map(item => item.label).filter(label => missing.includes(label))).toEqual([]);
  });

  it('只因跟单才看得到的人，两边都不给入口', () => {
    const listed = readFileSync(access, 'utf8').match(/relatedReadOnly = \[([^\]]+)\]/)![1];
    const related = [...listed.matchAll(/'([^']+)'/g)]
      .map(found => found[1])
      .filter(key => items.some(item => item.key === key));
    const ours = [...new Set(pages.filter(page => page.flags.includes('own_only=True')).map(page => page.menu))];
    expect(ours.sort()).toEqual(related.sort());
  });

  it('列表页上每个“教我……”入口，智能体都能接上', () => {
    const views = resolve(process.cwd(), 'src/views');
    const sources = readdirSync(views, { recursive: true, encoding: 'utf8' })
      .filter(file => /\.(?:vue|ts)$/.test(file) && !file.endsWith('.spec.ts'))
      .map(file => readFileSync(resolve(views, file), 'utf8'));
    // 按钮上的字，或引导的标题；注释里提到的、填写页里的“教我填”和收起来的“教我操作”不算
    const label = /(?:title: '|^\s*(?:<[^>]*>)?\s*)(教我[^\s'<]+)\s*(?:'|<|$)/gm;
    const shown = new Set(sources.flatMap(source => [...source.matchAll(label)].map(([, text]) => text)));
    ['教我填', '教我操作'].forEach(text => shown.delete(text));
    expect([...shown].sort(), '页面上多了或少了引导入口，这里和后端的 page_guides.py 都要改').toEqual(
      Object.keys(ENTRIES).sort()
    );

    const source = readFileSync(resolve(backend, '../page_guides.py'), 'utf8');
    const keys = [...source.matchAll(/^ {4}"[^"]+": Guide\("([^"]+)"/gm)].map(([, key]) => key);
    expect(keys.sort()).toEqual(Object.values(ENTRIES).flat().sort());
    const picked = [
      receivingGuide,
      qualityGuide,
      outsourcingQualityGuide,
      semiConfirmGuide,
      placementGuide,
      outboundGuide,
      ...outsourcingGuides,
      ...Object.values(createGuides),
      reviewGuide,
      fixGuide,
      returnedGuide,
      changeGuide
    ];
    // 不用先选单的，和“教我……”按钮写在一起
    const extras = sources
      .flatMap(text => [...text.matchAll(/\{ key: '([a-z-]+)', title: '教我/g)])
      .map(([, key]) => key);
    // 不用先选单、直接开始填的，由页面自己接
    const direct = [...new Set(sources.flatMap(text => [...text.matchAll(/onGuideRequest\(([^;]+)/g)]))]
      .flatMap(([, call]) => [...call.matchAll(/'([a-z-]+)'/g)])
      .map(([, key]) => key);
    expect(
      [...new Set([...picked.map(({ key }) => key), ...Object.keys(guideTopics), ...direct, ...extras])].sort()
    ).toEqual(keys);
  });
});
