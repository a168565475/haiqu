<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { fetchDirectReceivingTasks } from '@/api/inventory';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { DirectReceivingTask } from '@/types/inventory';

/** 列表里找不到的任务单在这里按单号找：选了任务就进收货页，各类材料在一张表上收 */
const visible = defineModel<boolean>({ required: true });
const router = useRouter();
const tasks = ref<DirectReceivingTask[]>([]);
const task = ref<DirectReceivingTask>();
const loading = ref(false);
const error = ref('');
let latest = 0;

async function search(keyword: string) {
  latest += 1;
  const request = latest;
  loading.value = true;
  error.value = '';
  try {
    const result = await fetchDirectReceivingTasks(keyword.trim());
    if (request === latest) tasks.value = result;
  } catch {
    if (request !== latest) return;
    tasks.value = [];
    error.value = '生产任务单加载失败，请重新查询。';
  } finally {
    if (request === latest) loading.value = false;
  }
}

function chooseTask(id: string) {
  task.value = tasks.value.find(item => item.id === id);
}

function open() {
  if (!task.value?.receiving_sections.length) return;
  visible.value = false;
  router.push({ name: 'material-purchase-direct-inbound', params: { taskId: task.value.id } });
}

onMounted(() => search(''));
</script>

<template>
  <AppWindowDialog v-model="visible" title="直接入库" :width="560" :minimizable="false">
    <ElForm label-position="top" class="flex-col gap-4px">
      <ElFormItem label="生产任务单号" required>
        <ElSelect
          :model-value="task?.id"
          class="w-280px!"
          filterable
          remote
          clearable
          :loading="loading"
          :remote-method="search"
          aria-label="生产任务单号"
          placeholder="搜索生产任务单号"
          no-data-text="暂无可入库任务"
          @change="chooseTask"
        >
          <ElOption v-for="row in tasks" :key="row.id" :value="row.id" :label="row.task_number" />
        </ElSelect>
      </ElFormItem>
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon>
        <ElButton link type="primary" @click="search('')">重试</ElButton>
      </ElAlert>
      <p v-if="task && !task.receiving_sections.length" class="text-secondary">该任务暂无可入库材料。</p>
    </ElForm>
    <template #footer>
      <ElButton @click="visible = false">取消</ElButton>
      <ElButton type="primary" :disabled="!task?.receiving_sections.length" @click="open">去收货</ElButton>
    </template>
  </AppWindowDialog>
</template>
