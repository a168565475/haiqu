let frame: HTMLIFrameElement | undefined;
let url = '';

/** 直接弹出浏览器的打印窗口；浏览器不让在页面里打印时，在新窗口打开 */
export function printPdf(blob: Blob) {
  frame?.remove();
  if (url) URL.revokeObjectURL(url);
  url = URL.createObjectURL(blob);
  const target = document.createElement('iframe');
  target.title = '打印';
  target.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0;';
  target.addEventListener('load', () => {
    try {
      target.contentWindow!.focus();
      target.contentWindow!.print();
    } catch {
      window.open(url, '_blank');
    }
  });
  target.src = url;
  document.body.append(target);
  frame = target;
}
