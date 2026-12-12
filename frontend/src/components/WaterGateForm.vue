<template>
  <div class="gate-form" :data-field="fieldCode">
    <div v-if="confirmation" class="confirmation-card" data-testid="gate-confirmation">
      <h5 class="confirmation-title">实际开闸确认已生效</h5>
      <dl class="confirmation-grid">
        <dt>确认单号</dt><dd data-testid="gate-confirmation-no">{{ confirmation.confirmation_no }}</dd>
        <dt>田块</dt><dd>{{ confirmation.field_code }}</dd>
        <dt>核验单</dt><dd>{{ confirmation.ticket_code }}</dd>
        <dt>开闸时刻</dt><dd data-testid="gate-opened-at">{{ confirmation.opened_at }}</dd>
        <dt>实放水量</dt><dd data-testid="gate-volume">{{ confirmation.volume || '—' }} 方</dd>
        <dt>管水员</dt><dd>{{ confirmation.operator }}</dd>
      </dl>
      <p v-if="idempotentReplay" class="replay-note" data-testid="gate-replay">
        重复提交已返回同一次真实确认，未产生新的授权。
      </p>
    </div>

    <template v-else-if="ticket">
      <p class="ticket-line">
        核验单 <strong data-testid="gate-ticket-code">{{ ticket.code }}</strong>
        <span class="status-badge" :class="ticketStatusClass">{{ ticket.status }}</span>
        <span class="ticket-owner">归属田块：{{ ticket.field_code }}</span>
      </p>

      <div v-if="ticket.status === '有效'" class="gate-inputs">
        <label class="gate-field">
          <span>管水员</span>
          <input v-model="operator" data-testid="gate-operator" placeholder="实际开闸的管水员" />
        </label>
        <label class="gate-field gate-volume">
          <span>实放水量（方，可后补）</span>
          <input v-model="volume" inputmode="decimal" data-testid="gate-volume-input" placeholder="留空取水单计划水量" />
        </label>
        <button
          class="btn primary"
          type="button"
          :data-testid="testId"
          :disabled="submitting"
          @click="submit"
        >
          {{ submitting ? '提交中…' : '持本单确认开闸' }}
        </button>
      </div>

      <p v-else class="gate-blocked" data-testid="gate-blocked">
        <template v-if="ticket.status === '待生效'">
          该核验单尚待改派生效：需先由现场核实原联未开闸并交回原联，本时段改派后才能凭单开闸。
        </template>
        <template v-else-if="ticket.status === '已作废' || ticket.status === '已过期'">
          该核验单已{{ ticket.status }}{{ ticket.void_reason ? `（${ticket.void_reason}）` : '' }}，不能用于开闸。
        </template>
        <template v-else-if="ticket.status === '已使用'">
          该核验单已使用，对应开闸确认见上方台账。
        </template>
        <template v-else>当前核验单状态为「{{ ticket.status }}」，暂不能提交开闸。</template>
      </p>
    </template>

    <p v-else class="gate-blocked">该田块当前没有可用于本时段的灌溉核验单。</p>

    <p v-if="errorMessage" class="error-text gate-error" role="alert" data-testid="gate-error">{{ errorMessage }}</p>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

import { submitGateOpen, type WaterConfirmation, type WaterTicket } from '@/api/water'

const props = withDefaults(
  defineProps<{
    fieldCode: string
    fieldId?: number
    ticket: WaterTicket | null
    confirmation?: WaterConfirmation | null
    defaultOperator?: string
    defaultVolume?: string
    testId?: string
  }>(),
  {
    fieldId: undefined,
    confirmation: null,
    defaultOperator: '',
    defaultVolume: '',
    testId: 'gate-submit',
  },
)

const emit = defineEmits<{
  (e: 'confirmed', confirmation: WaterConfirmation): void
}>()

const operator = ref(props.defaultOperator)
const volume = ref(props.defaultVolume)
const submitting = ref(false)
const errorMessage = ref('')
const localConfirmation = ref<WaterConfirmation | null>(null)
const idempotentReplay = ref(false)
// 表单实例持有稳定幂等键：网络无响应时用户再次点击仍是同一次请求的重发。
const idempotencyKey = `ui-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`

const confirmation = ref<WaterConfirmation | null>(props.confirmation ?? null)
// 父组件后续传入的确认（例如刷新后台账）也优先展示。
if (props.confirmation) {
  confirmation.value = props.confirmation
}

function ticketStatusClass(): string {
  const status = props.ticket?.status ?? ''
  if (status === '有效') return 'badge-ok'
  if (status === '已使用') return 'badge-used'
  if (status === '待生效') return 'badge-wait'
  return 'badge-dead'
}

async function submit() {
  if (!props.ticket) return
  submitting.value = true
  errorMessage.value = ''
  try {
    const result = await submitGateOpen({
      ticket_code: props.ticket.code,
      field_id: props.fieldId,
      field_code: props.fieldCode,
      operator: operator.value.trim() || props.defaultOperator || undefined,
      volume: volume.value.trim() || undefined,
      idempotency_key: idempotencyKey,
    })
    if (!result.ok || !result.confirmation) {
      errorMessage.value = result.message || '开闸确认被拒绝'
      return
    }
    localConfirmation.value = result.confirmation
    confirmation.value = result.confirmation
    idempotentReplay.value = Boolean(result.idempotent)
    emit('confirmed', result.confirmation)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '开闸提交失败'
  } finally {
    submitting.value = false
  }
}
</script>
