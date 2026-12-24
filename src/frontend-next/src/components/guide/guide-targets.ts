/** 页面上某一处；还没显示时返回空，亮框会等它出来 */
export const find = (selector: string) => () => document.querySelector(selector);

/** 按名称找下拉框。展开的选项列表也带同样的名称，只认输入框 */
export const selectBox =
  (label: string, area = '') =>
  () =>
    document.querySelector(`${area} input[aria-label="${label}"]`)?.closest('.el-select');

/** 按名称找输入框、日期框 */
export const inputBox =
  (label: string, area = '') =>
  () =>
    document
      .querySelector(`${area} :is(input, textarea)[aria-label="${label}"]`)
      ?.closest(':is(.el-input, .el-textarea, .el-date-editor)');

/** 某个内容所在窗口的主按钮 */
export const windowButton = (content: string) => () =>
  document.querySelector(content)?.closest('.el-dialog')?.querySelector('.el-dialog__footer .el-button--primary');
