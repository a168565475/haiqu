import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/boms';
import type { BomTaskPipePreview } from '@/types/bom';
import TaskPipeDialog from './task-pipe-dialog.vue';

const auth = vi.hoisted(() => ({ denied: [] as string[] }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ hasPermission: (key: string) => !auth.denied.includes(key) })
}));
vi.mock('@/api/boms', () => ({ fetchBomTaskPipePreview: vi.fn(), saveBomTaskPipeAllowance: vi.fn() }));

const bars = (base: number, extra: number) => ({
  base_bars: base,
  allowance_bars: extra,
  total_bars: base + extra,
  known_total_bars: base + extra,
  pending_lines: 0
});

function preview(overrides: Partial<BomTaskPipePreview> = {}): BomTaskPipePreview {
  return {
    task_number: 'HT-01',
    revision: 'r1',
    product_count: 2,
    draft_count: 2,
    verified_count: 0,
    totals: bars(150, 5),
    groups: [
      {
        id: 'pipe-1',
        specification: '16×0.8',
        length_m: '6',
        identity_pending: false,
        locked_reason: '',
        ...bars(100, 5),
        boms: [
          { bom_number: 'BOM-1', color: '红色', verified: false, part_names: ['前脚'], ...bars(60, 5) },
          { bom_number: 'BOM-2', color: '蓝色', verified: false, part_names: ['前脚'], ...bars(40, 0) }
        ]
      },
      {
        id: 'pipe-2',
        specification: '19×1.0',
        length_m: '6',
        identity_pending: false,
        locked_reason: '已下采购，不能再改余量',
        ...bars(50, 0),
        boms: [{ bom_number: 'BOM-1', color: '红色', verified: false, part_names: ['后脚'], ...bars(50, 0) }]
      }
    ],
    ...overrides
  } as BomTaskPipePreview;
}

let wrapper: VueWrapper;
async function open(props: { readonlyReason?: string } = {}) {
  wrapper = mount(TaskPipeDialog, {
    props: { bomId: 'b1', ...props },
    attachTo: document.body,
    global: { plugins: [ElementPlus], stubs: { teleport: true } }
  });
  await flushPromises();
  return wrapper;
}
const input = () => wrapper.get<HTMLInputElement>('input[aria-label="16×0.8 6 米整单余量"]');
const saveButton = () => wrapper.findAll('button').find(item => item.text() === '保存余量');

beforeEach(() => {
  vi.clearAllMocks();
  auth.denied = [];
  vi.mocked(api.fetchBomTaskPipePreview).mockResolvedValue(preview());
});
afterEach(() => {
  wrapper?.unmount();
  vi.restoreAllMocks();
});

describe('整单管材预览', () => {
  it('填整单余量时立即算出合计，全部放在最后一款，只提交改过的行', async () => {
    vi.mocked(api.saveBomTaskPipeAllowance).mockResolvedValue(preview({ revision: 'r2' }));
    await open();
    expect(input().element.value).toBe('5');
    expect(wrapper.text()).toContain('加在最后一款：蓝色');
    expect(saveButton()!.attributes('disabled')).toBeDefined();
    await input().setValue('12');
    expect(wrapper.get('[data-testid="pipe-total"]').text()).toBe('162 根');
    await wrapper.get('.expand').trigger('click');
    const detail = wrapper.findAll('tr.detail').map(row => row.findAll('td').map(cell => cell.text()));
    expect(detail).toEqual([
      ['红色 · 前脚 BOM-1', '', '60', '0', '60'],
      ['蓝色 · 前脚 BOM-2', '', '40', '12', '52']
    ]);
    await saveButton()!.trigger('click');
    await flushPromises();
    expect(api.saveBomTaskPipeAllowance).toHaveBeenCalledExactlyOnceWith('b1', {
      revision: 'r1',
      allowances: [{ id: 'pipe-1', allowance_bars: 12 }]
    });
    expect(wrapper.emitted('saved')).toHaveLength(1);
  });

  it('已下采购的原管不能填，并写明原因', async () => {
    await open();
    expect(wrapper.findAll('.allowance-input')).toHaveLength(1);
    expect(wrapper.text()).toContain('已下采购，不能再改余量');
  });

  it('有款没建 BOM 时先提醒', async () => {
    vi.mocked(api.fetchBomTaskPipePreview).mockResolvedValue(preview({ product_count: 3 }));
    await open();
    expect(wrapper.text()).toContain('还有 1 款没建 BOM，建议全部建好后再填余量。');
    expect(wrapper.text()).toContain('共 3 款，2 份 BOM 待确认，1 款未建 BOM');
  });

  it('没有权限或本页有未保存修改时只能看', async () => {
    await open({ readonlyReason: '请先保存草稿' });
    expect(wrapper.text()).toContain('请先保存草稿');
    expect(wrapper.find('.allowance-input').exists()).toBe(false);
    expect(saveButton()).toBeUndefined();
    wrapper.unmount();
    auth.denied = ['boms.change_bom'];
    await open();
    expect(wrapper.find('.allowance-input').exists()).toBe(false);
  });

  it('涉及已确认的 BOM 时需要确认权限', async () => {
    const data = preview();
    data.groups[0]!.boms[0]!.verified = true;
    vi.mocked(api.fetchBomTaskPipePreview).mockResolvedValue(data);
    auth.denied = ['boms.verify_bom'];
    await open();
    expect(wrapper.find('.allowance-input').exists()).toBe(false);
    expect(wrapper.text()).toContain('需要确认 BOM 的权限才能改');
  });

  it('保存失败保留已填内容，未保存关闭前先确认', async () => {
    vi.mocked(api.saveBomTaskPipeAllowance).mockRejectedValue(new Error('失败'));
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    await open();
    await input().setValue('8');
    await saveButton()!.trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('余量没有保存，请重试。');
    expect(input().element.value).toBe('8');
    const close = () => wrapper.findAll('button').find(item => item.text() === '关闭')!;
    await close().trigger('click');
    await flushPromises();
    expect(wrapper.emitted('close')).toBeUndefined();
    confirm.mockResolvedValueOnce('confirm' as never);
    await close().trigger('click');
    await flushPromises();
    expect(wrapper.emitted('close')).toHaveLength(1);
  });
});
