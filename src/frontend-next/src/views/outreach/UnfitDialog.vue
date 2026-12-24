<script setup lang="ts">
import { computed, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { markLeadUnfit, outreachErrorMessage } from '@/api/outreach';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { LeadCompanyDetail, OutreachChoice } from '@/types/outreach';

/** 标「不合适」：客户详情和搜索结果共用；打开时才挂载，关掉就清空 */
const props = defineProps<{ company: { id: string; name: string }; reasons: OutreachChoice[] }>();
const emit = defineEmits<{ close: []; done: [company: LeadCompanyDetail] }>();

const reason = ref('');
const note = ref('');
const saving = ref(false);
const failure = ref('');

const visible = computed({ get: () => true, set: () => emit('close') });
const noteNeeded = computed(() => reason.value === 'OTHER');
const ready = computed(() => Boolean(reason.value) && (!noteNeeded.value || Boolean(note.value.trim())));

async function save() {
  saving.value = true;
  failure.value = '';
  try {
    const company = await markLeadUnfit(props.company.id, reason.value, note.value.trim());
    ElMessage.success('已标为不合适');
    emit('done', company);
    emit('close');
  } catch (error) {
    failure.value = outreachErrorMessage(error);
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <AppWindowDialog v-model="visible" :title="`不合适：${props.company.name}`" :width="480" :minimizable="false">
    <ElAlert v-if="failure" class="mb-12px!" type="error" show-icon :closable="false" :title="failure" />
    <ElForm label-position="top" @submit.prevent>
      <ElFormItem label="原因" required>
        <ElRadioGroup v-model="reason" aria-label="原因">
          <ElRadio v-for="item in props.reasons" :key="item.value" :value="item.value">{{ item.label }}</ElRadio>
        </ElRadioGroup>
      </ElFormItem>
      <ElFormItem label="说明" :required="noteNeeded">
        <ElInput v-model="note" aria-label="说明" maxlength="100" />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton @click="emit('close')">取消</ElButton>
      <ElButton type="primary" :loading="saving" :disabled="!ready" @click="save">确定</ElButton>
    </template>
  </AppWindowDialog>
</template>
