import { computed, nextTick, reactive, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  createBizOrder,
  fetchBizOptions,
  fetchBizOrder,
  fetchBizOrderCopy,
  fetchContractPreview,
  generateBizContract,
  newSubmitKey,
  updateBizOrder
} from '@/api/businessPurchasing';
import { onPageReturn } from '@/composables/usePageActive';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { formatDate } from '@/utils/format';
import { createPageTab } from '@/utils/pageTabs';
import { usePageTabsStore } from '@/stores/pageTabs';
import type {
  BizOptions,
  BizSupplier,
  OrderContent,
  OrderDetail,
  TemplateContent,
  Versioned
} from '@/types/businessPurchasing';
import { bizError, isConflict, isStale, useBizAccess } from '../shared/biz-access';
import { openAfterLoad } from '../shared/open-after-load';
import { uploading } from '../shared/uploads';
import type { DeliveryReading } from './delivery-text';
import { missingBlanks } from './missing';
import {
  fillPacking,
  fromContent,
  isBlank,
  newBatch,
  newDraft,
  orderTotals,
  toPayload,
  wrongCount
} from './order-model';
import type { Draft } from './order-model';
import { readPayment, writePayment } from './payment-model';
import type { Payment } from './payment-model';

export function useOrderEdit() {
  const route = useRoute();
  const router = useRouter();
  const orderId = ref(typeof route.params.orderId === 'string' ? route.params.orderId : '');
  const copyFrom = typeof route.params.sourceId === 'string' ? route.params.sourceId : '';
  const tabs = usePageTabsStore();
  const tabId = createPageTab(route)?.id;

  const loading = ref(true);
  const loadError = ref('');
  const busy = ref<'' | 'save' | 'preview' | 'generate'>('');
  const saveError = ref('');
  const problems = ref<OrderDetail['problems']>([]);
  const etag = ref('');
  /** 服务器上的这张单；新建还没存过的是空的 */
  const detail = ref<OrderDetail>();
  const readonly = computed(() => Boolean(detail.value && !detail.value.allowed_actions.includes('edit')));
  const templateOutdated = ref(false);
  /** 这张单子用的那一版条款，不一定是最新的 */
  const template = ref<TemplateContent>();
  const options = ref<BizOptions>();
  const draft = ref<Draft>();
  const previewUrl = ref('');
  let submitKey = newSubmitKey();
  let created = false;

  const ready = computed(() => Boolean(draft.value) && !loading.value);
  const { markSaved } = useUnsavedChanges(
    () => draft.value,
    () => ready.value
  );
  const clean = ref('');
  /** 改了还没保存 */
  const dirty = computed(() => Boolean(clean.value) && JSON.stringify(draft.value) !== clean.value);
  /** 读完、存完都记一次，用来判断切回来时能不能直接换成最新的 */
  async function settleDraft() {
    await nextTick();
    clean.value = JSON.stringify(draft.value);
    markSaved();
  }

  const totals = computed(() => orderTotals(draft.value ?? { products: [] }));
  /** 定金按比例填还是按金额填记在这里，总价变了跟着算，再写回单子 */
  const payment = ref<Payment>({ timing: '', percent: null, amount: null });
  watch([payment, () => totals.value.amount], () => {
    if (draft.value) Object.assign(draft.value, writePayment(payment.value, totals.value.amount));
  });
  const choosesSupplier = useBizAccess()('follow_bizorder');
  /** 业务员填好交给采购；采购选好供应商才出合同 */
  const handsOver = computed(() => !choosesSupplier && !draft.value?.supplier);
  const missing = computed(() => (draft.value ? missingBlanks(draft.value, choosesSupplier) : []));

  function show({ template: used, ...content }: OrderContent) {
    template.value = used ?? undefined;
    draft.value = reactive(fromContent(content));
    payment.value = readPayment(draft.value, orderTotals(draft.value).amount);
    templateOutdated.value = content.template_outdated;
  }

  function take({ data, etag: version }: Versioned<OrderDetail>) {
    detail.value = data;
    etag.value = version;
  }

  /** 左边办了一件事（传合同、审核、付款……）：合同没在改就换成最新的，正在改的留着 */
  async function accept(result: Versioned<OrderDetail>) {
    const editing = dirty.value;
    take(result);
    if (editing) return;
    show(result.data);
    await settleDraft();
  }

  async function discard() {
    if (!detail.value) return;
    saveError.value = '';
    problems.value = [];
    show(detail.value);
    await settleDraft();
  }

  /** quiet：切回来时悄悄换成最新的，不闪一下 */
  async function load(quiet = false) {
    loading.value = !quiet;
    loadError.value = '';
    try {
      options.value = await fetchBizOptions();
      if (orderId.value) {
        const found = await fetchBizOrder(orderId.value);
        take(found);
        show(found.data);
        const next = openAfterLoad.get(orderId.value);
        openAfterLoad.delete(orderId.value);
        if (next === 'check') problems.value = found.data.problems;
        if (next === 'preview') openPreview(orderId.value);
      } else if (copyFrom) {
        show(await fetchBizOrderCopy(copyFrom));
        if (draft.value) draft.value.signed_on = formatDate(new Date().toISOString());
      } else {
        template.value = options.value.template?.content;
        draft.value = reactive(newDraft(options.value, formatDate(new Date().toISOString())));
      }
    } catch (error) {
      loadError.value = bizError(error, '订单加载失败，请重试。');
    } finally {
      loading.value = false;
    }
    if (draft.value) await settleDraft();
  }

  /** 存成功返回最新的单子；存不了的把原因留在页面上，填的内容不动 */
  async function persist(): Promise<OrderDetail | null> {
    if (!draft.value) return null;
    saveError.value = '';
    if (uploading.value) {
      saveError.value = '图片还在上传，传完再保存。';
      return null;
    }
    if (isBlank(draft.value)) {
      saveError.value = '还没填内容。先填合同编号、供货单位或品名，再保存。';
      return null;
    }
    const wrong = wrongCount(draft.value);
    if (wrong) {
      saveError.value = `有 ${wrong} 格填的不是数字，已经标红，请先改好。`;
      return null;
    }
    try {
      const body = toPayload(draft.value);
      const saved = orderId.value
        ? await updateBizOrder(orderId.value, body, etag.value)
        : await createBizOrder(body, submitKey);
      created = !orderId.value;
      orderId.value = saved.data.id;
      take(saved);
      problems.value = saved.data.problems;
      show(saved.data);
      await settleDraft();
      return saved.data;
    } catch (error) {
      // 超时可能已经存上了，用原来的编号再存一次不会多出一张；内容改过后端会说冲突，这时才换编号
      if (isConflict(error)) submitKey = newSubmitKey();
      saveError.value = isStale(error)
        ? '别人刚改过这张订单。你填的内容还在页面上，请先记下来，再刷新页面重新改。'
        : bizError(error, '保存失败，请重试。');
      return null;
    }
  }

  async function run(name: 'save' | 'preview' | 'generate', action: () => Promise<void>) {
    if (busy.value) return;
    busy.value = name;
    try {
      await action();
    } catch (error) {
      saveError.value = bizError(error, '操作失败，请重试。');
    } finally {
      busy.value = '';
    }
  }

  /** 去别的页面，并关掉现在这个页签，免得留着一份旧内容 */
  async function openSaved() {
    await router.replace({ name: 'biz-order-detail', params: { orderId: orderId.value } });
    if (!tabId) return;
    tabs.removeTab(tabId);
    tabs.persist();
  }

  /** 新单第一次存完，换到这张单子自己的地址 */
  async function settle(open?: 'preview' | 'check') {
    if (!created) return false;
    created = false;
    if (open) openAfterLoad.set(orderId.value, open);
    await openSaved();
    return true;
  }

  const save = () =>
    run('save', async () => {
      const saved = await persist();
      problems.value = [];
      if (!saved) return;
      ElMessage.success('订单已保存。');
      await settle();
    });

  function closePreview() {
    if (previewUrl.value) URL.revokeObjectURL(previewUrl.value);
    previewUrl.value = '';
  }

  async function openPreview(id: string) {
    try {
      const { blob } = await fetchContractPreview(id);
      closePreview();
      previewUrl.value = URL.createObjectURL(blob);
    } catch (error) {
      saveError.value = bizError(error, '预览打不开，请重试。');
    }
  }

  const preview = () =>
    run('preview', async () => {
      const saved = await persist();
      problems.value = [];
      if (saved && !(await settle('preview'))) await openPreview(saved.id);
    });

  const handOver = () =>
    run('generate', async () => {
      const saved = await persist();
      if (!saved) return;
      ElMessage.success(`已交给${saved.people.purchaser?.name ?? '采购'}。`);
      await settle();
    });

  const generate = () =>
    run('generate', async () => {
      const saved = detail.value && !dirty.value ? detail.value : await persist();
      if (!saved) return;
      problems.value = saved.problems;
      if (saved.problems.length) {
        await settle('check');
        return;
      }
      if (saved.duplicate_count) {
        const agreed = await ElMessageBox.confirm(
          `订单号 ${saved.order_no} 和这家供应商已经有 ${saved.duplicate_count} 张订单，还要再出一份合同吗？`,
          '订单号重复',
          { confirmButtonText: '继续生成', cancelButtonText: '先不生成', type: 'warning' }
        ).catch(() => false);
        if (!agreed) {
          await settle();
          return;
        }
      }
      await accept(await generateBizContract(saved.id, etag.value));
      ElMessage.success('合同已生成。');
      await settle();
    });

  /** 切回来时没有没存的内容，就读一遍最新的，免得拿旧的去存 */
  onPageReturn(() => {
    if (orderId.value && !busy.value && !dirty.value) load(true);
  });

  function applyDelivery(reading: DeliveryReading) {
    const form = draft.value;
    if (!form) return;
    form.delivery_kind = reading.kind;
    form.delivery_on = reading.on;
    form.delivery_days = reading.days;
    form.delivery_text = reading.text;
    if (reading.kind !== 'AFTER_READY') form.delivery_ready_on = null;
    if (reading.kind === 'BATCHES') {
      while (form.batches.length < reading.count) form.batches.push(newBatch());
      form.batches.splice(reading.count);
    } else form.batches = [];
  }

  /** 换成现在用的条款，改过的地方也会换掉 */
  function useCurrentTemplate() {
    const current = options.value?.template;
    if (!current || !draft.value) return;
    template.value = current.content;
    draft.value.template_version = current.id;
    const chosen = draft.value.clauses.find(row => row.fill)?.fill;
    draft.value.clauses = fillPacking(current.content.clauses, options.value?.phrases ?? [], chosen);
    templateOutdated.value = false;
  }

  function addSupplier(supplier: BizSupplier) {
    const { id, full_name, short_name, is_disabled } = supplier;
    options.value?.suppliers.push({ id, full_name, short_name, is_disabled, pinyin: '' });
    if (draft.value) draft.value.supplier = id;
  }

  return {
    orderId,
    copyFrom,
    loading,
    loadError,
    busy,
    saveError,
    problems,
    detail,
    etag,
    readonly,
    dirty,
    accept,
    discard,
    templateOutdated,
    template,
    options,
    draft,
    totals,
    payment,
    missing,
    handsOver,
    handOver,
    applyDelivery,
    previewUrl,
    load,
    save,
    preview,
    generate,
    closePreview,
    useCurrentTemplate,
    addSupplier
  };
}
