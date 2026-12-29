import { flushPromises, mount, shallowMount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElMessage, ElSelect } from 'element-plus';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/tubeOutsourcing';
import * as printApi from '@/api/cutPiecePrinting';
import { groupFabricPlanRows } from '@/utils/fabricPlanGroups';
import type { PlanEntry } from '@/utils/fabricPlanGroups';
import { useAuthStore } from '@/stores/auth';
import type { TubePendingOrderInput, TubeSourceContext, TubeSourceRow } from '@/types/tubeOutsourcing';
import {
  context,
  cuttingContext,
  cuttingOptions,
  fill,
  gatewayFailure,
  httpError,
  key,
  mountPage,
  pageOf,
  pageParts,
  planHeaderFields,
  result,
  row,
  sewingColors,
  sewingContext,
  temporarySourceMessage,
  threeColorOptions
} from './spec-support';
import OrderFormPage from './index.vue';

const routing = vi.hoisted(() => ({
  push: vi.fn(),
  name: '',
  query: { schedule_product_id: 'schedule-product' } as Record<string, string>
}));
vi.mock('vue-router', () => ({ useRoute: () => routing, useRouter: () => routing }));
vi.mock('@/stores/auth', async () => {
  const { reactive } = await import('vue');
  const state = reactive({
    user: { id: 7, is_superuser: true },
    initialized: true,
    identityReady: true,
    identityGeneration: 1,
    identityRequestGeneration: 1,
    hasPermission: () => true
  });
  return { useAuthStore: () => state };
});
const auth = useAuthStore();
function resetIdentity() {
  Object.assign(auth, {
    user: { id: 7, is_superuser: true },
    initialized: true,
    identityReady: true,
    identityGeneration: 1,
    identityRequestGeneration: 1
  });
}
vi.mock('@/api/tubeOutsourcing', () => ({
  fetchTubeOptions: vi.fn(),
  fetchTubeSource: vi.fn(),
  createTubeOrder: vi.fn(),
  findTubeOrder: vi.fn()
}));
vi.mock('element-plus', async original => ({
  ...(await original<typeof import('element-plus')>()),
  ElMessage: { warning: vi.fn(), success: vi.fn() }
}));

afterEach(() => vi.restoreAllMocks());

describe('原管材表单复用裁片模式', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    localStorage.clear();
    resetIdentity();
    routing.query = { schedule_product_id: 'schedule-product', category: 'cutting' };
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(cuttingOptions());
    vi.mocked(api.fetchTubeSource).mockImplementation(async params => ({
      ...cuttingContext(),
      source_kind: params.source_kind || 'SEWING',
      zone_id: params.zone_id || null,
      craft_id: params.craft_id
    }));
    vi.mocked(api.createTubeOrder).mockImplementation(async payload => result(payload));
    vi.mocked(api.findTubeOrder).mockRejectedValue(httpError(404));
  });
  it('跟单只勾选裁片，按整单需求建丝印计划，不能手输部分需求', async () => {
    routing.name = 'cut-piece-printing-new';
    const config = cuttingOptions();
    config.tasks[0]!.products[0]!.schedule_product_id = null;
    routing.query = { product_line_id: 'product' };
    vi.spyOn(printApi, 'fetchPrintOptions').mockResolvedValue(config);
    vi.spyOn(printApi, 'fetchPrintSource').mockResolvedValue({
      ...cuttingContext(),
      part_flow: true,
      screen_print_pieces: true,
      source_kind: 'CUTTING',
      craft_id: 'printing',
      fees_deferred: false,
      material_rows: [],
      rows: [
        { ...row, unit: '片', part_name: '面片', parent_name: '靠背', order_required: '200' },
        { ...row, unit: '片', component_identity: 'edge', part_name: '围条', order_required: '100' }
      ]
    });
    vi.spyOn(printApi, 'createPrintOrder').mockImplementation(async payload => result(payload));
    const { wrapper, vm } = await mountPage(true);
    try {
      expect(printApi.fetchPrintOptions).toHaveBeenCalledWith(true);
      expect(printApi.fetchPrintSource).toHaveBeenCalledWith('product', 'printing');
      expect(wrapper.findAll('.source-fields > label').map(field => field.attributes('title'))).toEqual(
        planHeaderFields
      );
      expect(wrapper.find('input[aria-label="面片外发片数"]').exists()).toBe(false);
      expect(vm.rows.map(item => item.quantity)).toEqual(['', '']);
      wrapper
        .findAllComponents(ElSelect)
        .find(select => select.attributes('aria-label') === '统一加工厂')!
        .vm.$emit('update:modelValue', 'factory');
      expect(vm.rows.map(item => item.factoryId)).toEqual(['', '']);
      const picker = wrapper.get('#tube-items [role="dialog"]');
      expect(picker.findAll('button[aria-pressed]')).toHaveLength(2);
      expect(picker.find('input[type="checkbox"]').exists()).toBe(false);
      await picker.get('button[aria-label="靠背 · 面片"]').trigger('click');
      expect(vm.rows.map(item => item.quantity)).toEqual(['', '']);
      await picker.get('footer el-button-stub[type="primary"]').trigger('click');
      expect(wrapper.findAll('#tube-items input[aria-label$="加工单价"]')).toHaveLength(1);
      expect(vm.rows[0]!.quantity).toBe('200');
      expect(vm.rows.map(item => item.factoryId)).toEqual(['factory', '']);
      vm.rows[0]!.unitPrice = '0.8';
      vm.checkDispatch();
      await flushPromises();
      expect(wrapper.get('.confirm-table tbody tr').text()).toContain('2099-10-14');
      await vm.save();
      expect(printApi.createPrintOrder).toHaveBeenCalledWith(
        expect.objectContaining({
          product_line_id: 'product',
          source_kind: 'CUTTING',
          craft_id: 'printing',
          lines: [
            {
              component_identity: 'front',
              quantity: '200',
              factory_id: 'factory',
              unit_price: '0.8',
              expected_return_date: '2099-10-14'
            }
          ]
        })
      );
      expect(api.createTubeOrder).not.toHaveBeenCalled();
      expect(routing.push).toHaveBeenCalledWith({ name: 'cut-piece-printing-detail', params: { id: 'saved-order' } });
    } finally {
      routing.name = '';
      wrapper.unmount();
    }
  });
  it('两色丝印规格留空与未知时勾一次同部位面片，保存各自原始裁片和应印数量', async () => {
    routing.name = 'cut-piece-printing-new';
    routing.query = { product_line_id: 'product' };
    const config = threeColorOptions();
    config.tasks[0]!.products.forEach(option => {
      option.schedule_product_id = null;
    });
    vi.spyOn(printApi, 'fetchPrintOptions').mockResolvedValue(config);
    vi.spyOn(printApi, 'fetchPrintSource').mockImplementation(async id => ({
      ...cuttingContext(),
      product_line_id: id,
      schedule_product_id: null,
      craft_id: 'printing',
      source_kind: 'CUTTING',
      part_flow: true,
      screen_print_pieces: true,
      fees_deferred: false,
      source_revision: `${id}-rev`,
      rows: [
        {
          ...row,
          part_name: '面片',
          parent_name: '靠背',
          unit: '片',
          component_identity: `${id}-back`,
          specification: id === 'product' ? '' : '未知',
          order_required: id === 'product' ? '30' : '12'
        },
        ...(id === 'navy'
          ? [
              {
                ...row,
                part_name: '面片',
                parent_name: '扶手',
                unit: '片',
                component_identity: 'navy-arm',
                order_required: '24'
              }
            ]
          : [])
      ]
    }));
    const create = vi.spyOn(printApi, 'createPrintOrder').mockImplementation(async data => result(data));
    const wrapper = mount(OrderFormPage, {
      global: {
        plugins: [ElementPlus],
        stubs: {
          AppWindowDialog: {
            props: ['modelValue'],
            template: '<section v-if="modelValue"><slot/><slot name="footer"/></section>'
          }
        }
      }
    });
    try {
      await flushPromises();
      const vm = pageOf(wrapper);
      vm.returnDate = '2099-10-14';
      const choose = async (label: string) => {
        await wrapper
          .findAll('button')
          .find(button => button.text() === label)!
          .trigger('click');
      };
      wrapper.get('label[title="产品"]').getComponent(ElSelect).vm.$emit('update:modelValue', ['product', 'navy']);
      await flushPromises();
      wrapper.get('label[title="统一加工厂"]').getComponent(ElSelect).vm.$emit('update:modelValue', 'factory');
      expect(wrapper.findAll('#tube-items tbody tr')).toHaveLength(0);
      const choices = wrapper.get('#tube-items [role="dialog"]');
      expect(choices.findAll('button[aria-pressed]')).toHaveLength(2);
      expect(choices.findAll('[role="group"]').map(group => group.attributes('aria-label'))).toEqual(['靠背', '扶手']);
      expect(choices.findAll('button[aria-pressed]').map(tag => tag.attributes('aria-label'))).toEqual([
        '靠背 · 面片',
        '扶手 · 面片'
      ]);
      expect(choices.get('button[aria-label="扶手 · 面片"]').text()).toContain('1/2 份 BOM');
      await choices.get('button[aria-label="靠背 · 面片"]').trigger('click');
      await choose('确定');
      const details = wrapper.findAll('#tube-items tbody tr');
      expect(details).toHaveLength(2);
      expect(wrapper.findAll('#tube-items tbody').every(body => body.classes('is-single'))).toBe(true);
      for (const [i, detail] of details.entries()) {
        expect(detail.text()).toContain(i === 0 ? '5753C' : '534C');
        expect(detail.text()).toContain(i === 0 ? '30' : '12');
        expect(detail.text()).not.toContain('扶手');
        await detail.get('input[aria-label="面片加工单价"]').setValue(i === 0 ? '0.60' : '0.85');
      }
      await details[1]!.get('input[aria-label="选择面片丝印"]').setValue(false);
      expect(wrapper.findAll('#tube-items tbody input[aria-label="面片加工单价"]')).toHaveLength(1);
      await choose('选择裁片');
      expect(wrapper.get('button[aria-label="靠背 · 面片"]').attributes('aria-pressed')).toBe('mixed');
      await wrapper.get('button[aria-label="靠背 · 面片"]').trigger('click');
      await choose('确定');
      const reselected = wrapper.findAll<HTMLInputElement>('#tube-items tbody input[aria-label="面片加工单价"]');
      expect(reselected[0]!.element.value).toBe('0.60');
      await reselected[1]!.setValue('0.85');
      await choose('选择裁片');
      await wrapper.get('button[aria-label="扶手 · 面片"]').trigger('click');
      await choose('取消');
      expect(wrapper.findAll('#tube-items tbody tr')).toHaveLength(2);
      await choose('选择裁片');
      await wrapper.get('button[aria-label="扶手 · 面片"]').trigger('click');
      await choose('确定');
      expect(wrapper.findAll('#tube-items tbody tr')).toHaveLength(3);
      expect(wrapper.find('#tube-items tbody.is-single').exists()).toBe(false);
      await choose('选择裁片');
      await wrapper.get('button[aria-label="扶手 · 面片"]').trigger('click');
      await choose('确定');
      vm.checkDispatch();
      await flushPromises();
      expect(wrapper.findAll('.confirm-table tbody tr')).toHaveLength(2);
      expect(wrapper.findAll('.confirm-table tbody').every(body => body.classes('is-single'))).toBe(true);
      await vm.save();
      expect(create.mock.calls[0]![0].products).toEqual([
        {
          product_line_id: 'product',
          source_revision: 'product-rev',
          source_kind: 'CUTTING',
          lines: [
            {
              component_identity: 'product-back',
              factory_id: 'factory',
              quantity: '30',
              unit_price: '0.60',
              expected_return_date: '2099-10-14'
            }
          ]
        },
        {
          product_line_id: 'navy',
          source_revision: 'navy-rev',
          source_kind: 'CUTTING',
          lines: [
            {
              component_identity: 'navy-back',
              factory_id: 'factory',
              quantity: '12',
              unit_price: '0.85',
              expected_return_date: '2099-10-14'
            }
          ]
        }
      ]);
    } finally {
      routing.name = '';
      wrapper.unmount();
    }
  });

  it.each(['丝印', '车缝'])('%s建单合并四色相同部位，核对及提交保留各色原始数量', async entry => {
    const printing = entry === '丝印';
    const expected = printing
      ? {
          partHeaders: ['丝印', '所属部位', '裁片'],
          confirmPartHeaders: ['所属部位', '裁片'],
          quantityHeaders: ['订单应印数量'],
          priceHeader: '丝印单价',
          specification: '212.5×86CM',
          unit: '片',
          quantity: '600 片',
          amount: '480'
        }
      : {
          partHeaders: ['目标部位'],
          confirmPartHeaders: ['部位'],
          quantityHeaders: ['BOM需求', '计划回货数量'],
          priceHeader: '部位单价',
          specification: '190×63',
          unit: '个',
          quantity: '595 个',
          amount: '476'
        };
    const config = cuttingOptions();
    const task = config.tasks[0]!;
    const counts = [250, 150, 100, 100];
    const colors = ['军绿色', '黑色', '深灰色', '目绿色'];
    task.products = colors.map((color, i) => ({
      ...task.products[0]!,
      id: `p${i}`,
      schedule_product_id: `s${i}`,
      product_color_display: color,
      product_name: '行军床',
      item_number: 'XY-205',
      product_number: `CP-${i}`,
      specification_display: '190×63×42',
      material: i === 0 ? '涤纶布+钢管' : '涤纶布+管材',
      quantity: String(counts[i]),
      line_number: i + 1
    }));
    function sourceFor(id: string): TubeSourceContext {
      const i = Number(id.slice(1));
      const source = {
        source_bom_line_id: `${id}-fabric`,
        name: '平布',
        material: 'PVC',
        color: colors[i]!,
        color_code: '',
        fabric_spec: '400×300D',
        width: '1.5',
        unit: '米'
      };
      const parent = {
        ...row,
        component_identity: `${id}-part`,
        part_name: '床面',
        unit: '个',
        specification: '190×63',
        component_source_materials: [
          source,
          {
            ...source,
            source_bom_line_id: `${id}-lining`,
            name: '里布',
            material: '涤纶',
            fabric_spec: '210D',
            width: '1.4',
            unit: '码'
          }
        ],
        component_material_selection_snapshot: {
          schema_version: 1,
          catalog_id: 'component',
          catalog_version: '1',
          category_key: 'FABRIC_SEMI',
          template_key: 'FABRIC_SEMI',
          scope: 'BASE',
          processing_state: 'PROCESSED',
          name: '床面',
          unit_name: '个',
          unit_id: 'unit',
          processing_stage: 'SEWING',
          display_name: '床面',
          attributes: { model: '图12', process: '双折边' }
        },
        order_required: String(counts[i])
      } satisfies TubeSourceRow;
      const piece = {
        ...parent,
        component_identity: `${id}-piece`,
        parent_component_identity: parent.component_identity,
        parent_name: '床面',
        part_name: '布面',
        unit: '片',
        pieces_per_part: 1,
        specification: '212.5×86CM'
      };
      return {
        ...sewingContext(`s${i}`),
        product_line_id: `p${i}`,
        quantity: String(counts[i]),
        screen_print_pieces: printing,
        craft_id: printing ? 'printing' : 'sewing-craft',
        rows: [
          {
            ...(printing ? piece : parent),
            fabric_plan_part_key: 'same-fabric-and-part',
            ...(printing && i === 1
              ? {
                  component_material_selection_snapshot: {
                    ...parent.component_material_selection_snapshot,
                    attributes: {
                      model: '图12',
                      process: '双折边',
                      size: piece.specification,
                      specification: piece.specification
                    }
                  }
                }
              : {})
          },
          ...(printing
            ? [
                {
                  ...piece,
                  part_name: '中贴',
                  specification: '68×23CM',
                  component_identity: `${id}-middle`,
                  fabric_plan_part_key: `${id}-middle-material`
                }
              ]
            : []),
          ...(printing && i === 3
            ? [
                {
                  ...piece,
                  component_identity: `${id}-wide`,
                  specification: '240×90CM',
                  fabric_plan_part_key: 'wide-piece'
                }
              ]
            : [])
        ],
        inputs: printing ? [] : [piece]
      };
    }
    routing.name = printing ? 'cut-piece-printing-new' : '';
    routing.query = printing ? { product_line_id: 'p0' } : { schedule_product_id: 's0', category: 'cutting' };
    const create = printing
      ? vi.spyOn(printApi, 'createPrintOrder').mockImplementation(async data => result(data))
      : vi.mocked(api.createTubeOrder);
    let finishLast!: () => void;
    const lastColor = new Promise<void>(resolve => {
      finishLast = resolve;
    });
    if (printing) {
      vi.spyOn(printApi, 'fetchPrintOptions').mockResolvedValue(config);
      vi.spyOn(printApi, 'fetchPrintSource').mockImplementation(async id => sourceFor(id));
    } else {
      vi.mocked(api.fetchTubeOptions).mockResolvedValue(config);
      vi.mocked(api.fetchTubeSource).mockImplementation(async p => {
        if (p.schedule_product_id === 's3') await lastColor;
        return sourceFor(p.schedule_product_id!);
      });
    }
    const wrapper = mount(OrderFormPage, {
      global: {
        plugins: [ElementPlus],
        stubs: {
          AppWindowDialog: {
            props: ['modelValue'],
            template: '<section v-if="modelValue"><slot/><slot name="footer"/></section>'
          }
        }
      }
    });
    try {
      await flushPromises();
      const vm = pageOf(wrapper);
      vm.returnDate = '2099-10-14';
      function tableCells(selector: string, expectedHeaders: string[]) {
        const table = wrapper.get(selector);
        const headers = table.findAll('thead th').map(th => th.text());
        expect(headers).toEqual(expectedHeaders);
        const cells = table.get('tbody tr').findAll('td');
        expect(cells).toHaveLength(headers.length);
        return (label: string) => cells[headers.indexOf(label)]!;
      }
      wrapper
        .get('label[title="产品"]')
        .getComponent(ElSelect)
        .vm.$emit(
          'update:modelValue',
          task.products.map(p => p.id)
        );
      await flushPromises();
      if (!printing) {
        expect(wrapper.get<HTMLInputElement>('#tube-items input[aria-label="床面加工单价"]').element.disabled).toBe(
          true
        );
        finishLast();
        await flushPromises();
      }
      if (printing) {
        const picker = wrapper.get('#tube-items [role="dialog"]');
        expect(picker.text()).toContain('4 份 BOM');
        expect(picker.findAll('[role="group"]')).toHaveLength(1);
        expect(picker.findAll('button[aria-pressed]')).toHaveLength(3);
        for (const color of colors) expect(picker.text()).not.toContain(color);
        expect(picker.get('button[aria-label="床面 · 布面 · 240×90CM"]').text()).toContain('1/4 份 BOM');
        await picker.get('button[aria-label="床面 · 中贴"]').trigger('click');
        await wrapper
          .findAll('button')
          .find(b => b.text() === '确定')!
          .trigger('click');
        const middles = wrapper.findAll('#tube-items tbody tr');
        expect(middles).toHaveLength(4);
        for (const [i, item] of middles.entries()) {
          expect(item.text()).toContain('中贴');
          expect(item.get('[aria-label^="产品颜色"]').attributes('aria-label')).toContain(`${colors[i]} ${counts[i]}`);
        }
        await wrapper
          .findAll('button')
          .find(b => b.text() === '选择裁片')!
          .trigger('click');
        await wrapper.get('button[aria-label="床面 · 中贴"]').trigger('click');
        await wrapper.get('button[aria-label="床面 · 布面 · 212.5×86CM"]').trigger('click');
        await wrapper
          .findAll('button')
          .find(b => b.text() === '确定')!
          .trigger('click');
      }
      const lines = wrapper.findAll('#tube-items tbody tr');
      expect(lines).toHaveLength(1);
      const line = lines[0]!;
      const editing = tableCells('#tube-items table', [
        '产品',
        '产品颜色',
        ...expected.partHeaders,
        '规格',
        '来源布料',
        '材质',
        '面料规格',
        '单位',
        ...expected.quantityHeaders,
        '加工厂',
        '预计回货日期',
        expected.priceHeader,
        '计划金额（元）'
      ]);
      for (const [label, values] of Object.entries({
        来源布料: ['平布', '里布'],
        材质: ['PVC', '涤纶'],
        面料规格: ['400×300D', '210D']
      })) {
        expect(
          editing(label)
            .findAll('.component-source-value')
            .map(item => item.text())
        ).toEqual(values);
      }
      expect(editing('产品').text()).toContain('XY-205');
      expect(editing('规格').text()).toBe(expected.specification);
      expect(editing('单位').text()).toBe(expected.unit);
      expect(line.text()).toContain('600');
      expect(line.text()).toContain('400×300D');
      expect(wrapper.get('.plan-title').text()).toContain('600 把');
      expect(wrapper.findAll('#tube-items th').filter(th => th.text().includes('颜色'))).toHaveLength(1);
      const badge = line.get('[aria-label^="产品颜色"]');
      expect(badge.text()).toMatch(/军绿色\s*\+3/);
      for (const [i, color] of colors.entries())
        expect(badge.attributes('aria-label')).toContain(`${color} ${counts[i]}`);
      line.getComponent(ElSelect).vm.$emit('update:modelValue', 'factory');
      await line.get('input[aria-label$="加工单价"]').setValue('0.8');
      if (!printing) {
        await line.get('button[aria-label="床面各色计划数量"]').trigger('click');
        const black = document.querySelector<HTMLInputElement>('input[aria-label="黑色计划数量"]')!;
        black.value = '145';
        black.dispatchEvent(new Event('input', { bubbles: true }));
        await flushPromises();
        expect(line.get('[aria-label^="产品颜色"]').attributes('aria-label')).toContain('黑色 145');
      }
      vm.checkDispatch();
      await flushPromises();
      expect(wrapper.findAll('.confirm-table tbody tr')).toHaveLength(1);
      const confirmed = tableCells('.confirm-table', [
        '产品',
        '产品颜色',
        ...expected.confirmPartHeaders,
        '加工厂',
        '预计回货日期',
        '计划数量',
        '加工单价'
      ]);
      expect(confirmed('产品颜色').get('[aria-label^="产品颜色"]').text()).toMatch(/军绿色\s*\+3/);
      expect(confirmed('计划数量').text()).toBe(expected.quantity);
      expect(confirmed('加工单价').text()).toBe(`0.8 元/${expected.unit}`);
      expect(editing('计划金额（元）').text()).toBe(expected.amount);
      await vm.save();
      expect(create.mock.calls[0]![0].products?.map(group => group.lines)).toEqual(
        counts.map((count, i) => [
          expect.objectContaining({
            component_identity: printing ? `p${i}-piece` : `s${i}-part`,
            quantity: String(!printing && i === 1 ? 145 : count),
            unit_price: '0.8',
            factory_id: 'factory',
            expected_return_date: '2099-10-14'
          })
        ])
      );
    } finally {
      routing.name = '';
      wrapper.unmount();
    }
  });

  it.each(['喷塑', '丝印'])('%s选任务不预选产品，手选后刷新只加载保留的产品，清空不重选', async entry => {
    const printing = entry === '丝印';
    routing.name = printing ? 'cut-piece-printing-new' : '';
    routing.query = {};
    const config = threeColorOptions();
    if (printing) {
      vi.spyOn(printApi, 'fetchPrintOptions').mockResolvedValue(config);
      vi.spyOn(printApi, 'fetchPrintSource').mockImplementation(async id => ({
        ...cuttingContext(),
        product_line_id: id,
        part_flow: true,
        screen_print_pieces: true,
        craft_id: 'printing'
      }));
    } else {
      vi.mocked(api.fetchTubeOptions).mockResolvedValue(config);
      vi.mocked(api.fetchTubeSource).mockImplementation(async params => ({
        ...structuredClone(context),
        schedule_product_id: params.schedule_product_id!
      }));
    }
    const target = document.body.appendChild(document.createElement('div'));
    const wrapper = mount(OrderFormPage, { attachTo: target, global: { plugins: [ElementPlus] } });
    const vm = pageOf(wrapper);
    try {
      await flushPromises();
      vm.requestChange('task', 'task');
      await flushPromises();
      const field = wrapper.get('label[title="产品"]').getComponent(ElSelect);
      const source = printing ? printApi.fetchPrintSource : api.fetchTubeSource;
      expect(field.props('modelValue')).toEqual([]);
      expect(source).not.toHaveBeenCalled();
      expect(wrapper.find('[aria-label="选择丝印裁片"]').exists()).toBe(false);
      const input = wrapper.get<HTMLInputElement>('input[aria-label="产品"]');
      const list = document.getElementById(input.attributes('aria-controls')!)!;
      for (const option of list.querySelectorAll<HTMLElement>('[role="option"]')) {
        expect(input.attributes('aria-expanded')).toBe('true');
        expect(document.activeElement).toBe(input.element);
        option.click();
        await flushPromises();
      }
      expect(field.props('modelValue')).toEqual(['product', 'navy', 'orange']);
      expect(source).toHaveBeenCalledTimes(3);
      if (printing) {
        expect(wrapper.get('[aria-label="选择丝印裁片"]').text()).toContain('已选 3 份 BOM');
        expect(wrapper.find('button[aria-pressed="true"]').exists()).toBe(false);
      }
      field.vm.$emit('update:modelValue', ['navy']);
      await flushPromises();
      await vm.refreshPlanSources();
      expect(field.props('modelValue')).toEqual(['navy']);
      expect(source).toHaveBeenCalledTimes(4);
      expect(vi.mocked(source).mock.calls[3]![0]).toEqual(
        printing ? 'navy' : expect.objectContaining({ schedule_product_id: 'schedule-navy' })
      );
      field.vm.$emit('update:modelValue', []);
      await flushPromises();
      expect(field.props('modelValue')).toEqual([]);
      expect(vm.rows).toHaveLength(0);
    } finally {
      routing.name = '';
      wrapper.unmount();
      target.remove();
    }
  });
  it('车缝回车选单后展开产品但不勾选，手选多款后选厂和回货日期跳过未勾选部位', async () => {
    routing.query = { category: 'cutting' };
    const config = threeColorOptions();
    config.tasks[0]!.products.push({
      ...config.tasks[0]!.products[0]!,
      id: 'planned',
      active_sewing_plan: { id: 'plan', order_number: 'WF-1' }
    });
    config.tasks.unshift({ ...config.tasks[0]!, id: 'other', task_number: 'SC-other' });
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(config);
    vi.mocked(api.fetchTubeSource).mockImplementation(async params => sewingContext(params.schedule_product_id!));
    const target = document.body.appendChild(document.createElement('div'));
    const wrapper = mount(OrderFormPage, { attachTo: target, global: { plugins: [ElementPlus] } });
    try {
      await flushPromises();
      const task = wrapper.get<HTMLInputElement>('input[aria-label="生产任务单"]');
      const product = wrapper.get<HTMLInputElement>('input[aria-label="产品"]');
      expect(document.activeElement).toBe(task.element);
      expect(task.attributes('aria-expanded')).toBe('true');
      await task.setValue('SC-missing');
      await task.trigger('keydown', { key: 'Enter', code: 'Enter' });
      expect(product.element.disabled).toBe(true);
      await task.setValue('SC-test');
      await task.trigger('keydown', { key: 'Enter', code: 'Enter' });
      await flushPromises();
      expect(wrapper.get('label[title="生产任务单"]').text()).toContain('SC-test');
      expect(document.activeElement).toBe(product.element);
      expect(product.attributes('aria-expanded')).toBe('true');
      const field = wrapper.get('label[title="产品"]').getComponent(ElSelect);
      expect(field.props('modelValue')).toEqual([]);
      expect(api.fetchTubeSource).not.toHaveBeenCalled();
      const list = document.getElementById(product.attributes('aria-controls')!)!;
      const choices = list.querySelectorAll<HTMLElement>('[role="option"]');
      expect(choices).toHaveLength(3);
      choices[0]!.click();
      await flushPromises();
      expect(field.props('modelValue')).toEqual(['product']);
      expect(api.fetchTubeSource).toHaveBeenCalledTimes(1);
      choices[1]!.click();
      await flushPromises();
      expect(field.props('modelValue')).toEqual(['product', 'navy']);
      expect(api.fetchTubeSource).toHaveBeenCalledTimes(2);
      expect(document.activeElement).toBe(product.element);
      await wrapper.get('.sewing-part-check').setValue(false);
      wrapper.get('label[title="统一加工厂"]').getComponent(ElSelect).vm.$emit('update:modelValue', 'factory');
      await flushPromises();
      const date = wrapper.get<HTMLInputElement>('input[aria-label="统一预计回货日期"]');
      expect(document.activeElement).toBe(date.element);
      expect(date.attributes('aria-expanded')).toBe('true');
      // 模拟键入后按回车确认，setValue 会在回车前额外触发 change。
      date.element.value = '2099-10-14';
      await date.trigger('input');
      await date.trigger('keydown', { key: 'Enter', code: 'Enter' });
      await flushPromises();
      expect(date.element.value).toBe('2099-10-14');
      expect(wrapper.findAll<HTMLInputElement>('.sewing-part-check').map(item => item.element.checked)).toEqual([
        false,
        true
      ]);
      expect(document.activeElement).toBe(wrapper.findAll('.line-price input')[1]!.element);
      expect(api.createTubeOrder).not.toHaveBeenCalled();
    } finally {
      wrapper.unmount();
      target.remove();
    }
  });
  it('车缝按部位一次排除或恢复所有颜色，保存只含选中的部位', async () => {
    const config = threeColorOptions();
    const products = config.tasks[0]!.products.slice(0, 2);
    config.tasks[0]!.products = products;
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(config);
    vi.mocked(api.fetchTubeSource).mockImplementation(async ({ schedule_product_id: id }) => {
      const source = sewingContext(id!);
      source.rows = ['床面', '外袋'].map(name => ({
        ...source.rows[0]!,
        part_name: name,
        component_identity: id + name,
        fabric_plan_part_key: name
      }));
      return source;
    });
    const { wrapper, vm } = await mountPage(true);
    try {
      wrapper
        .get('label[title="产品"]')
        .getComponent(ElSelect)
        .vm.$emit(
          'update:modelValue',
          products.map(p => p.id)
        );
      await flushPromises();
      wrapper.get('label[title="统一加工厂"]').getComponent(ElSelect).vm.$emit('update:modelValue', 'factory');
      const check = (part: string) => wrapper.get<HTMLInputElement>(`input[aria-label="选择${part}车缝"]`);
      expect(wrapper.findAll('#tube-items input[type="checkbox"]')).toHaveLength(2);
      expect(check('外袋').element.checked).toBe(true);
      await wrapper.get('input[aria-label="床面加工单价"]').setValue('0.85');
      await check('外袋').setValue(false);
      await check('床面').setValue(false);
      vm.checkDispatch();
      await flushPromises();
      expect(wrapper.find('.confirm-table').exists()).toBe(false);
      await check('床面').setValue(true);
      expect(check('外袋').element.checked).toBe(false);
      vm.checkDispatch();
      await flushPromises();
      expect(wrapper.findAll('.confirm-table tbody tr')).toHaveLength(1);
      expect(wrapper.get('.confirm-table').text()).toContain('20 个');
      await vm.save();
      expect(vi.mocked(api.createTubeOrder).mock.calls[0]![0].products?.map(p => p.lines)).toEqual(
        products.map(p => [
          expect.objectContaining({
            component_identity: `${p.schedule_product_id}床面`,
            quantity: '10',
            unit_price: '0.85'
          })
        ])
      );
    } finally {
      wrapper.unmount();
    }
  });

  it('车缝按部位、来源和材质选厂，规格和裁片不同仍按各色原行提交', async () => {
    const config = threeColorOptions();
    const products = config.tasks[0]!.products.slice(0, 2);
    config.tasks[0]!.products = products;
    const parts = ['椅面', '扶手', '外袋'];
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(config);
    vi.mocked(api.fetchTubeSource).mockImplementation(async ({ schedule_product_id: id }) => {
      const source = sewingContext(id!);
      const second = id === products[1]!.schedule_product_id;
      source.rows = parts.map(name => ({
        ...source.rows[0]!,
        part_name: name,
        component_identity: id + name,
        fabric_plan_part_key: `${id}-detail-${name}`,
        order_required: second ? '32' : '18',
        specification: second ? '大' : '小',
        component_source_materials: [
          {
            source_bom_line_id: `${id}-cloth`,
            name: '布料',
            material: 'PE',
            color: second ? '深灰' : '藏青',
            color_code: '',
            fabric_spec: second ? '210D' : '300D',
            width: '1.5',
            unit: '米'
          }
        ]
      }));
      return source;
    });
    const { wrapper, vm } = await mountPage(true);
    try {
      wrapper
        .get('label[title="产品"]')
        .getComponent(ElSelect)
        .vm.$emit(
          'update:modelValue',
          products.map(p => p.id)
        );
      await flushPromises();
      const rows = wrapper.findAll('#tube-items tbody tr');
      expect(rows).toHaveLength(3);
      for (const [index, item] of rows.entries()) {
        expect(item.get('.sewing-part-check').attributes('aria-label')).toBe(`选择${parts[index]}车缝`);
        // 三行的规格、面料规格都一样，合成一格写在第一行
        expect(item.text().includes('小 / 大')).toBe(index === 0);
        expect(item.text().includes('300D / 210D')).toBe(index === 0);
        item.getComponent(ElSelect).vm.$emit('update:modelValue', index === 2 ? 'second-factory' : 'factory');
        await item.get('input[aria-label$="加工单价"]').setValue('0.5');
      }
      vm.checkDispatch();
      await flushPromises();
      expect(wrapper.findAll('.confirm-table tbody tr')).toHaveLength(3);
      expect(wrapper.get('.confirm-table').text()).toContain('50 个');
      await vm.save();
      const payload = vi.mocked(api.createTubeOrder).mock.calls[0]![0];
      expect(payload.products?.map(p => p.lines)).toEqual(
        products.map((p, index) =>
          parts.map(name =>
            expect.objectContaining({
              component_identity: p.schedule_product_id + name,
              quantity: index ? '32' : '18',
              factory_id: name === '外袋' ? 'second-factory' : 'factory',
              unit_price: '0.5'
            })
          )
        )
      );
    } finally {
      wrapper.unmount();
    }
  });

  it('车缝按来源和材质配对，不串料，不合并不同工厂或有阻碍的行', () => {
    const groups = threeColorOptions()
      .tasks[0]!.products.slice(0, 2)
      .map(product => {
        const source = sewingContext(product.schedule_product_id!);
        const fabric = {
          source_bom_line_id: product.id,
          name: '布料',
          material: 'PE',
          color: '',
          color_code: '',
          fabric_spec: '300D',
          width: '1.5',
          unit: '米'
        };
        const entry: PlanEntry = {
          ...source.rows[0]!,
          fabric_plan_part_key: product.id,
          quantity: '10',
          component_source_materials: [fabric, { ...fabric, name: '里布', material: 'PVC' }],
          factoryId: 'factory',
          unitPrice: '0.8',
          priceUnit: 'PIECE',
          returnDate: null
        };
        return { id: product.id, product, rows: [entry], context: source, factories: source.factories };
      });
    const lines = () => groupFabricPlanRows(groups, '2099-10-14');
    const second = groups[1]!.rows[0]!;
    const sources = second.component_source_materials!;
    sources.reverse();
    expect(lines()).toHaveLength(1);
    sources[0]!.name = '网布';
    expect(lines()).toHaveLength(2);
    sources[0]!.name = '里布';
    sources[0]!.material = 'PE';
    expect(lines()).toHaveLength(2);
    sources[1]!.material = 'PVC';
    expect(lines()).toHaveLength(2);
    sources[0]!.material = 'PVC';
    sources[1]!.material = 'PE';
    second.factoryId = 'own';
    expect(lines()).toHaveLength(2);
    second.factoryId = 'factory';
    second.blockers = ['不可选'];
    expect(lines()).toHaveLength(2);
    second.blockers = [];
    expect(lines()).toHaveLength(1);
  });

  it('不同单价、日期或厂家保留原行，同一 BOM 内重复部位也不猜配', () => {
    const groups = threeColorOptions().tasks[0]!.products.map(product => {
      const source = sewingContext(product.schedule_product_id!);
      const entry: PlanEntry = {
        ...source.rows[0]!,
        fabric_plan_part_key: 'same-part',
        quantity: '10',
        factoryId: 'factory',
        unitPrice: '0.8',
        priceUnit: 'PIECE',
        returnDate: null
      };
      return { id: product.id, product, rows: [entry], context: source, factories: source.factories };
    });
    const lengths = () => groupFabricPlanRows(groups, '2099-10-14').map(line => line.members.length);
    expect(lengths()).toEqual([3]);
    const first = groups[0]!.rows[0]!;
    first.unitPrice = '0.80';
    expect(lengths()).toEqual([3]);
    first.factoryId = 'own';
    expect(lengths()).toEqual([1, 2]);
    first.factoryId = 'factory';
    first.returnDate = '2099-10-15';
    expect(lengths()).toEqual([1, 2]);
    first.returnDate = null;
    first.unitPrice = '1';
    expect(lengths()).toEqual([1, 2]);
    first.unitPrice = '0.8';
    groups[0]!.rows.push({ ...first, component_identity: 'other-component' });
    expect(lengths()).toEqual([1, 1, 1, 1]);
  });

  it('两款管材全部加载后才可填合计，保存时按各款需求分配一次', async () => {
    routing.query = { schedule_product_id: 'schedule-product' };
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(threeColorOptions());
    let loadSecond!: () => void;
    const waiting = new Promise<void>(resolve => {
      loadSecond = resolve;
    });
    vi.mocked(api.fetchTubeSource).mockImplementation(async params => {
      if (params.schedule_product_id === 'schedule-navy') await waiting;
      return {
        ...structuredClone(context),
        source_kind: 'METAL',
        schedule_product_id: params.schedule_product_id!,
        rows: [
          {
            ...row,
            component_identity: params.schedule_product_id!,
            powder_stock_key: 'same-pipe',
            order_required: '200',
            unit_area_sqm: '0.25'
          }
        ]
      };
    });
    const { wrapper, vm } = await mountPage(true);
    try {
      const singleHeaders = wrapper
        .get('#tube-items')
        .findAll('th')
        .map(th => th.text());
      wrapper.get('label[title="产品"]').getComponent(ElSelect).vm.$emit('update:modelValue', ['product', 'navy']);
      await flushPromises();
      const total = () => wrapper.get<HTMLInputElement>('input[aria-label="前腿管合计支数"]');
      expect(total().element.disabled).toBe(true);
      loadSecond();
      await flushPromises();
      expect(total().element.disabled).toBe(false);
      expect(total().element.value).toBe('400');
      const mergedTable = wrapper.get('.plan-panel .plan-table');
      expect(mergedTable.findAll('th').map(th => th.text())).toEqual(singleHeaders);
      const cells = () =>
        Object.fromEntries(
          mergedTable.findAll('tbody tr:first-child td').map((td, i) => [singleHeaders[i], td.text()])
        );
      expect(cells()).toMatchObject({
        部位: '前腿管',
        材质: 'Q195',
        规格: 'Φ22',
        原料颜色: '原料本色',
        '订单需求（支）': '400',
        '采购入库参考（支）': '6,000',
        喷塑颜色: '黑色'
      });
      await total().setValue('100');
      wrapper.get('label[title="统一加工厂"]').getComponent(ElSelect).vm.$emit('update:modelValue', 'factory');
      await wrapper.get('input[inputmode="decimal"]').setValue('2.50');
      expect(cells()).toMatchObject({ 喷塑面积: '25㎡', '计划金额（元）': '62.5' });
      vm.checkDispatch();
      await flushPromises();
      expect(wrapper.get('.confirm-table tbody').findAll('tr')).toHaveLength(1);
      expect(wrapper.get('.confirm-table').text()).toContain('62.5');
      await vm.save();
      expect(vi.mocked(api.createTubeOrder).mock.calls[0]![0].products?.map(p => p.lines[0]!.quantity)).toEqual([
        '50',
        '50'
      ]);
    } finally {
      wrapper.unmount();
    }
  });
  it.each([false, true])('单价回车跳过不可填写行，末行保留焦点，喷塑多产品合计表 %s', async multi => {
    routing.query = { schedule_product_id: 'schedule-product' };
    const config = threeColorOptions();
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(config);
    vi.mocked(api.fetchTubeSource).mockImplementation(async params => ({
      ...structuredClone(context),
      schedule_product_id: params.schedule_product_id!,
      per_line_sources: true,
      rows: ['前腿', '禁用', '后腿'].map(name => ({
        ...row,
        component_identity: name,
        part_name: name,
        powder_stock_key: name,
        blockers: name === '禁用' ? ['加工资料不完整'] : []
      }))
    }));
    const target = document.body.appendChild(document.createElement('div'));
    const wrapper = mount(OrderFormPage, { attachTo: target, global: { plugins: [ElementPlus] } });
    try {
      await flushPromises();
      if (multi) {
        wrapper.get('label[title="产品"]').getComponent(ElSelect).vm.$emit('update:modelValue', ['product', 'navy']);
        await flushPromises();
      }
      const table = multi ? wrapper.get('.plan-panel table') : wrapper.get('#tube-items table');
      const [first, blocked, last] = table.findAll<HTMLInputElement>('.line-price input');
      expect(blocked!.element.disabled).toBe(true);
      wrapper
        .get('label[title="统一预计回货日期"]')
        .getComponent({ name: 'ElDatePicker' })
        .vm.$emit('update:modelValue', '2099-10-14');
      await flushPromises();
      expect(document.activeElement).toBe(first!.element);
      await last!.setValue('0.50');
      first!.element.focus();
      await first!.setValue('0.20');
      await first!.trigger('keydown', { key: 'Enter' });
      expect(document.activeElement).toBe(last!.element);
      expect(last!.element.selectionEnd! - last!.element.selectionStart!).toBe(4);
      await last!.trigger('keydown', { key: 'Enter' });
      expect(document.activeElement).toBe(last!.element);
      expect(first!.element.value).toBe('0.20');
      expect(api.createTubeOrder).not.toHaveBeenCalled();
    } finally {
      wrapper.unmount();
      target.remove();
    }
  });
  it('喷塑两色同单按支与按面积分别验价，合计两色面积', async () => {
    routing.query = { schedule_product_id: 'schedule-product' };
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(threeColorOptions());
    vi.mocked(api.fetchTubeSource).mockImplementation(async source => {
      const first = source.schedule_product_id === 'schedule-product';
      return {
        ...structuredClone(context),
        schedule_product_id: source.schedule_product_id!,
        source_kind: 'METAL',
        rows: [
          {
            ...row,
            component_identity: first ? 'green-leg' : 'navy-leg',
            spray_color: first ? '绿纹' : '蓝纹',
            order_required: first ? '8' : '10',
            unit_area_sqm: first ? '0.30' : '0.15'
          }
        ]
      };
    });
    const wrapper = mount(OrderFormPage, {
      global: {
        plugins: [ElementPlus],
        stubs: {
          AppWindowDialog: { props: ['modelValue'], template: '<section v-if="modelValue"><slot/></section>' }
        }
      }
    });
    try {
      await flushPromises();
      wrapper.get('label[title="产品"]').getComponent(ElSelect).vm.$emit('update:modelValue', ['product', 'navy']);
      await flushPromises();
      const vm = pageOf(wrapper);
      vm.returnDate = '2099-10-14';
      wrapper.get('label[title="统一加工厂"]').getComponent(ElSelect).vm.$emit('update:modelValue', 'factory');
      const lines = wrapper.findAll('#tube-items tbody tr');
      expect(lines).toHaveLength(2);
      lines[0]!
        .findAllComponents(ElSelect)
        .find((option: VueWrapper) => option.element.querySelector('[aria-label="前腿管计价方式"]'))!
        .vm.$emit('update:modelValue', 'PIECE');
      for (const line of lines) await line.get('input[aria-label="前腿管加工单价"]').setValue('2.50');
      vm.checkDispatch();
      await flushPromises();
      expect(Number(vm.totalArea)).toBe(3.9);
      expect(wrapper.get('.confirm-table').text()).toContain('绿纹');
      expect(wrapper.get('.confirm-table').text()).toContain('蓝纹');
      await vm.save();
      expect(
        vi
          .mocked(api.createTubeOrder)
          .mock.calls[0]![0].products?.map(item => [
            item.schedule_product_id,
            item.lines[0]!.component_identity,
            item.lines[0]!.quantity,
            item.lines[0]!.price_unit
          ])
      ).toEqual([
        ['schedule-product', 'green-leg', '8', 'PIECE'],
        ['schedule-navy', 'navy-leg', '10', 'SQUARE_METER']
      ]);
    } finally {
      wrapper.unmount();
    }
  });
  it.each(['product_line_id', 'schedule_product_id'] as const)(
    '丝印按 %s 恢复已提交请求，按原内容核对',
    async field => {
      routing.name = 'cut-piece-printing-new';
      routing.query = {};
      const config = cuttingOptions();
      if (field === 'product_line_id') config.tasks[0]!.products[0]!.schedule_product_id = null;
      const frozen = {
        [field]: field === 'product_line_id' ? 'product' : 'schedule-product',
        client_request_id: 'print-retry',
        source_revision: 'print-version',
        source_kind: 'CUTTING',
        is_plan: true,
        craft_id: 'printing',
        zone_id: null,
        planned_dispatch_date: '2026-11-01',
        expected_return_date: '2026-11-02',
        remark: '',
        lines: [{ component_identity: 'front', factory_id: 'factory', quantity: '100', unit_price: '2' }]
      };
      localStorage.setItem(`${key}:cut-piece-printing`, JSON.stringify(frozen));
      vi.spyOn(printApi, 'fetchPrintOptions').mockResolvedValue(config);
      vi.spyOn(printApi, 'fetchPrintSource').mockResolvedValue(cuttingContext());
      vi.spyOn(printApi, 'findPrintOrder').mockRejectedValue(httpError(404));
      vi.spyOn(printApi, 'createPrintOrder').mockImplementation(async payload => result(payload));
      const { wrapper, vm } = await mountPage();
      try {
        expect(printApi.fetchPrintOptions).toHaveBeenCalledWith(false);
        expect(printApi.fetchPrintSource).toHaveBeenCalledWith('product', 'printing');
        expect(printApi.findPrintOrder).toHaveBeenCalledWith('print-retry');
        expect(vm.pending).toEqual(frozen);
        expect(vm.error).toContain('暂未查到这笔外发单');
        expect(printApi.createPrintOrder).not.toHaveBeenCalled();
        await vm.save();
        expect(printApi.createPrintOrder).toHaveBeenCalledExactlyOnceWith(frozen);
      } finally {
        routing.name = '';
        wrapper.unmount();
      }
    }
  );
  it('选本厂自动带回整部位数量，本厂记录单价不计入计划加工金额', async () => {
    const config = cuttingOptions();
    config.crafts = [{ id: 'sewing-craft', name: '车缝', outsourcing_code: 'SEWING' }];
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(config);
    vi.mocked(api.fetchTubeSource).mockResolvedValue({
      ...cuttingContext(),
      part_flow: true,
      sewing_inputs: true,
      source_kind: 'CUTTING',
      craft_id: 'sewing-craft',
      fees_deferred: false,
      internal_sewing_factory_id: 'own',
      factories: [
        { id: 'own', name: '本厂' },
        { id: 'factory', name: '外厂' }
      ],
      rows: [
        { ...row, part_name: '床面', order_required: '10', unit: '个' },
        { ...row, component_identity: 'bag', part_name: '外袋', order_required: '20', unit: '个' }
      ]
    });
    const { wrapper, vm } = await mountPage(true);
    try {
      vm.rows[0]!.quantity = '2';
      vm.rows[0]!.unitPrice = '9';
      vm.rows[1]!.factoryId = 'factory';
      vm.rows[1]!.unitPrice = '1.50';
      wrapper
        .findAllComponents(ElSelect)
        .find(select => select.attributes('aria-label') === '床面加工厂')!
        .vm.$emit('update:modelValue', 'own');
      await flushPromises();
      expect(vm.rows[0]!.quantity).toBe('10');
      expect(wrapper.get('input[aria-label="床面外发个数"]').attributes('disabled')).toBeDefined();
      expect(Number(vm.plannedAmount)).toBe(30);
      const bulk = wrapper
        .findAllComponents(ElSelect)
        .find(select => select.attributes('aria-label') === '统一加工厂')!;
      bulk.vm.$emit('update:modelValue', 'factory');
      const back = wrapper.get('input[aria-label="外袋外发个数"]');
      await back.setValue('0');
      const dates = wrapper.findAllComponents({ name: 'ElDatePicker' });
      const bagDate = dates.find(picker => picker.attributes('aria-label') === '外袋预计回货日期')!;
      bagDate.vm.$emit('update:modelValue', '2099-10-10');
      dates
        .find(picker => picker.attributes('aria-label') === '统一预计回货日期')!
        .vm.$emit('update:modelValue', '2099-10-23');
      bulk.vm.$emit('update:modelValue', 'own');
      expect(vm.rows.map(item => [item.quantity, item.factoryId])).toEqual([
        ['10', 'own'],
        ['0', '']
      ]);
      expect(Number(vm.plannedAmount)).toBe(0);
      await back.setValue('2');
      expect(vm.rows[1]).toMatchObject({ quantity: '20', factoryId: 'own' });
      expect(bagDate.props('modelValue')).toBe('2099-10-23');
    } finally {
      wrapper.unmount();
    }
  });
  it('新车缝主表和保存确认拆分多来源列，部位规格独立且单价计算和保存不变', async () => {
    routing.query.source_kind = 'CUTTING';
    const config = cuttingOptions();
    config.source_kinds = [{ value: 'CUTTING', label: '车间裁片直发' }];
    config.crafts = [{ id: 'sewing-craft', name: '车缝', outsourcing_code: 'SEWING' }];
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(config);
    vi.mocked(api.fetchTubeSource).mockResolvedValue({
      ...cuttingContext(),
      source_kind: 'CUTTING',
      part_flow: true,
      sewing_inputs: true,
      fees_deferred: false,
      craft_id: 'sewing-craft',
      craft_name: '车缝',
      zone_id: null,
      rows: [
        {
          ...row,
          part_name: '椅面',
          unit: '个',
          order_required: '10',
          material: '错误父材质',
          component_source_materials: [
            {
              source_bom_line_id: 'fabric',
              name: '面布',
              material: '涤纶',
              color: '蓝色',
              color_code: 'B1',
              fabric_spec: '600D',
              width: '150',
              unit: '米'
            },
            {
              source_bom_line_id: 'lining',
              name: '底布',
              material: '棉',
              color: '',
              color_code: '',
              fabric_spec: '300D',
              width: '140',
              unit: '米'
            }
          ]
        },
        { ...row, component_identity: 'bag', part_name: '外袋', unit: '件', order_required: '20' }
      ]
    });
    const { wrapper, vm } = await mountPage(true);
    try {
      vm.rows[0]!.quantity = '10';
      vm.rows[0]!.factoryId = 'factory';
      vm.rows[0]!.unitPrice = '1.20';
      vm.rows[1]!.quantity = '20';
      vm.rows[1]!.factoryId = 'factory';
      vm.rows[1]!.unitPrice = '2.50';
      await flushPromises();
      expect(wrapper.findAll('#tube-items th').map(item => item.text())).toContain('目标部位');
      expect(wrapper.findAll('#tube-items th').map(item => item.text())).not.toContain('加工单价（元/套）');
      expect(wrapper.get('.plan-footer').text()).toContain('10 个、20 件');
      expect(wrapper.findAll('#tube-items th').map(item => item.text())).toContain('部位单价');
      expect(wrapper.get('#tube-items').text()).toContain('元/个');
      expect(wrapper.get('#tube-items').text()).toContain('元/件');
      expect(wrapper.get('#tube-items').text()).not.toContain('错误父材质');
      expect(vm.plannedAmount).toBe('62.00');
      vm.checkDispatch();
      await flushPromises();
      for (const table of [wrapper.get('#tube-items table'), wrapper.get('.confirm-table table')]) {
        const headers = table.findAll('thead th').map(item => item.text());
        const cells = table.findAll('tbody tr')[0]!.findAll('td');
        for (const [label, values] of Object.entries({
          来源布料: ['面布', '底布'],
          材质: ['涤纶', '棉'],
          颜色: ['蓝色', '未记录'],
          面料规格: ['600D', '300D']
        })) {
          expect(headers.filter(value => value === label)).toHaveLength(1);
          expect(cells[headers.indexOf(label)]!.findAll('.component-source-value').map(item => item.text())).toEqual(
            values
          );
        }
        expect(cells[headers.indexOf('规格')]!.text()).toBe('Φ22');
        expect(cells[headers.indexOf('规格')]!.find('.component-source-value').exists()).toBe(false);
        const width = table
          .findAll('col')
          .reduce((sum, col) => sum + Number.parseFloat((col.element as HTMLTableColElement).style.width), 0);
        expect((table.element as HTMLTableElement).style.minWidth).toBe(`${width}px`);
        expect(table.element.parentElement!.classList.contains('plan-grid')).toBe(true);
      }
      expect(wrapper.get('.confirm-table').text()).not.toContain('错误父材质');
      expect(wrapper.findAll('.confirm-table tbody tr').map(line => line.text().includes('2099-10-14'))).toEqual([
        true,
        true
      ]);
      await vm.save();
      expect(api.createTubeOrder).toHaveBeenCalledWith(
        expect.objectContaining({
          source_kind: 'CUTTING',
          zone_id: null,
          lines: [
            {
              component_identity: 'front',
              quantity: '10',
              factory_id: 'factory',
              unit_price: '1.20',
              expected_return_date: '2099-10-14'
            },
            {
              component_identity: 'bag',
              quantity: '20',
              factory_id: 'factory',
              unit_price: '2.50',
              expected_return_date: '2099-10-14'
            }
          ]
        })
      );
    } finally {
      wrapper.unmount();
    }
  });
  it('裁片采购入库参考显示套数并悬浮说明面料换算，不改默认计划套数', async () => {
    const current = cuttingContext();
    current.rows[0]!.purchase_reference = {
      quantity: '1000',
      unit: '套',
      purchased_quantity: '500',
      purchase_unit: '米',
      conversion_note: '采购实际入库500米 ÷ BOM每成品0.5米 × 每成品1套 = 1000套。'
    };
    vi.mocked(api.fetchTubeSource).mockResolvedValue(current);
    const { wrapper, vm } = await mountPage();
    expect(wrapper.findAll('#tube-items th').map(item => item.text())).toContain('采购入库参考（套）');
    expect(wrapper.get('.purchase-reference').text()).toBe('1,000');
    expect(wrapper.get('.purchase-reference').attributes('title')).toContain('采购实际入库500米');
    expect(wrapper.find('.purchase-reference small').exists()).toBe(false);
    expect(vm.rows[0]!.quantity).toBe('2000');
    wrapper.unmount();
  });
  it.each(['600', '0', null])('裁片采购入库参考%s套不限制需求计划，数量可填写并超过参考保存', async quantity => {
    const current = cuttingContext();
    current.rows[0]!.purchase_reference!.quantity = quantity;
    vi.mocked(api.fetchTubeSource).mockResolvedValue(current);
    const { wrapper, vm } = await mountPage();
    expect(vm.rows[0]!.quantity).toBe('2000');
    const input = wrapper
      .findAllComponents({ name: 'ElInput' })
      .find(item => item.attributes('aria-label') === '座布外发套数')!;
    expect(input.props('disabled')).toBe(false);
    vm.rows[0]!.factoryId = 'factory';
    vm.rows[0]!.unitPrice = '0.15';
    vm.checkDispatch();
    expect(vm.dialog).toBe('confirm');
    input.vm.$emit('update:modelValue', '2500');
    await flushPromises();
    expect(vm.rows[0]!.quantity).toBe('2500');
    await vm.loadSource(true);
    expect(vm.rows[0]!.quantity).toBe('2500');
    await vm.save();
    expect(api.createTubeOrder).toHaveBeenCalledWith(
      expect.objectContaining({ lines: [expect.objectContaining({ quantity: '2500' })] })
    );
    expect(ElMessage.warning).not.toHaveBeenCalled();
    wrapper.unmount();
  });
  it('车缝表头保留任务、产品和发出日期，建单和保存确认只处理部位，无需填写任何辅料', async () => {
    localStorage.setItem(key, '管材页未确认记录');
    const current = cuttingContext();
    current.material_rows!.push({
      ...current.material_rows![0]!,
      bom_line_id: 'external',
      name: '外供织带',
      external_supply: true
    });
    vi.mocked(api.fetchTubeSource).mockResolvedValue(current);
    const { wrapper, vm } = await mountPage(true);
    expect(api.fetchTubeOptions).toHaveBeenCalledWith('cutting', true);
    expect(api.fetchTubeSource).toHaveBeenCalledWith({
      schedule_product_id: 'schedule-product',
      category: 'cutting',
      craft_id: 'sewing-craft',
      is_plan: true
    });
    expect(wrapper.get('h1').text()).toBe('新建车缝外发单');
    expect(wrapper.findAll('.source-fields > label').map(item => item.attributes('title'))).toEqual(planHeaderFields);
    expect(wrapper.find('#hardware-items').exists()).toBe(false);
    expect(wrapper.text()).not.toContain('辅料');
    expect(wrapper.text()).toContain('420×380');
    expect(wrapper.text()).not.toContain('切割长度 mm');
    vm.rows[0]!.quantity = '40';
    vm.rows[0]!.factoryId = 'factory';
    vm.rows[0]!.unitPrice = '0';
    vm.checkDispatch();
    await flushPromises();
    expect(vm.dialog).toBe('confirm');
    expect(wrapper.find('.confirm-material-table').exists()).toBe(false);
    await vm.save();
    const request = vi.mocked(api.createTubeOrder).mock.calls[0]![0];
    expect(request).toMatchObject({
      source_kind: 'SEWING',
      craft_id: 'sewing-craft',
      zone_id: null,
      lines: [{ component_identity: 'front', quantity: '40', factory_id: 'factory', unit_price: '0' }]
    });
    expect(request).not.toHaveProperty('materials');
    expect(request).not.toHaveProperty('material_source_revision');
    expect(localStorage.getItem(key)).toBe('管材页未确认记录');
    wrapper.unmount();
  });
  it('待发原总单请求回读时外供行不回填数量、厂家和库区，保留原编号核对', async () => {
    const current = cuttingContext();
    current.material_rows![0]!.external_supply = true;
    vi.mocked(api.fetchTubeSource).mockResolvedValue(current);
    const original = JSON.stringify({
      is_plan: true,
      client_request_id: 'pending-cutting',
      schedule_product_id: 'schedule-product',
      source_revision: 'revision',
      source_kind: 'SEWING',
      craft_id: 'embroidery',
      zone_id: null,
      planned_dispatch_date: '2026-10-01',
      expected_return_date: '2026-10-02',
      remark: '',
      lines: [{ component_identity: 'front', quantity: '1', factory_id: 'factory', unit_price: '0' }],
      material_source_revision: 'old-revision',
      materials: [{ bom_line_id: 'hardware', quantity: '2', factory_id: 'factory', zone_id: 'hardware-zone' }]
    });
    localStorage.setItem(`${key}:cutting`, original);
    const { wrapper, vm } = await mountPage(true);
    const materialLine = wrapper.get('#hardware-items tbody tr');
    expect(materialLine.text()).toContain('外供');
    expect(materialLine.find('input,select,textarea,el-input-stub,el-select-stub,[role="combobox"]').exists()).toBe(
      false
    );
    expect(vm.materialRows[0]).toMatchObject({ quantity: '', factoryId: '', zoneId: '' });
    expect(api.findTubeOrder).toHaveBeenCalledWith('pending-cutting');
    expect(api.createTubeOrder).not.toHaveBeenCalled();
    expect(localStorage.getItem(`${key}:cutting`)).toBe(original);
    wrapper.unmount();
  });
  it.each([true, false])('旧版独立裁片外发单只按原编号核对，不读取原库区、不重放，查到原单 %s', async found => {
    const payload: TubePendingOrderInput = {
      client_request_id: 'legacy-cutting',
      schedule_product_id: 'schedule-product',
      source_revision: 'revision',
      source_kind: 'PUBLIC_CUTTING',
      craft_id: 'embroidery',
      zone_id: 'semi-ready',
      planned_dispatch_date: '2026-10-01',
      expected_return_date: '2026-10-02',
      remark: '',
      lines: [{ component_identity: 'front', quantity: '1', factory_id: 'factory', unit_price: '0' }]
    };
    localStorage.setItem(`${key}:cutting`, JSON.stringify(payload));
    if (found) vi.mocked(api.findTubeOrder).mockResolvedValue(result(payload));
    const { wrapper, vm } = await mountPage();
    expect(api.findTubeOrder).toHaveBeenCalledExactlyOnceWith('legacy-cutting');
    expect(api.createTubeOrder).not.toHaveBeenCalled();
    expect(api.fetchTubeSource).not.toHaveBeenCalledWith(expect.objectContaining({ zone_id: expect.anything() }));
    expect(vm.pending).toBeNull();
    expect(localStorage.getItem(`${key}:cutting`)).toBeNull();
    if (found) {
      expect(ElMessage.success).toHaveBeenCalledWith(
        expect.objectContaining({ message: '已查到原裁片外发单 WF-real-response。' })
      );
      expect(routing.push).toHaveBeenCalledExactlyOnceWith({
        name: 'workshop-outsourcing-tube-detail',
        params: { id: 'saved-order' }
      });
      expect(api.fetchTubeOptions).not.toHaveBeenCalled();
      expect(api.fetchTubeSource).not.toHaveBeenCalled();
    } else {
      expect(ElMessage.warning).toHaveBeenCalledWith(
        expect.objectContaining({ message: expect.stringContaining('未查到旧裁片外发单') })
      );
      expect(api.fetchTubeSource).toHaveBeenLastCalledWith({
        schedule_product_id: 'schedule-product',
        category: 'cutting',
        craft_id: 'sewing-craft',
        is_plan: true
      });
    }
    wrapper.unmount();
  });
  it('车缝提交超时后按原编号恢复', async () => {
    vi.mocked(api.createTubeOrder).mockRejectedValue(new AxiosError('超时'));
    const { wrapper, vm } = await mountPage();
    fill(vm);
    await vm.save();
    const request = vi.mocked(api.createTubeOrder).mock.calls[0]![0];
    wrapper.unmount();
    const afterSubmit = cuttingOptions();
    afterSubmit.tasks[0]!.products[0]!.active_sewing_plan = { id: 'plan', order_number: 'WF-004' };
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(afterSubmit);
    const restored = await mountPage();
    expect(restored.vm.pending).toEqual(request);
    expect(api.fetchTubeOptions).toHaveBeenLastCalledWith('cutting', false);
    expect(
      restored.wrapper
        .findAllComponents(ElSelect)
        .find(item => item.attributes('aria-label') === '产品')!
        .props('modelValue')
    ).toBe('product');
    expect(api.findTubeOrder).toHaveBeenLastCalledWith(request.client_request_id);
    expect(api.createTubeOrder).toHaveBeenCalledTimes(1);
    restored.wrapper.unmount();
  });
  it('快速选三色后各自显示正确的 BOM，迟到的结果不会盖掉其他两色', async () => {
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(threeColorOptions());
    const resolvers = new Map<string, (value: TubeSourceContext) => void>();
    vi.mocked(api.fetchTubeSource).mockImplementation(
      params =>
        new Promise(resolve => {
          resolvers.set(params.schedule_product_id!, resolve);
        })
    );
    const { wrapper } = await mountPage(true);
    try {
      const select = wrapper.findAllComponents(ElSelect).find(item => item.attributes('aria-label') === '产品')!;
      expect(select.props('disabled')).toBe(false);
      select.vm.$emit('update:modelValue', ['product', 'navy']);
      await flushPromises();
      select.vm.$emit('update:modelValue', ['product', 'navy', 'orange']);
      await flushPromises();
      expect(select.props('modelValue')).toEqual(['product', 'navy', 'orange']);
      for (const color of [...sewingColors].reverse()) {
        const source = sewingContext(color.schedule_product_id);
        source.rows[0]!.part_name = `${color.id}座布`;
        resolvers.get(color.schedule_product_id)!(source);
        await flushPromises();
      }
      const rows = wrapper.findAll('#tube-items tbody tr');
      expect(rows).toHaveLength(3);
      for (const color of sewingColors) {
        const line = rows.find(item => item.text().includes(color.product_color_display));
        expect(line?.get('input[aria-label$="个数"]').attributes('aria-label')).toContain(`${color.id}座布`);
      }
    } finally {
      wrapper.unmount();
    }
  });
  it('三色同表逐行选择加工厂、填写数量单价，产品框只显示已选项数', async () => {
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(threeColorOptions());
    vi.mocked(api.fetchTubeSource).mockImplementation(async params => sewingContext(params.schedule_product_id!));
    const target = document.body.appendChild(document.createElement('div'));
    const wrapper = mount(OrderFormPage, {
      attachTo: target,
      global: {
        plugins: [ElementPlus],
        stubs: {
          AppWindowDialog: { props: ['modelValue'], template: '<section v-if="modelValue"><slot /></section>' }
        }
      }
    });
    try {
      await flushPromises();
      const firstFactory = wrapper.get('#tube-items tbody tr').findComponent(ElSelect);
      await firstFactory.get('.el-select__wrapper').trigger('click');
      const firstFactoryList = document.getElementById(
        firstFactory.get('input[role="combobox"]').attributes('aria-controls')!
      )!;
      expect(firstFactoryList.querySelector('[role="option"]')?.textContent?.trim()).toBe('本厂');
      await firstFactory.get('input[role="combobox"]').trigger('keydown', { code: 'Escape' });
      const defaultFactory = wrapper.get('.plan-defaults .el-select');
      await defaultFactory.get('.el-select__wrapper').trigger('click');
      const defaultOptions = document.getElementById(
        defaultFactory.get('input[role="combobox"]').attributes('aria-controls')!
      )!;
      const external = [...defaultOptions.querySelectorAll<HTMLElement>('[role="option"]')].find(
        el => el.textContent?.trim() === '外厂甲'
      )!;
      external.click();
      const date = wrapper.get<HTMLInputElement>('input[aria-label="统一预计回货日期"]');
      await date.setValue('2099-10-14');
      await date.trigger('keydown', { code: 'Enter', key: 'Enter' });
      await flushPromises();
      const field = wrapper.get('label[title="产品"]');
      expect(field.text()).toContain('暗军绿（5753C）');
      await field.get('.el-select__wrapper').trigger('click');
      const list = document.getElementById(field.get('input[role="combobox"]').attributes('aria-controls')!)!;
      for (const color of sewingColors.slice(1)) {
        const option = [...list.querySelectorAll<HTMLElement>('[role="option"]')].find(el =>
          el.textContent?.includes(color.product_color_display)
        )!;
        option.click();
        await flushPromises();
      }
      expect(field.get('.el-select__selection').text().trim()).toBe('已选 3 项');
      expect(wrapper.text()).not.toContain('本厂部位的单价仅作记录');
      expect(wrapper.find('[role="tablist"][aria-label="产品计划明细"]').exists()).toBe(false);
      const table = wrapper.findAll('#tube-items table');
      expect(table).toHaveLength(1);
      const rows = table[0]!.findAll('tbody tr');
      expect(rows).toHaveLength(3);
      const factoryNames = ['外厂甲', '本厂', '外厂乙'];
      const factoryIds = ['factory', 'own', 'second-factory'];
      for (const [i, color] of sewingColors.entries()) {
        const line = rows.find(item => item.text().includes(color.product_color_display))!;
        const factory = line.findComponent(ElSelect);
        expect(factory.props('modelValue')).toBe('factory');
        const rowDate = line.get<HTMLInputElement>('input[aria-label$="预计回货日期"]');
        expect(rowDate.element.value).toBe('2099-10-14');
        if (i === 1) {
          await rowDate.setValue('2099-10-16');
          await rowDate.trigger('keydown', { code: 'Enter', key: 'Enter' });
        }
        await factory.get('.el-select__wrapper').trigger('click');
        const choices = document.getElementById(factory.get('input[role="combobox"]').attributes('aria-controls')!)!;
        const entries = [...choices.querySelectorAll<HTMLElement>('[role="option"]')];
        expect(entries.map(option => option.textContent?.trim())).toEqual(['本厂', '外厂甲', '外厂乙']);
        entries.find(option => option.textContent?.trim() === factoryNames[i])!.click();
        await flushPromises();
        const quantity = line.get<HTMLInputElement>('input[aria-label$="个数"]');
        if (i === 1) {
          expect(quantity.element.disabled).toBe(true);
          expect(quantity.element.value).toBe('10');
        } else await quantity.setValue(String(4 + i));
        await line.get('input[aria-label$="加工单价"]').setValue(String(i + 1));
      }
      const vm = pageOf(wrapper);
      expect(wrapper.get('.plan-footer').text()).toContain('20 个');
      expect(vm.plannedAmount).toBe('22.00');
      vm.checkDispatch();
      await flushPromises();
      expect(wrapper.findAll('.confirm-table tbody tr')).toHaveLength(3);
      const dates = ['2099-10-14', '2099-10-16', '2099-10-14'];
      wrapper.findAll('.confirm-table tbody tr').forEach((line, i) => expect(line.text()).toContain(dates[i]));
      await vm.save();
      expect(api.createTubeOrder).toHaveBeenCalledTimes(1);
      expect(vi.mocked(api.createTubeOrder).mock.calls[0]![0].expected_return_date).toBe('2099-10-16');
      expect(vi.mocked(api.createTubeOrder).mock.calls[0]![0].products).toEqual(
        sewingColors.map((color, i) => ({
          schedule_product_id: color.schedule_product_id,
          source_revision: `revision-${color.schedule_product_id}`,
          source_kind: 'CUTTING',
          lines: [
            {
              component_identity: 'front',
              factory_id: factoryIds[i],
              quantity: i === 1 ? '10' : String(4 + i),
              unit_price: String(i + 1),
              expected_return_date: dates[i]
            }
          ]
        }))
      );
    } finally {
      wrapper.unmount();
      target.remove();
    }
  });
  it('个别颜色加载失败后刷新 BOM，已填写的其他颜色保持原值', async () => {
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(threeColorOptions());
    let failNavy = true;
    vi.mocked(api.fetchTubeSource).mockImplementation(async params => {
      if (params.schedule_product_id === 'schedule-navy' && failNavy) throw new Error('藏青资料加载失败');
      return sewingContext(params.schedule_product_id!);
    });
    const { wrapper, vm } = await mountPage(true);
    try {
      const select = wrapper.findAllComponents(ElSelect).find(item => item.attributes('aria-label') === '产品')!;
      select.vm.$emit(
        'update:modelValue',
        sewingColors.map(color => color.id)
      );
      await flushPromises();
      const green = wrapper.findAll('#tube-items tbody tr').find(line => line.text().includes('暗军绿（5753C）'))!;
      await green.get('input[aria-label$="个数"]').setValue('8');
      await green.get('input[aria-label$="加工单价"]').setValue('2.5');
      expect(wrapper.text()).toContain('藏青资料加载失败');
      await vm.save();
      expect(api.createTubeOrder).not.toHaveBeenCalled();
      failNavy = false;
      await wrapper.get('.plan-defaults el-button-stub').trigger('click');
      await flushPromises();
      const rows = wrapper.findAll('#tube-items tbody tr');
      expect(rows).toHaveLength(3);
      expect(rows.map(line => line.get<HTMLInputElement>('input[aria-label$="个数"]').element.value)).toEqual([
        '8',
        '10',
        '10'
      ]);
      expect(rows[0]!.get<HTMLInputElement>('input[aria-label$="加工单价"]').element.value).toBe('2.5');
      const requested = vi.mocked(api.fetchTubeSource).mock.calls.map(([params]) => params.schedule_product_id);
      expect(requested.filter(id => id === 'schedule-navy')).toHaveLength(2);
      expect(requested.filter(id => id === 'schedule-product')).toHaveLength(1);
    } finally {
      wrapper.unmount();
    }
  });
  it('裁片资料两个颜色首次加载失败时分别重试，旧草稿刷新出错也可单独恢复', async () => {
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(threeColorOptions());
    const failures = new Map([
      ['schedule-navy', 502],
      ['schedule-orange', 503]
    ]);
    const fetchSource = vi.mocked(api.fetchTubeSource).mockImplementation(async ({ schedule_product_id: id }) => {
      if (failures.has(id!)) throw gatewayFailure(failures.get(id!)!);
      return sewingContext(id!);
    });
    const wrapper = mount(OrderFormPage, { global: { plugins: [ElementPlus] } });
    try {
      await flushPromises();
      const select = wrapper.get('label[title="产品"]').getComponent(ElSelect);
      select.vm.$emit(
        'update:modelValue',
        sewingColors.map(color => color.id)
      );
      await flushPromises();
      const groups = () => wrapper.findAll('#tube-items tbody');
      const green = () => groups()[0]!.get<HTMLInputElement>('input[aria-label$="个数"]');
      await green().setValue('8');
      expect(groups().map(group => group.text().includes(temporarySourceMessage))).toEqual([false, true, true]);
      async function retry(index: number) {
        const color = sewingColors[index]!;
        failures.delete(color.schedule_product_id);
        fetchSource.mockClear();
        const retryButton = groups()
          [index]!.findAll('tr button')
          .find(button => button.text() === '重新加载')!;
        await retryButton.trigger('click');
        await flushPromises();
        expect(fetchSource).toHaveBeenCalledExactlyOnceWith(
          expect.objectContaining({ schedule_product_id: color.schedule_product_id })
        );
        expect(groups()[index]!.text()).not.toContain(temporarySourceMessage);
      }
      await retry(1);
      expect(groups()[2]!.text()).toContain(temporarySourceMessage);
      await retry(2);
      failures.set('schedule-product', 504);
      await wrapper
        .findAll('button')
        .find(button => button.text() === '刷新BOM')!
        .trigger('click');
      await flushPromises();
      expect(groups()[0]!.text()).toContain(temporarySourceMessage);
      await retry(0);
      expect(green().element.value).toBe('8');
      expect(api.fetchTubeOptions).toHaveBeenCalledTimes(1);
    } finally {
      wrapper.unmount();
    }
  });
  it.each(['ECONNABORTED', 'ERR_NETWORK'])('丝印裁片资料首次加载 %s 时原地重试，任务和产品不变', async code => {
    routing.name = 'cut-piece-printing-new';
    routing.query = { product_line_id: 'product' };
    const config = cuttingOptions();
    config.tasks[0]!.products[0]!.schedule_product_id = null;
    const fetchOptions = vi.spyOn(printApi, 'fetchPrintOptions').mockResolvedValue(config);
    const fetchSource = vi
      .spyOn(printApi, 'fetchPrintSource')
      .mockRejectedValueOnce(new AxiosError('请求失败', code))
      .mockResolvedValue({ ...cuttingContext(), screen_print_pieces: true, part_flow: true, craft_id: 'printing' });
    const wrapper = mount(OrderFormPage, { global: { plugins: [ElementPlus] } });
    try {
      await flushPromises();
      const selected = () =>
        ['生产任务单', '产品'].map(label =>
          wrapper.get(`label[title="${label}"]`).getComponent(ElSelect).props('modelValue')
        );
      expect(selected()).toEqual(['task', ['product']]);
      const empty = wrapper.get('#tube-items tbody tr');
      expect(empty.text()).toContain(temporarySourceMessage);
      await empty
        .findAll('button')
        .find(button => button.text() === '重新加载')!
        .trigger('click');
      await flushPromises();
      expect(fetchSource.mock.calls).toEqual([
        ['product', 'printing'],
        ['product', 'printing']
      ]);
      expect(fetchOptions).toHaveBeenCalledTimes(1);
      expect(selected()).toEqual(['task', ['product']]);
      expect(
        wrapper
          .get('#tube-items [role="dialog"]')
          .findAll('button[aria-pressed]')
          .some(tag => tag.text().includes('座布'))
      ).toBe(true);
      expect(wrapper.text()).not.toContain(temporarySourceMessage);
      expect(api.fetchTubeSource).not.toHaveBeenCalled();
    } finally {
      routing.name = '';
      wrapper.unmount();
    }
  });
  it('丝印刷新裁片资料遇到502时仍显示原勾选和单价，重试成功才可编辑和保存', async () => {
    routing.name = 'cut-piece-printing-new';
    routing.query = { product_line_id: 'product' };
    const config = cuttingOptions();
    config.tasks[0]!.products[0]!.schedule_product_id = null;
    vi.spyOn(printApi, 'fetchPrintOptions').mockResolvedValue(config);
    const fetchSource = vi.spyOn(printApi, 'fetchPrintSource').mockResolvedValue({
      ...cuttingContext(),
      screen_print_pieces: true,
      part_flow: true,
      craft_id: 'printing',
      fees_deferred: false
    });
    const create = vi.spyOn(printApi, 'createPrintOrder').mockImplementation(async payload => result(payload));
    const wrapper = mount(OrderFormPage, {
      global: {
        plugins: [ElementPlus],
        stubs: {
          AppWindowDialog: {
            props: ['modelValue'],
            template: '<section v-if="modelValue"><slot/><slot name="footer"/></section>'
          }
        }
      }
    });
    try {
      await flushPromises();
      const vm = pageOf(wrapper);
      const checkbox = () => wrapper.get<HTMLInputElement>('input[aria-label="选择座布丝印"]');
      const price = () => wrapper.get<HTMLInputElement>('input[aria-label="座布加工单价"]');
      const click = async (label: string) => {
        await wrapper
          .findAll('button')
          .find(button => button.text() === label)!
          .trigger('click');
        await flushPromises();
      };
      vm.returnDate = '2099-10-14';
      const picker = wrapper.get('#tube-items [role="dialog"]');
      await picker
        .findAll('button[aria-pressed]')
        .find(tag => tag.text().includes('座布'))!
        .trigger('click');
      await click('确定');
      vm.rows[0]!.factoryId = 'factory';
      await price().setValue('1.25');
      fetchSource.mockRejectedValueOnce(gatewayFailure(502));
      await click('刷新BOM');
      expect(wrapper.get('#tube-items').text()).toContain(temporarySourceMessage);
      expect(checkbox().element.checked).toBe(true);
      expect(checkbox().element.disabled).toBe(true);
      expect(price().element.value).toBe('1.25');
      expect(price().element.disabled).toBe(true);
      await click('保存丝印外发单');
      expect(vm.dialog).toBe('');
      await vm.save();
      expect(create).not.toHaveBeenCalled();
      await click('重新加载');
      expect(checkbox().element.checked).toBe(true);
      expect(checkbox().element.disabled).toBe(false);
      expect(price().element.value).toBe('1.25');
      expect(price().element.disabled).toBe(false);
      await click('保存丝印外发单');
      await click('确认保存');
      expect(create).toHaveBeenCalledExactlyOnceWith(
        expect.objectContaining({
          lines: [
            expect.objectContaining({
              component_identity: 'front',
              quantity: '2000',
              unit_price: '1.25',
              factory_id: 'factory'
            })
          ]
        })
      );
    } finally {
      routing.name = '';
      wrapper.unmount();
    }
  });
  it('裁片资料返回业务额度错误或成功响应缺料时原样说明', async () => {
    const issue = '座布缺少裁片，每套用量未配置';
    vi.mocked(api.fetchTubeSource)
      .mockRejectedValueOnce(
        Object.assign(new AxiosError('接口错误'), {
          response: { status: 400, data: { error: { message: '该颜色裁片额度不足' } } }
        })
      )
      .mockResolvedValue({ ...cuttingContext(), ready: false, rows: [], blockers: [issue] });
    const { wrapper, vm } = await mountPage();
    try {
      expect(wrapper.text()).toContain('该颜色裁片额度不足');
      expect(wrapper.text()).not.toContain(temporarySourceMessage);
      await vm.loadSource();
      expect(wrapper.text()).toContain(issue);
      expect(wrapper.text()).not.toContain(temporarySourceMessage);
    } finally {
      wrapper.unmount();
    }
  });
  it.each([400, 412])('单色草稿重试收到 %s 后加选第二色，原数量、单价和加工厂仍在原色行', async status => {
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(threeColorOptions());
    vi.mocked(api.fetchTubeSource).mockImplementation(async params => sewingContext(params.schedule_product_id!));
    const pending: TubePendingOrderInput = {
      is_plan: true,
      client_request_id: 'old-single-plan',
      craft_id: 'sewing-craft',
      schedule_product_id: 'schedule-product',
      source_revision: 'previous-revision',
      source_kind: 'CUTTING',
      zone_id: null,
      planned_dispatch_date: '2026-12-04',
      expected_return_date: '2026-12-08',
      remark: '',
      lines: [{ component_identity: 'front', factory_id: 'second-factory', quantity: '8', unit_price: '3.75' }]
    };
    localStorage.setItem(`${key}:cutting`, JSON.stringify(pending));
    vi.mocked(api.createTubeOrder).mockRejectedValueOnce(httpError(status));
    const { wrapper, vm } = await mountPage(true);
    try {
      expect(vm.pending).toEqual(pending);
      await vm.save();
      expect(api.createTubeOrder).toHaveBeenCalledExactlyOnceWith(pending);
      expect(vm.pending).toBeNull();
      const select = wrapper.findAllComponents(ElSelect).find(item => item.attributes('aria-label') === '产品')!;
      select.vm.$emit('update:modelValue', ['product', 'navy']);
      await flushPromises();
      const rows = wrapper.findAll('#tube-items tbody tr');
      expect(rows).toHaveLength(2);
      const values = rows.map(line => [
        line.get<HTMLInputElement>('input[aria-label$="个数"]').element.value,
        line.get<HTMLInputElement>('input[aria-label$="加工单价"]').element.value,
        line.findComponent(ElSelect).props('modelValue')
      ]);
      expect(rows[0]!.text()).toContain('暗军绿（5753C）');
      expect(rows[1]!.text()).toContain('藏青（534C）');
      expect(values).toEqual([
        ['8', '3.75', 'second-factory'],
        ['10', '', '']
      ]);
    } finally {
      wrapper.unmount();
    }
  });
  it('多色合单刷新后逐色恢复已填数量，按原请求重试', async () => {
    const config = cuttingOptions();
    const first = config.tasks[0]!.products[0]!;
    config.tasks[0]!.products.push({
      ...first,
      id: 'blue',
      schedule_product_id: 'blue-schedule',
      line_number: 2,
      product_color_display: '湖蓝'
    });
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(config);
    const group = (product: string, quantity: string, date?: string) => ({
      schedule_product_id: product,
      source_revision: 'revision',
      source_kind: 'CUTTING' as const,
      lines: [
        {
          component_identity: 'front',
          quantity,
          factory_id: 'factory',
          unit_price: '2',
          ...(date ? { expected_return_date: date } : {})
        }
      ]
    });
    const products = [group('schedule-product', '4', '2026-12-06'), group('blue-schedule', '7')];
    const pending = {
      ...products[0],
      products,
      is_plan: true,
      craft_id: 'sewing-craft',
      client_request_id: 'group-retry',
      zone_id: null,
      planned_dispatch_date: '2026-12-04',
      expected_return_date: '2026-12-08',
      remark: ''
    };
    localStorage.setItem(`${key}:cutting`, JSON.stringify(pending));
    const { wrapper, vm } = await mountPage(true);
    try {
      const quantities = wrapper
        .findAll('#tube-items tbody tr')
        .map(line => line.get<HTMLInputElement>('input[aria-label$="套数"]').element.value);
      expect(quantities).toEqual(['4', '7']);
      const dates = wrapper
        .findAllComponents({ name: 'ElDatePicker' })
        .filter(picker => picker.attributes('aria-label') === '座布预计回货日期');
      expect(dates.map(picker => picker.props('modelValue'))).toEqual(['2026-12-06', '2026-12-08']);
      expect(api.createTubeOrder).not.toHaveBeenCalled();
      await vm.save();
      expect(api.createTubeOrder).toHaveBeenCalledExactlyOnceWith(pending);
    } finally {
      wrapper.unmount();
    }
  });
  it('车缝未关联加工厂时显示提示并阻止提交', async () => {
    vi.mocked(api.fetchTubeSource).mockResolvedValue({ ...cuttingContext(), factories: [] });
    const { wrapper, vm } = await mountPage();
    const factory = wrapper
      .findAllComponents(ElSelect)
      .find(select => select.attributes('aria-label') === '座布加工厂')!;
    expect(factory.props('noDataText')).toContain('请先添加加工厂并关联该工艺');
    vm.rows[0]!.quantity = '1';
    vm.rows[0]!.unitPrice = '0';
    await vm.save();
    expect(api.createTubeOrder).not.toHaveBeenCalled();
    expect(ElMessage.warning).toHaveBeenCalledWith(expect.objectContaining({ message: '座布：请选择一家加工厂。' }));
    wrapper.unmount();
  });
  it.each(['PUBLIC_CUTTING', 'SEWING'])('旧链接含来源 %s 和其他工艺时仍按车缝建单', async source => {
    routing.query.source_kind = source;
    routing.query.craft_id = 'printing';
    const { wrapper, vm } = await mountPage();
    expect(api.fetchTubeSource).toHaveBeenLastCalledWith({
      schedule_product_id: 'schedule-product',
      category: 'cutting',
      craft_id: 'sewing-craft',
      is_plan: true
    });
    expect(wrapper.find('[aria-label="外发工艺"]').exists()).toBe(false);
    fill(vm);
    await vm.save();
    expect(api.createTubeOrder).toHaveBeenCalledWith(
      expect.objectContaining({ craft_id: 'sewing-craft', zone_id: null })
    );
    wrapper.unmount();
  });
  it('计划套数须为非负整数，正数量单价不能为空', async () => {
    const { wrapper, vm } = await mountPage();
    vm.rows[0]!.factoryId = 'factory';
    vm.rows[0]!.unitPrice = '1';
    for (const quantity of ['1.5', '-1']) {
      vm.rows[0]!.quantity = quantity;
      await vm.save();
    }
    expect(api.createTubeOrder).not.toHaveBeenCalled();
    vm.rows[0]!.quantity = '1';
    vm.rows[0]!.unitPrice = '';
    await vm.save();
    expect(api.createTubeOrder).not.toHaveBeenCalled();
    wrapper.unmount();
  });
  it('车缝计划可超过当前库存与BOM数量', async () => {
    const current = cuttingContext();
    current.rows[0]!.max_quantity = '0';
    vi.mocked(api.fetchTubeSource).mockResolvedValue(current);
    const { wrapper, vm } = await mountPage();
    vm.rows[0]!.quantity = '2500';
    vm.rows[0]!.factoryId = 'factory';
    vm.rows[0]!.unitPrice = '1';
    await vm.save();
    expect(api.createTubeOrder).toHaveBeenCalledWith(
      expect.objectContaining({ is_plan: true, lines: [expect.objectContaining({ quantity: '2500' })] })
    );
    wrapper.unmount();
  });
  it('车缝入口只能选择有车缝工艺的产品和任务', async () => {
    const config = cuttingOptions();
    const task = config.tasks[0]!;
    task.products.push({ ...task.products[0]!, id: 'not-sewing', craft_ids: ['embroidery'] });
    config.tasks.push({ ...task, id: 'other-task', products: [task.products[1]!] });
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(config);
    const wrapper = shallowMount(OrderFormPage, {
      global: { plugins: [ElementPlus], renderStubDefaultSlot: true, stubs: pageParts }
    });
    await flushPromises();
    const values = (label: string) =>
      wrapper
        .findAllComponents(ElSelect)
        .find(select => select.attributes('aria-label') === label)!
        .findAll('el-option-stub')
        .map(option => option.attributes('value'));
    expect(values('生产任务单')).toEqual(['task']);
    expect(values('产品')).toEqual(['product']);
    wrapper.unmount();
  });
  it('车缝剔除已安排的颜色及任务，剩余一个颜色也等手选后才加载', async () => {
    const config = cuttingOptions();
    const task = config.tasks[0]!;
    const product = task.products[0]!;
    task.products = [
      { ...product, active_sewing_plan: { id: 'plan', order_number: 'WF-004' } },
      {
        ...product,
        id: 'hidden',
        schedule_product_id: 'hidden-schedule',
        line_number: 2,
        active_sewing_plan: { id: null, order_number: null }
      },
      {
        ...product,
        id: 'available',
        schedule_product_id: 'available-schedule',
        line_number: 3,
        active_sewing_plan: null
      }
    ];
    config.tasks.push({ ...task, id: 'planned-task', products: task.products.slice(0, 2) });
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(config);
    const wrapper = shallowMount(OrderFormPage, {
      global: { plugins: [ElementPlus], renderStubDefaultSlot: true, stubs: pageParts }
    });
    try {
      await flushPromises();
      const tasks = wrapper.findAllComponents(ElSelect).find(item => item.attributes('aria-label') === '生产任务单')!;
      expect(tasks.findAllComponents({ name: 'ElOption' }).map(option => option.props('value'))).toEqual(['task']);
      expect(api.fetchTubeSource).not.toHaveBeenCalled();
      tasks.vm.$emit('update:modelValue', 'task');
      await flushPromises();
      const select = wrapper.findAllComponents(ElSelect).find(item => item.attributes('aria-label') === '产品')!;
      expect(select.props('modelValue')).toEqual([]);
      const choices = select.findAllComponents({ name: 'ElOption' });
      expect(choices.map(option => option.props('value'))).toEqual(['available']);
      expect(api.fetchTubeSource).not.toHaveBeenCalled();
      select.vm.$emit('update:modelValue', ['available']);
      await flushPromises();
      expect(select.props('modelValue')).toEqual(['available']);
      expect(api.fetchTubeSource).toHaveBeenCalledTimes(1);
      expect(api.fetchTubeSource).toHaveBeenCalledWith(
        expect.objectContaining({ schedule_product_id: 'available-schedule' })
      );
    } finally {
      wrapper.unmount();
    }
  });
  it.each(['车缝', '丝印', '管材'])('%s下拉可按成品色、色号和编码搜索并查看规格材质，底栏填写整单备注', async entry => {
    const config = cuttingOptions();
    const task = config.tasks[0]!;
    const chair = {
      ...task.products[0]!,
      product_name: '空心椅',
      product_number: '',
      color: '',
      specification_display: '50×50'
    };
    const blue = {
      ...chair,
      product_color_display: '湖蓝（7716C）',
      product_number: 'CP-042',
      line_number: 4,
      specification_display: '',
      specification: '70×70',
      material: '尼龙'
    };
    const blueLabel = '空心椅 · 湖蓝（7716C） · CP-042';
    const red = { ...chair, product_color_display: '橘红（7597C）' };
    task.products = [
      blue,
      { ...red, id: 'wide', schedule_product_id: 'red-schedule', line_number: 2, specification_display: '60×60' },
      { ...red, id: 'small', schedule_product_id: 'small-schedule', line_number: 3 },
      { ...red, id: 'same-small', schedule_product_id: 'same-small-schedule', line_number: 8 }
    ];
    if (entry === '丝印') {
      for (const item of task.products) item.schedule_product_id = null;
      routing.name = 'cut-piece-printing-new';
      routing.query = { product_line_id: 'wide' };
      vi.spyOn(printApi, 'fetchPrintOptions').mockResolvedValue(config);
      vi.spyOn(printApi, 'fetchPrintSource').mockResolvedValue({
        ...cuttingContext(),
        source_kind: 'CUTTING',
        part_flow: true,
        screen_print_pieces: true,
        craft_id: 'printing',
        material_rows: []
      });
    } else {
      routing.query = { schedule_product_id: 'red-schedule' };
      if (entry === '车缝') routing.query.category = 'cutting';
      else vi.mocked(api.fetchTubeSource).mockResolvedValue(structuredClone(context));
      vi.mocked(api.fetchTubeOptions).mockResolvedValue(config);
    }
    const target = document.body.appendChild(document.createElement('div'));
    const wrapper = mount(OrderFormPage, {
      attachTo: target,
      global: {
        plugins: [ElementPlus],
        stubs: {
          AppWindowDialog: { props: ['modelValue'], template: '<section v-if="modelValue"><slot /></section>' }
        }
      }
    });
    try {
      await flushPromises();
      const toolbar = wrapper.get('.plan-defaults');
      expect(toolbar.find('[aria-label="统一加工厂"]').exists()).toBe(true);
      expect(toolbar.find('[aria-label="统一预计回货日期"]').exists()).toBe(true);
      expect(toolbar.findAll('button').map(button => button.text())).toEqual(
        entry === '丝印' ? ['选择裁片', '刷新BOM'] : ['刷新BOM']
      );
      const field = wrapper.get('label[title="产品"]');
      await field.get('.el-select__wrapper').trigger('click');
      const input = field.get('input[role="combobox"]');
      const list = document.getElementById(input.attributes('aria-controls')!)!;
      const visibleOptions = () =>
        [...list.querySelectorAll<HTMLElement>('[role="option"]')].filter(el => el.style.display !== 'none');
      const duplicateLabel = '空心椅 · 橘红（7597C） · 50×50';
      const labels = [blueLabel, '空心椅 · 橘红（7597C） · 60×60', duplicateLabel, duplicateLabel];
      const choices = visibleOptions();
      expect(choices).toHaveLength(task.products.length);
      for (const [i, item] of task.products.entries()) {
        const text = choices[i]!.textContent!;
        expect(choices[i]!.firstElementChild?.textContent).toBe(labels[i]);
        expect(text).not.toMatch(/第\s*\d+\s*行/);
        expect(text).toContain(item.specification_display || item.specification);
        expect(text).toContain(item.material);
        expect(text).not.toContain('Q195');
      }
      for (const query of ['湖蓝', '7716C', 'CP-042']) {
        await input.setValue('');
        await vi.waitFor(() => expect(visibleOptions()).toHaveLength(4));
        await input.setValue(query);
        await vi.waitFor(() => expect(visibleOptions()).toEqual([choices[0]]));
      }
      await input.setValue('');
      await vi.waitFor(() => expect(visibleOptions()).toHaveLength(4));
      const select = field.findComponent(ElSelect);
      async function pick(index: number) {
        if (input.attributes('aria-expanded') !== 'true') await field.get('.el-select__wrapper').trigger('click');
        choices[index]!.click();
        await flushPromises();
      }
      for (const [i, item] of task.products.slice(2).entries()) {
        await pick(i + 2);
        expect(select.props('modelValue')).toContain(item.id);
      }
      expect(select.props('modelValue')).toEqual(['wide', 'small', 'same-small']);
      await pick(2);
      await pick(3);
      const firstColor = pageOf(wrapper);
      fill(firstColor);
      firstColor.rows[0]!.quantity = entry === '丝印' ? firstColor.rows[0]!.order_required : '40';
      await pick(0);
      expect(field.text()).toContain('已选 2 项');
      if (entry === '丝印') {
        expect(wrapper.get('#tube-items').text()).toContain('橘红（7597C）');
        expect(wrapper.get('#tube-items').text()).not.toContain('湖蓝（7716C）');
      } else expect(wrapper.get('#tube-items').text()).toContain('湖蓝（7716C）');
      expect(wrapper.find('.product-overview').exists()).toBe(false);
      const footer = wrapper.get('.plan-footer');
      const remark = footer.get('textarea');
      expect(remark.attributes('maxlength')).toBe('2000');
      expect(footer.findAll('.planned-amount, textarea, button').map(item => item.element.tagName)).toEqual([
        'SPAN',
        'TEXTAREA',
        'BUTTON',
        'BUTTON',
        'BUTTON'
      ]);
      await remark.setValue('分批交接');
      const vm = pageOf(wrapper);
      vm.returnDate = '2099-10-14';
      fill(vm);
      if (entry === '丝印') vm.rows[0]!.quantity = vm.rows[0]!.order_required;
      vm.checkDispatch();
      await flushPromises();
      expect(wrapper.get('.confirm-facts').text()).toContain(blueLabel);
      expect(api.createTubeOrder).not.toHaveBeenCalled();
      if (entry === '车缝') {
        expect(wrapper.get('.confirm-table').text()).toContain('橘红（7597C）');
        await vm.save();
        expect(api.createTubeOrder).toHaveBeenCalledTimes(1);
        const submitted = vi.mocked(api.createTubeOrder).mock.calls[0]![0];
        expect(submitted.remark).toBe('分批交接');
        expect(submitted.products?.map(item => [item.schedule_product_id, item.lines[0]!.quantity])).toEqual([
          ['red-schedule', '40'],
          ['schedule-product', '600']
        ]);
      }
    } finally {
      routing.name = '';
      wrapper.unmount();
      target.remove();
    }
  });
});
