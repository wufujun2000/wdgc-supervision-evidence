<!-- 平台域「标准节点库」：基线版本列表 + 复制已发布版本为草稿 + 批量标注 min_duty_role（DEC-005 §五） -->
<template>
  <div class="fa-full-height flex flex-col gap-3">
    <ElAlert
      type="warning"
      :closable="false"
      show-icon
      title="DEC-005 §五 / 上线门禁 G-01：后端严禁隐式兜底 SA（未标 min_duty_role 实例化返回 409）。请先复制已发布版本生成草稿，再批量定标 SA / SP / SZ 并发布。"
    />

    <!-- 基线版本列表 -->
    <ElCard shadow="never">
      <template #header>
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-2">
            <span class="font-medium">标准节点基线版本</span>
            <ElTag size="small" type="info">共 {{ versions.length }} 个版本</ElTag>
          </div>
          <div class="flex items-center gap-2">
            <ElButton
              v-if="checkPerm('module_platform:node_library:create')"
              type="primary"
              @click="openCreateDraft"
            >
              新建空草稿
            </ElButton>
            <ElButton :loading="versionsLoading" @click="loadVersions">刷新</ElButton>
          </div>
        </div>
      </template>

      <ElTable
        v-loading="versionsLoading"
        :data="versions"
        border
        highlight-current-row
        :row-class-name="versionRowClassName"
        @row-click="handleVersionRowClick"
      >
        <ElTableColumn prop="version_code" label="版本编码" min-width="150" show-overflow-tooltip />
        <ElTableColumn prop="name" label="版本名称" min-width="200" show-overflow-tooltip />
        <ElTableColumn label="状态" width="96" align="center">
          <template #default="{ row }">
            <FaStatusTag
              :type="row.status === 1 ? 'success' : row.status === 0 ? 'warning' : 'info'"
              :label="row.status === 1 ? '已发布' : row.status === 0 ? '草稿' : '已归档'"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn label="启用节点" width="96" align="center">
          <template #default="{ row }">{{ row.current_node_count }}</template>
        </ElTableColumn>
        <ElTableColumn label="已标 / 未标 min_duty_role" min-width="170" align="center">
          <template #default="{ row }">
            <span>{{ row.labeled_count }}</span>
            <span class="mx-1 text-g-400">/</span>
            <ElTag v-if="row.unlabeled_count > 0" type="danger" size="small">
              未标 {{ row.unlabeled_count }}
            </ElTag>
            <ElTag v-else type="success" size="small">全标齐</ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="source_basis" label="来源依据" min-width="180" show-overflow-tooltip />
        <ElTableColumn label="发布时间" width="170" align="center">
          <template #default="{ row }">
            {{ row.published_time ? formatDateTime(row.published_time) : "—" }}
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="220" align="center" fixed="right">
          <template #default="{ row }">
            <ElButton
              v-if="row.status === 1 && checkPerm('module_platform:node_library:create')"
              link
              type="primary"
              size="small"
              @click.stop="openClone(row as BaselineVersionItem)"
            >
              复制为新草稿
            </ElButton>
            <ElButton
              v-if="row.status === 0 && checkPerm('module_platform:node_library:publish')"
              link
              type="success"
              size="small"
              @click.stop="handlePublish(row as BaselineVersionItem)"
            >
              发布版本
            </ElButton>
            <ElButton link type="info" size="small" @click.stop="selectVersion(row as BaselineVersionItem)">
              查看节点
            </ElButton>
          </template>
        </ElTableColumn>
        <template #empty>
          <div class="py-6 text-center text-xs text-g-500">
            <p class="mb-1 text-sm font-medium text-g-700">暂无标准节点基线版本</p>
            <p>
              开发测试环境可执行
              <code>scripts/seed_test_baseline_v09.py --env dev --execute --confirm wdgc_supervision_test</code>
              初始化 <code>v0.9-test-sa</code>（215 条全标 SA）；正式生产上线须按门禁 G-01 录入经负责人签认的正式基线。
            </p>
          </div>
        </template>
      </ElTable>
    </ElCard>

    <!-- 当前版本节点列表与批量定标 -->
    <ElCard v-if="currentVersion" shadow="never" class="flex-1">
      <template #header>
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-2">
            <span class="font-medium">
              节点清单 · {{ currentVersion.version_code }}（{{ currentVersion.name }}）
            </span>
            <FaStatusTag
              :type="isDraft ? 'warning' : currentVersion.status === 1 ? 'success' : 'info'"
              :label="isDraft ? '草稿可编辑' : '已发布只读'"
            />
          </div>
          <span class="text-xs text-g-500">当前筛选结果：{{ nodes.length }} 条</span>
        </div>
      </template>

      <!-- 筛选栏 -->
      <div class="mb-3 flex flex-wrap items-center gap-2">
        <ElSelect v-model="filters.category_code" placeholder="危大类(01~11)" clearable class="w-40">
          <ElOption v-for="c in CATEGORY_OPTIONS" :key="c.value" :label="c.label" :value="c.value" />
        </ElSelect>
        <ElSelect v-model="filters.stage_code" placeholder="阶段" clearable class="w-32">
          <ElOption label="01 施工准备" value="01" />
          <ElOption label="02 施工过程" value="02" />
          <ElOption label="03 验收阶段" value="03" />
        </ElSelect>
        <ElSelect v-model="filters.capture_mode" placeholder="形态" clearable class="w-28">
          <ElOption label="V 音视频+照" value="V" />
          <ElOption label="P 仅照片" value="P" />
        </ElSelect>
        <ElSelect v-model="filters.min_duty_role" placeholder="最低履职角色" clearable class="w-40">
          <ElOption label="未标注 (NULL)" value="UNLABELED" />
          <ElOption label="SA 监理员" value="SA" />
          <ElOption label="SP 专监" value="SP" />
          <ElOption label="SZ 总监" value="SZ" />
        </ElSelect>
        <ElInput
          v-model="filters.keyword"
          placeholder="搜索编号(A-1-1)或工序名"
          clearable
          class="w-52"
          @keyup.enter="handleSearchNodes"
        />
        <ElButton type="primary" :loading="nodesLoading" @click="handleSearchNodes">查询</ElButton>
        <ElButton @click="resetNodeFilters">重置</ElButton>
      </div>

      <!-- 草稿批量标注工具栏 / 只读提醒 -->
      <div
        v-if="isDraft && checkPerm('module_platform:node_library:update')"
        class="mb-3 flex flex-wrap items-center gap-3 rounded bg-amber-50/70 px-3 py-2"
      >
        <span class="text-sm">已勾选 {{ selectedNodeCodes.length }} 项</span>
        <ElSelect v-model="batchRole" placeholder="选择目标 min_duty_role" class="w-44">
          <ElOption label="SA（监理员起）" value="SA" />
          <ElOption label="SP（专监起）" value="SP" />
          <ElOption label="SZ（仅总监）" value="SZ" />
          <ElOption label="清空为未标注 (NULL)" value="__CLEAR__" />
        </ElSelect>
        <ElButton
          type="primary"
          :disabled="selectedNodeCodes.length === 0 || !batchRole"
          :loading="batchSubmitting"
          @click="submitBatchDutyRole"
        >
          批量设置角色
        </ElButton>
      </div>
      <div v-else class="mb-3 rounded bg-slate-50 px-3 py-2 text-xs text-g-500">
        当前版本已发布/归档，节点行只读不可修改；如需调整 min_duty_role，请点击上方「复制为新草稿」。
      </div>

      <ElTable
        v-loading="nodesLoading"
        :data="nodes"
        border
        max-height="520"
        row-key="node_code"
        @selection-change="handleSelectionChange"
      >
        <ElTableColumn type="selection" width="48" :selectable="() => isDraft" />
        <ElTableColumn prop="node_code" label="节点编号" width="110" />
        <ElTableColumn prop="category_code" label="危大类" width="84" align="center" />
        <ElTableColumn prop="stage_code" label="阶段" width="80" align="center" />
        <ElTableColumn prop="capture_mode" label="形态" width="76" align="center">
          <template #default="{ row }">
            <ElTag size="small" :type="row.capture_mode === 'V' ? 'warning' : 'info'">
              {{ row.capture_mode }}
            </ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="process_name" label="工序 / 节点名称" min-width="240" show-overflow-tooltip />
        <ElTableColumn label="最低履职角色 (min_duty_role)" width="190" align="center">
          <template #default="{ row }">
            <ElSelect
              v-if="isDraft && checkPerm('module_platform:node_library:update')"
              :model-value="row.min_duty_role ?? undefined"
              placeholder="未标注"
              clearable
              size="small"
              class="w-36"
              @change="(val: unknown) => handleSingleDutyRoleChange(row as StandardNodeItem, val)"
            >
              <ElOption label="SA 监理员" value="SA" />
              <ElOption label="SP 专监" value="SP" />
              <ElOption label="SZ 总监" value="SZ" />
            </ElSelect>
            <template v-else>
              <ElTag v-if="row.min_duty_role" size="small" type="primary">
                {{ row.min_duty_role }}
              </ElTag>
              <ElTag v-else size="small" type="danger">未标注</ElTag>
            </template>
          </template>
        </ElTableColumn>
      </ElTable>
    </ElCard>

    <!-- 新建空草稿弹窗 -->
    <FaDialog
      v-model="createVisible"
      title="新建基线草稿版本"
      form-mode="create"
      confirm-text="创建草稿"
      :confirm-loading="createSubmitting"
      size="md"
      @cancel="createVisible = false"
      @confirm="submitCreateDraft"
    >
      <ElForm label-width="100px">
        <ElFormItem label="版本编码" required>
          <ElInput v-model="createForm.version_code" placeholder="如 2026-12-05-v1-draft" maxlength="32" />
        </ElFormItem>
        <ElFormItem label="版本名称" required>
          <ElInput v-model="createForm.name" placeholder="请输入版本名称" maxlength="128" />
        </ElFormItem>
        <ElFormItem label="来源依据">
          <ElInput v-model="createForm.source_basis" placeholder="如 DEC-005" maxlength="255" />
        </ElFormItem>
        <ElFormItem label="备注">
          <ElInput v-model="createForm.remark" type="textarea" :rows="2" placeholder="可空" />
        </ElFormItem>
      </ElForm>
    </FaDialog>

    <!-- 复制已发布版本为新草稿弹窗 -->
    <FaDialog
      v-model="cloneVisible"
      :title="`复制基线为新草稿 · 源版本 ${cloneSource?.version_code ?? ''}`"
      form-mode="create"
      confirm-text="复制为草稿"
      :confirm-loading="cloneSubmitting"
      size="md"
      @cancel="cloneVisible = false"
      @confirm="submitClone"
    >
      <ElForm label-width="100px">
        <ElFormItem label="新版本编码" required>
          <ElInput v-model="cloneForm.version_code" placeholder="如 v1.0-prod-draft" maxlength="32" />
        </ElFormItem>
        <ElFormItem label="新版本名称" required>
          <ElInput v-model="cloneForm.name" placeholder="请输入新草稿名称" maxlength="128" />
        </ElFormItem>
        <ElFormItem label="来源依据">
          <ElInput v-model="cloneForm.source_basis" placeholder="留空沿用源版本" maxlength="255" />
        </ElFormItem>
        <ElFormItem label="备注">
          <ElInput v-model="cloneForm.remark" type="textarea" :rows="2" placeholder="可空" />
        </ElFormItem>
      </ElForm>
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
import NodeLibraryAPI, {
  type BaselineVersionItem,
  type DutyRoleFilter,
  type DutyRoleValue,
  type StandardNodeItem,
} from "@/api/module_platform/nodeLibrary";
import { confirmAction } from "@/hooks/core/useConfirm";
import { checkPerm } from "@/utils/checkPerm";
import { formatDateTime } from "@utils";
import { ElMessage } from "element-plus";

defineOptions({
  name: "PlatformNodeLibrary",
  inheritAttrs: false,
});

const CATEGORY_OPTIONS = [
  { value: "01", label: "01 基坑工程" },
  { value: "02", label: "02 模板支撑" },
  { value: "03", label: "03 起重吊装" },
  { value: "04", label: "04 脚手架" },
  { value: "05", label: "05 拆除工程" },
  { value: "06", label: "06 暗挖工程" },
  { value: "07", label: "07 幕墙工程" },
  { value: "08", label: "08 钢结构" },
  { value: "09", label: "09 人工挖孔桩" },
  { value: "10", label: "10 水下作业" },
  { value: "11", label: "11 装配式安装" },
] as const;

const versions = ref<BaselineVersionItem[]>([]);
const versionsLoading = ref(false);
const currentVersion = ref<BaselineVersionItem | null>(null);
const isDraft = computed(() => currentVersion.value?.status === 0);

const nodes = ref<StandardNodeItem[]>([]);
const nodesLoading = ref(false);
const nodesRequestSeq = ref(0);
const selectedNodeCodes = ref<string[]>([]);
const batchRole = ref<DutyRoleValue | "__CLEAR__" | "">("SA");
const batchSubmitting = ref(false);

const filters = ref<{
  category_code?: string;
  stage_code?: string;
  capture_mode?: "V" | "P";
  min_duty_role?: DutyRoleFilter;
  keyword?: string;
}>({});

function versionRowClassName({ row }: { row: Record<string, unknown> }) {
  return currentVersion.value?.id === row.id ? "cursor-pointer bg-blue-50/60" : "cursor-pointer";
}

async function loadVersions() {
  versionsLoading.value = true;
  try {
    const res = await NodeLibraryAPI.listVersions();
    const list = res.data?.data ?? [];
    versions.value = list;
    if (currentVersion.value) {
      const updated = list.find((item) => item.id === currentVersion.value?.id) ?? null;
      currentVersion.value = updated;
    } else {
      const first = list[0];
      if (first) {
        await selectVersion(first);
      }
    }
  } finally {
    versionsLoading.value = false;
  }
}

async function selectVersion(version: BaselineVersionItem) {
  currentVersion.value = version;
  selectedNodeCodes.value = [];
  await loadNodes(version.id);
}

function handleVersionRowClick(row: Record<string, unknown>) {
  void selectVersion(row as unknown as BaselineVersionItem);
}

async function loadNodes(versionId: number) {
  const reqSeq = ++nodesRequestSeq.value;
  nodesLoading.value = true;
  try {
    const res = await NodeLibraryAPI.listNodes(versionId, {
      category_code: filters.value.category_code || undefined,
      stage_code: filters.value.stage_code || undefined,
      capture_mode: filters.value.capture_mode || undefined,
      min_duty_role: filters.value.min_duty_role || undefined,
      keyword: filters.value.keyword?.trim() || undefined,
    });
    if (reqSeq !== nodesRequestSeq.value || currentVersion.value?.id !== versionId) {
      return;
    }
    nodes.value = res.data?.data ?? [];
    selectedNodeCodes.value = [];
  } finally {
    if (reqSeq === nodesRequestSeq.value) {
      nodesLoading.value = false;
    }
  }
}

function handleSearchNodes() {
  if (!currentVersion.value) return;
  void loadNodes(currentVersion.value.id);
}

function resetNodeFilters() {
  filters.value = {};
  if (currentVersion.value) {
    void loadNodes(currentVersion.value.id);
  }
}

function handleSelectionChange(rows: StandardNodeItem[]) {
  selectedNodeCodes.value = rows.map((r) => r.node_code);
}

async function handleSingleDutyRoleChange(row: StandardNodeItem, val: unknown) {
  if (!currentVersion.value || !isDraft.value) return;
  const nextRole = (val === "SA" || val === "SP" || val === "SZ" ? val : null) as DutyRoleValue | null;
  await NodeLibraryAPI.updateNodeDutyRole(currentVersion.value.id, row.node_code, nextRole);
  row.min_duty_role = nextRole;
  ElMessage.success(`节点 ${row.node_code} 已更新`);
  await loadVersions();
}

async function submitBatchDutyRole() {
  if (!currentVersion.value || !isDraft.value) return;
  if (selectedNodeCodes.value.length === 0 || !batchRole.value) {
    ElMessage.warning("请先勾选节点并选择目标角色");
    return;
  }
  const targetRole: DutyRoleValue | null = batchRole.value === "__CLEAR__" ? null : batchRole.value;
  batchSubmitting.value = true;
  try {
    const versionId = currentVersion.value.id;
    const res = await NodeLibraryAPI.batchUpdateDutyRole(versionId, {
      node_codes: selectedNodeCodes.value,
      min_duty_role: targetRole,
    });
    const updatedCount = res.data?.data?.updated_count ?? selectedNodeCodes.value.length;
    ElMessage.success(`已批量更新 ${updatedCount} 条节点 min_duty_role`);
    await Promise.all([loadVersions(), loadNodes(versionId)]);
  } finally {
    batchSubmitting.value = false;
  }
}

// ─── 新建空草稿 ───
const createVisible = ref(false);
const createSubmitting = ref(false);
const createForm = ref({
  version_code: "",
  name: "",
  source_basis: "",
  remark: "",
});

function openCreateDraft() {
  createForm.value = { version_code: "", name: "", source_basis: "", remark: "" };
  createVisible.value = true;
}

async function submitCreateDraft() {
  const code = createForm.value.version_code.trim();
  const name = createForm.value.name.trim();
  if (!code || !name) {
    ElMessage.warning("请填写版本编码与版本名称");
    return;
  }
  createSubmitting.value = true;
  try {
    const res = await NodeLibraryAPI.createDraftVersion({
      version_code: code,
      name,
      source_basis: createForm.value.source_basis.trim() || undefined,
      remark: createForm.value.remark.trim() || undefined,
    });
    createVisible.value = false;
    ElMessage.success("创建基线草稿成功");
    await loadVersions();
    const created = res.data?.data;
    if (created) {
      await selectVersion(created);
    }
  } finally {
    createSubmitting.value = false;
  }
}

// ─── 复制已发布版本为新草稿 ───
const cloneVisible = ref(false);
const cloneSubmitting = ref(false);
const cloneSource = ref<BaselineVersionItem | null>(null);
const cloneForm = ref({
  version_code: "",
  name: "",
  source_basis: "",
  remark: "",
});

function openClone(source: BaselineVersionItem) {
  cloneSource.value = source;
  cloneForm.value = {
    version_code: `${source.version_code}-draft`.slice(0, 32),
    name: `${source.name}（修订草稿）`.slice(0, 128),
    source_basis: source.source_basis ?? "",
    remark: "",
  };
  cloneVisible.value = true;
}

async function submitClone() {
  if (!cloneSource.value) return;
  const code = cloneForm.value.version_code.trim();
  const name = cloneForm.value.name.trim();
  if (!code || !name) {
    ElMessage.warning("请填写新版本编码与名称");
    return;
  }
  cloneSubmitting.value = true;
  try {
    const res = await NodeLibraryAPI.cloneVersion(cloneSource.value.id, {
      version_code: code,
      name,
      source_basis: cloneForm.value.source_basis.trim() || undefined,
      remark: cloneForm.value.remark.trim() || undefined,
    });
    cloneVisible.value = false;
    ElMessage.success("复制新草稿成功");
    await loadVersions();
    const cloned = res.data?.data;
    if (cloned) {
      await selectVersion(cloned);
    }
  } finally {
    cloneSubmitting.value = false;
  }
}

// ─── 发布版本 ───
async function handlePublish(row: BaselineVersionItem) {
  const hint =
    row.unlabeled_count > 0
      ? `注意：当前仍有 ${row.unlabeled_count} 条节点未标 min_duty_role（未标注节点项目现场将拒收）。确认立即发布 ${row.version_code}？发布后只读冻结。`
      : `确认发布基线版本 ${row.version_code}？发布后节点行只读冻结，后续调整须复制为新草稿。`;
  await confirmAction(hint, "发布标准节点基线");
  const res = await NodeLibraryAPI.publishVersion(row.id);
  ElMessage.success(`基线 ${row.version_code} 已发布`);
  await loadVersions();
  const published = res.data?.data;
  if (published && currentVersion.value?.id === published.id) {
    currentVersion.value = published;
  }
}

onMounted(() => {
  void loadVersions();
});
</script>
