<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Plus, Refresh, Upload } from '@element-plus/icons-vue';
import { fetchLeadCompanies, fetchLeadCompanyOptions, outreachErrorMessage } from '@/api/outreach';
import { useListPage } from '@/hooks/use-list-page';
import { formatDate, formatDateTime } from '@/utils/format';
import ListPage from '@/components/list/list-page.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { useAuthStore } from '@/stores/auth';
import type { ImportBatchDetail, LeadCompany, LeadCompanyOptions } from '@/types/outreach';
import UnfitDialog from '../UnfitDialog.vue';
import { gradeTone, letterTone } from './lead-display';
import { newFilters, toQuery } from './lead-query';
import type { LeadFilters } from './lead-query';
import AssignDialog from './modules/assign-dialog.vue';
import CompanyDetailDialog from './modules/company-detail-dialog.vue';
import ContactFinderDialog from './modules/contact-finder-dialog.vue';
import CreateDialog from './modules/create-dialog.vue';
import GradeDialog from './modules/grade-dialog.vue';
import ImportDialog from './modules/import-dialog.vue';
import LeadFiltersBar from './modules/lead-filters.vue';
import { useLeadBulk } from './use-lead-bulk';
import { useLeadCreate } from './use-lead-create';
import { provideLeadDetail, useLeadDetail } from './use-lead-detail';
import { useLeadPermissions } from './use-lead-permissions';

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const { canView, canCreate, canChange, canGenerate } = useLeadPermissions();

const list = useListPage<LeadCompany, LeadFilters>({
  filters: newFilters,
  ordering: '',
  fetch: state => fetchLeadCompanies(toQuery(state)),
  errorMessage: outreachErrorMessage
});
const { rows, total, loading, error, draft, state, hasFilters } = list;

const options = ref<LeadCompanyOptions | null>(null);

const lead = useLeadDetail(list.load);
provideLeadDetail(lead);
const { detail, detailVisible, finderVisible, unfitVisible, openDetail, reloadDetail, resend, applyUnfit } = lead;
const { selected, bulkBusy, assignForm, bulk, openAssign } = useLeadBulk(rows, list.load);
const { createVisible, saving, createError, form, openCreate, submitCreate } = useLeadCreate(list.search);

const importVisible = ref(false);
const importFileName = ref('');

/** 导入时默认把客户归给自己 */
const myOwnerId = computed(() => {
  const id = String(auth.user?.employee?.id ?? '');
  return options.value?.owners.some(item => item.value === id) ? id : '';
});

function onImported(batch: ImportBatchDetail) {
  importFileName.value = batch.file_name;
  draft.import_batch = batch.id;
  list.search();
}

watch(
  () => draft.import_batch,
  batchId => {
    if (!batchId) importFileName.value = '';
  }
);

async function loadOptions() {
  try {
    options.value = await fetchLeadCompanyOptions();
  } catch {
    // 下拉选项读不到时，列表照常可用
  }
}

/** 工作台、搜索结果、业务助手带着 ?open=客户编号 跳过来 */
function openFromRoute() {
  const { open } = route.query;
  if (canView.value && typeof open === 'string' && open) openDetail({ id: open });
}

watch(() => route.query.open, openFromRoute);
// 关掉窗口就去掉参数，下次从别处点同一家公司才会再打开
watch(detailVisible, visible => {
  if (!visible && route.query.open) router.replace({ query: { ...route.query, open: undefined } });
});

onMounted(() => {
  if (!canView.value) return;
  loadOptions();
  list.load();
  openFromRoute();
});
</script>

<template>
  <ElEmpty v-if="!canView" description="当前账号无权查看客户" :image-size="72" />
  <ListPage v-else title="客户列表">
    <template #actions>
      <template v-if="selected.length">
        <span class="self-center" data-testid="selected-count">已选 {{ selected.length }} 家</span>
        <ElButton v-if="canChange" :loading="bulkBusy" @click="bulk('verify')">重新核验</ElButton>
        <ElButton v-if="canChange" :disabled="bulkBusy" @click="openAssign">改负责人</ElButton>
        <ElButton v-if="canGenerate" type="primary" plain :loading="bulkBusy" @click="bulk('generate')">
          生成开发信
        </ElButton>
        <ElDivider direction="vertical" class="mx-0! h-32px!" />
      </template>
      <ElSelect
        :model-value="state.ordering"
        class="w-168px!"
        aria-label="排序"
        :empty-values="[null, undefined]"
        @update:model-value="list.changeOrdering($event)"
      >
        <ElOption label="排序：最新" value="" />
        <ElOption label="排序：评分高到低" value="score" />
      </ElSelect>
      <ElButton :icon="Refresh" :loading="loading" @click="list.load">刷新</ElButton>
      <ElButton v-if="canCreate" :icon="Upload" @click="importVisible = true">导入名单</ElButton>
      <ElButton v-if="canCreate" type="primary" :icon="Plus" @click="openCreate">新建客户</ElButton>
    </template>

    <template #filters>
      <LeadFiltersBar
        v-model="draft"
        :options="options"
        :import-file-name="importFileName"
        @search="list.search"
        @reset="list.reset"
      />
    </template>

    <ListTable
      class="is-two-line"
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="客户列表加载失败"
      @retry="list.load"
      @selection-change="selected = $event"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn type="selection" width="40" fixed="left" />
      <ElTableColumn label="公司" min-width="176" fixed="left">
        <template #default="{ row }">
          <button type="button" class="company-link" :title="row.name" @click="openDetail(row)">{{ row.name }}</button>
          <span class="block ellipsis-text text-12px text-secondary" :title="row.website_domain">
            {{ row.website_domain || '—' }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="国家" width="52">
        <template #default="{ row }">{{ row.country_code || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="类型" width="84" show-overflow-tooltip>
        <template #default="{ row }">{{ row.company_type_label || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="等级" width="96">
        <template #default="{ row }">
          <StatusTag v-if="row.grade" :tone="gradeTone(row.grade)" :label="row.grade_label" />
          <template v-else>—</template>
          <span v-if="row.grade_source === 'MANUAL'" class="ml-4px text-12px text-secondary">人工</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="评分" width="64" align="right">
        <template #default="{ row }">
          <template v-if="row.score !== null">
            <strong class="font-600">{{ row.score }}</strong>
            <span class="text-12px text-secondary">/{{ row.score_max }}</span>
          </template>
          <template v-else>—</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="核验" width="72">
        <template #default="{ row }">
          <ElTooltip v-if="row.verify_status && row.verify_error" :content="row.verify_error" placement="top">
            <span class="cursor-help text-warning underline underline-dashed">{{ row.verify_status_label }}</span>
          </ElTooltip>
          <template v-else>{{ row.verify_status ? row.verify_status_label : '未核验' }}</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="开发信" width="124">
        <template #default="{ row }">
          <span v-if="!row.letter_stage" class="text-secondary">未生成</span>
          <ElTooltip
            v-else
            :content="row.letter_error || ''"
            :disabled="!row.letter_error || !['FAILED', 'UNDELIVERED'].includes(row.letter_stage)"
          >
            <StatusTag :tone="letterTone(row.letter_stage)" :label="row.letter_stage_label" />
          </ElTooltip>
          <ElButton
            v-if="canGenerate && row.resend_contact"
            class="mt-2px block h-auto! p-0! text-12px!"
            link
            type="primary"
            @click="resend(row)"
          >
            换人重发
          </ElButton>
          <a
            v-if="row.letter_stage === 'NO_EMAIL' && row.contact_form_url"
            class="block text-12px text-primary"
            :href="row.contact_form_url"
            target="_blank"
            rel="noopener noreferrer"
          >
            联系表单
          </a>
        </template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="96">
        <template #default="{ row }">
          {{ row.status_label }}
          <span v-if="row.unfit_reason_label" class="block text-12px text-secondary" :title="row.unfit_note">
            {{ row.unfit_reason_label }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="联系人" prop="contact_count" width="60" align="right" />
      <ElTableColumn label="来源" min-width="84" show-overflow-tooltip>
        <template #default="{ row }">{{ row.source_channel_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="搜索方式" width="92">
        <template #default="{ row }">
          {{ row.search_method_label || '—' }}
          <span v-if="row.search_direction_label" class="block text-12px text-secondary">
            {{ row.search_direction_label }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="负责人" width="72" show-overflow-tooltip>
        <template #default="{ row }">{{ row.owner?.display_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="创建时间" width="96">
        <template #default="{ row }">
          <span :title="formatDateTime(row.created_at)">{{ formatDate(row.created_at) }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="68" fixed="right" align="center">
        <template #default="{ row }">
          <RowActions
            :label="`${row.name} 的操作`"
            :actions="[{ key: 'detail', label: '查看' }]"
            @select="openDetail(row)"
          />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '没有符合当前条件的客户' : '还没有客户' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
        <ElButton v-else-if="canCreate" type="primary" @click="importVisible = true">导入名单</ElButton>
      </template>
    </ListTable>

    <CompanyDetailDialog :can-find="Boolean(options?.contact_finders?.length)" />
    <GradeDialog :grades="options?.grades ?? []" />
    <UnfitDialog
      v-if="detail && unfitVisible"
      :company="detail"
      :reasons="options?.unfit_reasons ?? []"
      @close="unfitVisible = false"
      @done="applyUnfit"
    />
    <ContactFinderDialog
      v-if="detail"
      v-model="finderVisible"
      :company-id="detail.id"
      :company-name="detail.name"
      @added="reloadDetail"
    />
    <AssignDialog
      v-model="assignForm.visible"
      v-model:owner-id="assignForm.ownerId"
      :owners="options?.owners ?? []"
      :count="selected.length"
      :busy="bulkBusy"
      :error="assignForm.error"
      @submit="bulk('assign', assignForm.ownerId || null)"
    />
    <ImportDialog
      v-model="importVisible"
      :owners="options?.owners ?? []"
      :default-owner-id="myOwnerId"
      @imported="onImported"
    />
    <CreateDialog
      v-model="createVisible"
      v-model:form="form"
      :company-types="options?.company_types ?? []"
      :saving="saving"
      :error="createError"
      @submit="submitCreate"
    />
  </ListPage>
</template>

<style scoped lang="scss">
.company-link {
  display: block;
  max-width: 100%;
  overflow: hidden;
  color: var(--erp-color-selected-text);
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;

  &:hover {
    text-decoration: underline;
  }
}
</style>
