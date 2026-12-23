// 密码、扫码及已有会话共用同一套回跳校验。Vue Router 已解析外层查询参数。
export function resolveSafeRedirect(redirect: unknown): string {
  if (
    typeof redirect !== 'string' ||
    !redirect.startsWith('/') ||
    redirect.startsWith('//') ||
    /[\\\u0000-\u001f\u007f]/.test(redirect) ||
    /^\/(?:login|auth|api|admin)(?:[/?#]|$)/.test(redirect)
  ) return '/'

  if (redirect.startsWith('/kb/')) {
    // 知识库需整页导航，避免浏览器规范化路径后越出 /kb/。保留原始查询串和片段。
    let path: string
    try { path = decodeURIComponent(redirect.split(/[?#]/, 1)[0]) }
    catch { return '/' }
    if (/[\\\u0000-\u0020\u007f]/.test(path) || /\/\.{1,2}(?:\/|$)/.test(path)) return '/'
  }
  return redirect
}
