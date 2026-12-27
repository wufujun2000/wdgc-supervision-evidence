<script setup lang="ts">
import { computed } from 'vue'
import EmptyStateCard from '@/components/common/EmptyStateCard.vue'
import MobileTabBar from '@/components/common/MobileTabBar.vue'
import UploadQueueCard from '@/components/queue/UploadQueueCard.vue'
import { useMpSessionStore } from '@/store/mpSessionStore'
import { useUploadQueueStore } from '@/store/uploadQueueStore'
import { useUserStore } from '@/store/userStore'

definePage({
  name: 'upload-queue',
  style: {
    navigationBarTitleText: '弱网上传队列',
  },
})

const sessionStore = useMpSessionStore()
const queueStore = useUploadQueueStore()
const userStore = useUserStore()

const items = computed(() =>
  queueStore.listVisible(sessionStore.selectedProjectId, userStore.userInfo?.id ?? null),
)

const pendingCount = computed(() => items.value.filter(i => i.status !== 'completed').length)

async function handleResume(id: string) {
  const status = await queueStore.resumeItem(id)
  if (status === 'completed') {
    await sessionStore.refreshCurrentProject().catch(() => {})
    uni.showToast({ title: '已续传并完成存证固化', icon: 'success' })
    return
  }
  if (status === 'uploaded_pending_seal') {
    uni.showToast({ title: '分片已传，请回节点完成固化', icon: 'none' })
    return
  }
  uni.showToast({ title: '续传未完成，会话已保留', icon: 'none' })
}

async function handlePause(id: string) {
  await queueStore.pauseItem(id)
  uni.showToast({ title: '已暂停并保留断点会话', icon: 'none' })
}

function handleRemove(id: string) {
  uni.showModal({
    title: '移除队列记录',
    content: '确认移除该条本地队列记录？已上传固化的远端证据不受影响。',
    confirmText: '确认移除',
    cancelText: '取消',
    success: (res) => {
      if (res.confirm)
        queueStore.removeItem(id)
    },
  })
}
</script>

<template>
  <view class="q-page">
    <view class="q-body">
      <view class="q-summary">
        <text class="q-summary__title">
          2MiB 分片断点续传队列
        </text>
        <text class="q-summary__desc">
          当前项目本人待传 {{ pendingCount }} 项（共 {{ items.length }} 项）。所有证据均经服务端分片校验与 SHA256 固化；离线文件迁入持久化沙箱后仍可按原会话续传。
        </text>
      </view>

      <view v-if="items.length > 0" class="q-list">
        <UploadQueueCard
          v-for="item in items"
          :key="item.id"
          :item="item"
          @resume="handleResume"
          @pause="handlePause"
          @remove="handleRemove"
        />
      </view>
      <EmptyStateCard v-else title="暂无上传队列记录" desc="弱网中断或上传中的现场影像将自动登记于此，支持断点续传。" />
    </view>

    <MobileTabBar active="queue" />
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.q-page {
  min-height: 100vh;
  background-color: $bg-page;
}

.q-body {
  padding: $space-page $space-page $tabbar-safe-padding;
  display: flex;
  flex-direction: column;
  gap: 16rpx;
}

.q-summary {
  @include soft-info-banner;
  display: flex;
  flex-direction: column;
  gap: 6rpx;

  &__title {
    font-size: 27rpx;
    font-weight: 700;
    color: $brand-title-deep;
  }

  &__desc {
    font-size: 22rpx;
    line-height: 1.5;
    color: $text-secondary;
  }
}

.q-list {
  display: flex;
  flex-direction: column;
  gap: 14rpx;
}
</style>
