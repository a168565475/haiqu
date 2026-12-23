import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import MetalProcessing from './index.vue';

const auth = vi.hoisted(() => ({ superuser: true, permissions: new Set<string>(), followed: false }));
const route = vi.hoisted(() => ({ query: {} as Record<string, string>, meta: {} as Record<string, string> }));
const router = vi.hoisted(() => ({ push: vi.fn() }));
const api = vi.hoisted(() => ({
  sources: vi.fn(),
  source: vi.fn(),
  sourceClosePreview: vi.fn(),
  sourceCompletion: vi.fn(),
  sourceClose: vi.fn()
}));
vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => router }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: {
      get is_superuser() {
        return auth.superuser;
      },
      effective_access: {
        actions: {
          'material_issues.view_metalprocessingsource': { scopes: [auth.followed ? 'FOLLOWED' : 'MODULE'], sources: [] }
        },
        legacy_sources: []
      }
    },
    canReadAccessDirectory: false,
    hasPermission: (permission: string) => auth.permissions.has(permission)
  })
}));
vi.mock('@/api/metalProcessingP4', () => ({
  fetchP4Sources: api.sources,
  fetchP4Source: api.source,
  fetchP4SourceClosurePreview: api.sourceClosePreview,
  registerP4SourceCompletion: api.sourceCompletion,
  closeP4Source: api.sourceClose,
  newP4RequestId: () => crypto.randomUUID()
}));

const completedSource = {
  issue_line_id: 'line-1',
  source_id: 'source-1',
  issue_number: '领料-1',
  part_name: '前脚管',
  production_task_id: 'task-1',
  product_line_id: 'product-1',
  component_identity: 'part-1',
  issued_pieces: 12,
  completed_pieces: 12,
  dispatched_pieces: 0,
  reserved_pieces: 0,
  available_pieces: 12,
  remaining_completion_pieces: 0,
  status: 'OPEN',
  can_register: false,
  can_close: true,
  bar_count: 2,
  meters: '6.10',
  blockers: [],
  etag: '"source-1"'
};
const wrappers: ReturnType<typeof mount>[] = [];
async function createView() {
  const wrapper = mount(MetalProcessing, {
    global: {
      plugins: [ElementPlus],
      stubs: { AppWindowDialog: { template: '<section><slot/><slot name="footer"/></section>' } }
    }
  });
  wrappers.push(wrapper);
  await flushPromises();
  return wrapper;
}
// 通过组件的方法操作弹窗，断言实际请求及重试结果，避免依赖 Element Plus 下拉定位。
function state(wrapper: ReturnType<typeof mount>): any {
  return wrapper.vm;
}

beforeEach(() => {
  route.meta = {};
  vi.resetAllMocks();
  auth.superuser = true;
  auth.followed = false;
  auth.permissions.clear();
  route.query = {};
  api.sources.mockResolvedValue({ data: [completedSource], meta: { total_pages: 1 } });
  api.source.mockResolvedValue(structuredClone(completedSource));
});
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
});

describe('金工完成登记来源范围', () => {
  it('无委外加工列表权限时返回关联生产任务，有权限时返回委外加工', async () => {
    auth.superuser = false;
    auth.permissions.add('material_issues.view_metalprocessingsource');
    const wrapper = await createView();
    await wrapper
      .findAll('button')
      .find(button => button.text() === '返回生产任务')!
      .trigger('click');
    expect(router.push).toHaveBeenLastCalledWith({ name: 'production-task-detail', params: { taskId: 'task-1' } });
    auth.superuser = true;
    const manager = await createView();
    await manager
      .findAll('button')
      .find(button => button.text() === '返回委外加工')!
      .trigger('click');
    expect(router.push).toHaveBeenLastCalledWith('/workshop/outsourcing');
  });

  it('来源列表保留历史来源筛选，不再读取外发选项或原外发单', async () => {
    api.sources.mockResolvedValue({ data: [{ ...completedSource, status: 'CLOSED' }], meta: { total_pages: 1 } });
    const wrapper = await createView();
    expect(wrapper.text()).toContain('全部来源（含历史）');
    expect(wrapper.get('h1').text()).toBe('金工完成登记');
    expect(api.sources).toHaveBeenCalledExactlyOnceWith({ page: 1, page_size: 100 });
  });

  it('失效的来源定位明确报错，不替用户改选其他领料部位', async () => {
    route.query = { source_issue_line_id: 'missing-line' };
    const wrapper = await createView();
    expect(wrapper.text()).toContain('所选金工来源已不可访问');
    expect(api.source).not.toHaveBeenCalled();
    expect(state(wrapper).source).toBeNull();
  });
});

describe('金工完成登记写入边界', () => {
  it('加工来源不再显示原外发交接、退回或重加工入口', async () => {
    const wrapper = await createView();
    const labels = wrapper.findAll('button').map(item => item.text());
    for (const label of ['登记原外发', '登记退回', '登记合格回货', '登记重加工', '创建新外发'])
      expect(labels).not.toContain(label);
  });

  it('只读用户可加载来源，不能看到写入按钮', async () => {
    auth.superuser = false;
    auth.permissions.add('material_issues.view_metalprocessingsource');
    const wrapper = await createView();
    expect(wrapper.text()).toContain('前脚管');
    expect(wrapper.find('[data-testid="source-completion-button"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="source-close-button"]').exists()).toBe(false);
  });

  it('写入成功后刷新失败，关闭弹窗并明确保存成功，避免再次发起写入', async () => {
    api.source.mockResolvedValue({
      ...completedSource,
      completed_pieces: 0,
      remaining_completion_pieces: 12,
      can_register: true
    });
    const wrapper = await createView();
    const vm = state(wrapper);
    await vm.openSourceOperation('source-completion');
    vm.sourceCompletionForm = { pieces: '6', date: '2026-09-23' };
    api.sourceCompletion.mockResolvedValue({ ...completedSource, completed_pieces: 6 });
    api.sources.mockRejectedValueOnce(new Error('刷新连接中断'));
    await vm.submit();
    await flushPromises();
    expect(vm.dialog).toBeNull();
    expect(wrapper.text()).toContain('操作已保存，但刷新失败');
    await vm.submit();
    expect(api.sourceCompletion).toHaveBeenCalledTimes(1);
  });

  it('保存尚未响应时关闭弹窗不会清除保存锁或重复请求', async () => {
    api.source.mockResolvedValue({
      ...completedSource,
      completed_pieces: 0,
      remaining_completion_pieces: 12,
      can_register: true
    });
    const wrapper = await createView();
    const vm = state(wrapper);
    await vm.openSourceOperation('source-completion');
    vm.sourceCompletionForm = { pieces: '6', date: '2026-09-23' };
    let finish!: (result: unknown) => void;
    api.sourceCompletion.mockReturnValue(
      new Promise(resolve => {
        finish = resolve;
      })
    );
    const submit = vm.submit();
    vm.resetDialog();
    await vm.submit();
    expect(vm.dialog).toBe('source-completion');
    expect(vm.saving).toBe(true);
    expect(api.sourceCompletion).toHaveBeenCalledTimes(1);
    finish({ ...completedSource, completed_pieces: 6 });
    await submit;
  });

  it('快速切换来源时较早返回的旧请求不能覆盖当前选择', async () => {
    const wrapper = await createView();
    const vm = state(wrapper);
    let finishFirst!: (result: unknown) => void;
    api.source
      .mockReturnValueOnce(
        new Promise(resolve => {
          finishFirst = resolve;
        })
      )
      .mockResolvedValueOnce({ ...completedSource, issue_line_id: 'line-3', part_name: '后脚管' });
    const first = vm.selectSource({ issue_line_id: 'line-2' });
    await vm.selectSource({ issue_line_id: 'line-3' });
    finishFirst({ ...completedSource, issue_line_id: 'line-2', part_name: '横管' });
    await first;
    expect(vm.source.issue_line_id).toBe('line-3');
  });
});

describe('原始金工登记与来源结清', () => {
  const original = {
    ...completedSource,
    issued_pieces: 12,
    completed_pieces: 0,
    remaining_completion_pieces: 12,
    available_pieces: 0,
    unfinished_pieces: 12,
    unallocated_pieces: 0,
    source_id: null,
    can_register: true,
    etag: '"source-empty"',
    completions: [],
    closure: null
  };
  async function ready(mode = 'source-completion', overrides = {}) {
    const context = { ...original, ...overrides };
    api.source.mockResolvedValue(context);
    api.sourceClosePreview.mockResolvedValue(context);
    const wrapper = await createView();
    const vm = state(wrapper);
    await vm.openSourceOperation(mode);
    await flushPromises();
    return { wrapper, vm };
  }

  it('无源记录但已出库可首次登记，提交10支沿用读取版本且不提交库存字段', async () => {
    const { wrapper, vm } = await ready();
    expect(wrapper.get('[data-testid="source-completion-summary"]').text()).toContain('12 支');
    vm.sourceCompletionForm = { pieces: '10', date: '2026-09-23' };
    api.sourceCompletion.mockResolvedValue({ ...original, completed_pieces: 10, source_id: 'source-1' });
    await vm.submit();
    expect(api.sourceCompletion).toHaveBeenCalledWith(
      'line-1',
      { request_id: expect.any(String), good_pieces: 10, completion_date: '2026-09-23' },
      '"source-empty"'
    );
    expect(vm.dialog).toBeNull();
  });

  it.each(['0', '-1', '1.5', '13'])('来源登记拒绝%s，保持填写内容', async pieces => {
    const { vm } = await ready();
    vm.sourceCompletionForm = { pieces, date: '2026-09-23' };
    await vm.submit();
    expect(api.sourceCompletion).not.toHaveBeenCalled();
    expect(vm.sourceCompletionForm.pieces).toBe(pieces);
  });

  it('来源结清只提交非空备注，展示未完成2和完成未交10', async () => {
    const { wrapper, vm } = await ready('source-close', {
      completed_pieces: 10,
      unfinished_pieces: 2,
      unallocated_pieces: 10,
      available_pieces: 10
    });
    const difference = wrapper.get('[data-testid="source-close-difference"]').text();
    expect(difference).toContain('2 支');
    expect(difference).toContain('10 支');
    vm.sourceCloseForm.remark = '   ';
    await vm.submit();
    expect(api.sourceClose).not.toHaveBeenCalled();
    vm.sourceCloseForm.remark = ' 本来源到此结束 ';
    api.sourceClose.mockResolvedValue({ ...original, status: 'CLOSED' });
    await vm.submit();
    expect(api.sourceClose).toHaveBeenCalledWith(
      'line-1',
      { request_id: expect.any(String), remark: '本来源到此结束' },
      '"source-empty"'
    );
  });

  it('待外发占用阻止来源结清，保留真实占用提示', async () => {
    const { wrapper, vm } = await ready('source-close', {
      reserved_pieces: 2,
      can_close: false,
      blockers: ['存在待外发占用，请先交接或取消分配。']
    });
    expect(wrapper.get('[data-testid="source-close-button"]').attributes('disabled')).toBeDefined();
    expect(wrapper.get('[data-testid="p4-dialog-submit"]').attributes('disabled')).toBeDefined();
    vm.sourceCloseForm.remark = '结束';
    await vm.submit();
    expect(api.sourceClose).not.toHaveBeenCalled();
    expect(vm.dialogError).toContain('待外发占用');
  });

  it('已结清停用登记与结清，显示操作人时间及原差额', async () => {
    const { wrapper, vm } = await ready('source-completion', {
      status: 'CLOSED',
      can_register: false,
      can_close: false,
      closure: {
        remark: '本来源到此结束',
        quantities: { unfinished_pieces: 2, unallocated_pieces: 10 },
        actor_name: '李主管',
        created_at: '2026-09-23T08:00:00+08:00'
      },
      completions: [
        {
          id: 'completion-1',
          good_pieces: 10,
          completion_date: '2026-09-23',
          actor_name: '张金工',
          created_at: '2026-09-23T07:00:00+08:00'
        }
      ]
    });
    expect(wrapper.get('[data-testid="source-completion-button"]').attributes('disabled')).toBeDefined();
    expect(wrapper.get('[data-testid="source-close-button"]').attributes('disabled')).toBeDefined();
    expect(wrapper.get('[data-testid="source-processing-history"]').text()).toContain('张金工');
    expect(wrapper.get('[data-testid="source-closure-history"]').text()).toContain('李主管');
    vm.sourceCompletionForm = { pieces: '1', date: '2026-09-23' };
    await vm.submit();
    expect(api.sourceCompletion).not.toHaveBeenCalled();
  });

  it('独立权限检查、冻结异常无版本、加载失败均不能产生写入', async () => {
    auth.superuser = false;
    const { wrapper, vm } = await ready();
    expect(wrapper.find('[data-testid="source-completion-button"]').exists()).toBe(false);
    expect(vm.dialog).toBeNull();
    auth.permissions.add('material_issues.register_metalprocessingcompletion');
    api.source.mockResolvedValueOnce({
      ...original,
      etag: null,
      can_register: false,
      can_close: false,
      blockers: ['领料冻结资料缺失']
    });
    await vm.openSourceOperation('source-completion');
    expect(vm.dialogError).toContain('冻结资料缺失');
    await vm.submit();
    expect(api.sourceCompletion).not.toHaveBeenCalled();
    vm.resetDialog();
    api.source.mockRejectedValueOnce(new Error('详情加载失败'));
    await vm.openSourceOperation('source-completion');
    expect(vm.sourceContext).toBeNull();
    await vm.submit();
    expect(api.sourceCompletion).not.toHaveBeenCalled();
  });

  it('来源网络结果未知重试复用请求；旧上下文返回不能覆盖已关弹窗', async () => {
    const { vm } = await ready('source-close');
    vm.sourceCloseForm.remark = '本来源到此结束';
    api.sourceClose.mockRejectedValueOnce(new Error('网络中断')).mockResolvedValueOnce(original);
    await vm.submit();
    expect(vm.uncertainOutcome).toBe(true);
    await vm.submit();
    expect(api.sourceClose.mock.calls[1]).toEqual(api.sourceClose.mock.calls[0]);
    let finish!: (value: unknown) => void;
    api.sourceClosePreview.mockReturnValueOnce(
      new Promise(resolve => {
        finish = resolve;
      })
    );
    const opening = vm.openSourceOperation('source-close');
    vm.resetDialog();
    finish(original);
    await opening;
    expect(vm.dialog).toBeNull();
    expect(vm.sourceContext).toBeNull();
  });

  it('领料详情直达时分页保持领料ID，不附加仓库范围', async () => {
    route.query = { issue_id: 'issue-1' };
    api.sources
      .mockResolvedValueOnce({ data: [completedSource], meta: { total_pages: 2 } })
      .mockResolvedValueOnce({ data: [], meta: { total_pages: 2 } });
    await createView();
    expect(api.sources).toHaveBeenNthCalledWith(1, { issue_id: 'issue-1', page: 1, page_size: 100 });
    expect(api.sources).toHaveBeenNthCalledWith(2, { issue_id: 'issue-1', page: 2, page_size: 100 });
  });
});
