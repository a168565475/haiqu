<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import ConfirmedSidebarIcon from './ConfirmedSidebarIcon.vue'
import ConfirmedSecondarySidebarIcon from './ConfirmedSecondarySidebarIcon.vue'
import '@icon-park/vue-next/styles/index.css'
import { useAuthStore } from '@/stores/auth'
import { systemSettings, canOpenSystemSetting } from '@/config/systemSettings'
import { sidebarMenuItems as menuItems, settingsMenu, type MenuItem } from '@/config/sidebarMenu'
import { canOpenMenu, hasWorkshopOnlyPlanAccess } from '@/router/pageAccess'

const route = useRoute()
const authStore = useAuthStore()
const activeMenu = computed(() => {
  return typeof route.meta.activeMenu === 'string' ? route.meta.activeMenu : ''
})

const workshopOnlyScheduling = computed(() => hasWorkshopOnlyPlanAccess(authStore))

const canShowMenuItem = (item: MenuItem) => {
  if (workshopOnlyScheduling.value) {
    if (item.key === 'workshop-scheduling') return false
    if (item.key === 'warehouse-management' && !authStore.hasPermission('inventory.receive_material')) return false
  }
  return canOpenMenu(item, authStore)
}

const visibleMenuItems = computed(() => {
  return menuItems.filter(canShowMenuItem).flatMap((item) => {
    if (!item.children) return [item]
    const visibleChildren = item.children.filter(canShowMenuItem)
    return visibleChildren.length > 0 ? [{ ...item, children: visibleChildren }] : []
  })
})

const isMenuActive = (item: MenuItem) => {
  return item.key === activeMenu.value || item.children?.some((child) => child.key === activeMenu.value) === true
}

const navigation = ref<HTMLElement>()
const flyout = ref<HTMLElement>()
const displayedGroupKey = ref('')
const panelOpen = ref(false)
const panelPinned = ref(false)
const displayedGroup = computed(() => visibleMenuItems.value.find(item => item.key === displayedGroupKey.value))
const displayedSections = computed(() => {
  const sections = new Map<string, MenuItem[]>()
  for (const child of displayedGroup.value?.children ?? []) {
    const label = child.section ?? ''
    const items = sections.get(label)
    if (items) items.push(child)
    else sections.set(label, [child])
  }
  return Array.from(sections, ([label, items]) => ({ label, items }))
})
const groupedFlyout = computed(() => displayedSections.value.some(section => section.label))
const groupedFlyoutTop = ref(0)

const emptyHoverPlate = { key: '', left: 0, top: 0, width: 0, height: 0 }
const hoverPlate = ref(emptyHoverPlate)
const hoverPlateStyle = computed(() => ({
  transform: `translate(${hoverPlate.value.left}px, ${hoverPlate.value.top}px)`,
  width: `${hoverPlate.value.width}px`,
  height: `${hoverPlate.value.height}px`,
  opacity: hoverPlate.value.key ? 1 : 0,
}))
let openTimer: ReturnType<typeof setTimeout> | undefined
let closeTimer: ReturnType<typeof setTimeout> | undefined

function clearFlyoutHover() {
  hoverPlate.value = emptyHoverPlate
}

function hoverFlyoutChild(event: MouseEvent, child: MenuItem) {
  if (!panelOpen.value || !child.to || activeMenu.value === child.key) {
    clearFlyoutHover()
    return
  }
  // 使用滚动容器内的布局坐标，让共享背景与对应菜单行一起滚动。
  const { offsetLeft, offsetTop, offsetWidth, offsetHeight } = event.currentTarget as HTMLElement
  hoverPlate.value = { key: child.key, left: offsetLeft, top: offsetTop, width: offsetWidth, height: offsetHeight }
}

function cancelTimers() {
  clearTimeout(openTimer)
  clearTimeout(closeTimer)
}

function cancelClose() {
  clearTimeout(closeTimer)
}

function openGroup(key: string) {
  cancelTimers()
  if (displayedGroupKey.value !== key) clearFlyoutHover()
  displayedGroupKey.value = key
  panelOpen.value = true
}

function previewGroup(key: string) {
  if (!panelPinned.value) openGroup(key)
}

function scheduleOpen(key: string) {
  if (panelPinned.value) return
  cancelTimers()
  // 短暂经过主栏时不闪出面板；只为最后停留的模块创建一次定时器。
  openTimer = setTimeout(() => openGroup(key), 100)
}

function closePanel() {
  cancelTimers()
  clearFlyoutHover()
  panelOpen.value = false
  panelPinned.value = false
}

function toggleGroup(key: string) {
  if (panelPinned.value && displayedGroupKey.value === key) {
    closePanel()
    return
  }
  panelPinned.value = true
  openGroup(key)
}

function scheduleClose() {
  cancelTimers()
  clearFlyoutHover()
  if (panelPinned.value) return
  // 给从主栏移入面板的斜向移动留出余量。
  closeTimer = setTimeout(closePanel, 160)
}

async function focusGroup(key: string) {
  openGroup(key)
  await nextTick()
  flyout.value?.querySelector<HTMLAnchorElement>('a')?.focus()
}

function handleEscape(event: KeyboardEvent) {
  if (event.key !== 'Escape' || !panelOpen.value) return
  event.preventDefault()
  if (flyout.value?.contains(document.activeElement)) {
    navigation.value?.querySelector<HTMLButtonElement>(`[data-menu-key="${displayedGroupKey.value}"]`)?.focus()
  }
  closePanel()
}

function handleFocusOut(event: FocusEvent) {
  if (!navigation.value?.contains(event.relatedTarget as Node | null)) closePanel()
}

function handleOutsidePointerDown(event: PointerEvent) {
  if (panelPinned.value && !navigation.value?.contains(event.target as Node | null)) closePanel()
}

function alignGroupedFlyout() {
  if (!panelOpen.value || !groupedFlyout.value) return
  const sidebar = navigation.value
  const panel = flyout.value
  const trigger = sidebar?.querySelector(`[data-menu-key="${displayedGroupKey.value}"]`)
  if (!sidebar || !panel || !trigger) return

  const triggerBox = trigger.getBoundingClientRect()
  const triggerCenter = triggerBox.top + triggerBox.height / 2 - sidebar.getBoundingClientRect().top
  const panelHeight = panel.offsetHeight
  const maxTop = sidebar.clientHeight - panelHeight
  groupedFlyoutTop.value = Math.max(0, Math.min(triggerCenter - panelHeight / 2, maxTop))
}

watch(() => route.fullPath, closePanel)
watch(displayedGroup, group => {
  clearFlyoutHover()
  if (!group) closePanel()
})
watch([displayedGroup, panelOpen], () => nextTick(alignGroupedFlyout))
onMounted(() => {
  document.addEventListener('pointerdown', handleOutsidePointerDown, true)
  window.addEventListener('resize', alignGroupedFlyout)
})
onBeforeUnmount(() => {
  cancelTimers()
  document.removeEventListener('pointerdown', handleOutsidePointerDown, true)
  window.removeEventListener('resize', alignGroupedFlyout)
})

const canViewSystemSettings = computed(() => systemSettings.some(entry => canOpenSystemSetting(authStore, entry.key)))
const settingsActive = computed(() => activeMenu.value === 'settings')
</script>
<template>
  <nav ref="navigation" class="app-sidebar" aria-label="ERP 主导航"
    @mouseenter="cancelClose" @mouseleave="scheduleClose"
    @keydown="handleEscape" @focusout="handleFocusOut">
    <div class="app-sidebar__scroll" @scroll="alignGroupedFlyout">
      <ul class="app-sidebar__menu">
        <li v-for="item in visibleMenuItems" :key="item.key">
          <button v-if="item.children?.length" type="button" class="app-sidebar__menu-item"
            :class="{ 'is-active': isMenuActive(item), 'is-open': panelOpen && displayedGroupKey === item.key }"
            :data-menu-key="item.key" :aria-expanded="panelOpen && displayedGroupKey === item.key"
            aria-controls="erp-sidebar-flyout" :title="item.label"
            @mouseenter="scheduleOpen(item.key)" @focus="previewGroup(item.key)"
            @click="toggleGroup(item.key)" @keydown.right.prevent="focusGroup(item.key)">
            <span class="app-sidebar__menu-icon" data-primary-icon-wrapper aria-hidden="true">
              <ConfirmedSidebarIcon :name="item.key" />
            </span>
            <span class="app-sidebar__menu-label">{{ item.label }}</span>
          </button>
          <RouterLink v-else :to="item.to!" class="app-sidebar__menu-item"
            :class="{ 'is-active': isMenuActive(item) }" :data-menu-key="item.key"
            :aria-current="isMenuActive(item) ? 'page' : undefined" @mouseenter="scheduleClose" @focus="closePanel" @click="closePanel">
            <span class="app-sidebar__menu-icon" data-primary-icon-wrapper aria-hidden="true">
              <ConfirmedSidebarIcon :name="item.key" />
            </span>
            <span class="app-sidebar__menu-label">{{ item.label }}</span>
          </RouterLink>
        </li>
      </ul>
    </div>

    <div class="app-sidebar__footer" @mouseenter="scheduleClose">
      <RouterLink v-if="canViewSystemSettings" :to="{ name: 'system-settings' }" class="app-sidebar__footer-link"
        :class="{ 'is-active': settingsActive }" :aria-current="settingsActive ? 'page' : undefined"
        data-menu-key="settings" title="系统配置" @focus="closePanel" @click="closePanel">
        <span class="app-sidebar__footer-icon" data-primary-icon-wrapper aria-hidden="true">
          <ConfirmedSidebarIcon name="settings" />
        </span>
        <span class="app-sidebar__menu-label">{{ settingsMenu.label }}</span>
      </RouterLink>
    </div>

    <Transition v-if="displayedGroup" name="sidebar-flyout" appear>
      <section v-show="panelOpen" id="erp-sidebar-flyout" ref="flyout" class="app-sidebar__flyout"
        :class="{ 'app-sidebar__flyout--grouped': groupedFlyout }"
        :style="groupedFlyout ? { '--sidebar-section-count': displayedSections.length, top: `${groupedFlyoutTop}px` } : undefined"
        data-sidebar-flyout :data-flyout-menu-key="displayedGroup.key"
        :aria-label="`${displayedGroup.label}子菜单`" :aria-hidden="!panelOpen" :inert="!panelOpen"
        @mouseenter="cancelTimers" @mouseleave="clearFlyoutHover">
        <div v-if="!groupedFlyout" class="app-sidebar__flyout-heading">
          <span class="app-sidebar__menu-icon" aria-hidden="true"><ConfirmedSidebarIcon :name="displayedGroup.key" /></span>
          <h2>{{ displayedGroup.label }}</h2>
        </div>
        <div :key="displayedGroup.key" class="app-sidebar__flyout-menu" :class="{ 'is-open': panelOpen }"
          @mouseleave="clearFlyoutHover" @scroll="clearFlyoutHover">
          <span v-show="hoverPlate.key" class="app-sidebar__hover-plate" data-sidebar-hover-plate
            :data-hover-menu-key="hoverPlate.key" :style="hoverPlateStyle" aria-hidden="true" />
          <div v-for="section in displayedSections" :key="section.label" class="app-sidebar__flyout-section">
            <h2 v-if="section.label" class="app-sidebar__section-heading">{{ section.label }}</h2>
            <component :is="child.to ? RouterLink : 'span'" v-for="(child, index) in section.items" :key="child.key"
              :to="child.to" class="app-sidebar__flyout-link"
              :style="{ '--sidebar-row-index': index }"
              :target="child.openInNewTab ? '_blank' : undefined"
              :rel="child.openInNewTab ? 'noopener noreferrer' : undefined"
              :aria-label="child.openInNewTab ? `${child.label}（在新标签页打开）` : undefined"
              :class="{ 'is-active': activeMenu === child.key, 'is-disabled': !child.to }"
              :aria-current="activeMenu === child.key ? 'page' : undefined" :aria-disabled="child.to ? undefined : 'true'"
              :title="child.to ? child.label : `${child.label}（暂未开放）`" :data-menu-key="child.key"
              @mouseenter="hoverFlyoutChild($event, child)" @click="child.to && closePanel()">
              <span class="app-sidebar__flyout-icon" aria-hidden="true">
                <ConfirmedSecondarySidebarIcon :name="child.key" />
              </span>
              <span class="app-sidebar__flyout-label">{{ child.label }}</span>
            </component>
          </div>
        </div>
      </section>
    </Transition>
  </nav>
</template>

<style scoped lang="scss">
.app-sidebar {
  --sidebar-ink: var(--erp-menu-text);
  --sidebar-accent: var(--erp-menu-accent);
  --sidebar-hover: var(--erp-menu-hover-background);
  --sidebar-active: var(--erp-menu-selected-background);
  --sidebar-icon-ink: var(--erp-menu-icon-ink);
  --sidebar-icon-accent: var(--erp-menu-accent);
  --sidebar-icon-fill: var(--erp-menu-icon-fill);
  --sidebar-icon-muted: var(--erp-menu-icon-muted);
  --icon-ink: var(--erp-menu-icon-ink);
  --icon-accent: var(--erp-menu-accent);
  --icon-muted: var(--erp-menu-icon-muted);
  --sidebar-motion-ease: cubic-bezier(.2, .8, .2, 1);
  position: relative;
  box-sizing: border-box;
  height: 100%;
  display: flex;
  flex-direction: column;
  padding-top: 8px;
  border-radius: var(--erp-glass-radius);
  color: var(--sidebar-ink);
  background: transparent;
  font-family: 'Noto Sans SC', 'Microsoft YaHei', sans-serif;
}

// 独立绘制外框，保留主栏内容宽度与浮层 left: 100% 的定位基准。
.app-sidebar::before {
  content: '';
  position: absolute;
  z-index: -1;
  inset: 0;
  box-sizing: border-box;
  border: 1px solid var(--erp-glass-border);
  border-radius: inherit;
  background: var(--erp-glass-surface);
  box-shadow: var(--erp-glass-shadow);
  -webkit-backdrop-filter: var(--erp-glass-backdrop);
  backdrop-filter: var(--erp-glass-backdrop);
  pointer-events: none;
}

.app-sidebar :deep(.icon-cutout) { fill: var(--erp-color-surface); }

.app-sidebar__scroll {
  flex: 1;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: auto;
  overscroll-behavior: contain;
  scrollbar-width: thin;
  scrollbar-color: var(--erp-scrollbar-thumb) var(--erp-scrollbar-track);
}

.app-sidebar__menu {
  margin: 0;
  padding: 0;
  list-style: none;
}

.app-sidebar__menu-item,
.app-sidebar__footer-link {
  position: relative;
  box-sizing: border-box;
  display: flex;
  align-items: center;
  width: 100%;
  border: 0;
  color: inherit;
  background: transparent;
  font: inherit;
  text-decoration: none;
  cursor: pointer;
}

.app-sidebar__menu-item {
  width: calc(100% - 8px);
  height: 64px;
  margin: 0 4px;
  flex-direction: column;
  justify-content: center;
  gap: 4px;
  padding: 7px 0;
  border-radius: 8px;
}

.app-sidebar__menu-icon {
  display: flex;
  flex: none;
  width: 26px;
  height: 26px;
  align-items: center;
  justify-content: center;
  color: currentColor;
}

.app-sidebar__menu-label { font-size: 13px; line-height: 20px; }

.app-sidebar__menu-icon,
.app-sidebar__footer-icon { transition: transform 200ms var(--sidebar-motion-ease); }

.app-sidebar__menu-icon :deep(svg),
.app-sidebar__footer-icon :deep(svg),
.app-sidebar__flyout-icon :deep(svg) { transform-origin: 50% 60%; }

.app-sidebar__menu-item:hover:not(.is-active) .app-sidebar__menu-icon,
.app-sidebar__footer-link:hover:not(.is-active) .app-sidebar__footer-icon {
  transform: translateY(-3px) scale(1.07);
}

.app-sidebar__menu-item:hover:not(.is-active) .app-sidebar__menu-icon :deep(svg),
.app-sidebar__footer-link:hover:not(.is-active) .app-sidebar__footer-icon :deep(svg),
.app-sidebar__flyout-link:not(.is-active):not(.is-disabled):hover .app-sidebar__flyout-icon :deep(svg) {
  animation: sidebar-icon-nod 380ms var(--sidebar-motion-ease) both;
}

.app-sidebar__menu-item:hover,
.app-sidebar__menu-item.is-open,
.app-sidebar__footer-link:hover { background: var(--sidebar-hover); }

.app-sidebar__menu-item.is-active,
.app-sidebar__footer-link.is-active {
  --sidebar-icon-ink: var(--sidebar-accent);
  --sidebar-icon-fill: var(--sidebar-accent);
  --sidebar-icon-muted: var(--erp-menu-icon-selected-muted);
  color: var(--sidebar-accent);
  background: var(--sidebar-active);
  font-weight: 600;
}

.app-sidebar__menu-item.is-active::before,
.app-sidebar__footer-link.is-active::before,
.app-sidebar__flyout-link.is-active::before {
  content: '';
  position: absolute;
  inset: 6px auto 6px 0;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: var(--sidebar-accent);
}

.app-sidebar__menu-item.is-active::before { left: -4px; width: 4px; border-radius: 4px; }
.app-sidebar__footer-link.is-active::before { top: 10px; bottom: 10px; }

.app-sidebar__footer {
  flex: none;
  margin: 8px 8px 0;
  padding: 8px 0;
  border-top: 1px solid var(--erp-color-border);
}

.app-sidebar__footer-icon { display: block; flex: none; width: 20px; height: 20px; }

.app-sidebar__footer-link { height: 32px; justify-content: center; gap: 6px; border-radius: 8px; }

.app-sidebar__flyout {
  position: absolute;
  z-index: 1;
  top: 0;
  left: 100%;
  display: flex;
  flex-direction: column;
  box-sizing: border-box;
  width: 200px;
  height: 100%;
  color: var(--sidebar-ink);
  background: var(--erp-glass-surface);
  border: 1px solid var(--erp-glass-border);
  border-radius: var(--erp-glass-radius);
  box-shadow: var(--erp-glass-shadow);
  -webkit-backdrop-filter: var(--erp-glass-backdrop);
  backdrop-filter: var(--erp-glass-backdrop);
  transition: transform 180ms cubic-bezier(.2, .8, .2, 1), opacity 180ms ease;
}

.app-sidebar__flyout-heading {
  flex: none;
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 20px 16px 18px;
}

.app-sidebar__flyout-heading h2 { margin: 0; color: var(--sidebar-ink); font-size: 20px; line-height: 26px; font-weight: 700; }

.app-sidebar__flyout--grouped {
  width: min(max(200px, calc(var(--sidebar-section-count) * 190px)), calc(100vw - var(--erp-sidebar-width) - 28px));
  height: auto;
  max-height: 100%;
}

.app-sidebar__flyout-menu {
  position: relative;
  isolation: isolate;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 0 6px 16px;
  overscroll-behavior: contain;
  scrollbar-width: none;
}

.app-sidebar__flyout-menu::-webkit-scrollbar { width: 0; height: 0; display: none; }

.app-sidebar__flyout--grouped .app-sidebar__flyout-menu {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 170px), 1fr));
  align-items: start;
  gap: 8px;
  padding: 10px 10px 12px;
}

.app-sidebar__section-heading {
  margin: 0;
  padding: 0 10px 4px;
  color: var(--erp-color-text-muted);
  font-size: 13px;
  line-height: 20px;
  font-weight: 600;
}

.app-sidebar__hover-plate {
  position: absolute;
  z-index: 0;
  top: 0;
  left: 0;
  border-radius: 8px;
  background: var(--sidebar-hover);
  pointer-events: none;
  transition: transform 180ms var(--sidebar-motion-ease), width 180ms var(--sidebar-motion-ease), height 180ms var(--sidebar-motion-ease), opacity 120ms ease;
}

.app-sidebar__flyout-link {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 14px;
  box-sizing: border-box;
  min-height: 44px;
  margin-bottom: 4px;
  padding: 10px 16px;
  overflow: hidden;
  border-radius: 8px;
  color: var(--sidebar-ink);
  text-decoration: none;
  font-size: 15px;
  line-height: 24px;
}

.app-sidebar__flyout-icon { display: flex; flex: none; width: 22px; height: 22px; align-items: center; }
.app-sidebar__flyout--grouped .app-sidebar__flyout-link { gap: 8px; padding-inline: 10px; }
.app-sidebar__flyout-label { min-width: 0; transition: transform 180ms var(--sidebar-motion-ease); }
.app-sidebar__flyout-link:not(.is-active):not(.is-disabled):hover .app-sidebar__flyout-label { transform: translateX(3px); }
.app-sidebar__flyout-link.is-active {
  --icon-ink: var(--sidebar-accent);
  --icon-selected-fill: var(--sidebar-accent);
  --icon-muted: var(--erp-menu-icon-selected-muted);
  color: var(--sidebar-accent);
  background: linear-gradient(90deg, color-mix(in srgb, var(--sidebar-active) 50%, transparent), transparent), var(--erp-menu-selected-surface);
  font-weight: 600;
}
.app-sidebar__flyout-link.is-active::before { top: 4px; bottom: 4px; }
.app-sidebar__flyout-link.is-disabled { color: var(--erp-color-text-muted); cursor: not-allowed; background: transparent; }
.app-sidebar__flyout-link.is-disabled .app-sidebar__flyout-icon { opacity: .48; }

.app-sidebar__flyout-menu.is-open .app-sidebar__flyout-link:not(.is-active) {
  animation: sidebar-row-enter 220ms var(--sidebar-motion-ease) both;
  animation-delay: calc(var(--sidebar-row-index) * 18ms);
}

@keyframes sidebar-icon-nod {
  0%, 100% { transform: rotate(0); }
  35% { transform: rotate(-7deg); }
  65% { transform: rotate(3deg); }
}

@keyframes sidebar-row-enter {
  from { opacity: .4; transform: translateX(-4px); }
  to { opacity: 1; transform: translateX(0); }
}

.app-sidebar :is(a, button):focus-visible { outline: 2px solid var(--erp-color-focus); outline-offset: -3px; }
.sidebar-flyout-enter-from,
.sidebar-flyout-leave-to { opacity: 0; transform: translateX(-10px); }
.sidebar-flyout-leave-active { pointer-events: none; }

@supports not ((backdrop-filter: blur(1px)) or (-webkit-backdrop-filter: blur(1px))) {
  .app-sidebar::before,
  .app-sidebar__flyout { background: var(--erp-color-surface); }
}

@media print {
  .app-sidebar::before,
  .app-sidebar__flyout {
    background: #fff;
    box-shadow: none;
    -webkit-backdrop-filter: none;
    backdrop-filter: none;
  }
}

@media (prefers-reduced-motion: reduce) {
  .app-sidebar__flyout,
  .app-sidebar__hover-plate { transition: none; }

  .app-sidebar__menu-icon,
  .app-sidebar__footer-icon,
  .app-sidebar__flyout-label,
  .app-sidebar__flyout-link,
  .app-sidebar__menu-icon :deep(svg),
  .app-sidebar__footer-icon :deep(svg),
  .app-sidebar__flyout-icon :deep(svg) {
    animation: none !important;
    transition: none !important;
    transform: none !important;
  }

  .sidebar-flyout-enter-from,
  .sidebar-flyout-leave-to { transform: none; }
}
</style>
