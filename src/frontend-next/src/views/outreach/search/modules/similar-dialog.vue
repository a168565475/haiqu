<script setup lang="ts">
import { computed } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import BilingualSelect from '../../BilingualSelect.vue';
import type { useSimilarSearch } from '../use-search-launch';
import { useSearchPageContext } from '../use-search-page';

const props = defineProps<{ similar: ReturnType<typeof useSimilarSearch> }>();
const { page, busy, countryOptions, pinnedMarkets } = useSearchPageContext();
const { similarVisible, similarError, similarForm, seedOptions, seedLoading, searchSeeds, startSimilar } =
  props.similar;

const dimensions = computed(() => page.value?.options.lookalike_dimensions ?? []);

function loadSeeds() {
  if (!seedOptions.value.length) searchSeeds('');
}
</script>

<template>
  <AppWindowDialog v-model="similarVisible" title="找同类" :width="640" :close-on-click-modal="false">
    <ElAlert v-if="similarError" class="mb-12px!" type="error" show-icon :closable="false" :title="similarError" />
    <ElForm label-position="top" @submit.prevent>
      <ElFormItem label="参考公司（1 到 5 家）" class="is-tall" required>
        <ElSelect
          v-model="similarForm.seed_ids"
          multiple
          filterable
          remote
          :multiple-limit="5"
          :remote-method="searchSeeds"
          :loading="seedLoading"
          placeholder="输入公司名或官网"
          @focus="loadSeeds"
        >
          <ElOption v-for="item in seedOptions" :key="item.id" :label="item.name" :value="item.id">
            <span class="flex justify-between gap-16px">
              {{ item.name }}
              <span class="text-12px text-secondary">{{ item.country_code }}</span>
            </span>
          </ElOption>
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="找哪国">
        <div class="w-224px">
          <BilingualSelect
            v-model="similarForm.market"
            :options="countryOptions"
            :multiple="false"
            show-code
            placeholder="同参考公司"
            :pinned="pinnedMarkets"
          />
        </div>
      </ElFormItem>
      <ElFormItem label="比较哪些方面" required>
        <ElCheckboxGroup v-model="similarForm.dimensions">
          <ElCheckbox v-for="item in dimensions" :key="item.value" :value="item.value">{{ item.label }}</ElCheckbox>
        </ElCheckboxGroup>
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton @click="similarVisible = false">取消</ElButton>
      <ElButton type="primary" :loading="busy === 'similar'" @click="startSimilar">开始搜索</ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
/* 窗口把下拉框固定成一行高，选了几家公司要能换行 */
.is-tall :deep(.el-select__wrapper.el-select__wrapper.el-select__wrapper) {
  height: auto !important;
}
</style>
