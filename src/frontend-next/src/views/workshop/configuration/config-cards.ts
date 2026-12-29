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
    title: '工价方案和工序',
    description: '一个方案里的工序、单价和次数，一张表填完。',
    source: '新建工价时选用，工价自动带出。'
  }
];
