import { reactive } from 'vue';
import type { VueWrapper } from '@vue/test-utils';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import * as groupsApi from '@/api/purchaseGroups';
import * as ordersApi from '@/api/purchaseOrders';
import { hasAnyUnsavedChanges, isHalfFilled } from '@/hooks/use-unsaved-changes';
import { createPageTab } from '@/utils/pageTabs';
import { groupFixture, mountForm, nextButton, options, purchase } from './spec-support';

const state = vi.hoisted(() => ({
  route: {} as Record<string, any>,
  push: vi.fn(),
  replace: vi.fn(),
  permissions: [] as string[],
  draftUserId: 0
}));
vi.mock('vue-router', () => ({
  useRoute: () => state.route,
  onBeforeRouteLeave: vi.fn(),
  onBeforeRouteUpdate: vi.fn(),
  useRouter: () => ({
    push: state.push,
    replace: state.replace
  })
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    initialized: true,
    identityReady: true,
    get user() {
      return { id: state.draftUserId || 'u', is_superuser: false };
    },
    hasPermission: (permission: string) => state.permissions.includes(permission),
    moduleCan: (permission: string) => state.permissions.includes(permission)
  })
}));
vi.mock('@/api/purchaseGroups', async original => ({
  ...(await original<typeof import('@/api/purchaseGroups')>()),
  fetchPurchaseGroups: vi.fn(),
  fetchVersionedPurchaseGroup: vi.fn(),
  createPurchaseGroup: vi.fn(),
  createPurchaseBatch: vi.fn(),
  submitPurchaseSupplierBatch: vi.fn(),
  confirmPurchaseBatchPage: vi.fn()
}));
vi.mock('@/api/purchaseOrders', async original => ({
  ...(await original<typeof import('@/api/purchaseOrders')>()),
  fetchPurchaseOrderOptions: vi.fn(),
  fetchPurchaseOrderSource: vi.fn(),
  fetchSamplePurchaseOrderSource: vi.fn(),
  createPurchaseOrder: vi.fn(),
  fetchVersionedPurchaseOrder: vi.fn()
}));

let wrapper: VueWrapper | undefined;
const openForm = async (mounting?: Parameters<typeof mountForm>[0]) => {
  const mounted = await mountForm(mounting);
  wrapper = mounted.wrapper;
  // 用例会填入不完整的明细来检查校验，这里不限制类型
  return mounted.page as any;
};
beforeAll(() =>
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe = vi.fn();
      unobserve = vi.fn();
      disconnect = vi.fn();
    }
  )
);
afterAll(() => vi.unstubAllGlobals());
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(groupsApi.submitPurchaseSupplierBatch).mockReset();
  vi.mocked(groupsApi.confirmPurchaseBatchPage).mockReset();
  state.permissions = [
    'procurement.view_purchaseorder',
    'procurement.add_purchaseorder',
    'procurement.change_purchaseorder',
    'procurement.delete_purchaseorder',
    'procurement.submit_purchaseorder'
  ];
  state.route = reactive({
    name: 'purchase-batch-create',
    fullPath: '/purchase-groups/group-1/batches/new',
    params: { groupId: 'group-1', id: 'group-1' },
    query: {}
  });
  vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: groupFixture(), etag: 'parent-v1' });
  vi.mocked(groupsApi.createPurchaseGroup).mockResolvedValue({ data: groupFixture(), etag: 'parent-v1' });
  vi.mocked(groupsApi.createPurchaseBatch).mockResolvedValue({ data: purchase(), etag: 'child-v1' } as never);
  vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockResolvedValue(options() as never);
});
afterEach(() => {
  wrapper?.unmount();
  wrapper = undefined;
  vi.restoreAllMocks();
});

describe('普通采购批次离页续填', () => {
  const sessionId = '7302e9cf-b54a-4dbf-a947-5078253ef045';
  const inputs = {
    supplier_id: 'supplier-1',
    delivery_date: '2099-09-10',
    actual_purchase_quantity: '15',
    unit_price: '2.30'
  };
  beforeEach(() => {
    state.draftUserId = 7;
    state.route.query = { batch_session_id: sessionId };
  });
  afterEach(() => {
    wrapper?.unmount();
    wrapper = undefined;
    state.draftUserId = 0;
    localStorage.clear();
  });
  function splitSections() {
    const group = groupFixture();
    group.progress.lines.forEach(line => {
      line.remaining_purchase_quantity = '10';
    });
    Object.assign(group.progress.lines[0]!.source_snapshot, {
      section_title_snapshot: '五金件',
      category_snapshot: '五金件'
    });
    Object.assign(group.progress.lines[1]!.source_snapshot, {
      section_title_snapshot: '管材类',
      category_snapshot: '管材类'
    });
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' });
    return group;
  }
  it('新批次自动弹出但不预选分区，取消仍为空，确认才载入所选明细', async () => {
    splitSections();
    const vm = await openForm();
    const picker = () => wrapper!.get('[role="dialog"][aria-label="选择采购分区"]');
    const click = (label: string) =>
      picker()
        .findAll('button')
        .find(button => button.text().startsWith(label))!
        .trigger('click');
    const reopen = () => wrapper!.get('[data-testid="purchase-pick-sections"]').trigger('click');
    expect(picker().text()).toContain('已选 0 项材料');
    expect(picker().findAll('[aria-pressed="false"]')).toHaveLength(3);
    expect(picker().get('footer .el-button--primary').attributes('disabled')).toBeDefined();
    expect(vm.lines).toHaveLength(0);
    await click('全部分区');
    expect(picker().findAll('[aria-pressed="true"]')).toHaveLength(3);
    await click('取消');
    expect(vm.lines).toHaveLength(0);
    expect(nextButton(wrapper!).attributes('disabled')).toBeDefined();
    await reopen();
    expect(picker().text()).toContain('管材类 · 1 项');
    await click('管材类');
    expect(picker().findAll('[aria-pressed="true"]')).toHaveLength(1);
    expect(vm.lines).toHaveLength(0);
    await click('确定');
    expect(vm.lines.map((line: any) => line.purchase_group_line_id)).toEqual(['group-line-2']);
    expect(wrapper!.get('[data-testid="purchase-summary"]').text()).toContain('采购明细 1 项');
    Object.assign(vm.lines[0], inputs);
    await reopen();
    await click('五金件');
    expect(picker().text()).toContain('已选 2 项材料');
    await click('取消');
    expect(vm.lines).toHaveLength(1);
    await reopen();
    await click('全部分区');
    await click('确定');
    expect(vm.lines).toHaveLength(2);
    expect(vm.lines[1]).toMatchObject(inputs);
    expect(groupsApi.createPurchaseBatch).not.toHaveBeenCalled();
  });
  it('只对所选分区填供应商、交期、回车及计价，续填和保存均不带入隐藏行', async () => {
    const group = splitSections();
    const pipe = group.progress.lines[1]!;
    group.progress.lines.push({ ...pipe, id: 'group-line-3', line_number: 3 });
    const vm = await openForm();
    vm.applySections(null);
    Object.assign(vm.lines[0], { unit_price: '7', actual_purchase_quantity: '格式错误' });
    vm.applySections(['管材类']);
    vm.bulkSupplierCategory = '__all__';
    vm.applyBulkSupplier('supplier-1');
    vm.applyBulkDeliveryDate(inputs.delivery_date);
    vm.lines[0].delivery_date = '2099-10-10';
    vm.fillNextGridRow(0, 1);
    vm.lines[0].unit_price = '2';
    vm.lines[1].unit_price = '3';
    expect(vm.totalAmount).toBe('50.00');
    expect(vm.supplierBatchOptions[0].count).toBe(2);
    expect(vm.lines[1].delivery_date).toBe('2099-10-10');
    expect(vm.allLines[0]).toMatchObject({ supplier_id: null, delivery_date: '', unit_price: '7' });
    wrapper!.unmount();
    const restored = await openForm();
    expect(restored.sectionPickerOpen).toBe(false);
    expect(restored.lines).toHaveLength(2);
    expect(restored.validateConfirmation()).toBe('');
    expect(restored.allLines[0].actual_purchase_quantity).toBe('格式错误');
    await restored.createOrder('list');
    expect(
      vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].lines.map(row => row.purchase_group_line_id)
    ).toEqual(['group-line-2', 'group-line-3']);
  });
  it('同供应商其他区已填价格也不混入本批，按供应商保存后不自动展开未选分区', async () => {
    const group = splitSections();
    state.permissions.push('access_control.generate_purchasesheets');
    const vm = await openForm();
    vm.applySections(null);
    vm.lines.forEach((line: object) => Object.assign(line, inputs));
    vm.applySections(['管材类']);
    vm.openSupplierBatchReview('supplier-1');
    expect(vm.supplierBatchReview.lines).toHaveLength(1);
    const updated = structuredClone(group);
    updated.progress.lines[1]!.remaining_purchase_quantity = '0';
    updated.batch_page = {
      current_batch_number: 1,
      next_batch_number: 2,
      submitted_line_ids: ['group-line-2'],
      draft_orders: [{ id: 'saved', order_number: 'CG-1', suppliers: ['甲'], line_count: 1, total_amount: '34.50' }]
    };
    vi.mocked(groupsApi.submitPurchaseSupplierBatch).mockResolvedValue({
      data: { order_id: 'saved', batch_number: 1, group: updated },
      etag: 'parent-v2'
    });
    await vm.confirmSupplierBatch();
    expect(
      vi.mocked(groupsApi.submitPurchaseSupplierBatch).mock.calls[0]![1].lines.map(row => row.purchase_group_line_id)
    ).toEqual(['group-line-2']);
    expect(vm.lines).toHaveLength(0);
    expect(wrapper!.get('[data-testid="purchase-line-status"]').text()).toContain('已载入 0 项');
    expect(vm.allLines[0]).toMatchObject(inputs);
    expect(vm.savedSupplierOrders.map((order: { id: string }) => order.id)).toEqual(['saved']);
    vm.confirmPurchase();
    expect(vm.finalBatchReview.payload.additional).toBeUndefined();
    expect(wrapper!.find('[data-testid="purchase-pick-sections"]').exists()).toBe(true);
  });
  it('已有套餐不能只选一部分，未选中的有效行不进入下一步确认', async () => {
    splitSections();
    const vm = await openForm();
    vm.applySections(null);
    vm.lines.forEach((line: object) =>
      Object.assign(line, inputs, {
        set_pricing: { anchor_id: 'group-line-1', quantity: 1, unit_price: '10' }
      })
    );
    vm.sectionPickerOpen = true;
    vm.applySections(['管材类']);
    expect(vm.sectionPickerOpen).toBe(true);
    expect(vm.lines).toHaveLength(2);
    vm.lines.forEach((line: any) => {
      line.set_pricing = null;
    });
    vm.applySections(['管材类']);
    await vm.createOrder('confirm');
    expect(
      vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].lines.map(row => row.purchase_group_line_id)
    ).toEqual(['group-line-2']);
  });
  describe('本机填写记录保留五小时', () => {
    const hour = 60 * 60 * 1000;
    const draftKey = 'purchase-batch-drafts:v1:7:group-1';
    function closePage() {
      wrapper?.unmount();
      wrapper = undefined;
    }
    async function fillFirstPrice(value: string) {
      await openForm();
      await wrapper!.get('[data-testid="purchase-line-unit-price"] input').setValue(value);
    }
    beforeEach(() => {
      vi.useFakeTimers({ toFake: ['Date', 'setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'] });
      vi.setSystemTime(new Date('2026-12-02T08:00:00+08:00'));
    });
    afterEach(() => {
      closePage();
      vi.useRealTimers();
    });

    it('从实际填写起算，查看和离开不续期，到期后再退出也不会恢复旧输入', async () => {
      await fillFirstPrice(inputs.unit_price);
      await vi.advanceTimersByTimeAsync(4 * hour);
      closePage();
      await vi.advanceTimersByTimeAsync(hour - 1);
      const reopened = await openForm();
      expect(reopened.lines[0].unit_price).toBe(inputs.unit_price);
      await vi.advanceTimersByTimeAsync(1);
      closePage();
      expect((await openForm()).lines[0].unit_price).toBe('');
      expect(localStorage.getItem(draftKey)).toBeNull();
    });

    it('再次修改会续满五小时，新期限到达后不再恢复', async () => {
      await fillFirstPrice(inputs.unit_price);
      closePage();
      await vi.advanceTimersByTimeAsync(4 * hour);
      await fillFirstPrice('3.80');
      closePage();
      await vi.advanceTimersByTimeAsync(5 * hour - 1);
      expect((await openForm()).lines[0].unit_price).toBe('3.80');
      closePage();
      await vi.advanceTimersByTimeAsync(1);
      expect((await openForm()).lines[0].unit_price).toBe('');
    });

    it('无时间戳的旧草稿从首次读取起保留五小时，重复打开不延后', async () => {
      localStorage.setItem(
        draftKey,
        JSON.stringify([{ sessionId, batchType: 'SUPPLEMENT', supplierCategory: null, rows: [] }])
      );
      await vi.advanceTimersByTimeAsync(8 * hour);
      expect((await openForm()).batchType).toBe('SUPPLEMENT');
      closePage();
      await vi.advanceTimersByTimeAsync(5 * hour - 1);
      expect((await openForm()).batchType).toBe('SUPPLEMENT');
      closePage();
      await vi.advanceTimersByTimeAsync(1);
      expect((await openForm()).batchType).toBe('NORMAL');
      expect(localStorage.getItem(draftKey)).toBeNull();
    });
  });
  it('填了一半时页签不能被挤掉，但已自动存在本机，关闭不用提醒；保存后恢复正常', async () => {
    Object.assign(state.route, { path: state.route.fullPath, meta: { layout: 'erp' } });
    const { id } = createPageTab(state.route as never)!;
    const vm = await openForm();
    expect(isHalfFilled(id)).toBe(false);
    Object.assign(vm.lines[0], inputs);
    expect(isHalfFilled(id)).toBe(true);
    expect(hasAnyUnsavedChanges()).toBe(false);
    await vm.createOrder('list');
    expect(isHalfFilled(id)).toBe(false);
  });

  it('离开后继续同批，恢复逐行填写和补料类型，成功保存后不再恢复旧输入', async () => {
    const vm = await openForm();
    Object.assign(vm.lines[0], inputs);
    vm.batchType = 'SUPPLEMENT';
    wrapper!.unmount();
    const reopened = await openForm();
    expect(reopened.lines[0]).toMatchObject(inputs);
    expect(reopened.batchType).toBe('SUPPLEMENT');
    await reopened.createOrder('list');
    expect(groupsApi.createPurchaseBatch).toHaveBeenCalledOnce();
    wrapper!.unmount();
    const blank = await openForm();
    expect(blank.lines[0].unit_price).toBe('');
    expect(blank.batchType).toBe('NORMAL');
  });
  it('浏览器刷新后恢复同账号同需求；其他账号和需求不读取草稿', async () => {
    const vm = await openForm();
    Object.assign(vm.lines[1], inputs);
    window.dispatchEvent(new Event('pagehide'));
    expect(localStorage.length).toBe(1);
    wrapper!.unmount();
    state.draftUserId = 8;
    expect((await openForm()).lines[1].unit_price).toBe('');
    wrapper!.unmount();
    state.draftUserId = 7;
    const other = { ...groupFixture(), id: 'group-2' };
    state.route.params.groupId = other.id;
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: other, etag: 'other' });
    expect((await openForm()).lines[1].unit_price).toBe('');
  });
  it('恢复分供应商草稿会话，已买足或余量变动的行按服务器重新读取', async () => {
    const group = groupFixture();
    group.batch_page = {
      current_batch_number: 1,
      next_batch_number: 2,
      submitted_line_ids: ['group-line-1'],
      draft_orders: [{ id: 'saved', order_number: 'CG-1', suppliers: ['甲'], line_count: 1, total_amount: '20' }]
    };
    group.progress.lines.forEach(line => {
      line.remaining_purchase_quantity = '70';
    });
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'before' });
    const vm = await openForm();
    vm.lines.forEach((line: object) => Object.assign(line, inputs));
    wrapper!.unmount();
    group.progress.lines[0]!.remaining_purchase_quantity = '0';
    group.progress.lines[1]!.remaining_purchase_quantity = '50';
    const reopened = await openForm();
    expect(groupsApi.fetchVersionedPurchaseGroup).toHaveBeenLastCalledWith('group-1', sessionId);
    expect(reopened.savedSupplierOrders[0].id).toBe('saved');
    expect(reopened.lines).toHaveLength(1);
    expect(reopened.lines[0]).toMatchObject({
      purchase_group_line_id: 'group-line-2',
      actual_purchase_quantity: '50',
      unit_price: ''
    });
  });
  it('恢复时套餐成员余量变化，保留交期和供应商，清空整套的旧单价', async () => {
    const group = groupFixture();
    group.progress.lines.forEach(line => {
      line.remaining_purchase_quantity = '70';
    });
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'before' });
    const vm = await openForm();
    const set_pricing = { anchor_id: 'group-line-1', quantity: 5, unit_price: '199' };
    vm.lines.forEach((line: object) => Object.assign(line, inputs, { unit_price: '199', set_pricing }));
    wrapper!.unmount();
    group.progress.lines[1]!.remaining_purchase_quantity = '50';
    const reopened = await openForm();
    for (const line of reopened.lines) {
      expect(line.set_pricing).toBeFalsy();
      expect(line).toMatchObject({
        unit_price: '',
        delivery_date: inputs.delivery_date,
        supplier_id: inputs.supplier_id
      });
    }
  });
  it('损坏的本地填写记录不影响采购需求的服务端读取和后续填写', async () => {
    localStorage.setItem(
      'purchase-batch-drafts:v1:7:group-1',
      JSON.stringify([
        {
          sessionId,
          batchType: 'NORMAL',
          supplierCategory: null,
          rows: [{ id: 'group-line-1', remaining: null, inputs: null }]
        }
      ])
    );
    const reopened = await openForm();
    expect(reopened.batchConflict).toBe('');
    expect(reopened.lines).toHaveLength(2);
    expect(reopened.canWriteLines).toBe(true);
  });
});
