<script setup lang="ts">
import { computed, reactive, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import type { FormInstance, FormRules } from 'element-plus';
import { Lock, User } from '@element-plus/icons-vue';
import { getAuthErrorMessage } from '@/api/auth';
import BrandLogo from '@/layouts/modules/global-menu/brand-logo.vue';
import WeComQrLogin from '@/components/auth/WeComQrLogin.vue';
import { resolveSafeRedirect } from '@/router/loginRedirect';
import { useAuthStore } from '@/stores/auth';
import type { AuthResponse } from '@/types/auth';
import ProductDrawing from './modules/product-drawing.vue';

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

const formRef = ref<FormInstance>();
const form = reactive({ username: '', password: '' });
const rules: FormRules<typeof form> = {
  username: [
    { required: true, message: '请输入用户名', trigger: 'blur' },
    { max: 150, message: '用户名不能超过 150 个字符', trigger: 'blur' }
  ],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    { max: 128, message: '密码不能超过 128 个字符', trigger: 'blur' }
  ]
};
const submitting = ref(false);

const mode = ref<'password' | 'qr'>('password');
const switching = ref(false);
const qrLogin = ref<InstanceType<typeof WeComQrLogin>>();
const target = computed(() => resolveSafeRedirect(route.query.redirect));
/** 知识库和授权确认页由后端提供，不属于前端路由 */
const serverTarget = computed(
  () => target.value.startsWith('/kb/') || /^\/oauth\/authorize\?resume=[0-9a-f]{32}$/.test(target.value)
);
/** 扫码后由后端整页跳回，地址要带部署子路径 */
const qrNextPath = computed(() =>
  serverTarget.value ? target.value : `${import.meta.env.BASE_URL}${target.value.slice(1)}`
);

const modes = [
  { value: 'password', label: '账号登录' },
  { value: 'qr', label: '企业微信扫码' }
] as const;

async function changeMode(next: 'password' | 'qr') {
  if (submitting.value || switching.value || next === mode.value) return;
  if (next === 'qr') {
    mode.value = 'qr';
    return;
  }
  switching.value = true;
  try {
    if (await qrLogin.value?.cancel()) mode.value = 'password';
  } finally {
    switching.value = false;
  }
}

async function enter() {
  if (auth.waitingForRole && target.value.startsWith('/kb/')) await router.replace({ name: 'waiting-role' });
  else if (serverTarget.value) window.location.replace(target.value);
  else await router.replace(target.value);
}

async function continueSession(response: AuthResponse) {
  auth.applyAuthResponse(response);
  await enter();
}

async function submit() {
  if (submitting.value) return;
  const valid = await formRef.value?.validate().catch(() => false);
  if (!valid) return;
  submitting.value = true;
  try {
    await auth.login({ username: form.username.trim(), password: form.password });
    ElMessage.success('登录成功');
    await enter();
  } catch (error) {
    ElMessage.error(getAuthErrorMessage(error));
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <main class="login">
    <section class="login__intro" aria-label="企业运营协同平台">
      <BrandLogo class="login__logo" />
      <ProductDrawing class="login__drawing" />
      <p class="login__caption">客户、订单、生产，在一条链路上协同</p>
    </section>

    <section class="login__panel" aria-labelledby="login-title">
      <div class="login__form">
        <h1 id="login-title" class="login__title">登录 HiTree ERP</h1>
        <div class="login__modes" role="group" aria-label="登录方式">
          <button
            v-for="item in modes"
            :key="item.value"
            type="button"
            :aria-pressed="mode === item.value"
            :disabled="submitting || switching"
            @click="changeMode(item.value)"
          >
            {{ item.label }}
          </button>
        </div>
        <ElForm
          v-show="mode === 'password'"
          ref="formRef"
          :model="form"
          :rules="rules"
          size="large"
          label-position="top"
          hide-required-asterisk
          @submit.prevent="submit"
        >
          <ElFormItem label="账号" prop="username">
            <ElInput
              v-model="form.username"
              autocomplete="username"
              maxlength="150"
              placeholder="请输入账号"
              :prefix-icon="User"
              :disabled="submitting"
            />
          </ElFormItem>
          <ElFormItem label="密码" prop="password">
            <ElInput
              v-model="form.password"
              type="password"
              show-password
              autocomplete="current-password"
              maxlength="128"
              placeholder="请输入密码"
              :prefix-icon="Lock"
              :disabled="submitting"
            />
          </ElFormItem>
          <ElButton class="login__submit" type="primary" native-type="submit" :loading="submitting">登录</ElButton>
          <p class="mt-16px text-13px text-secondary">如无法登录，请联系系统管理员。</p>
        </ElForm>
        <WeComQrLogin
          v-if="mode === 'qr'"
          ref="qrLogin"
          :next-path="qrNextPath"
          :prepare="() => auth.initialize()"
          @authenticated="continueSession"
        />
      </div>
      <p class="login__footer">企业数据仅供授权人员使用</p>
    </section>
  </main>
</template>

<style scoped lang="scss">
.login {
  display: grid;
  min-height: 100%;
  grid-template-columns: minmax(0, 1.15fr) minmax(440px, 1fr);

  &__intro {
    display: flex;
    min-height: 0;
    flex-direction: column;
    padding: 40px 48px;
    color: var(--erp-color-text-inverse);
    background: var(--erp-color-brand-pressed);
  }

  &__logo {
    width: 150px;
    height: 50px;
    margin-left: -11px; // 图片自带留白，让标识和下面的文字左对齐

    --erp-logo-color: var(--erp-color-text-inverse);
    --erp-color-text-primary: var(--erp-color-text-inverse);
  }

  &__drawing {
    width: min(620px, 100%);
    min-height: 0;
    flex: 1;
    margin: 16px auto;
  }

  &__caption {
    flex: none;
    font-size: 16px;
  }

  &__panel {
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 40px 48px;
    background: var(--erp-color-surface);
  }

  &__form {
    width: min(360px, 100%);
    min-height: 480px;
    margin: auto 0;
  }

  &__title {
    font-size: 28px;
    font-weight: 600;
    line-height: 40px;
  }

  &__modes {
    display: flex;
    gap: 28px;
    margin: 24px 0;
    border-bottom: 1px solid var(--erp-color-border);

    button {
      height: 40px;
      margin-bottom: -1px;
      border-bottom: 2px solid transparent;
      color: var(--erp-color-text-secondary);
      background: transparent;
      font-size: 15px;

      &:hover:not(:disabled) {
        color: var(--erp-color-text-primary);
      }

      &[aria-pressed='true'] {
        border-bottom-color: var(--erp-color-brand);
        color: var(--erp-color-selected-text);
        font-weight: 600;
      }

      &:disabled {
        cursor: wait;
      }
    }
  }

  // 给报错文字留出位置
  :deep(.el-form-item) {
    margin-bottom: 26px;
  }

  &__submit {
    width: 100%;
    height: 44px;
    margin-top: 8px;
    font-size: 15px;
  }

  &__footer {
    color: var(--erp-color-text-muted);
    font-size: 12px;
  }

  // 共用的扫码组件按深色底写的白字
  :deep(.wecom-login) {
    color: var(--erp-color-text-primary);
  }
}

@media (width < 900px) {
  .login {
    grid-template-rows: auto minmax(0, 1fr);
    grid-template-columns: minmax(0, 1fr);

    &__intro {
      padding: 16px 24px;
    }

    &__drawing,
    &__caption {
      display: none;
    }

    &__panel {
      padding: 32px 24px 24px;
    }

    &__form {
      margin: 0 0 auto;
    }
  }
}
</style>
