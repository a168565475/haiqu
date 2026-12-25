import { describe, expect, it } from 'vitest';
import type { useAuthStore } from '@/stores/auth';
import { canOpenSystemSetting, systemSettings } from './systemSettings';

function openable(permissions: string[], more: Record<string, unknown> = {}) {
  const auth = {
    isAuthenticated: true,
    waitingForRole: false,
    canReadAccessDirectory: false,
    user: { is_superuser: false },
    hasPermission: (code: string) => permissions.includes(code),
    hasAnyPermission: (codes: string[]) => codes.some(code => permissions.includes(code)),
    managementCan: (code: string) => permissions.includes(code),
    ...more
  } as unknown as ReturnType<typeof useAuthStore>;
  return systemSettings.filter(entry => canOpenSystemSetting(auth, entry.key)).map(entry => entry.key);
}

describe('系统配置入口', () => {
  it('没有权限的人只有界面主题；没登录、等分配岗位的什么都没有', () => {
    expect(openable([])).toEqual(['theme']);
    expect(openable([], { isAuthenticated: false })).toEqual([]);
    expect(openable(['assistant.manage_assistant'], { waitingForRole: true })).toEqual([]);
  });

  it('能看获客的设置，或能管智能体，都进得了 AI 模型；企业智能体只给能管的人', () => {
    expect(openable(['ai_gateway.view_aisettings'])).toEqual(['theme', 'aiModels']);
    expect(openable(['assistant.manage_assistant'])).toEqual(['theme', 'aiModels', 'assistant']);
  });

  it('原来那些入口的规则不变，生产维护、邮件账户和 Codex 已经去掉', () => {
    const all = openable([], { user: { is_superuser: true, employee: {} } });
    expect(all).toEqual(expect.arrayContaining(['masterData', 'numberRules', 'parameters', 'dictionary']));
    for (const removed of ['production', 'email', 'codex']) expect(all).not.toContain(removed);
    expect(openable(['access_control.manage_wecom'])).toEqual(['sendRecords', 'theme', 'wecom']);
    expect(openable(['access_control.manage_notifications'])).toEqual(['notifications', 'sendRecords', 'theme']);
    expect(openable(['reference_data.view_country', 'workflow.view_slapolicy'])).toEqual([
      'inquiry',
      'masterData',
      'theme'
    ]);
  });
});
