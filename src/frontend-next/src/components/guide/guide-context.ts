/** 引导自己记着的东西，步骤据此决定说什么 */
export interface GuideContext {
  /** 用户正在填或刚填过的那一行 */
  line: number;
  /** 用户说过“好了”或“不用”的步骤 */
  settled: ReadonlySet<string>;
  settle: (key: string) => void;
  /** 光标离开输入框，引导就会去下一步 */
  release: () => void;
  /** 换一张单；不能换时没有 */
  changeDoc?: () => void;
}
