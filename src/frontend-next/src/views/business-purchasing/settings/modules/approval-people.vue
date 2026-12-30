<script setup lang="ts">
import { computed, ref } from 'vue';
import type { BizSettings } from '@/types/businessPurchasing';
import { searchByPinyin } from '../../shared/pinyin-search';

/** 会申请付款的人，在钉钉里的手机号；审批单要用他本人的名义发 */
const props = defineProps<{ everyone: BizSettings['everyone']; saving: boolean }>();
const people = defineModel<{ employee_id: string; mobile: string; found: boolean }[]>({ required: true });
const emit = defineEmits<{ save: [] }>();
const keyword = ref('');
const taken = computed(() => new Set(people.value.map(row => row.employee_id)));
const choices = (current: string) =>
  searchByPinyin(props.everyone, keyword.value, row => [row.name]).filter(
    row => row.id === current || !taken.value.has(row.id)
  );
</script>

<template>
  <h3 class="mb-8px mt-24px font-600">申请人的钉钉手机号</h3>
  <ElTable v-if="people.length" :data="people" class="max-w-600px!">
    <ElTableColumn label="姓名" width="200">
      <template #default="{ row }">
        <ElSelect
          v-model="row.employee_id"
          filterable
          :filter-method="(text: string) => (keyword = text)"
          placeholder="姓名或拼音首字母"
          aria-label="申请人"
          @visible-change="keyword = ''"
        >
          <ElOption v-for="item in choices(row.employee_id)" :key="item.id" :label="item.name" :value="item.id" />
        </ElSelect>
      </template>
    </ElTableColumn>
    <ElTableColumn label="钉钉手机号" width="200">
      <template #default="{ row }">
        <ElInput v-model="row.mobile" inputmode="tel" maxlength="20" aria-label="钉钉手机号" />
      </template>
    </ElTableColumn>
    <ElTableColumn label="钉钉里" width="90">
      <template #default="{ row }">{{ row.found ? '有' : '没核对' }}</template>
    </ElTableColumn>
    <ElTableColumn width="80">
      <template #default="{ $index }">
        <ElButton size="small" @click="people.splice($index, 1)">删除</ElButton>
      </template>
    </ElTableColumn>
  </ElTable>
  <div class="panel-buttons">
    <ElButton @click="people.push({ employee_id: '', mobile: '', found: false })">添加</ElButton>
    <ElButton type="primary" :loading="saving" @click="emit('save')">保存人员</ElButton>
  </div>
</template>

<style scoped lang="scss">
.panel-buttons {
  display: flex;
  gap: 8px;
  margin-top: 8px;

  .el-button {
    margin-left: 0;
  }
}
</style>
