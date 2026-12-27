<script setup lang="ts">
import type { AdaptedMediaItem, AdaptedNodeTask } from '@/adapter'
import type { ProjectNodeReviewOut } from '@/api/module_tenant'
import type { LocalDraftMedia } from '@/store/mpSessionStore'
import { computed, ref, watch } from 'vue'
import { computeHazardReadiness, HAZARD_STEP_LABELS } from '@/adapter'
import CameraWorkbench from '@/components/capture/CameraWorkbench.vue'
import PaperDocCapture from '@/components/capture/PaperDocCapture.vue'
import HazardReadinessBar from '@/components/hazard/HazardReadinessBar.vue'
import { ATTACH_TAG, MEDIA_TYPE } from '@/constants/enums'
import { formatDateTime } from '@/utils/date'

const props = defineProps<{
  task: AdaptedNodeTask
  mediaItems: AdaptedMediaItem[]
  reviews: ProjectNodeReviewOut[]
  canWrite: boolean
  readonlyNotice: string
  submitting: boolean
}>()

const emit = defineEmits<{
  appendMedia: [payload: { drafts: LocalDraftMedia[], rectifyUiTag: '_QZ' | '_GZ' | '_HW', relatedDocNos?: string, onSuccess?: () => void }]
  saveRectifyInfo: [payload: { submitNote: string, rectifyDeadline: string }]
  closeHazard: [payload: { rectifyNote: string }]
  previewMedia: [item: AdaptedMediaItem]
  verifyHash: [mediaId: number]
}>()

const readiness = computed(() => computeHazardReadiness(props.task.id, props.mediaItems))

const qzMediaDrafts = ref<LocalDraftMedia[]>([])
const qzPaperDrafts = ref<LocalDraftMedia[]>([])
const gzMediaDrafts = ref<LocalDraftMedia[]>([])
const hwMediaDrafts = ref<LocalDraftMedia[]>([])
const hwPaperDrafts = ref<LocalDraftMedia[]>([])

// 独立隐患说明（<=500，绝不与常规 B104 拼接）与整改期限（东八区 YYYY-MM-DD）
const editSubmitNote = ref(props.task.submit_note ?? '')
const editDeadline = ref(props.task.rectify_deadline ?? '')
// 独立复查销项说明（仅在最终销项提交写入 rectify_note，绝不覆写 submit_note）
const rectifyNote = ref('')

watch(() => props.task, (next) => {
  editSubmitNote.value = next.submit_note ?? ''
  editDeadline.value = next.rectify_deadline ?? ''
}, { deep: true })

function confirmSeal(title: string, content: string, onConfirm: () => void) {
  uni.showModal({
    title,
    content: `${content}\n\n提交后即永久存证锁定、不可删除修改，请确认节点与影像无误。`,
    confirmText: '确认固化',
    cancelText: '再检查',
    success: (res) => {
      if (res.confirm)
        onConfirm()
    },
  })
}

function submitStep(
  label: string,
  drafts: LocalDraftMedia[],
  rectifyUiTag: '_QZ' | '_GZ' | '_HW',
  clear: () => void,
) {
  if (!props.canWrite || props.submitting || drafts.length === 0)
    return
  const docNos = Array.from(new Set(drafts.map(d => d.docNo).filter(Boolean))).join(',')
  confirmSeal(`固化${label}`, `即将上传并锁定 ${drafts.length} 件【${label}】证据。`, () => {
    emit('appendMedia', {
      drafts: [...drafts],
      rectifyUiTag,
      relatedDocNos: docNos || undefined,
      onSuccess: clear,
    })
  })
}

function handleSaveRectifyInfo() {
  if (!props.canWrite || props.submitting)
    return
  const note = editSubmitNote.value.trim()
  if (note.length > 500) {
    uni.showToast({ title: '隐患说明不得超过 500 字', icon: 'none' })
    return
  }
  const deadline = editDeadline.value.trim()
  if (deadline && !/^\d{4}-\d{2}-\d{2}$/.test(deadline)) {
    uni.showToast({ title: '整改期限格式须为 YYYY-MM-DD', icon: 'none' })
    return
  }
  emit('saveRectifyInfo', { submitNote: note, rectifyDeadline: deadline })
}

function handleCloseHazard() {
  if (!props.canWrite || props.submitting)
    return
  if (!readiness.value.allReady) {
    const missingText = readiness.value.missingKeys.map(k => HAZARD_STEP_LABELS[k]).join('、')
    uni.showModal({
      title: '尚有必齐材料未固化',
      content: `缺少：${missingText}。请先完成相应环节随拍并确认固化后再销项。`,
      showCancel: false,
      confirmText: '知道了',
    })
    return
  }
  confirmSeal('完成整改销项', '4 项必齐材料已核验齐备，确认将本节点流转为「已闭环（隐患已销项）」？', () => {
    emit('closeHazard', { rectifyNote: rectifyNote.value.trim() })
  })
}
</script>

<template>
  <view class="hazard-view">
    <view v-if="props.readonlyNotice" class="readonly-banner">
      <wd-icon name="lock-on" size="16px" color="#d97706" />
      <text class="readonly-banner__text">
        {{ props.readonlyNotice }}
      </text>
    </view>

    <HazardReadinessBar :readiness="readiness" />

    <!-- 历史双说明独立只读展示 -->
    <view class="dual-note-card">
      <text class="section-title">
        双说明独立留痕记录
      </text>
      <view class="note-item">
        <text class="note-item__label">
          隐患说明（submit_note）：
        </text>
        <text class="note-item__val">
          {{ props.task.submit_note || '尚未填写隐患说明' }}
        </text>
      </view>
      <view class="note-item">
        <text class="note-item__label">
          整改截止期限（东八区当日 23:59:59）：
        </text>
        <text class="note-item__val">
          {{ props.task.rectify_deadline || '未设置期限' }}
        </text>
      </view>
      <view class="note-item note-item--ok">
        <text class="note-item__label">
          复查销项说明（rectify_note）：
        </text>
        <text class="note-item__val">
          {{ props.task.rectify_note || '待最终销项时独立填写' }}
        </text>
      </view>
    </view>

    <!-- 写操作区：仅在可写态且 pending_rectify 呈现；冻结/停工/竣工/无权彻底隐藏写入口 -->
    <template v-if="props.canWrite && props.task.node_status === 'pending_rectify'">
      <view class="step-card">
        <text class="section-title">
          隐患说明与整改期限受控更新
        </text>
        <text class="step-desc">
          独立调用 PATCH rectify-info 接口（乐观锁版本 v{{ props.task.lock_version }}），不拼接、不覆写销项说明。
        </text>
        <wd-textarea
          v-model="editSubmitNote"
          :maxlength="500"
          show-word-limit
          auto-height
          placeholder="填写隐患问题说明（最多 500 字）"
        />
        <view class="deadline-row">
          <text class="deadline-row__label">
            整改期限（YYYY-MM-DD）
          </text>
          <wd-input v-model="editDeadline" placeholder="例如 2026-12-31" clearable no-border />
        </view>
        <wd-button type="primary" plain size="small" :loading="props.submitting" @click="handleSaveRectifyInfo">
          保存隐患说明/期限
        </wd-button>
      </view>

      <view class="step-card">
        <text class="section-title">
          ① 隐患原貌影像（_QZ，必齐）
        </text>
        <CameraWorkbench v-model:drafts="qzMediaDrafts" :capture-mode="props.task.capture_mode" unlock-video title="拍摄隐患原貌" :disabled="props.submitting" />
        <wd-button type="primary" size="small" :disabled="qzMediaDrafts.length === 0 || props.submitting" @click="submitStep('隐患原貌影像', qzMediaDrafts, '_QZ', () => { qzMediaDrafts = [] })">
          确认固化隐患原貌（_QZ）
        </wd-button>
      </view>

      <view class="step-card">
        <text class="section-title">
          ② 下发通知单/暂停令翻拍（paper+QZ，必齐）
        </text>
        <PaperDocCapture v-model:paper-docs="qzPaperDrafts" title="翻拍监理通知单/暂停令" default-doc-prefix="TZ" :disabled="props.submitting" />
        <wd-button type="primary" size="small" :disabled="qzPaperDrafts.length === 0 || props.submitting" @click="submitStep('下发通知单翻拍', qzPaperDrafts, '_QZ', () => { qzPaperDrafts = [] })">
          确认固化通知单（paper+QZ）
        </wd-button>
      </view>

      <view class="step-card">
        <text class="section-title">
          ③ 整改过程补拍（_GZ，可选）
        </text>
        <CameraWorkbench v-model:drafts="gzMediaDrafts" :capture-mode="props.task.capture_mode" unlock-video title="过程复查补拍" :disabled="props.submitting" />
        <wd-button type="primary" plain size="small" :disabled="gzMediaDrafts.length === 0 || props.submitting" @click="submitStep('整改过程补拍', gzMediaDrafts, '_GZ', () => { gzMediaDrafts = [] })">
          确认固化过程补拍（_GZ）
        </wd-button>
      </view>

      <view class="step-card">
        <text class="section-title">
          ④ 整改完成对照影像（_HW，必齐）
        </text>
        <CameraWorkbench v-model:drafts="hwMediaDrafts" :capture-mode="props.task.capture_mode" unlock-video title="拍摄整改完成对照" :disabled="props.submitting" />
        <wd-button type="primary" size="small" :disabled="hwMediaDrafts.length === 0 || props.submitting" @click="submitStep('整改完成影像', hwMediaDrafts, '_HW', () => { hwMediaDrafts = [] })">
          确认固化整改完成（_HW）
        </wd-button>
      </view>

      <view class="step-card">
        <text class="section-title">
          ⑤ 整改回复单/复工令翻拍（paper+HW，必齐）
        </text>
        <PaperDocCapture v-model:paper-docs="hwPaperDrafts" title="翻拍整改回复单/复工令" default-doc-prefix="HF" :disabled="props.submitting" />
        <wd-button type="primary" size="small" :disabled="hwPaperDrafts.length === 0 || props.submitting" @click="submitStep('整改回复单翻拍', hwPaperDrafts, '_HW', () => { hwPaperDrafts = [] })">
          确认固化回复单（paper+HW）
        </wd-button>
      </view>

      <view class="step-card step-card--close">
        <text class="section-title">
          完成整改复查销项
        </text>
        <wd-textarea
          v-model="rectifyNote"
          :maxlength="500"
          show-word-limit
          auto-height
          placeholder="填写独立复查销项说明（提交至 rectify_note，不覆写隐患说明）"
        />
        <wd-button type="success" block :loading="props.submitting" @click="handleCloseHazard">
          {{ readiness.allReady ? '核验 4 项齐备并完成销项' : `还差 ${4 - readiness.readyCount} 项必齐材料（点击查看明细）` }}
        </wd-button>
      </view>
    </template>

    <!-- 已固化证据只读对照区（任何状态均可查阅） -->
    <view class="history-card">
      <text class="section-title">
        节点已关联证据记录（{{ props.mediaItems.length }}）
      </text>
      <view v-if="props.mediaItems.length === 0" class="empty-tip">
        暂无证据记录
      </view>
      <view v-for="m in props.mediaItems" :key="m.id" class="media-row">
        <view class="media-row__top">
          <wd-tag :type="m.status === 'sealed' ? 'success' : 'warning'" size="small">
            {{ m.status === 'sealed' ? '已固化' : '草稿' }}
          </wd-tag>
          <wd-tag v-if="m.attach_tag" :type="ATTACH_TAG[m.attach_tag].tagType" size="small">
            {{ ATTACH_TAG[m.attach_tag].label }}
          </wd-tag>
          <wd-tag v-if="m.sha256_tampered" type="danger" size="small">
            哈希异常
          </wd-tag>
        </view>
        <text class="media-row__name">
          {{ m.filename || MEDIA_TYPE[m.media_type].label }}
        </text>
        <text class="media-row__meta">
          {{ m.shot_at_display }} · {{ m.sha256_hash.slice(0, 14) }}…
        </text>
        <view class="media-row__actions">
          <wd-button size="small" plain :disabled="m.sha256_tampered" @click="emit('previewMedia', m)">
            {{ m.sha256_tampered ? '篡改已阻断' : '受控预览' }}
          </wd-button>
          <wd-button size="small" plain type="info" @click="emit('verifyHash', m.id)">
            即时哈希核验
          </wd-button>
        </view>
      </view>
    </view>

    <!-- 总监审阅批注只读区 -->
    <view class="history-card">
      <text class="section-title">
        总监审阅批注（{{ props.reviews.length }}）
      </text>
      <view v-if="props.reviews.length === 0" class="empty-tip">
        暂无总监审阅批注
      </view>
      <view v-for="rev in props.reviews" :key="rev.id" class="review-row">
        <text class="review-row__meta">
          {{ rev.reviewer_role }} · {{ formatDateTime(rev.created_time) }}
        </text>
        <text class="review-row__text">
          {{ rev.content }}
        </text>
      </view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.hazard-view {
  display: flex;
  flex-direction: column;
  gap: 16rpx;
}

.readonly-banner {
  background-color: $status-warning-bg;
  border: 1rpx solid #f6d5a8;
  border-radius: 12rpx;
  padding: 14rpx 18rpx;
  display: flex;
  flex-direction: row;
  align-items: flex-start;
  gap: 10rpx;

  &__text {
    font-size: 23rpx;
    line-height: 1.5;
    color: #9a5700;
    flex: 1;
  }
}

.dual-note-card,
.step-card,
.history-card {
  @include card-surface;
  display: flex;
  flex-direction: column;
  gap: 12rpx;
}

.step-card--close {
  border-color: #bce5d7;
}

.section-title {
  font-size: 27rpx;
  font-weight: 700;
  color: $text-primary;
}

.step-desc {
  font-size: 21rpx;
  color: $text-tertiary;
  line-height: 1.45;
}

.note-item {
  background-color: $bg-subcard;
  border-radius: 10rpx;
  padding: 12rpx 14rpx;
  display: flex;
  flex-direction: column;
  gap: 4rpx;

  &--ok {
    background-color: $status-success-bg;
  }

  &__label {
    font-size: 21rpx;
    color: $text-secondary;
    font-weight: 600;
  }

  &__val {
    font-size: 24rpx;
    color: $text-primary;
    line-height: 1.5;
  }
}

.deadline-row {
  background-color: $bg-subcard;
  border: 1rpx solid $border-card;
  border-radius: 10rpx;
  padding: 10rpx 14rpx;
  display: flex;
  flex-direction: column;
  gap: 4rpx;

  &__label {
    font-size: 21rpx;
    color: $text-tertiary;
  }
}

.empty-tip {
  font-size: 23rpx;
  color: $text-tertiary;
}

.media-row {
  border: 1rpx solid $border-divider;
  border-radius: 10rpx;
  padding: 12rpx 14rpx;
  display: flex;
  flex-direction: column;
  gap: 8rpx;

  &__top {
    display: flex;
    flex-direction: row;
    gap: 8rpx;
  }

  &__name {
    font-size: 23rpx;
    font-weight: 600;
    color: $text-primary;
    word-break: break-all;
  }

  &__meta {
    font-family: monospace;
    font-size: 20rpx;
    color: $text-tertiary;
  }

  &__actions {
    display: flex;
    flex-direction: row;
    gap: 12rpx;
  }
}

.review-row {
  background-color: $bg-subcard;
  border-radius: 10rpx;
  padding: 12rpx 14rpx;
  display: flex;
  flex-direction: column;
  gap: 4rpx;

  &__meta {
    font-size: 20rpx;
    color: $text-tertiary;
  }

  &__text {
    font-size: 24rpx;
    color: $text-primary;
  }
}
</style>
