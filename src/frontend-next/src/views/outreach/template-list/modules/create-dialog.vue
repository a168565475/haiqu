<script setup lang="ts">
import { reactive, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { createTemplateSet, outreachErrorMessage } from '@/api/outreach';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { parseDayOffsets } from '../../templateDisplay';

/** 新建一套模板，建好后直接进编辑页 */
const visible = defineModel<boolean>({ required: true });

const router = useRouter();
const creating = ref(false);
const createError = ref('');
const form = reactive({ version: '', name: '', days: '', notes: '' });

function todayVersion() {
  const today = new Date();
  const month = String(today.getMonth() + 1).padStart(2, '0');
  return `v${today.getFullYear()}${month}${String(today.getDate()).padStart(2, '0')}`;
}

watch(visible, open => {
  if (!open) return;
  Object.assign(form, { version: todayVersion(), name: '', days: '0, 3, 8, 14, 22', notes: '' });
  createError.value = '';
});

async function create() {
  const days = parseDayOffsets(form.days);
  if (!form.version.trim() || !form.name.trim()) {
    ElMessage.warning('请填写版本号和名称');
    return;
  }
  if (!days) {
    ElMessage.warning('发送间隔请填整数天，用逗号隔开，例如 0, 3, 8');
    return;
  }
  creating.value = true;
  createError.value = '';
  try {
    const result = await createTemplateSet({
      version: form.version.trim(),
      name: form.name.trim(),
      day_offsets: days,
      notes: form.notes
    });
    visible.value = false;
    await router.push({ name: 'outreach-template-editor', params: { id: result.data.id } });
  } catch (error) {
    createError.value = outreachErrorMessage(error);
  } finally {
    creating.value = false;
  }
}
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    title="新建模板版本"
    :width="720"
    :close-on-click-modal="false"
    :minimizable="false"
  >
    <ElForm label-position="top" @submit.prevent>
      <div class="grid grid-cols-3 gap-x-16px">
        <ElFormItem label="版本号" required>
          <ElInput v-model="form.version" placeholder="如 v20261210" maxlength="50" />
        </ElFormItem>
        <ElFormItem label="名称" required>
          <ElInput v-model="form.name" placeholder="如 五封开发信（客户审定版）" maxlength="150" />
        </ElFormItem>
        <ElFormItem label="发送日（第几天发，逗号隔开）" required>
          <ElInput v-model="form.days" placeholder="0, 3, 8, 14, 22" />
        </ElFormItem>
      </div>
      <ElFormItem label="备注"><ElInput v-model="form.notes" type="textarea" :rows="2" /></ElFormItem>
    </ElForm>
    <ElAlert v-if="createError" type="error" show-icon :closable="false" :title="createError" />
    <template #footer>
      <ElButton @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="creating" @click="create">创建并编辑</ElButton>
    </template>
  </AppWindowDialog>
</template>
