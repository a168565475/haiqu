<script setup lang="ts">
import { computed } from 'vue';
import type { AiConnectionTest } from '@/types/outreach';

/** 测试连接的结果 */
const props = defineProps<{ result: AiConnectionTest }>();

/** 沿用获客的时，接口不说用的是哪个 Key */
const usedKey = computed(() => (props.result.key_name ? `「${props.result.key_name}」` : '获客的 Key'));
</script>

<template>
  <ElAlert
    data-testid="test-result"
    :type="result.ok ? 'success' : 'warning'"
    show-icon
    :closable="false"
    :title="result.ok ? `连接正常（用的是${usedKey}）` : result.error"
  >
    <p v-if="result.ok">
      型号 {{ result.model }}，耗时 {{ (result.latency_ms / 1000).toFixed(1) }} 秒，回答：{{ result.reply }}
      <span v-if="result.balance" class="ml-12px">账号余额 {{ result.balance }}</span>
    </p>
  </ElAlert>
</template>
