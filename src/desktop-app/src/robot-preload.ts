// 小窗只消费主进程确认过的状态。页面没有脚本，也没有对外暴露的接口。
if (process.isMainFrame && location.protocol === 'file:') {
  const { ipcRenderer: ipc } = require('electron') as typeof import('electron')
  window.addEventListener('DOMContentLoaded', () => {
    const root = document.querySelector<HTMLElement>('#robot')!
    const picture = document.querySelector('img')!
    const badge = document.querySelector('span')!
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
    let face = ''
    let sequence = 0
    let timer: ReturnType<typeof setTimeout> | undefined
    let pointer: number | undefined

    function still() {
      clearTimeout(timer)
      picture.onload = null
      picture.onerror = null
      if (face) picture.src = face + '.webp'
    }

    reduced.addEventListener('change', () => {
      if (reduced.matches) still()
    })
    ipc.on('robot:state', (_, state: { face: string, count: number } | null, animate: boolean) => {
      root.hidden = !state
      badge.textContent = state?.count ? (state.count > 999 ? '999+' : String(state.count)) : ''
      if (!state) {
        pointer = undefined
        face = ''
        still()
        picture.src = 'idle.webp'
        return
      }
      if (!animate && face === state.face) return
      face = state.face
      // 两张原图各帧时长之和。unread 原图会无限循环，answered 缓存后不会自行重播。
      const duration = face === 'answered' ? 3000 : face === 'unread' ? 10200 : 0
      if (!animate || !duration || reduced.matches) return still()
      clearTimeout(timer)
      picture.onload = () => { timer = setTimeout(still, duration) }
      picture.onerror = still
      picture.src = 'live/' + face + '.webp?play=' + ++sequence
    })

    root.addEventListener('pointerdown', event => {
      if (event.button !== 0 || pointer !== undefined) return
      pointer = event.pointerId
      root.setPointerCapture(pointer)
      ipc.send('robot:pointer', 'down')
    })
    root.addEventListener('pointermove', event => {
      if (event.pointerId === pointer) ipc.send('robot:pointer', 'move')
    })
    function end(event: PointerEvent, phase: 'up' | 'cancel') {
      if (event.pointerId !== pointer) return
      pointer = undefined
      ipc.send('robot:pointer', phase)
    }
    root.addEventListener('pointerup', event => end(event, 'up'))
    root.addEventListener('pointercancel', event => end(event, 'cancel'))
    root.addEventListener('lostpointercapture', event => end(event, 'cancel'))
  }, { once: true })
}
