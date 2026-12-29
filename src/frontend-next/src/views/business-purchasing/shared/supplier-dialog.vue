<script setup lang="ts">
import { computed, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import {
  createBizSupplier,
  deleteBizSupplier,
  fetchBizSupplier,
  newSubmitKey,
  updateBizSupplier
} from '@/api/businessPurchasing';
import type { BizFile, BizSupplier, RatingKey } from '@/types/businessPurchasing';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { bizError, isConflict, isStale, useBizAccess } from './biz-access';
import { confirmDelete } from './delete';
import FilePicker from './file-picker.vue';

/** 供应商资料：列表页和录订单时共用 */
const emit = defineEmits<{ saved: [supplier: BizSupplier]; removed: [] }>();
const can = useBizAccess();

const RATINGS: { key: RatingKey; label: string }[] = [
  { key: 'quality', label: '品质' },
  { key: 'price', label: '价格' },
  { key: 'delivery', label: '交期' },
  { key: 'cooperation', label: '配合度' }
];
const empty = () => ({
  full_name: '',
  short_name: '',
  address: '',
  contact: '',
  phone: '',
  wechat: '',
  factory_area: '',
  strengths: '',
  remark: '',
  quality: 0,
  price: 0,
  delivery: 0,
  cooperation: 0,
  account_holder: '',
  account_bank: '',
  account_number: '',
  is_disabled: false
});

const visible = ref(false);
const loading = ref(false);
const saving = ref(false);
const error = ref('');
const supplierId = ref('');
const etag = ref('');
const submitKey = ref('');
const photos = ref<BizFile[]>([]);
const hasAccount = ref(false);
const form = reactive(empty());

const editable = computed(() => can('change_bizsupplier'));
/** 录过以后只有采购和财务能改 */
const accountLocked = computed(() => hasAccount.value && !can('view_bizsupplieraccount'));

function fill(supplier: BizSupplier) {
  const { account, photos: files, ...rest } = supplier;
  Object.keys(form).forEach(key => {
    if (key in rest) Object.assign(form, { [key]: rest[key as keyof typeof rest] ?? 0 });
  });
  Object.assign(form, { account_holder: account.holder, account_bank: account.bank, account_number: account.number });
  hasAccount.value = account.exists;
  photos.value = files;
}

async function open(id = '', name = '') {
  Object.assign(form, empty(), { full_name: name });
  photos.value = [];
  hasAccount.value = false;
  error.value = '';
  supplierId.value = id;
  submitKey.value = newSubmitKey();
  visible.value = true;
  if (!id) return;
  loading.value = true;
  try {
    const found = await fetchBizSupplier(id);
    etag.value = found.etag;
    fill(found.data);
  } catch (cause) {
    error.value = bizError(cause, '供应商资料加载失败，请重试。');
  } finally {
    loading.value = false;
  }
}

async function save() {
  if (saving.value) return;
  if (!form.full_name.trim()) {
    error.value = '请填写供应商名称。';
    return;
  }
  saving.value = true;
  error.value = '';
  const { account_holder, account_bank, account_number, ...plain } = form;
  const body = {
    ...plain,
    ...Object.fromEntries(RATINGS.map(({ key }) => [key, form[key] || null])),
    ...(accountLocked.value ? {} : { account_holder, account_bank, account_number }),
    photo_ids: photos.value.map(file => file.id)
  };
  try {
    const saved = supplierId.value
      ? await updateBizSupplier(supplierId.value, body, etag.value)
      : await createBizSupplier(body, submitKey.value);
    visible.value = false;
    ElMessage.success('供应商已保存。');
    emit('saved', saved.data);
  } catch (cause) {
    if (isConflict(cause)) submitKey.value = newSubmitKey();
    error.value = isStale(cause) ? '别人刚改过这家供应商，请关掉重新打开再改。' : bizError(cause, '保存失败，请重试。');
  } finally {
    saving.value = false;
  }
}

async function remove() {
  if (!(await confirmDelete(`删除供应商 ${form.full_name}？`))) return;
  saving.value = true;
  error.value = '';
  try {
    await deleteBizSupplier(supplierId.value, etag.value);
    visible.value = false;
    ElMessage.success('已删除。');
    emit('removed');
  } catch (cause) {
    error.value = isStale(cause) ? '别人刚改过这家供应商，请关掉重新打开再删。' : bizError(cause, '删除失败，请重试。');
  } finally {
    saving.value = false;
  }
}

defineExpose({ open });
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    :title="supplierId ? '供应商资料' : '新建供应商'"
    :width="860"
    :close-on-click-modal="false"
  >
    <ElForm v-loading="loading" label-position="top" :disabled="!editable" @submit.prevent>
      <ElAlert v-if="error" class="mb-12px" type="error" :title="error" :closable="false" show-icon />
      <div class="field-grid">
        <ElFormItem label="供应商名称" required class="col-span-2">
          <ElInput v-model="form.full_name" maxlength="255" />
        </ElFormItem>
        <ElFormItem label="简称"><ElInput v-model="form.short_name" maxlength="50" /></ElFormItem>
        <ElFormItem label="联系人"><ElInput v-model="form.contact" maxlength="100" /></ElFormItem>
        <ElFormItem label="联系电话"><ElInput v-model="form.phone" maxlength="100" /></ElFormItem>
        <ElFormItem label="微信"><ElInput v-model="form.wechat" maxlength="100" /></ElFormItem>
        <ElFormItem label="工厂面积"><ElInput v-model="form.factory_area" maxlength="100" /></ElFormItem>
        <ElFormItem label="擅长产品"><ElInput v-model="form.strengths" maxlength="500" /></ElFormItem>
        <ElFormItem label="地址" class="col-span-2"><ElInput v-model="form.address" maxlength="500" /></ElFormItem>
      </div>
      <div class="field-grid">
        <ElFormItem v-for="item in RATINGS" :key="item.key" :label="item.label">
          <ElRate v-model="form[item.key]" clearable :aria-label="item.label" />
        </ElFormItem>
      </div>
      <div class="field-grid" data-testid="supplier-account">
        <ElFormItem label="收款户名">
          <ElInput
            v-model="form.account_holder"
            maxlength="255"
            :disabled="accountLocked"
            :placeholder="accountLocked ? '已录' : ''"
          />
        </ElFormItem>
        <ElFormItem label="开户行">
          <ElInput
            v-model="form.account_bank"
            maxlength="255"
            :disabled="accountLocked"
            :placeholder="accountLocked ? '已录' : ''"
          />
        </ElFormItem>
        <ElFormItem label="账号" class="col-span-2">
          <ElInput v-model="form.account_number" maxlength="100" :disabled="accountLocked" />
        </ElFormItem>
      </div>
      <ElFormItem label="产品照片">
        <FilePicker v-model="photos" label="产品照片" :limit="20" :readonly="!editable" :pasting="visible" />
      </ElFormItem>
      <ElFormItem label="备注"><ElInput v-model="form.remark" type="textarea" :rows="2" maxlength="5000" /></ElFormItem>
      <ElCheckbox v-if="supplierId" v-model="form.is_disabled">停用（录订单时选不到）</ElCheckbox>
    </ElForm>
    <template #footer>
      <ElButton
        v-if="editable && supplierId"
        class="float-left"
        type="danger"
        plain
        :disabled="saving || loading"
        @click="remove"
      >
        删除
      </ElButton>
      <ElButton @click="visible = false">{{ editable ? '取消' : '关闭' }}</ElButton>
      <ElButton v-if="editable" type="primary" :loading="saving" :disabled="loading" @click="save">保存</ElButton>
    </template>
  </AppWindowDialog>
</template>
