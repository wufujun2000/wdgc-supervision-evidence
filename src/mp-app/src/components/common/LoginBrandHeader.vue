<script setup lang="ts">
</script>

<template>
  <view class="brand-header">
    <view class="brand-header__badge">
      <wd-icon name="secured" size="28px" color="#ffffff" />
    </view>
    <text class="brand-header__title">
      危大工程监理履职
    </text>
    <text class="brand-header__subtitle">
      现场影像证据链 · 分步随拍防篡改终端
    </text>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.brand-header {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  padding: 28rpx 0 20rpx;
  gap: 10rpx;

  &__badge {
    width: 96rpx;
    height: 96rpx;
    border-radius: 26rpx;
    background: $brand-hero-gradient;
    box-shadow: $shadow-banner;
    display: flex;
    align-items: center;
    justify-content: center;
    margin-bottom: 6rpx;
  }

  &__title {
    font-size: 38rpx;
    font-weight: 700;
    color: $brand-title-deep;
  }

  &__subtitle {
    font-size: 23rpx;
    color: $text-secondary;
  }
}
</style>
