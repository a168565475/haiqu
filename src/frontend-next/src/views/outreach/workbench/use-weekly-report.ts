import { computed, ref, watch } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchWeeklyReport, generateWeeklyReport, outreachErrorMessage } from '@/api/outreach';
import type { WeeklyReportPage, WeeklyStats } from '@/types/outreach';

const percent = (part: number, whole: number, digits = 0) =>
  whole ? `${((part / whole) * 100).toFixed(digits)}%` : '';

export function weeklyKpis(totals: WeeklyStats['totals']) {
  const { sent, first, bounces, hot } = totals;
  const replyRate = percent(totals.replies, first, 1);
  return [
    { label: '发出', value: sent, note: `新开发 ${first} · 跟进 ${totals.followups}` },
    { label: '打开', value: totals.opened, note: percent(totals.opened, totals.open_tracked) },
    { label: '客户回信', value: totals.replies, note: replyRate && `回信率 ${replyRate}` },
    {
      label: '有兴趣 / 提问',
      value: hot,
      note: `有兴趣 ${totals.interested} · 提问 ${totals.question}`,
      tone: hot > 0 ? 'text-success' : ''
    },
    // 退信率超过 3% 会影响发信邮箱的信誉
    { label: '退信', value: bounces, note: '', tone: sent > 0 && bounces / sent > 0.03 ? 'text-danger' : '' },
    { label: '退订 / 投诉', value: totals.unsubscribes, note: '' },
    { label: '新客户', value: totals.new_companies, note: `A/B ${totals.new_ab} · 搜索 ${totals.searches} 次` },
    { label: 'AI 花费', value: `$${totals.ai_cost_usd.toFixed(2)}`, note: '' }
  ];
}

export function weekLabel(start: string) {
  const end = new Date(`${start}T00:00:00`);
  end.setDate(end.getDate() + 6);
  return `${start.slice(5).replace('-', '/')} – ${end.getMonth() + 1}/${end.getDate()}`;
}

/** 每周简报窗口：看往期、生成上周 */
export function useWeeklyReport(visible: Ref<boolean>, onGenerated: () => void) {
  const page = ref<WeeklyReportPage | null>(null);
  const week = ref('');
  const loading = ref(false);
  const busy = ref(false);
  const errorText = ref('');

  const report = computed(() => page.value?.report ?? null);
  const weeks = computed(() => {
    if (!page.value) return [];
    const { weeks: saved, last_week: last, can_generate: canGenerate } = page.value;
    return last && canGenerate && !saved.includes(last) ? [last, ...saved] : saved;
  });

  async function load(value = '') {
    loading.value = true;
    errorText.value = '';
    try {
      page.value = await fetchWeeklyReport(value);
      week.value = page.value.report?.week_start || value || page.value.last_week;
    } catch (error) {
      errorText.value = outreachErrorMessage(error);
    } finally {
      loading.value = false;
    }
  }

  async function pick(value: string) {
    if (page.value?.weeks.includes(value)) await load(value);
    else if (page.value) page.value = { ...page.value, report: null };
  }

  async function generate() {
    busy.value = true;
    errorText.value = '';
    try {
      await generateWeeklyReport(week.value);
      await load(week.value);
      ElMessage.success('简报已生成');
      onGenerated();
    } catch (error) {
      errorText.value = outreachErrorMessage(error);
    } finally {
      busy.value = false;
    }
  }

  watch(
    visible,
    open => {
      if (open) load();
    },
    { immediate: true }
  );

  return { page, week, weeks, loading, busy, errorText, report, load, pick, generate };
}
