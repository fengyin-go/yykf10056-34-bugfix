<template>
  <section class="page water-workbench" data-testid="water-workbench-page">
    <header class="page-head">
      <div>
        <h2>灌溉工作台 · 东渠放水冲突</h2>
        <p class="page-desc">
          两位管水员从各自选中的田块打开水源匹配，再持实际有效的本田灌溉核验单提交开闸；
          同一放水时段只允许一次实际用水授权生效。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" data-testid="water-refresh" @click="loadAll">刷新局面</button>
        <button class="btn ghost" type="button" data-testid="reset-scenario" @click="resetScenario">重置演练场景</button>
      </div>
    </header>

    <p v-if="loading" class="gate-blocked" role="status">正在读取灌溉工作台局面…</p>
    <p v-else-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>

    <template v-else-if="state && slot">
      <div class="slot-banner" data-testid="slot-banner" :data-slot="slot.code">
        <div class="slot-title">
          <span class="slot-canal">{{ slot.canal }}</span>
          <strong>{{ slot.label }}</strong>
          <span class="status-badge" :class="slot.status === '已开闸' ? 'badge-ok' : 'badge-wait'">{{ slot.status }}</span>
        </div>
        <div class="slot-meta">
          <span>放水时段：{{ slot.date }} {{ slot.start }}–{{ slot.end }}</span>
          <span>当前优先级田块：<strong data-testid="slot-priority">{{ slot.priority_field_code }}</strong></span>
          <span>冲突状态：{{ slot.conflict_status }}</span>
          <span v-if="slot.effective_confirmation_no">生效授权：<code data-testid="slot-effective-conf">{{ slot.effective_confirmation_no }}</code></span>
        </div>
      </div>

      <div class="conflict-bar" data-testid="conflict-bar">
        <template v-if="slot.effective_confirmation_no">
          <p class="conflict-opened" data-testid="conflict-opened">
            本时段已由 <strong>{{ slot.priority_field_code }}</strong> 实际开闸
            （确认单 <code>{{ slot.effective_confirmation_no }}</code>）。
            原田、开闸时刻与实放水量已冻结，此后的交回或改派只影响未开闸的用水，不能改变本次真实确认。
          </p>
        </template>
        <template v-else-if="pendingApplication">
          <p class="conflict-desc" data-testid="conflict-pending">
            原排班已给 <strong>{{ pendingApplication.from_field_code }}</strong> 签订东渠放水联
            <code>{{ originalCoupon?.code }}</code>（现场已领、尚未开闸）；
            最新改派申请 <code>{{ pendingApplication.code }}</code> 更正为
            <strong>{{ pendingApplication.to_field_code }}</strong>。两田均可使用东渠，却只共用这一个放水时段。
          </p>
          <div class="conflict-actions">
            <label class="attest">
              <input v-model="returnAttested" type="checkbox" data-testid="return-attest" />
              现场核实尚未开闸、原联未放水
            </label>
            <button
              class="btn primary"
              type="button"
              data-testid="return-q7-coupon"
              :disabled="acting || !returnAttested"
              @click="doReturnCoupon"
            >
              {{ acting ? '处理中…' : '交回 QT-7 原联，本时段改派 QT-70' }}
            </button>
            <button class="btn" type="button" data-testid="retain-q70" :disabled="acting" @click="doRetain">
              原联继续给 QT-7 放水，保留 QT-70 改派申请
            </button>
          </div>
        </template>
        <template v-else>
          <p class="conflict-decided" data-testid="conflict-decided">
            冲突已处理：{{ slot.conflict_status }}。本时段由
            <strong>{{ slot.priority_field_code }}</strong>
            {{ slot.status === '已开闸' ? '实际开闸' : '持有有效凭据，可提交开闸' }}。
          </p>
        </template>
        <p v-if="actionMessage" class="action-message" :class="actionOk ? 'ok-text' : 'error-text'" role="status" data-testid="conflict-action-message">
          {{ actionMessage }}
        </p>
      </div>

      <div class="water-field-grid">
        <article
          v-for="code in fieldCodes"
          :key="code"
          class="water-panel"
          :data-testid="`field-panel-${code}`"
          :data-field="code"
        >
          <header class="water-panel-head">
            <h3>
              {{ code }}
              <span class="panel-role">{{ roleLabel(code) }}</span>
            </h3>
            <button class="btn small" type="button" :data-testid="`open-match-${code}`" @click="openMatch(code)">
              打开水源匹配
            </button>
          </header>

          <p class="panel-meta">
            负责人：{{ fieldByCode[code]?.负责人 ?? '—' }} · 承包农户：{{ fieldByCode[code]?.承包农户 ?? '—' }}
            · 面积：{{ fieldByCode[code]?.面积亩 ?? '—' }} 亩
          </p>

          <p class="todo-box" :data-testid="`field-todo-${code}`">{{ fieldByCode[code]?.水源待办 ?? '（田块水源待办未生成）' }}</p>

          <div class="panel-docs" data-testid="panel-docs">
            <div v-for="coupon in couponsFor(code)" :key="coupon.code" class="doc-row" :data-testid="`panel-coupon-${coupon.code}`">
              <span class="doc-kind">放水联</span>
              <code>{{ coupon.code }}</code>
              <span class="status-badge" :class="badgeClass(coupon.status)">{{ coupon.status }}</span>
              <span class="doc-meta">{{ coupon.kind }} · {{ coupon.planned_volume }} 方 · {{ coupon.holder }}</span>
            </div>
            <div v-for="application in applicationsFor(code)" :key="application.code" class="doc-row" :data-testid="`panel-app-${application.code}`">
              <span class="doc-kind">改派申请</span>
              <code>{{ application.code }}</code>
              <span class="status-badge" :class="badgeClass(application.status)">{{ application.status }}</span>
              <span class="doc-meta">{{ application.from_field_code }} → {{ application.to_field_code }}</span>
            </div>
            <div v-for="ticket in ticketsFor(code)" :key="ticket.code" class="doc-row" :data-testid="`panel-ticket-${ticket.code}`">
              <span class="doc-kind">核验单</span>
              <code>{{ ticket.code }}</code>
              <span class="status-badge" :class="badgeClass(ticket.status)">{{ ticket.status }}</span>
              <span class="doc-meta">{{ ticket.kind }} · {{ ticket.issuer }}</span>
            </div>
            <div v-if="!docsFor(code).length" class="doc-row doc-empty">暂无联单/核验单</div>
          </div>

          <WaterGateForm
            :field-code="code"
            :field-id="Number(fieldByCode[code]?.id ?? 0) || undefined"
            :ticket="primaryTicket(code)"
            :confirmation="confirmationFor(code)"
            :default-operator="String(fieldByCode[code]?.负责人 ?? '')"
            :default-volume="defaultVolumeFor(code)"
            :test-id="`gate-submit-${code}`"
            @confirmed="onGateConfirmed"
          />
        </article>
      </div>

      <section class="ledger-section">
        <h3>实际开闸确认台账（{{ state.confirmations.length }}）</h3>
        <div class="table-scroll">
          <table class="data-table" data-testid="confirmation-ledger">
            <thead>
              <tr>
                <th>确认单号</th><th>田块</th><th>核验单</th><th>管水员</th>
                <th>开闸时刻</th><th>实放水量</th><th>放水时段</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="confirmation in state.confirmations"
                :key="confirmation.confirmation_no"
                :data-testid="`confirmation-row-${confirmation.confirmation_no}`"
              >
                <td><code>{{ confirmation.confirmation_no }}</code></td>
                <td><strong>{{ confirmation.field_code }}</strong></td>
                <td>{{ confirmation.ticket_code }}</td>
                <td>{{ confirmation.operator }}</td>
                <td>{{ confirmation.opened_at }}</td>
                <td data-testid="ledger-volume">{{ confirmation.volume || '—' }} 方</td>
                <td>{{ confirmation.slot_label }}</td>
              </tr>
              <tr v-if="!state.confirmations.length">
                <td colspan="7" class="empty-state">尚未发生实际开闸确认；谁先持有效核验单提交，谁的授权生效。</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>

    <WaterMatchModal
      v-if="matchField"
      :field-id="matchField.id"
      :field-code="matchField.code"
      @close="matchField = null"
      @changed="loadAll"
    />
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import WaterGateForm from '@/components/WaterGateForm.vue'
import WaterMatchModal from '@/components/WaterMatchModal.vue'
import { listEntries } from '@/api/backend-service'
import {
  fetchFieldWater,
  fetchWaterState,
  resetWaterScenario,
  retainApplication,
  returnCoupon,
  type FieldWaterMatch,
  type WaterApplication,
  type WaterConfirmation,
  type WaterCoupon,
  type WaterState,
  type WaterTicket,
} from '@/api/water'
import type { EntryRow } from '@/data/types'

const fieldCodes = ['QT-7', 'QT-70']

const state = ref<WaterState | null>(null)
const fields = ref<EntryRow[]>([])
const briefs = ref<Record<string, FieldWaterMatch>>({})
const loading = ref(true)
const errorMessage = ref('')
const acting = ref(false)
const actionMessage = ref('')
const actionOk = ref(false)
const returnAttested = ref(false)
const matchField = ref<{ id: number; code: string } | null>(null)

const fieldByCode = computed<Record<string, EntryRow>>(() => {
  const map: Record<string, EntryRow> = {}
  for (const row of fields.value) map[String(row.田块编号)] = row
  return map
})

const slot = computed(() => state.value?.slots[0] ?? null)
const pendingApplication = computed<WaterApplication | null>(
  () => state.value?.applications.find((item) => item.status === '待处理') ?? null,
)
const originalCoupon = computed<WaterCoupon | null>(() => {
  const app = pendingApplication.value
  if (!app || !state.value) return null
  return (
    state.value.coupons.find(
      (coupon) => coupon.slot_code === app.slot_code && coupon.field_code === app.from_field_code,
    ) ?? null
  )
})

function roleLabel(code: string): string {
  if (code === 'QT-7') return '原排班田 · 东渠原联'
  if (code === 'QT-70') return '最新更正田 · 改派申请'
  return ''
}

function badgeClass(status: string): string {
  if (['有效', '已确认', '已生效', '已放水', '已保留'].includes(status)) return 'badge-ok'
  if (status === '已使用') return 'badge-used'
  if (['待生效', '待处理', '待确认', '待开闸'].includes(status)) return 'badge-wait'
  if (['已作废', '已交回', '已过期', '已撤回'].includes(status)) return 'badge-dead'
  return 'badge-neutral'
}

function couponsFor(code: string): WaterCoupon[] {
  return (state.value?.coupons ?? []).filter((item) => item.field_code === code)
}
function applicationsFor(code: string): WaterApplication[] {
  return (state.value?.applications ?? []).filter(
    (item) => item.from_field_code === code || item.to_field_code === code,
  )
}
function ticketsFor(code: string): WaterTicket[] {
  return (state.value?.tickets ?? []).filter((item) => item.field_code === code)
}
function docsFor(code: string): Array<WaterCoupon | WaterApplication | WaterTicket> {
  return [...couponsFor(code), ...applicationsFor(code), ...ticketsFor(code)]
}

function primaryTicket(code: string): WaterTicket | null {
  const tickets = ticketsFor(code)
  return tickets.find((ticket) => ticket.status === '有效') ?? tickets[0] ?? null
}

function confirmationFor(code: string): WaterConfirmation | null {
  const list = (state.value?.confirmations ?? []).filter((item) => item.field_code === code)
  return list.length ? list[list.length - 1] : null
}

function defaultVolumeFor(code: string): string {
  const coupon = couponsFor(code)[0]
  if (coupon?.planned_volume) return coupon.planned_volume
  const order = briefs.value[code]?.water_orders?.[0]
  return order ? String(order.水量方 ?? '') : ''
}

async function loadAll() {
  loading.value = true
  errorMessage.value = ''
  try {
    const [waterPayload, fieldPage] = await Promise.all([fetchWaterState(), listEntries('field')])
    state.value = waterPayload.state
    fields.value = fieldPage.items.filter((row) => fieldCodes.includes(String(row.田块编号)))
    const briefEntries = await Promise.all(
      fieldCodes.map(async (code) => {
        const field = fieldByCode.value[code]
        if (!field) return null
        const brief = await fetchFieldWater(Number(field.id))
        return [code, brief] as const
      }),
    )
    const nextBriefs: Record<string, FieldWaterMatch> = {}
    for (const entry of briefEntries) {
      if (entry) nextBriefs[entry[0]] = entry[1]
    }
    briefs.value = nextBriefs
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '灌溉工作台数据读取失败'
  } finally {
    loading.value = false
  }
}

async function doReturnCoupon() {
  const coupon = originalCoupon.value
  if (!coupon || !returnAttested.value || acting.value) return
  acting.value = true
  actionMessage.value = ''
  try {
    const result = await returnCoupon(coupon.code, {
      operator: '现场管水员（核实未开闸）',
      verified_not_opened: true,
      note: '工作台冲突处理：现场核实尚未开闸，交回原联',
    })
    actionOk.value = result.ok
    actionMessage.value = result.message
    if (result.ok) returnAttested.value = false
    await loadAll()
  } catch (error) {
    actionOk.value = false
    actionMessage.value = error instanceof Error ? error.message : '交回原联失败'
  } finally {
    acting.value = false
  }
}

async function doRetain() {
  const application = pendingApplication.value
  if (!application || acting.value) return
  acting.value = true
  actionMessage.value = ''
  try {
    const result = await retainApplication(application.code, {
      operator: '灌溉调度员',
      note: '本时段按原排班由 QT-7 原联放水，QT-70 改派申请保留',
    })
    actionOk.value = result.ok
    actionMessage.value = result.message
    await loadAll()
  } catch (error) {
    actionOk.value = false
    actionMessage.value = error instanceof Error ? error.message : '保留改派失败'
  } finally {
    acting.value = false
  }
}

async function resetScenario() {
  if (!window.confirm('确定把东渠 QT-7/QT-70 冲突场景重置为初始局面？已产生的开闸确认将清空。')) return
  try {
    await resetWaterScenario()
    returnAttested.value = false
    actionMessage.value = ''
    await loadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '场景重置失败'
  }
}

function openMatch(code: string) {
  const field = fieldByCode.value[code]
  if (field) matchField.value = { id: Number(field.id), code }
}

function onGateConfirmed(): void {
  void loadAll()
}

onMounted(loadAll)
</script>
