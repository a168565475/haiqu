import { DOMWrapper, flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { ElMessage, ElMessageBox } from 'element-plus';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { hasAnyUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { useAuthStore } from '@/stores/auth';
import type { WeComConfig, WeComConfigWrite } from '@/types/wecom';
import WeComPage from './index.vue';
import type { WeComConfigState } from './use-wecom-config';

const api = vi.hoisted(() => ({
  getWeComConfig: vi.fn(),
  saveWeComConfig: vi.fn(),
  checkWeComConnection: vi.fn(),
  getWeComBindings: vi.fn(),
  getWeComEmployees: vi.fn(),
  bindWeComEmployee: vi.fn(),
  getWeComAudits: vi.fn()
}));
vi.mock('@/api/wecom', async importOriginal => ({ ...(await importOriginal<object>()), ...api }));
const push = vi.hoisted(() => vi.fn());
vi.mock('vue-router', () => ({
  useRoute: () => ({
    fullPath: '/settings/wecom',
    path: '/settings/wecom',
    name: 'settings-wecom',
    query: {},
    params: {}
  }),
  useRouter: () => ({ push })
}));
const savedCredentials = { secret: 'fixture-secret', callback_token: 'fixturetoken', callback_aes_key: 'a'.repeat(43) };
const credentialFields = {
  secret: '#wecom-secret',
  callback_token: '#wecom-token',
  callback_aes_key: '#wecom-aes'
} as const;
const config: WeComConfig = {
  corp_id: 'corp',
  agent_id: '1',
  erp_origin: 'https://erp.test',
  enabled: false,
  ...savedCredentials,
  credential_read_errors: [],
  has_secret: true,
  has_callback_token: true,
  has_callback_aes_key: true,
  encryption_ready: true,
  configuration_complete: true,
  last_check_status: 'NOT_CHECKED',
  last_check_message: '',
  last_checked_at: null,
  login_url: 'https://erp.test/api/auth/wecom/start/',
  callback_url: 'https://erp.test/api/auth/wecom/callback/',
  trusted_domain: 'erp.test'
};
function valueOf(wrapper: ReturnType<typeof mount>, selector: string) {
  return (wrapper.get(selector).element as HTMLInputElement).value;
}
/** 输入框、页面文字、页面状态里都不能有已保存的密钥原文 */
function expectNoCredentials(wrapper: ReturnType<typeof mount>) {
  const state = JSON.stringify([pageState(wrapper).config.value, pageState(wrapper).form]);
  for (const credential of Object.values(savedCredentials)) {
    expect(document.body.innerHTML).not.toContain(credential);
    expect(state).not.toContain(credential);
  }
  for (const selector of Object.values(credentialFields)) expect(valueOf(wrapper, selector)).toBe('');
}
function pageState(wrapper: ReturnType<typeof mount>) {
  return (wrapper.vm.$ as unknown as { setupState: { state: WeComConfigState } }).setupState.state;
}
const wrappers: ReturnType<typeof mount>[] = [];
async function render() {
  const wrapper = mount(WeComPage, {
    attachTo: document.body,
    global: {
      stubs: {
        MessagePanel: { methods: { canClose: () => true }, template: '<section data-testid="wecom-message-panel" />' }
      }
    }
  });
  wrappers.push(wrapper);
  await flushPromises();
  return wrapper;
}
function button(text: string) {
  return new DOMWrapper(
    Array.from(document.querySelectorAll('button')).find(item => item.textContent?.trim() === text)!
  );
}
beforeEach(() => {
  setActivePinia(createPinia());
  vi.resetAllMocks();
  vi.spyOn(ElMessage, 'warning').mockImplementation(() => ({ close: vi.fn() }));
  vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
  useAuthStore().applyAuthResponse({
    authenticated: true,
    user: {
      id: 1,
      username: 'admin',
      display_name: '管理员',
      is_superuser: true,
      employee: { id: 'admin', employee_code: 'ADMIN', display_name: '管理员', status: 'ACTIVE' },
      permissions: [],
      data_scope: 'ALL'
    }
  });
  api.getWeComConfig.mockResolvedValue({ data: { ...config }, etag: 'v1' });
  api.saveWeComConfig.mockImplementation(async (payload: WeComConfigWrite) => ({
    data: { ...config, ...payload },
    etag: 'v2'
  }));
  api.checkWeComConnection.mockResolvedValue({ data: { ...config, last_check_status: 'SUCCESS' }, etag: 'v3' });
  api.getWeComBindings.mockResolvedValue({ data: [], count: 0, page: 1, page_size: 20 });
  api.getWeComEmployees.mockResolvedValue([
    { id: 'employee', employee_code: 'EMP1', display_name: '已有员工', username: 'existing', etag: 'emp-v1' }
  ]);
  api.getWeComAudits.mockResolvedValue({ data: [], count: 0, page: 1, page_size: 20 });
});
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
  document.body.innerHTML = '';
  vi.restoreAllMocks();
});

describe('企业微信管理页', () => {
  it('外层关闭会确认未保存配置，取消保留凭据草稿', async () => {
    const wrapper = await render();
    expect(await wrapper.vm.canClose()).toBe(true);
    await wrapper.get('#wecom-secret').setValue('unsaved-fixture-secret');
    vi.mocked(ElMessageBox.confirm).mockRejectedValueOnce('cancel');
    expect(await wrapper.vm.canClose()).toBe(false);
    expect((wrapper.get('#wecom-secret').element as HTMLInputElement).value).toBe('unsaved-fixture-secret');
    vi.mocked(ElMessageBox.confirm).mockRejectedValueOnce('close');
    expect(await wrapper.vm.canClose()).toBe(false);
    expect(await wrapper.vm.canClose()).toBe(true);
    expect(api.saveWeComConfig).not.toHaveBeenCalled();
  });
  it('离开页面由统一的未保存提醒保护，只有真改过才提醒', async () => {
    const wrapper = await render();
    expect(hasAnyUnsavedChanges()).toBe(false);
    await wrapper.get('#wecom-secret').setValue('unsaved-fixture-secret');
    expect(hasAnyUnsavedChanges()).toBe(true);
  });
  it.each(['save', 'check'] as const)('%s进行中不能关闭，结束后解除保护', async operation => {
    let finish!: (value: { data: WeComConfig; etag: string }) => void;
    const method = operation === 'save' ? api.saveWeComConfig : api.checkWeComConnection;
    method.mockImplementationOnce(
      () =>
        new Promise(resolve => {
          finish = resolve;
        })
    );
    const wrapper = await render();
    await button(operation === 'save' ? '保存配置' : '检查连接').trigger('click');
    expect(await wrapper.vm.canClose()).toBe(false);
    expect(ElMessage.warning).toHaveBeenLastCalledWith('配置正在保存或检查连接，请稍候再关闭。');
    finish({ data: { ...config }, etag: 'finished' });
    await flushPromises();
    expect(await wrapper.vm.canClose()).toBe(true);
    expect(ElMessageBox.confirm).not.toHaveBeenCalled();
  });
  it('保留配置与消息标签，员工核对由独立员工管理入口承接', async () => {
    const wrapper = await render();
    expect(wrapper.findAll('[role="tab"]').map(item => item.text())).toEqual(['接入配置', '消息模板']);
    expect(wrapper.find('#wecom-tab-bindings').exists()).toBe(false);
    expect(document.body.querySelector('#wecom-user-id')).toBeNull();
    await button('进入员工管理 →').trigger('click');
    expect(push).toHaveBeenCalledWith({ name: 'employee-list' });
    expect(api.getWeComBindings).not.toHaveBeenCalled();
    expect(api.getWeComEmployees).not.toHaveBeenCalled();
    expect(api.bindWeComEmployee).not.toHaveBeenCalled();
  });
  it('删除绑定标签后键盘仍可在配置与消息之间循环切换', async () => {
    const wrapper = await render();
    await wrapper.get('[role="tablist"]').trigger('keydown', { key: 'ArrowRight' });
    expect(wrapper.get('#wecom-tab-messages').attributes('aria-selected')).toBe('true');
    expect(wrapper.find('[data-testid="wecom-message-panel"]').exists()).toBe(true);
    await wrapper.get('[role="tablist"]').trigger('keydown', { key: 'ArrowLeft' });
    expect(wrapper.get('#wecom-tab-config').attributes('aria-selected')).toBe('true');
  });
  it('工作台应用主页展示并复制ERP根网址，授权回调仍保留专用路径', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { clipboard: { writeText } });
    try {
      const wrapper = await render();
      const row = wrapper.findAll('.address-row').find(item => item.text().includes('工作台应用主页'))!;
      expect(row.get('.address-value').text()).toBe(config.erp_origin);
      await row.get('button').trigger('click');
      await flushPromises();
      expect(writeText).toHaveBeenCalledWith(config.erp_origin);
      expect(wrapper.text()).toContain(config.callback_url);
    } finally {
      vi.unstubAllGlobals();
    }
  });
  it('已保存的三项凭据绝不回显，只显示已配置，未修改时可检查连接', async () => {
    const wrapper = await render();
    expectNoCredentials(wrapper);
    for (const selector of Object.values(credentialFields)) {
      const input = wrapper.get(selector).element as HTMLInputElement;
      expect(input.type).toBe('password');
      expect(input.autocomplete).toBe('new-password');
      expect(input.closest('.el-form-item')?.textContent).toContain('已配置');
    }
    expect(wrapper.text()).not.toContain('有未保存的修改');
    expect(button('检查连接').attributes('disabled')).toBeUndefined();
    await button('检查连接').trigger('click');
    await flushPromises();
    expect(api.checkWeComConnection).toHaveBeenCalledWith('v1');
    expectNoCredentials(wrapper);
    expect(button('检查连接').attributes('disabled')).toBeUndefined();
  });
  it.each([
    ['secret', '应用 Secret'],
    ['callback_token', '消息回调 Token'],
    ['callback_aes_key', 'EncodingAESKey']
  ] as const)('%s读取失败明确提示并保留null快照，其他正常凭据仍显示已配置', async (field, label) => {
    api.getWeComConfig.mockResolvedValueOnce({
      data: { ...config, [field]: null, credential_read_errors: [field] },
      etag: 'broken-v1'
    });
    const wrapper = await render();
    const state = pageState(wrapper);
    expect(state.config.value![field]).toBeNull();
    expect(state.form[field]).toBe('');
    expect(wrapper.get('.credential-read-error').text()).toContain(`${label}读取失败`);
    expect(wrapper.get('.credential-read-error').text()).toContain('重新填写对应字段并保存');
    expect(wrapper.get(credentialFields[field]).element.closest('.el-form-item')?.textContent).toContain('读取失败');
    expect(wrapper.text()).not.toContain('有未保存的修改');
    for (const [key, selector] of Object.entries(credentialFields)) {
      if (key !== field)
        expect(wrapper.get(selector).element.closest('.el-form-item')?.textContent).toContain('已配置');
    }
  });
  it('登录凭据损坏时仍能关闭入口，留空不覆盖，替换成功后清除提示', async () => {
    const damaged = {
      ...config,
      enabled: true,
      secret: null,
      credential_read_errors: ['secret'],
      configuration_complete: false,
      last_check_status: 'SUCCESS'
    };
    api.getWeComConfig.mockResolvedValueOnce({ data: damaged, etag: 'broken-v1' });
    api.saveWeComConfig.mockResolvedValueOnce({ data: { ...damaged, enabled: false }, etag: 'broken-v2' });
    const wrapper = await render();
    expect(button('检查连接').attributes('disabled')).toBeDefined();
    const toggle = wrapper.get('[role="switch"]');
    expect(wrapper.get('.el-switch').classes()).not.toContain('is-disabled');
    await wrapper.get('.el-switch').trigger('click');
    await button('保存配置').trigger('click');
    await flushPromises();
    expect(api.saveWeComConfig.mock.calls[0]![0]).toMatchObject({ enabled: false });
    expect(api.saveWeComConfig.mock.calls[0]![0]).not.toHaveProperty('secret');
    expect(wrapper.get('.credential-read-error').text()).toContain('应用 Secret读取失败');
    expect(toggle.attributes('aria-checked')).toBe('false');
    await wrapper.get('#wecom-secret').setValue('recovered-secret');
    await button('保存配置').trigger('click');
    await flushPromises();
    expect(api.saveWeComConfig.mock.calls[1]![0]).toMatchObject({ enabled: false, secret: 'recovered-secret' });
    expect(api.saveWeComConfig.mock.calls[1]![1]).toBe('broken-v2');
    expect(wrapper.find('.credential-read-error').exists()).toBe(false);
    expect(valueOf(wrapper, '#wecom-secret')).toBe('');
    expect(button('检查连接').attributes('disabled')).toBeUndefined();
  });
  it('保存后清空凭据输入并使用新版本，再次保存不重复提交未变凭据', async () => {
    const wrapper = await render();
    await wrapper.get('#wecom-secret').setValue('new-secret');
    await wrapper.get('#wecom-token').setValue('newtoken');
    await wrapper.get('#wecom-aes').setValue('b'.repeat(43));
    await button('保存配置').trigger('click');
    await flushPromises();
    expect(api.saveWeComConfig).toHaveBeenCalledWith(
      expect.objectContaining({ secret: 'new-secret', callback_token: 'newtoken', callback_aes_key: 'b'.repeat(43) }),
      'v1'
    );
    for (const selector of Object.values(credentialFields)) expect(valueOf(wrapper, selector)).toBe('');
    expect(JSON.stringify(pageState(wrapper).config.value)).not.toContain('new-secret');
    expect(button('检查连接').attributes('disabled')).toBeUndefined();
    expect(wrapper.text()).toContain('仅保存凭据，本期不接收消息事件');
    await button('保存配置').trigger('click');
    await flushPromises();
    expect(api.saveWeComConfig.mock.calls[1]![1]).toBe('v2');
    for (const key of Object.keys(credentialFields))
      expect(api.saveWeComConfig.mock.calls[1]![0]).not.toHaveProperty(key);
  });
  it('版本冲突停止继续保存并允许重新读取', async () => {
    api.saveWeComConfig.mockRejectedValueOnce(
      new AxiosError('conflict', undefined, undefined, undefined, { status: 412 } as never)
    );
    const wrapper = await render();
    await wrapper.get('#wecom-secret').setValue('edited-secret');
    await button('保存配置').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('配置已被修改');
    expect(button('保存配置').attributes('disabled')).toBeDefined();
    expect((wrapper.get('#wecom-secret').element as HTMLInputElement).value).toBe('edited-secret');
    expect(wrapper.text()).not.toContain('配置已保存。');
    api.getWeComConfig.mockResolvedValueOnce({ data: { ...config, secret: 'server-new-secret' }, etag: 'v4' });
    await button('重新加载配置').trigger('click');
    await flushPromises();
    expect(button('保存配置').attributes('disabled')).toBeUndefined();
    expect(valueOf(wrapper, '#wecom-secret')).toBe('');
    expect(document.body.innerHTML).not.toContain('server-new-secret');
    expect(button('检查连接').attributes('disabled')).toBeUndefined();
    await button('保存配置').trigger('click');
    await flushPromises();
    expect(api.saveWeComConfig.mock.calls[1]![1]).toBe('v4');
  });
  it('保存失败保留编辑值且不显示成功，清空后恢复检查连接', async () => {
    api.saveWeComConfig.mockRejectedValueOnce(new Error('network'));
    const wrapper = await render();
    await wrapper.get('#wecom-token').setValue('editedtoken');
    expect(button('检查连接').attributes('disabled')).toBeDefined();
    await button('保存配置').trigger('click');
    await flushPromises();
    expect((wrapper.get('#wecom-token').element as HTMLInputElement).value).toBe('editedtoken');
    expect(wrapper.text()).not.toContain('配置已保存。');
    expect(api.saveWeComConfig.mock.calls[0]![0]).toMatchObject({ callback_token: 'editedtoken' });
    expect(api.saveWeComConfig.mock.calls[0]![0]).not.toHaveProperty('secret');
    expect(api.saveWeComConfig.mock.calls[0]![0]).not.toHaveProperty('callback_aes_key');
    await wrapper.get('#wecom-token').setValue('');
    expect(button('检查连接').attributes('disabled')).toBeUndefined();
  });
  it('凭据留空或填空格均保留原值，仍可检查连接', async () => {
    const wrapper = await render();
    await wrapper.get('#wecom-secret').setValue('');
    await wrapper.get('#wecom-token').setValue('   ');
    await wrapper.get('#wecom-aes').setValue('');
    expect(wrapper.text()).not.toContain('有未保存的修改');
    expect(button('检查连接').attributes('disabled')).toBeUndefined();
    await button('检查连接').trigger('click');
    await flushPromises();
    expect(api.checkWeComConnection).toHaveBeenCalledWith('v1');
    expect(api.saveWeComConfig).not.toHaveBeenCalled();
    expectNoCredentials(wrapper);
  });
  it('重新打开页面仍不显示凭据，也不写入浏览器存储或认证状态', async () => {
    const first = await render();
    first.unmount();
    wrappers.splice(wrappers.indexOf(first), 1);
    const wrapper = await render();
    expect(api.getWeComConfig).toHaveBeenCalledTimes(2);
    expectNoCredentials(wrapper);
    for (const credential of Object.values(savedCredentials)) {
      expect(JSON.stringify(localStorage)).not.toContain(credential);
      expect(JSON.stringify(sessionStorage)).not.toContain(credential);
      expect(JSON.stringify(useAuthStore().$state)).not.toContain(credential);
    }
  });
  it('卸载清除编辑值和保存快照，迟到响应不能重新写入', async () => {
    let finishCheck!: (value: { data: WeComConfig; etag: string }) => void;
    api.checkWeComConnection.mockImplementationOnce(
      () =>
        new Promise(resolve => {
          finishCheck = resolve;
        })
    );
    const wrapper = await render();
    const state = pageState(wrapper);
    await wrapper.get('#wecom-secret').setValue('unsaved-fixture-secret');
    await wrapper.get('#wecom-secret').setValue('');
    await button('检查连接').trigger('click');
    wrapper.unmount();
    wrappers.splice(wrappers.indexOf(wrapper), 1);
    for (const key of Object.keys(credentialFields) as (keyof typeof credentialFields)[]) {
      expect(state.form[key]).toBe('');
    }
    expect(state.config.value).toBeUndefined();
    finishCheck({ data: { ...config, last_check_status: 'SUCCESS' }, etag: 'v5' });
    await flushPromises();
    expect(state.config.value).toBeUndefined();
    for (const key of Object.keys(credentialFields) as (keyof typeof credentialFields)[])
      expect(state.form[key]).toBe('');
  });
  it('普通员工不能读取管理配置', async () => {
    useAuthStore().user!.is_superuser = false;
    const wrapper = await render();
    expect(wrapper.text()).toContain('无企业微信管理权限');
    expect(api.getWeComConfig).not.toHaveBeenCalled();
  });
  it('错误的回调密钥格式不发请求，空白输入允许保留旧值', async () => {
    const wrapper = await render();
    await wrapper.get('#wecom-aes').setValue('short');
    await button('保存配置').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('43 位');
    expect(api.saveWeComConfig).not.toHaveBeenCalled();
    await wrapper.get('#wecom-aes').setValue(' ');
    await wrapper.get('#wecom-token').setValue(' ');
    await wrapper.get('#wecom-secret').setValue(' ');
    await button('保存配置').trigger('click');
    await flushPromises();
    expect(api.saveWeComConfig).toHaveBeenCalledTimes(1);
    for (const key of Object.keys(credentialFields))
      expect(api.saveWeComConfig.mock.calls[0]![0]).not.toHaveProperty(key);
  });
  it('配置页保留操作记录入口并显示审计空态', async () => {
    await render();
    await button('操作记录').trigger('click');
    await flushPromises();
    expect(api.getWeComAudits).toHaveBeenCalledWith(1);
    expect(document.body.querySelector('[role="dialog"][aria-label="操作记录"]')).not.toBeNull();
    expect(document.body.textContent).toContain('暂无操作记录');
  });
  it('操作记录读取失败可重试，并展示通讯录人工核对动作', async () => {
    api.getWeComAudits.mockRejectedValueOnce(new Error('network'));
    await render();
    await button('操作记录').trigger('click');
    await flushPromises();
    expect(document.body.textContent).toContain('无法读取操作记录');
    api.getWeComAudits.mockResolvedValueOnce({
      data: [
        {
          id: 'audit',
          action: 'DIRECTORY_MATCH',
          result: 'SUCCESS',
          user_id: 'member',
          employee_name: '已核对员工',
          actor_name: '管理员',
          message: '身份已核对',
          occurred_at: '2026-10-21T00:00:00Z'
        }
      ],
      count: 1,
      page: 1,
      page_size: 20
    });
    await button('重试').trigger('click');
    await flushPromises();
    expect(document.body.textContent).toContain('人工核对员工');
    expect(document.body.textContent).toContain('身份已核对');
  });
});
