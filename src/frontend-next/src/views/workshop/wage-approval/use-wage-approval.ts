import { computed, ref } from 'vue';
import { useRoute } from 'vue-router';
import { ElMessageBox } from 'element-plus';
import { markNotificationRead } from '@/api/notifications';
import { approveWageScheme, fetchWageScheme, returnWageScheme } from '@/api/workshopReporting';
import type { Versioned, WageScheme } from '@/types/workshopReporting';
import { wageActionError, wageStatusText } from '../wage-list/scheme-display';

/** 从企业微信通知点进来，看完直接批准或退回；厂长和总经理共用 */
export function useWageApproval() {
  const route = useRoute();
  const schemeId = String(route.params.schemeId);
  const scheme = ref<WageScheme | null>(null);
  const etag = ref('');
  const loading = ref(true);
  const loadError = ref('');
  const acting = ref<'approve' | 'return' | ''>('');
  const actionError = ref('');
  /** 刚刚办完的事，盖过方案本身的状态 */
  const done = ref('');

  function apply(result: Versioned<WageScheme>) {
    scheme.value = result.data;
    etag.value = result.etag;
  }

  /** 只是消红点，没成不用打扰用户 */
  function readNotice() {
    const { notification } = route.query;
    if (typeof notification === 'string') markNotificationRead(notification).catch(() => undefined);
  }

  async function load() {
    loading.value = true;
    loadError.value = '';
    actionError.value = '';
    try {
      apply(await fetchWageScheme(schemeId));
      readNotice();
    } catch (error) {
      loadError.value = wageActionError(error);
    } finally {
      loading.value = false;
    }
  }

  const canDecide = computed(() => Boolean(scheme.value?.can_decide) && !done.value);
  const result = computed(() => {
    if (done.value) return done.value;
    if (!scheme.value || canDecide.value) return '';
    return `现在不用你审批：${wageStatusText(scheme.value)}。`;
  });

  async function run(name: 'approve' | 'return', action: () => Promise<Versioned<WageScheme>>, text: () => string) {
    if (acting.value) return;
    acting.value = name;
    actionError.value = '';
    try {
      apply(await action());
      done.value = text();
    } catch (error) {
      actionError.value = wageActionError(error);
    } finally {
      acting.value = '';
    }
  }

  const approve = () =>
    run(
      'approve',
      () => approveWageScheme(schemeId, etag.value),
      () => (scheme.value?.status === 'APPROVED' ? '已批准，工价今天开始生效。' : '已批准，接下来等总经理批准。')
    );

  async function returnBack() {
    try {
      const { value } = await ElMessageBox.prompt('写一句原因，车间改完会重新提交。', '退回工价', {
        inputPattern: /\S{2,}/,
        inputErrorMessage: '至少写 2 个字。',
        confirmButtonText: '退回',
        cancelButtonText: '取消'
      });
      await run(
        'return',
        () => returnWageScheme(schemeId, etag.value, value),
        () => '已退回，车间会收到通知。'
      );
    } catch {
      // 用户取消
    }
  }

  return { scheme, loading, loadError, load, acting, actionError, canDecide, result, approve, returnBack };
}
