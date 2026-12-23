import { type VueWrapper, flushPromises, mount } from '@vue/test-utils';
import ElementPlus, { ElInputNumber, ElMessage, ElRadioGroup } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/attendance';
import type { SocialSecurityConfigResponse } from '@/types/attendance';
import SocialSecurityDialog from './social-security-dialog.vue';

vi.mock('@/api/attendance', () => ({
  getSocialSecurityConfig: vi.fn(),
  saveSocialSecurityConfig: vi.fn(),
  workbenchError: () => '方案读取失败'
}));

const config: SocialSecurityConfigResponse = {
  scheme: {
    pension_personal: 400,
    unemployment_personal: 20,
    medical_personal: 100,
    pension_company: 800,
    unemployment_company: 20,
    medical_company: 300,
    injury_company: 80
  },
  totals: {
    full_personal: 520,
    full_company: 1200,
    full_total: 1720,
    medical_personal: 100,
    medical_company: 300,
    medical_total: 400
  },
  department_tree: [
    { id: 'company', unit_code: 'HAIQU', unit_name: '嗨趣', parent_id: null },
    { id: 'production', unit_code: 'DEPT_PRODUCTION', unit_name: '生产部', parent_id: 'company' },
    { id: 'sales', unit_code: 'SALES', unit_name: '销售部', parent_id: 'company' }
  ],
  employees: [
    {
      employee_id: 'a',
      display_name: '甲',
      department_name: '销售部',
      department_ids: ['sales'],
      workshop_name: '',
      in_factory: false,
      tier: 'CUSTOM',
      social_security_personal: 193.27
    },
    {
      employee_id: 'b',
      display_name: '乙',
      department_name: '生产部 / 销售部',
      department_ids: ['production', 'sales'],
      workshop_name: '金工车间',
      in_factory: true,
      tier: 'FULL',
      social_security_personal: 520
    },
    {
      employee_id: 'c',
      display_name: '丙',
      department_name: '生产部',
      department_ids: ['production'],
      workshop_name: '装配车间',
      in_factory: true,
      tier: 'MEDICAL',
      social_security_personal: 100
    },
    {
      employee_id: 'd',
      display_name: '丁',
      department_name: '生产部',
      department_ids: ['production'],
      workshop_name: '',
      in_factory: true,
      tier: 'NONE',
      social_security_personal: 0
    }
  ]
};

let wrapper: VueWrapper;
const save = () => wrapper.get('button.el-button--primary');
const row = (name: string) => wrapper.findAll('.ss-table tbody tr').find(tr => tr.get('td').text() === name)!;
const group = (name: string) => row(name).getComponent(ElRadioGroup);

beforeEach(async () => {
  vi.clearAllMocks();
  vi.mocked(api.getSocialSecurityConfig).mockResolvedValue(config);
  vi.mocked(api.saveSocialSecurityConfig).mockResolvedValue({ updated: 1, full_personal: 520, medical_personal: 100 });
  wrapper = mount(SocialSecurityDialog, {
    props: { modelValue: true },
    global: {
      plugins: [ElementPlus],
      stubs: {
        AppWindowDialog: {
          props: ['modelValue'],
          template: '<div v-if="modelValue"><slot /><slot name="footer" /></div>'
        }
      }
    }
  });
  await flushPromises();
});

afterEach(() => {
  wrapper.unmount();
  ElMessage.closeAll();
});

describe('社保个人月扣', () => {
  it('按部门和实际车间切换不重读名单，也不丢失改档或提交未改的自定义金额', async () => {
    const select = (label: string) => wrapper.get(`nav button[aria-label="${label}"]`).trigger('click');
    expect(wrapper.get('nav[aria-label="部门架构"]').text()).not.toMatch(/嗨趣（直属）|未分配部门/);
    expect(wrapper.get('.ss-table thead').text()).not.toContain('部门');
    expect(row('甲').findAll('td')).toHaveLength(3);
    expect(wrapper.findAll('.ss-table tbody tr').map(tr => tr.get('td').text())).toEqual(['丙', '丁', '乙', '甲']);
    await select('生产部，3 人');
    expect(wrapper.findAll('.ss-table tbody tr')).toHaveLength(3);
    await select('金工车间，1 人');
    expect(row('乙').text()).toContain('乙');
    group('乙').vm.$emit('update:modelValue', 'MEDICAL');
    await select('未分配车间，1 人');
    expect(row('丁').text()).toContain('丁');
    await select('销售部，2 人');
    expect(row('甲').get('.is-number').text()).toBe('¥193.27');
    expect(group('乙').props('modelValue')).toBe('MEDICAL');
    await select('装配车间，1 人');
    expect(row('丙').text()).toContain('丙');
    await save().trigger('click');
    expect(api.getSocialSecurityConfig).toHaveBeenCalledOnce();
    expect(api.saveSocialSecurityConfig).toHaveBeenCalledWith({
      employee_tiers: [{ employee_id: 'b', tier: 'MEDICAL' }]
    });
  });

  it('非工厂自定义员工显示原金额，改为不参保再切回可恢复，无修改不提交', async () => {
    expect(row('甲').text()).toContain('自定义');
    expect(group('甲').props('modelValue')).toBe('CUSTOM');
    expect(row('甲').get('.is-number').text()).toBe('¥193.27');
    expect(row('乙').text()).not.toContain('自定义');
    expect(save().attributes('disabled')).toBeDefined();
    group('甲').vm.$emit('update:modelValue', 'NONE');
    await flushPromises();
    expect(row('甲').get('.is-number').text()).toBe('¥0.00');
    expect(save().attributes('disabled')).toBeUndefined();
    group('甲').vm.$emit('update:modelValue', 'CUSTOM');
    await flushPromises();
    expect(row('甲').get('.is-number').text()).toBe('¥193.27');
    expect(save().attributes('disabled')).toBeDefined();
    await save().trigger('click');
    expect(api.saveSocialSecurityConfig).not.toHaveBeenCalled();
  });

  it.each([
    ['甲', 'a', 'NONE', '¥0.00'],
    ['甲', 'a', 'MEDICAL', '¥100.00'],
    ['丁', 'd', 'FULL', '¥520.00']
  ] as const)('%s 改档只提交员工 %s 的 %s 档', async (name, employee_id, tier, amount) => {
    group(name).vm.$emit('update:modelValue', tier);
    await flushPromises();
    expect(row(name).get('.is-number').text()).toBe(amount);
    await save().trigger('click');
    await flushPromises();
    expect(api.saveSocialSecurityConfig).toHaveBeenCalledWith({ employee_tiers: [{ employee_id, tier }] });
    expect(wrapper.emitted('saved')).toEqual([[]]);
    expect(wrapper.emitted('update:modelValue')).toEqual([[false]]);
  });

  it.each([
    {
      label: '单位养老',
      field: '单位缴纳基本养老',
      edit: { pension_company: 810 },
      full: '¥520.00',
      medical: '¥100.00',
      tiers: []
    },
    {
      label: '个人养老',
      field: '个人缴纳基本养老',
      edit: { pension_personal: 410 },
      full: '¥530.00',
      medical: '¥100.00',
      tiers: [{ employee_id: 'b', tier: 'FULL' }]
    },
    {
      label: '个人医疗',
      field: '个人缴纳基本医疗',
      edit: { medical_personal: 110 },
      full: '¥530.00',
      medical: '¥110.00',
      tiers: [
        { employee_id: 'b', tier: 'FULL' },
        { employee_id: 'c', tier: 'MEDICAL' }
      ]
    }
  ])('修改$label时只同步受影响档位，不覆盖自定义或不参保员工', async ({ field, edit, full, medical, tiers }) => {
    wrapper
      .findAllComponents(ElInputNumber)
      .find(item => item.props('ariaLabel') === field)!
      .vm.$emit('update:modelValue', Object.values(edit)[0]);
    await flushPromises();
    expect(row('甲').get('.is-number').text()).toBe('¥193.27');
    expect(row('乙').get('.is-number').text()).toBe(full);
    expect(row('丙').get('.is-number').text()).toBe(medical);
    await save().trigger('click');
    expect(api.saveSocialSecurityConfig).toHaveBeenCalledWith({
      scheme: { ...config.scheme, ...edit },
      employee_tiers: tiers
    });
  });

  it('重开时未读取完成、读取失败和旧请求迟到都不能保存上次的改动', async () => {
    group('甲').vm.$emit('update:modelValue', 'NONE');
    await wrapper.setProps({ modelValue: false });
    let finish!: (result: SocialSecurityConfigResponse) => void;
    vi.mocked(api.getSocialSecurityConfig).mockReturnValueOnce(
      new Promise(resolve => {
        finish = resolve;
      })
    );
    await wrapper.setProps({ modelValue: true });
    expect(save().attributes('disabled')).toBeDefined();
    await wrapper.setProps({ modelValue: false });
    vi.mocked(api.getSocialSecurityConfig).mockRejectedValueOnce(new Error('offline'));
    await wrapper.setProps({ modelValue: true });
    await flushPromises();
    finish(config);
    await flushPromises();
    expect(wrapper.text()).toContain('方案读取失败');
    expect(wrapper.find('.ss-table').exists()).toBe(false);
    expect(save().attributes('disabled')).toBeDefined();
    await save().trigger('click');
    expect(api.saveSocialSecurityConfig).not.toHaveBeenCalled();
  });
});
