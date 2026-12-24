<script setup lang="ts">
import { computed, ref } from 'vue';
import { Download } from '@element-plus/icons-vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { SearchCandidate, SearchRunDetail } from '@/types/outreach';
import UnfitDialog from '../../UnfitDialog.vue';
import { useLeadPermissions } from '../../company-list/use-lead-permissions';
import { resultTones, runTitle } from '../search-display';
import { useSearchPageContext } from '../use-search-page';

const proofColumns = [
  { key: 'found', label: '从哪找到', width: 220 },
  { key: 'size', label: '规模', width: 180 },
  { key: 'pain', label: '线索', width: 220 }
] as const;

const props = defineProps<{ run: SearchRunDetail | null; terms: string[]; downloading: boolean }>();
const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ download: [run: SearchRunDetail] }>();

const { page } = useSearchPageContext();
const { canChange } = useLeadPermissions();
/** 正在标不合适的那一行 */
const marking = ref<SearchCandidate | null>(null);

const title = computed(() => (props.run ? `搜索结果：${runTitle(props.run)}` : '搜索结果'));
</script>

<template>
  <AppWindowDialog v-model="visible" :title="title" fullscreen :width="1400">
    <div v-loading="!run" class="min-h-200px">
      <p v-if="run?.instruction" class="mb-8px">{{ run.instruction }}</p>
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
        <template v-if="run?.kind === 'GUIDED'">
          <ElTableColumn v-for="item in proofColumns" :key="item.key" :label="item.label" :min-width="item.width">
            <template #default="{ row }">
              <template v-if="row.proof[item.key]">
                {{ row.proof[item.key].text }}
                <a class="text-primary" :href="row.proof[item.key].url" target="_blank" rel="noopener noreferrer">
                  网页
                </a>
              </template>
              <template v-else>—</template>
            </template>
          </ElTableColumn>
        </template>
        <ElTableColumn label="理由" min-width="360">
          <template #default="{ row }">{{ row.reason || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="112" fixed="right" align="center">
          <template #default="{ row }">
            <template v-if="row.company_unfit">
              不合适
              <span class="block text-12px text-secondary">{{ row.company_unfit }}</span>
            </template>
            <ElButton v-else-if="canChange && row.company_id" size="small" @click="marking = row">不合适</ElButton>
            <template v-else>—</template>
          </template>
        </ElTableColumn>
      </ElTable>
      <UnfitDialog
        v-if="marking"
        :company="{ id: marking.company_id!, name: marking.name }"
        :reasons="page?.options.unfit_reasons ?? []"
        @close="marking = null"
        @done="marking.company_unfit = $event.unfit_reason_label"
      />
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
