import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { AxiosError } from 'axios';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createManualPayable, manualOptions } from '@/api/financeManualPayables';
import { centText } from '../signed-amount';
import { click, findButton, mountFinance } from '../spec-support';
import ManualEntry from './manual-entry.vue';
import { clipboardRows, lineAmount, newLine, pastedValue, summarize } from './manual-lines';

vi.mock('@/api/financeManualPayables', () => ({ manualOptions: vi.fn(), createManualPayable: vi.fn() }));

const cell = (wrapper: VueWrapper, label: string, row = 0) =>
  wrapper.findAll(`tbody input[aria-label="${label}"]`)[row];
const line = (values: Partial<ReturnType<typeof newLine>>) => ({ ...newLine(), ...values });

async function mountEntry(canConfirm = false) {
  const { wrapper } = await mountFinance(ManualEntry, { props: { defaultPartyType: 'suppliers', canConfirm } });
  wrapper.getComponent({ name: 'ElSelect' }).vm.$emit('update:modelValue', 'supplier-1');
  await flushPromises();
  return wrapper;
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(manualOptions).mockResolvedValue({
    suppliers: [{ id: 'supplier-1', name: '甲材料' }],
    factories: []
  } as never);
});

describe('手录金额', () => {
  it('数量乘单价逐行四舍五入到分，手填金额优先', () => {
    expect(lineAmount(line({ quantity: '3', unit_price: '0.335' }))).toBe('1.01');
    expect(lineAmount(line({ quantity: '1.1', unit_price: '1.1' }))).toBe('1.21');
    expect(lineAmount(line({ quantity: '3', unit_price: '0.335', amount: '1.00' }))).toBe('1.00');
    expect(lineAmount(line({ quantity: '3' }))).toBeNull();
    expect(
      summarize([
        line({ quantity: '1', unit_price: '0.1' }),
        line({ quantity: '1', unit_price: '0.2' }),
        line({ quantity: '5' })
      ])
    ).toEqual({
      pending: 1,
      cents: 30n
    });
  });

  it('正负金额按文字四舍五入到分，不接受非数字', () => {
    const cases: Array<[string, string]> = [
      ['1.005', '1.01'],
      ['-1.005', '-1.01'],
      ['-0.001', '0.00'],
      ['.5', '0.50'],
      ['99999999999999999.99', '99999999999999999.99'],
      ['1e2', ''],
      ['', '']
    ];
    cases.forEach(([input, expected]) => expect(centText(input)).toBe(expected));
  });

  it('粘贴内容按 Excel 规则拆开，双引号不成对时拒绝', () => {
    expect(clipboardRows('HT1\t"长\n管"\r\nHT2\t"3"" 管"\r\n')).toEqual([
      ['HT1', '长 管'],
      ['HT2', '3" 管']
    ]);
    expect(clipboardRows('HT1\t"长管')).toBeNull();
    expect(pastedValue('¥1,234.50', true)).toBe('1234.50');
  });
});

describe('手录应付窗口', () => {
  it('缺项指出是第几行，填好后按整单提交', async () => {
    vi.mocked(createManualPayable).mockResolvedValue({ record: { id: 'manual-1' } } as never);
    const wrapper = await mountEntry();
    await click(wrapper, '保存应付');
    expect(wrapper.text()).toContain('请至少填写一行品名、数量和单位。');
    await cell(wrapper, '品名').setValue('测试管');
    await cell(wrapper, '数量').setValue('0');
    await cell(wrapper, '单位').setValue('支');
    await click(wrapper, '保存应付');
    expect(wrapper.text()).toContain('第 1 行数量须大于 0');
    await cell(wrapper, '数量').setValue('10');
    await cell(wrapper, '单价').setValue('.35');
    expect((cell(wrapper, '原单金额').element as HTMLInputElement).value).toBe('3.50');
    await click(wrapper, '保存应付');
    expect(createManualPayable).toHaveBeenCalledOnce();
    const input = vi.mocked(createManualPayable).mock.calls[0][0];
    expect(input).toMatchObject({ supplier_id: 'supplier-1', factory_id: null });
    expect(input).not.toHaveProperty('confirm');
    expect(input.lines).toEqual([
      line({ line_number: 1, item_name: '测试管', quantity: '10', unit: '支', unit_price: '0.35', amount: '3.50' })
    ]);
    expect(wrapper.emitted('saved')).toEqual([[{ id: 'manual-1' }]]);
    wrapper.unmount();
  });

  it('保存并确认时每行都要有金额', async () => {
    const wrapper = await mountEntry(true);
    await cell(wrapper, '品名').setValue('测试管');
    await cell(wrapper, '数量').setValue('10');
    await cell(wrapper, '单位').setValue('支');
    expect(wrapper.text()).toContain('1 行待核价');
    await click(wrapper, '保存并确认应付');
    expect(wrapper.text()).toContain('请补齐单价或金额后再确认');
    expect(createManualPayable).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it('结果不明时锁住内容，用同一请求键按原内容重试', async () => {
    vi.mocked(createManualPayable)
      .mockRejectedValueOnce(new AxiosError('断网'))
      .mockResolvedValueOnce({ record: { id: 'manual-1' } } as never);
    const wrapper = await mountEntry(true);
    await cell(wrapper, '品名').setValue('测试管');
    await cell(wrapper, '数量').setValue('1');
    await cell(wrapper, '单位').setValue('支');
    await cell(wrapper, '原单金额').setValue('8');
    await click(wrapper, '保存并确认应付');
    expect(wrapper.text()).toContain('保存结果待核实');
    expect(cell(wrapper, '品名').attributes('disabled')).toBeDefined();
    expect(findButton(wrapper, '保存并确认应付')).toBeUndefined();
    await click(wrapper, '按原内容重试');
    const [first, second] = vi.mocked(createManualPayable).mock.calls.map(call => call[0]);
    expect(second).toEqual(first);
    expect(second.confirm).toBe(true);
    wrapper.unmount();
  });

  it('多行粘贴从当前格填起，列数超出时整段不填', async () => {
    const wrapper = await mountEntry();
    const paste = (label: string, text: string) =>
      cell(wrapper, label).trigger('paste', { clipboardData: { getData: () => text } });
    await paste('品名', '甲管\t直管\t1,200\n乙管\t弯管\t30');
    expect((cell(wrapper, '数量').element as HTMLInputElement).value).toBe('1200');
    expect((cell(wrapper, '品名', 1).element as HTMLInputElement).value).toBe('乙管');
    await paste('原单金额', '1\t2');
    expect((cell(wrapper, '原单金额').element as HTMLInputElement).value).toBe('');
    wrapper.unmount();
  });
});
