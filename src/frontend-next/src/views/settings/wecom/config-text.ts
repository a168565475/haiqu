import type { WeComConfig } from '@/types/wecom';

export const credentialKeys = ['secret', 'callback_token', 'callback_aes_key'] as const;
export type CredentialKey = (typeof credentialKeys)[number];

export const credentialLabels: Record<CredentialKey, string> = {
  secret: '应用 Secret',
  callback_token: '消息回调 Token',
  callback_aes_key: 'EncodingAESKey'
};

export function connectionLabel(config: WeComConfig) {
  if (config.secret === null) return '登录凭据读取失败';
  return { SUCCESS: '连接检查通过', FAILED: '连接检查未通过', NOT_CHECKED: '尚未验证' }[config.last_check_status];
}

export function serverConnectionLabel(config: WeComConfig) {
  if (config.secret === null) return '需修复凭据';
  return { SUCCESS: '检查通过', FAILED: '检查失败', NOT_CHECKED: '未检查' }[config.last_check_status];
}

const auditActions: Record<string, string> = {
  MANUAL_BIND: '管理员绑定',
  AUTO_CREATE: '首次登录建档',
  CONFIG_UPDATE: '配置变更',
  CONFIG_CHECK: '连接检查',
  OAUTH_LOGIN: '企业微信登录',
  DIRECTORY_CREATE: '通讯录新建员工',
  DIRECTORY_CONFIRM_NEW: '确认新建员工',
  DIRECTORY_MATCH: '人工核对员工',
  DIRECTORY_DEPARTMENTS_FILL: '补充员工部门',
  DEPARTMENT_MAPPING_UPDATE: '调整部门映射'
};

const auditResults: Record<string, string> = {
  SUCCESS: '成功',
  FAILED: '失败',
  CONFLICT: '冲突拒绝',
  REJECTED: '已拒绝'
};

export const auditAction = (action: string) => auditActions[action] || '企业微信操作';
export const auditResult = (result: string) => auditResults[result] || '已记录';
