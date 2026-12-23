import { reactive } from 'vue';
import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessage } from 'element-plus';
import { AxiosError } from 'axios';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import * as groupsApi from '@/api/purchaseGroups';
import * as ordersApi from '@/api/purchaseOrders';
import type { PurchaseGroup } from '@/types/purchaseGroup';
import type { PurchaseOrderSource } from '@/types/purchaseOrder';
import { groupFixture, mountForm, nextButton, options, purchase } from './spec-support';
import { sourceQuantityText } from './use-product-selection';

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

const usedBatches = (): PurchaseGroup['batches'] => [
  {
    id: 'batch-1',
    order_number: 'CGDD-1',
    batch_number: 1,
    batch_type: 'NORMAL',
    status: 'PURCHASING',
    display_status: 'COMPLETED',
    currency_code_snapshot: 'CNY',
    total_amount: '100'
  }
];

describe('同一生产任务合并采购', () => {
  it('来源里可选择零批次的原需求并直达填写', async () => {
    state.route.name = 'purchase-order-create';
    vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockResolvedValue({
      ...options(),
      production_tasks: [
        {
          id: 'task-1',
          task_number: 'SC-1',
          can_create: false,
          remaining_product_count: 0,
          unstarted_purchase_groups: [{ id: 'group-1', group_number: 'CGZD-1' }]
        }
      ]
    } as never);
    vi.mocked(ordersApi.fetchPurchaseOrderSource).mockResolvedValue({
      can_create: false,
      production_task: { id: 'task-1', products: [] },
      bom_options: [],
      blockers: [],
      preview_lines: []
    } as never);
    const vm = await openForm();
    expect(vm.visibleSourceOptions.map((task: { id: string }) => task.id)).toEqual(['task-1']);
    await vm.handleTaskSelection('task-1');
    await flushPromises();
    const action = wrapper!.get('[data-testid="purchase-source-fill-existing"]');
    expect(action.text()).toContain('CGZD-1');
    await action.trigger('click');
    expect(state.push).toHaveBeenCalledExactlyOnceWith({
      name: 'purchase-batch-create',
      params: { groupId: 'group-1' }
    });
    expect(groupsApi.createPurchaseGroup).not.toHaveBeenCalled();
    expect(groupsApi.createPurchaseBatch).not.toHaveBeenCalled();
  });

  async function openProducts() {
    state.route.name = 'purchase-order-create';
    vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockResolvedValue({
      ...options(),
      production_tasks: [{ id: 'task-1', task_number: 'SC-1', can_create: true }]
    } as never);
    const products = ['红色', '蓝色', '白色', '灰色', '紫色', '黑色'].map((color, index) => ({
      id: `p${index}`,
      line_number: index + 1,
      product_name: '样椅',
      color_name: color,
      color_card: '',
      color_code: '',
      product_number: 'CHAIR',
      product_code: 'CHAIR',
      item_number: '',
      specification: '',
      order_quantity: '100',
      unit_name: '把',
      unit_code: 'EA'
    }));
    const bom_options = products.map((p, i) => ({
      product_line_id: p.id,
      product_color: p.color_name,
      bom_id: `b${i}`,
      can_create: i <= 2,
      can_combine: i === 2,
      existing_purchase_group_id: [null, null, 'old-group', null, 'combined-group'][i] ?? null,
      source_revision: ['fresh', 'fresh-2', 'old'][i] || '',
      combine_source_revision: i === 2 ? 'frozen' : '',
      blockers: i === 5 ? [{ code: 'PURCHASE_ORDER_EXISTS', existing_purchase_order_id: 'old-order' }] : []
    }));
    vi.mocked(ordersApi.fetchPurchaseOrderSource).mockResolvedValue({
      can_create: false,
      requires_bom_selection: true,
      production_task: { id: 'task-1', products },
      selected_bom_id: null,
      bom_options,
      source_revision: 'task-version',
      blockers: [],
      lines: [],
      preview_lines: []
    } as never);
    const vm = await openForm();
    await vm.handleTaskSelection('task-1');
    await flushPromises();
    return vm;
  }
  it('新建只展示尚未建立需求的产品，不提交已有独立需求、合并需求或采购单的产品', async () => {
    await openProducts();
    expect(sourceQuantityText({ remaining_product_count: 2, combinable_product_count: 1 } as never)).toBe(
      '2 项待采购产品'
    );
    const choices = wrapper!.findAll('[role="checkbox"]');
    expect(choices.map(row => row.attributes('data-product-line-id'))).toEqual(['p0', 'p1', 'p3']);
    expect(choices.map(row => row.attributes('aria-checked'))).toEqual(['true', 'true', 'false']);
    expect(choices[2]!.attributes('aria-disabled')).toBe('true');
    expect(wrapper!.text()).not.toContain('进入已有采购需求');
    await choices[2]!.trigger('click');
    await nextButton(wrapper!).trigger('click');
    await flushPromises();
    expect(groupsApi.createPurchaseGroup).toHaveBeenCalledWith({
      production_task_id: 'task-1',
      sources: [
        { bom_id: 'b0', source_revision: 'fresh' },
        { bom_id: 'b1', source_revision: 'fresh-2' }
      ]
    });
    expect(ordersApi.fetchPurchaseOrderSource).toHaveBeenCalledTimes(1);
  });
  it('取消所有新产品后禁用下一步，重选一个只建该产品的需求', async () => {
    const vm = await openProducts();
    const rows = wrapper!.findAll('[role="checkbox"]');
    await rows[0]!.trigger('keydown.space');
    await rows[1]!.trigger('click');
    expect(nextButton(wrapper!).attributes('disabled')).toBeDefined();
    await rows[0]!.trigger('click');
    await vm.goToDetails();
    expect(groupsApi.createPurchaseGroup).toHaveBeenCalledWith({
      production_task_id: 'task-1',
      bom_id: 'b0',
      source_revision: 'fresh'
    });
  });
  it('建单等待期间不重复提交，收到较慢的成功回执仍跳到采购明细', async () => {
    const vm = await openProducts();
    let complete!: (result: Awaited<ReturnType<typeof groupsApi.createPurchaseGroup>>) => void;
    vi.mocked(groupsApi.createPurchaseGroup).mockImplementationOnce(
      () =>
        new Promise(resolve => {
          complete = resolve;
        })
    );
    const pending = vm.goToDetails();
    expect(vm.saving).toBe(true);
    await vm.goToDetails();
    complete({ data: groupFixture(), etag: 'v1' });
    await pending;
    expect(groupsApi.createPurchaseGroup).toHaveBeenCalledTimes(1);
    expect(groupsApi.fetchPurchaseGroups).not.toHaveBeenCalled();
    expect(state.push).toHaveBeenCalledWith({ name: 'purchase-batch-create', params: { groupId: 'group-1' } });
  });
  it.each([
    ['ECONNABORTED', false],
    ['ERR_NETWORK', false],
    ['ERR_NETWORK', true]
  ] as const)('%s 后按选中 BOM 找回原需求，已有批次 %s 决定去填写还是查看', async (code, hasBatch) => {
    const vm = await openProducts();
    const group = groupFixture();
    group.source_bom_id_snapshot = null;
    if (hasBatch) group.batches = usedBatches();
    group.progress.lines[0]!.source_snapshot.source_contributions = ['b0', 'b1'].map(bom_id => ({
      bom_id,
      bom_line_id: bom_id,
      product_line_id: bom_id,
      product_name: '',
      product_color: '',
      required_quantity: '1',
      source_unit_text: '个'
    }));
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValueOnce({
      data: [group],
      meta: { total_pages: 1 }
    } as never);
    vi.mocked(groupsApi.createPurchaseGroup).mockRejectedValueOnce(new AxiosError('连接中断', code));
    const info = vi.spyOn(ElMessage, 'success');
    await vm.goToDetails();
    expect(groupsApi.fetchPurchaseGroups).toHaveBeenCalledWith(
      expect.objectContaining({ production_task_id: 'task-1' })
    );
    expect(state.push).toHaveBeenCalledWith(
      hasBatch
        ? { name: 'purchase-group-detail', params: { id: group.id } }
        : { name: 'purchase-batch-create', params: { groupId: group.id } }
    );
    expect(info).toHaveBeenCalledWith(expect.stringContaining(group.group_number));
    expect(groupsApi.createPurchaseGroup).toHaveBeenCalledTimes(1);
  });
  function appendedGroup(id: string): PurchaseGroup {
    const group = groupFixture();
    group.id = id;
    group.product_line_id_snapshot = null;
    group.source_bom_id_snapshot = null;
    group.progress.lines.forEach((line, index) => {
      line.source_snapshot.source_contributions = ['b2', `b${index}`].map(bom_id => ({
        bom_id,
        bom_line_id: line.id,
        product_line_id: bom_id.replace('b', 'p'),
        product_name: '样椅',
        product_color: '',
        required_quantity: '1',
        source_unit_text: '个'
      }));
    });
    return group;
  }
  it('追加到已有批次的采购需求成功后直接打开该需求填写页', async () => {
    const vm = await openProducts();
    const group = appendedGroup('existing-group');
    group.products = ['p0', 'p1', 'p2'].map(product_line_id => ({ ...group.product!, product_line_id }));
    group.batches = usedBatches();
    vi.mocked(groupsApi.createPurchaseGroup).mockResolvedValueOnce({ data: group, etag: 'v2' });
    const info = vi.spyOn(ElMessage, 'success');
    await vm.goToDetails();
    expect(info).toHaveBeenCalledWith(`已并入采购需求 ${group.group_number}，共 3 个产品。`);
    expect(groupsApi.fetchPurchaseGroups).not.toHaveBeenCalled();
    expect(state.push).toHaveBeenCalledExactlyOnceWith({
      name: 'purchase-batch-create',
      params: { groupId: group.id }
    });
  });
  it.each([false, true])('追加产品后响应中断，按本次 BOM 找回唯一需求，已有批次 %s', async hasBatch => {
    const vm = await openProducts();
    const group = appendedGroup('existing-group');
    if (hasBatch) group.batches = usedBatches();
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValueOnce({
      data: [
        { ...appendedGroup('other-task'), production_task_id: 'other' },
        { ...appendedGroup('merged'), combined_into_group_id: group.id },
        group
      ],
      meta: { total_pages: 1 }
    } as never);
    vi.mocked(groupsApi.createPurchaseGroup).mockRejectedValueOnce(new AxiosError('超时', 'ECONNABORTED'));
    await vm.goToDetails();
    expect(state.push).toHaveBeenCalledExactlyOnceWith(
      hasBatch
        ? { name: 'purchase-group-detail', params: { id: group.id } }
        : { name: 'purchase-batch-create', params: { groupId: group.id } }
    );
    expect(groupsApi.createPurchaseGroup).toHaveBeenCalledTimes(1);
  });
  it('跨页存在两张覆盖所选 BOM 的需求时不猜测归属', async () => {
    const vm = await openProducts();
    vi.mocked(groupsApi.fetchPurchaseGroups)
      .mockResolvedValueOnce({ data: [appendedGroup('first')], meta: { total_pages: 2 } } as never)
      .mockResolvedValueOnce({ data: [appendedGroup('second')], meta: { total_pages: 2 } } as never);
    vi.mocked(groupsApi.createPurchaseGroup).mockRejectedValueOnce(new AxiosError('连接中断', 'ERR_NETWORK'));
    await vm.goToDetails();
    expect(groupsApi.fetchPurchaseGroups).toHaveBeenLastCalledWith({ production_task_id: 'task-1', page: 2 });
    expect(state.push).not.toHaveBeenCalled();
    expect(vm.sourceError).toContain('SC-1');
    expect(vm.selectedBomIds).toEqual(['b0', 'b1']);
  });
  it('单产品建单响应中断时不能匹配同 BOM 的旧来源版本', async () => {
    const vm = await openProducts();
    await wrapper!.findAll('[role="checkbox"]')[1]!.trigger('click');
    const group = { ...groupFixture(), source_bom_id_snapshot: 'b0', source_revision: 'old' };
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValueOnce({
      data: [group],
      meta: { total_pages: 1 }
    } as never);
    vi.mocked(groupsApi.createPurchaseGroup).mockRejectedValueOnce(new AxiosError('连接中断', 'ERR_NETWORK'));
    await vm.goToDetails();
    expect(state.push).not.toHaveBeenCalled();
    expect(vm.sourceError).toContain('SC-1');
    expect(vm.selectedBomIds).toEqual(['b0']);
  });
  it.each(['查不到', '另一任务', '不同需求', '读回失败'])(
    '建单响应中断且%s，保留选择并提示按任务号核对',
    async reason => {
      const vm = await openProducts();
      const group = groupFixture();
      const groups =
        reason === '查不到'
          ? []
          : ['b0', 'b1'].map(bom_id => ({
              ...group,
              id: bom_id,
              production_task_id: reason === '另一任务' ? 'other-task' : 'task-1',
              source_bom_id_snapshot: bom_id
            }));
      if (reason === '读回失败')
        vi.mocked(groupsApi.fetchPurchaseGroups).mockRejectedValueOnce(new AxiosError('断开', 'ERR_NETWORK'));
      else
        vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValueOnce({
          data: groups,
          meta: { total_pages: 1 }
        } as never);
      vi.mocked(groupsApi.createPurchaseGroup).mockRejectedValueOnce(new AxiosError('超时', 'ECONNABORTED'));
      await vm.goToDetails();
      expect(state.push).not.toHaveBeenCalled();
      expect(vm.sourceError).toContain('SC-1');
      expect(vm.selectedBomIds).toEqual(['b0', 'b1']);
      expect(groupsApi.createPurchaseGroup).toHaveBeenCalledTimes(1);
    }
  );
  it('仅空白 500 回读采购需求，后端明确返回的 500 和 409 提示照常显示', async () => {
    const vm = await openProducts();
    const error = vi.spyOn(ElMessage, 'error');
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValueOnce({ data: [], meta: { total_pages: 0 } } as never);
    vi.mocked(groupsApi.createPurchaseGroup).mockRejectedValueOnce({
      isAxiosError: true,
      response: { status: 500, data: '' }
    });
    await vm.goToDetails();
    expect(groupsApi.fetchPurchaseGroups).toHaveBeenCalledTimes(1);
    for (const status of [500, 409]) {
      vi.mocked(groupsApi.createPurchaseGroup).mockRejectedValueOnce({
        isAxiosError: true,
        response: {
          status,
          data: { error: { message: '采购来源无法使用' } }
        }
      });
      await vm.goToDetails();
      expect(error).toHaveBeenCalledWith('采购来源无法使用');
    }
    expect(groupsApi.fetchPurchaseGroups).toHaveBeenCalledTimes(1);
  });
  it('保留服务端校验提示；建好后的页面跳转失败单独提示', async () => {
    const vm = await openProducts();
    const error = vi.spyOn(ElMessage, 'error');
    vi.mocked(groupsApi.createPurchaseGroup).mockRejectedValueOnce({
      response: { status: 400, data: { error: { field_errors: { bom_id: ['所选 BOM 不可采购'] } } } }
    });
    await vm.goToDetails();
    expect(error).toHaveBeenCalledWith('所选 BOM 不可采购');
    expect(groupsApi.fetchPurchaseGroups).not.toHaveBeenCalled();
    vi.mocked(groupsApi.createPurchaseGroup).mockRejectedValueOnce({ isAxiosError: true, response: { status: 403 } });
    await vm.goToDetails();
    expect(error).toHaveBeenCalledWith('当前账号没有新建采购订单的权限。');
    expect(groupsApi.fetchPurchaseGroups).not.toHaveBeenCalled();
    const navigationError = new Error('页面加载失败');
    const log = vi.spyOn(console, 'error').mockImplementation(() => {});
    state.push.mockRejectedValueOnce(navigationError);
    await vm.goToDetails();
    expect(vm.sourceError).toContain('CGZD-1');
    expect(vm.sourceError).toContain('页面');
    expect(log).toHaveBeenCalledWith('打开采购需求页面失败', navigationError);
    expect(groupsApi.fetchPurchaseGroups).not.toHaveBeenCalled();
  });
});

describe('采购跟踪来源预选', () => {
  const source = (bomId = 'bom-1') => ({
    can_create: true,
    selected_bom_id: bomId,
    source_revision: 'source-1',
    production_task: { id: 'task-1', products: [] },
    bom_options: [{ bom_id: bomId, product_line_id: 'product-1' }],
    lines: [{ bom_line_id: 'line-1', required_quantity: '10' }],
    preview_lines: [],
    blockers: [],
    requires_bom_selection: false
  });
  function setupTrackingLink() {
    state.route.name = 'purchase-order-create';
    state.route.fullPath = '/purchase-orders/new?production_task_id=task-1&bom_id=bom-1';
    state.route.query = { production_task_id: 'task-1', bom_id: 'bom-1' };
    vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockResolvedValue({
      ...options(),
      production_tasks: [{ id: 'task-1', task_number: 'SC-1', can_create: true }]
    } as never);
    vi.mocked(ordersApi.fetchPurchaseOrderSource).mockResolvedValue(source() as never);
  }
  it('预选真实任务及指定BOM，只读加载，仍通过原下一步建立总单', async () => {
    setupTrackingLink();
    const vm = await openForm();
    expect(ordersApi.fetchPurchaseOrderSource).toHaveBeenCalledWith('task-1', 'bom-1');
    expect(vm.selectedTaskId).toBe('task-1');
    expect(vm.selectedBomId).toBe('bom-1');
    expect(groupsApi.createPurchaseGroup).not.toHaveBeenCalled();
    await nextButton(wrapper!).trigger('click');
    await flushPromises();
    expect(groupsApi.createPurchaseGroup).toHaveBeenCalledWith({
      production_task_id: 'task-1',
      bom_id: 'bom-1',
      source_revision: 'source-1'
    });
  });
  it.each([false, true])(
    '旧通知定向读取全部已建需求的任务，保留原需求入口但不加入新建下拉，指定 BOM %s',
    async withBom => {
      setupTrackingLink();
      if (!withBom) delete state.route.query.bom_id;
      vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockResolvedValue({ ...options(), production_tasks: [] } as never);
      vi.mocked(ordersApi.fetchPurchaseOrderSource).mockResolvedValue({
        ...source(),
        can_create: false,
        selected_bom_id: withBom ? 'bom-1' : null,
        production_task: { id: 'task-1', task_number: 'SC-1', customer_name: '客户甲' },
        bom_options: [
          { bom_id: 'bom-1', product_line_id: 'p1', product_name: '椅子', existing_purchase_group_id: 'group-1' },
          { bom_id: 'bom-2', product_line_id: 'p2', product_name: '桌子', existing_purchase_group_id: 'group-2' }
        ]
      } as never);
      const vm = await openForm();
      expect(ordersApi.fetchPurchaseOrderSource).toHaveBeenCalledWith('task-1', withBom ? 'bom-1' : undefined);
      expect(vm.selectedTask?.task_number).toBe('SC-1');
      expect(vm.visibleSourceOptions).toHaveLength(0);
      expect(wrapper!.get('[data-testid="selected-production-task-summary"]').text()).toContain('客户甲');
      expect(nextButton(wrapper!).attributes('disabled')).toBeDefined();
      const links = wrapper!.findAll('button').filter(button => button.text().includes('进入已有采购需求'));
      expect(links.map(button => button.text())).toEqual(
        withBom ? ['进入已有采购需求 · 椅子'] : ['进入已有采购需求 · 椅子', '进入已有采购需求 · 桌子']
      );
      expect(state.push).not.toHaveBeenCalled();
      await links[0]!.trigger('click');
      expect(state.push).toHaveBeenCalledWith({ name: 'purchase-group-detail', params: { id: 'group-1' } });
      expect(groupsApi.createPurchaseGroup).not.toHaveBeenCalled();
    }
  );
  it('定向来源被拒绝时不默认改选其他任务', async () => {
    setupTrackingLink();
    vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockResolvedValue({
      ...options(),
      production_tasks: [{ id: 'other', task_number: 'SC-2', can_create: true }]
    } as never);
    vi.mocked(ordersApi.fetchPurchaseOrderSource).mockRejectedValueOnce({
      response: { status: 404, data: { error: { message: '生产订单不在账号范围内' } } }
    });
    const vm = await openForm();
    expect(ordersApi.fetchPurchaseOrderSource).toHaveBeenCalledWith('task-1', 'bom-1');
    expect(vm.selectedTaskId).toBe('');
    expect(vm.preselectionError).toContain('不在账号范围');
    expect(vm.existingGroupLinks).toEqual([]);
    expect(nextButton(wrapper!).attributes('disabled')).toBeDefined();
  });
  it('指定BOM不可用时不接受接口默认的另一产品', async () => {
    setupTrackingLink();
    vi.mocked(ordersApi.fetchPurchaseOrderSource).mockResolvedValue(source('other-bom') as never);
    const vm = await openForm();
    expect(vm.selectedBomId).toBe('');
    expect(vm.preselectionError).toContain('指定产品 BOM');
    expect(groupsApi.createPurchaseGroup).not.toHaveBeenCalled();
    expect(vm.canContinueToDetails).toBe(false);
  });
  it('来源读取失败可重试，成功后清除提示且不自动写入', async () => {
    setupTrackingLink();
    vi.mocked(ordersApi.fetchPurchaseOrderSource).mockRejectedValueOnce(new Error('offline'));
    const vm = await openForm();
    expect(vm.preselectionError).toContain('读取失败');
    await vm.initializePage();
    expect(vm.selectedBomId).toBe('bom-1');
    expect(vm.preselectionError).toBe('');
    expect(groupsApi.createPurchaseGroup).not.toHaveBeenCalled();
  });
});

describe('由来源进入采购需求', () => {
  it('新生产来源创建总单后进入首批，既有总单从blocker进入', async () => {
    state.route.name = 'purchase-order-create';
    const vm = await openForm();
    vm.selectedTaskId = 'task-1';
    vm.applySource({
      can_create: true,
      selected_bom_id: 'bom-1',
      source_revision: 'revision',
      lines: [{ bom_line_id: 'line-1' }],
      bom_options: [],
      blockers: [],
      preview_lines: []
    } as unknown as PurchaseOrderSource);
    await vm.goToDetails();
    expect(groupsApi.createPurchaseGroup).toHaveBeenCalledWith({
      production_task_id: 'task-1',
      bom_id: 'bom-1',
      source_revision: 'revision'
    });
    expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-batch-create', params: { groupId: 'group-1' } });
    vm.source.blockers = [{ code: 'PURCHASE_GROUP_EXISTS', existing_purchase_group_id: 'group-2' }];
    await vm.openExistingGroup();
    expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-group-detail', params: { id: 'group-2' } });
  });
});
