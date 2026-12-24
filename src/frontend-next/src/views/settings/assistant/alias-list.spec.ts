import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/assistant';
import type { AssistantCompanyAlias } from '@/types/assistant';
import AliasList from './modules/alias-list.vue';

vi.mock('@/api/assistant');
const mocked = vi.mocked(api);
const proposed: AssistantCompanyAlias = {
  id: 'a1',
  phrase: '大黑管',
  meaning: '黑色圆管',
  status: 'PROPOSED',
  status_label: '待审核',
  created_at: '2026-12-24T06:00:00Z',
  last_used_at: null,
  proposer: '林示例',
  reviewer: '',
  reviewed_at: null
};

async function open(rows: AssistantCompanyAlias[]) {
  mocked.fetchCompanyAliases.mockResolvedValue(rows);
  mount(AliasList, { global: { plugins: [ElementPlus] }, attachTo: document.body });
  await flushPromises();
  return async (text: string) => {
    [...document.querySelectorAll('button')].find(button => button.textContent?.trim() === text)!.click();
    await flushPromises();
  };
}

describe('公司叫法', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    document.body.innerHTML = '';
  });

  it('可以改了名称再通过', async () => {
    const press = await open([proposed]);
    await press('审核');
    const input = document.querySelectorAll<HTMLInputElement>('.el-form input')[1];
    input.value = '黑色 圆管 20';
    input.dispatchEvent(new Event('input'));
    await flushPromises();
    await press('通过');
    expect(mocked.reviewCompanyAlias).toHaveBeenCalledWith('a1', {
      approve: true,
      phrase: '大黑管',
      meaning: '黑色 圆管 20'
    });
    expect(mocked.fetchCompanyAliases).toHaveBeenCalledTimes(2);
  });

  it('可以不通过', async () => {
    const press = await open([proposed]);
    await press('审核');
    await press('不通过');
    expect(mocked.reviewCompanyAlias).toHaveBeenCalledWith('a1', { approve: false });
  });

  it('已通过的能改能删，没有“不通过”', async () => {
    const press = await open([{ ...proposed, status: 'APPROVED', status_label: '全厂可用', reviewer: '陈示例' }]);
    await press('修改');
    expect(document.body.textContent).not.toContain('不通过');
    expect(document.body.textContent).toContain('删除');
  });
});
