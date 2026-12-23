import { apiErrorMessage, downloadErrorMessage } from '@/utils/api-error';

const text = { fallback: '生产任务单加载失败。' };

export const taskErrorMessage = (error: unknown) => apiErrorMessage(error, text);
export const taskExportErrorMessage = (error: unknown) => downloadErrorMessage(error, text);
