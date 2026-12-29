import { proxyRefs } from 'vue';
import { flushPromises, shallowMount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { AxiosError } from 'axios';
import type {
  TubeOptions,
  TubeOrderResult,
  TubePendingOrderInput,
  TubeSourceContext,
  TubeSourceRow
} from '@/types/tubeOutsourcing';
import OrderFormPage from './index.vue';
import type { TubeOrderForm } from './use-tube-order-form';

export const key = 'tube-outsourcing-pending:v1:7';
export const planHeaderFields = ['生产任务单', '产品', '计划发出日期'];
export const productDisplay = {
  specification: '47*55*79 红色 PE',
  specification_display: '47*55*79',
  material: 'PE',
  image_file_id: 'product-image',
  image_url: '/api/v1/tube-outsourcing-orders/product-images/schedule-product/product-image/'
};
export const options: TubeOptions = {
  tasks: [
    {
      id: 'task',
      task_number: 'SC-test',
      order_number: 'DD-test',
      products: [
        {
          id: 'product',
          line_number: 1,
          product_color_display: '黑色',
          schedule_product_id: 'schedule-product',
          schedule_number: 'PC-test',
          product_number: 'CP-test',
          item_number: 'HT-test',
          product_name: '测试椅',
          quantity: '1000',
          unit: '把',
          color: '黑色',
          ...productDisplay
        }
      ]
    }
  ],
  factories: [
    { id: 'factory', name: '测试加工厂' },
    { id: 'hardware-factory', name: '五金加工厂' }
  ],
  zones: [
    { id: 'zone', name: 'A区', warehouse_id: 'warehouse', warehouse_name: '材料仓', warehouse_type: 'MATERIAL' },
    { id: 'zone-other', name: 'B区', warehouse_id: 'other', warehouse_name: '另一材料仓', warehouse_type: 'MATERIAL' },
    {
      id: 'semi-empty',
      name: '无库存区',
      warehouse_id: 'semi-warehouse',
      warehouse_name: '半成品仓',
      warehouse_type: 'SEMI_FINISHED'
    },
    {
      id: 'semi-ready',
      name: '有库存区',
      warehouse_id: 'semi-warehouse-2',
      warehouse_name: '半成品备用仓',
      warehouse_type: 'SEMI_FINISHED'
    }
  ],
  source_kinds: [
    { value: 'RAW_PIPE', label: '公共原管材' },
    { value: 'PUBLIC_SEMI', label: '公共未喷塑半成品' },
    { value: 'METAL', label: '厂内已加工件' }
  ]
};
export const row: TubeSourceRow = {
  component_identity: 'front',
  bom_line_id: 'bom-front',
  part_name: '前腿管',
  material: 'Q195',
  specification: 'Φ22',
  thickness: '0.8',
  cutting_length_mm: '650',
  raw_color: '原料本色',
  spray_color: '黑色',
  unit_area_sqm: '0.1250',
  order_required: '2000',
  stock_quantity: '200',
  stock_unit: '根',
  max_quantity: '1200',
  pieces_per_bar: '6',
  raw_bar_length_m: '3.95',
  blockers: [],
  purchase_reference: {
    quantity: '3000',
    unit: '支',
    purchased_quantity: '500',
    purchase_unit: '根',
    conversion_note: '采购实际入库500根 × BOM每根6支 = 3000支。'
  }
};
export const context: TubeSourceContext = {
  source_revision: 'revision-1',
  source_kind: 'RAW_PIPE',
  schedule_product_id: 'schedule-product',
  product_line_id: 'product',
  task_id: 'task',
  task_number: 'SC-test',
  order_number: 'DD-test',
  schedule_number: 'PC-test',
  product_number: 'CP-test',
  item_number: 'HT-test',
  product_name: '测试椅',
  quantity: '1000',
  unit: '把',
  color: '黑色',
  ...productDisplay,
  craft_name: '喷塑',
  zone_id: 'zone',
  ready: true,
  blockers: [],
  tasks: options.tasks,
  factories: options.factories,
  zones: options.zones,
  rows: [row]
};
export const hardware = {
  bom_line_id: 'hardware',
  material_number: 'WJ-test',
  name: '铁垫片',
  specification: 'M8',
  material: '铁',
  color: '黑色',
  unit: 'kg',
  required_quantity: '50',
  order_remaining: '30',
  available_stock: '20',
  max_quantity: '20',
  blockers: [],
  zones: [
    {
      zone_id: 'hardware-zone',
      zone_name: '五金区',
      warehouse_id: 'hardware-warehouse',
      warehouse_name: '五金仓',
      available_quantity: '20'
    }
  ]
};
export const result = (payload: TubePendingOrderInput): TubeOrderResult => ({
  ...payload,
  schedule_product_id: payload.schedule_product_id ?? null,
  id: 'saved-order',
  order_number: 'WF-real-response',
  status: 'PENDING_DISPATCH',
  version: 1,
  etag: 'saved',
  created: true,
  product_line_id: 'product',
  total_quantity: '600',
  total_stock_quantity: '100',
  total_meters: '395.00',
  total_area_sqm: '75.0000',
  planned_amount: '11.25'
});
export const httpError = (status: number) =>
  Object.assign(new AxiosError('接口错误'), { response: { status, data: { error: { message: `状态 ${status}` } } } });
export interface ViewModel {
  rows: Array<
    TubeSourceRow & { quantity: string; factoryId: string; priceUnit: 'PIECE' | 'SQUARE_METER'; unitPrice: string }
  >;
  returnDate: string;
  dialog: string;
  pending: TubePendingOrderInput | null;
  error: string;
  context: TubeSourceContext | null;
  materialRows: Array<typeof hardware & { quantity: string; factoryId: string; zoneId: string }>;
  plannedAmount: string | null;
  totalArea: string | null;
  checkDispatch: () => void;
  save: () => Promise<void>;
  loadSource: (preserve?: boolean) => Promise<void>;
  refreshPlanSources: () => Promise<void>;
  requestChange: (kind: string, value: string) => void;
  applyChange: () => Promise<void>;
}
/** 取出页面状态，ref 已展开，可以直接读写 */
export function pageOf(wrapper: VueWrapper) {
  const { page } = wrapper.vm as unknown as { page: TubeOrderForm };
  return proxyRefs(page) as unknown as ViewModel;
}
/** shallowMount 时保留本页自己的内容块，只桩掉共用弹窗和 Element Plus */
export const pageParts = Object.fromEntries(
  [
    'DetailHeader',
    'FormActions',
    'FactList',
    'TitleCell',
    'SourceFields',
    'PlanToolbar',
    'PlanTable',
    'PlanGrid',
    'PlanCell',
    'MergedCell',
    'PlanEditor',
    'ProductCell',
    'PowderTable',
    'MaterialTable',
    'PlanFooter',
    'ChangeDialogs',
    'ConfirmDialog',
    'ConfirmGroups',
    'ConfirmLines',
    'ConfirmPowder'
  ].map(name => [name, false])
);
export async function mountPage(renderInputs = false) {
  const wrapper = shallowMount(OrderFormPage, {
    global: {
      plugins: [ElementPlus],
      stubs: renderInputs
        ? {
            ...pageParts,
            ElInput: false,
            ComponentSourceMaterials: false,
            ProcessingMaterialDetails: false,
            CutPiecePicker: false,
            AppWindowDialog: { props: ['modelValue'], template: '<section v-if="modelValue"><slot /></section>' }
          }
        : pageParts
    }
  });
  await flushPromises();
  const vm = pageOf(wrapper);
  if (!vm.pending) vm.returnDate = '2099-10-14';
  return { wrapper, vm };
}
export function fill(vm: ViewModel) {
  vm.rows[0]!.quantity = '600';
  vm.rows[0]!.factoryId = 'factory';
  vm.rows[0]!.unitPrice = '0.15';
}

export const temporarySourceMessage = '裁片资料暂时无法读取，请稍后重试';
export const gatewayFailure = (status: number) =>
  Object.assign(new AxiosError('网关错误'), {
    response: { status, data: status === 503 ? { detail: 'Service Unavailable' } : '<html>Bad Gateway</html>' }
  });
export const cuttingCrafts: NonNullable<TubeOptions['crafts']> = [
  { id: 'embroidery', name: '刺绣', outsourcing_code: 'EMBROIDERY' },
  { id: 'printing', name: '丝印', outsourcing_code: 'SCREEN_PRINTING' },
  { id: 'cutting-craft', name: '裁剪', outsourcing_code: 'CUTTING' },
  { id: 'sewing-craft', name: '车缝', outsourcing_code: 'SEWING' }
];
export const cuttingOptions = (): TubeOptions => ({
  ...structuredClone(options),
  crafts: structuredClone(cuttingCrafts),
  tasks: options.tasks.map(task => ({
    ...task,
    products: task.products.map(product => ({ ...product, craft_ids: cuttingCrafts.map(craft => craft.id) }))
  })),
  source_kinds: [
    { value: 'PUBLIC_CUTTING', label: '已入库裁片半成品' },
    { value: 'SEWING', label: '车缝完成未入库直发' }
  ]
});
export const cuttingContext = (): TubeSourceContext => ({
  ...structuredClone(context),
  source_kind: 'SEWING',
  category: 'cutting',
  craft_id: 'sewing-craft',
  craft_name: '车缝',
  rows: [
    {
      ...row,
      part_name: '座布',
      fabric_material: '涤纶',
      specification: '420×380',
      fabric_specification: '600D',
      fabric_color: '蓝色',
      pieces_per_set: '2',
      completed_craft_name: '车缝完成',
      pieces_per_bar: null,
      raw_bar_length_m: null,
      stock_unit: '套',
      max_quantity: '100',
      current_reported_minimum: '200',
      purchase_reference: {
        quantity: '3000',
        unit: '套',
        purchased_quantity: '1500',
        purchase_unit: '米',
        conversion_note: '采购实际入库1500米 ÷ 每成品0.5米 = 3000套。'
      }
    }
  ],
  material_rows: [{ ...structuredClone(hardware), name: '织唛', unit: '个' }],
  material_source_revision: 'cutting-material-revision'
});
export const sewingColors = [
  { id: 'product', schedule_product_id: 'schedule-product', product_color_display: '暗军绿（5753C）' },
  { id: 'navy', schedule_product_id: 'schedule-navy', product_color_display: '藏青（534C）' },
  { id: 'orange', schedule_product_id: 'schedule-orange', product_color_display: '橘红（7597C）' }
];
export function threeColorOptions() {
  const config = cuttingOptions();
  const task = config.tasks[0]!;
  const chair = task.products[0]!;
  task.products = sewingColors.map((color, i) => ({ ...chair, ...color, line_number: i + 1 }));
  return config;
}
export function sewingContext(scheduleId: string): TubeSourceContext {
  return {
    ...cuttingContext(),
    schedule_product_id: scheduleId,
    source_revision: `revision-${scheduleId}`,
    source_kind: 'CUTTING',
    part_flow: true,
    sewing_inputs: true,
    fees_deferred: false,
    internal_sewing_factory_id: 'own',
    factories: [
      { id: 'factory', name: '外厂甲' },
      { id: 'own', name: '本厂' },
      { id: 'second-factory', name: '外厂乙' }
    ],
    rows: [{ ...row, part_name: '座布', unit: '个', order_required: '10' }]
  };
}
