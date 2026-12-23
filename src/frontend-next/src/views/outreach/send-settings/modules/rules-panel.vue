<script setup lang="ts">
import { computed } from 'vue';
import FactList from '@/components/page/fact-list.vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { SendSettings } from '../use-send-settings';

const props = defineProps<{ state: SendSettings }>();
const { page, form, canEdit, saving, save } = props.state;

const facts = computed(() => {
  const settings = page.value?.settings;
  if (!settings) return [];
  return [
    { label: '每个邮箱每天最多', value: `${settings.mailbox_daily_cap} 封` },
    { label: '收件人工作时间', value: `${settings.window_start_hour}–${settings.window_end_hour} 点` },
    { label: '两封信间隔', value: `${settings.min_gap_seconds}–${settings.max_gap_seconds} 秒` },
    { label: '读新邮件', value: `每 ${settings.imap_interval_minutes} 分钟` }
  ];
});
</script>

<template>
  <PagePanel title="发送规则">
    <template v-if="canEdit" #actions>
      <ElButton type="primary" data-testid="save-rules" :loading="saving" @click="save">保存</ElButton>
    </template>
    <FactList v-if="!canEdit" :facts="facts" :label-width="112" />
    <ElForm v-else label-position="top" class="rule-fields" data-testid="rules-form" @submit.prevent>
      <ElFormItem label="全系统每天最多（封）">
        <ElInputNumber v-model="form.daily_limit" aria-label="全系统每天最多" :min="1" :step="50" />
      </ElFormItem>
      <ElFormItem label="每个邮箱每天最多（封）">
        <ElInputNumber v-model="form.mailbox_daily_cap" aria-label="每个邮箱每天最多" :min="1" :step="10" />
      </ElFormItem>
      <ElFormItem label="收件人工作时间（点）">
        <div class="range">
          <ElInputNumber
            v-model="form.window_start_hour"
            aria-label="工作时间开始"
            :min="0"
            :max="23"
            :controls="false"
          />
          <span>到</span>
          <ElInputNumber
            v-model="form.window_end_hour"
            aria-label="工作时间结束"
            :min="1"
            :max="24"
            :controls="false"
          />
        </div>
      </ElFormItem>
      <ElFormItem label="两封信间隔（秒）">
        <div class="range">
          <ElInputNumber v-model="form.min_gap_seconds" aria-label="最小间隔" :min="0" :max="3600" :controls="false" />
          <span>到</span>
          <ElInputNumber v-model="form.max_gap_seconds" aria-label="最大间隔" :min="0" :max="3600" :controls="false" />
        </div>
      </ElFormItem>
      <ElFormItem label="国家未知时按哪个时区">
        <ElInput v-model="form.fallback_timezone" aria-label="国家未知时按哪个时区" />
      </ElFormItem>
      <ElFormItem label="每几分钟读一次新邮件">
        <ElInputNumber v-model="form.imap_interval_minutes" aria-label="读新邮件间隔" :min="1" :max="60" />
      </ElFormItem>
      <ElFormItem label="打开追踪"><ElSwitch v-model="form.track_opens" aria-label="打开追踪" /></ElFormItem>
    </ElForm>
  </PagePanel>
</template>

<style scoped lang="scss">
.rule-fields {
  display: grid;
  grid-template-columns: repeat(auto-fill, 168px);
  gap: 0 20px;

  :deep(.el-form-item) {
    margin-bottom: 12px;
  }

  :deep(.el-input-number) {
    width: 100%;
  }
}

.range {
  display: flex;
  align-items: center;
  gap: 8px;
}
</style>
