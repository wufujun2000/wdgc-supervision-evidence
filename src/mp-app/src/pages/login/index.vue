<script setup lang="ts">
import { computed, ref } from 'vue'
import LoginAuthModal from '@/components/common/LoginAuthModal.vue'
import LoginBrandHeader from '@/components/common/LoginBrandHeader.vue'
import LoginFormCard from '@/components/common/LoginFormCard.vue'
import LoginProjectSelector from '@/components/common/LoginProjectSelector.vue'
import MpNavBar from '@/components/common/MpNavBar.vue'
import ScopeGuardCard from '@/components/common/ScopeGuardCard.vue'
import ChangePasswordPopup from '@/components/profile/ChangePasswordPopup.vue'
import { useWxLogin } from '@/composables/useWxLogin'
import { useMpSessionStore } from '@/store/mpSessionStore'
import { useUserStore } from '@/store/userStore'

definePage({
  name: 'login',
  type: 'home',
  style: {
    navigationBarTitleText: '危大工程监理履职',
    navigationStyle: 'custom',
  },
})

const userStore = useUserStore()
const sessionStore = useMpSessionStore()
const { wxLogin, wxPhoneLogin, wxBindAndLogin, wxPasswordLogin } = useWxLogin()

let isWeixinRuntime = false
// #ifdef MP-WEIXIN
isWeixinRuntime = true
// #endif

const loading = ref(false)
const showBindModal = ref(false)
const bindHint = ref('')
const showForcedPwd = ref(false)
const frozenTip = ref(false)

const isLoggedIn = computed(() => userStore.isLoggedIn())
const mustChangePwd = computed(() => Boolean(userStore.userInfo?.pwd_must_change))

onLoad(async (query) => {
  if (query?.reason === 'frozen')
    frozenTip.value = true
  if (userStore.isLoggedIn()) {
    if (userStore.userInfo?.pwd_must_change) {
      showForcedPwd.value = true
      return
    }
    try {
      await sessionStore.loadProjects()
    }
    catch {
      // 由 alova 拦截器统一提示
    }
  }
})

async function afterAuthenticated() {
  frozenTip.value = false
  if (userStore.userInfo?.pwd_must_change) {
    showForcedPwd.value = true
    return
  }
  if (sessionStore.isPlatformRole)
    return
  const projects = await sessionStore.loadProjects()
  if (projects.length === 1) {
    await sessionStore.selectProject(projects[0].id)
    uni.reLaunch({ url: '/pages/home/index' })
  }
}

async function handlePasswordLogin(payload: { username: string, password: string }) {
  loading.value = true
  try {
    // #ifdef MP-WEIXIN
    await wxPasswordLogin(payload.username, payload.password)
    // #endif
    // #ifndef MP-WEIXIN
    await userStore.login({ username: payload.username, password: payload.password })
    // #endif
    await afterAuthenticated()
  }
  catch (err) {
    const code = (err as { error_code?: string | null })?.error_code
    if (code === 'ENTERPRISE_FROZEN')
      frozenTip.value = true
  }
  finally {
    loading.value = false
  }
}

async function handleWxOneClick() {
  loading.value = true
  try {
    await wxLogin()
    await afterAuthenticated()
  }
  catch (err) {
    const code = (err as { error_code?: string | null })?.error_code
    if (code === 'WX_OPENID_UNBOUND') {
      bindHint.value = '当前微信尚未绑定账号，请使用企业开通的账号密码核验后完成绑定。'
      showBindModal.value = true
    }
  }
  finally {
    loading.value = false
  }
}

async function handleWxPhone(phoneCode: string) {
  loading.value = true
  try {
    await wxPhoneLogin(phoneCode)
    await afterAuthenticated()
  }
  catch (err) {
    const code = (err as { error_code?: string | null })?.error_code
    if (code === 'WX_OPENID_UNBOUND') {
      bindHint.value = '当前微信尚未绑定账号，请先完成账密核验绑定后再使用快捷登录。'
      showBindModal.value = true
    }
  }
  finally {
    loading.value = false
  }
}

async function handleBindSubmit(payload: { username: string, password: string }) {
  loading.value = true
  try {
    await wxBindAndLogin(payload.username, payload.password)
    showBindModal.value = false
    await afterAuthenticated()
  }
  catch (err) {
    const code = (err as { error_code?: string | null })?.error_code
    if (code === 'ENTERPRISE_FROZEN')
      frozenTip.value = true
  }
  finally {
    loading.value = false
  }
}

async function handleSelectProject(projectId: number) {
  loading.value = true
  try {
    await sessionStore.selectProject(projectId)
    uni.reLaunch({ url: '/pages/home/index' })
  }
  catch (err) {
    const code = (err as { error_code?: string | null })?.error_code
    if (code === 'ENTERPRISE_FROZEN')
      frozenTip.value = true
  }
  finally {
    loading.value = false
  }
}

async function handleLogout() {
  await userStore.logout()
}

async function handleForcedPwdSuccess() {
  await userStore.logout()
}
</script>

<template>
  <view class="login-page">
    <MpNavBar title="危大工程监理履职" :dark="false" />
    <view class="login-body">
      <LoginBrandHeader />

      <view v-if="frozenTip || sessionStore.enterpriseFrozen" class="frozen-banner">
        <text>当前所属企业已被冻结，已拦截新写入请求；如需查阅历史记录请核验账号状态或联系平台支持。</text>
      </view>

      <ScopeGuardCard
        v-if="isLoggedIn && sessionStore.isPlatformRole"
        mode="platform_isolated"
        title="平台管理账号端型隔离"
        desc="微信小程序端仅面向监理企业与项目现场人员。平台超管/系统管理员请使用电脑端管理平台。"
        action-text="退出当前账号"
        @action="handleLogout"
      />

      <LoginProjectSelector
        v-else-if="isLoggedIn && !mustChangePwd"
        :projects="sessionStore.projects"
        :selected-id="sessionStore.selectedProjectId"
        :loading="loading"
        @select="handleSelectProject"
        @logout="handleLogout"
      />

      <LoginFormCard
        v-else
        :loading="loading"
        :is-weixin-runtime="isWeixinRuntime"
        @password-login="handlePasswordLogin"
        @wx-one-click-login="handleWxOneClick"
        @wx-phone-login="handleWxPhone"
        @open-bind-modal="showBindModal = true"
      />
    </view>

    <LoginAuthModal
      v-model:show="showBindModal"
      :loading="loading"
      :hint="bindHint"
      @submit="handleBindSubmit"
    />

    <ChangePasswordPopup
      v-model:show="showForcedPwd"
      forced
      :mobile="userStore.userInfo?.mobile"
      @success="handleForcedPwdSuccess"
    />
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.login-page {
  min-height: 100vh;
  background: $bg-login-gradient;
  display: flex;
  flex-direction: column;
}

.login-body {
  padding: 20rpx 28rpx calc(48rpx + env(safe-area-inset-bottom));
  display: flex;
  flex-direction: column;
  gap: 22rpx;
}

.frozen-banner {
  background-color: $status-warning-bg;
  border: 1rpx solid #f6d5a8;
  border-radius: 12rpx;
  padding: 16rpx 18rpx;
  font-size: 23rpx;
  line-height: 1.5;
  color: #9a5700;
}
</style>
