<script setup lang="ts">
import type { AdaptedNodeTask } from '@/adapter'
import { computed, ref } from 'vue'
import EmptyStateCard from '@/components/common/EmptyStateCard.vue'
import MobileTabBar from '@/components/common/MobileTabBar.vue'
import ScopeGuardCard from '@/components/common/ScopeGuardCard.vue'
import DirectorReviewCard from '@/components/review/DirectorReviewCard.vue'
import DirectorReviewDrawer from '@/components/review/DirectorReviewDrawer.vue'
import { PROJECT_STATUS_META } from '@/constants/enums'
import { useMpSessionStore } from '@/store/mpSessionStore'

definePage({
  name: 'director-review',
  style: {
    navigationBarTitleText: '总监审阅批注',
  },
})

const sessionStore = useMpSessionStore()
const showDrawer = ref(false)
const activeNodeId = ref(0)
const submitting = ref(false)

const project = computed(() => sessionStore.currentProject)
const isDirector = computed(() => sessionStore.myProjectRole === 'SZ')
const canComment = computed(() =>
  Boolean(
    isDirector.value
    && !sessionStore.enterpriseFrozen
    && project.value
    && PROJECT_STATUS_META[project.value.status].canDirectorComment,
  ),
)

const activeTask = computed(() => sessionStore.tasks.find(t => t.id === activeNodeId.value) ?? null)
const activeMedia = computed(() => activeTask.value ? sessionStore.projectSealedMediaByNode(activeTask.value.id) : [])
const activeReviews = computed(() => activeTask.value ? (sessionStore.reviewsByNodeId[activeTask.value.id] ?? []) : [])

function mediaStats(nodeId: number) {
  const list = sessionStore.projectSealedMediaByNode(nodeId)
  return {
    sealedCount: list.filter(m => m.status === 'sealed').length,
    tamperedCount: list.filter(m => m.sha256_tampered).length,
    reviewCount: (sessionStore.reviewsByNodeId[nodeId] ?? []).length,
  }
}

async function openTask(task: AdaptedNodeTask) {
  activeNodeId.value = task.id
  showDrawer.value = true
  try {
    await sessionStore.loadNodeReviews(task.id)
  }
  catch {
    // 保留已有缓存
  }
}

async function handleSubmitComment(content: string, onSuccess?: () => void) {
  if (!activeNodeId.value)
    return
  submitting.value = true
  try {
    await sessionStore.addDirectorReview(activeNodeId.value, content)
    onSuccess?.()
    uni.showToast({ title: '已追加审阅批注', icon: 'success' })
  }
  catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '批注失败', icon: 'none' })
  }
  finally {
    submitting.value = false
  }
}

async function handleVerifyHash(mediaId: number) {
  try {
    const res = await sessionStore.verifyMediaHash(mediaId)
    uni.showToast({ title: res.verified ? '哈希核验通过' : '哈希异常', icon: res.verified ? 'success' : 'none' })
  }
  catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '核验失败', icon: 'none' })
  }
}

onShow(async () => {
  if (sessionStore.selectedProjectId) {
    try {
      await sessionStore.refreshCurrentProject()
    }
    catch {
      // 保留当前视图
    }
  }
})
</script>

<template>
  <view class="rev-page">
    <view class="rev-body">
      <ScopeGuardCard
        v-if="!isDirector"
        mode="enterprise_no_site_role"
        title="仅本项目总监可追加审阅批注"
        desc="依据权责边界，专监、监理员及未获总监任命的企业管理账号不可执行总监审阅批注。"
      />

      <template v-else>
        <view class="rev-banner">
          <text class="rev-banner__title">
            总监只读审阅批注
          </text>
          <text class="rev-banner__desc">
            仅追加审阅意见，不打回、不回退或修改节点状态；项目已停工或已竣工时仍可追加批注留痕。
          </text>
        </view>

        <view v-if="sessionStore.tasks.length > 0" class="rev-list">
          <DirectorReviewCard
            v-for="task in sessionStore.tasks"
            :key="task.id"
            :task="task"
            :sealed-count="mediaStats(task.id).sealedCount"
            :tampered-count="mediaStats(task.id).tamperedCount"
            :review-count="mediaStats(task.id).reviewCount"
            @open="openTask"
          />
        </view>
        <EmptyStateCard v-else title="当前项目暂无可审阅节点" />
      </template>
    </view>

    <DirectorReviewDrawer
      v-model:show="showDrawer"
      :task="activeTask"
      :media-items="activeMedia"
      :reviews="activeReviews"
      :can-comment="canComment"
      :submitting="submitting"
      @submit-comment="handleSubmitComment"
      @preview-media="sessionStore.previewControlledMedia"
      @verify-hash="handleVerifyHash"
    />

    <MobileTabBar active="review" />
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.rev-page {
  min-height: 100vh;
  background-color: $bg-page;
}

.rev-body {
  padding: $space-page $space-page $tabbar-safe-padding;
  display: flex;
  flex-direction: column;
  gap: 16rpx;
}

.rev-banner {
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
    color: $text-secondary;
    line-height: 1.5;
  }
}

.rev-list {
  display: flex;
  flex-direction: column;
  gap: 14rpx;
}
</style>
