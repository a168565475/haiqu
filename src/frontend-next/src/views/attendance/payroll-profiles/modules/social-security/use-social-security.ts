import { computed, reactive, ref, shallowRef, watch } from 'vue';
import { ElMessage } from 'element-plus';
import * as api from '@/api/attendance';
import type {
  SocialSecurityConfigResponse,
  SocialSecurityEmployeeRow,
  SocialSecurityScheme,
  TaxScheme
} from '@/types/attendance';
import { useEmployeeDepartments } from '@/views/employees/useEmployeeDepartments';
import { roundMoney } from '../../../components/amount';

export type Tier = SocialSecurityEmployeeRow['tier'];

const DEFAULT_TAX: TaxScheme = { enabled: true, monthly_threshold: 5000 };

/** 社保和个税设置的草稿。只提交真正改过的档位和金额，因为提交会同步覆盖草稿工资表 */
export function useSocialSecurity(source: { open: () => boolean; saved: () => void }) {
  const original = shallowRef<SocialSecurityConfigResponse>();
  const loadError = ref('');
  const saveError = ref('');
  const saving = ref(false);
  const search = ref('');
  const onlyFactory = ref(false);
  const selectedDept = ref('all');

  const scheme = reactive<SocialSecurityScheme>({
    pension_company: 0,
    pension_personal: 0,
    unemployment_company: 0,
    unemployment_personal: 0,
    injury_company: 0,
    medical_company: 0,
    medical_personal: 0
  });
  const taxScheme = reactive<TaxScheme>({ ...DEFAULT_TAX });
  const tierDrafts = ref<Record<string, Tier>>({});
  const taxEnabledDrafts = ref<Record<string, boolean>>({});
  const specialDedDrafts = ref<Record<string, number>>({});

  const fullPersonal = computed(() =>
    roundMoney(scheme.pension_personal + scheme.unemployment_personal + scheme.medical_personal)
  );
  const fullCompany = computed(() =>
    roundMoney(scheme.pension_company + scheme.unemployment_company + scheme.injury_company + scheme.medical_company)
  );
  const medicalPersonal = computed(() => roundMoney(scheme.medical_personal));

  const scopedEmployees = computed(() =>
    (original.value?.employees ?? []).filter(
      emp => !onlyFactory.value || emp.in_factory || emp.tier !== 'NONE' || tierDrafts.value[emp.employee_id] !== 'NONE'
    )
  );
  const matchingEmployees = computed(() => {
    const text = search.value.trim().toLowerCase();
    if (!text) return scopedEmployees.value;
    return scopedEmployees.value.filter(emp =>
      `${emp.display_name} ${emp.department_name} ${emp.workshop_name}`.toLowerCase().includes(text)
    );
  });
  const {
    options: departmentOptions,
    activeLabel,
    visibleRows: filteredEmployees
  } = useEmployeeDepartments(
    () => original.value?.department_tree ?? [],
    () => matchingEmployees.value,
    selectedDept,
    () => scopedEmployees.value
  );
  watch(departmentOptions, options => {
    if (!options.some(option => option.id === selectedDept.value)) selectedDept.value = 'all';
  });

  const tierCount = (tier: Tier) => Object.values(tierDrafts.value).filter(item => item === tier).length;
  const fullCount = computed(() => tierCount('FULL'));
  const medCount = computed(() => tierCount('MEDICAL'));
  const taxEnabledCount = computed(() => Object.values(taxEnabledDrafts.value).filter(Boolean).length);
  const specialDedCount = computed(
    () => Object.values(specialDedDrafts.value).filter(value => Number(value || 0) > 0).length
  );

  /** 改了档，或对应个人缴费标准变了，才需要提交 */
  function changedTier(emp: SocialSecurityEmployeeRow): Exclude<Tier, 'CUSTOM'> | undefined {
    const tier = tierDrafts.value[emp.employee_id];
    if (!tier || tier === 'CUSTOM') return undefined;
    if (tier !== emp.tier) return tier;
    const totals = original.value?.totals;
    if (tier === 'FULL' && fullPersonal.value !== totals?.full_personal) return tier;
    if (tier === 'MEDICAL' && medicalPersonal.value !== totals?.medical_personal) return tier;
    return undefined;
  }

  function personalAmount(emp: SocialSecurityEmployeeRow) {
    const tier = changedTier(emp);
    if (!tier) return emp.social_security_personal;
    return { FULL: fullPersonal.value, MEDICAL: medicalPersonal.value, NONE: 0 }[tier];
  }

  function changedTax(emp: SocialSecurityEmployeeRow) {
    const savedEnabled = emp.income_tax_enabled ?? true;
    const savedSpecial = Number(emp.special_additional_deduction ?? 0);
    const enabled = taxEnabledDrafts.value[emp.employee_id] ?? savedEnabled;
    const special = Number(specialDedDrafts.value[emp.employee_id] ?? savedSpecial);
    if (enabled === savedEnabled && special === savedSpecial) return [];
    return [{ employee_id: emp.employee_id, income_tax_enabled: enabled, special_additional_deduction: special }];
  }

  const changes = computed(() => {
    const config = original.value;
    if (!config || !Object.values(scheme).every(Number.isFinite)) return null;
    if (!Number.isFinite(taxScheme.monthly_threshold)) return null;
    const schemeChanged = (Object.keys(scheme) as Array<keyof SocialSecurityScheme>).some(
      key => scheme[key] !== config.scheme[key]
    );
    const employeeTiers = config.employees.flatMap(emp => {
      const tier = changedTier(emp);
      return tier ? [{ employee_id: emp.employee_id, tier }] : [];
    });
    const savedTax = config.tax_scheme ?? DEFAULT_TAX;
    const taxChanged =
      taxScheme.enabled !== savedTax.enabled ||
      Number(taxScheme.monthly_threshold) !== Number(savedTax.monthly_threshold);
    const employeeTax = config.employees.flatMap(changedTax);
    if (!schemeChanged && !employeeTiers.length && !taxChanged && !employeeTax.length) return null;
    return {
      ...(schemeChanged ? { scheme: { ...scheme } } : {}),
      employee_tiers: employeeTiers,
      ...(taxChanged ? { tax_scheme: { ...taxScheme } } : {}),
      ...(employeeTax.length ? { employee_tax_settings: employeeTax } : {})
    };
  });

  function showConfig(config: SocialSecurityConfigResponse) {
    const byEmployee = <T>(pick: (emp: SocialSecurityEmployeeRow) => T) =>
      Object.fromEntries(config.employees.map(emp => [emp.employee_id, pick(emp)]));
    Object.assign(scheme, config.scheme);
    Object.assign(taxScheme, config.tax_scheme ?? DEFAULT_TAX);
    tierDrafts.value = byEmployee(emp => emp.tier);
    taxEnabledDrafts.value = byEmployee(emp => emp.income_tax_enabled ?? true);
    specialDedDrafts.value = byEmployee(emp => emp.special_additional_deduction ?? 0);
    original.value = config;
  }

  async function save() {
    if (saving.value || !changes.value) return;
    saving.value = true;
    saveError.value = '';
    try {
      const result = await api.saveSocialSecurityConfig(changes.value);
      ElMessage.success(
        `已保存社保与个税设置（全险种个人 ¥${result.full_personal} / 仅医疗 ¥${result.medical_personal}），同步更新 ${result.updated} 名员工与草稿工资表`
      );
      source.saved();
    } catch (error) {
      saveError.value = api.workbenchError(error);
    } finally {
      saving.value = false;
    }
  }

  watch(
    source.open,
    async (open, _, onCleanup) => {
      original.value = undefined;
      loadError.value = '';
      saveError.value = '';
      selectedDept.value = 'all';
      if (!open) return;
      let active = true;
      onCleanup(() => {
        active = false;
      });
      try {
        const config = await api.getSocialSecurityConfig();
        if (active) showConfig(config);
      } catch (error) {
        if (active) loadError.value = api.workbenchError(error);
      }
    },
    { immediate: true }
  );

  return {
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
  };
}
