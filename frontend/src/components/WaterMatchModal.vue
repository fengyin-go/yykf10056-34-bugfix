<template>
  <div class="modal-backdrop water-modal-backdrop" data-testid="water-match-modal" @click.self="emit('close')">
    <div class="modal water-modal" role="dialog" aria-modal="true" :aria-label="`水源匹配 ${fieldCode}`">
      <header class="water-modal-head">
        <div>
          <h3 data-testid="water-match-title">灌溉水源匹配 · {{ match?.field_code ?? fieldCode }}</h3>
          <p class="page-desc">按实际选中的田块精确筛选水单；田块归属与开闸核验共用同一份判定。</p>
        </div>
        <button class="btn ghost" type="button" data-testid="water-match-close" @click="emit('close')">关闭</button>
      </header>

      <p v-if="loading" class="gate-blocked" role="status">正在查询该田块的水源与水单…</p>
      <p v-else-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>

      <template v-else-if="match">
        <section class="match-section">
          <h4>灌溉水单（{{ match.water_orders.length }}）</h4>
          <div v-if="match.water_orders.length" class="table-scroll">
            <table class="data-table match-table">
              <thead>
                <tr><th>登记编号</th><th>田块编号</th><th>灌溉日期</th><th>水源类型</th><th>水量方</th><th>方式</th><th>状态</th></tr>
              </thead>
              <tbody>
                <tr
                  v-for="order in match.water_orders"
                  :key="String(order.id)"
                  :data-testid="`matched-order-${order.id}`"
                >
                  <td>{{ order.登记编号 }}</td>
                  <td><strong>{{ order.田块编号 }}</strong></td>
                  <td>{{ order.灌溉日期 }}</td>
                  <td>{{ order.水源类型 }}</td>
                  <td>{{ order.水量方 }}</td>
                  <td>{{ order.灌溉方式 }}</td>
                  <td>{{ order.status }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-else class="gate-blocked" data-testid="no-water-orders">该田块没有归属精确匹配的灌溉水单。</p>
        </section>

        <section class="match-section">
          <h4>放水联 / 改派申请 / 核验单</h4>
          <ul class="doc-list" data-testid="water-docs">
            <li v-for="coupon in match.water_coupons" :key="coupon.code" :data-testid="`doc-coupon-${coupon.code}`">
              <span class="doc-kind">放水联</span>
              <code>{{ coupon.code }}</code>
              <span class="status-badge" :class="statusClass(coupon.status)">{{ coupon.status }}</span>
              <span class="doc-meta">{{ coupon.kind }} · 计划 {{ coupon.planned_volume }} 方 · 持有人 {{ coupon.holder }}</span>
            </li>
            <li v-for="app in match.water_applications" :key="app.code" :data-testid="`doc-app-${app.code}`">
              <span class="doc-kind">改派申请</span>
              <code>{{ app.code }}</code>
              <span class="status-badge" :class="statusClass(app.status)">{{ app.status }}</span>
              <span class="doc-meta">{{ app.from_field_code }} → {{ app.to_field_code }} · {{ app.reason }}</span>
            </li>
            <li v-for="ticket in match.water_tickets" :key="ticket.code" :data-testid="`doc-ticket-${ticket.code}`">
              <span class="doc-kind">核验单</span>
              <code>{{ ticket.code }}</code>
              <span class="status-badge" :class="statusClass(ticket.status)">{{ ticket.status }}</span>
              <span class="doc-meta">{{ ticket.kind }} · 签发 {{ ticket.issued_at }}</span>
            </li>
          </ul>
        </section>

        <section v-if="match.water_todo" class="match-section todo-box" data-testid="field-water-todo">
          <h4>田块水源待办</h4>
          <p>{{ match.water_todo }}</p>
        </section>

        <section class="match-section gate-section">
          <h4>持本田灌溉核验单确认实际开闸</h4>
          <WaterGateForm
            :field-code="match.field_code"
            :field-id="match.field_id"
            :ticket="usableTicket"
            :confirmation="fieldConfirmation"
            :default-operator="String(match.field.负责人 ?? '')"
            :default-volume="defaultVolume"
            test-id="modal-gate-submit"
            @confirmed="onConfirmed"
          />
        </section>

        <section
          v-if="returnableCoupon"
          class="match-section conflict-box"
          data-testid="modal-conflict"
        >
          <h4>本时段冲突处理（{{ returnableCoupon.code }}）</h4>
          <p>若现场核实该原联<strong>尚未开闸</strong>，可交回原联，本时段改派给 QT-70；交回后 QT-7 原核验单立即作废。</p>
          <label class="attest">
            <input v-model="verifiedNotOpened" type="checkbox" data-testid="modal-return-attest" />
            我已现场核实本时段尚未开闸、原联未放水
          </label>
          <div class="page-actions">
            <button
              class="btn"
              type="button"
              data-testid="modal-return-coupon"
              :disabled="returning || !verifiedNotOpened"
              @click="returnCouponAction"
            >
              {{ returning ? '交回中…' : '交回原联，本时段改派 QT-70' }}
            </button>
          </div>
          <p v-if="returnMessage" class="error-text" :class="{ 'ok-text': returnOk }" data-testid="modal-return-message">{{ returnMessage }}</p>
        </section>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import WaterGateForm from '@/components/WaterGateForm.vue'
import {
  fetchFieldWater,
  returnCoupon as apiReturnCoupon,
  type FieldWaterMatch,
  type WaterConfirmation,
  type WaterTicket,
} from '@/api/water'

const props = defineProps<{ fieldId: number; fieldCode?: string }>()
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'changed'): void
}>()

const loading = ref(true)
const errorMessage = ref('')
const match = ref<FieldWaterMatch | null>(null)
const verifiedNotOpened = ref(false)
const returning = ref(false)
const returnMessage = ref('')
const returnOk = ref(false)
const justConfirmed = ref<WaterConfirmation | null>(null)

const fieldCode = computed(() => match.value?.field_code ?? props.fieldCode ?? '')

const usableTicket = computed<WaterTicket | null>(() => {
  const tickets = match.value?.water_tickets ?? []
  return tickets.find((t) => t.status === '有效') ?? tickets[0] ?? null
})

const fieldConfirmation = computed<WaterConfirmation | null>(() => {
  if (justConfirmed.value) return justConfirmed.value
  return match.value?.water_confirmations?.[0] ?? null
})

const returnableCoupon = computed(() => {
  return (match.value?.water_coupons ?? []).find((c) => c.status === '已领取' || c.status === '已签发') ?? null
})

const defaultVolume = computed(() => {
  const coupon = match.value?.water_coupons?.[0]
  if (coupon?.planned_volume) return coupon.planned_volume
  const order = (match.value?.water_orders ?? [])[0]
  return order ? String(order.水量方 ?? '') : ''
})

function statusClass(status: string): string {
  if (status === '有效' || status === '已确认' || status === '已生效' || status === '已放水' || status === '已保留') {
    return 'badge-ok'
  }
  if (status === '已使用') return 'badge-used'
  if (status === '待生效' || status === '待处理' || status === '待确认') return 'badge-wait'
  if (status === '已作废' || status === '已交回' || status === '已过期' || status === '已撤回') return 'badge-dead'
  return 'badge-neutral'
}

async function load() {
  loading.value = true
  errorMessage.value = ''
  try {
    const result = await fetchFieldWater(props.fieldId)
    if (!result.ok) throw new Error(result.error || '水源匹配失败')
    match.value = result
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '水源匹配查询失败'
  } finally {
    loading.value = false
  }
}

function onConfirmed(confirmation: WaterConfirmation) {
  justConfirmed.value = confirmation
  emit('changed')
  void load()
}

async function returnCouponAction() {
  const coupon = returnableCoupon.value
  if (!coupon || !verifiedNotOpened.value) return
  returning.value = true
  returnMessage.value = ''
  try {
    const result = await apiReturnCoupon(coupon.code, {
      operator: '现场管水员',
      verified_not_opened: true,
    })
    returnOk.value = result.ok
    returnMessage.value = result.message
    if (result.ok) {
      verifiedNotOpened.value = false
      emit('changed')
      await load()
    }
  } catch (error) {
    returnOk.value = false
    returnMessage.value = error instanceof Error ? error.message : '交回原联失败'
  } finally {
    returning.value = false
  }
}

onMounted(load)
</script>
