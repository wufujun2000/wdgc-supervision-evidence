<script setup lang="ts">
import { ref } from 'vue'

const props = defineProps<{
  loading: boolean
  isWeixinRuntime: boolean
}>()

const emit = defineEmits<{
  passwordLogin: [payload: { username: string, password: string }]
  wxOneClickLogin: []
  wxPhoneLogin: [phoneCode: string]
  openBindModal: []
}>()

const username = ref('')
const password = ref('')
const agreed = ref(false)
const activeTab = ref<'password' | 'wechat'>('password')

function handlePasswordSubmit() {
  if (!agreed.value) {
    uni.showToast({ title: '请先阅读并勾选用户协议与隐私指引', icon: 'none' })
    return
  }
  if (!username.value.trim() || !password.value) {
    uni.showToast({ title: '请输入账号和密码', icon: 'none' })
    return
  }
  emit('passwordLogin', { username: username.value.trim(), password: password.value })
}

function handleWxClick() {
  if (!agreed.value) {
    uni.showToast({ title: '请先阅读并勾选用户协议与隐私指引', icon: 'none' })
    return
  }
  emit('wxOneClickLogin')
}

function handleGetPhoneNumber(e: { detail?: { errMsg?: string, code?: string } }) {
  if (!agreed.value) {
    uni.showToast({ title: '请先阅读并勾选用户协议与隐私指引', icon: 'none' })
    return
  }
  if (e?.detail?.errMsg !== 'getPhoneNumber:ok' || !e.detail.code) {
    uni.showToast({ title: '已取消手机号授权或未获取凭证', icon: 'none' })
    return
  }
  emit('wxPhoneLogin', e.detail.code)
}
</script>

<template>
  <view class="login-card">
    <view class="tab-switch">
      <view
        class="tab-switch__item"
        :class="{ 'tab-switch__item--active': activeTab === 'password' }"
        @click="activeTab = 'password'"
      >
        <text>账号密码登录</text>
      </view>
      <view
        class="tab-switch__item"
        :class="{ 'tab-switch__item--active': activeTab === 'wechat' }"
        @click="activeTab = 'wechat'"
      >
        <text>微信快捷登录</text>
      </view>
    </view>

    <view v-if="activeTab === 'password'" class="form-stack">
      <view class="field-box">
        <text class="field-box__label">
          登录账号 / 手机号
        </text>
        <wd-input
          v-model="username"
          clearable
          placeholder="请输入账号或 11 位手机号"
          no-border
        />
      </view>
      <view class="field-box">
        <text class="field-box__label">
          登录密码
        </text>
        <wd-input
          v-model="password"
          show-password
          placeholder="请输入密码"
          no-border
        />
      </view>
      <view v-if="!props.isWeixinRuntime" class="h5-tip">
        <text>当前为非微信运行环境（H5）：仅支持查阅与联调校验，现场相机采集固化须在微信小程序完成专用通道登录。</text>
      </view>
      <wd-button
        type="primary"
        block
        size="large"
        :loading="props.loading"
        @click="handlePasswordSubmit"
      >
        {{ props.isWeixinRuntime ? '小程序专用账密登录' : '登录进入工作台' }}
      </wd-button>
    </view>

    <view v-else class="form-stack">
      <view class="wx-tip">
        <text>仅限已开通并完成账号密码绑定的项目监理人员使用；企业拥有者、管理员与平台账号请使用账号密码登录。</text>
      </view>
      <wd-button
        type="success"
        block
        size="large"
        :loading="props.loading"
        @click="handleWxClick"
      >
        微信已绑账号一键登录
      </wd-button>
      <button
        v-if="props.isWeixinRuntime"
        class="phone-btn"
        open-type="getPhoneNumber"
        :disabled="props.loading"
        @getphonenumber="handleGetPhoneNumber"
      >
        手机号快捷校验登录（已绑微信）
      </button>
      <view class="bind-link" @click="emit('openBindModal')">
        <text>首次使用微信？先用账密核验并绑定</text>
      </view>
    </view>

    <view class="agreement-row" @click="agreed = !agreed">
      <wd-checkbox v-model="agreed" shape="square" @click.stop />
      <text class="agreement-row__text">
        我已阅读并同意《用户协议》与《隐私保护指引》
      </text>
    </view>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.login-card {
  background: $bg-login-card;
  border: 1rpx solid $border-login-card;
  border-radius: $radius-login-card;
  box-shadow: $shadow-soft;
  padding: 28rpx 26rpx;
  display: flex;
  flex-direction: column;
  gap: 24rpx;
}

.tab-switch {
  display: flex;
  flex-direction: row;
  background-color: $bg-subcard;
  border-radius: 14rpx;
  padding: 6rpx;

  &__item {
    flex: 1;
    text-align: center;
    padding: 14rpx 0;
    border-radius: 10rpx;
    font-size: 26rpx;
    color: $text-secondary;

    &--active {
      background-color: #ffffff;
      color: $brand-primary;
      font-weight: 600;
      box-shadow: 0 2rpx 8rpx rgba(29, 59, 105, 0.08);
    }
  }
}

.form-stack {
  display: flex;
  flex-direction: column;
  gap: 18rpx;
}

.field-box {
  background-color: $bg-subcard;
  border: 1rpx solid $border-card;
  border-radius: 14rpx;
  padding: 12rpx 18rpx;
  display: flex;
  flex-direction: column;
  gap: 4rpx;

  &__label {
    font-size: 21rpx;
    color: $text-tertiary;
  }
}

.h5-tip,
.wx-tip {
  background-color: $sync-banner-bg;
  border: 1rpx solid $sync-banner-border;
  border-radius: 12rpx;
  padding: 14rpx 16rpx;
  font-size: 22rpx;
  line-height: 1.55;
  color: $sync-banner-text;
}

.phone-btn {
  width: 100%;
  height: 84rpx;
  line-height: 84rpx;
  border-radius: 999rpx;
  border: 1rpx solid $brand-primary-border;
  background-color: $brand-primary-soft;
  color: $brand-primary;
  font-size: 26rpx;
  font-weight: 600;
}

.bind-link {
  text-align: center;
  font-size: 23rpx;
  color: $brand-primary;
  padding: 6rpx 0;
}

.agreement-row {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 8rpx;

  &__text {
    font-size: 22rpx;
    color: $text-secondary;
  }
}
</style>
