import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import * as api from '@/api/materialReturns';
import type { ReturnReceivingZone, ReturnSource } from '@/types/materialReturn';
import { canOpenPage } from '@/router/pageAccess';
import MaterialReturnList from './index.vue';

vi.mock('@/api/materialReturns');
const router = createRouter({
  history: createMemoryHistory(),
  routes: [{ path: '/', component: { render: () => null } }]
});
const global = {
  plugins: [ElementPlus, router],
  stubs: {
    AppWindowDialog: {
      props: ['modelValue'],
      template: '<aside v-if="modelValue"><slot/><slot name="footer"/></aside>'
    }
  }
};
const fabric: ReturnSource = {
  source_id: 'src-1',
  source_kind: 'PUBLIC',
  issue_line_id: 'line-1',
  issue_number: 'LL-1',
  line_type: 'RAW',
  section_code: 'FABRIC',
  material_number: 'F-45',
  material_name: '牛津布',
  specification: '600D',
  color: '蓝',
  unit: '米',
  warehouse_name: '面料仓',
  zone_name: '一楼',
  issued_quantity: '10',
  returned_quantity: '2',
  available_quantity: '8',
  integer_required: false,
  workshop_name: '裁剪车间',
  product_name: '折叠椅',
  part_name: '椅面',
  processing_status: ''
};
const semi: ReturnSource = {
  ...fabric,
  source_id: 'src-2',
  issue_line_id: 'line-2',
  issue_number: 'LL-2',
  material_name: '椅座',
  line_type: 'SEMI',
  section_code: 'SEMI',
  unit: '件',
  integer_required: true
};
const receivingZones = [
  { id: 'zone-1', warehouse_name: '中心仓', zone_name: '一号库区', requires_weight: false },
  { id: 'zone-2', warehouse_name: '周转仓', zone_name: '二号库区', requires_weight: false }
];
function pending(source: ReturnSource, zones: ReturnReceivingZone[] = receivingZones): ReturnSource {
  return {
    ...source,
    source_kind: 'REGISTER',
    source_id: source.issue_line_id,
    issued_quantity: '0',
    available_quantity: null,
    warehouse_name: '',
    zone_name: '',
    receiving_zones: zones
  };
}
const record = {
  id: 'r1',
  task_id: 'task1',
  task_number: 'HT001',
  return_number: 'TL-1',
  actor_name: '仓管',
  created_at: '2026-11-30T08:00:00+08:00',
  lines: [
    { ...fabric, quantity: '1.5' },
    { ...semi, quantity: '1' }
  ]
};
enableAutoUnmount(afterEach);
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(api.fetchReturnTasks).mockResolvedValue([{ id: 'task1', task_number: 'HT001' }]);
  vi.mocked(api.fetchReturnSources).mockResolvedValue({
    rows: [fabric, semi, { ...fabric, source_id: 'closed', material_name: '已退清材料', available_quantity: '0' }],
    etag: '"one"'
  });
  vi.mocked(api.registerMaterialReturn).mockResolvedValue(record);
});

it('仓库菜单打开退料记录，能按生产任务号搜索并核对入库明细', async () => {
  vi.mocked(api.fetchMaterialReturns).mockResolvedValue({
    data: [record],
    meta: { page: 1, page_size: 20, total: 1, total_pages: 1 }
  });
  const wrapper = mount(MaterialReturnList, { global });
  await flushPromises();
  expect(wrapper.get('h1').text()).toBe('退料记录');
  await wrapper.get('input').setValue('HT001');
  await wrapper.get('form').trigger('submit');
  expect(api.fetchMaterialReturns).toHaveBeenLastCalledWith({ search: 'HT001', page: 1, page_size: 50 });
  await wrapper.get('tbody tr').trigger('dblclick');
  expect(wrapper.get('aside').text()).toContain('LL-2');
  expect(wrapper.get('aside').text()).toContain('一楼');
  for (const name of ['material-returns', 'material-return-new']) {
    const warehouse = {
      user: { is_superuser: false },
      canReadAccessDirectory: false,
      hasPermission: (permission: string) => permission === 'material_issues.review_materialissue'
    };
    expect(canOpenPage(name, warehouse)).toBe(true);
    expect(
      canOpenPage(name, { ...warehouse, hasPermission: code => code === 'material_issues.view_materialissue' })
    ).toBe(false);
  }
});
it('历史原库区和新实收重量都从已保存的记录展示', async () => {
  const received = {
    ...pending(fabric),
    warehouse_name: '材料仓',
    zone_name: '入库二区',
    batch_label: '采购批次B',
    weight_quantity: '2.5000',
    quantity: '3'
  };
  vi.mocked(api.fetchMaterialReturns).mockResolvedValue({
    data: [{ ...record, lines: [record.lines[0]!, received] }],
    meta: { page: 1, page_size: 20, total: 1, total_pages: 1 }
  });
  const wrapper = mount(MaterialReturnList, { global });
  await flushPromises();
  await wrapper.get('tbody tr').trigger('dblclick');
  const detail = wrapper.get('aside');
  expect(detail.text()).toContain('面料仓 / 一楼');
  expect(detail.text()).toContain('材料仓 / 入库二区 · 采购批次B');
  expect(detail.text()).toContain('实收重量（kg）');
  expect(detail.text()).toContain('2.5');
});
