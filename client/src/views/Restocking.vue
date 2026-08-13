<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.budget.title') }}</h3>
          <span class="budget-value">{{ formatMoney(budget) }}</span>
        </div>
        <div class="budget-control">
          <input
            v-model.number="budget"
            type="range"
            class="budget-slider"
            :min="0"
            :max="maxBudget"
            :step="sliderStep"
            :aria-label="t('restocking.budget.title')"
          >
          <div class="budget-scale">
            <span>{{ formatMoney(0) }}</span>
            <span>{{ t('restocking.budget.fullCoverage', { amount: formatMoney(maxBudget) }) }}</span>
          </div>
        </div>
      </div>

      <div class="stats-grid">
        <div class="stat-card info">
          <div class="stat-label">{{ t('restocking.stats.allocated') }}</div>
          <div class="stat-value">{{ formatMoney(allocated) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('restocking.stats.remaining') }}</div>
          <div class="stat-value">{{ formatMoney(remaining) }}</div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">{{ t('restocking.stats.itemsRecommended') }}</div>
          <div class="stat-value">{{ recommendations.length }}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">{{ t('restocking.stats.leadTime') }}</div>
          <div class="stat-value">{{ orderLeadTime }}</div>
        </div>
      </div>

      <div v-if="submittedMessage" class="success-banner">{{ submittedMessage }}</div>
      <div v-if="submitError" class="error">{{ submitError }}</div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">
            {{ t('restocking.recommendations') }} ({{ recommendations.length }})
          </h3>
          <button
            class="place-order-btn"
            :disabled="recommendations.length === 0 || submitting"
            @click="placeOrder"
          >
            {{ submitting ? t('restocking.placing') : t('restocking.placeOrder') }}
          </button>
        </div>

        <div v-if="recommendations.length === 0" class="empty-state">
          {{ t('restocking.noRecommendations') }}
        </div>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th>{{ t('demand.table.sku') }}</th>
                <th>{{ t('demand.table.itemName') }}</th>
                <th>{{ t('demand.table.trend') }}</th>
                <th>{{ t('restocking.table.forecastGap') }}</th>
                <th>{{ t('restocking.table.unitCost') }}</th>
                <th>{{ t('restocking.table.quantity') }}</th>
                <th>{{ t('restocking.table.lineTotal') }}</th>
                <th>{{ t('restocking.table.leadTime') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in recommendations" :key="item.item_sku">
                <td><strong>{{ item.item_sku }}</strong></td>
                <td>{{ item.item_name }}</td>
                <td>
                  <span :class="['badge', item.trend]">{{ t(`trends.${item.trend}`) }}</span>
                </td>
                <td>{{ item.shortfall }}</td>
                <td>{{ formatMoneyExact(item.unit_cost) }}</td>
                <td>
                  <strong>{{ item.quantity }}</strong>
                  <span v-if="item.partial" class="partial-tag">{{ t('restocking.partial') }}</span>
                </td>
                <td><strong>{{ formatMoney(item.line_total) }}</strong></td>
                <td>{{ t('restocking.days', { count: item.lead_time_days }) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { formatCurrency, formatCurrencyWithDecimals } from '../utils/currency'

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency } = useI18n()

    const loading = ref(true)
    const error = ref(null)
    const forecasts = ref([])
    const budget = ref(0)
    const submitting = ref(false)
    const submittedMessage = ref(null)
    const submitError = ref(null)

    const sliderStep = 250

    const formatMoney = (amount) => formatCurrency(amount, currentCurrency.value)
    const formatMoneyExact = (amount) => formatCurrencyWithDecimals(amount, currentCurrency.value, 2)

    // Only items forecast to outrun current demand need restocking; a flat or
    // falling forecast is already covered.
    const shortfallItems = computed(() => {
      return forecasts.value
        .map(f => ({ ...f, shortfall: f.forecasted_demand - f.current_demand }))
        .filter(f => f.shortfall > 0)
        .sort((a, b) => b.shortfall - a.shortfall || b.unit_cost - a.unit_cost)
    })

    // Top of the slider is the cost of closing every gap, so the budget never
    // needs to go higher than "everything covered".
    const maxBudget = computed(() => {
      const total = shortfallItems.value.reduce((sum, i) => sum + i.shortfall * i.unit_cost, 0)
      return Math.max(sliderStep, Math.ceil(total / sliderStep) * sliderStep)
    })

    // Greedy fill by urgency: each item takes its whole gap if the budget allows,
    // a partial quantity if not. Cheaper items further down the list can still
    // soak up whatever is left over.
    const recommendations = computed(() => {
      let left = budget.value
      const picks = []

      for (const item of shortfallItems.value) {
        const affordable = Math.min(item.shortfall, Math.floor(left / item.unit_cost))
        if (affordable <= 0) continue

        const lineTotal = Math.round(affordable * item.unit_cost * 100) / 100
        picks.push({
          ...item,
          quantity: affordable,
          line_total: lineTotal,
          partial: affordable < item.shortfall
        })
        left = Math.round((left - lineTotal) * 100) / 100
      }

      return picks
    })

    const allocated = computed(() => {
      return Math.round(recommendations.value.reduce((sum, i) => sum + i.line_total, 0) * 100) / 100
    })

    const remaining = computed(() => Math.round((budget.value - allocated.value) * 100) / 100)

    // The order lands when its slowest line lands.
    const orderLeadTime = computed(() => {
      if (recommendations.value.length === 0) return '-'
      const days = Math.max(...recommendations.value.map(i => i.lead_time_days))
      return t('restocking.days', { count: days })
    })

    const loadForecasts = async () => {
      try {
        loading.value = true
        forecasts.value = await api.getDemandForecasts()
        // Open on a budget that funds a meaningful slice without covering everything.
        budget.value = Math.round(maxBudget.value / 2 / sliderStep) * sliderStep
      } catch (err) {
        error.value = 'Failed to load demand forecasts: ' + err.message
      } finally {
        loading.value = false
      }
    }

    const placeOrder = async () => {
      submittedMessage.value = null
      submitError.value = null

      try {
        submitting.value = true
        const order = await api.createRestockOrder({
          budget: budget.value,
          items: recommendations.value.map(i => ({ item_sku: i.item_sku, quantity: i.quantity }))
        })
        submittedMessage.value = t('restocking.submitted', {
          orderNumber: order.order_number,
          days: order.lead_time_days
        })
      } catch (err) {
        submitError.value = t('restocking.submitFailed') + ' ' +
          (err.response?.data?.detail || err.message)
      } finally {
        submitting.value = false
      }
    }

    onMounted(loadForecasts)

    return {
      t,
      loading,
      error,
      budget,
      maxBudget,
      sliderStep,
      recommendations,
      allocated,
      remaining,
      orderLeadTime,
      submitting,
      submittedMessage,
      submitError,
      placeOrder,
      formatMoney,
      formatMoneyExact
    }
  }
}
</script>

<style scoped>
.budget-value {
  font-size: 1.5rem;
  font-weight: 700;
  color: #2563eb;
  letter-spacing: -0.025em;
}

.budget-control {
  padding: 0.25rem 0;
}

.budget-slider {
  width: 100%;
  height: 6px;
  border-radius: 3px;
  background: var(--surface-3);
  outline: none;
  -webkit-appearance: none;
  appearance: none;
  cursor: pointer;
}

.budget-slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  appearance: none;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #2563eb;
  border: 2px solid var(--surface);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.2);
  cursor: pointer;
}

.budget-slider::-moz-range-thumb {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #2563eb;
  border: 2px solid var(--surface);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.2);
  cursor: pointer;
}

.budget-slider:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 4px;
}

.budget-scale {
  display: flex;
  justify-content: space-between;
  margin-top: 0.625rem;
  font-size: 0.813rem;
  color: var(--text-muted);
}

.place-order-btn {
  background: #2563eb;
  color: #ffffff;
  border: none;
  border-radius: 6px;
  padding: 0.625rem 1.25rem;
  font-size: 0.938rem;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 0.2s ease;
}

.place-order-btn:hover:not(:disabled) {
  background: #1d4ed8;
}

.place-order-btn:disabled {
  background: var(--surface-4);
  cursor: not-allowed;
}

.success-banner {
  background: #ecfdf5;
  border: 1px solid #a7f3d0;
  color: #065f46;
  padding: 1rem;
  border-radius: 8px;
  margin-bottom: 1.25rem;
  font-size: 0.938rem;
  font-weight: 500;
}

.empty-state {
  text-align: center;
  padding: 2.5rem;
  color: var(--text-muted);
  font-size: 0.938rem;
}

.partial-tag {
  display: inline-block;
  margin-left: 0.5rem;
  padding: 0.125rem 0.5rem;
  border-radius: 4px;
  background: #fef3c7;
  color: #92400e;
  font-size: 0.688rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.025em;
}
</style>
