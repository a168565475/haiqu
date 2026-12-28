<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { addRoleNote, saveRoleNote, turnDownRoleNote } from '@/api/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { AssistantRole, AssistantRoleNote, AssistantRoleNoteInput } from '@/types/assistant';

/** 写、改、审核一条岗位知识；从错题来时带着预填的内容 */
const props = defineProps<{
  note: AssistantRoleNote | null;
  roles: AssistantRole[];
  start?: Partial<AssistantRoleNoteInput>;
}>();
const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ saved: [] }>();

const saving = ref(false);
const form = reactive<AssistantRoleNoteInput>({ kind: 'NOTE', phrase: '', text: '', role_ids: [], everyone: false });
const isAlias = computed(() => form.kind === 'ALIAS');
const isWay = computed(() => form.kind === 'WAY');
const label = computed(() => ({ NOTE: '说明', ALIAS: 'ERP 里的名称', WAY: '做法' })[form.kind]);
const waiting = computed(() => props.note?.status === 'PROPOSED');
const title = computed(() => {
  if (!props.note) return '新增岗位知识';
  return waiting.value ? '审核岗位知识' : '修改岗位知识';
});
const saveText = computed(() => {
  if (!props.note || props.note.status === 'APPROVED') return '保存';
  return waiting.value ? '通过' : '启用';
});
const complete = computed(() =>
  Boolean(form.text.trim() && (!isAlias.value || form.phrase.trim()) && (form.everyone || form.role_ids.length))
);

watch(
  visible,
  shown => {
    if (!shown) return;
    const { note } = props;
    Object.assign(
      form,
      { kind: 'NOTE', phrase: '', text: '', role_ids: [], everyone: false, issue_id: undefined },
      note
        ? {
            kind: note.kind,
            phrase: note.phrase,
            text: note.text,
            everyone: note.everyone,
            role_ids: note.roles.map(role => role.id)
          }
        : props.start
    );
  },
  { immediate: true }
);

async function run(action: () => Promise<AssistantRoleNote | null>, done: string) {
  saving.value = true;
  try {
    const saved = await action();
    visible.value = false;
    if (saved?.status === 'APPROVED' && saved.hint)
      ElMessage.warning({ message: `${done}。${saved.hint}`, duration: 6000 });
    else ElMessage.success(done);
    emit('saved');
  } catch (reason) {
    ElMessage.error(apiErrorMessage(reason, { fallback: '没有保存成功，请再试一次。' }));
  } finally {
    saving.value = false;
  }
}

function save() {
  const { note } = props;
  const payload = { ...form, role_ids: form.everyone ? [] : form.role_ids };
  const done = form.everyone && isAlias.value ? '已改成公司叫法' : '已保存，马上生效';
  return run(() => (note ? saveRoleNote(note.id, payload) : addRoleNote(payload)), done);
}

function turnDown() {
  const { note } = props;
  if (note) run(() => turnDownRoleNote(note.id), waiting.value ? '已处理' : '已停用');
}
</script>

<template>
  <AppWindowDialog v-model="visible" :title="title" :width="620" :height="460" destroy-on-close>
    <ElForm label-width="110px" :disabled="saving" @submit.prevent="save">
      <ElFormItem v-if="!note" label="类型">
        <ElRadioGroup v-model="form.kind">
          <ElRadio value="NOTE">岗位说明</ElRadio>
          <ElRadio value="ALIAS">岗位叫法</ElRadio>
        </ElRadioGroup>
      </ElFormItem>
      <ElFormItem v-if="isAlias" label="叫法" required><ElInput v-model="form.phrase" maxlength="30" /></ElFormItem>
      <ElFormItem :label="label" required>
        <ElInput v-if="isAlias" v-model="form.text" maxlength="60" />
        <ElInput
          v-else
          v-model="form.text"
          type="textarea"
          :rows="4"
          :maxlength="isWay ? 80 : 200"
          show-word-limit
          placeholder="一条写一句话，例如：说到超期，按约定到货日算，不按下单日"
        />
      </ElFormItem>
      <ElFormItem label="给谁用" required>
        <ElSelect
          v-model="form.role_ids"
          multiple
          filterable
          placeholder="选岗位，可以选几个"
          aria-label="岗位"
          :disabled="form.everyone"
        >
          <ElOption v-for="role in roles" :key="role.id" :label="role.name" :value="role.id" />
        </ElSelect>
        <ElCheckbox
          v-if="!isWay"
          v-model="form.everyone"
          :label="isAlias ? '全厂通用，改成公司叫法' : '所有岗位都用'"
        />
      </ElFormItem>
      <p v-if="note?.hint && note.text === form.text" class="text-warning" role="alert">{{ note.hint }}</p>
      <template v-if="isWay && note">
        <p class="text-secondary">
          {{ note.seen }}。通过后，智能体知道这个岗位常见的先后，回答下面的按钮按它排；不会因此自己去办。
        </p>
        <div v-if="note.examples.length" class="text-secondary">
          员工点过“有用”的问法（去掉了名字和单号）：
          <ul class="list-disc pl-20px">
            <li v-for="example in note.examples" :key="example" class="[overflow-wrap:anywhere]">{{ example }}</li>
          </ul>
        </div>
      </template>
      <p class="text-secondary">这个岗位的人都会看到，不要写单号、客户名、价格和电话。</p>
    </ElForm>
    <template #footer>
      <ElButton @click="visible = false">取消</ElButton>
      <ElButton v-if="waiting || note?.status === 'APPROVED'" :disabled="saving" @click="turnDown">
        {{ waiting ? '不通过' : '停用' }}
      </ElButton>
      <ElButton type="primary" :loading="saving" :disabled="!complete" @click="save">{{ saveText }}</ElButton>
    </template>
  </AppWindowDialog>
</template>
