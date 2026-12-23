import { describe, expect, it } from 'vitest';
import { visibleModules } from './use-erp-menu';

describe('左侧菜单', () => {
  it('客户和样品暂不显示，获客和其他板块仍在', () => {
    const everything = { user: { is_superuser: true }, hasPermission: () => true, moduleCan: () => true };
    const keys = visibleModules(everything as never).map(item => item.key);
    expect(keys).not.toContain('customer-management');
    expect(keys).not.toContain('sample-management');
    expect(keys).toEqual(expect.arrayContaining(['outreach-management', 'production-management']));
  });
});
