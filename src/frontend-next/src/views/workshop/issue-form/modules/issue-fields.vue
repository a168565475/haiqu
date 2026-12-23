<script setup lang="ts">
import type { MaterialIssueOptions } from '@/types/materialIssue';

/** 本次要填的字段；任务单、车间、产品由作业计划或原单带入，不能改，显示在页面头部 */
const form = defineModel<{
  workshop_id: string;
  recipient_workshop_employee_id: string;
  issue_at: string;
  remark: string;
}>({ required: true });
defineProps<{ recipients: MaterialIssueOptions['recipients'] }>();
</script>

<template>
  <ElForm label-position="top" class="issue-fields" @submit.prevent>
    <ElFormItem label="领料人" required>
      <ElSelect
        v-model="form.recipient_workshop_employee_id"
        aria-label="领料人"
        filterable
        :disabled="!form.workshop_id"
        placeholder="在职车间人员"
      >
        <ElOption v-for="item in recipients" :key="item.id" :label="item.name" :value="item.id" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="领料时间" required>
      <ElDatePicker
        v-model="form.issue_at"
        aria-label="领料时间"
        type="datetime"
        format="YYYY-MM-DD HH:mm"
        value-format="YYYY-MM-DDTHH:mm:ssZ"
        placeholder="实际领料时间"
      />
    </ElFormItem>
    <ElFormItem label="备注" class="remark">
      <ElInput v-model="form.remark" aria-label="备注" maxlength="2000" placeholder="选填" :title="form.remark" />
    </ElFormItem>
  </ElForm>
</template>

<style scoped lang="scss">
/* 输入框固定宽度，宽屏时不跟着拉长 */
.issue-fields {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;

  .el-form-item {
    width: 160px;
    margin-bottom: 0;
  }

  .el-form-item:nth-child(2) {
    width: 184px;
  }

  .el-form-item.remark {
    width: 224px;
  }

  :deep(.el-date-editor.el-input) {
    width: 100%;
  }
}
</style>
