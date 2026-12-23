<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { decideProductionTaskByPmc, fetchProductionTaskOptions } from '@/api/productionTasks';
import { apiErrorMessage } from '@/utils/api-error';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { ProductionTask, ProductionTaskOptions } from '@/types/productionTask';
import { taskWriteResultNotice } from '../../productionTaskDisplay';
import { deliveryMethodLabels, priorityOptions, taxRates } from '../../task-labels';

const props = defineProps<{ task: ProductionTask; etag: string }>();
const emit = defineEmits<{ decided: [result: { data: ProductionTask; etag: string }] }>();

type Mode = 'CONFIRM' | 'RETURN';

const visible = ref(false);
const mode = ref<Mode>('CONFIRM');
const saving = ref(false);
const options = ref<ProductionTaskOptions | null>(null);
const optionsLoading = ref(false);
const optionsError = ref('');
const reason = ref('');

const newForm = (task: ProductionTask) => ({
  follower_ids: task.followers.map(employee => employee.id),
  delivery_date: task.delivery_date,
  includes_tax: task.includes_tax ?? false,
  tax_rate: task.tax_rate ?? null,
  order_tolerance_percent: task.order_tolerance_percent || '0',
  is_repeat_order: task.is_repeat_order ?? false,
  delivery_method: task.delivery_method || 'SINGLE',
  planned_start_date: task.planned_start_date || '',
  planned_end_date: task.planned_end_date || '',
  production_priority: task.production_priority || 'NORMAL',
  production_batch_number: task.production_batch_number || ''
});
type Form = ReturnType<typeof newForm>;
const form = reactive<Form>(newForm(props.task));

watch(
  () => form.includes_tax,
  includesTax => {
    if (!includesTax) form.tax_rate = null;
  }
);

const editable = (field: keyof Form) => props.task.allowed_update_fields?.includes(field) ?? true;

/** 已离职等不在选项里的原跟单员也要显示名字 */
const followerOptions = computed(() => {
  const available = options.value?.employees || [];
  const missing = props.task.followers.filter(
    employee => form.follower_ids.includes(employee.id) && !available.some(item => item.id === employee.id)
  );
  return [...available, ...missing];
});
const ready = computed(() => mode.value === 'RETURN' || Boolean(options.value && !optionsLoading.value));

let latest = 0;
onBeforeUnmount(() => {
  latest += 1;
});

async function loadOptions() {
  latest += 1;
  const request = latest;
  optionsLoading.value = true;
  optionsError.value = '';
  options.value = null;
  try {
    const result = await fetchProductionTaskOptions();
    if (request === latest) options.value = result;
  } catch (cause) {
    if (request === latest) optionsError.value = apiErrorMessage(cause);
  } finally {
    if (request === latest) optionsLoading.value = false;
  }
}

function open(next: Mode) {
  mode.value = next;
  reason.value = '';
  Object.assign(form, newForm(props.task));
  visible.value = true;
  if (next === 'CONFIRM') loadOptions();
}

function invalidTolerance() {
  const text = String(form.order_tolerance_percent).trim();
  const value = Number(text);
  return text === '' || !Number.isFinite(value) || value < 0 || value > 100;
}

/** 只检查本单允许修改的字段；计划日期始终必填 */
function confirmProblem() {
  const checks: Array<[boolean, string]> = [
    [!form.follower_ids.length, '请选择生产跟单员。'],
    [
      editable('delivery_date') && (!form.delivery_date || form.delivery_date < props.task.order_date),
      '请选择不早于下单日期的交期。'
    ],
    [
      editable('tax_rate') && form.includes_tax && !taxRates.includes(form.tax_rate as (typeof taxRates)[number]),
      '含税时请选择税率。'
    ],
    [editable('order_tolerance_percent') && invalidTolerance(), '订单误差必须是 0 到 100 之间的百分比。'],
    [!form.planned_start_date || !form.planned_end_date, '请填写计划开始和计划完工日期。'],
    [form.planned_end_date < form.planned_start_date, '计划完工日期不能早于计划开始日期。']
  ];
  return checks.find(([failed]) => failed)?.[1] ?? '';
}

function confirmPayload() {
  const values = {
    ...form,
    follower_ids: [...form.follower_ids],
    tax_rate: form.includes_tax ? form.tax_rate : null,
    production_batch_number: form.production_batch_number.trim()
  };
  const allowed = Object.entries(values).filter(([field]) => editable(field as keyof Form));
  return { decision: 'CONFIRM' as const, ...(Object.fromEntries(allowed) as typeof values) };
}

async function decide() {
  if (!ready.value || saving.value) return;
  const returning = mode.value === 'RETURN';
  const note = reason.value.trim();
  const problem = returning ? (!note && '请填写退回原因。') || '' : confirmProblem();
  if (problem) {
    ElMessage.warning(problem);
    return;
  }
  saving.value = true;
  try {
    const payload = returning ? { decision: 'RETURN' as const, reason: note } : confirmPayload();
    emit('decided', await decideProductionTaskByPmc(props.task.id, payload, props.etag));
    visible.value = false;
    ElMessage.success(returning ? '已退回修改。' : 'PMC 已确认。');
  } catch (cause) {
    ElMessage.error(taskWriteResultNotice(cause, props.task.task_number, 'PMC 处理') ?? apiErrorMessage(cause));
  } finally {
    saving.value = false;
  }
}

defineExpose({ open, decide, form, reason });
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    :title="mode === 'CONFIRM' ? `PMC 确认 ${task.task_number}` : `退回修改 ${task.task_number}`"
    width="760px"
    destroy-on-close
  >
    <template v-if="mode === 'CONFIRM'">
      <ElAlert v-if="optionsError" class="mb-12px" :title="optionsError" type="error" :closable="false">
        <ElButton link type="primary" @click="loadOptions">重新加载员工选项</ElButton>
      </ElAlert>
      <ElForm label-position="top" class="grid grid-cols-2 gap-x-16px">
        <ElFormItem label="跟单员" required>
          <ElSelect
            v-model="form.follower_ids"
            multiple
            filterable
            placeholder="请选择生产跟单员"
            :loading="optionsLoading"
            :disabled="!ready || !editable('follower_ids')"
          >
            <ElOption v-for="item in followerOptions" :key="item.id" :label="item.display_name" :value="item.id" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="交期日期" required>
          <ElDatePicker
            v-model="form.delivery_date"
            type="date"
            value-format="YYYY-MM-DD"
            :disabled="!editable('delivery_date')"
          />
        </ElFormItem>
        <ElFormItem label="计划开始日期" required>
          <ElDatePicker
            v-model="form.planned_start_date"
            type="date"
            value-format="YYYY-MM-DD"
            :disabled="!editable('planned_start_date')"
          />
        </ElFormItem>
        <ElFormItem label="计划完工日期" required>
          <ElDatePicker
            v-model="form.planned_end_date"
            type="date"
            value-format="YYYY-MM-DD"
            :disabled="!editable('planned_end_date')"
          />
        </ElFormItem>
        <ElFormItem label="优先级">
          <ElSelect v-model="form.production_priority" :disabled="!editable('production_priority')">
            <ElOption v-for="item in priorityOptions" :key="item.value" v-bind="item" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="生产批号">
          <ElInput
            v-model="form.production_batch_number"
            maxlength="50"
            :disabled="!editable('production_batch_number')"
          />
        </ElFormItem>
        <ElFormItem label="是否含税" required>
          <ElSelect v-model="form.includes_tax" :disabled="!editable('includes_tax')">
            <ElOption label="含税" :value="true" />
            <ElOption label="不含税" :value="false" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem v-if="form.includes_tax" label="税率" required>
          <ElSelect v-model="form.tax_rate" placeholder="请选择税率" :disabled="!editable('tax_rate')">
            <ElOption v-for="rate in taxRates" :key="rate" :label="`${rate}%`" :value="rate" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="订单误差" required>
          <ElInput v-model="form.order_tolerance_percent" :disabled="!editable('order_tolerance_percent')">
            <template #append>%</template>
          </ElInput>
        </ElFormItem>
        <ElFormItem label="是否返单" required>
          <ElSelect v-model="form.is_repeat_order" :disabled="!editable('is_repeat_order')">
            <ElOption label="是" :value="true" />
            <ElOption label="否" :value="false" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="交货方式" required>
          <ElSelect v-model="form.delivery_method" :disabled="!editable('delivery_method')">
            <ElOption v-for="(label, value) in deliveryMethodLabels" :key="value" :label="label" :value="value" />
          </ElSelect>
        </ElFormItem>
      </ElForm>
    </template>
    <ElInput
      v-else
      v-model="reason"
      type="textarea"
      :rows="5"
      maxlength="500"
      show-word-limit
      aria-label="退回原因"
      placeholder="请填写需要修改的内容"
    />
    <template #footer>
      <ElButton @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" :disabled="!ready" @click="decide">
        {{ mode === 'CONFIRM' ? '确认通过' : '确认退回' }}
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
