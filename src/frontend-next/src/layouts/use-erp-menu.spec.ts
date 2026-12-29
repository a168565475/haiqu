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

  const signedIn = (roles: string[], permissions: string[]) => ({
    user: {
      is_superuser: false,
      effective_access: { roles: roles.map(code => ({ code })), actions: {}, legacy_sources: [] }
    },
    hasPermission: (code: string) => permissions.includes(code),
    canReadAccessDirectory: false
  });
  const keeper = [
    'inventory.view_finishedgoodsreceipt',
    'inventory.view_internalsemifinishedreceipt',
    'material_issues.view_materialissue',
    'outsourcing.confirm_dispatch_outsourcingorder',
    'outsourcing.confirm_return_outsourcingorder'
  ];
  const menu = (roles: string[], permissions: string[]) =>
    new Map(
      visibleModules(signedIn(roles, permissions) as never).map(item => [
        item.key,
        item.children?.map(child => child.key)
      ])
    );

  it('仓管没有“车间”一栏和车间主管工作台，外协收发在仓库下面', () => {
    const shown = menu(['WAREHOUSE_KEEPER'], keeper);
    expect(shown.has('workshop-management')).toBe(false);
    expect(shown.get('workbench')).toEqual(['warehouse-workbench']);
    expect(shown.get('warehouse-management')).toEqual(
      expect.arrayContaining(['material-issues', 'semi-receipt-records', 'workshop-outsourcing-movements'])
    );
  });

  it('仓管兼着车间的事时，车间的页面照常显示', () => {
    const shown = menu(
      ['WAREHOUSE_KEEPER', 'METAL_DIRECTOR'],
      [...keeper, 'production_scheduling.view_productionschedule']
    );
    expect(shown.get('workbench')).toContain('workshop-workbench');
    expect(shown.get('workshop-management')).toEqual(
      expect.arrayContaining(['workshop-internal-plan', 'workshop-outsourcing-movements'])
    );
    expect(shown.get('warehouse-management')).not.toContain('workshop-outsourcing-movements');
  });
});
