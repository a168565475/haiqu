<script setup lang="ts">
import { computed, onMounted, ref, useTemplateRef } from 'vue';
import type { BizOptions, BizSupplier, OrderRole } from '@/types/businessPurchasing';
import { useBizAccess } from '../../shared/biz-access';
import { searchByPinyin } from '../../shared/pinyin-search';
import StaffSelect from '../../shared/staff-select.vue';
import SupplierDialog from '../../shared/supplier-dialog.vue';
import { useBlanks } from '../blanks';
import { ROLES } from '../order-model';
import type { Draft } from '../order-model';
import DateBlank from './date-blank.vue';

/** 合同最上面：编号、几个人、日期、双方公司 */
const props = defineProps<{ options: BizOptions; focusNumber?: boolean; supplierChosen?: boolean }>();
const emit = defineEmits<{ supplierAdded: [supplier: BizSupplier] }>();
const form = defineModel<Draft>({ required: true });
const can = useBizAccess();
const blank = useBlanks();
const dialog = useTemplateRef<InstanceType<typeof SupplierDialog>>('dialog');
const orderNo = useTemplateRef<HTMLInputElement>('orderNo');
const keyword = ref('');

/** 停用的只在这张单子本来就选了它时才列出来 */
const buyers = computed(() => props.options.buyers.filter(row => !row.is_disabled || row.id === form.value.buyer));
const suppliers = computed(() => {
  const usable = props.options.suppliers.filter(row => !row.is_disabled || row.id === form.value.supplier);
  return searchByPinyin(usable, keyword.value, row => [row.full_name, row.short_name]);
});
const chosenSupplier = computed(() => props.options.suppliers.find(row => row.id === form.value.supplier)?.full_name);
/** 每一格只列干这个的人 */
const staffFor = (role: OrderRole) => props.options.employees.filter(row => row.jobs.includes(role));
/** 补录前些天签的，打“12.20”认成刚过去的那天，不认成明年 */
const halfYearAgo = new Date(Date.now() - 182 * 86400000).toISOString().slice(0, 10);
const search = (text: string) => {
  keyword.value = text;
};

onMounted(() => {
  if (props.focusNumber) orderNo.value?.focus();
});
</script>

<template>
  <h1 class="sheet-title">购销合同</h1>
  <div class="sheet-head">
    <span class="sheet-label">合同编号</span>
    <div v-bind="blank('order_no')" class="sheet-cell">
      <input ref="orderNo" v-model="form.order_no" maxlength="50" aria-label="合同编号" data-testid="order-no" />
    </div>
    <template v-for="role in ROLES" :key="role.key">
      <span class="sheet-label">{{ role.label }}</span>
      <div v-bind="blank(role.key)" class="sheet-cell">
        <StaffSelect
          v-model="form[role.key]"
          :staff="staffFor(role.key)"
          :current="form.people?.[role.key]"
          :label="role.label"
        />
      </div>
    </template>
    <span class="sheet-label">日期</span>
    <div v-bind="blank('signed_on')" class="sheet-cell">
      <DateBlank v-model="form.signed_on" :since="halfYearAgo" label="签约日期" />
    </div>
  </div>
  <div class="sheet-party">
    <span class="sheet-label">购货单位</span>
    <div v-bind="blank('buyer')" class="sheet-cell">
      <ElSelect v-model="form.buyer" placeholder="选公司" aria-label="购货单位">
        <ElOption v-for="row in buyers" :key="row.id" :label="row.full_name" :value="row.id" />
      </ElSelect>
    </div>
    <span class="sheet-label">供货单位</span>
    <div v-if="!can('follow_bizorder')" class="sheet-cell">
      <span class="sheet-text" :class="{ 'text-secondary': !form.supplier }">
        {{ chosenSupplier || (supplierChosen ? '采购已选' : '由采购来选') }}
      </span>
    </div>
    <div v-else v-bind="blank('supplier')" class="sheet-cell">
      <ElSelect
        v-model="form.supplier"
        filterable
        :filter-method="search"
        placeholder="打名称、简称或拼音首字母"
        aria-label="供货单位"
        @visible-change="search('')"
      >
        <ElOption v-for="row in suppliers" :key="row.id" :label="row.full_name" :value="row.id">
          {{ row.full_name }}
          <span v-if="row.short_name" class="ml-8px text-secondary">{{ row.short_name }}</span>
        </ElOption>
        <template v-if="can('change_bizsupplier')" #footer>
          <ElButton link type="primary" @click="dialog?.open('', keyword)">新建供应商</ElButton>
        </template>
      </ElSelect>
    </div>
  </div>
  <SupplierDialog ref="dialog" @saved="emit('supplierAdded', $event)" />
</template>
