<script setup lang="ts">
import type { LocalDraftMedia } from '@/store/mpSessionStore'
import { computed, ref } from 'vue'
import { resolveTaskActionGuard } from '@/adapter'
import CameraWorkbench from '@/components/capture/CameraWorkbench.vue'
import CaptureOptionalPanel from '@/components/capture/CaptureOptionalPanel.vue'
import PaperDocCapture from '@/components/capture/PaperDocCapture.vue'
import { CAPTURE_MODE, getCategoryShort, getStageLabel } from '@/constants/enums'
import { useMpSessionStore } from '@/store/mpSessionStore'
import { useUserStore } from '@/store/userStore'
import { returnToTasksPage } from '@/utils/mpNav'

definePage({
  name: 'capture',
  style: {
    navigationBarTitleText: '现场相机实拍',
  },
})

const userStore = useUserStore()
const sessionStore = useMpSessionStore()

const drafts = ref<LocalDraftMedia[]>([])
const paperDocs = ref<LocalDraftMedia[]>([])
const supplementNote = ref('')
const gps = ref('')
const bimCode = ref('')
const hasDefect = ref(false)
const submitting = ref(false)

const task = computed(() => sessionStore.activeTask)
const project = computed(() => sessionStore.currentProject)

const guard = computed(() => {
  if (!task.value || !project.value)
    return null
  return resolveTaskActionGuard({
    task: task.value,
    sealedEvidenceCount: sessionStore.projectSealedMediaByNode(task.value.id).filter(m => m.status === 'sealed').length,
    projectStatus: project.value.status,
    enterpriseFrozen: sessionStore.enterpriseFrozen,
    projectRole: sessionStore.myProjectRole,
    boundCategories: sessionStore.myHazardCodes,
    currentUserId: userStore.userInfo?.id ?? null,
  })
})

function validateBeforeSubmit(): string | null {
  if (!task.value)
    return '未定位到节点任务'
  if (task.value.capture_mode === 'V') {
    const hasVideo = drafts.value.some(d => d.mediaType === 'video')
    const photoCount = drafts.value.filter(d => d.mediaType === 'photo').length
    if (!hasVideo && photoCount < 1)
      return '视频＋照片节点请至少录制 1 段现场视频或拍摄照片锚定起止'
  }
  else {
    const photoCount = drafts.value.filter(d => d.mediaType === 'photo').length
    if (photoCount < 2)
      return '仅照片节点须至少拍摄 2 张现场照片（全景 1＋细部 1）'
  }
  if (supplementNote.value.trim().length > 50)
    return '常规补充说明（B104）不得超过 50 字'
  return null
}

function handleSubmit() {
  if (!task.value || !guard.value?.canCapture || submitting.value)
    return
  const errMsg = validateBeforeSubmit()
  if (errMsg) {
    uni.showToast({ title: errMsg, icon: 'none' })
    return
  }
  const defectTip = hasDefect.value
    ? '\n\n已勾选「发现风险隐患」：本次常规影像将原样固化（绝不转为隐患 _QZ），提交后节点转入「待整改复查」，请前往隐患页分步随拍 4 项必齐材料。'
    : '\n\n提交后节点将直接闭环（closed_normal）。'
  uni.showModal({
    title: '确认提交常规履证固化',
    content: `节点：${task.value.node_code} · ${task.value.site_part}${defectTip}\n\n提交后即永久存证锁定、不可删除修改，请确认节点与影像无误。`,
    confirmText: '确认固化',
    cancelText: '再检查',
    success: async (res) => {
      if (!res.confirm || !task.value)
        return
      submitting.value = true
      try {
        const updated = await sessionStore.submitNormalNode({
          task: task.value,
          drafts: drafts.value,
          paperDocs: paperDocs.value,
          supplementNote: supplementNote.value,
          gps: gps.value,
          bimCode: bimCode.value,
          hasDefect: hasDefect.value,
        })
        drafts.value = []
        paperDocs.value = []
        if (updated.node_status === 'pending_rectify') {
          setTimeout(() => {
            uni.showModal({
              title: '已转入待整改复查',
              content: '常规履证已原样固化。是否立即前往隐患页分步随拍隐患原貌、通知单、完成照及回复单？',
              confirmText: '去隐患页',
              cancelText: '回任务台',
              success: (navRes) => {
                if (navRes.confirm) {
                  uni.redirectTo({ url: '/pages/hazard/index' })
                }
                else {
                  sessionStore.tasksInitialTab = 'pending_rectify'
                  returnToTasksPage()
                }
              },
            })
          }, 80)
        }
        else {
          uni.showToast({ title: '已固化并正常闭环', icon: 'success' })
          sessionStore.tasksInitialTab = 'closed'
          returnToTasksPage()
        }
      }
      catch (err) {
        uni.showToast({ title: err instanceof Error ? err.message : '提交失败', icon: 'none' })
      }
      finally {
        submitting.value = false
      }
    },
  })
}
</script>

<template>
  <view class="cap-page">
    <view class="cap-body">
      <view v-if="!task || !project || !guard?.canCapture" class="block-card">
        <text class="block-card__title">
          当前不可执行现场采集
        </text>
        <text class="block-card__desc">
          {{ guard?.captureReason || '请返回任务工作台选择待留证节点。' }}
        </text>
        <wd-button type="primary" size="small" @click="returnToTasksPage">
          返回任务工作台
        </wd-button>
      </view>

      <template v-else>
        <view class="task-banner">
          <view class="task-banner__top">
            <wd-tag type="primary" size="small">
              {{ CAPTURE_MODE[task.capture_mode].label }}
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

        <view class="section-card">
          <CameraWorkbench
            v-model:drafts="drafts"
            :capture-mode="task.capture_mode"
            title="常规履证影像（原样固化，不转 _QZ）"
            :disabled="submitting"
          />
        </view>

        <view class="section-card">
          <PaperDocCapture
            v-model:paper-docs="paperDocs"
            title="随行纸质单据翻拍（选填）"
            default-doc-prefix="JL"
            :disabled="submitting"
          />
        </view>

        <CaptureOptionalPanel
          v-model:supplement-note="supplementNote"
          v-model:gps="gps"
          v-model:bim-code="bimCode"
        />

        <view class="defect-card">
          <view class="defect-card__row">
            <view class="defect-card__info">
              <text class="defect-card__title">
                本次发现风险隐患
              </text>
              <text class="defect-card__desc">
                开启后常规影像仍原样固化，节点转入待整改复查，随后在隐患页分步补拍 4 项材料。
              </text>
            </view>
            <wd-switch v-model="hasDefect" active-color="#d97706" />
          </view>
        </view>

        <wd-button type="primary" block size="large" :loading="submitting" @click="handleSubmit">
          {{ hasDefect ? '固化常规履证并转入待整改' : '提交常规履证并闭环' }}
        </wd-button>
      </template>
    </view>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.cap-page {
  min-height: 100vh;
  background-color: $bg-page;
}

.cap-body {
  padding: $space-page $space-page calc(48rpx + env(safe-area-inset-bottom));
  display: flex;
  flex-direction: column;
  gap: 16rpx;
}

.block-card,
.section-card,
.defect-card {
  @include card-surface;
  display: flex;
  flex-direction: column;
  gap: 12rpx;
}

.block-card__title {
  font-size: 29rpx;
  font-weight: 700;
}

.block-card__desc {
  font-size: 24rpx;
  color: $text-secondary;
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

.defect-card__row {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
}

.defect-card__info {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 4rpx;
}

.defect-card__title {
  font-size: 27rpx;
  font-weight: 600;
  color: $text-primary;
}

.defect-card__desc {
  font-size: 21rpx;
  color: $text-secondary;
  line-height: 1.45;
}
</style>
