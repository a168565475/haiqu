import { ElNotification } from 'element-plus';
import { isHalfFilled } from '@/hooks/use-unsaved-changes';
import { usePageTabsStore } from '@/stores/pageTabs';
import { layers } from '@/theme/layers';
import type { AssistantRecord } from '@/types/assistant';

interface RecordPages {
  /** 单据自己的页面：路由名和放编号的参数名 */
  details: Record<string, string>;
  /** 会显示这类单据的列表和看板 */
  lists: readonly string[];
}

/** 办完一件事后，哪些开着的页面要重新取数；每种单据登记一条 */
const pages: Record<string, RecordPages> = {
  PRODUCTION_TASK: {
    details: { 'production-task-detail': 'taskId', 'production-task-edit': 'taskId' },
    lists: [
      'home',
      'production-tasks',
      'production-overview',
      'production-workbench',
      'workshop-workbench',
      'workshop-scheduling',
      'workshop-metalworking-plan',
      'workshop-cutting-plan',
      'workshop-sewing-plan',
      'workshop-assembly-plan'
    ]
  },
  OUTSOURCING: {
    details: { 'workshop-outsourcing-tube-detail': 'id', 'warehouse-outsourcing-tube-detail': 'id' },
    lists: ['workshop-outsourcing', 'warehouse-outsourcing', 'workshop-scheduling', 'production-overview']
  },
  WAGE_SCHEME: {
    details: { 'wage-scheme-detail': 'schemeId', 'wage-approval': 'schemeId' },
    lists: ['wage-schemes', 'production-overview', 'workshop-scheduling']
  },
  PUNCH_REPORT: {
    details: {},
    lists: [
      'work-report-days',
      'workshop-daily-report',
      'workshop-metalworking-plan',
      'workshop-cutting-plan',
      'workshop-sewing-plan',
      'workshop-assembly-plan'
    ]
  },
  FACTORY_WORK: { details: { 'factory-work-detail': 'id' }, lists: ['factory-work'] },
  LEAD_COMPANY: { details: {}, lists: ['outreach-companies', 'outreach-workbench'] },
  LEAD_LETTERS: {
    details: { 'outreach-sequence-review': 'id' },
    lists: ['outreach-sequences', 'outreach-outbound', 'outreach-companies', 'outreach-workbench']
  },
  LEAD_SEARCH: { details: {}, lists: ['outreach-search'] }
};

/** 页签的身份里带着路由名和参数，见 utils/pageTabs 的 createPageTab */
function identityOf(tabId: string): { name: string; params: Record<string, string> } {
  const [name, params] = JSON.parse(tabId) as [string, [string, string][]];
  return { name, params: Object.fromEntries(params) };
}

/** 让开着这些单据的页签重新取数。填了一半的不强刷，只提示，点了才刷 */
export function useRecordRefresh() {
  const store = usePageTabsStore();

  function reload(tabId: string) {
    const tab = store.tabs.find(item => item.id === tabId);
    if (tab) tab.entryVersion = (tab.entryVersion ?? 0) + 1;
  }

  function askFirst(tabId: string, title: string) {
    const notice = ElNotification({
      title: `${title} 刚被更新`,
      message: '你正在填的内容还没保存。点这里刷新，没保存的会丢掉。',
      type: 'warning',
      duration: 0,
      // 聊天窗开着时才会弹，不能被它盖住
      zIndex: layers.guide,
      onClick: () => {
        notice.close();
        reload(tabId);
      }
    });
  }

  return (records: AssistantRecord[]) => {
    for (const tab of [...store.tabs]) {
      const { name, params } = identityOf(tab.id);
      const hit = records.find(record => {
        const rule = pages[record.type];
        if (!rule) return false;
        const param = rule.details[name];
        return param ? params[param] === record.id : rule.lists.includes(name);
      });
      if (hit && isHalfFilled(tab.id)) askFirst(tab.id, hit.title);
      else if (hit) reload(tab.id);
    }
  };
}
