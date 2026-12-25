/** 后端读得了的文件；PDF 和图片只能原样发，要另外开放并本人同意 */
const TEXT = ['xlsx', 'xlsm', 'xls', 'csv', 'docx', 'txt'];
const ORIGINALS = ['pdf', 'png', 'jpg', 'jpeg'];
export const MAX_FILES = 5;
const MAX_BYTES = 10 * 1024 * 1024;

const extension = (name: string) => name.split('.').pop()?.toLowerCase() ?? '';

export const isOriginal = (name: string) => ORIGINALS.includes(extension(name));

export const acceptedFiles = (originals: boolean) =>
  [...TEXT, ...(originals ? ORIGINALS : [])].map(item => `.${item}`).join(',');

/** 不能传的原因；能传返回空 */
export function fileProblem(file: File, originals: boolean) {
  const type = extension(file.name);
  if (ORIGINALS.includes(type) && !originals) return 'PDF 和图片还没有开放';
  if (!TEXT.includes(type) && !ORIGINALS.includes(type)) return '只能传 Excel、CSV、Word（docx）和文本文件';
  if (!file.size) return '文件是空的';
  return file.size > MAX_BYTES ? '文件不能超过 10 MB' : '';
}

export function fileSize(bytes: number) {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
