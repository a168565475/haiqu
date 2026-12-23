import { vi } from 'vitest';

/** 各用例文件用 vi.mock 引用这里的替身，再按用例改返回值 */
export const route = { name: '', params: {} as Record<string, string>, query: {} as Record<string, string> };

export const api = {
  options: vi.fn(),
  products: vi.fn(),
  requirements: vi.fn(),
  detail: vi.fn(),
  direct: vi.fn(),
  push: vi.fn(),
  replace: vi.fn(),
  create: vi.fn(),
  update: vi.fn(),
  submit: vi.fn()
};

export const routerMock = {
  useRoute: () => route,
  useRouter: () => ({ push: api.push, replace: api.replace, back: vi.fn() })
};

export const authMock = {
  useAuthStore: () => ({
    user: { id: 1, is_superuser: true, employee: { id: 'recipient-1' } },
    identityReady: true,
    identityGeneration: 0,
    identityRequestGeneration: 0,
    identityVersion: null,
    hasPermission: () => true
  })
};

export const issueApiMock = {
  materialIssueProductImageUrl: (taskId: string, fileId: string) =>
    `/api/v1/material-issues/product-images/${taskId}/${fileId}/`,
  fetchMaterialIssueOptions: api.options,
  fetchEligibleMaterialIssueProducts: api.products,
  fetchMaterialRequirements: api.requirements,
  fetchMaterialIssue: api.detail,
  issueMaterialsDirectly: api.direct,
  createMaterialIssue: api.create,
  updateMaterialIssue: api.update,
  submitMaterialIssue: api.submit
};
