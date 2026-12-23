import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElMessage, ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import EmployeeRoster from './index.vue';

const api = vi.hoisted(() => ({
  addLocalEmployee: vi.fn(),
  fetchWorkshopConfigDetail: vi.fn(),
  fetchWorkshopConfigList: vi.fn(),
  fetchWorkshopEmployeeOptions: vi.fn(),
  setRosterHidden: vi.fn(),
  updateWorkshopConfig: vi.fn()
}));
const auth = vi.hoisted(() => ({ user: { is_superuser: false }, hasPermission: vi.fn() }));
vi.mock('@/api/workshopConfig', () => api);
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));

const metal = { id: 'metal', name: '金工车间', status: 'ACTIVE' };
const sewing = { id: 'sewing', name: '车缝车间', status: 'ACTIVE' };
const worker = {
  id: 'worker-1',
  name: '员工甲',
  employee_name: '员工甲',
  workshop: 'metal',
  workshop_name: '金工车间',
  position: '金工',
  department: '生产部',
  is_supervisor: false,
  status: 'ACTIVE',
  can_edit: true,
  role_workshop: null,
  role_workshop_name: null
};
const page = (...data: object[]) => ({ data, meta: { page: 1, page_size: 50, total: data.length, total_pages: 1 } });

let wrapper: VueWrapper;
async function open(props: { lockedWorkshop?: string } = {}) {
  wrapper = mount(EmployeeRoster, {
    props,
    attachTo: document.body,
    global: {
      plugins: [ElementPlus],
      stubs: {
        AppWindowDialog: {
          props: ['modelValue', 'title'],
          template: '<div v-if="modelValue" role="dialog"><h2>{{ title }}</h2><slot /><slot name="footer" /></div>'
        }
      }
    }
  });
  await flushPromises();
}
const button = (text: string) => wrapper.findAll('button').find(item => item.text() === text);
async function click(text: string) {
  expect(button(text), text).toBeDefined();
  await button(text)!.trigger('click');
  await flushPromises();
}

beforeEach(() => {
  vi.resetAllMocks();
  auth.hasPermission.mockReturnValue(true);
  api.fetchWorkshopEmployeeOptions.mockResolvedValue({ workshops: [metal], editable_workshops: [metal] });
  api.fetchWorkshopConfigList.mockResolvedValue(page(worker));
  api.fetchWorkshopConfigDetail.mockResolvedValue({ data: worker, etag: '"v1"' });
  vi.spyOn(ElMessage, 'success').mockReturnValue({ close: vi.fn() } as never);
  vi.spyOn(ElMessage, 'error').mockReturnValue({ close: vi.fn() } as never);
});
afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
});

describe('车间员工名单', () => {
  it('移除只从名单去掉，取消时不提交', async () => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    await open({ lockedWorkshop: 'metal' });
    expect(api.fetchWorkshopConfigList).toHaveBeenLastCalledWith(
      'employees',
      expect.objectContaining({ workshop: 'metal', roster: 'SHOWN' })
    );
    await click('移除');
    expect(api.setRosterHidden).not.toHaveBeenCalled();
    confirm.mockResolvedValueOnce('confirm' as never);
    await click('移除');
    expect(confirm.mock.lastCall?.[0]).toContain('以前的报工都不变');
    expect(api.setRosterHidden).toHaveBeenCalledWith('worker-1', true);
    expect(api.updateWorkshopConfig).not.toHaveBeenCalled();
    expect(api.fetchWorkshopConfigList).toHaveBeenCalledTimes(2);
  });

  it('已移除的人单独一栏，只能恢复', async () => {
    await open();
    api.fetchWorkshopConfigList.mockResolvedValue(page({ ...worker, roster_hidden: true }));
    await wrapper.get('input[value="REMOVED"]').setValue(true);
    await flushPromises();
    expect(api.fetchWorkshopConfigList).toHaveBeenLastCalledWith(
      'employees',
      expect.objectContaining({ page: 1, roster: 'REMOVED' })
    );
    expect(button('编辑')).toBeUndefined();
    await click('恢复');
    expect(api.setRosterHidden).toHaveBeenCalledWith('worker-1', false);
  });

  it('直接填姓名添加，出错时保留输入', async () => {
    await open({ lockedWorkshop: 'metal' });
    await click('添加员工');
    expect(wrapper.get('[role="dialog"]').text()).toContain('给不用企业微信的人用');
    await click('确认添加');
    expect(api.addLocalEmployee).not.toHaveBeenCalled();
    const name = wrapper.get<HTMLInputElement>('input[aria-label="姓名"]');
    await name.setValue(' 临时工甲 ');
    api.addLocalEmployee.mockRejectedValueOnce({
      isAxiosError: true,
      response: { status: 400, data: { error: { message: '“临时工甲”已经在本车间名单里。' } } }
    });
    await click('确认添加');
    expect(name.element.value).toBe(' 临时工甲 ');
    api.addLocalEmployee.mockResolvedValueOnce(undefined);
    await click('确认添加');
    expect(api.addLocalEmployee).toHaveBeenLastCalledWith('metal', '临时工甲');
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
  });

  it('能管多个车间时，没选车间不能添加', async () => {
    api.fetchWorkshopEmployeeOptions.mockResolvedValue({
      workshops: [metal, sewing],
      editable_workshops: [metal, sewing]
    });
    await open();
    await click('添加员工');
    await wrapper.get('input[aria-label="姓名"]').setValue('临时工甲');
    await click('确认添加');
    expect(api.addLocalEmployee).not.toHaveBeenCalled();
  });

  it('编辑只提交车间、岗位和主管，并带读取时的版本', async () => {
    await open();
    await click('编辑');
    await wrapper.get('input[aria-label="岗位"]').setValue(' 焊工 ');
    await click('保存');
    expect(api.updateWorkshopConfig).toHaveBeenCalledWith(
      'employees',
      'worker-1',
      { workshop: 'metal', position: '焊工', is_supervisor: false },
      '"v1"'
    );
  });

  it('手工添加的人显示来源，编辑时不能换车间', async () => {
    const local = { ...worker, is_local: true, department: '未分配' };
    api.fetchWorkshopConfigList.mockResolvedValue(page(local));
    api.fetchWorkshopConfigDetail.mockResolvedValue({ data: local, etag: '"v1"' });
    await open();
    expect(wrapper.text()).toContain('本车间添加');
    await click('编辑');
    expect(wrapper.find('[aria-label="编辑车间"]').exists()).toBe(false);
  });

  it('只有查看权限时没有添加、编辑和移除', async () => {
    auth.hasPermission.mockImplementation((code: string) => code.includes('.view_'));
    await open();
    expect(wrapper.text()).toContain('员工甲');
    expect(['添加员工', '编辑', '移除'].filter(text => button(text))).toEqual([]);
  });
});
