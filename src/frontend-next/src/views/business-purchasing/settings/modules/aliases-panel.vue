<script setup lang="ts">
import { computed, ref } from 'vue';
import type { StaffAlias, StaffOption } from '@/types/businessPurchasing';

/** 合同上印代号的人；没列的印姓名 */
const props = defineProps<{ employees: StaffOption[] }>();
const aliases = defineModel<StaffAlias[]>({ required: true });
const added = ref('');
const free = computed(() => {
  const used = new Set(aliases.value.map(row => row.employee_id));
  return props.employees.filter(row => !used.has(row.id));
});

function add(id: string) {
  const found = props.employees.find(row => row.id === id);
  if (found) aliases.value.push({ employee_id: found.id, name: found.name, alias: '' });
  added.value = '';
}
</script>

<template>
  <div class="max-w-1000px flex flex-wrap items-center gap-x-24px gap-y-10px p-16px">
    <label v-for="row in aliases" :key="row.employee_id" class="flex-y-center gap-8px">
      <span class="w-72px">{{ row.name }}</span>
      <ElInput v-model="row.alias" class="w-100px!" maxlength="30" />
    </label>
    <ElSelect v-model="added" class="w-180px!" filterable placeholder="添加员工" aria-label="添加员工" @change="add">
      <ElOption v-for="row in free" :key="row.id" :label="row.name" :value="row.id" />
    </ElSelect>
  </div>
</template>
