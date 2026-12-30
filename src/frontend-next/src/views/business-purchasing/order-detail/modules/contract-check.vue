<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { reviewContract, sendSignedContract } from '@/api/businessPurchasing';
import { formatDate, formatQuantity } from '@/utils/format';
import type { BizFile, OrderAction, OrderDetail, Versioned } from '@/types/businessPurchasing';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { bizError, isStale } from '../../shared/biz-access';
import FileViewer from '../../shared/file-viewer.vue';
import { paymentTermOf, wideWindow, yuan } from '../../shared/payment-status';
import type { Signature } from '../../shared/sign-row.vue';
import SignRow from '../../shared/sign-row.vue';
import SlipCell from '../../shared/slip-cell.vue';
import SlipSheet from '../../shared/slip-sheet.vue';

/** 盖章合同：采购在这里传，经理在这里审。左边是图，右边是订单上的内容，对着看 */
const props = defineProps<{ order: OrderDetail; etag: string }>();
const emit = defineEmits<{ changed: [result: Versioned<OrderDetail>]; stale: [] }>();
const visible = ref(false);
const replacing = ref(false);
const rejecting = ref(false);
const reason = ref('');
const error = ref('');
const working = ref(false);
const files = ref<BizFile[]>([]);
const reasonField = useTemplateRef<{ focus: () => void }>('reasonField');

const can = (action: OrderAction) => props.order.allowed_actions.includes(action);
const review = computed(() => props.order.review);
/** 旧合同只存图，不用审核 */
const old = computed(() => Boolean(props.order.imported_from));
const uploading = computed(() => can('submit_review') && (review.value.status !== 'PENDING' || replacing.value));
const reviewing = computed(() => can('review_approve') && !replacing.value);
const changed = computed(
  () => files.value.map(file => file.id).join() !== review.value.files.map(file => file.id).join()
);
const title = computed(() => {
  if (reviewing.value) return `审核盖章合同 ${props.order.order_no}`;
  return `${uploading.value && !review.value.files.length ? '上传' : ''}盖章合同 ${props.order.order_no}`;
});
const empty = computed(() => {
  if (uploading.value) return '点这里选图片，或者复制图片后按 Ctrl+V';
  const buyer = props.order.people?.purchaser?.name;
  return buyer ? `等${buyer}传盖章合同` : '还没传盖章合同';
});
const products = computed(() =>
  props.order.products.map(row => ({
    name: row.name || '—',
    quantity: row.lines.reduce((sum, line) => sum + Number(line.quantity ?? 0), 0),
    amount: row.lines.reduce((sum, line) => sum + Number(line.amount ?? 0), 0)
  }))
);
const signs = computed<Signature[]>(() => {
  const { status, sent_by, sent_at, by, at, reviewers } = review.value;
  const sent = Boolean(sent_at) && status !== '';
  const said = { '': '', PENDING: '等审核', APPROVED: '通过', REJECTED: '退回' }[status];
  const state = ({ '': 'later', PENDING: 'now', APPROVED: 'done', REJECTED: 'rejected' } as const)[status];
  return [
    {
      title: '上传',
      who: sent ? sent_by : (props.order.people?.purchaser?.name ?? ''),
      state: sent ? 'done' : 'now',
      said: sent ? '已交审核' : '等上传',
      at: sent ? sent_at : null
    },
    { title: '审核', who: by || reviewers.join('、') || '没设人', state, said, at: by ? at : null }
  ];
});

function reset() {
  files.value = [...review.value.files];
  replacing.value = false;
  rejecting.value = false;
  reason.value = '';
  error.value = '';
}
watch(() => props.order, reset);
function open() {
  reset();
  visible.value = true;
}
async function run(action: () => Promise<Versioned<OrderDetail>>, done: string) {
  if (working.value) return;
  working.value = true;
  error.value = '';
  try {
    const result = await action();
    visible.value = false;
    emit('changed', result);
    ElMessage.success(done);
  } catch (cause) {
    if (isStale(cause)) emit('stale');
    else error.value = bizError(cause, '操作失败，请重试。');
  } finally {
    working.value = false;
  }
}
function send() {
  if (!old.value && !files.value.length) {
    error.value = '先传供应商盖过章的合同图片。';
    return;
  }
  const ids = files.value.map(file => file.id);
  run(() => sendSignedContract(props.order.id, ids, props.etag), old.value ? '盖章合同已保存。' : '已交审核。');
}
const approve = () => run(() => reviewContract(props.order.id, props.etag), '审核通过。');
async function startReject() {
  rejecting.value = true;
  await nextTick();
  reasonField.value?.focus();
}
function reject() {
  if (!reason.value.trim()) error.value = '请填写退回的原因。';
  else run(() => reviewContract(props.order.id, props.etag, reason.value), '已退回。');
}
defineExpose({ open });
</script>

<template>
  <AppWindowDialog v-model="visible" :title="title" :width="wideWindow()">
    <ElAlert v-if="error" class="mb-12px" type="error" :title="error" :closable="false" show-icon />
    <div class="check">
      <FileViewer
        v-model="files"
        label="盖章合同"
        :empty="empty"
        :readonly="!uploading"
        :pasting="visible && uploading"
        :limit="20"
      />
      <SlipSheet label="订单内容">
        <SlipCell label="合同编号">{{ order.order_no }}</SlipCell>
        <SlipCell label="签约日期">{{ formatDate(order.signed_on) }}</SlipCell>
        <SlipCell label="购货单位" wide>{{ order.buyer_name || '—' }}</SlipCell>
        <SlipCell label="供货单位" wide>{{ order.supplier_name || '—' }}</SlipCell>
        <SlipCell label="产品" wide>
          <ul class="products">
            <li v-for="(row, index) in products" :key="index">
              <span>{{ row.name }}</span>
              <span>{{ formatQuantity(row.quantity) }}</span>
              <span>{{ yuan(row.amount) }}</span>
            </li>
          </ul>
        </SlipCell>
        <SlipCell label="总数量">{{ formatQuantity(order.totals.quantity) }}</SlipCell>
        <SlipCell label="总金额">
          <strong>{{ yuan(order.totals.amount) }}</strong>
        </SlipCell>
        <SlipCell label="交期" wide>{{ order.delivery_label || '—' }}</SlipCell>
        <SlipCell label="付款方式" wide>{{ paymentTermOf(order) }}</SlipCell>
        <SlipCell v-if="rejecting" label="退回原因" required fill wide>
          <ElInput
            ref="reasonField"
            v-model="reason"
            type="textarea"
            :autosize="{ minRows: 2 }"
            maxlength="500"
            aria-label="退回原因"
          />
        </SlipCell>
        <SlipCell v-else-if="review.status === 'REJECTED'" label="退回原因" wide>
          <span class="is-danger">{{ review.reason }}</span>
        </SlipCell>
        <SignRow v-if="!old" :rows="signs" />
      </SlipSheet>
    </div>
    <template #footer>
      <template v-if="rejecting">
        <ElButton @click="rejecting = false">不退了</ElButton>
        <ElButton type="danger" :loading="working" @click="reject">确认退回</ElButton>
      </template>
      <template v-else-if="uploading">
        <ElButton @click="replacing ? reset() : (visible = false)">取消</ElButton>
        <ElButton type="primary" :loading="working" :disabled="old && !changed" @click="send">
          {{ old ? '保存图片' : '交经理审核' }}
        </ElButton>
      </template>
      <template v-else>
        <ElButton v-if="can('submit_review')" class="mr-auto" @click="replacing = true">换图片</ElButton>
        <template v-if="reviewing">
          <ElButton type="danger" plain @click="startReject">退回</ElButton>
          <ElButton type="primary" :loading="working" @click="approve">通过</ElButton>
        </template>
        <template v-else>
          <ElButton v-if="can('review_reject')" type="danger" plain @click="startReject">改成退回</ElButton>
          <ElButton @click="visible = false">关闭</ElButton>
        </template>
      </template>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.check {
  display: grid;
  gap: 16px;
}

@media (width >= 960px) {
  .check {
    grid-template-columns: minmax(0, 1fr) 420px;
  }
}

.products {
  width: 100%;

  li {
    display: grid;
    gap: 12px;
    grid-template-columns: minmax(0, 1fr) 64px 100px;
  }

  span + span {
    text-align: right;
  }
}

strong {
  font-weight: 600;
}

.is-danger {
  color: var(--erp-color-danger);
}
</style>
