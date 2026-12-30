import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElMessage, ElMessageBox, ElNotification } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { requestGuide } from '@/components/guide/guide-request';
import { bubble, guideAction, sayGuide } from '@/test/guide';
import EmployeeRoster from './index.vue';

const api = vi.hoisted(() => ({
  addLocalEmployee: vi.fn(),
  fetchWorkshopConfigDetail: vi.fn(),
  fetchWorkshopConfigList: vi.fn(),
  fetchWorkshopEmployeeOptions: vi.fn(),
  setRosterHidden: vi.fn(),
  updateWorkshopConfig: vi.fn()
}));
const work = vi.hoisted(() => ({ fetchEmployeeAssignments: vi.fn() }));
const auth = vi.hoisted(() => ({ user: { is_superuser: false }, hasPermission: vi.fn() }));
vi.mock('vue-router', () => ({ useRoute: () => ({ path: '/workshop/configuration', params: {}, query: {} }) }));
vi.mock('@/api/workshopConfig', () => api);
vi.mock('@/api/employeeAssignments', () => work);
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
async function open(props: { lockedWorkshop?: string; workshopName?: string } = {}) {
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

const card = (name = '员工甲') =>
  wrapper.findAll('[data-testid="roster-card"]').find(item => item.text().includes(name))!;
async function openCard(name?: string) {
  await card(name).trigger('click');
  await flushPromises();
}

beforeEach(() => {
  vi.resetAllMocks();
  work.fetchEmployeeAssignments.mockResolvedValue({ employees: [] });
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
  it('按车间名称打开时只看这个车间，不能换', async () => {
    const other = { ...metal, id: 'other-workshop', name: '别的车间' };
    api.fetchWorkshopEmployeeOptions.mockResolvedValue({
      workshops: [other, metal],
      editable_workshops: [other, metal]
    });
    await open({ workshopName: metal.name });
    expect(api.fetchWorkshopConfigList).toHaveBeenLastCalledWith(
      'employees',
      expect.objectContaining({ workshop: metal.id })
    );
    expect(wrapper.find('[aria-label="车间"]').exists()).toBe(false);
  });

  it('移除只从名单去掉，取消时不提交', async () => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    await open({ lockedWorkshop: 'metal' });
    expect(api.fetchWorkshopConfigList).toHaveBeenLastCalledWith(
      'employees',
      expect.objectContaining({ workshop: 'metal', roster: 'SHOWN' })
    );
    await openCard();
    await click('移除');
    expect(api.setRosterHidden).not.toHaveBeenCalled();
    confirm.mockResolvedValueOnce('confirm' as never);
    await click('移除');
    expect(confirm.mock.lastCall?.[0]).toContain('以前的报工都不变');
    expect(api.setRosterHidden).toHaveBeenCalledWith('worker-1', true);
    expect(api.updateWorkshopConfig).not.toHaveBeenCalled();
    expect(api.fetchWorkshopConfigList).toHaveBeenCalledTimes(2);
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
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
    expect(card().text()).toContain('已移除，点一下恢复');
    await openCard();
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    expect(api.setRosterHidden).toHaveBeenCalledWith('worker-1', false);
  });

  it('直接填姓名添加，出错时保留输入', async () => {
    await open({ lockedWorkshop: 'metal' });
    await click('添加员工');
    expect(wrapper.get('[role="dialog"]').text()).toContain('给不用企业微信的人用');
    await click('确认添加');
    expect(api.addLocalEmployee).not.toHaveBeenCalled();
    const name = wrapper.get<HTMLTextAreaElement>('textarea[aria-label="姓名"]');
    await name.setValue(' 临时工甲 ');
    api.addLocalEmployee.mockRejectedValueOnce({
      isAxiosError: true,
      response: { status: 400, data: { error: { message: '“临时工甲”已经在本车间名单里。' } } }
    });
    await click('确认添加');
    expect(name.element.value).toBe('临时工甲');
    await vi.waitFor(() => expect(wrapper.text()).toContain('已经在本车间名单里'));
    api.addLocalEmployee.mockResolvedValueOnce(undefined);
    await click('确认添加');
    expect(api.addLocalEmployee).toHaveBeenLastCalledWith('metal', '临时工甲');
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
  });

  it('一次加好几个人，没加上的留在框里写明原因，其他的照样加上', async () => {
    await open({ lockedWorkshop: 'metal' });
    await click('添加员工');
    const names = wrapper.get<HTMLTextAreaElement>('textarea[aria-label="姓名"]');
    await names.setValue('临时工甲\n临时工乙、临时工丙\n\n临时工甲');
    api.addLocalEmployee.mockImplementation(async (_workshop: string, name: string) => {
      if (name !== '临时工乙') return;
      throw Object.assign(new Error('重名'), {
        isAxiosError: true,
        response: { status: 400, data: { error: { message: '已经在名单里。' } } }
      });
    });
    await click('添加 3 人');
    expect(api.addLocalEmployee.mock.calls.map(call => call[1])).toEqual(['临时工甲', '临时工乙', '临时工丙']);
    expect(names.element.value).toBe('临时工乙');
    await vi.waitFor(() => expect(wrapper.text()).toContain('已加 2 人'));
    expect(wrapper.text()).toContain('临时工乙：已经在名单里。');
  });

  it('按车间分组，主管排前面，写明手上的活和没设的岗位', async () => {
    api.fetchWorkshopConfigList.mockResolvedValue(
      page(
        worker,
        { ...worker, id: 'worker-2', name: '员工乙', employee_name: '员工乙', is_supervisor: true },
        { ...worker, id: 'worker-3', name: '员工丙', employee_name: '员工丙', position: '', workshop_name: '车缝车间' }
      )
    );
    const task = { task_number: 'HT1', status: 'IN_PROGRESS' };
    work.fetchEmployeeAssignments.mockImplementation(async (category: string) => {
      if (category !== 'METAL') throw new Error('无权限');
      return {
        employees: [
          {
            id: 'worker-1',
            assignments: [
              { ...task, operation_name: '冲孔' },
              { ...task, operation_name: '做完的', status: 'COMPLETED' }
            ]
          }
        ]
      };
    });
    await open();
    expect(wrapper.findAll('h2').map(item => item.text())).toEqual(['金工车间 2 人', '车缝车间 1 人']);
    expect(wrapper.findAll('[data-testid="roster-card"]').map(item => item.text())).toEqual([
      '员工乙主管金工没派工',
      '员工甲金工HT1 冲孔',
      '员工丙岗位没设置没派工'
    ]);
  });

  it('智能体带过来的直接开始；报工页里打开的名单不接', async () => {
    const request = { path: '/workshop/configuration', key: 'roster', keyword: '' };
    requestGuide(request);
    await open();
    await sayGuide('点「添加员工」');
    wrapper.unmount();
    requestGuide(request);
    await open({ lockedWorkshop: 'metal' });
    expect(bubble().exists()).toBe(false);
    requestGuide();
  });

  it('教我加人、设岗位：加完接着带去设岗位', async () => {
    const notify = vi.spyOn(ElNotification, 'success').mockReturnValue({ close: vi.fn() } as never);
    await open({ lockedWorkshop: 'metal' });
    await click('教我加人、设岗位');
    await sayGuide('点「添加员工」');
    await click('添加员工');
    await sayGuide('一行写一个人');
    await wrapper.get('textarea[aria-label="姓名"]').setValue('临时工甲');
    await guideAction('写好了');
    await sayGuide('点「确认添加」');
    const added = { ...worker, id: 'local', name: '临时工甲', employee_name: '临时工甲', position: '', is_local: true };
    api.fetchWorkshopConfigList.mockResolvedValue(page(worker, added));
    api.fetchWorkshopConfigDetail.mockResolvedValue({ data: added, etag: '"v1"' });
    await click('确认添加');
    await sayGuide('还有 1 人没设岗位，点「临时工甲」');
    await openCard('临时工甲');
    await sayGuide('「临时工甲」是什么岗位');
    await wrapper.get('input[aria-label="岗位"]').setValue('装配');
    api.fetchWorkshopConfigList.mockResolvedValue(page(worker, { ...added, position: '装配' }));
    await click('保存');
    expect(notify).toHaveBeenCalledWith(expect.objectContaining({ title: '名单弄好了' }));
    expect(bubble().exists()).toBe(false);
  });

  it('能管多个车间时，没选车间不能添加', async () => {
    api.fetchWorkshopEmployeeOptions.mockResolvedValue({
      workshops: [metal, sewing],
      editable_workshops: [metal, sewing]
    });
    await open();
    await click('添加员工');
    await wrapper.get('textarea[aria-label="姓名"]').setValue('临时工甲');
    await click('确认添加');
    expect(api.addLocalEmployee).not.toHaveBeenCalled();
  });

  it('编辑只提交车间、岗位和主管，并带读取时的版本', async () => {
    await open();
    await openCard();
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
    await openCard();
    expect(wrapper.find('[aria-label="编辑车间"]').exists()).toBe(false);
  });

  it('只有查看权限时没有添加、编辑和移除', async () => {
    auth.hasPermission.mockImplementation((code: string) => code.includes('.view_'));
    await open();
    expect(wrapper.text()).toContain('员工甲');
    expect(button('添加员工')).toBeUndefined();
    expect(card().element.tagName).toBe('DIV');
    await openCard();
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
  });
});
