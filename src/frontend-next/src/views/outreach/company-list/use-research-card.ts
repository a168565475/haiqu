import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { ElMessageBox } from 'element-plus';
import { fetchResearchCard, outreachErrorMessage, startResearchCard } from '@/api/outreach';
import type { ResearchCard, ResearchCardPage } from '@/types/outreach';

const POLL_DELAY = 4000;

/** 客户详情里的背调卡：读取、开始、查的时候定时刷新；窗口关掉就停 */
export function useResearchCard(companyId: string) {
  const page = ref<ResearchCardPage | null>(null);
  const loading = ref(false);
  const busy = ref(false);
  const failure = ref('');
  let timer: number | undefined;
  let closed = false;

  const card = computed(() => page.value?.card ?? null);
  const running = computed(() => page.value?.running ?? '');

  function apply(next: ResearchCardPage) {
    if (closed) return;
    page.value = next;
    failure.value = '';
    window.clearTimeout(timer);
    if (next.running) timer = window.setTimeout(load, POLL_DELAY);
  }

  async function load() {
    loading.value = !page.value;
    try {
      apply(await fetchResearchCard(companyId));
    } catch (error) {
      if (!closed) failure.value = outreachErrorMessage(error);
    } finally {
      loading.value = false;
    }
  }

  /** 已经有卡时是重新查，会再花一次搜索费，先确认 */
  async function start() {
    if (card.value) {
      const agreed = await ElMessageBox.confirm('重新查一次会再花搜索费，现在这张会被换掉。', '重新背调', {
        confirmButtonText: '重新背调',
        cancelButtonText: '取消'
      }).catch(() => false);
      if (!agreed) return;
    }
    busy.value = true;
    try {
      apply(await startResearchCard(companyId, Boolean(card.value)));
    } catch (error) {
      failure.value = outreachErrorMessage(error);
    } finally {
      busy.value = false;
    }
  }

  onMounted(load);
  onBeforeUnmount(() => {
    closed = true;
    window.clearTimeout(timer);
  });

  return { page, card, running, loading, busy, failure, load, start };
}

const riskTopics = [
  ['insolvency', '破产停业'],
  ['lawsuits', '诉讼'],
  ['complaints', '欠款投诉']
] as const;

/** 查过、没发现的风险：写“没查到记录”，不能说成没有风险 */
export function emptyRisks({ findings, searched }: ResearchCard) {
  if (findings.some(item => item.kind === 'RISK')) return '';
  const names = riskTopics.filter(([key]) => searched[key]).map(([, label]) => label);
  return names.length ? `${names.join('、')}：没查到记录` : '没查过';
}
