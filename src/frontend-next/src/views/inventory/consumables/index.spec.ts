import { flushPromises, mount } from '@vue/test-utils';
import { routeLocationKey } from 'vue-router';
import ElementPlus, { ElMessage } from 'element-plus';
import { afterEach, expect, it, vi } from 'vitest';
import {
  fetchConsumableMovements,
  fetchConsumableOptions,
  fetchConsumableStock,
  receiveConsumable
} from '@/api/consumables';
import { requestGuide } from '@/components/guide/guide-request';
import Consumables from './index.vue';

vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: () => true }) }));
vi.mock('@/api/consumables', () => ({
  fetchConsumableStock: vi.fn(async () => ({ data: [], meta: { total: 0 } })),
  fetchConsumableMovements: vi.fn(async () => ({ data: [], meta: { total: 0 } })),
  fetchConsumableOptions: vi.fn(),
  receiveConsumable: vi.fn()
}));

afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

async function openInbound() {
  vi.mocked(fetchConsumableOptions).mockResolvedValue({
    data: [
      { id: '1', name: '手套', specification: 'M', unit: '双' },
      { id: '2', name: '手套', specification: 'L', unit: '双' },
      { id: '3', name: '口罩', specification: 'M', unit: '个' },
      { id: '4', name: '口罩', specification: '儿童款', unit: '盒' }
    ],
    supplier_names: ['甲厂', '乙厂', ' 甲厂 ', '']
  });
  vi.spyOn(ElMessage, 'success').mockReturnValue({ close: vi.fn() });
  const wrapper = mount(Consumables, {
    global: {
      provide: { [routeLocationKey as symbol]: { path: '/inventory/consumables' } },
      plugins: [ElementPlus],
      stubs: {
        teleport: true,
        ElTable: true,
        ElPagination: true,
        ElDropdown: true,
        ElSelect: true,
        AppWindowDialog: {
          name: 'AppWindowDialog',
          props: ['modelValue'],
          emits: ['update:modelValue'],
          template: '<div v-if="modelValue"><slot/></div>'
        }
      }
    }
  });
  await wrapper
    .findAll('[data-testid="consumable-actions"] button')
    .find(item => item.text() === '耗材入库')!
    .trigger('click');
  await flushPromises();
  const inputs = wrapper.findAll<HTMLInputElement>('form input');
  const choices = async (index: number, expected: string[]) => {
    await inputs[index].trigger('focus');
    await flushPromises();
    const items = wrapper.get(`#${inputs[index].attributes('aria-controls')}`).findAll('[role="option"]');
    expect(items.map(item => item.text())).toEqual(expected);
    await items[0].trigger('click');
    await inputs[index].trigger('blur');
  };
  return { wrapper, inputs, choices };
}

it('规格按耗材名称过滤，同规格按名称带出单位，换名称或改为新规格时不沿用旧单位', async () => {
  const { wrapper, inputs, choices } = await openInbound();
  try {
    await choices(0, ['手套', '口罩']);
    await choices(1, ['M', 'L']);
    expect(inputs[2].element.value).toBe('双');
    await inputs[0].setValue('口罩');
    await flushPromises();
    expect(inputs[1].element.value).toBe('');
    expect(inputs[2].element.value).toBe('');
    expect(wrapper.text()).not.toContain('请填写此项');
    await choices(1, ['M', '儿童款']);
    expect(inputs[2].element.value).toBe('个');
    await inputs[1].setValue('儿童款');
    expect(inputs[2].element.value).toBe('盒');
    await inputs[1].setValue('新规格');
    expect(inputs[2].element.value).toBe('');
  } finally {
    wrapper.unmount();
  }
});

it.each([
  ['', null],
  ['0', '0'],
  ['2', '2']
])('手输新规格，选择单位和历史供应商，单价「%s」按原意提交', async (price, expected) => {
  const { wrapper, inputs, choices } = await openInbound();
  try {
    await choices(0, ['手套', '口罩']);
    await inputs[1].setValue(' XL ');
    await inputs[1].trigger('blur');
    await choices(2, ['双', '个', '盒']);
    await inputs[4].setValue('乙');
    await flushPromises();
    expect(wrapper.findAll('[role="option"]').map(item => item.text())).toEqual(['乙厂']);
    await inputs[4].setValue('');
    await choices(4, ['甲厂', '乙厂']);
    await inputs[3].setValue('5');
    if (price) await inputs[5].setValue(price);
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    expect(receiveConsumable).toHaveBeenCalledWith(
      expect.objectContaining({
        name: '手套',
        specification: 'XL',
        unit: '双',
        supplier_name: '甲厂',
        quantity: '5',
        unit_price: expected
      })
    );
  } finally {
    wrapper.unmount();
  }
});

it('左侧展示汇总并默认选中首条，点击行或查看明细在右侧切换收发明细并支持按类型筛选', async () => {
  vi.mocked(fetchConsumableStock).mockResolvedValueOnce({
    data: [
      {
        id: 'c-1',
        name: '手套',
        specification: 'M',
        unit: '双',
        total_in: '10',
        total_out: '3',
        available_quantity: '7'
      },
      {
        id: 'c-2',
        name: '口罩',
        specification: 'L',
        unit: '个',
        total_in: '20',
        total_out: '5',
        available_quantity: '15'
      }
    ],
    meta: { page: 1, page_size: 20, total: 2, total_pages: 1 }
  });
  vi.mocked(fetchConsumableMovements)
    .mockResolvedValueOnce({
      data: [
        {
          id: 'm-1',
          direction: 'IN',
          quantity: '10',
          supplier_name: '甲厂',
          unit_price: '2.5000',
          recipient_name: '',
          actor_name: '张三',
          created_at: '2026-12-17T08:00:00Z',
          source_reference: '旧台账-01',
          source_date: '2025-04-11'
        }
      ],
      meta: { page: 1, page_size: 20, total: 1, total_pages: 1 }
    })
    .mockResolvedValueOnce({
      data: [
        {
          id: 'm-2',
          direction: 'OUT',
          quantity: '5',
          supplier_name: '',
          unit_price: null,
          recipient_name: '李四',
          actor_name: '王五',
          created_at: '2026-12-17T09:00:00Z',
          source_reference: '',
          source_date: null
        }
      ],
      meta: { page: 1, page_size: 20, total: 1, total_pages: 1 }
    })
    .mockResolvedValueOnce({
      data: [
        {
          id: 'm-2',
          direction: 'OUT',
          quantity: '5',
          supplier_name: '',
          unit_price: null,
          recipient_name: '李四',
          actor_name: '王五',
          created_at: '2026-12-17T09:00:00Z',
          source_reference: '',
          source_date: null
        }
      ],
      meta: { page: 1, page_size: 20, total: 1, total_pages: 1 }
    });
  const wrapper = mount(Consumables, {
    global: {
      plugins: [ElementPlus],
      stubs: {
        teleport: true,
        ElPagination: true,
        ElDropdown: true,
        AppWindowDialog: { props: ['modelValue', 'title'], template: '<div v-if="modelValue"><slot/></div>' }
      }
    }
  });
  try {
    await flushPromises();
    const detailPane = wrapper.get('[data-testid="history-pane"]');
    expect(fetchConsumableMovements).toHaveBeenCalledWith('c-1', 1, undefined);
    expect(detailPane.text()).toContain('手套 · M');
    expect(detailPane.text()).toContain('甲厂');
    expect(detailPane.text()).toContain('操作人');
    expect(detailPane.get('[title="旧台账-01"]').text()).toBe('2025-04-11');
    const detailBtns = wrapper.findAll('[data-testid="stock-pane"] button').filter(btn => btn.text() === '查看明细');
    expect(detailBtns).toHaveLength(2);
    await detailBtns[1]!.trigger('click');
    await flushPromises();
    expect(fetchConsumableMovements).toHaveBeenCalledWith('c-2', 1, undefined);
    expect(detailPane.text()).toContain('口罩 · L');
    expect(detailPane.text()).toContain('李四');
    expect(detailPane.text()).toContain('王五');
    const outBtn = detailPane.findAll('[role="tab"]').find(btn => btn.text() === '出库');
    expect(outBtn).toBeTruthy();
    await outBtn!.trigger('click');
    await flushPromises();
    expect(fetchConsumableMovements).toHaveBeenLastCalledWith('c-2', 1, 'OUT');
  } finally {
    wrapper.unmount();
  }
});

it('智能体要求登记时，窗口已经开着就不重新打开，填了的还在；关着时打开对应的那种', async () => {
  const { wrapper, inputs } = await openInbound();
  const warn = vi.spyOn(ElMessage, 'warning').mockReturnValue({ close: vi.fn() });
  const ask = async () => {
    requestGuide({ path: '/inventory/consumables', key: 'consumable-out', keyword: '' });
    await flushPromises();
  };
  try {
    await inputs[0].setValue('手套');
    await ask();
    expect(warn).toHaveBeenCalledOnce();
    expect(wrapper.find<HTMLInputElement>('form input').element.value).toBe('手套');
    wrapper.findComponent({ name: 'AppWindowDialog' }).vm.$emit('update:modelValue', false);
    await flushPromises();
    expect(wrapper.find('form').exists()).toBe(false);
    await ask();
    expect(wrapper.get('form').text()).toContain('领用人');
  } finally {
    wrapper.unmount();
  }
});
