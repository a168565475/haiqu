<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import * as api from '@/api/wecom';
import { formatDateTime } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { WeComAudit } from '@/types/wecom';
import { auditAction, auditResult } from '../config-text';

const visible = defineModel<boolean>({ required: true });
const audits = ref<WeComAudit[]>([]);
const loading = ref(false);
const error = ref('');
const page = ref(1);
const count = ref(0);
const pages = computed(() => Math.max(1, Math.ceil(count.value / 20)));
let request = 0;

async function loadAudits(target = 1) {
  request += 1;
  const current = request;
  loading.value = true;
  error.value = '';
  try {
    const result = await api.getWeComAudits(target);
    if (current !== request) return;
    audits.value = result.data;
    count.value = result.count;
    page.value = result.page;
  } catch (cause) {
    if (current === request) error.value = `无法读取操作记录。${api.wecomError(cause)}`;
  } finally {
    if (current === request) loading.value = false;
  }
}

watch(visible, opened => {
  if (opened) loadAudits();
});
onBeforeUnmount(() => {
  request += 1;
});
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    title="操作记录"
    :width="680"
    :min-width="280"
    :minimizable="false"
    destroy-on-close
  >
    <p v-if="loading" role="status">正在读取操作记录…</p>
    <ElAlert v-else-if="error" :title="error" type="error" :closable="false" show-icon>
      <ElButton size="small" @click="loadAudits(page)">重试</ElButton>
    </ElAlert>
    <p v-else-if="!audits.length" class="text-secondary">暂无操作记录</p>
    <template v-else>
      <article v-for="audit in audits" :key="audit.id" class="border-b-1 border-line border-solid py-10px">
        <header class="flex-y-center gap-8px">
          <strong class="font-600">{{ auditAction(audit.action) }}</strong>
          <StatusTag :tone="audit.result === 'SUCCESS' ? 'done' : 'neutral'" :label="auditResult(audit.result)" />
          <span class="ml-auto text-12px text-secondary">
            {{ audit.actor_name || '系统' }} · {{ formatDateTime(audit.occurred_at) }}
          </span>
        </header>
        <p v-if="audit.user_id">企业微信：{{ audit.user_id }} → ERP：{{ audit.employee_name || '未绑定' }}</p>
        <p>{{ audit.message }}</p>
      </article>
    </template>

    <template #footer>
      <ElButton :disabled="loading || page <= 1" @click="loadAudits(page - 1)">上一页</ElButton>
      <span class="mx-12px">{{ page }} / {{ pages }}</span>
      <ElButton :disabled="loading || page >= pages" @click="loadAudits(page + 1)">下一页</ElButton>
      <ElButton @click="visible = false">关闭</ElButton>
    </template>
  </AppWindowDialog>
</template>
