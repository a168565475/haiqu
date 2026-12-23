import { formatDate } from './format';

export function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

/** 列表导出文件名：客户列表_2026-12-22.csv */
export function exportFilename(title: string) {
  return `${title}_${formatDate(new Date().toISOString())}.csv`;
}
