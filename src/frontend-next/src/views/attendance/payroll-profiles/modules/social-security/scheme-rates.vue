<script setup lang="ts">
import type { SocialSecurityScheme } from '@/types/attendance';

/** 单位和个人每月各缴多少 */
defineProps<{ scheme: SocialSecurityScheme }>();
const emit = defineEmits<{ edit: [change: Partial<SocialSecurityScheme>] }>();

const insurances = ['基本养老', '失业保险', '基本医疗', '工伤保险'];
const payers: Array<{ label: string; keys: Array<keyof SocialSecurityScheme> }> = [
  { label: '单位缴纳', keys: ['pension_company', 'unemployment_company', 'medical_company', 'injury_company'] },
  { label: '个人缴纳', keys: ['pension_personal', 'unemployment_personal', 'medical_personal'] }
];
</script>

<template>
  <table class="rates" aria-label="社保缴费明细（元/人/月）">
    <thead>
      <tr>
        <th scope="col">缴费方</th>
        <th v-for="name in insurances" :key="name" scope="col">{{ name }}</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="payer in payers" :key="payer.label">
        <th scope="row">{{ payer.label }}</th>
        <td v-for="(name, index) in insurances" :key="name">
          <ElInputNumber
            v-if="payer.keys[index]"
            class="!w-112px"
            :model-value="scheme[payer.keys[index]!]"
            :aria-label="`${payer.label}${name}`"
            :controls="false"
            :min="0"
            :precision="2"
            @update:model-value="emit('edit', { [payer.keys[index]!]: $event })"
          />
          <span v-else class="text-secondary">仅单位承担</span>
        </td>
      </tr>
    </tbody>
  </table>
</template>

<style scoped>
.rates :is(th, td) {
  padding: 4px 16px 4px 0;
  font-weight: 400;
  text-align: left;
}

.rates thead th {
  color: var(--erp-color-text-secondary);
}
</style>
