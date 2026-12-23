<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { OutreachChoice } from '@/types/outreach';

defineProps<{ companyTypes: OutreachChoice[]; saving: boolean; error: string }>();
const visible = defineModel<boolean>({ required: true });
const form = defineModel<{
  name: string;
  website_url: string;
  country_code: string;
  company_type: string;
  notes: string;
  full_name: string;
  title: string;
  email: string;
}>('form', { required: true });
const emit = defineEmits<{ submit: [] }>();
</script>

<template>
  <AppWindowDialog v-model="visible" title="新建客户" :width="860" :close-on-click-modal="false" :minimizable="false">
    <ElAlert v-if="error" class="mb-12px!" type="error" show-icon :closable="false" :title="error" />
    <ElForm label-position="top" @submit.prevent>
      <h3 class="mb-8px font-600">公司</h3>
      <div class="grid grid-cols-4 gap-x-16px">
        <ElFormItem label="公司名称" required><ElInput v-model="form.name" maxlength="250" /></ElFormItem>
        <ElFormItem label="官网">
          <ElInput v-model="form.website_url" placeholder="https://www.example.com" />
        </ElFormItem>
        <ElFormItem label="国家代码">
          <ElInput v-model="form.country_code" maxlength="2" placeholder="两位字母，如 DE" />
        </ElFormItem>
        <ElFormItem label="公司类型">
          <ElSelect v-model="form.company_type" clearable placeholder="不确定可不选">
            <ElOption v-for="item in companyTypes" :key="item.value" :label="item.label" :value="item.value" />
          </ElSelect>
        </ElFormItem>
      </div>
      <h3 class="mb-8px mt-4px font-600">联系人（可以以后再补）</h3>
      <div class="grid grid-cols-4 gap-x-16px">
        <ElFormItem label="姓名"><ElInput v-model="form.full_name" /></ElFormItem>
        <ElFormItem label="职位">
          <ElInput v-model="form.title" placeholder="如 Purchasing Manager" />
        </ElFormItem>
        <ElFormItem label="邮箱" class="col-span-2"><ElInput v-model="form.email" class="max-w-280px" /></ElFormItem>
      </div>
      <ElFormItem label="备注"><ElInput v-model="form.notes" type="textarea" :rows="2" /></ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="emit('submit')">保存</ElButton>
    </template>
  </AppWindowDialog>
</template>
