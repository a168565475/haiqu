import { mount } from '@vue/test-utils';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import InternalSemiReceiptEntryView from './index.vue';

const route = vi.hoisted(() => ({ query: {} as Record<string, string | string[] | null | undefined> }));
const mounted = vi.hoisted(() => ({ metal: vi.fn(), sewing: vi.fn() }));
vi.mock('vue-router', () => ({ useRoute: () => route }));
vi.mock('./modules/scheduled-receipt.vue', () => ({
  default: { name: 'ScheduledReceipt', props: ['scheduleId', 'category'], template: '<div>选择入库颜色</div>' }
}));
vi.mock('./modules/color-receipt.vue', () => ({
  default: {
    name: 'LegacyReceipt',
    setup: () => {
      mounted.sewing();
    },
    template: '<div>原车缝页</div>'
  }
}));
vi.mock('./modules/metal-receipt.vue', () => ({
  default: {
    name: 'MetalReceipt',
    setup: () => {
      mounted.metal();
    },
    template: '<div>新版金工页</div>'
  }
}));

const planId = '86e0c84b-a809-4689-845b-806012ad342c';
beforeEach(() => {
  vi.clearAllMocks();
  route.query = { schedule_product_id: planId, plan_category: 'METAL' };
});

describe('既有半成品入库入口分派', () => {
  it.each(['CUTTING', 'SEWING'])('%s 允许用排产单选色，不混用旧产品来源或金工整单来源', category => {
    route.query = { schedule_id: planId, plan_category: category };
    const page = mount(InternalSemiReceiptEntryView);
    expect(page.getComponent({ name: 'ScheduledReceipt' }).props()).toEqual({ category, scheduleId: planId });
    page.unmount();
    for (const invalid of [
      { schedule_id: [planId] },
      { schedule_id: 'bad-id' },
      { schedule_product_id: planId },
      { production_task_id: planId },
      { plan_category: 'METAL' }
    ]) {
      route.query = { schedule_id: planId, plan_category: category, ...invalid };
      const blocked = mount(InternalSemiReceiptEntryView);
      expect(blocked.text()).toContain('入库来源参数无效');
      expect(blocked.findComponent({ name: 'ScheduledReceipt' }).exists()).toBe(false);
      blocked.unmount();
    }
  });
  it('仅金工允许整单来源，整单与按款不可混用', () => {
    route.query = { production_task_id: planId, plan_category: 'METAL' };
    const metal = mount(InternalSemiReceiptEntryView);
    expect(metal.findComponent({ name: 'MetalReceipt' }).exists()).toBe(true);
    metal.unmount();
    for (const query of [
      { plan_category: 'METAL', production_task_id: planId, schedule_product_id: planId },
      { plan_category: 'METAL', production_task_id: [planId, planId] },
      { plan_category: 'METAL', production_task_id: 'bad-task' },
      { plan_category: 'CUTTING', production_task_id: planId },
      { plan_category: 'SEWING', production_task_id: planId }
    ]) {
      route.query = query;
      const wrapper = mount(InternalSemiReceiptEntryView);
      expect(wrapper.text()).toContain('入库来源参数无效');
      wrapper.unmount();
    }
    expect(mounted.metal).toHaveBeenCalledTimes(1);
    expect(mounted.sewing).not.toHaveBeenCalled();
  });
  it('METAL只加载独立金工页', () => {
    route.query.plan_category = 'METAL';
    const wrapper = mount(InternalSemiReceiptEntryView);
    expect(wrapper.findComponent({ name: 'MetalReceipt' }).exists()).toBe(true);
    expect(wrapper.findComponent({ name: 'LegacyReceipt' }).exists()).toBe(false);
    expect(mounted.metal).toHaveBeenCalledTimes(1);
    expect(mounted.sewing).not.toHaveBeenCalled();
    wrapper.unmount();
  });
  it.each(['SEWING', 'CUTTING'])('%s加载裁剪车缝入库页，不实例化金工页', category => {
    route.query.plan_category = category;
    const wrapper = mount(InternalSemiReceiptEntryView);
    expect(wrapper.findComponent({ name: 'LegacyReceipt' }).exists()).toBe(true);
    expect(wrapper.findComponent({ name: 'MetalReceipt' }).exists()).toBe(false);
    expect(mounted.sewing).toHaveBeenCalledTimes(1);
    expect(mounted.metal).not.toHaveBeenCalled();
    wrapper.unmount();
  });
  it.each(['METAL', 'SEWING'])('%s来源缺省、非法或重复时不加载任何入库子页', category => {
    for (const source of [undefined, null, '', 'plan-1', ` ${planId}`, [planId], [planId, planId]]) {
      route.query = { schedule_product_id: source, plan_category: category };
      const wrapper = mount(InternalSemiReceiptEntryView);
      expect(wrapper.text()).toContain(
        category === 'METAL' ? '请从金工作业计划的产品行进入半成品入库' : '请从车缝作业计划的产品行进入车缝入库'
      );
      expect(wrapper.findComponent({ name: 'MetalReceipt' }).exists()).toBe(false);
      expect(wrapper.findComponent({ name: 'LegacyReceipt' }).exists()).toBe(false);
      expect(wrapper.find('button').exists()).toBe(false);
      wrapper.unmount();
    }
    expect(mounted.metal).not.toHaveBeenCalled();
    expect(mounted.sewing).not.toHaveBeenCalled();
  });
  it.each([undefined, null, '', 'ASSEMBLY', 'sewing', ['METAL'], ['SEWING', 'SEWING']].map(category => [category]))(
    '非法或重复类别 %j 不加载任何入库子页',
    category => {
      route.query = { schedule_product_id: planId, plan_category: category };
      const wrapper = mount(InternalSemiReceiptEntryView);
      expect(wrapper.text()).toContain('请从金工、裁剪或车缝作业计划的产品行进入半成品入库');
      expect(mounted.metal).not.toHaveBeenCalled();
      expect(mounted.sewing).not.toHaveBeenCalled();
      expect(wrapper.find('button').exists()).toBe(false);
      wrapper.unmount();
    }
  );
});
