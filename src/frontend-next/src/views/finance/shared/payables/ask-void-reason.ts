import { ElMessageBox } from 'element-plus';

/** 作废前填写原因；取消时返回空文本 */
export async function askVoidReason(title: string) {
  try {
    const { value } = await ElMessageBox.prompt('请输入作废原因：', title, {
      confirmButtonText: '确认作废',
      cancelButtonText: '取消',
      inputPattern: /\S+/,
      inputErrorMessage: '请填写作废原因'
    });
    return value.trim();
  } catch {
    return '';
  }
}
