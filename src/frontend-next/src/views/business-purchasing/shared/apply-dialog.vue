<script setup lang="ts">
import { computed, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { newSubmitKey } from '@/api/businessPurchasing';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { bizError, isConflict } from './biz-access';
import { yuan } from './payment-status';
import SlipCell from './slip-cell.vue';
import SlipSheet from './slip-sheet.vue';

/** 申请付款：订单的定金、尾款和样品费共用。供应商还没有收款账户的，在这里一起填 */
export interface ApplyRequest {
  title: string;
  amount: string;
  /** 最多能申请多少；样品费是固定的，不给就不能改 */
  limit?: string;
  /** 单子上照着看的：单号、应付、已付…… */
  facts: { label: string; text: string; wide?: boolean }[];
  hasAccount: boolean;
  /** 提交以后说什么 */
  done: string;
  submit: (body: Record<string, unknown>, key: string) => Promise<void>;
}
const request = ref<ApplyRequest>();
const visible = ref(false);
const saving = ref(false);
const error = ref('');
const form = reactive({ amount: '', note: '', holder: '', bank: '', number: '' });
let key = '';

function open(next: ApplyRequest) {
  request.value = next;
  Object.assign(form, { amount: next.amount, note: '', holder: '', bank: '', number: '' });
  error.value = '';
  key = newSubmitKey();
  visible.value = true;
}
const amount = computed(() => Number(form.amount.replace(/[,，\s¥￥]/g, '')));

async function submit() {
  const current = request.value;
  if (!current || saving.value) return;
  if (!(amount.value > 0)) error.value = '请填写金额。';
  else if (current.limit !== undefined && amount.value > Number(current.limit))
    error.value = `最多还能申请 ${yuan(current.limit)}。`;
  else if (!current.hasAccount && ![form.holder, form.bank, form.number].every(text => text.trim()))
    error.value = '供应商收款的户名、开户行、账号三样都要填。';
  else error.value = '';
  if (error.value) return;
  saving.value = true;
  const { note, holder, bank, number } = form;
  try {
    await current.submit(
      { amount: amount.value.toFixed(2), note, account: current.hasAccount ? null : { holder, bank, number } },
      key
    );
    visible.value = false;
    ElMessage.success(current.done);
  } catch (cause) {
    if (isConflict(cause)) key = newSubmitKey();
    error.value = bizError(cause, '提交失败，请重试。');
  } finally {
    saving.value = false;
  }
}
defineExpose({ open });
</script>

<template>
  <AppWindowDialog v-model="visible" :title="request?.title ?? ''" :width="640">
    <form @submit.prevent="submit">
      <ElAlert v-if="error" class="mb-12px" type="error" :title="error" :closable="false" show-icon />
      <SlipSheet v-if="request" label="付款申请">
        <SlipCell v-for="row in request.facts" :key="row.label" :label="row.label" :wide="row.wide">
          {{ row.text }}
        </SlipCell>
        <SlipCell label="申请金额" :wide="request.limit === undefined" required :fill="request.limit !== undefined">
          <strong v-if="request.limit === undefined" class="amount">{{ yuan(request.amount) }}</strong>
          <ElInput v-else v-model="form.amount" class="amount" inputmode="decimal" aria-label="申请金额" />
        </SlipCell>
        <SlipCell v-if="request.limit !== undefined" label="最多">{{ yuan(request.limit) }}</SlipCell>
        <template v-if="!request.hasAccount">
          <SlipCell label="收款户名" wide required fill>
            <ElInput v-model="form.holder" maxlength="255" aria-label="户名" />
          </SlipCell>
          <SlipCell label="开户行" wide required fill>
            <ElInput v-model="form.bank" maxlength="255" aria-label="开户行" />
          </SlipCell>
          <SlipCell label="账号" wide required fill>
            <ElInput v-model="form.number" maxlength="100" aria-label="收款账号" />
          </SlipCell>
        </template>
        <SlipCell label="说明" wide fill>
          <ElInput v-model="form.note" type="textarea" :autosize="{ minRows: 2 }" maxlength="500" aria-label="说明" />
        </SlipCell>
      </SlipSheet>
    </form>
    <template #footer>
      <ElButton @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="submit">提交申请</ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
strong.amount {
  font-size: 20px;
  font-weight: 600;
}

.amount :deep(input) {
  font-size: 18px;
  font-weight: 600;
}
</style>
