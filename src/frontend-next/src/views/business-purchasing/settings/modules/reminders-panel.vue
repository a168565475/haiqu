<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchReminderRule, saveReminderRule, sendReminders } from '@/api/businessPurchasing';
import type { ReminderRule } from '@/types/businessPurchasing';
import { bizError } from '../../shared/biz-access';
import { useSaving } from '../use-saving';

/** 每天早上九点提醒：交期、催发票、退样品费。下面列出按现在的设置今天会发给谁 */
const rule = ref<ReminderRule>();
const error = ref('');
const { saving, run } = useSaving();
const form = reactive({ enabled: false, days: '', invoice: '' });

function show(data: ReminderRule) {
  rule.value = data;
  Object.assign(form, {
    enabled: data.enabled,
    days: data.delivery_days.join('、'),
    invoice: String(data.invoice_days)
  });
}
async function load() {
  error.value = '';
  try {
    show(await fetchReminderRule());
  } catch (cause) {
    error.value = bizError(cause, '提醒设置加载失败，请重试。');
  }
}

/** 7、3、0 或 7,3,0 都认 */
const days = computed(() =>
  form.days
    .split(/[、,，\s]+/)
    .filter(Boolean)
    .map(Number)
);
const whole = (value: number, most: number) => Number.isInteger(value) && value >= 0 && value <= most;
async function save() {
  if (!days.value.length || !days.value.every(day => whole(day, 90))) {
    ElMessage.warning('交期前几天要填数字，比如 7、3、0。');
    return;
  }
  if (!form.invoice.trim() || !whole(Number(form.invoice), 60)) {
    ElMessage.warning('出货后几天要填数字。');
    return;
  }
  await run(async () => {
    const { enabled, invoice } = form;
    show(await saveReminderRule({ enabled, delivery_days: days.value, invoice_days: Number(invoice) }));
  }, '提醒设置已保存。');
}

const sending = ref(false);
async function send() {
  sending.value = true;
  try {
    const sent = await sendReminders();
    ElMessage.success(sent ? `发给了 ${sent} 个人。` : '今天的已经发过了，没有新的要发。');
    await load();
  } catch (cause) {
    ElMessage.error(bizError(cause, '发送失败，请重试。'));
  } finally {
    sending.value = false;
  }
}

onMounted(load);
</script>

<template>
  <div v-if="error" class="flex-y-center gap-12px p-16px" role="alert">
    {{ error }}
    <ElButton @click="load">重新加载</ElButton>
  </div>
  <div v-else-if="rule" class="max-w-900px p-16px">
    <ElForm label-position="top" @submit.prevent="save">
      <ElFormItem label="每天早上 9 点发 ERP 消息提醒">
        <ElSwitch v-model="form.enabled" aria-label="开启提醒" />
      </ElFormItem>
      <div class="flex gap-24px">
        <ElFormItem label="交期前几天提醒（0 是当天）">
          <ElInput v-model="form.days" class="w-180px!" aria-label="交期前几天提醒" />
        </ElFormItem>
        <ElFormItem label="出货几天后开始催发票">
          <ElInput v-model="form.invoice" class="w-180px!" inputmode="numeric" aria-label="出货几天后催发票" />
        </ElFormItem>
      </div>
      <ElButton type="primary" :loading="saving" @click="save">保存</ElButton>
    </ElForm>

    <h3 class="mb-8px mt-24px flex-y-center gap-12px font-600">
      今天要提醒的
      <ElButton v-if="rule.enabled && rule.today.length" size="small" :loading="sending" @click="send">
        现在就发
      </ElButton>
    </h3>
    <ElTable v-if="rule.today.length" :data="rule.today">
      <ElTableColumn label="发给" prop="name" width="140" />
      <ElTableColumn label="内容">
        <template #default="{ row }">
          <span class="whitespace-pre-wrap">{{ row.body }}</span>
        </template>
      </ElTableColumn>
    </ElTable>
    <p v-else-if="!rule.missed.length" class="text-secondary">今天没有要提醒的</p>
    <ElAlert
      v-if="rule.missed.length"
      class="mt-12px"
      type="warning"
      show-icon
      :closable="false"
      :title="`${rule.missed.join('、')} 没有查看采购订单的权限，收不到。请先在权限页给他们。`"
    />
  </div>
</template>
