<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchRobot, saveRobot, tryRobot } from '@/api/businessPurchasing';
import { formatDateTime } from '@/utils/format';
import type { RobotSetting } from '@/types/businessPurchasing';
import { bizError } from '../../shared/biz-access';
import { useSaving } from '../use-saving';

/** 样品费申请发到哪个钉钉群。地址和密钥存了就不再显示，留空就是不改 */
const robot = ref<RobotSetting>();
const error = ref('');
const { saving, run } = useSaving();
const form = reactive({ enabled: false, webhook: '', secret: '' });

function show(data: RobotSetting) {
  robot.value = data;
  Object.assign(form, { enabled: data.enabled, webhook: '', secret: '' });
}
async function load() {
  error.value = '';
  try {
    show(await fetchRobot());
  } catch (cause) {
    error.value = bizError(cause, '钉钉群设置加载失败，请重试。');
  }
}
const save = () => run(async () => show(await saveRobot({ ...form })), '钉钉群设置已保存。');

const trying = ref(false);
async function tryOut() {
  trying.value = true;
  try {
    await tryRobot();
    ElMessage.success('发出去了，到群里看一下。');
  } catch (cause) {
    ElMessage.error(bizError(cause, '没发出去，请重试。'));
  } finally {
    trying.value = false;
  }
}

onMounted(load);
</script>

<template>
  <div v-if="error" class="flex-y-center gap-12px p-16px" role="alert">
    {{ error }}
    <ElButton @click="load">重新加载</ElButton>
  </div>
  <ElForm v-else-if="robot" class="max-w-600px p-16px" label-position="top" @submit.prevent="save">
    <ElFormItem label="样品费申请发到钉钉群">
      <ElSwitch v-model="form.enabled" aria-label="发到钉钉群" />
    </ElFormItem>
    <ElFormItem label="机器人地址（Webhook）">
      <ElInput
        v-model="form.webhook"
        type="password"
        autocomplete="new-password"
        maxlength="500"
        aria-label="机器人地址"
        :placeholder="robot.configured ? '已经填好，要换才填' : ''"
      />
    </ElFormItem>
    <ElFormItem label="加签密钥（SEC 开头）">
      <ElInput
        v-model="form.secret"
        type="password"
        autocomplete="new-password"
        maxlength="300"
        aria-label="加签密钥"
        :placeholder="robot.configured ? '已经填好，要换才填' : ''"
      />
    </ElFormItem>
    <div class="panel-buttons">
      <ElButton type="primary" :loading="saving" @click="save">保存</ElButton>
      <ElButton v-if="robot.configured" :loading="trying" @click="tryOut">发一条试试</ElButton>
    </div>
    <p v-if="robot.last && !robot.last.sent" class="last-failure mt-16px">
      {{ formatDateTime(robot.last.at) }}
      “{{ robot.last.title }}”没发出去：{{ robot.last.error }}
    </p>
  </ElForm>
</template>

<style scoped lang="scss">
.panel-buttons {
  display: flex;
  gap: 8px;

  .el-button {
    margin-left: 0;
  }
}

.last-failure {
  color: var(--erp-color-danger);
}
</style>
