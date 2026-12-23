<script setup lang="ts">
import { computed, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { cancelProductionTask, fetchProductionTask, finishProductionTask } from '@/api/productionTasks';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { ProductionTaskListItem } from '@/types/productionTask';
import { taskErrorMessage } from '../task-error';
import { useTaskAccess } from '../use-task-access';
import type { LifecycleAction } from '../use-task-access';

type Target = Pick<ProductionTaskListItem, 'id' | 'task_number' | 'status' | 'allowed_permissions' | 'sales_order_id'>;

const emit = defineEmits<{ done: [] }>();

const texts = {
  cancel: { title: '取消订单', reason: '取消原因', confirm: '确认取消' },
  finish: { title: '结束订单', reason: '结束原因', confirm: '确认结束' }
};

const { canChangeLifecycle } = useTaskAccess();
const visible = ref(false);
const loading = ref(false);
const action = ref<LifecycleAction>('cancel');
const target = ref<Target | null>(null);
const requiredQuantity = ref('0');
const form = reactive({ reason: '', actual: '0', good: '0' });

const text = computed(() => texts[action.value]);
/** 来自销售订单的任务，完结时要登记实际数量和合格数量 */
const linkedFinish = computed(() => action.value === 'finish' && Boolean(target.value?.sales_order_id));

function show(task: Target, nextAction: LifecycleAction, quantity = '0') {
  action.value = nextAction;
  target.value = task;
  requiredQuantity.value = quantity;
  Object.assign(form, { reason: '', actual: quantity, good: quantity });
  visible.value = true;
}

async function open(task: Target, nextAction: LifecycleAction) {
  if (loading.value || !canChangeLifecycle(task, nextAction)) return;
  if (nextAction === 'cancel' || !task.sales_order_id) {
    show(task, nextAction);
    return;
  }
  loading.value = true;
  try {
    const { data } = await fetchProductionTask(task.id);
    if (canChangeLifecycle(data, 'finish')) show(data, 'finish', data.total_quantity);
    else ElMessage.warning('当前任务不可完结，请刷新后重试。');
  } catch (error) {
    ElMessage.error(taskErrorMessage(error));
  } finally {
    loading.value = false;
  }
}

function missingReason(): string {
  if (form.reason.trim()) return '';
  if (!linkedFinish.value) return `请填写${text.value.reason}。`;
  return Number(form.good) < Number(requiredQuantity.value)
    ? '合格数量不足时必须填写异常完结原因（责任提示：PMC）。'
    : '';
}

async function submit() {
  const task = target.value;
  if (!task || loading.value || !canChangeLifecycle(task, action.value)) return;
  const problem = missingReason();
  if (problem) {
    ElMessage.warning(problem);
    return;
  }

  loading.value = true;
  try {
    const { data, etag } = await fetchProductionTask(task.id);
    if (!canChangeLifecycle(data, action.value)) {
      ElMessage.warning('任务状态或操作权限已变化，请刷新后重试。');
      return;
    }
    const reason = form.reason.trim();
    if (action.value === 'cancel') await cancelProductionTask(task.id, reason, etag);
    else if (data.sales_order_id) {
      await finishProductionTask(task.id, reason, etag, {
        actual_quantity: form.actual,
        actual_good_quantity: form.good
      });
    } else await finishProductionTask(task.id, reason, etag);
    visible.value = false;
    ElMessage.success(`${text.value.title}成功。`);
    emit('done');
  } catch (error) {
    ElMessage.error(taskErrorMessage(error));
  } finally {
    loading.value = false;
  }
}

defineExpose({ open });
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    :title="text.title"
    width="480px"
    :close-on-click-modal="!loading"
    :close-on-press-escape="!loading"
  >
    <p class="mb-12px">
      任务单：
      <strong class="font-600">{{ target?.task_number }}</strong>
    </p>
    <ElForm label-position="top" @submit.prevent>
      <div v-if="linkedFinish" class="grid grid-cols-2 gap-12px">
        <ElFormItem label="实际生产数量"><ElInput v-model="form.actual" /></ElFormItem>
        <ElFormItem label="合格数量"><ElInput v-model="form.good" /></ElFormItem>
      </div>
      <ElFormItem :label="linkedFinish ? '异常完结原因（正常足量可不填）' : text.reason" :required="!linkedFinish">
        <ElInput
          v-model="form.reason"
          type="textarea"
          :rows="3"
          maxlength="500"
          show-word-limit
          :placeholder="linkedFinish ? '短交或提前关闭时必须填写' : `请填写${text.reason}`"
        />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton :disabled="loading" @click="visible = false">暂不操作</ElButton>
      <ElButton :type="action === 'cancel' ? 'danger' : 'primary'" :loading="loading" @click="submit">
        {{ text.confirm }}
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
