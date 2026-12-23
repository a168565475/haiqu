<script setup lang="ts">
import { ref, watch } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import DepartmentLayout from '../../../components/department-layout.vue';
import SheetFrame from '../../../components/sheet-frame.vue';
import SchemeRates from './scheme-rates.vue';
import TaxRules from './tax-rules.vue';
import { useSocialSecurity } from './use-social-security';
import type { Tier } from './use-social-security';

/** 社保缴费标准、每人参保档位和个税扣除，保存后同步到员工档案与草稿工资表 */
const open = defineModel<boolean>({ required: true });
const emit = defineEmits<{ saved: [] }>();
const activeTab = ref<'social' | 'tax'>('social');

const {
  original,
  loadError,
  saveError,
  saving,
  search,
  onlyFactory,
  selectedDept,
  scheme,
  taxScheme,
  tierDrafts,
  taxEnabledDrafts,
  specialDedDrafts,
  fullPersonal,
  fullCompany,
  medicalPersonal,
  departmentOptions,
  activeLabel,
  filteredEmployees,
  fullCount,
  medCount,
  taxEnabledCount,
  specialDedCount,
  changes,
  personalAmount,
  save
} = useSocialSecurity({
  open: () => open.value,
  saved: () => {
    emit('saved');
    open.value = false;
  }
});

const tierOptions: Array<{ value: Tier; label: string }> = [
  { value: 'NONE', label: '不参保' },
  { value: 'MEDICAL', label: '仅医疗' },
  { value: 'FULL', label: '全险种' }
];
const optionsOf = (tier: Tier) =>
  tier === 'CUSTOM' ? [...tierOptions, { value: tier, label: '自定义' }] : tierOptions;

watch(open, () => {
  activeTab.value = 'social';
});
</script>

<template>
  <AppWindowDialog v-model="open" title="社保与个税设置" :width="1080" :height="780">
    <p v-if="!original" class="py-36px text-center text-secondary" role="status">
      {{ loadError || '正在读取社保与个税方案…' }}
    </p>
    <div v-else class="h-full flex-col gap-12px">
      <ElRadioGroup v-model="activeTab" class="flex-none" aria-label="设置内容">
        <ElRadioButton value="social">社保设置（武义）</ElRadioButton>
        <ElRadioButton value="tax">个人所得税设置（2026 累计预扣）</ElRadioButton>
      </ElRadioGroup>

      <template v-if="activeTab === 'social'">
        <p class="flex flex-wrap gap-x-20px">
          <strong class="font-600">社保缴费明细（元/人/月）</strong>
          <span>全险种个人 ¥{{ fullPersonal.toFixed(2) }}</span>
          <span>全险种单位 ¥{{ fullCompany.toFixed(2) }}</span>
          <span>仅医疗个人 ¥{{ medicalPersonal.toFixed(2) }}</span>
        </p>
        <SchemeRates class="flex-none" :scheme="scheme" @edit="Object.assign(scheme, $event)" />
      </template>
      <TaxRules
        v-else
        class="flex-none"
        :rules="taxScheme"
        :brackets="original.tax_brackets ?? []"
        @edit="Object.assign(taxScheme, $event)"
      />

      <div class="flex flex-none flex-wrap items-center gap-12px">
        <strong class="font-600">
          {{
            activeTab === 'social'
              ? `适用员工（全险种 ${fullCount} 人，仅医疗 ${medCount} 人）`
              : `适用员工（代扣 ${taxEnabledCount} 人，已填专项扣除 ${specialDedCount} 人）`
          }}
        </strong>
        <ElCheckbox v-model="onlyFactory" class="ml-auto !mr-0">只看工厂及已参保人员</ElCheckbox>
        <ElInput v-model="search" class="!w-200px" clearable aria-label="搜索人员" placeholder="姓名、部门或车间" />
      </div>

      <DepartmentLayout v-model="selectedDept" class="min-h-200px" :options="departmentOptions">
        <SheetFrame v-if="activeTab === 'social'" class="ss-table" label="适用员工">
          <thead>
            <tr>
              <th class="is-name">姓名</th>
              <th>适用社保档位</th>
              <th class="is-number">个人月扣</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="emp in filteredEmployees" :key="emp.employee_id">
              <td class="is-name" :title="emp.display_name">{{ emp.display_name }}</td>
              <td>
                <ElRadioGroup v-model="tierDrafts[emp.employee_id]" :aria-label="`${emp.display_name}适用社保档位`">
                  <ElRadioButton v-for="item in optionsOf(emp.tier)" :key="item.value" :value="item.value">
                    {{ item.label }}
                  </ElRadioButton>
                </ElRadioGroup>
              </td>
              <td class="is-number">¥{{ personalAmount(emp).toFixed(2) }}</td>
            </tr>
            <tr v-if="!filteredEmployees.length">
              <td class="text-secondary" colspan="3">{{ activeLabel }}没有符合条件的员工</td>
            </tr>
          </tbody>
        </SheetFrame>
        <SheetFrame v-else class="ss-table" label="个税适用员工">
          <thead>
            <tr>
              <th class="is-name">姓名</th>
              <th>参与代扣个税</th>
              <th>月专项附加扣除（元/月）</th>
              <th class="is-number">个人月社保</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="emp in filteredEmployees" :key="emp.employee_id">
              <td class="is-name" :title="emp.display_name">{{ emp.display_name }}</td>
              <td>
                <ElSwitch
                  v-model="taxEnabledDrafts[emp.employee_id]"
                  :aria-label="`${emp.display_name}参与代扣个税`"
                  :disabled="!taxScheme.enabled"
                />
              </td>
              <td>
                <ElInputNumber
                  v-model="specialDedDrafts[emp.employee_id]"
                  class="!w-112px"
                  :aria-label="`${emp.display_name}月专项附加扣除`"
                  :controls="false"
                  :min="0"
                  :step="500"
                  :precision="2"
                  :disabled="!taxScheme.enabled || !taxEnabledDrafts[emp.employee_id]"
                />
              </td>
              <td class="is-number">¥{{ personalAmount(emp).toFixed(2) }}</td>
            </tr>
            <tr v-if="!filteredEmployees.length">
              <td class="text-secondary" colspan="4">{{ activeLabel }}没有符合条件的员工</td>
            </tr>
          </tbody>
        </SheetFrame>
      </DepartmentLayout>
      <ElAlert v-if="saveError" class="flex-none" type="error" :title="saveError" show-icon :closable="false" />
    </div>

    <template #footer>
      <ElButton @click="open = false">取消</ElButton>
      <ElButton type="primary" :disabled="!changes" :loading="saving" @click="save">保存并同步到员工与工资表</ElButton>
    </template>
  </AppWindowDialog>
</template>
