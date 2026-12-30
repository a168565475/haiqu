<script setup lang="ts">
import { reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { isAxiosError } from 'axios';
import { fetchLegacyFinishedOrder, updateLegacyFinishedOrder } from '@/api/finishedOverview';
import { apiErrorMessage } from '@/utils/api-error';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { FinishedOverviewOrder } from '@/types/finishedOverview';

const emit = defineEmits<{ saved: [] }>();

const visible = ref(false);
const loading = ref(false);
const saving = ref(false);
const conflict = ref(false);
const error = ref('');
const orderId = ref('');
const orderNumber = ref('');
const etag = ref('');
const form = reactive({
  ship_date: '' as string | null,
  order_quantity: '',
  closed: false
});

let latest = 0;

async function load(id: string) {
  latest += 1;
  const current = latest;
  loading.value = true;
  error.value = '';
  conflict.value = false;
  etag.value = '';
  try {
    const result = await fetchLegacyFinishedOrder(id);
    if (current !== latest) return;
    etag.value = result.etag;
    orderNumber.value = result.data.order_number || orderNumber.value;
    form.ship_date = result.data.ship_date ?? null;
    form.order_quantity = result.data.order_quantity === null ? '' : String(result.data.order_quantity);
    form.closed = Boolean(result.data.closed);
  } catch (cause) {
    if (current === latest) error.value = apiErrorMessage(cause, { fallback: '读取旧单资料失败，请重试。' });
  } finally {
    if (current === latest) loading.value = false;
  }
}

function open(order: Pick<FinishedOverviewOrder, 'legacy_id' | 'number'>) {
  if (!order.legacy_id) return;
  orderId.value = order.legacy_id;
  orderNumber.value = order.number;
  visible.value = true;
  load(order.legacy_id);
}

function parseQuantity(raw: string): number | null | 'invalid' {
  const text = raw.trim();
  if (!text) return null;
  if (!/^\d+$/.test(text)) return 'invalid';
  const value = Number(text);
  return Number.isSafeInteger(value) ? value : 'invalid';
}

async function submit() {
  if (loading.value || saving.value || conflict.value) return;
  const quantity = parseQuantity(form.order_quantity);
  if (quantity === 'invalid') {
    error.value = '订单数量请填非负整数，不知道可留空。';
    return;
  }
  if (!etag.value) {
    error.value = '缺少数据版本，请关闭后重新打开。';
    return;
  }
  saving.value = true;
  error.value = '';
  try {
    await updateLegacyFinishedOrder(
      orderId.value,
      {
        ship_date: form.ship_date || null,
        order_quantity: quantity,
        closed: form.closed
      },
      etag.value
    );
    ElMessage.success('已保存');
    visible.value = false;
    emit('saved');
  } catch (cause) {
    if (isAxiosError(cause) && (cause.response?.status === 412 || cause.response?.status === 428)) {
      conflict.value = true;
      error.value = '这条单子已被别人修改，请关闭后重新打开再改。';
    } else {
      error.value = apiErrorMessage(cause, { fallback: '保存失败，请稍后重试。' });
    }
  } finally {
    saving.value = false;
  }
}

defineExpose({ open });
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    :title="`改日期 · ${orderNumber}`"
    :width="440"
    destroy-on-close
    :close-on-click-modal="false"
  >
    <div v-loading="loading" class="flex-col gap-12px">
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
      <ElForm label-position="top" @submit.prevent="submit">
        <ElFormItem label="出货日期">
          <ElDatePicker
            v-model="form.ship_date"
            class="w-full!"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="没定出货日"
            clearable
            :disabled="loading || saving || conflict"
          />
        </ElFormItem>
        <ElFormItem label="订单数量">
          <ElInput
            v-model="form.order_quantity"
            inputmode="numeric"
            placeholder="不知道可留空"
            clearable
            :disabled="loading || saving || conflict"
          >
            <template #suffix>
              <small v-if="form.order_quantity" class="legacy-unit">件</small>
            </template>
          </ElInput>
        </ElFormItem>
        <ElFormItem>
          <ElCheckbox v-model="form.closed" :disabled="loading || saving || conflict">不再出了</ElCheckbox>
        </ElFormItem>
      </ElForm>
    </div>
    <template #footer>
      <ElButton :disabled="saving" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" :disabled="loading || conflict || !etag" @click="submit">
        保存
      </ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped>
.legacy-unit {
  width: 1em;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
}
</style>
