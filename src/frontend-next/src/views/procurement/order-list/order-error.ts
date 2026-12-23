import { errorResponse, listErrorMessage } from '../list-error';

export function orderErrorMessage(error: unknown, fallback: string): string {
  if (errorResponse(error)?.status === 403) return '当前账号没有查看采购订单的权限。';
  return listErrorMessage(error, fallback);
}
