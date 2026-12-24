/** 页面上某一处；还没显示时返回空，亮框会等它出来 */
export const find = (selector: string) => () => document.querySelector(selector);

/** 名称里可能有引号，比如 1/2"，要转义后才能放进选择器 */
export const labelled = (label: string) => `[aria-label="${label.replace(/["\\]/g, '\\$&')}"]`;

/** 按名称找下拉框。展开的选项列表也带同样的名称，只认输入框 */
export const selectBox =
  (label: string, area = '') =>
  () =>
    document.querySelector(`${area} input${labelled(label)}`)?.closest('.el-select');

/** 按名称找输入框、日期框 */
export const inputBox =
  (label: string, area = '') =>
  () =>
    document
      .querySelector(`${area} :is(input, textarea)${labelled(label)}`)
      ?.closest(':is(.el-input, .el-textarea, .el-date-editor)');

/** 名称里含某几个字、现在能填的第一个输入框，比如“退货数量” */
export const firstInput = (text: string, area: string) => () =>
  document.querySelector(`${area} input[aria-label*="${text}"]:not(:disabled)`);

/** 某个内容所在窗口的主按钮 */
export const windowButton = (content: string) => () =>
  document.querySelector(content)?.closest('.el-dialog')?.querySelector('.el-dialog__footer .el-button--primary');
