import { computed, reactive, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import {
  fetchPackagingPurchaseOptions,
  fetchPackagingPurchasePage,
  fetchPackagingPurchaseSourcePage,
  preparePackagingPurchasePage
} from '@/api/purchaseGroups';
import { apiErrorMessage } from '@/utils/api-error';
import { createClientUuid } from '@/utils/clientUuid';
import { compactDecimal } from '@/utils/compactDecimal';
import type { PurchaseBatchType } from '@/types/purchaseOrder';
import type {
  PackagingPurchaseOptions,
  PackagingPurchaseSource,
  PackagingPurchaseSourcesPage,
  PurchaseGroup,
  PurchaseGroupProgressLine
} from '@/types/purchaseGroup';
import type { PackagingLine } from '../packagingPurchaseRows';
import { scaledProduct } from '../purchaseAmounts';
import { canFillFirstPurchaseBatch } from '../purchaseGroupDisplay';
import { availableLines, positive } from './packaging-lines';

export interface PackagingPage {
  groups: PurchaseGroup[];
  etag: string;
}

interface PageHooks {
  canPurchase: () => boolean;
  /** 换了一批采购，之前没提交的填写都不要了 */
  onReset: () => void;
  /** 明细已更新，按任务分批的临时输入作废 */
  onMerge: () => void;
}

/** 选任务、读取采购单、刷新时保留已填内容 */
export function usePackagingPage({ canPurchase, onReset, onMerge }: PageHooks) {
  const route = useRoute();
  const router = useRouter();

  const groups = ref<PurchaseGroup[]>([]);
  const sources = ref<PackagingPurchaseSource[]>([]);
  const unavailableProducts = ref<PackagingPurchaseSourcesPage['unavailable_products']>([]);
  const options = ref<PackagingPurchaseOptions | null>(null);
  /** 每条采购单明细填写的内容，按明细 ID 保存 */
  const inputs = reactive(new Map<string, PackagingLine>());
  /** 本次填写的会话号：写在地址栏，刷新后接着填，重复提交时后端据此识别 */
  const sessionId = ref('');
  const etag = ref('');
  const batchType = ref<PurchaseBatchType>('NORMAL');
  const busy = ref(false);
  const pendingTaskIds = ref<string[] | null>(null);
  const error = ref('');
  let requestVersion = 0;

  const sourcesByTask = computed(() => {
    const tasks = new Map<string, PackagingPurchaseSource[]>();
    for (const source of sources.value) {
      if (!source.existing_purchase_group_id) {
        tasks.set(source.production_task_id, [...(tasks.get(source.production_task_id) ?? []), source]);
      }
    }
    return tasks;
  });
  const openGroups = computed(() => [
    ...(options.value?.unstarted_purchase_groups ?? []),
    ...(options.value?.partially_filled_purchase_groups ?? [])
  ]);
  const taskOptions = computed(() => {
    const tasks = new Map([...sourcesByTask.value].map(([id, list]) => [id, list[0].task_number]));
    for (const group of openGroups.value) tasks.set(group.production_task_id, group.task_number);
    for (const group of groups.value) tasks.set(group.production_task_id, group.production_task_number_snapshot);
    return [...tasks].map(([id, number]) => ({ id, number }));
  });
  const selectedTasks = computed(() => [...new Set(groups.value.map(group => group.production_task_id))]);
  const groupIds = computed(() => groups.value.map(group => group.id));
  const confirmed = computed(() =>
    groups.value.some(group =>
      group.batches.some(batch => batch.batch_session_id === sessionId.value && batch.status !== 'DRAFT')
    )
  );
  const canEdit = computed(() => Boolean(etag.value) && !busy.value && !confirmed.value);
  /** 已保存供应商草稿的任务不能从本批去掉 */
  const lockedTasks = computed(
    () =>
      new Set(
        groups.value.filter(group => group.batch_page?.draft_orders?.length).map(group => group.production_task_id)
      )
  );

  function queryIds() {
    return [...new Set([route.query.group_ids].flat().filter((value): value is string => typeof value === 'string'))];
  }

  /** 按最新需求更新可选任务：没开始的、部分采购的，办完的移出 */
  function updateTaskOptions(updated: PurchaseGroup[]) {
    if (!options.value) return;
    const unstarted = new Map(options.value.unstarted_purchase_groups?.map(group => [group.id, group]));
    const partial = new Map(options.value.partially_filled_purchase_groups?.map(group => [group.id, group]));
    for (const group of updated) {
      const option = {
        id: group.id,
        production_task_id: group.production_task_id,
        task_number: group.production_task_number_snapshot
      };
      const open = !group.manual_completed_at && !group.combined_into_group_id && group.progress.status !== 'UNKNOWN';
      unstarted.delete(group.id);
      partial.delete(group.id);
      if (canFillFirstPurchaseBatch(group, true)) unstarted.set(group.id, option);
      else if (
        open &&
        group.batches.length &&
        availableLines(group).some(line => positive(line.remaining_purchase_quantity ?? ''))
      ) {
        partial.set(group.id, option);
      }
    }
    options.value.unstarted_purchase_groups = [...unstarted.values()];
    options.value.partially_filled_purchase_groups = [...partial.values()];
  }

  /** 已填内容保留；没改过的数量、或超过新余量的数量，跟着余量变 */
  function refreshLine(line: PackagingLine, source: PurchaseGroupProgressLine) {
    const oldRemaining = compactDecimal(line.source.remaining_purchase_quantity, '');
    const remaining = compactDecimal(source.remaining_purchase_quantity, '');
    const entered = scaledProduct(line.actual_purchase_quantity, '1');
    const limit = scaledProduct(remaining, '1');
    const exceeds = entered !== null && limit !== null && entered > limit;
    if (remaining !== oldRemaining && (line.actual_purchase_quantity === oldRemaining || exceeds)) {
      line.actual_purchase_quantity = remaining;
    }
    line.source = source;
  }

  function newLine(group: PurchaseGroup, source: PurchaseGroupProgressLine, previous?: PackagingLine): PackagingLine {
    const snapshot = source.source_snapshot;
    return {
      purchase_group_line_id: source.id,
      group_id: group.id,
      task_id: group.production_task_id,
      task_number: group.production_task_number_snapshot,
      source,
      material_name: snapshot.part_name_snapshot || snapshot.material_snapshot || snapshot.raw_material_snapshot,
      supplier_id: previous?.supplier_id ?? null,
      delivery_date: previous?.delivery_date ?? '',
      actual_purchase_quantity: compactDecimal(source.remaining_purchase_quantity, ''),
      unit_price: '',
      whole_order: previous?.whole_order ?? false,
      whole_total: ''
    };
  }

  /** submitted 是刚提交的明细，要按新余量重新开始填 */
  function mergePage(page: PackagingPage, submitted: string[] = []) {
    updateTaskOptions(page.groups);
    for (const group of page.groups) {
      for (const source of availableLines(group)) {
        const previous = inputs.get(source.id);
        if (previous && !submitted.includes(source.id)) refreshLine(previous, source);
        else inputs.set(source.id, newLine(group, source, previous));
      }
    }
    onMerge();
    groups.value = page.groups;
    etag.value = page.etag;
  }

  function resetPage() {
    groups.value = [];
    inputs.clear();
    etag.value = '';
    batchType.value = 'NORMAL';
    onReset();
  }

  async function loadPage(preserveInputs = false) {
    if (!canPurchase()) return;
    requestVersion += 1;
    const version = requestVersion;
    pendingTaskIds.value = null;
    const requestedGroups = queryIds();
    const { batch_session_id: querySession, production_task_id: queryTask } = route.query;
    const existingSession = typeof querySession === 'string' ? querySession : '';
    const fromNotice = typeof queryTask === 'string' ? queryTask : '';
    sessionId.value = existingSession || createClientUuid();
    if (!preserveInputs) resetPage();
    error.value = '';
    busy.value = true;
    try {
      const restoring =
        requestedGroups.length > 0 || (route.name === 'packaging-purchase-batch' && Boolean(existingSession));
      const [sourcePage, nextOptions, page] = await Promise.all([
        fetchPackagingPurchaseSourcePage(),
        fetchPackagingPurchaseOptions(),
        restoring ? fetchPackagingPurchasePage(requestedGroups, sessionId.value) : null
      ]);
      if (version !== requestVersion) return;
      sources.value = sourcePage.data;
      unavailableProducts.value = sourcePage.unavailable_products;
      options.value = nextOptions;
      if (page) {
        mergePage(page);
        const draft = page.groups
          .flatMap(group => group.batches)
          .find(batch => batch.batch_session_id === sessionId.value && batch.status === 'DRAFT');
        if (draft && !preserveInputs) batchType.value = draft.batch_type;
      } else if (fromNotice) {
        await openNoticeTask(fromNotice);
      }
    } catch (cause) {
      if (version === requestVersion) {
        error.value = apiErrorMessage(cause, { fallback: '包材采购明细读取失败。' });
      }
    } finally {
      if (version === requestVersion) busy.value = false;
    }
  }

  /** 从任务通知进来时直接带入这张任务单 */
  async function openNoticeTask(taskId: string) {
    const existingGroupIds = [
      ...new Set(
        sources.value.flatMap(source =>
          source.production_task_id === taskId && source.existing_purchase_group_id
            ? [source.existing_purchase_group_id]
            : []
        )
      )
    ];
    if (!existingGroupIds.length && !sourcesByTask.value.has(taskId)) return;
    busy.value = false;
    await changeTasks([taskId], existingGroupIds);
  }

  /** 选中任务对应的已有采购单 */
  function existingGroups(next: string[], addedTasks: Set<string>) {
    return [
      ...sources.value.flatMap(source =>
        addedTasks.has(source.production_task_id) && source.existing_purchase_group_id
          ? [source.existing_purchase_group_id]
          : []
      ),
      ...groups.value.filter(group => next.includes(group.production_task_id)).map(group => group.id),
      ...openGroups.value.filter(group => addedTasks.has(group.production_task_id)).map(group => group.id)
    ];
  }

  async function readTasks(sourcesToPrepare: PackagingPurchaseSource[], keptGroupIds: string[]) {
    if (sourcesToPrepare.length) {
      return preparePackagingPurchasePage(sourcesToPrepare, keptGroupIds, sessionId.value);
    }
    if (keptGroupIds.length) return fetchPackagingPurchasePage(keptGroupIds, sessionId.value);
    return { groups: [], etag: '' };
  }

  async function changeTasks(next: string[], noticeGroupIds: string[] = []) {
    if (busy.value || confirmed.value) return;
    if ([...lockedTasks.value].some(id => !next.includes(id))) {
      ElMessage.warning('已保存供应商草稿的任务需保留在本批。');
      return;
    }
    const addedTasks = new Set(next.filter(id => !selectedTasks.value.includes(id)));
    const keptGroupIds = [...new Set([...noticeGroupIds, ...existingGroups(next, addedTasks)])];
    const sourcesToPrepare = [...addedTasks].flatMap(id => sourcesByTask.value.get(id) ?? []);
    requestVersion += 1;
    const version = requestVersion;
    error.value = '';
    busy.value = true;
    pendingTaskIds.value = next;
    try {
      const page = await readTasks(sourcesToPrepare, keptGroupIds);
      if (version !== requestVersion) return;
      if (sourcesToPrepare.length) {
        const preparedBoms = new Set(sourcesToPrepare.map(source => source.bom_id));
        sources.value = sources.value.filter(source => !preparedBoms.has(source.bom_id));
      }
      mergePage(page);
      await router.replace(
        page.groups.length
          ? {
              name: 'packaging-purchase-batch',
              query: { group_ids: groupIds.value, batch_session_id: sessionId.value }
            }
          : { name: 'packaging-purchase-create', query: {} }
      );
      if (sourcesToPrepare.length) ElMessage.success('包材采购单已就绪。');
    } catch (cause) {
      if (version === requestVersion) {
        error.value = apiErrorMessage(cause, { fallback: '加载所选任务的包材明细失败。' });
      }
    } finally {
      if (version === requestVersion) {
        pendingTaskIds.value = null;
        busy.value = false;
      }
    }
  }

  watch(
    () => route.fullPath,
    () => {
      if (route.name !== 'packaging-purchase-create' && route.name !== 'packaging-purchase-batch') return;
      // 选任务后地址栏会跟着变，内容已经在页面上时不重复读取
      const alreadyDisplayed =
        Boolean(sessionId.value) &&
        route.query.batch_session_id === sessionId.value &&
        queryIds().join(',') === groupIds.value.join(',');
      if (!alreadyDisplayed) loadPage();
    },
    { immediate: true }
  );

  return {
    groups,
    unavailableProducts,
    options,
    inputs,
    sessionId,
    etag,
    batchType,
    busy,
    pendingTaskIds,
    error,
    taskOptions,
    selectedTasks,
    groupIds,
    confirmed,
    canEdit,
    lockedTasks,
    mergePage,
    loadPage,
    changeTasks,
    requestVersion: () => requestVersion
  };
}
