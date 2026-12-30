<script setup lang="ts">
import { computed, ref } from 'vue';
import type { BizSettings } from '@/types/businessPurchasing';
import { searchByPinyin } from '../../shared/pinyin-search';

/** 谁审盖章合同、谁批付款；列几个人都行，一个人点了就算 */
const props = defineProps<{ everyone: BizSettings['everyone'] }>();
const approvers = defineModel<string[]>({ required: true });
const reviewers = defineModel<string[]>('reviewers', { required: true });
const keyword = ref('');
const people = computed(() => searchByPinyin(props.everyone, keyword.value, row => [row.name]));
</script>

<template>
  <ElForm class="max-w-600px p-16px" label-position="top" @submit.prevent>
    <ElFormItem label="业务员没分团队的，盖章合同谁来审（分了团队的由客户经理审）">
      <ElSelect
        v-model="reviewers"
        multiple
        filterable
        :filter-method="(text: string) => (keyword = text)"
        placeholder="打姓名或拼音首字母"
        aria-label="合同审核人"
        @visible-change="keyword = ''"
      >
        <ElOption v-for="row in people" :key="row.id" :label="row.name" :value="row.id" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="谁来批定金和尾款（没走钉钉审批时用，自己申请的要别人批）">
      <ElSelect
        v-model="approvers"
        multiple
        filterable
        :filter-method="(text: string) => (keyword = text)"
        placeholder="打姓名或拼音首字母"
        aria-label="付款审批人"
        @visible-change="keyword = ''"
      >
        <ElOption v-for="row in people" :key="row.id" :label="row.name" :value="row.id" />
      </ElSelect>
    </ElFormItem>
  </ElForm>
</template>
