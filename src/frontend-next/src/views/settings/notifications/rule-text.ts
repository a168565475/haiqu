import type { NotificationRule, NotificationRuleWrite } from '@/types/notifications';

export function emptyRuleForm(): NotificationRuleWrite {
  return {
    name: '',
    title_template: '',
    body_template: '',
    recipient_role_codes: [],
    recipient_scope: 'ROLE_MEMBERS',
    enabled: false
  };
}

export function ruleToForm(rule: NotificationRule): NotificationRuleWrite {
  return {
    name: rule.name,
    title_template: rule.title_template,
    body_template: rule.body_template,
    recipient_role_codes: [...rule.recipient_role_codes],
    recipient_scope: rule.recipient_scope,
    enabled: rule.enabled
  };
}

export const placeholder = (name: string) => `{{${name}}}`;

export const scopeLabel = (rule: NotificationRule) => rule.scope_labels[rule.recipient_scope] || rule.recipient_scope;

function variableProblem(rule: NotificationRule, form: NotificationRuleWrite) {
  const text = `${form.title_template}\n${form.body_template}`;
  const names = [...text.matchAll(/\{\{\s*([a-z][a-z0-9_]*)\s*\}\}/g)].map(match => match[1]);
  if (names.some(name => !rule.allowed_variables.includes(name))) return '模板包含当前事件不允许的变量。';
  if (rule.required_variables.some(name => !names.includes(name))) {
    return `模板必须包含：${rule.required_variables.map(placeholder).join('、')}。`;
  }
  return '';
}

function recipientProblem(rule: NotificationRule, form: NotificationRuleWrite) {
  const codes = form.recipient_role_codes;
  if (new Set(codes).size !== codes.length) return '接收角色不可重复。';
  if (form.recipient_scope !== 'INBOUND_OWNER' && !codes.length && form.enabled) {
    return '启用规则必须至少选择一个接收角色。';
  }
  if (!rule.supported_scopes.includes(form.recipient_scope)) return '当前事件不支持所选接收范围。';
  return '';
}

/** 保存和预览前的检查；没有问题返回空字符串 */
export function ruleProblem(rule: NotificationRule, form: NotificationRuleWrite) {
  const texts = [form.name, form.title_template, form.body_template];
  if (texts.some(value => !value.trim())) return '名称、标题和正文不能为空。';
  return variableProblem(rule, form) || recipientProblem(rule, form);
}
