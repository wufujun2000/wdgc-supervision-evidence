<script setup lang="ts">
import type { ConstructionStageCode, NonCatalogSubdirKey } from '@/constants/enums'
import type { LocalDraftMedia } from '@/store/mpSessionStore'
import { computed, ref } from 'vue'
import EmptyStateCard from '@/components/common/EmptyStateCard.vue'
import SpecialCapturePopup from '@/components/special/SpecialCapturePopup.vue'
import SpecialRecordCard from '@/components/special/SpecialRecordCard.vue'
import { PROJECT_STATUS_META } from '@/constants/enums'
import { useMpSessionStore } from '@/store/mpSessionStore'

definePage({
  name: 'special-evidence',
  style: {
    navigationBarTitleText: '专项取证',
  },
})

const sessionStore = useMpSessionStore()
const showPopup = ref(false)
const submitting = ref(false)

const project = computed(() => sessionStore.currentProject)
const canCreate = computed(() =>
  Boolean(
    project.value
    && !sessionStore.enterpriseFrozen
    && sessionStore.myProjectRole
    && PROJECT_STATUS_META[project.value.status].canCapture,
  ),
)

const records = computed(() => sessionStore.nonCatalogMedia)

onShow(async () => {
  if (sessionStore.selectedProjectId) {
    try {
      await sessionStore.refreshCurrentProject()
    }
    catch {
      // 保留已有列表
    }
  }
})

async function handleSubmit(payload: {
  subdirKey: NonCatalogSubdirKey
  stageCode: ConstructionStageCode
  drafts: LocalDraftMedia[]
  coreRiskBrief: string
  siteLocationDesc: string
  relatedDocNos: string
  supervisionInspectNo: string
  supplementNote: string
}) {
  submitting.value = true
  try {
    await sessionStore.submitNonListEvidence(payload)
    showPopup.value = false
    uni.showToast({ title: '00非清单证据已固化', icon: 'success' })
  }
  catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '提交失败', icon: 'none' })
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
</script>

<template>
  <view class="sp-page">
    <view class="sp-body">
      <view class="intro-banner">
        <text class="intro-banner__title">
          00_非清单影像专项取证
        </text>
        <text class="intro-banner__desc">
          覆盖「跨类别应急演练」「综合督查」「事故调查取证」三类固定目录（不计入清单完整度分母）；总监看全项目，专监/监理员仅查阅本人提交记录。
        </text>
      </view>

      <wd-button v-if="canCreate" type="primary" block @click="showPopup = true">
        + 新增专项取证（强制相机）
      </wd-button>

      <view v-if="records.length > 0" class="sp-list">
        <SpecialRecordCard
          v-for="item in records"
          :key="item.id"
          :item="item"
          @preview="sessionStore.previewControlledMedia"
          @verify-hash="handleVerifyHash"
        />
      </view>
      <EmptyStateCard v-else title="暂无可见专项取证记录" desc="当前权限范围内尚无 00 非清单影像。" />
    </view>

    <SpecialCapturePopup
      v-model:show="showPopup"
      :project-role="sessionStore.myProjectRole"
      :submitting="submitting"
      @submit="handleSubmit"
    />
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.sp-page {
  min-height: 100vh;
  background-color: $bg-page;
}

.sp-body {
  padding: $space-page $space-page calc(48rpx + env(safe-area-inset-bottom));
  display: flex;
  flex-direction: column;
  gap: 16rpx;
}

.intro-banner {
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

.sp-list {
  display: flex;
  flex-direction: column;
  gap: 14rpx;
}
</style>
