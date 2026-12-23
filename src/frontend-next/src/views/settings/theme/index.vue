<script setup lang="ts">
import { onMounted, ref } from 'vue';
import ThemeDrawer from '@/layouts/modules/theme-drawer/index.vue';
import PagePanel from '@/components/page/page-panel.vue';

const drawerVisible = ref(false);

onMounted(() => {
  drawerVisible.value = true;
});
</script>

<template>
  <PagePanel title="界面主题">
    <p class="mb-12px">颜色、深浅色和菜单布局在右侧的“主题配置”里调整，改完立即生效，只影响当前电脑上的浏览器。</p>
    <ElButton type="primary" @click="drawerVisible = true">打开主题配置</ElButton>
    <ThemeDrawer v-model="drawerVisible" />
  </PagePanel>
</template>
