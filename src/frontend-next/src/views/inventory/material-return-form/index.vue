<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import type { SelectInstance } from 'element-plus';
import { Guide, Plus } from '@element-plus/icons-vue';
import { useGuidedFields } from '@/hooks/use-guided-start';
import { focusTableInputBelow } from '@/utils/tableInputFocus';
import { useGuideSwitch } from '@/components/guide/guide-start';
import FormActions from '@/components/page/form-actions.vue';
import PagePanel from '@/components/page/page-panel.vue';
import SourceColumns from '../material-return-list/modules/source-columns.vue';
import SourcePicker from './modules/source-picker.vue';
import { requiresWeight, selectZone, zoneKey, zoneLabel } from './return-line';
import type { ReturnDraftLine } from './return-line';
import { useReturnForm, useReturnTasks } from './use-return-form';

/** 点了引导才加载 */
const ReturnGuide = defineAsyncComponent(() => import('./return-guide.vue'));

const router = useRouter();
const { guiding, closeGuide } = useGuideSwitch(() => true);
const taskSelect = ref<SelectInstance>();
const picker = ref<InstanceType<typeof SourcePicker>>();

const { tasks, searchingTasks, taskError, searchTasks } = useReturnTasks();
const returnForm = useReturnForm();
const {
  taskId,
  sources,
  etag,
  loading,
  saving,
  error,
  lines,
  submitted,
  locked,
  loadSources,
  changeTask,
  applySelection,
  removeLine,
  submit
} = returnForm;

const showWeight = computed(() => lines.value.some(requiresWeight));
const submitText = computed(() => (submitted.value && !saving.value ? '重试登记' : '确认退料入库'));
/** 插槽里的行类型是公共的 ReturnSource，这里都是本页的草稿行 */
const draftLine = (row: unknown) => row as ReturnDraftLine;

function openPicker() {
  picker.value?.open(lines.value.map(row => row.source_id));
}

useGuidedFields(
  [{ select: () => taskSelect.value, filled: () => Boolean(taskId.value) }],
  () => tasks.value.length > 0
);
onMounted(() => searchTasks());
</script>

<template>
  <section class="h-full flex-col" aria-label="登记退料" data-testid="return-form">
    <div class="min-h-0 flex-col flex-1 gap-12px overflow-auto pb-12px">
      <header class="flex-y-center shrink-0 gap-12px">
        <h1 class="text-20px font-600 leading-28px">登记退料</h1>
        <ElButton v-if="!guiding" :icon="Guide" @click="guiding = true">教我填</ElButton>
      </header>

      <PagePanel class="shrink-0" title="基本信息">
        <div class="flex-y-center gap-12px">
          <label for="return-task">生产任务单号</label>
          <ElSelect
            id="return-task"
            ref="taskSelect"
            class="w-260px!"
            :model-value="taskId"
            aria-label="生产任务单号"
            filterable
            remote
            :remote-method="searchTasks"
            :loading="searchingTasks"
            :disabled="locked"
            placeholder="选择或搜索生产任务单号"
            @change="changeTask"
          >
            <ElOption v-for="task in tasks" :key="task.id" :label="task.task_number" :value="task.id" />
          </ElSelect>
        </div>
        <ElAlert v-if="taskError" class="mt-12px!" :title="taskError" type="error" :closable="false">
          <ElButton link type="primary" @click="searchTasks()">重试</ElButton>
        </ElAlert>
      </PagePanel>

      <PagePanel v-loading="loading" class="shrink-0" title="退料明细" :note="`共 ${lines.length} 项`" flush>
        <template #actions>
          <ElButton
            :icon="Plus"
            :disabled="!taskId || !etag || locked"
            data-testid="add-return-lines"
            @click="openPicker"
          >
            添加退料材料
          </ElButton>
        </template>
        <div data-testid="return-lines" @keydown.down="focusTableInputBelow">
          <ElTable
            :data="lines"
            row-key="source_id"
            :empty-text="taskId ? '请点“添加退料材料”选择本次退料的材料或半成品' : '请先选择生产任务单'"
          >
            <SourceColumns :rows="lines" quantities show-section>
              <template #receiving-zone="{ row }">
                <ElSelect
                  :model-value="draftLine(row).zoneKey"
                  :aria-label="`${row.material_name}收货库区`"
                  :disabled="locked || !row.receiving_zones?.length"
                  :placeholder="row.receiving_zones?.length ? '选择收货库区' : '无可用收货库区'"
                  @update:model-value="selectZone(draftLine(row), $event)"
                >
                  <ElOption
                    v-for="zone in row.receiving_zones"
                    :key="zoneKey(zone)"
                    :value="zoneKey(zone)"
                    :label="zoneLabel(zone)"
                  />
                </ElSelect>
              </template>
            </SourceColumns>
            <ElTableColumn label="本次退料数量" width="124" fixed="right">
              <template #default="{ row }">
                <ElInput
                  v-model="row.quantity"
                  class="w-100px!"
                  :inputmode="row.integer_required ? 'numeric' : 'decimal'"
                  :disabled="locked"
                  :aria-label="`${row.material_name}本次退料数量`"
                />
              </template>
            </ElTableColumn>
            <ElTableColumn v-if="showWeight" label="实收重量（kg）" width="124" fixed="right">
              <template #default="{ row }">
                <ElInput
                  v-if="requiresWeight(row)"
                  v-model="row.weight_quantity"
                  class="w-100px!"
                  inputmode="decimal"
                  :disabled="locked"
                  :aria-label="`${row.material_name}实收重量`"
                />
              </template>
            </ElTableColumn>
            <ElTableColumn label="操作" width="72" fixed="right">
              <template #default="{ row }">
                <ElButton link type="danger" :disabled="locked" @click="removeLine(row.source_id)">移除</ElButton>
              </template>
            </ElTableColumn>
          </ElTable>
        </div>
      </PagePanel>
    </div>

    <ElAlert v-if="error" class="shrink-0" type="error" :closable="false" role="alert">
      <span>{{ error }}</span>
      <ElButton v-if="taskId && !etag" link type="primary" :disabled="loading" @click="loadSources">重新读取</ElButton>
    </ElAlert>
    <FormActions
      class="shrink-0"
      :submit-text="submitText"
      :submitting="saving"
      :disabled="!lines.length || !etag || loading"
      @submit="submit"
      @cancel="router.push({ name: 'material-returns' })"
    />

    <SourcePicker ref="picker" :sources="sources" @confirm="applySelection" />
    <ReturnGuide v-if="guiding" :form="returnForm" :picker="picker" @close="closeGuide" />
  </section>
</template>
