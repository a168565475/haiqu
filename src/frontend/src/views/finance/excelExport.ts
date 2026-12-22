import { ref } from 'vue'
import { isAxiosError } from 'axios'
import { ElMessage } from 'element-plus'
import { ledgerRequestError } from './supplierLedgerDisplay'

/** 下载后端生成的 Excel；导出中忽略重复点击。 */
export function useExcelExport() {
  const exporting = ref(false)

  async function exportExcel(load: () => Promise<Blob>, filename: string) {
    if (exporting.value) return
    exporting.value = true
    try {
      const url = URL.createObjectURL(await load())
      const link = document.createElement('a')
      link.href = url
      link.download = filename.replace(/[\\/:*?"<>|]/g, '_')
      document.body.appendChild(link)
      link.click()
      link.remove()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (cause) {
      // 按文件下载时，错误内容也是 Blob，先还原成 JSON 才能读到原因。
      if (isAxiosError(cause) && cause.response?.data instanceof Blob) {
        try { cause.response.data = JSON.parse(await cause.response.data.text()) } catch { /* 使用默认提示。 */ }
      }
      ElMessage.error(ledgerRequestError(cause, '导出失败，请重试。'))
    } finally {
      exporting.value = false
    }
  }

  return { exporting, exportExcel }
}
