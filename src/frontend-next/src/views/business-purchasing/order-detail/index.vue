<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { changeBizOrder, fetchBizOrder, fetchContractFile, generateBizContract } from '@/api/businessPurchasing';
import { onPageReturn } from '@/composables/usePageActive';
import { downloadBlob } from '@/utils/download';
import { formatAmount, formatDate } from '@/utils/format';
import { createPageTab } from '@/utils/pageTabs';
import { usePageTabsStore } from '@/stores/pageTabs';
import type { OrderAction, OrderDetail, Versioned } from '@/types/businessPurchasing';
import DetailHeader from '@/components/page/detail-header.vue';
import PageState from '@/components/page/page-state.vue';
import { bizError, isStale, useBizAccess } from '../shared/biz-access';
import { removeOrder } from '../shared/delete';
import FilePicker from '../shared/file-picker.vue';
import { stageTone } from '../shared/order-status';
import { openAfterLoad } from '../shared/open-after-load';
import ContractPaper from './modules/contract-paper.vue';
import FlowSlip from './modules/flow-slip.vue';
import OrderProgress from './modules/order-progress.vue';

const route = useRoute();
const router = useRouter();
const access = useBizAccess();
const tabs = usePageTabsStore();
const tabId = createPageTab(route)?.id;
const orderId = String(route.params.orderId);
const order = ref<OrderDetail>();
const etag = ref('');
const loading = ref(true);
const loadError = ref('');
const busy = ref('');

const can = (action: OrderAction) => order.value?.allowed_actions.includes(action) ?? false;
const menu = computed(() =>
  (
    [
      { key: 'complete', label: '完成订单' },
      { key: 'reopen', label: '重新打开' },
      { key: 'cancel', label: '取消订单' }
    ] as const
  ).filter(item => can(item.key))
);
const facts = computed(() => {
  const data = order.value;
  if (!data) return [];
  return [
    { label: '总金额', value: formatAmount(data.totals.amount, '¥') },
    { label: '供应商', value: data.row.supplier_name || '还没选' },
    { label: '交期', value: formatDate(data.row.delivery_on) },
    { label: '付款方式', value: data.payment_term === 'OTHER' ? data.payment_text : data.row.payment_label || '—' },
    ...(data.status_reason ? [{ label: '原因', value: data.status_reason }] : [])
  ];
});
/** 写给自己看的，不印在合同上 */
const inside = computed(() => {
  const data = order.value;
  if (!data) return [];
  return [
    { label: '备注', value: data.internal_note },
    { label: '改过的条款', value: data.changed_clauses.join('、') },
    ...data.products.map(row => ({ label: `${row.name || '产品'}内部备注`, value: row.internal_note }))
  ].filter(row => row.value);
});

function show(result: Versioned<OrderDetail>) {
  order.value = result.data;
  etag.value = result.etag;
}

async function load() {
  loadError.value = '';
  try {
    show(await fetchBizOrder(orderId));
  } catch (error) {
    loadError.value = bizError(error, '订单加载失败，请重试。');
  } finally {
    loading.value = false;
  }
}

async function run(name: string, action: () => Promise<void>) {
  if (busy.value) return;
  busy.value = name;
  try {
    await action();
  } catch (error) {
    if (isStale(error)) {
      await reload();
    } else ElMessage.error(bizError(error, '操作失败，请重试。'));
  } finally {
    busy.value = '';
  }
}

const generate = () =>
  run('generate', async () => {
    if (order.value?.problems.length) {
      openAfterLoad.set(orderId, 'check');
      await router.push({ name: 'biz-order-edit', params: { orderId } });
      return;
    }
    show(await generateBizContract(orderId, etag.value));
    ElMessage.success('合同已生成。');
  });

const download = (version: number, kind: 'pdf' | 'xlsx') =>
  run(`${kind}${version}`, async () => {
    const { blob, filename } = await fetchContractFile(orderId, version, kind);
    downloadBlob(blob, filename ?? `合同.${kind}`);
  });

const finishText = computed(() => {
  const left = order.value?.unfinished ?? [];
  const tail = '完成后不能再改，需要改时可以重新打开。';
  return left.length ? `${left.join('；')}。还要完成吗？${tail}` : tail;
});

/** 删完回列表，把这个已经没有的页签关掉 */
async function leave() {
  await router.replace({ name: 'biz-orders' });
  if (!tabId) return;
  tabs.removeTab(tabId);
  tabs.persist();
}
async function remove() {
  if (await removeOrder(orderId)) await leave();
}

async function choose(key: 'complete' | 'reopen' | 'cancel') {
  const title = menu.value.find(item => item.key === key)?.label ?? '';
  const needsReason = key === 'cancel' || key === 'reopen';
  const answer = needsReason
    ? await ElMessageBox.prompt('原因', title, {
        inputValidator: value => Boolean(value?.trim()) || '请填写原因。',
        confirmButtonText: title,
        cancelButtonText: '返回'
      }).catch(() => null)
    : await ElMessageBox.confirm(finishText.value, title, {
        confirmButtonText: title,
        cancelButtonText: '返回'
      }).catch(() => null);
  if (!answer) return;
  await run(key, async () => {
    const reason = String((answer as { value?: string }).value ?? '');
    show(await changeBizOrder(orderId, key, { reason, etag: etag.value }));
  });
}

const editOrder = () => router.push({ name: 'biz-order-edit', params: { orderId } });
async function reload() {
  ElMessage.warning('别人刚改过这张订单，已经刷新，请看过再操作。');
  await load();
}

onMounted(load);
onPageReturn(load);
</script>

<template>
  <PageState :loading="loading" :error="loadError" error-title="订单加载失败" @retry="load">
    <section v-if="order" class="h-full flex-col gap-12px overflow-auto" aria-label="订单详情">
      <DetailHeader
        :title="order.order_no || '未填订单号'"
        :status="
          order.row.historic
            ? { label: '旧合同', tone: 'neutral' }
            : { label: order.row.stage_label, tone: stageTone[order.row.stage] }
        "
        :facts="facts"
      >
        <template #actions>
          <ElButton v-if="access('change_bizorder')" type="danger" plain @click="remove">删除</ElButton>
          <ElDropdown v-if="menu.length" trigger="click" @command="choose">
            <ElButton>更多</ElButton>
            <template #dropdown>
              <ElDropdownMenu>
                <ElDropdownItem v-for="item in menu" :key="item.key" :command="item.key">
                  {{ item.label }}
                </ElDropdownItem>
              </ElDropdownMenu>
            </template>
          </ElDropdown>
          <ElButton
            v-if="access('change_bizorder')"
            @click="router.push({ name: 'biz-order-copy-create', params: { sourceId: order.id } })"
          >
            复制
          </ElButton>
          <ElButton v-if="can('edit')" @click="editOrder">修改</ElButton>
        </template>
      </DetailHeader>

      <div class="desk" :class="{ 'is-old': order.row.historic }">
        <div class="min-w-0">
          <ContractPaper :order="order" />
          <section v-if="inside.length || order.attachments.length" class="inside" aria-label="不印在合同上的">
            <h2 class="font-600">不印在合同上</h2>
            <dl>
              <template v-for="row in inside" :key="row.label">
                <dt>{{ row.label }}</dt>
                <dd class="whitespace-pre-wrap">{{ row.value }}</dd>
              </template>
              <template v-if="order.attachments.length">
                <dt>附件</dt>
                <dd><FilePicker :model-value="order.attachments" label="附件" readonly /></dd>
              </template>
            </dl>
          </section>
        </div>
        <aside v-if="!order.row.historic" class="slip-paper" aria-label="流转单">
          <FlowSlip
            v-if="!order.imported_from"
            :order="order"
            :etag="etag"
            :busy="busy"
            @changed="show"
            @stale="reload"
            @supplier="editOrder"
            @generate="generate"
            @download="download"
          />
          <OrderProgress v-if="order.status !== 'DRAFT'" :order="order" @changed="show" />
        </aside>
      </div>
    </section>
  </PageState>
</template>

<style scoped lang="scss">
// 左边是合同，右边别着流转单；窗口窄了流转单放到上面，先看到轮到谁
.desk {
  display: grid;
  align-items: start;
  gap: 12px;
  grid-template-columns: minmax(0, 1fr) 380px;

  &.is-old {
    grid-template-columns: minmax(0, 1fr);
  }
}

.slip-paper {
  // 往下看条款时流转单不走，按钮一直在
  position: sticky;
  top: 0;
  border: 1px solid var(--erp-color-border-strong);
  background: var(--erp-color-surface);
}

.inside {
  padding: 16px 2px 8px;

  dl {
    display: grid;
    gap: 6px 12px;
    grid-template-columns: max-content minmax(0, 1fr);
    margin-top: 8px;
  }

  dt {
    color: var(--erp-color-text-secondary);
  }
}

@media (max-width: 1280px) {
  .desk {
    grid-template-columns: minmax(0, 1fr);
  }

  .slip-paper {
    position: static;
    order: -1;
  }
}
</style>
