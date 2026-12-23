<script setup lang="ts">
import { computed } from 'vue';
import { Download } from '@element-plus/icons-vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { SearchRunDetail } from '@/types/outreach';
import { resultTones, runTitle } from '../search-display';

const props = defineProps<{ run: SearchRunDetail | null; terms: string[]; downloading: boolean }>();
const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ download: [run: SearchRunDetail] }>();

const title = computed(() => (props.run ? `搜索结果：${runTitle(props.run)}` : '搜索结果'));
</script>

<template>
  <AppWindowDialog v-model="visible" :title="title" fullscreen :width="1400">
    <div v-loading="!run" class="min-h-200px">
      <p v-if="terms.length" class="mb-8px text-secondary">当地词：{{ terms.join('；') }}</p>
      <p v-if="run?.notes" class="mb-12px text-secondary">{{ run.notes }}</p>
      <ElTable :data="run?.candidates ?? []" row-key="id" class="result-table" empty-text="没有找到公司">
        <ElTableColumn label="公司" min-width="170">
          <template #default="{ row }">
            <RouterLink
              v-if="row.company_id"
              class="text-primary hover:underline"
              :to="{ name: 'outreach-companies', query: { open: row.company_id } }"
            >
              {{ row.name }}
            </RouterLink>
            <template v-else>{{ row.name }}</template>
          </template>
        </ElTableColumn>
        <ElTableColumn label="官网" min-width="150">
          <template #default="{ row }">
            <a v-if="row.website" class="text-primary" :href="row.website" target="_blank" rel="noopener noreferrer">
              {{ row.domain }}
            </a>
            <template v-else>—</template>
          </template>
        </ElTableColumn>
        <ElTableColumn label="国家" width="60">
          <template #default="{ row }">{{ row.country_code || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="结果" width="92">
          <template #default="{ row }">
            <StatusTag :tone="resultTones[row.result] ?? 'neutral'" :label="row.result_label" />
          </template>
        </ElTableColumn>
        <ElTableColumn label="分级" width="60">
          <template #default="{ row }">{{ row.company_grade || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="品类" min-width="180">
          <template #default="{ row }">{{ row.products.join('、') || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="邮箱" min-width="180">
          <template #default="{ row }">{{ row.public_email || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="理由" min-width="360">
          <template #default="{ row }">{{ row.reason || '—' }}</template>
        </ElTableColumn>
      </ElTable>
    </div>
    <template v-if="run" #footer>
      <ElButton @click="visible = false">关闭</ElButton>
      <ElButton type="primary" plain :icon="Download" :loading="downloading" @click="emit('download', run)">
        下载 Excel
      </ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
/* 理由通常有好几行，完整显示，不截断 */
.result-table {
  overflow-wrap: anywhere;

  :deep(.el-table__body .cell) {
    padding-block: 8px;
  }
}
</style>
