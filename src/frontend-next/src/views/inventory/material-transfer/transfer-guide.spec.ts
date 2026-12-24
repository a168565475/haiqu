import { reactive } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElMessage, ElNotification } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/inventory';
import * as sourceApi from '@/api/inventoryMaterialSources';
import { bubble, guideAction, guideList, page, sayGuide } from '@/test/guide';
import MaterialTransfer from './index.vue';
import type { TransferForm } from './use-transfer-form';

vi.mock('vue-router', () => ({ useRoute: () => ({ path: '/inventory/material-transfers' }) }));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { is_superuser: true }, hasPermission: () => true }) }));
vi.mock('@/api/inventory', () => ({ createMaterialTransfer: vi.fn(), fetchMaterialReceivingOptions: vi.fn() }));
vi.mock('@/api/inventoryMaterialSources', () => ({
  fetchInboundMaterialOptions: vi.fn(),
  fetchInboundMaterials: vi.fn(),
  fetchInboundMaterial: vi.fn(),
  fetchInboundPublicOptions: vi.fn()
}));

const values = { color: ['黑色', '白色'], specification: ['M6', 'M8'] };
const labels = { color: '颜色', specification: '规格' };
const fields = Object.entries(labels).map(([key, label]) => ({ key, label, kind: 'text' }));
const material = {
  id: 'HARDWARE',
  name: '螺丝',
  category_key: 'HARDWARE',
  template_key: 'HARDWARE',
  updated_at: 'v1',
  spray_enabled: false,
  base_warehouse_id: 'w1',
  semi_warehouse_id: null,
  values: Object.entries(values).flatMap(([field_key, list]) =>
    list.map(value => ({ id: value, scope: 'BASE', field_key, value, parent_id: null }))
  ),
  units: [{ id: 'binding', scope: 'BASE', unit_id: 'kg', unit_name: 'KG' }]
};
let wrapper: VueWrapper;
const state = () => reactive((wrapper.vm as unknown as { transfer: TransferForm }).transfer);
async function type(label: string, value: string) {
  const input = page.get<HTMLInputElement>(`input[aria-label="${label}"]`);
  input.element.focus();
  await input.setValue(value);
  await input.trigger('keydown', { key: 'Enter' });
  await flushPromises();
}

beforeEach(async () => {
  vi.clearAllMocks();
  vi.spyOn(ElMessage, 'success').mockReturnValue({ close: vi.fn() });
  vi.mocked(sourceApi.fetchInboundMaterialOptions).mockResolvedValue({
    categories: [
      {
        key: 'HARDWARE',
        label: '五金',
        templates: [{ key: 'HARDWARE', label: '五金', supports_spray: false, fields }]
      },
      {
        key: 'PACKAGING',
        label: '包装',
        templates: [
          {
            key: 'CARTON',
            label: '纸箱',
            supports_spray: false,
            fields: ['size', 'model'].map(key => ({ key, label: key, kind: 'text' }))
          }
        ]
      }
    ],
    units: [],
    warehouses: [],
    spray_fields: []
  } as never);
  vi.mocked(sourceApi.fetchInboundMaterials).mockResolvedValue({
    data: [material],
    meta: { page: 1, page_size: 100, total: 1, total_pages: 1 }
  } as never);
  vi.mocked(sourceApi.fetchInboundMaterial).mockResolvedValue({ data: material } as never);
  vi.mocked(api.fetchMaterialReceivingOptions).mockResolvedValue({
    warehouses: [{ id: 'w1', warehouse_number: 'W1', warehouse_name: '材料仓', warehouse_type: 'MATERIAL' }],
    zones: ['一区', '二区'].map(name => ({ id: name, warehouse: 'w1', zone_name: name }))
  } as never);
  wrapper = mount(MaterialTransfer, {
    attachTo: document.body,
    global: { plugins: [ElementPlus], stubs: { ElDatePicker: true } }
  });
  await flushPromises();
  await page
    .findAll('button')
    .find(button => button.text() === '教我收发材料')!
    .trigger('click');
  await vi.waitFor(() => expect(bubble().exists()).toBe(true));
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
});

describe('教我收发材料', () => {
  it('能区分材料的有好几项时，前面都没选，最后一项就要选', async () => {
    const form = state();
    form.sectionChanged('packaging');
    const row = form.rows[0]!;
    const list = ['size', 'model'].flatMap(field_key =>
      ['1', '2'].map(value => ({ id: field_key + value, scope: 'BASE', field_key, value, parent_id: null }))
    );
    Object.assign(row, {
      catalogId: 'c',
      catalog: { ...material, id: 'c', name: '纸箱', category_key: 'PACKAGING', template_key: 'CARTON' },
      selectionOptions: { values: list, units: material.units }
    });
    await sayGuide('「纸箱」的');
    await guideAction('不清楚，先不填');
    await sayGuide('至少选一项');
    expect(page.find('.guide-action').exists()).toBe(false);
  });

  it('先说清收还是发，再选材料、填数量、写备注，核对后由用户保存', async () => {
    const said = vi.spyOn(ElNotification, 'success').mockImplementation(() => ({ close: vi.fn() }));
    const form = state();
    expect(bubble().text()).toContain('材料是收进来，还是发出去？');
    await guideAction('就是入库');
    await sayGuide('是哪一类材料？');
    form.sectionChanged('hardware');
    // 选了就算答过，也不回头再问收还是发
    await sayGuide('是什么材料？选品名。');
    const row = form.rows[0]!;
    await form.chooseMaterial(row, 'HARDWARE');
    await flushPromises();
    await sayGuide('「螺丝」的颜色是哪一种？');
    await guideAction('不清楚，先不填');
    await sayGuide('「螺丝」的型号规格是哪一种？');
    // 五金不选型号规格就存不了，这一项不能跳过
    expect(page.find('.guide-action').exists()).toBe(false);
    row.attributes.specification = 'M6';
    await flushPromises();
    if (!row.unitId) row.unitId = 'kg';
    if (!row.warehouseId) row.warehouseId = 'w1';
    await flushPromises();
    await sayGuide('「螺丝」放进哪个库区？');
    row.zoneId = '二区';
    await sayGuide('「螺丝」收进来多少KG？');
    await type('第 1 行数量', '20');
    await sayGuide('还有别的材料吗？');
    await guideAction('没有了');
    await sayGuide('为什么入库？在备注里写一句。');
    await type('备注', '盘点多出');
    await sayGuide('对了就点「保存入库」');
    expect(guideList()).toEqual(['螺丝：20 KG（材料仓 / 二区）']);
    expect(api.createMaterialTransfer).not.toHaveBeenCalled();
    vi.mocked(api.createMaterialTransfer).mockResolvedValue({ transfer_number: 'TF1' } as never);
    await page.get('[data-testid="save-transfer"]').trigger('click');
    await flushPromises();
    expect(api.createMaterialTransfer).toHaveBeenCalledOnce();
    expect(said).toHaveBeenCalledWith(expect.objectContaining({ title: '保存好了' }));
    expect(bubble().exists()).toBe(false);
  });

  it('上次保存没有结果时不带着再填一遍', async () => {
    const form = state();
    vi.mocked(api.createMaterialTransfer).mockRejectedValue(new Error('断网'));
    form.sectionChanged('hardware');
    await flushPromises();
    const row = form.rows[0]!;
    await form.chooseMaterial(row, 'HARDWARE');
    Object.assign(row, { quantity: '2', warehouseId: 'w1', zoneId: '一区', unitId: row.unitId || 'kg' });
    row.attributes.specification = 'M6';
    form.form.remark = '盘点';
    await flushPromises();
    expect(form.validationHint).toBe('');
    await page.get('[data-testid="save-transfer"]').trigger('click');
    await flushPromises();
    expect(api.createMaterialTransfer).toHaveBeenCalledOnce();
    await sayGuide('上次保存没有收到结果，页面锁住了');
  });
});
