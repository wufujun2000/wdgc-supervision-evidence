<script setup lang="ts">
import type { LocalDraftMedia } from '@/store/mpSessionStore'
import { computed, ref } from 'vue'
import { resolveHazardReadWriteState, resolveTaskActionGuard } from '@/adapter'
import HazardRectifyView from '@/components/hazard/HazardRectifyView.vue'
import { getCategoryShort, getStageLabel, getStatusLabel } from '@/constants/enums'
import { useMpSessionStore } from '@/store/mpSessionStore'
import { useUserStore } from '@/store/userStore'
import { returnToTasksPage } from '@/utils/mpNav'

definePage({
  name: 'hazard',
  style: {
    navigationBarTitleText: '隐患整改复查与销项',
  },
})

const userStore = useUserStore()
const sessionStore = useMpSessionStore()
const submitting = ref(false)
const justClosed = ref(false)

const task = computed(() => sessionStore.activeTask)
const project = computed(() => sessionStore.currentProject)
const nodeMedia = computed(() => task.value ? sessionStore.projectSealedMediaByNode(task.value.id) : [])
const nodeReviews = computed(() => task.value ? (sessionStore.reviewsByNodeId[task.value.id] ?? []) : [])

const roleGuard = computed(() => {
  if (!task.value || !project.value)
    return null
  return resolveTaskActionGuard({
    task: task.value,
    sealedEvidenceCount: nodeMedia.value.filter(m => m.status === 'sealed').length,
    linkedEvidenceCount: nodeMedia.value.length,
    projectStatus: project.value.status,
    enterpriseFrozen: sessionStore.enterpriseFrozen,
    projectRole: sessionStore.myProjectRole,
    boundCategories: sessionStore.myHazardCodes,
    currentUserId: userStore.userInfo?.id ?? null,
  })
})

/**
 * 读写分离核心（DoD #17 / T-0035-T-02）：
 * 企业冻结、项目已停工、项目已竣工均保留历史任务、双说明、已固化媒体与总监批注只读，
 * 严禁用「拦截卡片」遮蔽整个 HazardRectifyView！
 */
const rwState = computed(() =>
  resolveHazardReadWriteState({
    isPlatformRole: sessionStore.isPlatformRole,
    enterpriseFrozen: sessionStore.enterpriseFrozen,
    projectStatus: project.value?.status ?? null,
    hasTask: Boolean(task.value),
    canRectifyByRole: Boolean(roleGuard.value?.canRectify),
    nodeStatus: task.value?.node_status ?? null,
    rectifyReason: roleGuard.value?.rectifyReason,
  }),
)

onShow(async () => {
  if (task.value) {
    try {
      await sessionStore.loadNodeReviews(task.value.id)
    }
    catch {
      // 保留现有只读数据
    }
  }
})

async function handleAppendMedia(payload: {
  drafts: LocalDraftMedia[]
  rectifyUiTag: '_QZ' | '_GZ' | '_HW'
  relatedDocNos?: string
  onSuccess?: () => void
}) {
  if (!task.value)
    return
  submitting.value = true
  try {
    await sessionStore.appendHazardMedia({
      task: task.value,
      drafts: payload.drafts,
      rectifyUiTag: payload.rectifyUiTag,
      relatedDocNos: payload.relatedDocNos,
    })
    payload.onSuccess?.()
    uni.showToast({ title: '已上传并永久固化', icon: 'success' })
  }
  catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '固化失败', icon: 'none' })
  }
  finally {
    submitting.value = false
  }
}

async function handleSaveRectifyInfo(payload: { submitNote: string, rectifyDeadline: string }) {
  if (!task.value)
    return
  submitting.value = true
  try {
    await sessionStore.saveRectifyInfo({
      task: task.value,
      submitNote: payload.submitNote,
      rectifyDeadline: payload.rectifyDeadline,
      includeSubmitNote: true,
      includeDeadline: true,
    })
    uni.showToast({ title: '已独立更新隐患说明与期限', icon: 'success' })
  }
  catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '更新失败', icon: 'none' })
  }
  finally {
    submitting.value = false
  }
}

async function handleCloseHazard(payload: { rectifyNote: string }) {
  if (!task.value)
    return
  submitting.value = true
  try {
    await sessionStore.closeHazardNode({
      task: task.value,
      rectifyNote: payload.rectifyNote,
    })
    justClosed.value = true
    uni.showToast({ title: '隐患已销项闭环', icon: 'success' })
  }
  catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '销项失败', icon: 'none' })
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

function goTasks() {
  sessionStore.tasksInitialTab = (justClosed.value || task.value?.node_status === 'closed_rectified') ? 'closed' : 'pending_rectify'
  returnToTasksPage()
}
</script>

<template>
  <view class="hazard-page">
    <view class="hazard-body">
      <view v-if="!rwState.canViewHistory" class="block-card">
        <text class="block-card__title">
          无法打开隐患页面
        </text>
        <text class="block-card__desc">
          {{ rwState.readonlyNotice }}
        </text>
        <wd-button type="primary" size="small" @click="goTasks">
          返回任务工作台
        </wd-button>
      </view>

      <template v-else-if="task && project">
        <view class="task-banner">
          <view class="task-banner__top">
            <wd-tag :type="task.node_status === 'closed_rectified' ? 'success' : 'warning'" size="small">
              {{ getStatusLabel(task.node_status) }}
            </wd-tag>
            <text class="task-banner__code">
              {{ task.node_code }}
            </text>
          </view>
          <text class="task-banner__title">
            {{ task.process_name }}
          </text>
          <text class="task-banner__meta">
            {{ getCategoryShort(task.category_code) }} · {{ getStageLabel(task.stage_code) }} · {{ task.site_part }}
          </text>
        </view>

        <HazardRectifyView
          :task="task"
          :media-items="nodeMedia"
          :reviews="nodeReviews"
          :can-write="rwState.canWrite"
          :readonly-notice="rwState.readonlyNotice"
          :submitting="submitting"
          @append-media="handleAppendMedia"
          @save-rectify-info="handleSaveRectifyInfo"
          @close-hazard="handleCloseHazard"
          @preview-media="sessionStore.previewControlledMedia"
          @verify-hash="handleVerifyHash"
        />

        <wd-button plain type="primary" block @click="goTasks">
          返回任务工作台
        </wd-button>
      </template>
    </view>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.hazard-page {
  min-height: 100vh;
  background-color: $bg-page;
}

.hazard-body {
  padding: $space-page $space-page calc(48rpx + env(safe-area-inset-bottom));
  display: flex;
  flex-direction: column;
  gap: 16rpx;
}

.block-card {
  @include card-surface;
  display: flex;
  flex-direction: column;
  gap: 12rpx;

  &__title {
    font-size: 29rpx;
    font-weight: 700;
  }

  &__desc {
    font-size: 24rpx;
    color: $text-secondary;
  }
}

.task-banner {
  background: $brand-banner-gradient;
  border-radius: 18rpx;
  padding: 22rpx 24rpx;
  color: $text-on-dark;
  display: flex;
  flex-direction: column;
  gap: 8rpx;

  &__top {
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 10rpx;
  }

  &__code {
    font-family: monospace;
    font-size: 22rpx;
    color: $text-on-dark-muted;
  }

  &__title {
    font-size: 30rpx;
    font-weight: 700;
  }

  &__meta {
    font-size: 22rpx;
    color: #bfd0e6;
  }
}
</style>
