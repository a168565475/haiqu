import { describe, expect, it } from 'vitest';
import { visibleModules } from '@/layouts/use-erp-menu';

const auth = (enabled: boolean) =>
  ({
    user: { is_superuser: true, business_purchasing_enabled: enabled },
    canReadAccessDirectory: true,
    hasPermission: () => true
  }) as never;

describe('业务采购菜单', () => {
  it('开关关着时超级管理员也看不到', () => {
    const keys = (enabled: boolean) => visibleModules(auth(enabled)).map(item => item.key);
    expect(keys(false)).not.toContain('business-purchasing-management');
    expect(keys(true)).toContain('business-purchasing-management');
  });
});
