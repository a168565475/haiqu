<script setup lang="ts">
import { computed, reactive, ref, shallowRef, watch } from 'vue'
import {
  ElButton,
  ElCheckbox,
  ElInput,
  ElInputNumber,
  ElMessage,
  ElPopover,
  ElRadioButton,
  ElRadioGroup,
  ElSwitch,
  ElTabPane,
  ElTabs,
  ElTag,
} from 'element-plus'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import EmployeeDirectoryLayout from '@/views/employees/EmployeeDirectoryLayout.vue'
import { useEmployeeDepartments } from '@/views/employees/useEmployeeDepartments'
import * as api from '@/api/attendance'
import type { SocialSecurityConfigResponse, SocialSecurityEmployeeRow, SocialSecurityScheme, TaxScheme } from '@/types/attendance'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [] }>()

const original = shallowRef<SocialSecurityConfigResponse>()
const activeTab = ref<'social' | 'tax'>('social')
const loadError = ref('')
const saving = ref(false)
const search = ref('')
const onlyFactory = ref(true)
const selectedDept = ref('all')

const scheme = reactive<SocialSecurityScheme>({
  pension_company: 819.52,
  pension_personal: 409.76,
  unemployment_company: 25.61,
  unemployment_personal: 25.61,
  injury_company: 115.25,
  medical_company: 384.15,
  medical_personal: 102.44,
})

const taxScheme = reactive<TaxScheme>({
  enabled: true,
  monthly_threshold: 5000,
})

const tierDrafts = ref<Record<string, SocialSecurityEmployeeRow['tier']>>({})
const taxEnabledDrafts = ref<Record<string, boolean>>({})
const specialDedDrafts = ref<Record<string, number>>({})

const fullPersonal = computed(() =>
  Math.round((scheme.pension_personal + scheme.unemployment_personal + scheme.medical_personal) * 100) / 100,
)
const fullCompany = computed(() =>
  Math.round((scheme.pension_company + scheme.unemployment_company + scheme.injury_company + scheme.medical_company) * 100) / 100,
)
const medicalPersonal = computed(() => Math.round(scheme.medical_personal * 100) / 100)

const scopedEmployees = computed(() => (original.value?.employees ?? []).filter(e =>
  !onlyFactory.value || e.in_factory || e.tier !== 'NONE' || tierDrafts.value[e.employee_id] !== 'NONE',
))
const matchingEmployees = computed(() => {
  const kw = search.value.trim().toLowerCase()
  return kw ? scopedEmployees.value.filter(e =>
    `${e.display_name} ${e.department_name} ${e.workshop_name}`.toLowerCase().includes(kw),
  ) : scopedEmployees.value
})

const { options: departmentOptions, activeLabel, visibleRows: filteredEmployees } = useEmployeeDepartments(
  () => original.value?.department_tree ?? [],
  () => matchingEmployees.value,
  selectedDept,
  () => scopedEmployees.value,
)
watch(departmentOptions, options => {
  if (!options.some(option => option.id === selectedDept.value)) selectedDept.value = 'all'
})

const fullCount = computed(() => Object.values(tierDrafts.value).filter(t => t === 'FULL').length)
const medCount = computed(() => Object.values(tierDrafts.value).filter(t => t === 'MEDICAL').length)
const taxEnabledCount = computed(() => Object.values(taxEnabledDrafts.value).filter(Boolean).length)
const specialDedCount = computed(() => Object.values(specialDedDrafts.value).filter(v => Number(v || 0) > 0).length)

// 提交档位会同步覆盖工资草稿，只有改档或对应个人缴费标准变化时才提交。
function changedTier(emp: SocialSecurityEmployeeRow) {
  const tier = tierDrafts.value[emp.employee_id]
  if (tier === 'CUSTOM') return
  if (tier !== emp.tier) return tier
  if (tier === 'FULL' && fullPersonal.value !== original.value?.totals.full_personal) return tier
  if (tier === 'MEDICAL' && medicalPersonal.value !== original.value?.totals.medical_personal) return tier
}

function personalAmount(emp: SocialSecurityEmployeeRow) {
  switch (changedTier(emp)) {
    case 'FULL': return fullPersonal.value
    case 'MEDICAL': return medicalPersonal.value
    case 'NONE': return 0
    default: return emp.social_security_personal
  }
}

const changes = computed(() => {
  const config = original.value
  if (!config || !Object.values(scheme).every(Number.isFinite) || !Number.isFinite(taxScheme.monthly_threshold)) return null
  const schemeChanged = (Object.keys(scheme) as (keyof SocialSecurityScheme)[])
    .some(key => scheme[key] !== config.scheme[key])
  const employee_tiers = config.employees.flatMap(emp => {
    const tier = changedTier(emp)
    return tier ? [{ employee_id: emp.employee_id, tier }] : []
  })
  const origTax: TaxScheme = config.tax_scheme ?? { enabled: true, monthly_threshold: 5000 }
  const taxSchemeChanged =
    taxScheme.enabled !== origTax.enabled ||
    Number(taxScheme.monthly_threshold) !== Number(origTax.monthly_threshold)
  const employee_tax_settings = config.employees.flatMap(emp => {
    const origEnabled = emp.income_tax_enabled ?? true
    const origSpecial = Number(emp.special_additional_deduction ?? 0)
    const nextEnabled = taxEnabledDrafts.value[emp.employee_id] ?? origEnabled
    const nextSpecial = Number(specialDedDrafts.value[emp.employee_id] ?? origSpecial)
    if (nextEnabled === origEnabled && nextSpecial === origSpecial) return []
    return [{
      employee_id: emp.employee_id,
      income_tax_enabled: nextEnabled,
      special_additional_deduction: nextSpecial,
    }]
  })
  if (!schemeChanged && !employee_tiers.length && !taxSchemeChanged && !employee_tax_settings.length) return null
  return {
    ...(schemeChanged ? { scheme: { ...scheme } } : {}),
    employee_tiers,
    ...(taxSchemeChanged ? { tax_scheme: { ...taxScheme } } : {}),
    ...(employee_tax_settings.length ? { employee_tax_settings } : {}),
  }
})

async function save() {
  if (saving.value || !changes.value) return
  saving.value = true
  try {
    const res = await api.saveSocialSecurityConfig(changes.value)
    ElMessage.success(`已保存社保与个税设置（全险种个人 ¥${res.full_personal} / 仅医疗 ¥${res.medical_personal}），同步更新 ${res.updated} 名员工与草稿工资表`)
    emit('saved')
    emit('update:modelValue', false)
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    saving.value = false
  }
}

watch(
  () => props.modelValue,
  async (open, _, onCleanup) => {
    original.value = undefined
    loadError.value = ''
    selectedDept.value = 'all'
    activeTab.value = 'social'
    if (!open) return
    let active = true
    onCleanup(() => { active = false })
    try {
      const config = await api.getSocialSecurityConfig()
      if (!active) return
      Object.assign(scheme, config.scheme)
      Object.assign(taxScheme, config.tax_scheme ?? { enabled: true, monthly_threshold: 5000 })
      tierDrafts.value = Object.fromEntries(config.employees.map(emp => [emp.employee_id, emp.tier]))
      taxEnabledDrafts.value = Object.fromEntries(config.employees.map(emp => [emp.employee_id, emp.income_tax_enabled ?? true]))
      specialDedDrafts.value = Object.fromEntries(config.employees.map(emp => [emp.employee_id, emp.special_additional_deduction ?? 0]))
      original.value = config
    } catch (error) {
      if (active) loadError.value = api.workbenchError(error)
    }
  },
  { immediate: true },
)
</script>

<template>
  <AppWindowDialog
    :model-value="modelValue"
    title="社保与个税设置"
    :width="1120"
    :height="780"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div v-if="!original" class="ss-loading" role="status">{{ loadError || '正在读取社保与个税方案…' }}</div>
    <div v-else class="ss-body erp-glass-list">
      <ElTabs v-model="activeTab" class="ss-tabs">
        <ElTabPane name="social" label="社保设置（武义）" />
        <ElTabPane name="tax" label="个人所得税设置（2026 累计预扣）" />
      </ElTabs>

      <template v-if="activeTab === 'social'">
        <section class="ss-scheme">
        <div class="ss-scheme-head">
          <strong>社保缴费明细（元/人/月）</strong>
          <div class="ss-totals">
            <ElTag type="success">全险种个人 ¥{{ fullPersonal.toFixed(2) }}</ElTag>
            <ElTag type="info">全险种单位 ¥{{ fullCompany.toFixed(2) }}</ElTag>
            <ElTag type="warning">仅医疗个人 ¥{{ medicalPersonal.toFixed(2) }}</ElTag>
          </div>
        </div>
        <div class="erp-list-table-frame">
          <div class="erp-list-table-scroll">
            <table class="ss-rates erp-list-native-table erp-table-editor" aria-label="社保缴费明细（元/人/月）">
              <thead>
                <tr>
                  <th scope="col" style="width: 96px">缴费方</th>
                  <th scope="col" class="center">基本养老</th>
                  <th scope="col" class="center">失业保险</th>
                  <th scope="col" class="center">基本医疗</th>
                  <th scope="col" class="center">工伤保险</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th scope="row">单位缴纳</th>
                  <td><ElInputNumber v-model="scheme.pension_company" aria-label="单位缴纳基本养老" :min="0" :precision="2" /></td>
                  <td><ElInputNumber v-model="scheme.unemployment_company" aria-label="单位缴纳失业保险" :min="0" :precision="2" /></td>
                  <td><ElInputNumber v-model="scheme.medical_company" aria-label="单位缴纳基本医疗" :min="0" :precision="2" /></td>
                  <td><ElInputNumber v-model="scheme.injury_company" aria-label="单位缴纳工伤保险" :min="0" :precision="2" /></td>
                </tr>
                <tr>
                  <th scope="row">个人缴纳</th>
                  <td><ElInputNumber v-model="scheme.pension_personal" aria-label="个人缴纳基本养老" :min="0" :precision="2" /></td>
                  <td><ElInputNumber v-model="scheme.unemployment_personal" aria-label="个人缴纳失业保险" :min="0" :precision="2" /></td>
                  <td><ElInputNumber v-model="scheme.medical_personal" aria-label="个人缴纳基本医疗" :min="0" :precision="2" /></td>
                  <td class="center txt-muted">仅单位承担</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section class="ss-people">
        <div class="ss-people-head">
          <strong>适用员工（全险种 {{ fullCount }} 人，仅医疗 {{ medCount }} 人）</strong>
          <div class="ss-filters">
            <ElCheckbox v-model="onlyFactory">只看工厂及已参保人员</ElCheckbox>
            <ElInput v-model="search" clearable aria-label="搜索社保人员" placeholder="姓名、部门或车间" style="width: 160px" />
          </div>
        </div>
        <EmployeeDirectoryLayout v-model="selectedDept" :options="departmentOptions">
          <div class="ss-table-wrap erp-list-table-frame">
            <div class="erp-list-table-scroll">
              <table class="ss-table erp-list-native-table erp-list-native-table--nowrap" aria-label="适用员工">
                <thead>
                  <tr>
                    <th style="width: 132px">姓名</th>
                    <th>适用社保档位</th>
                    <th class="num" style="width: 116px">个人月扣</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="emp in filteredEmployees" :key="emp.employee_id">
                    <td :title="emp.display_name">{{ emp.display_name }}</td>
                    <td :class="{ 'ss-custom': emp.tier === 'CUSTOM' }">
                      <ElRadioGroup v-model="tierDrafts[emp.employee_id]" :aria-label="emp.display_name + '适用社保档位'">
                        <ElRadioButton value="NONE">不参保</ElRadioButton>
                        <ElRadioButton value="MEDICAL">仅医疗</ElRadioButton>
                        <ElRadioButton value="FULL">全险种</ElRadioButton>
                        <ElRadioButton v-if="emp.tier === 'CUSTOM'" value="CUSTOM">自定义</ElRadioButton>
                      </ElRadioGroup>
                    </td>
                    <td class="num">
                      <span v-if="tierDrafts[emp.employee_id] === 'NONE'" class="txt-muted">¥0.00</span>
                      <b v-else :class="{ 'txt-green': tierDrafts[emp.employee_id] === 'FULL', 'txt-amber': tierDrafts[emp.employee_id] === 'MEDICAL' }">¥{{ personalAmount(emp).toFixed(2) }}</b>
                    </td>
                  </tr>
                  <tr v-if="!filteredEmployees.length"><td class="empty" colspan="3">{{ activeLabel }}没有符合条件的员工</td></tr>
                </tbody>
              </table>
            </div>
          </div>
        </EmployeeDirectoryLayout>
      </section>
      </template>

      <template v-else>
        <section class="ss-scheme tax-rule-card">
          <div class="ss-scheme-head">
            <strong>个人所得税全局规则（2026 综合所得七级超额累进）</strong>
            <div class="ss-totals">
              <ElPopover trigger="hover" placement="bottom" :width="440">
                <template #reference>
                  <ElTag type="info" style="cursor: pointer">查看 2026 七级税率表</ElTag>
                </template>
                <table class="tax-bracket-table">
                  <thead>
                    <tr>
                      <th>级数</th>
                      <th>全年应纳税所得额</th>
                      <th>税率</th>
                      <th>速算扣除数</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="b in (original.tax_brackets ?? [])" :key="b.level">
                      <td>{{ b.level }}</td>
                      <td>{{ b.range }}</td>
                      <td>{{ b.rate }}%</td>
                      <td>¥{{ b.quick_deduction.toLocaleString('zh-CN') }}</td>
                    </tr>
                  </tbody>
                </table>
              </ElPopover>
            </div>
          </div>
          <div class="tax-global-bar">
            <label class="tax-field">
              <span>工资表自动计算个税：</span>
              <ElSwitch v-model="taxScheme.enabled" />
              <span class="txt-muted">{{ taxScheme.enabled ? '已启用（按累计预扣法自动算，工资表内仍可手改）' : '已关闭（自动税额为零，手填税额保留）' }}</span>
            </label>
            <label class="tax-field">
              <span>月起征点（基本减除）：</span>
              <ElInputNumber v-model="taxScheme.monthly_threshold" :min="0" :step="500" :precision="2" style="width: 140px" />
              <span class="txt-muted">元/月（现行法规 5,000 元/月，每年 60,000 元）</span>
            </label>
          </div>
        </section>

        <section class="ss-people">
          <div class="ss-people-head">
            <strong>适用员工个税与专项附加扣除（代扣 {{ taxEnabledCount }} 人，已填专项扣除 {{ specialDedCount }} 人）</strong>
            <div class="ss-filters">
              <ElCheckbox v-model="onlyFactory">只看工厂及已参保人员</ElCheckbox>
              <ElInput v-model="search" clearable aria-label="搜索个税人员" placeholder="姓名、部门或车间" style="width: 160px" />
            </div>
          </div>
          <EmployeeDirectoryLayout v-model="selectedDept" :options="departmentOptions">
            <div class="ss-table-wrap erp-list-table-frame">
              <div class="erp-list-table-scroll">
                <table class="ss-table erp-list-native-table erp-list-native-table--nowrap erp-table-editor" aria-label="个税适用员工">
                  <thead>
                    <tr>
                      <th style="width: 132px">姓名</th>
                      <th style="width: 120px" class="center">参与代扣个税</th>
                      <th style="width: 220px" class="center">月专项附加扣除（元/月）</th>
                      <th class="num" style="width: 120px">个人月社保</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="emp in filteredEmployees" :key="emp.employee_id">
                      <td :title="emp.display_name">{{ emp.display_name }}</td>
                      <td class="center">
                        <ElSwitch
                          v-model="taxEnabledDrafts[emp.employee_id]"
                          :aria-label="emp.display_name + '参与代扣个税'"
                          :disabled="!taxScheme.enabled"
                        />
                      </td>
                      <td>
                        <ElInputNumber
                          v-model="specialDedDrafts[emp.employee_id]"
                          :aria-label="emp.display_name + '月专项附加扣除'"
                          :min="0"
                          :step="500"
                          :precision="2"
                          :disabled="!taxScheme.enabled || !taxEnabledDrafts[emp.employee_id]"
                          style="width: 100%"
                        />
                      </td>
                      <td class="num">
                        <span v-if="personalAmount(emp) <= 0" class="txt-muted">¥0.00</span>
                        <b v-else>¥{{ personalAmount(emp).toFixed(2) }}</b>
                      </td>
                    </tr>
                    <tr v-if="!filteredEmployees.length"><td class="empty" colspan="4">{{ activeLabel }}没有符合条件的员工</td></tr>
                  </tbody>
                </table>
              </div>
            </div>
          </EmployeeDirectoryLayout>
        </section>
      </template>
    </div>

    <template #footer>
      <ElButton @click="emit('update:modelValue', false)">取消</ElButton>
      <ElButton type="primary" :disabled="!changes" :loading="saving" @click="save">保存并同步到员工与工资表</ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped>
.ss-loading {
  padding: 36px 0;
  text-align: center;
  color: var(--erp-color-text-secondary);
}

.ss-body { font-size: 13px; }
.ss-tabs { flex: none; margin-bottom: 6px; --el-tabs-header-height: 34px; }
.ss-tabs :deep(.el-tabs__header) { margin: 0; }
.tax-rule-card {
  padding: 12px 14px;
  border: 1px solid var(--erp-color-border-subtle);
  border-radius: 10px;
  background: var(--erp-table-background);
}
.tax-global-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px 24px;
}
.tax-field {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}
.tax-bracket-table { width: 100%; border-collapse: collapse; font-size: 12px; }
.tax-bracket-table th, .tax-bracket-table td {
  padding: 5px 8px;
  border-bottom: 1px solid #e2e8f0;
  text-align: center;
}
.tax-bracket-table th { background: #f8fafc; font-weight: 600; }

.ss-scheme { flex: none; }
.ss-rates { min-width: 740px; }
.ss-rates tbody th { position: static; background: var(--erp-table-background); }
.ss-rates td { padding-inline: 6px; }
.ss-rates .el-input-number { width: 100%; }
.ss-rates :deep(.el-input-number__decrease),
.ss-rates :deep(.el-input-number__increase) {
  inset-block: 0;
  border-block: 1px solid transparent;
  background-clip: padding-box;
}

.ss-scheme-head,
.ss-people-head {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.ss-totals,
.ss-filters {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.ss-people {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
}

/* 弹窗底色不透出工作区背景，给部门树补上同一主题底色，让层级线清晰可见。 */
.ss-people :deep(.employee-department-layout > aside) {
  border-radius: var(--erp-glass-radius);
  background: var(--erp-page-background);
  background-size: 100vw 100dvh;
}

.ss-people .ss-table-wrap { min-height: 160px; flex: 1; }
.ss-table { min-width: 530px; }
.ss-table :deep(.el-radio-button__inner) {
  height: 32px;
  padding: 0 14px;
  font-size: 13px;
  line-height: 32px;
}
.ss-table .ss-custom :deep(.el-radio-button__inner) { padding-inline: 6px; }
.txt-green { color: var(--erp-color-success); }
.txt-amber { color: var(--erp-color-warning); }
.txt-muted { color: var(--erp-color-text-secondary); }
</style>
