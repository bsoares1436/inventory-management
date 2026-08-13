<template>
  <Teleport to="body">
    <Transition name="modal">
      <div v-if="isOpen && backlogItem" class="modal-overlay" @click="close">
        <div class="modal-container" @click.stop>
          <div class="modal-header">
            <h3 class="modal-title">
              {{ mode === 'view' ? 'Purchase Order' : 'Create Purchase Order' }}
            </h3>
            <button class="close-button" @click="close">
              <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
                <path d="M15 5L5 15M5 5L15 15" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
              </svg>
            </button>
          </div>

          <div class="modal-body">
            <div class="item-header">
              <div class="item-title-section">
                <h4 class="item-name">{{ translateProductName(backlogItem.item_name) }}</h4>
                <div class="item-sku">SKU: {{ backlogItem.item_sku }} &middot; {{ backlogItem.order_id }}</div>
              </div>
              <span class="badge danger">{{ shortage }} units short</span>
            </div>

            <div v-if="loading" class="state-message">Loading...</div>
            <div v-else-if="error" class="state-message error">{{ error }}</div>

            <!-- View mode: the PO that already covers this shortage -->
            <div v-else-if="mode === 'view'" class="info-grid">
              <div class="info-item">
                <div class="info-label">PO Number</div>
                <div class="info-value po-id">{{ purchaseOrder.id }}</div>
              </div>
              <div class="info-item">
                <div class="info-label">Supplier</div>
                <div class="info-value">{{ purchaseOrder.supplier_name }}</div>
              </div>
              <div class="info-item">
                <div class="info-label">Quantity</div>
                <div class="info-value">{{ purchaseOrder.quantity }} units</div>
              </div>
              <div class="info-item">
                <div class="info-label">Unit Cost</div>
                <div class="info-value">{{ formatCurrencyWithDecimals(purchaseOrder.unit_cost, currentCurrency, 2) }}</div>
              </div>
              <div class="info-item">
                <div class="info-label">Total</div>
                <div class="info-value">{{ formatCurrency(purchaseOrder.quantity * purchaseOrder.unit_cost, currentCurrency) }}</div>
              </div>
              <div class="info-item">
                <div class="info-label">Expected Delivery</div>
                <div class="info-value">{{ formatDate(purchaseOrder.expected_delivery_date) }}</div>
              </div>
              <div class="info-item">
                <div class="info-label">Created</div>
                <div class="info-value">{{ formatDate(purchaseOrder.created_date) }}</div>
              </div>
              <div class="info-item">
                <div class="info-label">Status</div>
                <div class="info-value"><span class="badge warning">{{ purchaseOrder.status }}</span></div>
              </div>
              <div v-if="purchaseOrder.notes" class="info-item full-width">
                <div class="info-label">Notes</div>
                <div class="info-value">{{ purchaseOrder.notes }}</div>
              </div>
            </div>

            <!-- Create mode -->
            <form v-else class="po-form" @submit.prevent="submit">
              <div class="form-row">
                <label class="form-field">
                  <span class="info-label">Supplier</span>
                  <input v-model="form.supplier_name" type="text" required placeholder="Supplier name" />
                </label>
                <label class="form-field">
                  <span class="info-label">Expected Delivery</span>
                  <input v-model="form.expected_delivery_date" type="date" required :min="today" />
                </label>
              </div>
              <div class="form-row">
                <label class="form-field">
                  <span class="info-label">Quantity</span>
                  <input v-model.number="form.quantity" type="number" required min="1" />
                </label>
                <label class="form-field">
                  <span class="info-label">Unit Cost</span>
                  <input v-model.number="form.unit_cost" type="number" required min="0" step="0.01" />
                </label>
              </div>
              <label class="form-field">
                <span class="info-label">Notes</span>
                <textarea v-model="form.notes" rows="2" placeholder="Optional"></textarea>
              </label>
              <div class="order-total">
                <span class="info-label">Order Total</span>
                <span class="total-value">{{ formatCurrency(orderTotal, currentCurrency) }}</span>
              </div>
            </form>
          </div>

          <div class="modal-footer">
            <button class="btn-secondary" @click="close">Close</button>
            <button
              v-if="mode === 'create'"
              class="btn-primary"
              :disabled="submitting || !isValid"
              @click="submit"
            >
              {{ submitting ? 'Creating...' : 'Create PO' }}
            </button>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { formatCurrency, formatCurrencyWithDecimals } from '../utils/currency'

const { translateProductName, currentCurrency } = useI18n()

const props = defineProps({
  isOpen: {
    type: Boolean,
    default: false
  },
  backlogItem: {
    type: Object,
    default: null
  },
  mode: {
    type: String,
    default: 'create'
  }
})

const emit = defineEmits(['close', 'po-created'])

const loading = ref(false)
const submitting = ref(false)
const error = ref(null)
const purchaseOrder = ref({})
const today = new Date().toISOString().slice(0, 10)

const form = reactive({
  supplier_name: '',
  quantity: 0,
  unit_cost: 0,
  expected_delivery_date: '',
  notes: ''
})

const shortage = computed(() => {
  if (!props.backlogItem) return 0
  return props.backlogItem.quantity_needed - props.backlogItem.quantity_available
})

const orderTotal = computed(() => (form.quantity || 0) * (form.unit_cost || 0))

const isValid = computed(() =>
  form.supplier_name.trim() !== '' &&
  form.expected_delivery_date !== '' &&
  form.quantity > 0 &&
  form.unit_cost >= 0
)

// Reset on every open so a previous item's form or PO never leaks into the next one.
watch(() => [props.isOpen, props.backlogItem, props.mode], async () => {
  if (!props.isOpen || !props.backlogItem) return

  error.value = null
  purchaseOrder.value = {}
  form.supplier_name = ''
  // Default to covering the whole shortage - the common case.
  form.quantity = shortage.value
  form.unit_cost = 0
  form.expected_delivery_date = ''
  form.notes = ''

  if (props.mode === 'view') {
    try {
      loading.value = true
      purchaseOrder.value = await api.getPurchaseOrderByBacklogItem(props.backlogItem.id)
    } catch (err) {
      error.value = 'Failed to load purchase order'
      console.error('Load PO error:', err)
    } finally {
      loading.value = false
    }
  }
}, { immediate: true })

const submit = async () => {
  if (!isValid.value || submitting.value) return
  try {
    submitting.value = true
    error.value = null
    const po = await api.createPurchaseOrder({
      backlog_item_id: props.backlogItem.id,
      supplier_name: form.supplier_name.trim(),
      quantity: form.quantity,
      unit_cost: form.unit_cost,
      expected_delivery_date: form.expected_delivery_date,
      notes: form.notes.trim() || null
    })
    emit('po-created', po)
  } catch (err) {
    error.value = err.response?.data?.detail || 'Failed to create purchase order'
    console.error('Create PO error:', err)
  } finally {
    submitting.value = false
  }
}

const close = () => {
  emit('close')
}

const formatDate = (dateString) => {
  if (!dateString) return 'N/A'
  const date = new Date(dateString)
  if (isNaN(date.getTime())) return 'N/A'
  // These are date-only strings, which Date parses as UTC midnight. Render in UTC
  // too, or anywhere west of Greenwich shows the previous day.
  return date.toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    timeZone: 'UTC'
  })
}
</script>

<style scoped>
.modal-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 2000;
  padding: 1rem;
}

.modal-container {
  background: var(--surface);
  border-radius: 12px;
  box-shadow: 0 20px 50px rgba(0, 0, 0, 0.15);
  max-width: 700px;
  width: 100%;
  max-height: 90vh;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 1.5rem;
  border-bottom: 1px solid var(--border);
}

.modal-title {
  font-size: 1.25rem;
  font-weight: 700;
  color: var(--text);
  letter-spacing: -0.025em;
}

.close-button {
  background: none;
  border: none;
  color: var(--text-muted);
  cursor: pointer;
  padding: 0.5rem;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  transition: all 0.15s ease;
}

.close-button:hover {
  background: var(--surface-2);
  color: var(--text);
}

.modal-body {
  flex: 1;
  overflow-y: auto;
  padding: 2rem;
}

.item-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1.25rem;
  padding-bottom: 1.5rem;
  border-bottom: 1px solid var(--border);
  margin-bottom: 1.5rem;
}

.item-name {
  font-size: 1.25rem;
  font-weight: 700;
  color: var(--text);
  margin: 0 0 0.375rem 0;
}

.item-sku {
  font-size: 0.875rem;
  color: var(--text-muted);
  font-family: 'Monaco', 'Courier New', monospace;
}

.badge {
  padding: 0.375rem 0.75rem;
  border-radius: 6px;
  font-size: 0.813rem;
  font-weight: 600;
  white-space: nowrap;
}

.badge.danger {
  background: #fee2e2;
  color: #991b1b;
}

.badge.warning {
  background: #fed7aa;
  color: #92400e;
}

.state-message {
  padding: 2rem 0;
  text-align: center;
  color: var(--text-muted);
}

.state-message.error {
  color: #dc2626;
}

.info-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 1.5rem;
}

.info-item {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.info-item.full-width {
  grid-column: 1 / -1;
}

.info-label {
  font-size: 0.813rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--text-muted);
}

.info-value {
  font-size: 0.938rem;
  color: var(--text);
  font-weight: 500;
}

.info-value.po-id {
  font-family: 'Monaco', 'Courier New', monospace;
  color: #2563eb;
}

.po-form {
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
}

.form-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 1.25rem;
}

.form-field {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.form-field input,
.form-field textarea {
  padding: 0.625rem 0.75rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  font-size: 0.938rem;
  font-family: inherit;
  color: var(--text);
  background: var(--surface);
}

.form-field input:focus,
.form-field textarea:focus {
  outline: none;
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.1);
}

.order-total {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 1rem 1.25rem;
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: 10px;
}

.total-value {
  font-size: 1.5rem;
  font-weight: 700;
  color: var(--text);
}

.modal-footer {
  padding: 1.5rem;
  border-top: 1px solid var(--border);
  display: flex;
  justify-content: flex-end;
  gap: 0.75rem;
}

.btn-secondary {
  padding: 0.625rem 1.25rem;
  background: var(--surface-2);
  border: 1px solid var(--border);
  border-radius: 8px;
  font-weight: 500;
  font-size: 0.875rem;
  color: var(--text-strong);
  cursor: pointer;
  transition: all 0.15s ease;
  font-family: inherit;
}

.btn-secondary:hover {
  background: var(--surface-3);
  border-color: var(--border-strong);
}

.btn-primary {
  padding: 0.625rem 1.25rem;
  background: #2563eb;
  border: 1px solid #2563eb;
  border-radius: 8px;
  font-weight: 500;
  font-size: 0.875rem;
  color: white;
  cursor: pointer;
  transition: all 0.15s ease;
  font-family: inherit;
}

.btn-primary:hover:not(:disabled) {
  background: #1d4ed8;
}

.btn-primary:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

/* Modal transition animations */
.modal-enter-active,
.modal-leave-active {
  transition: opacity 0.2s ease;
}

.modal-enter-from,
.modal-leave-to {
  opacity: 0;
}

.modal-enter-active .modal-container,
.modal-leave-active .modal-container {
  transition: transform 0.2s ease;
}

.modal-enter-from .modal-container,
.modal-leave-to .modal-container {
  transform: scale(0.95);
}
</style>
