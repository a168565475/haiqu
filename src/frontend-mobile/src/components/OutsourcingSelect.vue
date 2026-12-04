<script setup lang="ts">
import { computed, nextTick, ref, useId, watch } from 'vue'
import { Icon as VanIcon } from 'vant'
import 'vant/es/icon/style'

const props = defineProps<{
  modelValue: string
  options: { value: string; label: string; description?: string }[]
  label: string
  placeholder?: string
  compact?: boolean
  disabled?: boolean
}>()
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const listId = useId()
const root = ref<HTMLElement>()
const trigger = ref<HTMLButtonElement>()
const list = ref<HTMLElement>()
const open = ref(false)
const active = ref(0)
const selected = computed(() => props.options.find(option => option.value === props.modelValue))
const above = ref(false)
const panelWidth = ref(0)
const panelHeight = ref(256)

function focus() { trigger.value?.focus({ preventScroll: true }) }
function hasFocus() { return trigger.value === document.activeElement }
defineExpose({ focus, hasFocus })

// 菜单与按钮同处滚动容器，丝印全屏弹层关闭或滚动时不会留下浮层。
function position() {
  const box = trigger.value?.getBoundingClientRect()
  if (!box) return
  const scroller = root.value?.closest('.pickup-scroll')?.getBoundingClientRect()
  const bottom = Math.min(window.innerHeight, scroller?.bottom ?? window.innerHeight)
  const top = Math.max(0, scroller?.top ?? 0)
  const below = bottom - box.bottom - 8
  const needed = Math.min(256, props.options.length * 52 + 10)
  above.value = below < needed && box.top - top - 8 > below
  panelHeight.value = Math.max(44, Math.min(256, above.value ? box.top - top - 8 : below))
  const right = Math.min(document.documentElement.clientWidth || window.innerWidth, scroller?.right ?? window.innerWidth)
  panelWidth.value = props.compact ? Math.max(box.width, Math.min(300, right - box.left - 12)) : box.width
}

function revealActive() {
  nextTick(() => {
    const menu = list.value
    const row = menu?.children[active.value] as HTMLElement | undefined
    if (!menu || !row) return
    if (row.offsetTop < menu.scrollTop) menu.scrollTop = row.offsetTop
    else if (row.offsetTop + row.offsetHeight > menu.scrollTop + menu.clientHeight)
      menu.scrollTop = row.offsetTop + row.offsetHeight - menu.clientHeight
  })
}
function expand() {
  if (props.disabled || !props.options.length) return
  position()
  focus()
  active.value = Math.max(0, props.options.findIndex(option => option.value === props.modelValue))
  open.value = true
  revealActive()
}
function choose(index: number) {
  const option = props.options[index]
  if (!option || props.disabled) return
  open.value = false
  focus()
  if (option.value !== props.modelValue) emit('update:modelValue', option.value)
}
function keydown(event: KeyboardEvent) {
  if (!open.value) {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      expand()
    }
    return
  }
  switch (event.key) {
    case 'ArrowDown': active.value = Math.min(active.value + 1, props.options.length - 1); break
    case 'ArrowUp': active.value = Math.max(active.value - 1, 0); break
    case 'Home': active.value = 0; break
    case 'End': active.value = props.options.length - 1; break
    case 'Enter': case ' ': choose(active.value); break
    case 'Escape': open.value = false; event.stopPropagation(); break
    case 'Tab': open.value = false; return
    default: return
  }
  event.preventDefault()
  revealActive()
}
function outside(event: Event) {
  if (!root.value?.contains(event.target as Node)) open.value = false
}
watch(open, (value, _, onCleanup) => {
  if (!value) return
  document.addEventListener('pointerdown', outside, true)
  window.addEventListener('resize', position)
  onCleanup(() => {
    document.removeEventListener('pointerdown', outside, true)
    window.removeEventListener('resize', position)
  })
})
watch(() => [props.disabled, props.modelValue, props.options.length], () => { open.value = false })
</script>

<template>
  <div ref="root" class="outsourcing-select" :class="{ compact, 'opens-up': above }">
    <button ref="trigger" class="select-field" type="button" role="combobox" aria-haspopup="listbox"
      :aria-expanded="open" :aria-controls="open ? listId : undefined" :aria-label="label"
      :aria-activedescendant="open ? listId + '-' + active : undefined" :disabled="disabled || !options.length"
      @click="open ? open = false : expand()" @keydown="keydown" @blur="open = false">
      <span>{{ selected?.label || placeholder || label }}</span>
      <VanIcon name="arrow-down" aria-hidden="true" />
    </button>
    <div v-if="open" :id="listId" ref="list" role="listbox" :aria-label="label" class="select-menu"
      :style="{ width: panelWidth + 'px', maxHeight: panelHeight + 'px' }">
      <div v-for="(option, i) in options" :id="listId + '-' + i" :key="option.value" role="option"
        :aria-selected="option.value === modelValue" class="select-option" :class="{ active: active === i }"
        @mousedown.prevent @click="choose(i)">
        <span>{{ option.label }}<small v-if="option.description">{{ option.description }}</small></span>
        <VanIcon v-if="option.value === modelValue" name="success" aria-hidden="true" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.outsourcing-select { position: relative; min-width: 0; max-width: 100%; }
.select-field { display: flex; align-items: center; justify-content: space-between; gap: 10px; width: 100%; min-height: 48px; padding: 8px 13px; border: 1px solid #cedaec; border-radius: 8px; background: #eff5ff; color: #152543; font-size: 17px; font-weight: 650; text-align: left; line-height: 1.4; cursor: pointer; }
.select-field span, .select-option span { min-width: 0; overflow-wrap: anywhere; }
.select-field i, .select-option i { flex: none; }
.select-field i { font-size: 15px; }
.select-field[aria-expanded="true"] { border-color: #6a9ce9; }
.select-field[aria-expanded="true"] i { transform: rotate(180deg); }
.select-field:focus-visible { outline: 2px solid #176bea; outline-offset: 2px; }
.select-field:disabled { opacity: .6; }
.compact { display: inline-block; }
.compact .select-field { width: auto; min-height: 44px; padding: 6px 10px; border-color: transparent; background: #ebf3ff; color: #0754bb; font-size: 16px; }
.select-menu { position: absolute; z-index: 5; inset-inline-start: 0; top: calc(100% + 4px); padding: 4px; overflow-y: auto; overscroll-behavior: contain; border: 1px solid #cfdaea; border-radius: 10px; background: #fff; box-shadow: 0 5px 16px #203a5e26; }
.opens-up .select-menu { top: auto; bottom: calc(100% + 4px); }
.select-option { display: flex; align-items: center; justify-content: space-between; gap: 10px; min-height: 44px; padding: 9px 11px; border-radius: 6px; color: #1f2f46; font-size: 16px; font-weight: 500; text-align: left; line-height: 1.45; cursor: pointer; }
.select-option[aria-selected="true"] { background: #eaf2ff; color: #165ac0; font-weight: 650; }
.select-option small { display: block; color: #536782; font-size: 13px; font-weight: 400; }
.select-field:focus-visible + .select-menu .active { outline: 2px solid #397aca; outline-offset: -2px; }
@media (hover: hover) { .select-option:hover { background: #f1f6fc; } }
</style>
