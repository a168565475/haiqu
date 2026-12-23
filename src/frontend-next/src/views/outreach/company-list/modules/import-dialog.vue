<script setup lang="ts">
import { computed } from 'vue';
import { Download, Upload } from '@element-plus/icons-vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { ImportBatchDetail, OutreachChoice } from '@/types/outreach';
import { useLeadImport } from '../use-lead-import';
import ImportGroups from './import-groups.vue';
import ImportSetup from './import-setup.vue';

const props = defineProps<{ owners: OutreachChoice[]; defaultOwnerId: string }>();
const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ imported: [batch: ImportBatchDetail] }>();

const {
  ownerId,
  file,
  batch,
  busy,
  errorText,
  imported,
  upload,
  changeMapping,
  decide,
  changeSource,
  changeOwner,
  confirm,
  cancel,
  template
} = useLeadImport({
  visible,
  defaultOwnerId: () => props.defaultOwnerId,
  onImported: result => emit('imported', result)
});

function pickFile(uploadFile: { raw?: File }) {
  file.value = uploadFile.raw ?? null;
}

const problemRows = computed(() =>
  (batch.value?.analysis.rows ?? []).filter(row => row.problems.length || row.warnings.length)
);

/** 不能确认时告诉用户还差哪一步 */
const blockedReason = computed(() => {
  const analysis = batch.value?.analysis;
  if (!analysis || analysis.ready) return '';
  if (analysis.missing.length) return '请先选好“公司名称”对应哪一列';
  if (analysis.counts.undecided) return `还有 ${analysis.counts.undecided} 家疑似重复没选处理方式`;
  return '没有可导入的公司';
});

const sourceName = computed(
  () => batch.value?.source_options.find(item => item.value === batch.value?.source_channel_id)?.label || '—'
);

const resultFacts = computed(() => {
  const result = batch.value?.result ?? {};
  return [
    { label: '新建公司', value: result.companies_created ?? 0 },
    { label: '并入已有', value: result.companies_merged ?? 0 },
    { label: '新联系人', value: result.contacts_created ?? 0 },
    { label: '已有联系人', value: result.contacts_skipped ?? 0 },
    { label: '跳过公司', value: result.companies_skipped ?? 0 }
  ];
});
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    title="导入名单"
    :width="batch && !imported ? 1120 : 640"
    :auto-max-height-ratio="0.9"
    :close-on-click-modal="false"
  >
    <div v-loading="busy">
      <ElAlert v-if="errorText" class="mb-12px!" type="error" show-icon :closable="false" :title="errorText" />

      <ElForm v-if="!batch" label-position="top" @submit.prevent>
        <ElFormItem label="文件" required>
          <div class="w-full flex flex-wrap items-start gap-12px">
            <ElUpload
              class="min-w-200px"
              :auto-upload="false"
              :limit="1"
              accept=".xlsx,.csv"
              :on-change="pickFile"
              :on-remove="() => (file = null)"
            >
              <ElButton :icon="Upload">选择 Excel / CSV</ElButton>
            </ElUpload>
            <ElButton link type="primary" class="h-32px" :icon="Download" @click="template">下载模板</ElButton>
          </div>
        </ElFormItem>
        <ElFormItem label="负责人">
          <ElSelect v-model="ownerId" class="w-200px!" clearable filterable placeholder="没有负责人">
            <ElOption v-for="item in owners" :key="item.value" :label="item.label" :value="item.value" />
          </ElSelect>
        </ElFormItem>
        <p class="text-secondary">上传后先预览，确认后才会写入客户列表。</p>
      </ElForm>

      <section v-else-if="imported" data-testid="import-result">
        <h3 class="mb-12px text-15px text-success font-600">导入完成：{{ batch.file_name }}</h3>
        <dl class="grid grid-cols-5 gap-12px">
          <div v-for="item in resultFacts" :key="item.label">
            <dt class="text-secondary">{{ item.label }}</dt>
            <dd class="text-20px font-600 leading-28px">{{ item.value }}</dd>
          </div>
        </dl>
        <p class="mt-12px text-secondary">负责人：{{ batch.owner_name || '—' }} · 来源：{{ sourceName }}</p>
      </section>

      <div v-else class="flex-col gap-20px">
        <ImportSetup
          :batch="batch"
          :owners="owners"
          @change-owner="changeOwner"
          @change-source="changeSource"
          @change-mapping="changeMapping"
        />
        <ImportGroups :batch="batch" @decide="decide" />
        <section v-if="problemRows.length">
          <h3 class="mb-8px text-15px font-600">问题和提醒</h3>
          <ElTable :data="problemRows" row-key="index" max-height="220">
            <ElTableColumn label="行" width="60">
              <template #default="{ row }">{{ row.index + 1 }}</template>
            </ElTableColumn>
            <ElTableColumn label="公司" prop="company_name" min-width="160" show-overflow-tooltip />
            <ElTableColumn label="邮箱" prop="email" min-width="180" show-overflow-tooltip />
            <ElTableColumn label="说明" min-width="320">
              <template #default="{ row }">
                <span v-for="item in row.problems" :key="item" class="mr-10px text-danger">{{ item }}</span>
                <span v-for="item in row.warnings" :key="item" class="mr-10px text-warning">{{ item }}</span>
              </template>
            </ElTableColumn>
          </ElTable>
        </section>
      </div>
    </div>

    <template #footer>
      <template v-if="!batch">
        <ElButton @click="visible = false">取消</ElButton>
        <ElButton type="primary" :loading="busy" @click="upload">上传预览</ElButton>
      </template>
      <ElButton v-else-if="imported" type="primary" @click="visible = false">完成</ElButton>
      <div v-else class="flex-y-center justify-end gap-8px">
        <span v-if="blockedReason" class="mr-8px text-warning" data-testid="import-blocked">{{ blockedReason }}</span>
        <ElButton :disabled="busy" @click="cancel">放弃导入</ElButton>
        <ElButton type="primary" :loading="busy" :disabled="!batch.analysis.ready" @click="confirm">确认导入</ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>
