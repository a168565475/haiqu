<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue';
import { useRouter } from 'vue-router';
import zhCn from 'element-plus/es/locale/lang/zh-cn';
import { installWeComRoleGuard } from '@/api/wecomSession';
import { usePageTabsIdentitySync } from '@/composables/usePageTabsIdentitySync';
import { useReferenceCacheSync } from '@/composables/useReferenceCacheSync';
import { useRouteIdentityBoundary } from '@/composables/useRouteIdentityBoundary';
import AccountSwitchControls from '@/components/auth/AccountSwitchControls.vue';
import BaseLayout from '@/layouts/base-layout/index.vue';
import { useAuthStore } from '@/stores/auth';

const router = useRouter();
const auth = useAuthStore();
const identityCurrent = useRouteIdentityBoundary(router, auth);
const accountSwitch = ref<InstanceType<typeof AccountSwitchControls>>();
const switchBusy = computed(() => accountSwitch.value?.busy ?? false);
const switchError = computed(() => accountSwitch.value?.flowError ?? '');

usePageTabsIdentitySync();
useReferenceCacheSync();
onBeforeUnmount(installWeComRoleGuard(router, auth));
</script>

<template>
  <ElConfigProvider :locale="zhCn">
    <AccountSwitchControls ref="accountSwitch" />
    <RouterView v-slot="{ Component, route }">
      <BaseLayout
        v-if="route.meta.layout === 'erp'"
        :route="route"
        :page="Component"
        :identity-current="identityCurrent"
        :switch-busy="switchBusy"
        :switch-error="switchError"
        @switch-account="accountSwitch?.openSwitchDialog()"
        @return-admin="accountSwitch?.returnAdmin()"
        @verify-identity="accountSwitch?.verifyIdentity()"
      />
      <div v-else class="h-full overflow-auto">
        <component :is="Component" />
      </div>
    </RouterView>
  </ElConfigProvider>
</template>
