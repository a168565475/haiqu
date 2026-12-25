import { computed, ref } from 'vue';
import { fetchScheduleItems, fetchSchedulePlanCategories } from '@/api/productionScheduling';
import { apiErrorMessage } from '@/utils/api-error';
import type { PlanCategory, ScheduleItem } from '@/types/productionScheduling';
import { workshopPlanTasks } from '../workshopPlanTasks';
import { planTabs } from '../plan-list/plan-config';
import { readWageStatuses } from '../plan-list/plan-wage';
import type { WageStatuses } from '../plan-list/plan-wage';
import { usePendingReceipt } from '../plan-list/use-pending-receipt';
import { guideTopics } from './guide-topics';
import type { GuideTopic } from './guide-topics';

/** 一次列这么多张单，更早的打单号找 */
const PAGE_SIZE = 50;

/** 引导里选任务单：平时只列现在能做的，搜索时全部列出并写明状态 */
export function useGuideTasks(topic: () => GuideTopic, preferred: () => PlanCategory | undefined, initialKeyword = '') {
  const categories = ref<PlanCategory[]>([]);
  const category = ref<PlanCategory>();
  const keyword = ref(initialKeyword);
  const appliedKeyword = ref('');
  const rows = ref<ScheduleItem[]>([]);
  const statuses = ref<WageStatuses>({});
  const loading = ref(false);
  const error = ref('');
  const pending = usePendingReceipt();
  let latest = 0;

  const tabs = computed(() => {
    const { categories: wanted } = guideTopics[topic()];
    return planTabs.filter(
      tab => categories.value.includes(tab.category) && (!wanted || wanted.includes(tab.category))
    );
  });
  const source = computed(() => ({ statuses: statuses.value, category: category.value!, pending }));
  const tasks = computed(() =>
    workshopPlanTasks(rows.value)
      .map(task => ({
        task,
        targets: guideTopics[topic()].targets(task, source.value),
        status: guideTopics[topic()].status(task, source.value)
      }))
      .filter(item => item.targets.length || appliedKeyword.value)
  );

  async function readTasks(isLatest: () => boolean) {
    if (!categories.value.length) {
      categories.value = await fetchSchedulePlanCategories();
      const wanted = preferred();
      category.value = tabs.value.find(tab => tab.category === wanted)?.category ?? tabs.value[0]?.category;
    }
    if (!category.value || !isLatest()) return;
    const search = keyword.value.trim();
    const query = {
      category: category.value,
      page_by: 'task',
      page: 1,
      page_size: PAGE_SIZE,
      search: search || undefined
    };
    const { data } = await fetchScheduleItems(query);
    const wages = await readWageStatuses(data, category.value);
    if (!isLatest()) return;
    appliedKeyword.value = search;
    statuses.value = wages;
    rows.value = data;
  }

  async function load() {
    latest += 1;
    const request = latest;
    const isLatest = () => request === latest;
    loading.value = true;
    error.value = '';
    try {
      await readTasks(isLatest);
    } catch (cause) {
      if (isLatest()) error.value = apiErrorMessage(cause, { fallback: '任务单没有读出来，请重试。' });
    } finally {
      if (isLatest()) loading.value = false;
    }
  }

  function changeCategory(value: PlanCategory) {
    category.value = value;
    rows.value = [];
    return load();
  }

  return { tabs, category, keyword, appliedKeyword, tasks, loading, error, load, changeCategory };
}
