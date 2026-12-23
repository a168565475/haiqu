<script setup lang="ts">
import { reactive, ref, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { createSuppression, outreachErrorMessage } from '@/api/outreach';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';

/** 加入禁止发送名单：单个邮箱或整个域名 */
const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ created: [] }>();

const newForm = () => ({ kind: 'email' as 'email' | 'domain', value: '', detail: '' });
const form = reactive(newForm());
const saving = ref(false);
const saveError = ref('');

watch(visible, open => {
  if (!open) return;
  Object.assign(form, newForm());
  saveError.value = '';
});

/** 名单只能加、不能删，写错了会一直发不出去，所以先让人核对一遍 */
function confirmCreate() {
  const value = form.value.trim();
  const target = form.kind === 'email' ? ` ${value} ` : `所有 @${value.replace(/^@/, '')} 结尾的邮箱`;
  return ElMessageBox.confirm(
    `以后不再给${target}发开发信，正在发的也会停。加入后不能撤销，请核对有没有写错。`,
    form.kind === 'email' ? '确定加入这个邮箱吗？' : '确定加入整个域名吗？',
    { type: 'warning', confirmButtonText: '确定加入', cancelButtonText: '再看看' }
  ).catch(() => false);
}

async function submitCreate() {
  if (saving.value) return;
  if (!form.value.trim()) {
    ElMessage.warning(form.kind === 'email' ? '请填写邮箱' : '请填写域名');
    return;
  }
  if (!(await confirmCreate())) return;
  saving.value = true;
  saveError.value = '';
  try {
    await createSuppression({ [form.kind]: form.value, detail: form.detail });
    ElMessage.success('已加入禁止发送名单');
    visible.value = false;
    emit('created');
  } catch (error) {
    saveError.value = outreachErrorMessage(error);
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    title="加入禁止发送名单"
    :width="560"
    :close-on-click-modal="false"
    :minimizable="false"
  >
    <ElForm label-position="top" @submit.prevent="submitCreate">
      <ElFormItem label="类型">
        <ElRadioGroup v-model="form.kind" aria-label="类型">
          <ElRadioButton value="email">单个邮箱</ElRadioButton>
          <ElRadioButton value="domain">整个域名</ElRadioButton>
        </ElRadioGroup>
      </ElFormItem>
      <div class="grid grid-cols-2 gap-x-16px">
        <ElFormItem :label="form.kind === 'email' ? '邮箱' : '域名'" required>
          <ElInput
            v-model="form.value"
            data-testid="suppression-value"
            :placeholder="form.kind === 'email' ? 'name@example.com' : 'example.com'"
          />
        </ElFormItem>
        <ElFormItem label="说明">
          <ElInput v-model="form.detail" maxlength="500" placeholder="例如：客户要求不再联系" />
        </ElFormItem>
      </div>
      <!-- 有两个输入框时，回车提交要靠表单里的提交按钮 -->
      <button type="submit" hidden></button>
    </ElForm>
    <ElAlert v-if="saveError" type="error" show-icon :closable="false" :title="saveError" />
    <template #footer>
      <ElButton @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="submitCreate">加入</ElButton>
    </template>
  </AppWindowDialog>
</template>
