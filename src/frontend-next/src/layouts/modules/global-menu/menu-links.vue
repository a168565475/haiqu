<script setup lang="ts">
import type { MenuSection } from '../../use-erp-menu';
import { useMenuTodos } from '../../use-menu-todos';

/** 一个模块下的页面链接；展开的菜单和收起后弹出的菜单共用 */
defineProps<{ sections: MenuSection[]; activeItemKey: string }>();
const emit = defineEmits<{ select: [] }>();
const { countOf, countText, linkTo } = useMenuTodos();
</script>

<template>
  <div v-for="section in sections" :key="section.label" class="menu-links" :class="{ 'is-grouped': section.label }">
    <h3 v-if="section.label" class="menu-links__label">{{ section.label }}</h3>
    <ul>
      <li v-for="item in section.items" :key="item.key">
        <RouterLink
          v-if="item.to"
          :to="linkTo(item)"
          class="menu-link"
          :class="{ 'is-active': activeItemKey === item.key }"
          :aria-current="activeItemKey === item.key ? 'page' : undefined"
          :target="item.openInNewTab ? '_blank' : undefined"
          :rel="item.openInNewTab ? 'noopener noreferrer' : undefined"
          :aria-label="item.openInNewTab ? `${item.label}（在新标签页打开）` : undefined"
          @click="emit('select')"
        >
          <span class="menu-link__label">{{ item.label }}</span>
          <span v-if="countOf(item)" class="menu-link__count" :title="`${countOf(item)} 件要办`">
            {{ countText(item) }}
          </span>
        </RouterLink>
        <span v-else class="menu-link is-disabled" :title="`${item.label}（暂未开放）`">{{ item.label }}</span>
      </li>
    </ul>
  </div>
</template>

<style scoped lang="scss">
/* 组名加粗、后面拖一条线，组里的页面再往里缩；组与组之间留空，一眼看出哪几页是一组 */
.menu-links__label {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 12px 4px var(--menu-link-indent, 12px);
  color: var(--erp-color-text-primary);
  font-size: 13px;
  font-weight: 600;
  line-height: 18px;

  &::after {
    height: 1px;
    flex: 1;
    background: color-mix(in srgb, currentcolor 22%, transparent);
    content: '';
  }
}

.menu-links + .menu-links {
  margin-top: 12px;
}

.menu-link {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 2px;
  padding: 6px 12px 6px var(--menu-link-indent, 12px);
  border-radius: var(--erp-radius-control);
  color: var(--erp-color-text-regular);
  font-size: 14px;
  line-height: 22px;

  &:hover {
    background: var(--erp-color-neutral-hover);
  }

  &:focus-visible {
    outline-offset: -2px;
  }

  &.is-active {
    color: var(--erp-color-selected-text);
    background: var(--erp-color-selected);
    font-weight: 500;
  }

  &.is-disabled {
    color: var(--erp-color-text-disabled);
    cursor: not-allowed;
  }

  .is-grouped & {
    padding-left: var(--menu-group-link-indent, 24px);
  }

  &__label {
    overflow: hidden;
    min-width: 0;
    flex: 1;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &__count {
    min-width: 18px;
    flex: none;
    padding: 0 5px;
    border-radius: 9px;
    color: #fff;
    background: var(--erp-color-badge);
    font-size: 12px;
    font-variant-numeric: tabular-nums;
    font-weight: 500;
    line-height: 18px;
    text-align: center;
  }
}
</style>
