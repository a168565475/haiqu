<script setup lang="ts">
import { computed, ref } from 'vue';
import type { BizSettings } from '@/types/businessPurchasing';
import { searchByPinyin } from '../../shared/pinyin-search';

/** 付款分几级批、每级谁批、谁付款；没分团队的盖章合同谁来审 */
const props = defineProps<{ everyone: BizSettings['everyone'] }>();
const approvers = defineModel<BizSettings['approvers']>({ required: true });
const reviewers = defineModel<string[]>('reviewers', { required: true });
const keyword = ref('');
const people = computed(() => searchByPinyin(props.everyone, keyword.value, row => [row.name]));
const search = (text: string) => {
  keyword.value = text;
};
const LAST = 9;
</script>

<template>
  <ElForm class="max-w-600px p-16px" label-position="top" @submit.prevent>
    <h3 class="mb-8px font-600">付款审批</h3>
    <ElFormItem
      v-for="(_, index) in approvers.steps"
      :key="index"
      :label="`第 ${index + 1} 步，谁批（一个人同意就到下一步）`"
    >
      <div class="step">
        <ElSelect
          v-model="approvers.steps[index]"
          multiple
          filterable
          :filter-method="search"
          placeholder="打姓名或拼音首字母"
          :aria-label="`第 ${index + 1} 步审批人`"
          @visible-change="search('')"
        >
          <ElOption v-for="row in people" :key="row.id" :label="row.name" :value="row.id" />
        </ElSelect>
        <ElButton v-if="approvers.steps.length > 1" @click="approvers.steps.splice(index, 1)">去掉</ElButton>
      </div>
    </ElFormItem>
    <ElButton v-if="approvers.steps.length < LAST" class="mb-16px" @click="approvers.steps.push([])">加一步</ElButton>
    <ElFormItem label="批完谁付款">
      <ElSelect
        v-model="approvers.payers"
        multiple
        filterable
        :filter-method="search"
        placeholder="打姓名或拼音首字母"
        aria-label="付款的人"
        @visible-change="search('')"
      >
        <ElOption v-for="row in people" :key="row.id" :label="row.name" :value="row.id" />
      </ElSelect>
    </ElFormItem>
    <h3 class="mb-8px mt-24px font-600">盖章合同</h3>
    <ElFormItem label="业务员没分团队的，谁来审（分了团队的由客户经理审）">
      <ElSelect
        v-model="reviewers"
        multiple
        filterable
        :filter-method="search"
        placeholder="打姓名或拼音首字母"
        aria-label="合同审核人"
        @visible-change="search('')"
      >
        <ElOption v-for="row in people" :key="row.id" :label="row.name" :value="row.id" />
      </ElSelect>
    </ElFormItem>
  </ElForm>
</template>

<style scoped>
.step {
  display: flex;
  width: 100%;
  gap: 8px;
}
</style>
