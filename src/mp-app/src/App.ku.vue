<script setup lang="ts">
/**
 * 根组件容器：统一使用履证深海蓝（#2d69c1）浅色冷灰画布主题，
 * 避免旧模板玻璃水滴导航栏覆盖原生 #1d5fd1 导航色。
 */
const themeVars = {
  colorTheme: '#2d69c1',
  buttonPrimaryBgColor: '#2d69c1',
  buttonPrimaryBorderColor: '#2d69c1',
}

function syncPageBackground() {
  // #ifdef MP-WEIXIN || MP-ALIPAY || MP-BAIDU || MP-TOUTIAO || MP-QQ || MP-KUAISHOU
  uni.setBackgroundColor({
    backgroundColor: '#f4f6f9',
    backgroundColorTop: '#1d5fd1',
    backgroundColorBottom: '#f4f6f9',
  })
  // #endif
}

onMounted(syncPageBackground)
</script>

<template>
  <wd-config-provider :theme-vars="themeVars" theme="light" custom-class="page-wraper">
    <ku-root-view />
    <wd-notify />
    <wd-dialog />
    <wd-toast />
    <global-loading />
    <global-toast />
    <global-message />
    <global-dialog />
    <!-- #ifdef MP-WEIXIN -->
    <privacy-popup />
    <!-- #endif -->
  </wd-config-provider>
</template>
