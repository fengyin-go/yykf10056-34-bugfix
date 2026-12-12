<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <template v-for="link in crossLinks" :key="link.endpoint">
              <button
                v-if="link.endpoint === 'field-water'"
                class="link cross-link"
                type="button"
                :data-testid="`row-water-match-${row.id}`"
                @click="openWaterMatch(row)"
              >
                水源匹配
              </button>
              <button
                v-else
                class="link cross-link"
                type="button"
                :data-testid="`cross-row-${link.endpoint}-${row.id}`"
                @click="fetchCrossData(link, row)"
              >
                {{ link.label }}
              </button>
            </template>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>

    <div v-if="crossLinks.length" class="cross-module">
      <h3>跨模块联动</h3>
      <p class="cross-target-hint" data-testid="cross-target-hint">
        当前查询行：{{ crossTargetLabel }}（每行的联动按钮按该行田块编号传 id，不再固定取首行）
      </p>
      <div class="cross-grid">
        <article v-for="link in crossLinks" :key="link.label" class="cross-card">
          <h4>{{ link.label }}</h4>
          <button class="btn small" data-testid="cross-fetch" type="button" @click="fetchCrossData(link)">
            加载数据
          </button>
        </article>
      </div>
      <pre v-if="crossResult" class="cross-result" data-testid="cross-result">{{ formattedResult }}</pre>
    </div>

    <WaterMatchModal
      v-if="waterMatchField"
      :field-id="waterMatchField.id"
      :field-code="waterMatchField.code"
      @close="waterMatchField = null"
      @changed="reload"
    />
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  moduleMeta,
  runAction as applyAction,
  CROSS_MODULE_MAP,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'
import WaterMatchModal from '@/components/WaterMatchModal.vue'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)

// ---- 跨模块联动 ----
import { request } from '@/api/client'

interface CrossLink {
  label: string
  endpoint: string
}

const crossLinks: CrossLink[] = CROSS_MODULE_MAP[props.moduleKey] || []
const crossResult = ref<Record<string, unknown> | null>(null)
// 最近一次从具体行触发的联动目标；底部卡片的「加载数据」也按它传行号。
const activeCrossRow = ref<EntryRow | null>(null)
// 田块行内「水源匹配」弹窗的当前选中行。
const waterMatchField = ref<{ id: number; code: string } | null>(null)

const formattedResult = computed(() => {
  if (!crossResult.value) return ''
  return JSON.stringify(crossResult.value, null, 2)
})

const crossTargetLabel = computed(() => {
  const target = activeCrossRow.value ?? rows.value[0] ?? null
  if (!target) return '无可用行（默认 id=1）'
  const code = String(target['田块编号'] ?? '')
  return `id=${target.id}${code ? ` / ${code}` : ''}`
})

function openWaterMatch(row: EntryRow) {
  activeCrossRow.value = row
  const code = String(row['田块编号'] ?? '')
  waterMatchField.value = { id: Number(row.id), code }
}

async function fetchCrossData(link: CrossLink, row?: EntryRow) {
  errorMessage.value = ''
  // 关键修复：行内按钮把被点击的那一行原样传入；不再固定取 rows[0]。
  const target = row ?? activeCrossRow.value ?? rows.value[0] ?? null
  if (target) activeCrossRow.value = target
  const id = target ? Number(target.id) : 1
  try {
    let url = `/api/business/${link.endpoint}`
    if (!link.endpoint.includes('dashboard') && !link.endpoint.includes('freeze') && !link.endpoint.includes('hold-plan')) {
      url = `${url}/${id}`
    }
    const response = await request(url)
    if (!response.ok) throw new Error('跨模块数据加载失败')
    crossResult.value = (await response.json()) as Record<string, unknown>
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '跨模块查询失败'
  }
}
</script>
