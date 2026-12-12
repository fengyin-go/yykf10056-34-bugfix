/** 灌溉工作台 API：东渠单时段冲突、核验单开闸确认、冲突处理与场景重置。 */
import { request } from './client'
import type { EntryRow } from '@/data/types'

export interface WaterSlot {
  code: string
  canal: string
  date: string
  start: string
  end: string
  label: string
  status: string
  priority_field_code: string
  conflict_status: string
  effective_confirmation_no: string | null
  opened_at: string | null
}

export interface WaterCoupon {
  code: string
  kind: string
  slot_code: string
  field_code: string
  irrigate_id?: number
  planned_volume?: string
  status: string
  holder?: string
  issued_at?: string
  collected_at?: string
  returned_at?: string | null
  return_operator?: string | null
  return_verified_not_opened?: boolean
  confirmation_no?: string | null
}

export interface WaterApplication {
  code: string
  kind: string
  slot_code: string
  canal?: string
  from_field_code: string
  to_field_code: string
  reason: string
  status: string
  created_at: string
  decided_at?: string | null
  decision_by?: string | null
  decision?: string | null
}

export interface WaterTicket {
  code: string
  kind: string
  slot_code: string
  coupon_code: string | null
  application_code: string | null
  field_code: string
  status: string
  issued_at: string
  issuer: string
  used_confirmation_no?: string | null
  void_reason?: string | null
  activated_at?: string
}

export interface WaterConfirmation {
  confirmation_no: string
  idempotency_key: string
  ticket_code: string
  coupon_code?: string | null
  application_code?: string | null
  slot_code: string
  canal: string
  slot_label: string
  slot_date?: string
  slot_start?: string
  slot_end?: string
  field_id: number
  field_code: string
  operator: string
  opened_at: string
  volume: string
  status: string
}

export interface WaterState {
  version: number
  canal: string
  slots: WaterSlot[]
  coupons: WaterCoupon[]
  applications: WaterApplication[]
  tickets: WaterTicket[]
  confirmations: WaterConfirmation[]
}

export interface GateOpenRequest {
  ticket_code: string
  field_id?: number
  field_code?: string
  operator?: string
  volume?: string
  idempotency_key?: string
}

export interface GateOpenResult {
  ok: boolean
  message: string
  idempotent?: boolean
  confirmation?: WaterConfirmation
  state?: WaterState
  existing_confirmation?: WaterConfirmation | null
}

export interface WaterActionResult {
  ok: boolean
  message: string
  idempotent?: boolean
  priority_field_code?: string | null
  state?: WaterState
  existing_confirmation?: WaterConfirmation | null
}

export interface FieldWaterMatch {
  ok: boolean
  error?: string
  field_id: number
  field_code: string
  field: EntryRow
  match_rule: string
  irrigation_count: number
  irrigations: EntryRow[]
  water_orders: EntryRow[]
  water_todo?: string
  water_slot?: WaterSlot | null
  water_slots: WaterSlot[]
  water_coupons: WaterCoupon[]
  water_tickets: WaterTicket[]
  water_applications: WaterApplication[]
  water_confirmations: WaterConfirmation[]
}

async function readJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  return (await response.json()) as T
}

export function fetchWaterState(): Promise<{ ok: boolean; state: WaterState; server_time?: string }> {
  return readJson('/api/business/water/state')
}

/** 沿现有 /api/business/field-water/{field_id} 调用，field_id 必须是实际选中行。 */
export function fetchFieldWater(fieldId: number): Promise<FieldWaterMatch> {
  return readJson(`/api/business/field-water/${fieldId}`)
}

export function submitGateOpen(body: GateOpenRequest): Promise<GateOpenResult> {
  return readJson('/api/business/water/gate-open', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function returnCoupon(
  couponCode: string,
  body: { operator?: string; verified_not_opened: boolean; note?: string },
): Promise<WaterActionResult> {
  return readJson(`/api/business/water/coupons/${encodeURIComponent(couponCode)}/return`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function retainApplication(
  applicationCode: string,
  body: { operator?: string; note?: string },
): Promise<WaterActionResult> {
  return readJson(`/api/business/water/applications/${encodeURIComponent(applicationCode)}/retain`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function resetWaterScenario(): Promise<WaterActionResult & { state: WaterState }> {
  return readJson('/api/business/water/reset', { method: 'POST', body: '{}' })
}
