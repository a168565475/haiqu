import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import ElementPlus from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchPurchaseReceiptRecord, fetchPurchaseReceiptRecords } from '@/api/inventory';
import { apiClient } from '@/api/request';
import PurchaseReceiptRecordsView from './index.vue';

const permissions = new Set<string>();
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { is_superuser: false },
    hasPermission: (key: string) => permissions.has(key)
  })
}));
vi.mock('@/api/inventory', () => ({ fetchPurchaseReceiptRecord: vi.fn(), fetchPurchaseReceiptRecords: vi.fn() }));
vi.mock('@/api/request', () => ({ apiClient: { get: vi.fn() } }));

/** 搜索“找不到的单号”时都是 0，否则按待检、已检验各给一个数 */
function countOf({ q, quality }: { q?: string; quality?: string }, [pending, checked]: [number, number]) {
  if (q) return 0;
  return quality === 'PENDING' ? pending : checked;
}

const router = createRouter({
  history: createMemoryHistory(),
  routes: [
    { path: '/records', name: 'purchase-receipt-records', component: PurchaseReceiptRecordsView },
    { path: '/quality', name: 'material-quality-confirmation', component: { render: () => null } }
  ]
});
async function open(allowed: string[]) {
  allowed.forEach(key => permissions.add(key));
  await router.replace('/records');
  const wrapper = mount(PurchaseReceiptRecordsView, {
    global: {
      plugins: [router, ElementPlus],
      stubs: {
        OutsourcingQualityDialog: true,
        PurchaseInboundHistory: true,
        AppWindowDialog: {
          props: ['modelValue'],
          template: '<div v-if="modelValue" data-testid="detail-dialog"><slot /></div>'
        }
      }
    }
  });
  await flushPromises();
  return wrapper;
}
describe('品质检验来源', () => {
  beforeEach(() => {
    permissions.clear();
    vi.resetAllMocks();
    vi.mocked(fetchPurchaseReceiptRecords).mockImplementation(async ({ quality, q }) => ({
      data: [],
      total: countOf({ q, quality }, [7, 31])
    }));
    vi.mocked(apiClient.get).mockImplementation(async (_url, config) => {
      const { q, quality } = config?.params as Parameters<typeof fetchPurchaseReceiptRecords>[0];
      return { data: { data: [], meta: { total: countOf({ q, quality }, [1, 24]) } } };
    });
  });
  it('只有外发权限时直接显示外发，两种状态各自显示全量单数', async () => {
    const wrapper = await open(['outsourcing.confirm_outsourcingqualityreceipt']);
    expect(wrapper.find('button[aria-label="采购入库"]').exists()).toBe(false);
    expect(fetchPurchaseReceiptRecords).not.toHaveBeenCalled();
    expect(wrapper.get('button[aria-label="待检"]').text()).toMatch(/待检\s*1$/);
    expect(wrapper.get('button[aria-label="已检验"]').text()).toMatch(/已检验\s*24$/);
    await wrapper.get('button[aria-label="已检验"]').trigger('click');
    await flushPromises();
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/outsourcing-quality-receipts/', {
      params: { q: '', quality: 'CHECKED', page: 1 }
    });
    expect(wrapper.get('footer').text()).toContain('共 24 条');
  });
  it('采购默认页直接看见两种来源的待检数，点击外发按钮回到外发待检第一页', async () => {
    const wrapper = await open(['inventory.receive_material', 'outsourcing.view_outsourcingqualityreceipt']);
    expect(wrapper.get('button[aria-label="采购入库"]').attributes('aria-pressed')).toBe('true');
    expect(wrapper.get('button[aria-label="采购入库"]').get('.receipt-count').text()).toBe('7');
    const external = wrapper.get('button[aria-label="外发回货"]');
    expect(external.get('.receipt-count').text()).toBe('1');
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/outsourcing-quality-receipts/', {
      params: { q: '', quality: 'PENDING', page: 1, page_size: 1 }
    });
    expect(wrapper.get('button[aria-label="已检验"]').text()).toMatch(/31$/);
    await wrapper.get('button[aria-label="已检验"]').trigger('click');
    await external.trigger('click');
    await flushPromises();
    expect(external.attributes('aria-pressed')).toBe('true');
    expect(wrapper.get('button[aria-label="待检"]').attributes('aria-pressed')).toBe('true');
    expect(wrapper.get('button[aria-label="已检验"]').text()).toMatch(/24$/);
    expect(wrapper.get('footer').text()).toContain('共 1 条');
  });
  it('采购没有待检、外发有时，打开就停在外发；自己切回采购后不再跳走', async () => {
    vi.mocked(fetchPurchaseReceiptRecords).mockResolvedValue({ data: [], total: 0 });
    const wrapper = await open(['inventory.receive_material', 'outsourcing.view_outsourcingqualityreceipt']);
    const purchase = wrapper.get('button[aria-label="采购入库"]');
    expect(wrapper.get('button[aria-label="外发回货"]').attributes('aria-pressed')).toBe('true');
    expect(wrapper.get('footer').text()).toContain('共 1 条');
    await purchase.trigger('click');
    await flushPromises();
    expect(purchase.attributes('aria-pressed')).toBe('true');
  });
  it('只有采购权限时不显示外发数量，也不请求外发接口', async () => {
    const wrapper = await open(['inventory.quality_confirm_material']);
    expect(wrapper.get('button[aria-label="采购入库"]').get('.receipt-count').text()).toBe('7');
    expect(wrapper.find('button[aria-label="外发回货"]').exists()).toBe(false);
    expect(apiClient.get).not.toHaveBeenCalled();
  });
  it('搜索只过滤下面的状态数量，来源仍显示全部待检', async () => {
    const wrapper = await open(['inventory.receive_material', 'outsourcing.view_outsourcingqualityreceipt']);
    await wrapper.get('input[aria-label="搜索检验批次"]').setValue('找不到的单号');
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    expect(wrapper.get('button[aria-label="采购入库"]').get('.receipt-count').text()).toBe('7');
    expect(wrapper.get('button[aria-label="外发回货"]').get('.receipt-count').text()).toBe('1');
    expect(wrapper.get('button[aria-label="待检"]').text()).toMatch(/待检\s*0$/);
    expect(wrapper.get('button[aria-label="已检验"]').text()).toMatch(/已检验\s*0$/);
    expect(wrapper.get('footer').text()).toContain('共 0 条');
    await wrapper.get('button[aria-label="采购入库"]').trigger('click');
    await flushPromises();
    expect(wrapper.get('button[aria-label="待检"]').text()).toMatch(/待检\s*7$/);
    expect(wrapper.get('footer').text()).toContain('共 7 条');
  });
  it('读取外发角标失败时保持采购列表可用，重试能读回真实数量', async () => {
    vi.mocked(apiClient.get).mockRejectedValueOnce(new Error('网络不可用'));
    const wrapper = await open(['inventory.receive_material', 'outsourcing.view_outsourcingqualityreceipt']);
    expect(wrapper.get('button[aria-label="外发回货"]').find('.receipt-count').exists()).toBe(false);
    expect(wrapper.get('footer').text()).toContain('共 7 条');
    const alert = wrapper.getComponent({ name: 'ElAlert' });
    expect(alert.props('title')).toContain('数量');
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    expect(wrapper.findComponent({ name: 'ElAlert' }).exists()).toBe(false);
    expect(wrapper.get('button[aria-label="外发回货"]').get('.receipt-count').text()).toBe('1');
  });
  it('快速切到外发后，较晚返回的采购待检不能覆盖外发列表和角标', async () => {
    let finishPurchase!: (value: Awaited<ReturnType<typeof fetchPurchaseReceiptRecords>>) => void;
    vi.mocked(fetchPurchaseReceiptRecords).mockImplementationOnce(
      () =>
        new Promise(resolve => {
          finishPurchase = resolve;
        })
    );
    const wrapper = await open(['inventory.receive_material', 'outsourcing.view_outsourcingqualityreceipt']);
    await wrapper.get('button[aria-label="外发回货"]').trigger('click');
    await flushPromises();
    finishPurchase({ data: [], total: 99 });
    await flushPromises();
    expect(wrapper.get('button[aria-label="采购入库"]').get('.receipt-count').text()).toBe('7');
    expect(wrapper.get('button[aria-label="待检"]').text()).toMatch(/待检\s*1$/);
    expect(wrapper.get('footer').text()).toContain('共 1 条');
  });
  const pending = {
    id: 'receipt-1',
    source: 'PURCHASE',
    inbound_number: 'RK01',
    production_task_number: 'HT01',
    purchase_order_number: 'CG01',
    supplier_names: ['供应商甲'],
    product_summary: [],
    batch_number: null,
    line_count: 2,
    status: 'PENDING_QUALITY',
    can_quality_confirm: true
  };
  const actionKeys = (wrapper: Awaited<ReturnType<typeof open>>) =>
    wrapper.findAll('[data-action]').map(item => item.attributes('data-action'));
  it('待检批次按后端许可给出品质确认，进入确认页时带上入库单', async () => {
    vi.mocked(fetchPurchaseReceiptRecords).mockResolvedValue({
      data: [pending, { ...pending, id: 'receipt-2', can_quality_confirm: false }],
      total: 2
    } as never);
    const wrapper = await open(['inventory.quality_confirm_material']);
    expect(actionKeys(wrapper)).toEqual(['confirm', 'detail', 'detail']);
    await wrapper.get('[data-action="confirm"]').trigger('click');
    await flushPromises();
    expect(router.currentRoute.value).toMatchObject({
      name: 'material-quality-confirmation',
      query: { receipt: 'receipt-1' }
    });
  });
  it('已检验的列表不再给品质确认，全部退货单独标明', async () => {
    vi.mocked(fetchPurchaseReceiptRecords).mockResolvedValue({
      data: [{ ...pending, status: 'RETURNED' }],
      total: 1
    } as never);
    const wrapper = await open(['inventory.quality_confirm_material']);
    await wrapper.get('button[aria-label="已检验"]').trigger('click');
    await flushPromises();
    expect(actionKeys(wrapper)).toEqual(['detail']);
    expect(wrapper.get('.el-table__row').text()).toContain('全部退货');
  });
  it('连续查看两条详情时只显示最后一条，读取失败在窗口里说明', async () => {
    vi.mocked(fetchPurchaseReceiptRecords).mockResolvedValue({
      data: [pending, { ...pending, id: 'receipt-2' }],
      total: 2
    } as never);
    const wrapper = await open(['inventory.quality_confirm_material']);
    let finish!: (value: never) => void;
    vi.mocked(fetchPurchaseReceiptRecord)
      .mockReturnValueOnce(
        new Promise(resolve => {
          finish = resolve;
        })
      )
      .mockResolvedValueOnce({
        source: 'PURCHASE',
        data: { purchase_order_id: 'new', sample_number: 'DY01' }
      } as never);
    const buttons = wrapper.findAll('[data-action="detail"]');
    await buttons[0]!.trigger('click');
    await buttons[1]!.trigger('click');
    await flushPromises();
    finish({ source: 'PURCHASE', data: { purchase_order_id: 'old' } } as never);
    await flushPromises();
    expect(vi.mocked(fetchPurchaseReceiptRecord).mock.calls).toEqual([
      ['receipt-1', 'PURCHASE'],
      ['receipt-2', 'PURCHASE']
    ]);
    expect(wrapper.getComponent({ name: 'PurchaseInboundHistory' }).props()).toMatchObject({
      purchaseOrderId: 'new',
      receiptReference: { label: '打样单号', number: 'DY01', purchaseOrderNumber: 'CG01' }
    });
    vi.mocked(fetchPurchaseReceiptRecord).mockRejectedValueOnce(new Error('失败'));
    await buttons[0]!.trigger('click');
    await flushPromises();
    expect(wrapper.get('[data-testid="detail-dialog"]').text()).toContain('入库记录详情加载失败，请关闭后重试。');
  });
  it('外发批次在本页开窗口查看或确认，保存后回第一页刷新', async () => {
    const receipt = {
      id: 'back-1',
      receipt_number: 'HH01',
      order_number: 'WF01',
      factory_names: [],
      status: 'PENDING',
      can_confirm: true
    };
    vi.mocked(apiClient.get).mockResolvedValue({ data: { data: [receipt], meta: { total: 1 } } });
    const wrapper = await open(['outsourcing.confirm_outsourcingqualityreceipt']);
    await wrapper.get('[data-action="confirm"]').trigger('click');
    const dialog = wrapper.getComponent({ name: 'OutsourcingQualityDialog' });
    expect(dialog.props()).toMatchObject({ id: 'back-1', edit: true });
    vi.mocked(apiClient.get).mockClear();
    dialog.vm.$emit('updated');
    await flushPromises();
    expect(wrapper.findComponent({ name: 'OutsourcingQualityDialog' }).exists()).toBe(false);
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/outsourcing-quality-receipts/', {
      params: { q: '', quality: 'PENDING', page: 1 }
    });
  });
});
