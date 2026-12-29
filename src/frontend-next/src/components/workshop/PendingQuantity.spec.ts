import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus, { ElInputNumber, ElMessage } from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { adjustPendingWorkReport } from '@/api/workshopReporting';
import type { PendingWorkReport } from '@/types/workshopReporting';
import PendingQuantity from './PendingQuantity.vue';

vi.mock('@/api/workshopReporting');
const row = {
  id: 'r1',
  etag: '"v1"',
  employee_name: '工人乙',
  quantity: 45,
  reported_quantity: null,
  adjusted_by_name: null
} as PendingWorkReport;
const open = (props = {}) => {
  const wrapper = mount(PendingQuantity, {
    props: {
      row,
      editable: true,
      editing: '',
      'onUpdate:editing': (id: string) => wrapper.setProps({ editing: id }),
      ...props
    },
    global: { plugins: [ElementPlus] }
  });
  const button = (text: string) => wrapper.findAll('button').find(item => item.text() === text);
  return { wrapper, button };
};
beforeEach(() =>
  vi
    .mocked(adjustPendingWorkReport)
    .mockReset()
    .mockResolvedValue({ ...row, notice: '' })
);
afterEach(() => vi.restoreAllMocks());

it('点“改”填新的数，带着看到的那一版去存，存好了通知外面重新取', async () => {
  const { wrapper, button } = open();
  await button('改')!.trigger('click');
  wrapper.getComponent(ElInputNumber).vm.$emit('update:modelValue', 40);
  await button('保存')!.trigger('click');
  await flushPromises();
  expect(adjustPendingWorkReport).toHaveBeenCalledExactlyOnceWith(row, 40);
  expect(wrapper.emitted('changed')).toHaveLength(1);
  expect(button('改')).toBeDefined();
});

it('超出剩余可报的不让改，说清楚，留着他填的数；往少了改还超出的照存，说一声', async () => {
  const told = vi.spyOn(ElMessage, 'error').mockReturnValue(undefined as never);
  const warned = vi.spyOn(ElMessage, 'warning').mockReturnValue(undefined as never);
  const over = '“前脚管 / 切管”剩余可报 50，本次合计 60，超出 10 次。';
  vi.mocked(adjustPendingWorkReport)
    .mockRejectedValueOnce(
      Object.assign(new Error('x'), { isAxiosError: true, response: { status: 400, data: { error: { message: over } } } })
    )
    .mockResolvedValueOnce({ ...row, notice: over });
  const { wrapper, button } = open();
  await button('改')!.trigger('click');
  wrapper.getComponent(ElInputNumber).vm.$emit('update:modelValue', 60);
  await button('保存')!.trigger('click');
  await flushPromises();
  expect(told.mock.calls[0]![0]).toContain('剩余可报 50');
  expect(wrapper.emitted('changed')).toBeUndefined();
  wrapper.getComponent(ElInputNumber).vm.$emit('update:modelValue', 44);
  await button('保存')!.trigger('click');
  await flushPromises();
  expect(warned.mock.calls[0]![0]).toContain('还是超出');
  expect(wrapper.emitted('changed')).toHaveLength(1);
});

it('改过的写明原报多少、谁改的；没改过的不写', () => {
  expect(open().wrapper.text()).toBe('45 改');
  const { wrapper } = open({
    row: { ...row, quantity: 0, reported_quantity: 45, adjusted_by_name: '陈示例' },
    unit: '支'
  });
  expect(wrapper.text()).toContain('0 支');
  expect(wrapper.text()).toContain('原报 45，陈示例改');
});

it('没有改的权限、已经提交的，没有“改”；别的一条正在改时点不了', () => {
  expect(open({ editable: false }).button('改')).toBeUndefined();
  expect(open({ editing: 'r2' }).button('改')!.attributes('disabled')).toBeDefined();
});

it('没填、没变都不存；取消就回到原来的数', async () => {
  const warn = vi.spyOn(ElMessage, 'warning').mockReturnValue(undefined as never);
  const { wrapper, button } = open();
  await button('改')!.trigger('click');
  await button('保存')!.trigger('click');
  await button('改')!.trigger('click');
  wrapper.getComponent(ElInputNumber).vm.$emit('update:modelValue', undefined);
  await button('保存')!.trigger('click');
  expect(warn).toHaveBeenCalledOnce();
  await button('取消')!.trigger('click');
  expect(wrapper.text()).toBe('45 改');
  expect(adjustPendingWorkReport).not.toHaveBeenCalled();
});

it('别人刚改过：说清楚，重新取；断网的留着他填的数', async () => {
  const told = vi.spyOn(ElMessage, 'error').mockReturnValue(undefined as never);
  const { wrapper, button } = open();
  const change = async () => {
    await button('改')!.trigger('click');
    wrapper.getComponent(ElInputNumber).vm.$emit('update:modelValue', 40);
    await button('保存')!.trigger('click');
    await flushPromises();
  };
  vi.mocked(adjustPendingWorkReport).mockRejectedValueOnce(
    Object.assign(new Error('x'), {
      response: { status: 412, data: { error: { message: '数据已被其他人修改，请刷新后重试。' } } }
    })
  );
  await change();
  expect(wrapper.emitted('changed')).toHaveLength(1);
  vi.mocked(adjustPendingWorkReport).mockRejectedValueOnce(new Error('offline'));
  await change();
  expect(told).toHaveBeenCalledTimes(2);
  expect(wrapper.emitted('changed')).toHaveLength(1);
  expect(button('保存')).toBeDefined();
});
