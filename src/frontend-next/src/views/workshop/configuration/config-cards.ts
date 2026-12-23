import type { EditableResourceKind } from '@/types/workshopConfig';

export interface ConfigCard {
  kind: EditableResourceKind;
  permission: string;
  title: string;
  description: string;
  source: string;
}

export const cardDefinitions: ConfigCard[] = [
  {
    kind: 'employees',
    permission: 'workshop_config.view_workshopemployee',
    title: '车间员工',
    description: '管理各车间的员工名单、岗位与主管。',
    source: '员工来自行政生产部，也可直接添加不用企业微信的人。'
  },
  {
    kind: 'crafts',
    permission: 'workshop_config.view_craft',
    title: '工艺信息',
    description: '维护厂内、厂外工艺及其车间归属，作为工序的上游配置。',
    source: '工作簿来源 11 条（厂内 6、厂外 5）'
  },
  {
    kind: 'operations',
    permission: 'workshop_config.view_operation',
    title: '工序信息',
    description: '按工艺查看和维护方案名称、工序名称。',
    source: '工作簿来源 947 条（正式导入尚有阻断项）'
  }
];
