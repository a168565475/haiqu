import { flushPromises, mount } from '@vue/test-utils';
import { ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { WorkbenchEmployeeRow } from '@/types/attendance';
import DayDialog from './modules/day-dialog.vue';
import SalaryDialog from './modules/salary-dialog.vue';
import ScheduleDialog from './modules/schedule/schedule-dialog.vue';

const api = vi.hoisted(() => ({
  saveAttendanceDayOverride: vi.fn(),
  saveAttendanceSalaryAdjustment: vi.fn(),
  uploadAttendanceDayAttachment: vi.fn(),
  getRuleSchedules: vi.fn(),
  createRuleSchedule: vi.fn(),
  updateRuleSchedule: vi.fn(),
  deleteRuleSchedule: vi.fn(),
  workbenchError: () => '保存失败，请重试'
}));
vi.mock('@/api/attendance', () => api);

const emp = {
  user_id: 'demo',
  name: '测试员工甲',
  pay_type: 'HOURLY',
  social_security_personal: 100,
  cells: {
    '2026-09-01': {
      has_override: true,
      raw_punches: [{ time: '08:00', type: '上班', exceptions: [], group_name: '' }],
      override: { punch_in: '08:00', fine_amount: 30, fine_reason: '返工', advance_amount: 200, remark: '' }
    }
  },
  salary: {
    base_salary: 3000,
    required_days: 20,
    full_attendance_bonus: 0,
    deduct_amount: 0,
    deduct_days: 0,
    bonus: 50
  }
} as unknown as WorkbenchEmployeeRow;

const stubs = {
  AppWindowDialog: {
    props: ['modelValue'],
    template: '<section v-if="modelValue"><slot /><slot name="footer" /></section>'
  }
};
let wrapper: ReturnType<typeof mount>;
const button = (label: string) => wrapper.findAll('button').find(item => item.text() === label)!;
const field = (label: string) => wrapper.get(`input[aria-label="${label}"]`);

/** 数字框的 aria-label 在外层 */
async function fillNumber(label: string, value: string) {
  const input = wrapper.find(`[aria-label="${label}"] input, input[aria-label="${label}"]`);
  await input.setValue(value);
  await input.trigger('change');
}

beforeEach(() => vi.resetAllMocks());
afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
});

describe('考勤月表的处理窗口', () => {
  const openDay = (canWrite = true) => {
    wrapper = mount(DayDialog, {
      props: { modelValue: true, target: { emp, ymd: '2026-09-01' }, canWrite },
      global: { stubs }
    });
  };

  it('带出当天已登记的内容，去掉首尾空格后整份提交', async () => {
    openDay();
    await field('补录下班').setValue(' 17:30 ');
    await fillNumber('当日扣款', '50');
    await button('保存修正').trigger('click');
    await flushPromises();
    expect(api.saveAttendanceDayOverride).toHaveBeenCalledExactlyOnceWith({
      user_id: 'demo',
      work_date: '2026-09-01',
      punch_in: '08:00',
      punch_out: '17:30',
      work_hours: null,
      status_override: '',
      fine_amount: 50,
      fine_reason: '返工',
      advance_amount: 200,
      advance_reason: '',
      remark: '',
      clear: false
    });
    expect(wrapper.emitted('changed')).toHaveLength(1);
    expect(wrapper.emitted('update:modelValue')).toEqual([[false]]);
  });

  it('保存失败留在窗口里显示原因，只读账号没有保存按钮', async () => {
    openDay();
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
    api.saveAttendanceDayOverride.mockRejectedValueOnce(new Error('offline'));
    await button('恢复默认').trigger('click');
    await flushPromises();
    expect(api.saveAttendanceDayOverride.mock.calls[0]?.[0]).toMatchObject({ clear: true });
    expect(wrapper.text()).toContain('保存失败，请重试');
    expect(wrapper.emitted('update:modelValue')).toBeUndefined();
    wrapper.unmount();
    openDay(false);
    expect(button('保存修正')).toBeUndefined();
    expect(wrapper.text()).toContain('¥30.00');
    expect(wrapper.text()).toContain('¥200.00');
  });

  it('恢复默认先说明会清空什么，取消就什么都不变', async () => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    openDay();
    await button('恢复默认').trigger('click');
    await flushPromises();
    expect(confirm.mock.calls[0]?.[0]).toContain('「测试员工甲」2026-09-01');
    expect(api.saveAttendanceDayOverride).not.toHaveBeenCalled();
    expect(wrapper.emitted('update:modelValue')).toBeUndefined();
    confirm.mockResolvedValueOnce('confirm' as never);
    await button('恢复默认').trigger('click');
    await flushPromises();
    expect(api.saveAttendanceDayOverride).toHaveBeenCalledOnce();
  });

  it('单日凭证图最多 5 张，多选的部分不上传', async () => {
    openDay();
    api.uploadAttendanceDayAttachment.mockImplementation(async ({ file }) => ({ id: file.name, preview_url: '' }));
    const input = wrapper.get('input[type="file"]');
    const files = Array.from({ length: 6 }, (_, index) => new File(['x'], `图${index}.png`));
    Object.defineProperty(input.element, 'files', { value: files });
    await input.trigger('change');
    await flushPromises();
    expect(api.uploadAttendanceDayAttachment).toHaveBeenCalledTimes(5);
    expect(wrapper.text()).toContain('上传图片（5/5）');
  });

  it('工资调整按月份和员工整份提交，失败不关窗', async () => {
    wrapper = mount(SalaryDialog, {
      props: { modelValue: false, emp, month: '2026-09', canWrite: true },
      global: { stubs }
    });
    await wrapper.setProps({ modelValue: true });
    await fillNumber('底薪', '3200');
    api.saveAttendanceSalaryAdjustment.mockRejectedValueOnce(new Error('offline'));
    await button('保存并同步员工档案').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('保存失败，请重试');
    expect(wrapper.emitted('saved')).toBeUndefined();
    await button('保存并同步员工档案').trigger('click');
    await flushPromises();
    expect(api.saveAttendanceSalaryAdjustment).toHaveBeenLastCalledWith({
      month: '2026-09',
      user_id: 'demo',
      base_salary: 3200,
      bonus: 50,
      pay_type: 'HOURLY',
      social_security_personal: 100
    });
    expect(wrapper.emitted('saved')).toHaveLength(1);
  });
});

describe('月度排班', () => {
  const rule = {
    id: 'rule-1',
    name: '车间班',
    is_default: false,
    departments: ['生产部'],
    source_rule_id: null,
    source_rule_name: '',
    days: [{ date: '2026-09-01', kind: 'WORK', periods: [{ start_sec: 28800, end_sec: 61200 }] }]
  };

  async function openSchedule(items: unknown[]) {
    api.getRuleSchedules.mockResolvedValue({ items, department_options: ['生产部'], wecom_rules: [], legacy: null });
    wrapper = mount(ScheduleDialog, { props: { modelValue: true, month: '2026-09' }, global: { stubs } });
    await flushPromises();
  }

  it('没有规则时带出全厂默认单休，双击可改成休息，保存整月', async () => {
    await openSchedule([]);
    expect(wrapper.text()).toContain('工作 26 天，休息 4 天');
    await wrapper.get('[aria-label="2026-09-01 工作"]').trigger('dblclick');
    expect(wrapper.text()).toContain('工作 25 天，休息 5 天');
    api.createRuleSchedule.mockResolvedValue({ ...rule, name: '全厂默认排班' });
    await button('保存「全厂默认排班」').trigger('click');
    await flushPromises();
    const saved = api.createRuleSchedule.mock.calls[0]?.[0];
    expect(saved).toMatchObject({ month: '2026-09', name: '全厂默认排班', is_default: true, departments: [] });
    expect(saved.days).toHaveLength(30);
    expect(saved.days[0]).toEqual({ date: '2026-09-01', kind: 'REST', periods: [] });
  });

  it('没选部门又不是默认规则时不提交，删除要先确认', async () => {
    await openSchedule([rule]);
    await button('新建排班规则').trigger('click');
    await button('保存「排班规则 2」').trigger('click');
    expect(wrapper.text()).toContain('请至少选择一个适用部门');
    expect(api.createRuleSchedule).not.toHaveBeenCalled();
    await button('车间班（1 部门）').trigger('click');
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    await button('删除此规则').trigger('click');
    await flushPromises();
    expect(confirm).toHaveBeenCalledOnce();
    expect(api.deleteRuleSchedule).not.toHaveBeenCalled();
  });
});
