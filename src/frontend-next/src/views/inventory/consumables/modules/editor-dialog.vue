<script setup lang="ts">
import { computed, defineAsyncComponent, reactive, ref, shallowRef, watch } from 'vue';
import { ElMessage } from 'element-plus';
import type { FormInstance } from 'element-plus';
import { ArrowDown } from '@element-plus/icons-vue';
import { fetchConsumableOptions, issueConsumable, receiveConsumable } from '@/api/consumables';
import { createClientUuid } from '@/utils/clientUuid';
import { workbenchErrorMessage } from '@/utils/workbench';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { ConsumableOptionsResponse } from '@/types/consumables';

/** 点了引导才加载 */
const ConsumableGuide = defineAsyncComponent(() => import('../consumable-guide.vue'));

const emit = defineEmits<{ saved: [] }>();

const emptyForm = () => ({
  name: '',
  specification: '',
  unit: '',
  quantity: '',
  supplier_name: '',
  unit_price: '',
  consumable_id: '',
  recipient_name: ''
});

const editorOpen = ref(false);
const inbound = ref(true);
const editorTitle = computed(() => (inbound.value ? '耗材入库' : '耗材出库'));
const editor = ref<FormInstance>();
const saving = ref(false);
const saveError = ref('');
const guiding = ref(false);
/** 刚保存成功一笔 */
const saved = ref(false);
const options = ref<ConsumableOptionsResponse>({ data: [], supplier_names: [] });
const optionsRequest = shallowRef<Promise<void>>();
const optionsError = ref('');
const form = reactive(emptyForm());
/** 每次打开生成一次，保存失败后重试仍用同一个编号，避免重复记账 */
let clientRequestId = '';

const required = { required: true, whitespace: true, message: '请填写此项' };

const distinctValues = (values: string[]) => [...new Set(values.map(value => value.trim()).filter(Boolean))];
const namedOptions = computed(() => options.value.data.filter(item => item.name.trim() === form.name.trim()));
const historyValues = computed(() => ({
  name: distinctValues(options.value.data.map(item => item.name)),
  specification: distinctValues(
    (form.name.trim() ? namedOptions.value : options.value.data).map(item => item.specification)
  ),
  unit: distinctValues(options.value.data.map(item => item.unit)),
  supplier_name: distinctValues(options.value.supplier_names)
}));
const matchedOption = computed(() =>
  namedOptions.value.find(item => item.specification.trim() === form.specification.trim())
);
const supplierPlaceholder = computed(() =>
  optionsRequest.value || historyValues.value.supplier_name.length ? '选择或输入' : '暂无记录，可直接输入'
);

// 换了耗材名称，旧的规格和单位不再适用
watch(
  () => form.name.trim(),
  (_, previousName) => {
    if (!previousName) return;
    form.specification = '';
    form.unit = '';
  }
);
watch(matchedOption, (item, previous) => {
  if (item) form.unit = item.unit.trim();
  else if (previous && form.unit === previous.unit.trim()) form.unit = '';
});

function suggest(field: keyof typeof historyValues.value) {
  return async (query: string) => {
    await optionsRequest.value;
    const keyword = query.trim().toLowerCase();
    return historyValues.value[field].filter(value => value.toLowerCase().includes(keyword)).map(value => ({ value }));
  };
}

function loadOptions() {
  if (optionsRequest.value) return;
  optionsError.value = '';
  optionsRequest.value = fetchConsumableOptions()
    .then(result => {
      options.value = result;
    })
    .catch(error => {
      optionsError.value = workbenchErrorMessage(error, '读取耗材选项');
    })
    .finally(() => {
      optionsRequest.value = undefined;
    });
}

function openEditor(isInbound: boolean, guided = false) {
  guiding.value = guided;
  saved.value = false;
  Object.assign(form, emptyForm());
  editor.value?.clearValidate();
  inbound.value = isInbound;
  clientRequestId = createClientUuid();
  saveError.value = '';
  editorOpen.value = true;
  loadOptions();
}

async function send() {
  const common = { client_request_id: clientRequestId, quantity: form.quantity.trim() };
  if (inbound.value) {
    await receiveConsumable({
      ...common,
      name: form.name.trim(),
      specification: form.specification.trim(),
      unit: form.unit.trim(),
      supplier_name: form.supplier_name.trim(),
      unit_price: form.unit_price.trim() || null
    });
  } else {
    await issueConsumable({
      ...common,
      consumable_id: form.consumable_id,
      recipient_name: form.recipient_name.trim()
    });
  }
}

async function save() {
  if (saving.value || !editor.value) return;
  saving.value = true;
  saveError.value = '';
  try {
    if (!(await editor.value.validate().catch(() => false))) return;
    await send();
    saved.value = true;
    ElMessage.success(`${editorTitle.value}已保存`);
    editorOpen.value = false;
    emit('saved');
  } catch (error) {
    saveError.value = workbenchErrorMessage(error, '保存收发记录', true);
  } finally {
    saving.value = false;
  }
}

const loadingOptions = computed(() => Boolean(optionsRequest.value));
const entry = { form, inbound, options, loadingOptions, saving, saveError, saved };
// 引导只管这一次打开的窗口
watch(editorOpen, open => {
  if (!open) guiding.value = false;
});

defineExpose({ openEditor, editorOpen });
</script>

<template>
  <AppWindowDialog
    v-model="editorOpen"
    :title="editorTitle"
    width="760px"
    :height="300"
    destroy-on-close
    :show-close="!saving"
    :close-on-press-escape="!saving"
    :close-on-click-modal="false"
  >
    <ElAlert v-if="saveError" class="mb-12px!" :title="saveError" type="error" :closable="false" />
    <ElAlert v-if="optionsError" class="mb-12px!" :title="optionsError" type="error" :closable="false">
      <ElButton link type="primary" @click="loadOptions">重试</ElButton>
    </ElAlert>
    <ElForm
      ref="editor"
      :model="form"
      :disabled="saving"
      label-position="top"
      class="grid grid-cols-4 gap-x-16px"
      @submit.prevent="save"
    >
      <template v-if="inbound">
        <ElFormItem label="耗材名称" prop="name" data-field="name" :rules="required">
          <ElAutocomplete
            v-model="form.name"
            maxlength="200"
            :fetch-suggestions="suggest('name')"
            :debounce="0"
            :suffix-icon="ArrowDown"
            clearable
            placeholder="选择或输入"
          />
        </ElFormItem>
        <ElFormItem label="规格" prop="specification" data-field="specification" :rules="required">
          <ElAutocomplete
            v-model="form.specification"
            maxlength="200"
            :validate-event="Boolean(form.specification)"
            :fetch-suggestions="suggest('specification')"
            :debounce="0"
            :suffix-icon="ArrowDown"
            clearable
            placeholder="选择或输入"
          />
        </ElFormItem>
        <ElFormItem label="单位" prop="unit" data-field="unit" :rules="required">
          <ElAutocomplete
            v-model="form.unit"
            maxlength="30"
            :validate-event="Boolean(form.unit)"
            :fetch-suggestions="suggest('unit')"
            :debounce="0"
            :suffix-icon="ArrowDown"
            clearable
            placeholder="选择或输入"
          />
        </ElFormItem>
      </template>
      <ElFormItem
        v-else
        class="col-span-2"
        label="耗材及规格"
        prop="consumable_id"
        data-field="consumable_id"
        :rules="required"
      >
        <ElSelect
          v-model="form.consumable_id"
          filterable
          :loading="Boolean(optionsRequest)"
          placeholder="选择耗材及规格"
        >
          <ElOption
            v-for="item in options.data"
            :key="item.id"
            :value="item.id"
            :label="`${item.name} · ${item.specification}（${item.unit}）`"
          />
        </ElSelect>
      </ElFormItem>
      <ElFormItem
        :label="inbound ? '本次入库数量' : '本次出库数量'"
        prop="quantity"
        data-field="quantity"
        :rules="required"
      >
        <ElInput v-model="form.quantity" inputmode="decimal" maxlength="19" />
      </ElFormItem>
      <template v-if="inbound">
        <ElFormItem class="col-span-2" label="供应商" prop="supplier_name" data-field="supplier_name" :rules="required">
          <ElAutocomplete
            v-model="form.supplier_name"
            maxlength="255"
            :fetch-suggestions="suggest('supplier_name')"
            :debounce="0"
            :suffix-icon="ArrowDown"
            clearable
            :placeholder="supplierPlaceholder"
          />
        </ElFormItem>
        <ElFormItem label="单价" prop="unit_price" data-field="unit_price">
          <ElInput v-model="form.unit_price" inputmode="decimal" maxlength="19" placeholder="选填" />
        </ElFormItem>
      </template>
      <ElFormItem v-else label="领用人" prop="recipient_name" data-field="recipient_name" :rules="required">
        <ElInput v-model="form.recipient_name" maxlength="150" />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="editorOpen = false">取消</ElButton>
      <ElButton
        type="primary"
        :loading="saving"
        :disabled="!inbound && Boolean(optionsRequest)"
        data-testid="save-consumable"
        @click="save"
      >
        保存
      </ElButton>
    </template>
  </AppWindowDialog>
  <ConsumableGuide v-if="guiding" :entry="entry" @close="guiding = false" />
</template>

<style scoped lang="scss">
.el-form :deep(:is(.el-select, .el-autocomplete)) {
  width: 100%;
}
</style>
