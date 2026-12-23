import type { SystemParameter } from '@/types/referenceData';

export type ReferenceSection = 'all' | 'dictionary' | 'parameters';

export const permissions = {
  viewType: 'reference_data.view_dictionarytype',
  changeType: 'reference_data.change_dictionarytype',
  viewItem: 'reference_data.view_referencedictionary',
  addItem: 'reference_data.add_referencedictionary',
  changeItem: 'reference_data.change_referencedictionary',
  viewParameter: 'reference_data.view_systemparameterdefinition',
  changeParameter: 'reference_data.change_systemparameterdefinition',
  viewRelease: 'reference_data.view_configrelease',
  publishRelease: 'reference_data.publish_configrelease'
};

/** 打开页面至少要有其中一项权限；两个独立入口不能互相借用权限 */
export const sectionPermissions: Record<ReferenceSection, string[]> = {
  all: [permissions.viewType, permissions.viewItem, permissions.viewParameter],
  dictionary: [permissions.viewType, permissions.viewItem],
  parameters: [permissions.viewParameter]
};

export const categories = [
  { key: 'CUSTOMER_CONTACT', label: '客户与联系人', groups: ['CUSTOMER', 'CONTACT'] },
  { key: 'INQUIRY', label: '询盘与来源', groups: ['INQUIRY'] },
  { key: 'QUOTATION_SAMPLE', label: '报价与样品', groups: ['QUOTATION', 'SAMPLE'] },
  { key: 'ORDER', label: '订单协同', groups: ['ORDER'] },
  { key: 'COMPLAINT', label: '客诉与风险', groups: ['COMPLAINT'] },
  { key: 'AUTOMATION', label: '自动化提醒', groups: ['AUTOMATION'] }
];

const masterDataModels = [
  'country',
  'currency',
  'exchangerate',
  'unit',
  'incoterm',
  'paymentmethod',
  'transportmethod',
  'port',
  'courier'
];
const productionDataModels = [
  'productcategory',
  'productionunit',
  'productcolor',
  'productitem',
  'fabricmaterial',
  'fabricspecification',
  'fabricwidth'
];
const viewPermission = (model: string) => `reference_data.view_${model}`;

/** 旧网址打开的总览页上，去其他设置页的入口；any 里有一项权限就显示 */
export const relatedPages: Array<{ label: string; path: string; any?: string[]; manage?: string }> = [
  { label: '生产维护', path: '/settings/production-data', any: productionDataModels.map(viewPermission) },
  { label: '邮件账户', path: '/settings/email-accounts' },
  { label: '询盘处理时限', path: '/settings/inquiry-handling-time', any: ['workflow.view_slapolicy'] },
  { label: '基础资料中心', path: '/settings/master-data', any: masterDataModels.map(viewPermission) },
  { label: '编号规则', path: '/settings/number-rules', any: [viewPermission('numberrule')] },
  { label: '通知规则', path: '/settings/notifications', manage: 'access_control.manage_notifications' },
  { label: '界面主题', path: '/settings/theme' }
];

export function formatParameterValue(parameter: SystemParameter): string {
  const value = parameter.draft_value ?? parameter.default_value;
  if (value === null || value === undefined || value === '') return '未配置';
  if (parameter.value_type === 'BOOLEAN') return value ? '开启' : '关闭';
  if (parameter.code === 'DEFAULT_QUOTATION_VALIDITY_DAYS') return `${value} 天`;
  return String(value);
}
