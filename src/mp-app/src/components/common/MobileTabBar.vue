<script setup lang="ts">
import type { MobileTabKey } from '@/constants/enums'
import { computed } from 'vue'
import { MOBILE_TAB_META } from '@/constants/enums'
import { useMpSessionStore } from '@/store/mpSessionStore'
import { useUploadQueueStore } from '@/store/uploadQueueStore'
import { useUserStore } from '@/store/userStore'
import { switchToTab } from '@/utils/mpNav'

const props = defineProps<{
  active: MobileTabKey
}>()

const sessionStore = useMpSessionStore()
const queueStore = useUploadQueueStore()
const userStore = useUserStore()

const tabs = computed(() => sessionStore.effectiveTabs)
const pendingQueueCount = computed(() =>
  queueStore.countPending(sessionStore.selectedProjectId, userStore.userInfo?.id ?? null),
)

function handleChange({ value }: { value: string }) {
  const key = value as MobileTabKey
  if (key === props.active)
    return
  const meta = MOBILE_TAB_META[key]
  if (meta)
    switchToTab(meta.url)
}
</script>

<template>
  <wd-tabbar
    v-if="tabs.length > 0"
    :model-value="props.active"
    fixed
    bordered
    safe-area-inset-bottom
    placeholder
    active-color="#2d69c1"
    inactive-color="#8c98a8"
    @change="handleChange"
  >
    <wd-tabbar-item
      v-for="tab in tabs"
      :key="tab"
      :name="tab"
      :title="MOBILE_TAB_META[tab].label"
      :icon="MOBILE_TAB_META[tab].icon"
      :value="tab === 'queue' && pendingQueueCount > 0 ? pendingQueueCount : undefined"
    />
  </wd-tabbar>
</template>
