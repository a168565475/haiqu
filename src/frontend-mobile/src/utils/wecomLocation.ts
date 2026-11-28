import { apiClient } from '@/utils/request'
import type { Coordinates } from '@/api/attendancePunch'

interface Signature { corpId: string; timestamp: number; nonceStr: string; signature: string }
interface WeComSDK {
  register(config: {
    corpId: string
    jsApiList: string[]
    getConfigSignature: (url: string) => Promise<Signature>
  }): void
  getLocation(options: { type: 'gcj02' }): Promise<Coordinates>
}
declare global { interface Window { ww?: WeComSDK } }

let loading: Promise<WeComSDK> | undefined

function loadSDK() {
  if (window.ww) return Promise.resolve(window.ww)
  if (loading) return loading
  loading = new Promise<WeComSDK>((resolve, reject) => {
    const script = document.createElement('script')
    const timer = window.setTimeout(failed, 12000)
    function failed() {
      window.clearTimeout(timer)
      loading = undefined
      script.remove()
      reject(new Error('企业微信定位组件加载失败，请检查网络后重试'))
    }
    script.src = 'https://wwcdn.weixin.qq.com/node/wework/wwopen/js/wecom-jssdk-2.4.0.js'
    script.onload = () => {
      window.clearTimeout(timer)
      if (window.ww) resolve(window.ww)
      else failed()
    }
    script.onerror = failed
    document.head.appendChild(script)
  })
  return loading
}

export async function getCurrentPunchLocation(): Promise<Coordinates> {
  const sdk = await loadSDK()
  const pageUrl = window.location.href.split('#')[0]!
  const sign = async (url: string) => (
    await apiClient.post<{ data: Signature }>('/api/v1/wecom/attendance-location-signature/', { url })
  ).data.data
  const signature = await sign(pageUrl)
  sdk.register({
    corpId: signature.corpId,
    jsApiList: ['getLocation'],
    getConfigSignature: async url => url === pageUrl ? signature : sign(url),
  })
  let timer: number | undefined
  try {
    const result = await Promise.race([
      sdk.getLocation({ type: 'gcj02' }),
      new Promise<never>((_, reject) => {
        timer = window.setTimeout(() => reject(new Error('定位超时，请检查手机定位后重试')), 30000)
      }),
    ])
    if (!Number.isFinite(result?.latitude) || !Number.isFinite(result?.longitude)) {
      throw new Error('未取得有效位置，请检查手机定位后重试')
    }
    return { latitude: result.latitude, longitude: result.longitude }
  } catch (error) {
    const message = String((error as { errMsg?: string })?.errMsg || (error as Error)?.message || error)
    if (/cancel|denied|deny|unauthoriz/i.test(message)) {
      throw new Error('请允许企业微信使用手机定位，再重新打卡')
    }
    if (/config|signature|domain|register|permission value|function not exist/i.test(message)) {
      throw new Error('企业微信定位配置未就绪，请管理员检查应用可信域名和定位授权')
    }
    if (error instanceof Error && /定位超时|未取得有效位置/.test(message)) throw error
    throw new Error('定位失败，请检查企业微信定位权限和网络后重试')
  } finally {
    window.clearTimeout(timer)
  }
}
