<script setup lang="ts">
import { computed, ref } from 'vue';
import type { BizSettings } from '@/types/businessPurchasing';
import { searchByPinyin } from '../../shared/pinyin-search';

/** 谁能批付款申请，列几个人都行，一个人批了就算 */
const props = defineProps<{ everyone: BizSettings['everyone'] }>();
const approvers = defineModel<string[]>({ required: true });
const keyword = ref('');
const people = computed(() => searchByPinyin(props.everyone, keyword.value, row => [row.name]));
</script>

<template>
  <ElForm class="max-w-600px p-16px" label-position="top" @submit.prevent>
    <ElFormItem label="谁来批定金、尾款和样品费（一个人批了就算，自己申请的要别人批）">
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
