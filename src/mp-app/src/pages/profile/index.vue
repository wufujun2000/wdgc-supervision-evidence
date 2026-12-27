<script setup lang="ts">
import { computed, ref } from 'vue'
import MobileTabBar from '@/components/common/MobileTabBar.vue'
import ChangePasswordPopup from '@/components/profile/ChangePasswordPopup.vue'
import { PROJECT_ROLE, PROJECT_STATUS_META } from '@/constants/enums'
import { useMpSessionStore } from '@/store/mpSessionStore'
import { useUserStore } from '@/store/userStore'
import { reLaunchLogin } from '@/utils/mpNav'
import { maskMobile } from '@/utils/password'

definePage({
  name: 'profile',
  style: {
    navigationBarTitleText: '个人中心',
  },
})

const userStore = useUserStore()
const sessionStore = useMpSessionStore()
const showPwd = ref(false)

const user = computed(() => userStore.userInfo)
const project = computed(() => sessionStore.currentProject)
const appointment = computed(() => sessionStore.myAppointment)

function confirmLogout() {
  uni.showModal({
    title: '退出登录',
    content: '确认退出当前监理账号并清除本地登录凭证？',
    confirmText: '确认退出',
    cancelText: '取消',
    success: async (res) => {
      if (res.confirm)
        await userStore.logout()
    },
  })
}

async function onPwdChanged() {
  await userStore.logout()
}
</script>

<template>
  <view class="profile-page">
    <view class="profile-body">
      <view class="hero-card">
        <view class="avatar">
          <wd-icon name="user" size="28px" color="#ffffff" />
        </view>
        <view class="hero-info">
          <text class="hero-info__name">
            {{ user?.name || user?.username || '未登录' }}
          </text>
          <text class="hero-info__sub">
            账号：{{ user?.username || '-' }} · {{ maskMobile(user?.mobile, false) }}
          </text>
        </view>
      </view>

      <wd-cell-group border>
        <wd-cell title="当前工程项目" :value="project ? (project.short_name || project.name) : '未选择'" is-link @click="reLaunchLogin(true)" />
        <wd-cell
          v-if="project"
          title="项目状态"
          :value="PROJECT_STATUS_META[project.status].label"
        />
        <wd-cell
          title="本项目任命角色"
          :value="appointment ? PROJECT_ROLE[appointment.role_code].label : '无现场任命（仅企业视角）'"
        />
        <wd-cell
          v-if="appointment?.role_code === 'SP'"
          title="负责危大类别"
          :value="appointment.hazard_codes.join(' / ') || '未配置'"
        />
        <wd-cell
          title="微信绑定状态"
          :value="user?.wx_login ? '已绑定微信' : '未绑定（或使用账密通道）'"
        />
        <wd-cell title="修改登录密码" is-link @click="showPwd = true" />
      </wd-cell-group>

      <view class="session-note">
        <text>会话安全策略：移动端登录凭证遵循平台绝对有效期上限，手机号默认脱敏展示，严禁客户端直接持有云存储原始密钥。</text>
      </view>

      <wd-button type="error" plain block @click="confirmLogout">
        退出当前账号
      </wd-button>
    </view>

    <ChangePasswordPopup
      v-model:show="showPwd"
      :mobile="user?.mobile"
      @success="onPwdChanged"
    />

    <MobileTabBar active="profile" />
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.profile-page {
  min-height: 100vh;
  background-color: $bg-page;
}

.profile-body {
  padding: $space-page $space-page $tabbar-safe-padding;
  display: flex;
  flex-direction: column;
  gap: 18rpx;
}

.hero-card {
  background: $brand-hero-gradient;
  border-radius: 20rpx;
  padding: 28rpx 24rpx;
  color: $text-on-dark;
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 18rpx;
}

.avatar {
  width: 88rpx;
  height: 88rpx;
  border-radius: $radius-pill;
  background-color: rgba(255, 255, 255, 0.2);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.hero-info {
  display: flex;
  flex-direction: column;
  gap: 6rpx;
  min-width: 0;

  &__name {
    font-size: 32rpx;
    font-weight: 700;
  }

  &__sub {
    font-size: 22rpx;
    color: $text-on-dark-muted;
  }
}

.session-note {
  @include soft-info-banner;
  font-size: 21rpx;
  line-height: 1.5;
  color: $text-secondary;
}
</style>
