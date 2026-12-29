<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  changeBizOrder,
  deleteBizOrder,
  fetchBizOrder,
  fetchContractFile,
  generateBizContract,
  saveBizOriginal
} from '@/api/businessPurchasing';
import { onPageReturn } from '@/composables/usePageActive';
import { downloadBlob } from '@/utils/download';
import { formatAmount, formatDate, formatDateTime, formatQuantity } from '@/utils/format';
import type { BizFile, OrderAction, OrderDetail, Versioned } from '@/types/businessPurchasing';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import DetailHeader from '@/components/page/detail-header.vue';
import FactList from '@/components/page/fact-list.vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import { ROLES } from '../order-edit/order-model';
import { bizError, isStale, useBizAccess } from '../shared/biz-access';
import { RED_LABELS } from '../shared/emphasis';
import FilePicker from '../shared/file-picker.vue';
import { orderTone } from '../shared/order-status';
import { openAfterLoad } from '../shared/open-after-load';
import RichView from '../shared/rich-view.vue';

const route = useRoute();
const router = useRouter();
const access = useBizAccess();
const orderId = String(route.params.orderId);
const order = ref<OrderDetail>();
const etag = ref('');
const loading = ref(true);
const loadError = ref('');
const busy = ref('');

const can = (action: OrderAction) => order.value?.allowed_actions.includes(action) ?? false;
const latest = computed(() => order.value?.contracts[0]);
const menu = computed(() =>
  (
    [
      { key: 'complete', label: '完成订单' },
      { key: 'reopen', label: '重新打开' },
      { key: 'cancel', label: '取消订单' },
      { key: 'delete', label: '删除草稿' }
    ] as const
  ).filter(item => can(item.key))
);
const facts = computed(() => {
  const data = order.value;
  if (!data) return [];
  return [
    { label: '购货单位', value: data.buyer_name },
    { label: '供应商', value: data.supplier_name },
    { label: '签约日期', value: formatDate(data.signed_on) },
    { label: '交期', value: data.delivery_label },
    { label: '付款方式', value: data.payment_term === 'OTHER' ? data.payment_text : data.row.payment_label },
    { label: '定金', value: formatAmount(data.deposit_amount, '¥') },
    { label: '价格', value: data.taxed ? '含税' : '不含税' },
    { label: '改过的条款', value: data.changed_clauses.join('、') || '没有' },
    { label: '备注', value: data.internal_note }
  ];
});
const people = computed(() => ROLES.map(role => ({ label: role.label, value: order.value?.people[role.key]?.name })));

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
      ElMessage.warning('别人刚改过这张订单，已经刷新，请看过再操作。');
      await load();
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

async function choose(key: 'complete' | 'reopen' | 'cancel' | 'delete') {
  const title = menu.value.find(item => item.key === key)?.label ?? '';
  const needsReason = key === 'cancel' || key === 'reopen';
  const answer = needsReason
    ? await ElMessageBox.prompt('原因', title, {
        inputValidator: value => Boolean(value?.trim()) || '请填写原因。',
        confirmButtonText: title,
        cancelButtonText: '返回'
      }).catch(() => null)
    : await ElMessageBox.confirm(
        key === 'delete' ? '删掉后找不回来。' : '完成后不能再改，需要改时可以重新打开。',
        title,
        {
          confirmButtonText: title,
          cancelButtonText: '返回'
        }
      ).catch(() => null);
  if (!answer) return;
  await run(key, async () => {
    if (key === 'delete') {
      await deleteBizOrder(orderId, etag.value);
      ElMessage.success('草稿已删除。');
      await router.replace({ name: 'biz-orders' });
      return;
    }
    const reason = String((answer as { value?: string }).value ?? '');
    show(await changeBizOrder(orderId, key, { reason, etag: etag.value }));
  });
}

const originalVisible = ref(false);
const original = reactive<{ received_on: string | null; files: BizFile[] }>({ received_on: null, files: [] });

function openOriginal() {
  original.received_on = order.value?.original.received_on ?? formatDate(new Date().toISOString());
  original.files = [];
  originalVisible.value = true;
}

const submitOriginal = (receivedOn: string | null) =>
  run('original', async () => {
    const body = { received_on: receivedOn, file_ids: original.files.map(file => file.id) };
    show(await saveBizOriginal(orderId, body, etag.value));
    originalVisible.value = false;
  });

onMounted(load);
onPageReturn(load);
</script>

<template>
  <PageState :loading="loading" :error="loadError" error-title="订单加载失败" @retry="load">
    <section v-if="order" class="h-full flex-col gap-12px overflow-auto" aria-label="订单详情">
      <DetailHeader
        :title="order.order_no || '未填订单号'"
        :status="{ label: order.status_label, tone: orderTone[order.status] }"
        :facts="[
          { label: '总金额', value: formatAmount(order.totals.amount, '¥') },
          { label: '数量', value: formatQuantity(order.totals.quantity) },
          { label: '交期', value: formatDate(order.row.delivery_on) },
          ...(order.status_reason ? [{ label: '原因', value: order.status_reason }] : [])
        ]"
      >
        <template #actions>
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
          <ElButton v-if="can('edit')" @click="router.push({ name: 'biz-order-edit', params: { orderId } })">
            修改
          </ElButton>
        </template>
      </DetailHeader>

      <PagePanel title="合同" flush>
        <template #actions>
          <span v-if="latest && order.contract_outdated" class="text-danger" data-testid="outdated">
            订单已改，合同还是第 {{ latest.version_number }} 版
          </span>
          <ElButton
            v-if="can('generate') && (!latest || order.contract_outdated)"
            type="primary"
            :loading="busy === 'generate'"
            @click="generate"
          >
            {{ latest ? '重新生成' : '生成合同' }}
          </ElButton>
        </template>
        <ElTable v-if="order.contracts.length" :data="order.contracts" row-key="version_number">
          <ElTableColumn label="版本" width="100">
            <template #default="{ row }">第 {{ row.version_number }} 版</template>
          </ElTableColumn>
          <ElTableColumn label="生成时间" width="160">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </ElTableColumn>
          <ElTableColumn label="生成人" prop="created_by" width="120" />
          <ElTableColumn label="下载" min-width="180">
            <template #default="{ row }">
              <ElButton
                link
                type="primary"
                :loading="busy === `pdf${row.version_number}`"
                @click="download(row.version_number, 'pdf')"
              >
                PDF
              </ElButton>
              <ElButton
                link
                type="primary"
                :loading="busy === `xlsx${row.version_number}`"
                @click="download(row.version_number, 'xlsx')"
              >
                Excel
              </ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </PagePanel>

      <PagePanel v-if="order.contracts.length || order.original.received_on" title="正本合同">
        <template #actions>
          <ElButton v-if="can('original')" @click="openOriginal">
            {{ order.original.received_on ? '修改' : '登记收到' }}
          </ElButton>
        </template>
        <p>
          <template v-if="order.original.received_on">
            {{ formatDate(order.original.received_on) }} 已收到
            <template v-if="order.original.version_number">（第 {{ order.original.version_number }} 版）</template>
          </template>
          <template v-else>未收到</template>
        </p>
        <FilePicker
          v-if="order.original.files.length"
          :model-value="order.original.files"
          class="mt-8px"
          label="扫描件"
          readonly
        />
      </PagePanel>

      <div class="grid grid-cols-[minmax(0,2fr)_minmax(0,1fr)] gap-12px">
        <PagePanel title="订单资料"><FactList :facts="facts" :label-width="84" /></PagePanel>
        <PagePanel title="负责人"><FactList :facts="people" :label-width="84" /></PagePanel>
      </div>

      <PagePanel title="产品" flush>
        <table class="goods">
          <thead>
            <tr>
              <th>品名</th>
              <th>规格</th>
              <th>颜色</th>
              <th class="is-number">数量</th>
              <th class="is-number">件数</th>
              <th class="is-number">单价</th>
              <th class="is-number">金额</th>
            </tr>
          </thead>
          <tbody v-for="product in order.products" :key="product.id ?? ''">
            <tr v-for="(line, index) in product.lines" :key="line.key">
              <td v-if="index === 0" :rowspan="product.lines.length">
                <strong class="font-600">{{ product.name }}</strong>
                <FilePicker
                  v-if="product.images.length"
                  :model-value="product.images"
                  class="mt-8px"
                  label="产品图片"
                  readonly
                />
              </td>
              <td v-if="index === 0" :rowspan="product.lines.length">
                <p v-for="row in product.specs" :key="row.label" class="whitespace-pre-wrap">
                  <span :class="RED_LABELS.has(row.label) ? 'is-red' : 'text-secondary'">{{ row.label }}</span>
                  <RichView class="ml-4px" :text="row.value" />
                </p>
                <p v-if="product.note">
                  <span class="text-secondary">备注</span>
                  {{ product.note }}
                </p>
                <p v-if="product.internal_note">
                  <span class="text-secondary">内部备注</span>
                  {{ product.internal_note }}
                </p>
              </td>
              <td class="whitespace-pre-wrap">{{ line.color || '—' }}</td>
              <td class="is-number">{{ formatQuantity(line.quantity) }}</td>
              <td class="is-number">{{ formatQuantity(line.cartons) }}</td>
              <td class="is-number">{{ line.is_sample ? '样品' : formatAmount(line.unit_price, '') }}</td>
              <td class="is-number">{{ line.is_sample ? '—' : formatAmount(line.amount, '') }}</td>
            </tr>
          </tbody>
        </table>
      </PagePanel>

      <PagePanel v-if="order.attachments.length" title="附件">
        <FilePicker :model-value="order.attachments" label="附件" readonly />
      </PagePanel>

      <AppWindowDialog v-model="originalVisible" title="登记正本合同" :width="480">
        <ElForm label-position="top" @submit.prevent>
          <ElFormItem label="收到日期">
            <ElDatePicker v-model="original.received_on" value-format="YYYY-MM-DD" :clearable="false" />
          </ElFormItem>
          <ElFormItem label="扫描件">
            <FilePicker v-model="original.files" label="扫描件" kind="document" :pasting="originalVisible" />
          </ElFormItem>
        </ElForm>
        <template #footer>
          <ElButton
            v-if="order.original.received_on"
            class="mr-auto"
            :loading="busy === 'original'"
            @click="submitOriginal(null)"
          >
            改回未收到
          </ElButton>
          <ElButton @click="originalVisible = false">取消</ElButton>
          <ElButton type="primary" :loading="busy === 'original'" @click="submitOriginal(original.received_on)">
            保存
          </ElButton>
        </template>
      </AppWindowDialog>
    </section>
  </PageState>
</template>

<style scoped lang="scss">
.text-danger {
  color: var(--erp-color-danger);
}

.goods {
  width: 100%;
  border-collapse: collapse;

  th,
  td {
    padding: 8px 12px;
    border-bottom: 1px solid var(--erp-color-border);
    text-align: left;
    vertical-align: top;
  }

  th {
    font-weight: 500;
    background: var(--erp-color-elevated);
  }

  .is-number {
    text-align: right;
  }
}
</style>
