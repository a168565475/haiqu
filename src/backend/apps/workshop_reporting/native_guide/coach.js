(() => {
  const ctx = window.__HQ_TRAINING__
  const key = 'hq-real-tour-' + ctx.nonce
  const device = () => location.pathname.startsWith('/m/') ? 'mobile' : 'desktop'
  const approvalCourses = new Set(['wage','cutting-wage','issue','semi','cutting-receipt','finished'])
  let state = JSON.parse(sessionStorage.getItem(key) || 'null')
  let courses = [], stepTarget, focusEvent, timer, busy = false, waiting = false, lastPlace = '', absentSince = 0
  let card, menu, head, progress, hint, why, explanation, ack, nav, mask, pointer, pickerWheel, lastClip
  let intro
  let freeRoots = [], noteAnchor = null, suggestedControl = null
  const saved = () => sessionStorage.setItem(key, JSON.stringify(state))
  const node = (tag, text) => {const e=document.createElement(tag);if(text)e.textContent=text;return e}
  const cursor = () => state?.steps?.[state.i]
  const where = () => location.pathname + location.search
  const metal = ctx.workshop === 'METAL', assembly = ctx.workshop === 'ASSEMBLY'
  const introductions = {
    wage: ['工价就是做一道工序能挣多少钱。以后报工，会按这里定的单价和完成量算工资。',
      metal ? '选管件和工序，填上每做一次的单价，再提交。' :
        assembly ? '选装配工价方案，分别填好每道工序的单价。' : '选车缝工价方案，找到缝制部位，填好这道工序的单价。'],
    'cutting-wage': ['裁剪按套计价。先说清楚哪些裁片算一套，后面才能按套数算工钱。',
      '选好组成一套的裁片，填上做完一套的工价。'],
    issue: ['领料是告诉仓库，这张生产任务单要用什么、领多少。',
      metal ? '选领料人和要加工的原管，按根填数量，再提交申请。' :
        assembly ? '选领料人和要装配的半成品，填好数量，再提交申请。' : '选领料人和要缝的裁片，填好数量，再提交申请。'],
    report: ['报工要记清楚谁做了哪道工序、做了多少，才能把工钱算到本人名下。',
      assembly ? '给同一道工序选两名员工，分别填装配线和完成次数，再一起提交。' : '找到任务单和工序，选实际做工的员工，填完成次数并提交。'],
    assign: ['派工是提前分好谁做什么。员工下班填数量时，就能看到分给自己的任务。',
      assembly ? '给两名员工派同一道工序，选好各自的装配线，保存派工。' : '选员工、任务单和工序，核对后保存派工。'],
    review: ['员工填好数量后，还要由你核实，才能记入报工单。',
      '打开今日报工记录，按任务单核对每个人的工序和数量，再整单提交。'],
    semi: ['这道工做完了，要把加工好的部件交进半成品仓，方便下一道工序领用。',
      metal ? '找到加工好的管件，看可入库的支数，填本次交仓数量并提交。' : '找到缝好的部件，核对可入库数量，填本次交仓数量并提交。'],
    'cutting-report': ['裁好的套数要记在实际做工的员工名下，才能按刚定的裁剪工价计件。',
      '选裁剪工序和员工，填完成量并提交。接下来再把裁片交仓。'],
    'cutting-receipt': ['报工记的是谁做了多少，交仓记的是仓库收到了多少裁片。',
      '核对裁片，填好本次交仓数量并提交。仓库收货后，车缝就可以领用。'],
    finished: ['装配好的产品要交进成品仓，仓库才能知道这张单有多少成品可用。',
      '找到这张任务单，核对可入库数量，填好本次交仓数量并提交。'],
  }
  function showIntroduction() {
    if (intro?.open) return
    release()
    intro=node('dialog');intro.id='hq-coach-intro'
    const body=node('div');body.className='intro-body'
    const bar=node('header'), main=node('main')
    const number=courses.findIndex(item=>item.id===state.id)+1
    const cuttingReport=state.id==='cutting-receipt' && state.i<courses[number-1].prepareAt
    const kicker=node('span',`第 ${number} / ${courses.length} 项练习`);kicker.className='intro-kicker'
    const exit=card.querySelector('a').cloneNode(true)
    bar.append(kicker,exit)
    const receipt=state.i===0 ? state.previousResult : ''
    const result=node('p',receipt);result.className='intro-result';result.hidden=!receipt
    const title=node('h2',cuttingReport?'裁剪报工':state.title);title.id='hq-intro-title'
    const [purpose,task]=introductions[cuttingReport?'cutting-report':state.id] || [cursor().why,cursor().hint]
    const why=node('p',purpose);why.className='intro-purpose';why.id='hq-intro-purpose'
    const action=node('p',task);action.className='intro-task'
    const label=node('b','这次要做');action.prepend(label)
    const simulation=node('p','模拟练习，只记录在练习副本里。');simulation.className='intro-simulation'
    const startButton=node('button','下一步，开始练习');startButton.className='intro-start';startButton.type='button'
    startButton.onclick=()=>{
      state.introPending=false;saved()
      intro.close();intro.remove();intro=null
      refresh()
    }
    main.append(result,title,why,action,simulation,startButton);body.append(bar,main);intro.append(body)
    intro.setAttribute('aria-labelledby',title.id);intro.setAttribute('aria-describedby',why.id)
    intro.addEventListener('cancel',event=>event.preventDefault())
    document.body.append(intro);intro.showModal();startButton.focus({preventScroll:true})
  }
  function release() {
    if (stepTarget) stepTarget.removeAttribute('data-hq-focus')
    stepTarget=pickerWheel=focusEvent=null
    freeRoots=[]
    pointer?.removeAttribute('data-side')
    if(mask&&lastClip!=='none')mask.style.clipPath=lastClip='none'
  }
  const csrf = () => document.cookie.split('; ').find(c=>c.startsWith(ctx.csrfCookieName+'='))?.slice(ctx.csrfCookieName.length+1)||''
  function post(path, data) {
    return fetch('/__training__/'+path+'/',{method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':csrf()},body:JSON.stringify(data)})
  }
  function showMenu() {
    if(busy)return
    if(menu.matches(':popover-open')){menu.hidePopover();return}
    menu.replaceChildren(node('h2','选择要练的操作'))
    for(const item of courses){
      const b=node('button',item.title+(ctx.completed.includes(item.id)?'　✓':''))
      b.dataset.courseId=item.id
      if(ctx.completed.includes(item.id))b.disabled=true
      const needed=(item.requires||[]).find(id=>!ctx.completed.includes(id))
      if(needed){b.disabled=true;b.textContent+='　先练'+(courses.find(p=>p.id===needed)?.title||'前一项')}
      b.onclick=()=>{menu.hidePopover();start(item,true)}
      menu.append(b)
    }
    const close=node('button','回到当前页');close.onclick=()=>menu.hidePopover();menu.append(close);menu.showPopover()
  }
  function install() {
    if(card)return
    card = node('aside');card.id='hq-coach';card.popover='manual'
    const bar=node('header');progress=node('span');progress.className='coach-progress'
    nav=node('button','换一项');nav.onclick=showMenu
    const exit=node('a','退出练习');exit.href=ctx.exitUrl;exit.target='_top'
    bar.append(progress,nav,exit)
    head=node('h2');head.id='hq-coach-title';card.setAttribute('aria-labelledby',head.id)
    hint=node('strong');hint.setAttribute('aria-live','polite')
    explanation=node('p');explanation.className='coach-explanation';explanation.id='hq-coach-explanation';explanation.hidden=true
    hint.setAttribute('aria-describedby',explanation.id)
    why=node('span');why.className='coach-why'
    explanation.append(node('b','为什么'),why)
    ack=node('button');ack.className='ack';ack.hidden=true
    const simulation=node('p','模拟练习，可以放心试。操作只记在练习副本，不产生正式业务单据。')
    simulation.className='coach-simulation'
    card.append(bar,head,hint,explanation,simulation,ack)
    menu=node('section');menu.id='hq-coach-menu';menu.popover='auto'
    mask=node('div');mask.id='hq-coach-mask';mask.popover='manual';mask.setAttribute('aria-hidden','true')
    pointer=node('div');pointer.id='hq-coach-pointer';pointer.popover='manual'
    pointer.setAttribute('aria-hidden','true');pointer.append(node('span','👈'))
    document.body.append(mask,pointer,card,menu);mask.showPopover();pointer.showPopover();card.showPopover()
    menu.addEventListener('toggle',place)
    for(const type of ['pointerdown','pointerup','mousedown','mouseup','touchstart','touchend','click','auxclick','contextmenu','keydown','keyup']){
      window.addEventListener(type,guard,{capture:true,passive:false})
    }
    const observer=new MutationObserver(()=>{
      if(!timer)timer=setTimeout(()=>{timer=0;refresh()},45)
    })
    observer.observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['open','class','aria-expanded','aria-selected','aria-hidden','disabled','hidden']})
    window.addEventListener('scroll',place,true);window.addEventListener('resize',revealAfterResize)
    window.visualViewport?.addEventListener('resize',revealAfterResize)
    window.visualViewport?.addEventListener('scroll',place)
    setInterval(refresh,500)
  }
  function mountCoach(step, el) {
    // 在同一工序内点「填好了」时保留弹层，转到下一行时再收起。
    const previousPopup = mask.closest('.wr-report-quantity-popover')
    const parent = el?.closest('.wr-report-quantity-popover')
      || [...document.querySelectorAll('dialog[open]')].at(-1) || document.body
    const anchors = step?.noteBefore ? visibleElements(step.noteBefore) : []
    const anchor = anchors.find(el => el.closest('.el-dialog,dialog[open],[aria-modal="true"]')) || anchors[0]
    const moved = mask.parentElement !== parent
    if (moved) {
      if (mask.matches(':popover-open')) mask.hidePopover()
      if (pointer.matches(':popover-open')) pointer.hidePopover()
      parent.append(mask, pointer, menu)
      mask.showPopover()
      pointer.showPopover()
    }
    if (anchor) {
      if (anchor !== noteAnchor || !card.isConnected) {
        if (card.matches(':popover-open')) card.hidePopover()
        card.removeAttribute('popover')
        card.classList.add('coach-inline')
        card.removeAttribute('style')
        anchor.before(card)
        noteAnchor = anchor
        card.scrollIntoView({block: 'nearest'})
      }
    } else if (noteAnchor || moved || card.parentElement !== parent || !card.matches(':popover-open')) {
      if (card.matches(':popover-open')) card.hidePopover()
      noteAnchor = null
      lastPlace = ''
      card.classList.remove('coach-inline')
      card.popover = 'manual'
      parent.append(card)
      card.showPopover()
    }
    if (previousPopup && moved && el) {
      previousPopup.querySelector('.wr-report-employee-columns')?.dispatchEvent(new Event('hq-guide-leave-quantities'))
      if (el.matches('input:not(:disabled):not([readonly])')) el.focus({preventScroll:true})
    }
  }
  function guard(e){
    const choosing=menu.matches(':popover-open')
    const allowed=intro?.open?[intro]:choosing?[menu]:[card,stepTarget,pickerWheel,...freeRoots].filter(Boolean)
    if(e.type==='keydown'&&e.key==='Tab'){
      const selector='button:not(:disabled),a[href],input:not(:disabled),select:not(:disabled),textarea:not(:disabled),[tabindex]'
      const controls=[...new Set(allowed.flatMap(root=>[root,...root.querySelectorAll(selector)]))]
        .filter(el=>el.matches(selector)&&el.getClientRects().length&&getComputedStyle(el).visibility==='visible')
      if(controls.length){
        const i=controls.indexOf(document.activeElement)
        const next=i<0?(e.shiftKey?controls.length-1:0):(i+(e.shiftKey?-1:1)+controls.length)%controls.length
        controls[next].focus({preventScroll:!noteAnchor})
      }
    }else if(choosing&&e.key==='Escape'){
      if(e.type==='keydown'){menu.hidePopover();nav.focus()}
    }else if(e.key!=='Escape'&&allowed.some(el=>e.composedPath().includes(el)))return
    e.preventDefault();e.stopImmediatePropagation()
  }
  function opening(rect){
    const x=Math.max(0,rect.left-3), y=Math.max(0,rect.top-3)
    const right=Math.min(innerWidth,rect.right+3), bottom=Math.min(innerHeight,rect.bottom+3)
    return x<right&&y<bottom?`M${x} ${y}V${bottom}H${right}V${y}Z`:''
  }
  function visibleRect(el) {
    let {left, top, right, bottom} = el.getBoundingClientRect()
    for (let parent = el.parentElement; parent && parent !== document.body; parent = parent.parentElement) {
      const style = getComputedStyle(parent)
      if (style.overflowX === 'visible' && style.overflowY === 'visible') continue
      const box = parent.getBoundingClientRect()
      if (style.overflowX !== 'visible') { left = Math.max(left, box.left); right = Math.min(right, box.right) }
      if (style.overflowY !== 'visible') { top = Math.max(top, box.top); bottom = Math.min(bottom, box.bottom) }
    }
    left = Math.max(0, left); right = Math.min(innerWidth, right)
    top = Math.max(0, top); bottom = Math.min(innerHeight, bottom)
    if (left < right && top < bottom) return {left, right, top, bottom}
  }
  function freeOpenings(roots) {
    const rects = [...new Set(roots)].map(visibleRect).filter(Boolean)
    // 弹出的选项会与底下的表单重叠，必须取开口并集，否则交叠处又被遮住。
    const edges = [...new Set(rects.flatMap(rect => [rect.left, rect.right]))].sort((a,b) => a-b)
    let holes = ''
    for (let i = 1; i < edges.length; i++) {
      const left = edges[i-1], right = edges[i]
      const strip = rects.filter(r => r.left < right && r.right > left).sort((a,b) => a.top-b.top)
      for (let j = 0; j < strip.length; j++) {
        const top = strip[j].top
        let bottom = strip[j].bottom
        while (j+1 < strip.length && strip[j+1].top <= bottom) bottom = Math.max(bottom, strip[++j].bottom)
        holes += `M${left} ${top}V${bottom}H${right}V${top}Z`
      }
    }
    return holes
  }
  function followOpening(el){
    // 抽屉或弹窗进场时，开口跟着原控件移动，动画结束就停止逐帧定位。
    const animations=document.getAnimations().filter(a=>a.effect?.target instanceof Element&&a.effect.target.contains(el)&&Number.isFinite(a.effect.getComputedTiming().endTime))
    function align(){
      if(stepTarget!==el)return
      place()
      if(animations.some(a=>a.playState==='running'))requestAnimationFrame(align)
    }
    if(animations.length)requestAnimationFrame(align)
  }
  function revealAfterResize(){
    requestAnimationFrame(() => {
      place()
      if (noteAnchor || !stepTarget || menu.matches(':popover-open')) return
      const rect = stepTarget.getBoundingClientRect()
      const hit = document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2)
      if (!stepTarget.contains(hit)) {
        stepTarget.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' })
        place()
      }
    })
  }
  function pointToControl() {
    const step = cursor()
    if (step && step.event !== 'visible' && !menu.matches(':popover-open') && !busy && !state.done) {
      const viewport = window.visualViewport
      const x = viewport?.offsetLeft || 0, y = viewport?.offsetTop || 0
      const right = x + (viewport?.width || innerWidth), bottom = y + (viewport?.height || innerHeight)
      const candidates = pointerCandidates().filter(el => !el.matches(':disabled,[aria-disabled="true"]'))
      const first = candidates[0], changed = first !== suggestedControl
      suggestedControl = first
      for (const el of candidates) {
        const rect = visibleRect(el)
        if (!rect) continue
        const l = Math.max(x, rect.left), r = Math.min(right, rect.right)
        const t = Math.max(y, rect.top), b = Math.min(bottom, rect.bottom)
        if (l >= r || t >= b) continue
        const midY = (t + b) / 2
        if (!el.contains(document.elementFromPoint((l+r)/2, midY))) continue
        const size = pointer.offsetWidth
        const fromRight = right-r >= size || (l-x < size && right-r >= l-x)
        const inset = Math.min(6, (r-l)/2)
        const left = fromRight ? r-inset : l+inset-size
        pointer.dataset.side = fromRight ? 'right' : 'left'
        pointer.style.left = Math.round(Math.max(x, Math.min(left, right-size))) + 'px'
        pointer.style.top = Math.round(Math.max(y, Math.min(midY-size/2, bottom-size))) + 'px'
        return
      }
      // 自由填写区的新目标可能在小屏下方。只在目标切换时带到眼前，之后可自行滚动。
      if (first && changed && noteAnchor && state.id === 'wage') {
        first.scrollIntoView({block:'center', inline:'nearest', behavior:'instant'})
        requestAnimationFrame(place)
      }
    }
    pointer.removeAttribute('data-side')
  }
  function place(){
    if(intro?.open||!card?.isConnected||(!noteAnchor&&!card.matches(':popover-open')))return
    const targetRect=stepTarget?.getBoundingClientRect()
    const wheel=pickerWheel?.getBoundingClientRect()
    const r=wheel&&targetRect?{left:Math.min(targetRect.left,wheel.left),right:Math.max(targetRect.right,wheel.right),top:Math.min(targetRect.top,wheel.top),bottom:Math.max(targetRect.bottom,wheel.bottom)}:targetRect
    let holes=''
    if(!menu.matches(':popover-open')){
      if(noteAnchor){
        const regions=[card,...freeRoots,stepTarget].filter(Boolean)
        holes=freeOpenings(regions)
      }else if(targetRect)holes=opening(targetRect)+(wheel?opening(wheel):'')
    }
    const clip=holes?`path("M0 0H${innerWidth}V${innerHeight}H0Z${holes}")`:'none'
    if(lastClip!==clip)mask.style.clipPath=lastClip=clip
    if(noteAnchor){pointToControl();return}
    const viewport=window.visualViewport, y=viewport?.offsetTop||0, x=viewport?.offsetLeft||0
    const bottom=y+(viewport?.height||innerHeight), right=x+(viewport?.width||innerWidth)
    const gap = 10, topEdge = y + gap, bottomEdge = bottom - gap
    card.style.maxWidth = Math.max(0, right - x - 2 * gap) + 'px'
    const width = card.offsetWidth, naturalHeight = card.scrollHeight + card.offsetHeight - card.clientHeight
    let left = (x + right - width) / 2, top = bottomEdge - naturalHeight, room = bottomEdge - topEdge
    if (r) {
      const below = Math.max(0, bottomEdge - r.bottom - gap), above = Math.max(0, r.top - gap - topEdge)
      const fitsRight = r.right + width + 2 * gap <= right, fitsLeft = r.left - width - 2 * gap >= x
      left = Math.max(x + gap, Math.min(r.left, right - gap - width))
      if (naturalHeight > below && naturalHeight > above && (fitsRight || fitsLeft)) {
        left = fitsRight ? r.right + gap : r.left - gap - width
        top = r.top
      } else if (below >= naturalHeight || below >= above) {
        room = Math.min(room, below)
        top = r.bottom + gap
      } else {
        room = Math.min(room, above)
        top = r.top - gap - Math.min(room, naturalHeight)
      }
      // 软键盘或整块明细占满屏幕时，仍保留可滚动的说明和可点的目标中心。
      if (room < Math.min(96, (bottomEdge - topEdge) / 3)) {
        const center = Math.max(topEdge, Math.min(bottomEdge, (targetRect.top + targetRect.bottom) / 2))
        const placeBelow = center < (topEdge + bottomEdge) / 2
        room = Math.min(naturalHeight, placeBelow ? bottomEdge - center - gap : center - topEdge - gap)
        top = placeBelow ? bottomEdge - room : topEdge
      }
    }
    card.style.maxHeight = Math.max(0, room) + 'px'
    top = Math.max(topEdge, Math.min(top, bottomEdge - card.offsetHeight))
    const xy=[Math.round(left),Math.round(top)].join(',')
    if(lastPlace!==xy){lastPlace=xy;card.style.left=xy.split(',')[0]+'px';card.style.top=xy.split(',')[1]+'px'}
    pointToControl()
  }
  function writeText(el,t){if(el.textContent!==t)el.textContent=t}
  function showLesson(title,stepNumber='',reason=''){
    writeText(head,title);writeText(progress,stepNumber||'车间练习')
    writeText(why,reason)
    explanation.toggleAttribute('hidden', !reason)
  }
  function message(text){writeText(hint,text);place()}
  function start(item,reopen=false,previousResult=''){
    release();waiting=false;busy=false;absentSince=0;ack.hidden=true
    card.scrollTop=0;showLesson(item.title);message('正在打开操作页面…')
    state={id:item.id,title:item.title,steps:item.steps,i:0,origin:ctx.device,done:false,route:item.path,previousResult,introPending:true}
    saved()
    if(reopen||where()!==item.path){busy=true;location.assign(item.path);return}
    refresh()
  }
  async function completeCourse(course, objectId) {
    const response=await post('complete',{id:course,object_id:objectId})
    const result=await response.json()
    if(!response.ok)throw Error(result.detail || '未能处理这张练习单据，请重试。')
    ctx.completed=result.completed
    return result.message || ''
  }
  async function prepare(lesson) {
    busy=true;release();ack.hidden=true;message('正在准备本项练习所需的材料…')
    try {
      const response=await post('prepare',{id:lesson.id})
      const result=await response.json()
      if(!response.ok)throw Error(result.detail || result.error?.message || '练习材料还没准备好，请重试。')
      if(result.prepared && state.i>lesson.prepareAt){
        // 旧页面可能已经读取了空库存，从本课领料或入库入口重新取数。
        state.i=lesson.prepareAt
        state.route=state.steps[state.i].path || lesson.path
        state.prepared=true;saved();location.replace(state.route);return
      }
      state.prepared=true;saved()
    } catch(cause) {
      state.prepareFailed=true
      message(cause instanceof Error && !(cause instanceof SyntaxError) ? cause.message : '练习材料还没准备好，请重试。')
      ack.hidden=false;ack.textContent='重试'
      ack.onclick=()=>{delete state.prepareFailed;refresh()}
      busy=false;return
    }
    busy=false;refresh()
  }
  function continueTraining() {
    const next=courses.find(item=>!ctx.completed.includes(item.id)&&(item.requires||[]).every(id=>ctx.completed.includes(id)))
    const result=state?.result || (state?.done ? '已完成「'+state.title+'」。' : '')
    if(next){start(next,!!state,result);return}
    release();ack.hidden=true;nav.remove()
    if(menu.matches(':popover-open'))menu.hidePopover()
    showLesson('练习完成');message(result+'本车间的操作已全部练完。')
  }
  async function finish(){
    if(busy)return
    busy=true;ack.hidden=true;message('正在处理练习结果…')
    try {
      state.result=await completeCourse(state.id,state.objectId)
    }catch(cause){
      state.needsRetry=true;saved()
      message(cause instanceof Error && !(cause instanceof SyntaxError) ? cause.message : '未能处理练习结果，请重试。')
      ack.hidden=false;ack.textContent='重试';ack.onclick=()=>{delete state.needsRetry;finish()}
      busy=false;return
    }
    state.done=true;saved();busy=false;continueTraining()
  }
  function advance(){
    if(busy||state.done)return
    release();waiting=false;absentSince=0;ack.hidden=true;card.scrollTop=0;state.i++;state.route=''
    if(state.id==='cutting-receipt' && state.i===courses.find(item=>item.id===state.id)?.prepareAt)state.introPending=true
    saved()
    setTimeout(refresh,80)
  }
  function visibleElements(selector) {
    return [...document.querySelectorAll(selector)].filter(e=>{
      const r=e.getBoundingClientRect()
      // Element Plus 关闭时保留弹层的 DOM，退场动画内也可能仍有尺寸。
      return !e.closest('[aria-hidden="true"],[inert],.el-zoom-in-top-leave-active,.el-fade-in-linear-leave-active') &&
        r.width>0&&r.height>0&&getComputedStyle(e).visibility!=='hidden'
    })
  }
  function pointerCandidates() {
    if (focusEvent === 'use-saved' && !ack.hidden) return [ack]
    const primary = stepTarget ? [stepTarget] : []
    if (!cursor()?.freeSelectors) return primary
    const controls = selector => freeRoots.flatMap(root =>
      root.matches(selector) ? [root] : [...root.querySelectorAll(selector)])
    const empty = fields => fields.filter(field => !field.value.trim())

    if (state.id === 'wage') {
      const picker = freeRoots.find(el => el.matches('.wage-picker'))
      if (picker) return [...picker.querySelectorAll('.wage-picker-option:not([title$="（资料待补）"])')]
      const tags = controls('.wr-metal-operation-tag')
      if (tags.length) {
        const generate = tags[0].closest('.el-dialog').querySelector('.el-dialog__footer .el-button--primary:not(:disabled)')
        return generate ? [generate, ...tags] : tags
      }
      const choices = controls('.wage-line-edit [data-field]:has(.is-placeholder):not(:disabled)')
      const prices = controls('input[aria-label="申报工价"], .wage-line-edit .wage-price input')
      const addRow = prices.length ? [] : controls('.wage-lines:not(:has(.wage-line)) .wage-add-row, [data-testid="choose-metal-operations"]')
      const missing = empty(prices)
      if (choices.length) return choices
      if (missing.length) return missing
      return addRow.length ? addRow : primary
    }

    const confirm = controls('.van-dialog__confirm, .wr-confirm-message-box .el-button--primary')
    if (confirm.length) return confirm
    if (state.id === 'issue' || state.id === 'assign') {
      const boxes = controls('.picker-options [data-in-stock="true"] input, .candidate-table .el-checkbox, .operation input:not(:disabled)')
      if (boxes.length) {
        const checked = boxes.some(el => el.matches(':checked') || el.querySelector(':checked'))
        const picker = boxes[0].closest('.issue-material-picker')
        const done = picker?.querySelector('footer button') || stepTarget
        return checked && done ? [done, ...boxes] : boxes
      }
      const amounts = controls('.quantity-input input, .issue-material .request-field input')
      return [...empty(amounts), ...primary]
    }
    if (state.id === 'report') {
      const options = controls('.report-picker-options .van-cell, .wr-report-employee-options .el-select-dropdown__item:not(.is-disabled)')
      if (options.length) return options
      const amounts = controls('.report-quantity input, input[aria-label="本次报工数量"]')
      if (amounts.some(field => field.value.trim())) return primary
      const employees = controls('.report-choice, .el-select__wrapper:has([aria-label="选择报工员工"])')
      const selected = employees.find(el => el.matches('.report-choice') ? el.querySelector('input')?.value :
        el.querySelector('.el-select__placeholder:not(.is-transparent)'))
      if (selected) {
        const row = selected.closest('.report-employee-row, tr')
        return [...amounts.filter(el => row?.contains(el)), ...primary]
      }
      return [...employees, ...primary]
    }
    return primary
  }
  function target(step) {
    const elements=visibleElements(step.selector).filter(e=>!step.text||(e.textContent||'').trim().includes(step.text))
    return elements[step.index||0]
  }
  function assignmentStep(step) {
    if (!step || state.id !== 'assign') return step
    // 编辑器核对的是已保存的派工。新增但还没保存的行仍走正常的保存步骤。
    const savedTask = '[data-saved-assignment-task="' + CSS.escape(ctx.taskNumber) + '"]'
    if (visibleElements(savedTask).length) return {
      selector: savedTask, event: 'use-saved',
      hint: ctx.taskNumber + ' 的可派工序都已分给所选员工。核对任务单后，点「沿用已有派工」。',
      why: '员工下班时已经能看到这些工序。接下来练习核实他们填的数量。',
    }
    if (step.reopenSelector && visibleElements(step.reopenSelector).length) return {
      selector: step.reopenSelector, event: 'reopen',
      hint: '点「选择要加入的工序」重新打开列表，再选一道工序。', why: step.why,
    }
    return step
  }
  function refresh(){
    if(!card)return
    const step=assignmentStep(cursor())
    if(!busy && !state?.done && step && state.introPending){showIntroduction();return}
    const el=step && !state.done ? target(step) : null
    mountCoach(!state?.done ? step : null, el)
    if(!state||busy||state.done)return
    if(!step){if(!state.needsRetry)finish();return}
    const lesson=courses.find(item=>item.id===state.id)
    // 电脑首次登录有时会先落到主管工作台。仅在本课刚开始时回到它的业务入口一次。
    if(lesson && state.i===0 && !state.reopenedEntry && location.pathname==='/workbench/workshop' && where()!==lesson.path){
      state.reopenedEntry=true;state.route=lesson.path;saved();busy=true
      location.replace(lesson.path);return
    }
    if(lesson?.prepareAt!=null && state.i>=lesson.prepareAt && !state.prepared){
      if(!state.prepareFailed)prepare(lesson)
      return
    }
    if(step.path && state.route!==step.path){state.route=step.path;saved();if(where()!==step.path){location.assign(step.path);return}}
    showLesson(state.title,'第 '+(state.i+1)+' / '+state.steps.length+' 步',step.why)
    const instruction=step.hint
    if(!el){release();ack.hidden=true
      if(step.freeSelectors)freeRoots=visibleElements(step.freeSelectors)
      message(instruction);if(!absentSince)absentSince=Date.now()
      if(step.optional&&Date.now()-absentSince>800)advance()
      return
    }
    absentSince=0
    if(el!==stepTarget){release();stepTarget=el;el.setAttribute('data-hq-focus','true')
      // 领料人的滚轮和确认按钮同时可用，只有确认会推进本步。
      pickerWheel=el.matches('.issue-picker-popup .van-picker__confirm')?el.closest('.issue-picker-popup').querySelector('.van-picker__columns'):null
      if(!noteAnchor)el.scrollIntoView({block:'nearest',inline:'nearest'})
      followOpening(el)
    }
    if(step.freeSelectors)freeRoots=visibleElements(step.freeSelectors)
    focusEvent=step.event || 'click'
    message(instruction)
    if(step.event==='visible'&&!step.success){advance();return}
    if(step.event==='manual'||step.event==='input'||step.event==='change'){
      ack.hidden=false;ack.textContent=step.event==='manual'?'看好了':'填好了'
      ack.onclick=()=>{if(step.event==='manual'||(el.value!=null&&String(el.value).trim()))advance();else message('先在高亮处填写。')}
    }else if(step.event==='use-saved'){
      ack.hidden=false;ack.textContent='沿用已有派工'
      ack.onclick=()=>{state.i=state.steps.length;saved();release();finish()}
    }else ack.hidden=true
    place()
  }
  function handle(e){
    const step=cursor()
    if(!step||!stepTarget||busy||state.done||stepTarget.matches(':disabled,[aria-disabled="true"]')||!e.composedPath().includes(stepTarget))return
    if(focusEvent==='click'&&e.type==='click'){
      if(step.success)waiting=true
      else setTimeout(()=>{if(!state.done&&cursor()===step)advance()},0)
    }
    if((step.event==='input'||step.event==='change')&&e.type==='change'&&String(e.target.value||'').trim())advance()
  }
  ['click','change'].forEach(type=>document.addEventListener(type,handle,true))
  async function observe(method,url,status,readBody){
    const success=cursor()?.success
    if(waiting&&success&&String(method).toUpperCase()===success.method.toUpperCase()&&new RegExp(success.path).test(new URL(url,location.href).pathname)){
      waiting=false
      if(status<200||status>=300){message('请按页面提示补全这一项，再提交。');return}
      if(approvalCourses.has(state.id)&&state.i===state.steps.length-1){
        const submittedId = new URL(url,location.href).pathname.match(/\/([a-f\d-]{36})\/submit\/$/i)?.[1]
        if (submittedId) state.objectId = submittedId
        else {
          try {
            const data = (await readBody())?.data
            state.objectId = data?.receipt_id || data?.id
          } catch (cause) {
            // 回执读不到时，后台只能接续该主管在本课程唯一可确定的单据。
            console.warn('未能读取练习单据编号，将按本课程核对。', cause)
          }
        }
      }
      advance()
    }
  }
  const oldOpen=XMLHttpRequest.prototype.open
  XMLHttpRequest.prototype.open=function(method,url,...args){this.addEventListener('load',()=>observe(method,url,this.status,()=>this.responseType==='json'?this.response:JSON.parse(this.responseText)),{once:true});return oldOpen.call(this,method,url,...args)}
  const oldFetch=window.fetch.bind(window)
  window.fetch=async function(resource,options){const r=await oldFetch(resource,options);await observe(options?.method||resource.method||'GET',r.url,r.status,()=>r.clone().json());return r}
  function resumeMetalLesson(lesson) {
    // 旧进度保存了整份步骤。沿用下一项确认动作，已提交的单据继续审批。
    if (ctx.workshop !== 'METAL' || state.origin !== device() || state.done ||
        state.steps.some(step => step.freeSelectors) || !lesson?.steps.some(step => step.freeSelectors)) return
    let position = -1
    for (const old of state.steps.slice(state.i)) {
      const match = lesson.steps.findIndex(step =>
        (old.success && step.success?.path === old.success.path && step.success.method === old.success.method) ||
        (old.text === step.text && (old.selector === step.selector || ['生成明细','完成选择'].includes(old.text))))
      if (match >= 0) { position = match; break }
    }
    if (position < 0) return
    // 刷新后金工多选弹窗已关闭，从“工价选择”重新打开，仍在原练习副本内操作。
    if (device() === 'desktop' && lesson.steps[position]?.text === '生成明细') position--
    state.steps = lesson.steps
    state.i = position
    saved()
  }
  window.hqGuide={register(config){
    courses=config.lessons;install()
    // 升级前停在厂长、仓库或员工页面的副本，回到主管提交之后继续。
    if(state && !state.done){
      const handoff=state.steps.findIndex(step=>step.role && step.role!=='director')
      if(handoff>=0){state.steps=state.steps.slice(0,handoff);state.i=Math.min(state.i,handoff);saved()}
    }
    if((state?.id==='employee' || ctx.completed.includes('assign')) && !ctx.completed.includes('employee')){
      if(!state || state.id==='employee' || state.id==='assign' || state.id==='review'){
        state={id:'assign',title:'给员工派工',steps:[],i:0,done:false,origin:ctx.device};saved()
      }
    } else if(state?.id==='employee'){
      state=null;saved()
    }
    const pendingEmployeeReports=state?.id==='assign' && !ctx.completed.includes('employee')
    if(state && ctx.completed.includes(state.id) && !pendingEmployeeReports)state.done=true
    if(!state || state.done){
      continueTraining()
      return
    }
    const lesson=courses.find(item=>item.id===state.id)
    // 刷新练习页会关闭派工弹窗。重开这一课的编辑器，从员工已保存的明细继续。
    if(lesson && state.id==='assign' && cursor()){
      state.steps=lesson.steps;state.i=0;state.origin=device();state.route=lesson.path;saved()
      if(where()!==lesson.path){busy=true;location.replace(lesson.path);return}
    }
    resumeMetalLesson(lesson)
    if(lesson && cursor() && state.origin===device() && (
      state.steps.some(step=>step.selector==='.menu-trigger') ||
      (state.id==='issue' && ctx.workshop!=='METAL' && !state.steps.some(step=>step.text==='半成品' || step.selector.includes('semi-partition')))
    )){
      // 旧手机课先选菜单，旧领料课只选原料。尽量保留当前真实操作的位置。
      const old=cursor()
      let position=lesson.steps.findIndex(step=>step.selector===old.selector && step.text===old.text)
      if(state.id==='issue' && !state.prepared)position=0
      state.steps=lesson.steps;state.i=Math.max(position,0);saved()
      if(position<=0 && where()!==lesson.path){busy=true;state.route=lesson.path;saved();location.replace(lesson.path);return}
    }
    // 旧进度保存的是整份步骤。仅补说明，保留原来的步骤和当前位置。
    if(state.steps.some(step=>!step.why)){
      const updated=courses.find(course=>course.id===state.id)?.steps||[]
      for(const step of state.steps){
        if(!step.why)step.why=updated.find(item=>item.selector===step.selector&&item.hint===step.hint)?.why
      }
      saved()
    }
    delete state.needsRetry
    delete state.prepareFailed
    // 升级前已做到中间的课程沿用原进度，仍在第一步时补上开场。
    if(state.introPending===undefined)state.introPending=state.i===0
    refresh()
  }}
})()
