<script setup lang="ts">
import type { UploadFile } from 'element-plus';
import type { OutboundFormState } from '../use-outbound-form';

/** 出货信息：负责人、日期、费用、装卸图片和备注 */
const props = defineProps<{ state: OutboundFormState }>();
const { form, employees, loadingImages, locked, submitted } = props.state;

function handleUploadChange(_file: UploadFile, fileList: UploadFile[]) {
  loadingImages.value = fileList.flatMap(file => (file.raw ? [file.raw as unknown as File] : []));
}
</script>

<template>
  <ElForm label-position="top" class="grid grid-cols-4 gap-x-16px" :disabled="locked">
    <ElFormItem label="出库负责人" required>
      <ElSelect
        v-model="form.responsible_employee_id"
        filterable
        placeholder="请选择仓库部员工"
        no-data-text="仓库部没有在职员工，请先在员工管理里添加"
        aria-label="出库负责人"
      >
        <ElOption
          v-for="employee in employees"
          :key="employee.id"
          :value="employee.id"
          :label="employee.display_name + (employee.employee_code ? `（${employee.employee_code}）` : '')"
        />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="出货日期" required>
      <ElDatePicker
        v-model="form.shipment_date"
        class="w-full!"
        type="date"
        value-format="YYYY-MM-DD"
        aria-label="出货日期"
      />
    </ElFormItem>
    <ElFormItem label="装卸费用">
      <ElInputNumber
        v-model="form.loading_fee"
        class="w-full!"
        :min="0"
        :precision="2"
        controls-position="right"
        aria-label="装卸费用"
      />
    </ElFormItem>
    <ElFormItem label="其他费用">
      <ElInputNumber
        v-model="form.other_fee"
        class="w-full!"
        :min="0"
        :precision="2"
        controls-position="right"
        aria-label="其他费用"
      />
    </ElFormItem>
    <ElFormItem label="备注" class="col-span-2">
      <ElInput v-model="form.remark" type="textarea" :rows="3" maxlength="3000" show-word-limit aria-label="备注" />
    </ElFormItem>
    <ElFormItem label="装卸图片" class="col-span-2">
      <ElUpload
        :key="String(submitted)"
        action="#"
        :auto-upload="false"
        multiple
        accept="image/*"
        :on-change="handleUploadChange"
        :on-remove="handleUploadChange"
      >
        <ElButton>选择图片</ElButton>
        <template #tip>
          <p class="mt-4px text-12px text-secondary leading-18px">
            最多 20 张 JPG、PNG、GIF 或 WebP 图片，单张不超过 5MB。
          </p>
        </template>
      </ElUpload>
    </ElFormItem>
  </ElForm>
</template>
