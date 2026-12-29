import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/businessPurchasing';
import SupplierDialog from './supplier-dialog.vue';

const auth = vi.hoisted(() => ({
  user: { is_superuser: false },
  codes: [] as string[],
  hasPermission: (code: string) => auth.codes.includes(code)
}));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));
vi.mock('@/api/businessPurchasing');
vi.mock('@/components/common/AppWindowDialog.vue', () => ({
  default: { props: ['modelValue'], template: '<div v-if="modelValue"><slot /><slot name="footer" /></div>' }
}));

const supplier = (number: string) => ({
  id: 's1',
  full_name: '一号工厂',
  short_name: '',
  address: '',
  contact: '',
  phone: '',
  wechat: '',
  factory_area: '',
  strengths: '',
  remark: '',
  quality: 4,
  price: null,
  delivery: null,
  cooperation: null,
  is_disabled: false,
  photos: [],
  account: { holder: '', bank: '', number, masked: true, exists: Boolean(number) }
});

async function open(number: string) {
  vi.mocked(api.fetchBizSupplier).mockResolvedValue({ data: supplier(number), etag: 'e' } as never);
  vi.mocked(api.updateBizSupplier).mockResolvedValue({ data: supplier(number), etag: 'f' } as never);
  const wrapper = mount(SupplierDialog, { global: { plugins: [ElementPlus] } });
  await (wrapper.vm as unknown as { open: (id: string) => Promise<void> }).open('s1');
  await flushPromises();
  return wrapper;
}
const save = async (wrapper: Awaited<ReturnType<typeof open>>) => {
  await wrapper
    .findAll('button')
    .find(item => item.text() === '保存')!
    .trigger('click');
  await flushPromises();
  return vi.mocked(api.updateBizSupplier).mock.lastCall![1] as Record<string, unknown>;
};

beforeEach(() => {
  vi.clearAllMocks();
  auth.codes = ['business_purchasing.view_bizsupplier', 'business_purchasing.change_bizsupplier'];
});

describe('供应商资料', () => {
  it('账户录过以后业务员只能看，提交时不带账户', async () => {
    const wrapper = await open('****2222');
    const inputs = wrapper.findAll<HTMLInputElement>('[data-testid="supplier-account"] input');
    expect(inputs.every(item => item.element.disabled)).toBe(true);
    expect(await save(wrapper)).not.toHaveProperty('account_number');
  });

  it('账户还空着时能录第一次；没打的星存成空', async () => {
    const wrapper = await open('');
    await wrapper.findAll('[data-testid="supplier-account"] input')[2].setValue('6222');
    expect(await save(wrapper)).toMatchObject({ account_number: '6222', quality: 4, price: null });
  });

  it('有权限的人能改', async () => {
    auth.codes.push('business_purchasing.view_bizsupplieraccount');
    expect(await save(await open('6222'))).toHaveProperty('account_number', '6222');
  });
});
