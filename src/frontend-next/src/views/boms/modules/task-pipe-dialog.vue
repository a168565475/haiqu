<script setup lang="ts">
import { computed, ref } from 'vue';
import { ArrowRight } from '@element-plus/icons-vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { TaskPipeGroup } from '@/types/bom';
import { useTaskPipeAllowance } from './use-task-pipe-allowance';

/** 整单管材预览：看每种原管的需求，并填写整单余量 */
const props = defineProps<{
  bomId: string;
  /** 有内容时只能看不能填，例如编辑页还有没保存的修改 */
  readonlyReason?: string;
}>();
const emit = defineEmits<{ close: []; saved: [] }>();

const {
  data,
  loadError,
  saveError,
  saving,
  drafts,
  canEdit,
  missingBoms,
  shownGroups,
  totals,
  canSave,
  load,
  lockedReason,
  setDraft,
  save,
  confirmClose
} = useTaskPipeAllowance(
  () => props.bomId,
  () => emit('saved')
);

const editable = computed(() => canEdit.value && !props.readonlyReason);
const hasEditableGroup = computed(() => editable.value && data.value?.groups.some(group => !lockedReason(group)));
const knownKinds = computed(() => data.value?.groups.filter(group => !group.identity_pending).length ?? 0);
/** 只写有数的部分，全部建好时不再写“0 款未建” */
const bomSummary = computed(() => {
  if (!data.value) return '';
  const { product_count: products, draft_count: drafted, verified_count: verified } = data.value;
  return [
    `共 ${products} 款`,
    verified && `${verified} 份 BOM 已确认`,
    drafted && `${drafted} 份 BOM 待确认`,
    missingBoms.value && `${missingBoms.value} 款未建 BOM`
  ]
    .filter(Boolean)
    .join('，');
});

const expanded = ref(new Set<string>());
const formatter = new Intl.NumberFormat('zh-CN');
const bars = (value: number | null) => (value === null ? '待核' : formatter.format(value));
const partNames = (group: TaskPipeGroup) => [...new Set(group.boms.flatMap(bom => bom.part_names))].join('、');
const target = (group: TaskPipeGroup) => {
  const last = group.boms.at(-1);
  return last ? last.color || last.bom_number : '';
};

function toggle(id: string) {
  if (expanded.value.has(id)) expanded.value.delete(id);
  else expanded.value.add(id);
}

async function close() {
  if (await confirmClose()) emit('close');
}
</script>

<template>
  <AppWindowDialog :model-value="true" title="整单管材预览" width="960px" :before-close="close">
    <div v-if="loadError" role="alert">
      {{ loadError }}
      <ElButton link type="primary" @click="load">重新加载</ElButton>
    </div>
    <p v-else-if="!data" role="status">正在读取已保存的 BOM…</p>
    <template v-else>
      <header class="mb-16px flex flex-wrap items-center justify-between gap-12px">
        <div>
          <strong>生产任务单号 {{ data.task_number }}</strong>
          <p class="mt-4px text-13px text-secondary">
            {{ bomSummary }}
          </p>
        </div>
        <div class="grid text-right text-13px">
          <span>{{ knownKinds }} 种已匹配原管 · {{ data.totals.pending_lines ? '已知含余量合计' : '含余量合计' }}</span>
          <strong class="text-22px tabular-nums" data-testid="pipe-total">{{ bars(totals.known) }} 根</strong>
        </div>
      </header>

      <ElAlert
        v-if="canEdit && readonlyReason"
        class="notice"
        type="warning"
        :title="readonlyReason"
        :closable="false"
      />
      <ElAlert
        v-else-if="hasEditableGroup && missingBoms"
        class="notice"
        type="warning"
        :title="`还有 ${missingBoms} 款没建 BOM，建议全部建好后再填余量。`"
        :closable="false"
      />
      <ElAlert v-if="saveError" class="notice" type="error" :title="saveError" :closable="false">
        <ElButton size="small" @click="load">重新加载</ElButton>
      </ElAlert>
      <p v-if="data.totals.pending_lines" class="mb-12px text-warning">
        另有 {{ data.totals.pending_lines }} 行根数待补。
      </p>

      <div v-if="shownGroups.length" class="overflow-x-auto">
        <table aria-label="各规格已保存原管需求">
          <thead>
            <tr>
              <th>原管规格 / 部位</th>
              <th>原管长度（米）</th>
              <th>需求（根）</th>
              <th class="allowance">整单余量（根）</th>
              <th>含余量（根）</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="group in shownGroups" :key="group.id">
              <tr>
                <th scope="row">
                  <button
                    type="button"
                    class="expand"
                    :aria-expanded="expanded.has(group.id)"
                    @click="toggle(group.id)"
                  >
                    <ElIcon><ArrowRight /></ElIcon>
                    <span>
                      {{ group.specification || '规格待补' }}
                      <small>{{ partNames(group) }}{{ group.identity_pending ? ' · 原管待核' : '' }}</small>
                    </span>
                  </button>
                </th>
                <td>{{ group.length_m || '待核' }}</td>
                <td>{{ bars(group.base_bars) }}</td>
                <td class="allowance">
                  <template v-if="editable && !lockedReason(group)">
                    <ElInput
                      class="allowance-input"
                      :model-value="drafts[group.id]"
                      inputmode="numeric"
                      placeholder="填 0 不加"
                      :disabled="saving"
                      :aria-label="`${group.specification || partNames(group)} ${group.length_m || ''} 米整单余量`"
                      @update:model-value="setDraft(group.id, $event)"
                      @focus="($event.target as HTMLInputElement).select()"
                      @keydown.enter.prevent="save"
                    />
                    <small>加在最后一款：{{ target(group) }}</small>
                  </template>
                  <template v-else>
                    {{ bars(group.allowance_bars) }}
                    <small v-if="editable">{{ lockedReason(group) }}</small>
                  </template>
                </td>
                <td>
                  <b>{{ bars(group.total_bars) }}</b>
                </td>
              </tr>
              <template v-if="expanded.has(group.id)">
                <tr v-for="bom in group.boms" :key="bom.bom_number" class="detail">
                  <td>
                    {{ bom.color || '颜色待补' }} · {{ bom.part_names.join('、') }}
                    <small>{{ bom.bom_number }}</small>
                  </td>
                  <td></td>
                  <td>{{ bars(bom.base_bars) }}</td>
                  <td>{{ bars(bom.allowance_bars) }}</td>
                  <td>{{ bars(bom.total_bars) }}</td>
                </tr>
              </template>
            </template>
          </tbody>
          <tfoot>
            <tr>
              <th scope="row" colspan="2">合计</th>
              <td>{{ bars(totals.base_bars) }}</td>
              <td>{{ bars(totals.allowance_bars) }}</td>
              <td>{{ bars(totals.total_bars) }}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <ElEmpty v-else description="已保存的 BOM 暂无需要采购的原管" :image-size="60" />
    </template>
    <template v-if="hasEditableGroup" #footer>
      <div class="flex-y-center gap-12px">
        <span v-if="data?.verified_count" class="text-13px text-secondary">已确认的 BOM 保存后仍是已确认。</span>
        <ElButton class="ml-auto" :disabled="saving" @click="close">关闭</ElButton>
        <ElButton class="ml-0!" type="primary" :loading="saving" :disabled="!canSave" @click="save">保存余量</ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.notice {
  margin-bottom: 12px;
}

table {
  width: 100%;
  min-width: 640px;
  border-collapse: collapse;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}

th,
td {
  padding: 9px 10px;
  text-align: right;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

th:first-child,
td:first-child {
  text-align: left;
}

thead,
tfoot {
  background: var(--erp-table-header-background);
}

tfoot {
  font-weight: 600;
}

small {
  display: block;
  margin-top: 2px;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  font-weight: normal;
}

.allowance {
  width: 176px;
}

.allowance-input {
  width: 96px;

  :deep(input) {
    text-align: right;
  }
}

.expand {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 2px;
  border: 0;
  color: inherit;
  background: none;
  font: inherit;
  text-align: left;
  cursor: pointer;

  &[aria-expanded='true'] .el-icon {
    transform: rotate(90deg);
  }
}

.detail {
  background: var(--el-fill-color-lighter);

  > td:first-child {
    padding-left: 34px;
  }
}
</style>
