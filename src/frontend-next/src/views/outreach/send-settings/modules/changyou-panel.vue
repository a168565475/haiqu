<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { outreachErrorMessage, testChangyou, updateChangyou } from '@/api/outreach';
import { formatDateTime } from '@/utils/format';
import FactList from '@/components/page/fact-list.vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { ChangyouConfig, ChangyouInput, SendSettingsPage, Versioned } from '@/types/outreach';

/** 畅邮云投账号；Token Key 只写不读，页面只显示末几位 */
const props = defineProps<{ config: ChangyouConfig }>();
const emit = defineEmits<{ applied: [result: Versioned<SendSettingsPage>] }>();

const cyForm = reactive({ user_id: '', key: '', from_mailbox: false });
const cySaving = ref(false);
const cyTesting = ref(false);

watch(
  () => props.config,
  config => Object.assign(cyForm, { user_id: config.user_id, key: '', from_mailbox: config.from_mailbox }),
  { immediate: true }
);

const summary = computed(() => {
  const { summary: account, checked_at: checkedAt } = props.config;
  return [
    { label: '余额', value: account?.balance_count },
    { label: '今日已用', value: account?.today_count },
    { label: '近 7 天', value: account?.week_count },
    { label: '白名单 IP', value: account?.white_ips },
    { label: '上次检查', value: formatDateTime(checkedAt) }
  ];
});

async function saveChangyou() {
  const payload: ChangyouInput = { user_id: cyForm.user_id.trim(), from_mailbox: cyForm.from_mailbox };
  if (cyForm.key.trim()) payload.key = cyForm.key.trim();
  cySaving.value = true;
  try {
    emit('applied', await updateChangyou(payload));
    ElMessage.success('已保存');
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error));
  } finally {
    cySaving.value = false;
  }
}

async function checkChangyou() {
  cyTesting.value = true;
  try {
    const result = await testChangyou();
    emit('applied', result);
    const reason = result.data.changyou?.check_error;
    if (reason) ElMessage({ message: reason, type: 'error', duration: 8000, showClose: true });
    else ElMessage.success('连接成功');
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error));
  } finally {
    cyTesting.value = false;
  }
}

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    ElMessage.success('已复制');
  } catch {
    ElMessage.error('复制失败，请手动选中复制');
  }
}
</script>

<template>
  <PagePanel title="畅邮云投">
    <template #actions>
      <ElButton :loading="cyTesting" :disabled="!config.configured" @click="checkChangyou">测试连接</ElButton>
      <ElButton type="primary" data-testid="save-changyou" :loading="cySaving" @click="saveChangyou">保存</ElButton>
    </template>
    <div class="changyou-grid">
      <div class="min-w-0">
        <ElForm label-position="top" class="flex flex-wrap gap-x-16px" @submit.prevent>
          <ElFormItem label="Token ID" class="w-200px">
            <ElInput v-model="cyForm.user_id" maxlength="100" autocomplete="off" />
          </ElFormItem>
          <ElFormItem label="Token Key" class="w-200px">
            <ElInput
              v-model="cyForm.key"
              type="password"
              show-password
              autocomplete="new-password"
              maxlength="200"
              :placeholder="config.key_hint ? `已保存 ····${config.key_hint}` : ''"
            />
          </ElFormItem>
          <ElFormItem label="发件地址">
            <ElRadioGroup v-model="cyForm.from_mailbox" aria-label="发件地址">
              <ElRadioButton :value="false">畅邮随机地址</ElRadioButton>
              <ElRadioButton :value="true">业务员邮箱（显示代发）</ElRadioButton>
            </ElRadioGroup>
          </ElFormItem>
        </ElForm>
        <h3 class="mb-8px font-600">回调地址</h3>
        <ul class="flex-col gap-8px">
          <li v-for="item in config.callback_urls" :key="item.kind" class="flex-y-center gap-12px">
            <span class="w-112px shrink-0 text-secondary">{{ item.label }}</span>
            <code class="callback-url" :title="item.url">{{ item.url }}</code>
            <ElButton size="small" @click="copyText(item.url)">复制</ElButton>
          </li>
        </ul>
      </div>
      <div class="min-w-0">
        <FactList :facts="summary" />
        <p v-if="config.check_error" class="mt-12px break-all text-danger">{{ config.check_error }}</p>
      </div>
    </div>
  </PagePanel>
</template>

<style scoped lang="scss">
.changyou-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 300px;
  gap: 24px;
}

.callback-url {
  min-width: 0;
  overflow: hidden;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
  user-select: all;
}

@media (max-width: 1100px) {
  .changyou-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
