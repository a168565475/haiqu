<script setup lang="ts">
import { computed, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { adjustPendingWorkReport } from '@/api/workshopReporting';
import { apiErrorMessage } from '@/utils/api-error';
import type { PendingWorkReport } from '@/types/workshopReporting';

/** 员工打卡报的一条数量：核实前主管能改，原来报的留在下面 */
const props = defineProps<{ row: PendingWorkReport; editable: boolean; unit?: string }>();
const emit = defineEmits<{ changed: [] }>();
/** 正在改的是哪一条；整张单一次只改一条，没改完不能提交 */
const editing = defineModel<string>('editing', { default: '' });
const value = ref<number>();
const saving = ref(false);
const mine = computed(() => editing.value === props.row.id);
const adjusted = computed(() => typeof props.row.reported_quantity === 'number');

function start() {
  value.value = props.row.quantity;
  editing.value = props.row.id;
}
function cancel() {
  editing.value = '';
}

async function save() {
  if (saving.value) return;
  if (typeof value.value !== 'number') {
    ElMessage.warning('填上改成多少。不算他的填 0。');
    return;
  }
  if (value.value === props.row.quantity) {
    cancel();
    return;
  }
  saving.value = true;
  try {
    const { notice } = await adjustPendingWorkReport(props.row, value.value);
    cancel();
    // 往少了改的照存，还超出的说一声：别的人可能也报多了
    if (notice) ElMessage.warning(`改好了，不过还是超出：${notice}`);
    emit('changed');
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, { fallback: '没有改成，请再试一次。' }));
    // 别人刚改过或刚核实了：手上这条已经旧了，重新取
    if ([404, 409, 412].includes((error as { response?: { status?: number } }).response?.status ?? 0)) {
      cancel();
      emit('changed');
    }
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <div class="flex flex-col items-end gap-2px">
    <div v-if="mine" class="flex-y-center gap-6px">
      <ElInputNumber
        v-model="value"
        class="w-72px!"
        size="small"
        :min="0"
        :precision="0"
        :controls="false"
        :disabled="saving"
        :aria-label="`${row.employee_name}的数量`"
        @keydown.enter.prevent="save"
        @keydown.esc.stop="cancel"
      />
      <ElButton class="ml-0!" link type="primary" :loading="saving" @click="save">保存</ElButton>
      <ElButton class="ml-0!" link :disabled="saving" @click="cancel">取消</ElButton>
    </div>
    <div v-else class="flex-y-center gap-6px">
      <b class="font-600">{{ unit ? `${row.quantity} ${unit}` : row.quantity }}</b>
      <ElButton
        v-if="editable"
        class="ml-0!"
        link
        type="primary"
        :disabled="Boolean(editing)"
        :aria-label="`改${row.employee_name}的数量`"
        @click="start"
      >
        改
      </ElButton>
    </div>
    <small v-if="adjusted" class="text-12px text-secondary">
      原报 {{ row.reported_quantity }}，{{ row.adjusted_by_name }}改
    </small>
  </div>
</template>
