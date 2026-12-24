import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElMessage, ElMessageBox, ElNotification } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/inventory';
import { bubble, guideAction, guideList, page, sayGuide } from '@/test/guide';
import QualityConfirmation from './index.vue';

vi.mock('vue-router', () => ({
  useRoute: () => ({ query: { receipt: 'batch' } }),
  useRouter: () => ({ push: vi.fn() })
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { id: 7 },
    initialized: true,
    identityReady: true,
    identityGeneration: 0,
    identityRequestGeneration: 0,
    hasPermission: () => true
  })
}));
vi.mock('@/api/inventory', () => ({
  fetchMaterialQualityBatches: vi.fn(),
  fetchMaterialQualityBatch: vi.fn(),
  confirmMaterialQuality: vi.fn(),
  fetchPurchaseReceiptRecords: vi.fn()
}));
vi.mock('@/api/outsourcingQuality', () => ({ fetchOutsourcingQualityReceipts: vi.fn() }));

const line = (id: string, name: string) => ({
  id,
  part_name_snapshot: name,
  received_quantity: '100',
  return_quantity: '0',
  quality_remark: '',
  source_unit_text_snapshot: '个',
  supplier_name_snapshot: '五金厂'
});
let wrapper: VueWrapper;
async function type(label: string, value: string) {
  const input = page.get<HTMLInputElement>(`input[aria-label="${label}"]`);
  input.element.focus();
  await input.setValue(value);
  await input.trigger('keydown', { key: 'Enter' });
  await flushPromises();
}

beforeEach(async () => {
  vi.clearAllMocks();
  localStorage.clear();
  window.history.replaceState({ guide: true }, '');
  vi.spyOn(ElMessage, 'success').mockReturnValue({ close: vi.fn() });
  vi.mocked(api.fetchMaterialQualityBatch).mockResolvedValue({
    id: 'batch',
    inbound_number: 'RK1',
    status: 'PENDING_QUALITY',
    lines: [line('a', '螺丝'), line('b', '铆钉')]
  } as never);
  wrapper = mount(QualityConfirmation, { attachTo: document.body, global: { plugins: [ElementPlus] } });
  await vi.waitFor(() => expect(bubble().exists()).toBe(true));
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
  window.history.replaceState(null, '');
});

describe('教我质检', () => {
  it('全部合格就直接去提交', async () => {
    expect(bubble().text()).toContain('一样一样看质量');
    await guideAction('全部合格');
    await sayGuide('对了就点「确认质检」');
    expect(guideList()).toEqual(['2 样全部合格，不退货']);
  });

  it('有坏的填退货数量和原因，再确认一次才提交', async () => {
    const said = vi.spyOn(ElNotification, 'success').mockImplementation(() => ({ close: vi.fn() }));
    await type('第 2 项退货数量', '200');
    await guideAction('全部合格');
    await sayGuide('「铆钉」要退多少个？');
    await type('第 2 项退货数量', '10');
    await sayGuide('「铆钉」为什么退？');
    await type('第 2 项质检说明', '弯了');
    await sayGuide('对了就点「确认质检」');
    expect(guideList()).toEqual(['铆钉：退 10 个']);
    let agree!: () => void;
    vi.spyOn(ElMessageBox, 'confirm').mockReturnValue(
      new Promise(resolve => {
        agree = () => resolve('confirm' as never);
      }) as never
    );
    await page.get('.submit-bar .el-button--primary').trigger('click');
    await sayGuide('再点一次「确认质检」就办好了');
    vi.mocked(api.confirmMaterialQuality).mockResolvedValue({} as never);
    agree();
    await flushPromises();
    expect(api.confirmMaterialQuality).toHaveBeenCalledOnce();
    expect(said).toHaveBeenCalledWith(expect.objectContaining({ title: '检验办好了' }));
    expect(bubble().exists()).toBe(false);
  });
});
