<script setup lang="ts">
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import StatusTag from '@/components/list/status-tag.vue';
import type { LeadCompanyDetail, OutreachContact } from '@/types/outreach';
import { canWriteLetter, generateStepLabel, isRunning } from '../lead-display';
import { useLeadDetailContext } from '../use-lead-detail';
import { useLeadPermissions } from '../use-lead-permissions';
import SuperLetterDialog from './super-letter-dialog.vue';

const props = defineProps<{ company: LeadCompanyDetail; canFind: boolean }>();

const router = useRouter();
const { finderVisible, generatingId, generate, reloadAll } = useLeadDetailContext();
const { canChange, canGenerate } = useLeadPermissions();

const superContact = ref<OutreachContact | null>(null);

const openSequence = (id: string) => router.push({ name: 'outreach-sequence-review', params: { id } });
</script>

<template>
  <section>
    <header class="mb-8px min-h-28px flex-y-center justify-between">
      <h3 class="text-15px font-600">联系人</h3>
      <ElButton v-if="canChange && props.company.website_domain && canFind" size="small" @click="finderVisible = true">
        查联系人
      </ElButton>
    </header>
    <ElTable :data="props.company.contacts" row-key="id" empty-text="还没有联系人">
      <ElTableColumn label="姓名" min-width="110" show-overflow-tooltip>
        <template #default="{ row }">{{ row.full_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="职位" min-width="130" show-overflow-tooltip>
        <template #default="{ row }">{{ row.title || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="邮箱" min-width="200" show-overflow-tooltip>
        <template #default="{ row }">{{ row.email || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="邮箱状态" width="140">
        <template #default="{ row }">
          <ElTooltip :content="row.email_check_detail" :disabled="!row.email_check_detail" placement="top">
            <span :class="{ 'text-danger': row.email_status === 'INVALID' }">{{ row.email_status_label }}</span>
          </ElTooltip>
          <StatusTag v-if="row.is_generic_email" class="ml-6px" tone="neutral" label="通用" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="开发信" width="264">
        <template #default="{ row }">
          <div class="flex-y-center gap-10px">
            <ElButton v-if="row.sequence" link type="primary" @click="openSequence(row.sequence.id)">
              {{ row.sequence.status_label }}
            </ElButton>
            <ElButton
              v-if="canGenerate && canWriteLetter(props.company, row)"
              size="small"
              type="primary"
              plain
              :loading="generatingId === row.id"
              :disabled="Boolean(generatingId)"
              @click="generate(row)"
            >
              生成开发信
            </ElButton>
            <ElButton
              v-if="canGenerate && canWriteLetter(props.company, row)"
              class="ml-0!"
              size="small"
              :disabled="Boolean(generatingId)"
              @click="superContact = row"
            >
              超级开发信
            </ElButton>
            <span v-if="isRunning(row.generate_status)" class="text-secondary">{{ generateStepLabel(row) }}</span>
            <ElTooltip v-else-if="row.generate_status === 'FAILED'" :content="row.generate_error" placement="top">
              <span class="cursor-help text-danger underline underline-dashed">生成失败</span>
            </ElTooltip>
            <span
              v-if="!row.sequence && !row.generate_status && !(canGenerate && canWriteLetter(props.company, row))"
              class="text-secondary"
            >
              —
            </span>
          </div>
        </template>
      </ElTableColumn>
    </ElTable>
    <SuperLetterDialog
      v-if="superContact"
      :company-id="props.company.id"
      :company-name="props.company.name"
      :contact="superContact"
      @close="superContact = null"
      @started="reloadAll"
    />
    <p v-if="generatingId" class="mt-8px text-primary">
      AI 正在研究这家公司并填写开发信，大约需要半分钟到一分钟，请不要关闭…
    </p>
  </section>
</template>
