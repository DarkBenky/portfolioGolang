<template>
  <div class="tv-root">
    <v-row class="ma-0 fill-height">
      <!-- Left control panel -->
      <v-col cols="12" md="3" lg="2" class="pa-2 tv-panel">
        <!-- Ticker search -->
        <v-card class="mb-2" variant="outlined">
          <v-card-text class="pa-2">
            <v-text-field
              v-model="searchQuery"
              label="Ticker or ISIN"
              variant="outlined"
              density="compact"
              hide-details
              clearable
              prepend-inner-icon="mdi-magnify"
              @input="debouncedSearch"
              @click:clear="clearSearch"
            />
            <v-list
              v-if="searchResults.length > 0"
              density="compact"
              class="search-results mt-1"
            >
              <v-list-item
                v-for="result in searchResults"
                :key="result.ticker"
                @click="selectTicker(result)"
                class="px-2"
              >
                <v-list-item-title class="text-caption font-weight-bold">
                  {{ result.ticker }}
                </v-list-item-title>
                <v-list-item-subtitle class="text-caption">
                  {{ result.name }}
                </v-list-item-subtitle>
              </v-list-item>
            </v-list>
            <div v-if="activeTicker" class="mt-2 d-flex align-center gap-1 flex-wrap">
              <v-chip label color="primary" size="small">{{ activeTicker }}</v-chip>
              <span class="text-caption text-grey text-truncate" style="max-width: 120px;">
                {{ activeTickerName }}
              </span>
            </div>
          </v-card-text>
        </v-card>

        <!-- Watchlist: holdings and pinned symbols -->
        <v-card class="mb-2" variant="outlined">
          <v-card-text class="pa-2">
            <div class="ind-header d-flex align-center justify-space-between">
              <span>Watchlist</span>
              <v-icon size="x-small" class="mr-1" @click="loadWatchlist" title="Reload">mdi-refresh</v-icon>
            </div>
            <div v-if="activeTicker" class="d-flex align-center justify-space-between px-2 pb-1">
              <span class="text-caption text-grey">Active: {{ activeTicker }}</span>
              <v-btn
                v-if="!isPinned(activeTicker)"
                size="x-small"
                variant="text"
                density="compact"
                prepend-icon="mdi-pin-outline"
                @click="pinActive"
              >Pin</v-btn>
              <v-btn
                v-else
                size="x-small"
                variant="text"
                density="compact"
                color="primary"
                prepend-icon="mdi-pin"
                @click="unpinSymbol(activeTicker)"
              >Unpin</v-btn>
            </div>
            <div v-if="pinnedSymbols.length > 0" class="ind-header">Pinned</div>
            <v-list density="compact" class="pa-0">
              <v-list-item
                v-for="item in pinnedSymbols"
                :key="'p-' + item.symbol"
                class="px-2 py-0 watchlist-row"
                :class="{ 'watchlist-active': item.symbol === activeTicker }"
                @click="selectSymbol(item.symbol, item.name)"
              >
                <v-list-item-title class="text-caption font-weight-bold">{{ item.symbol }}</v-list-item-title>
                <v-list-item-subtitle class="text-caption text-truncate">{{ item.name }}</v-list-item-subtitle>
                <template #append>
                  <v-icon size="x-small" @click.stop="unpinSymbol(item.symbol)">mdi-pin</v-icon>
                </template>
              </v-list-item>
            </v-list>
            <div v-if="holdings.length > 0" class="ind-header">Holdings</div>
            <v-list density="compact" class="pa-0">
              <v-list-item
                v-for="holding in holdings"
                :key="'h-' + holding.ticker"
                class="px-2 py-0 watchlist-row"
                :class="{ 'watchlist-active': holding.ticker === activeTicker }"
                @click="selectSymbol(holding.ticker, holding.name)"
              >
                <v-list-item-title class="text-caption font-weight-bold">{{ holding.ticker }}</v-list-item-title>
                <v-list-item-subtitle class="text-caption text-truncate">{{ holding.name }}</v-list-item-subtitle>
                <template #append>
                  <v-icon size="x-small" @click.stop="pinSymbol(holding.ticker, holding.name)">mdi-pin-outline</v-icon>
                </template>
              </v-list-item>
            </v-list>
            <div v-if="holdings.length === 0 && pinnedSymbols.length === 0" class="text-caption text-grey px-2">
              No holdings or pinned symbols yet.
            </div>
          </v-card-text>
        </v-card>

        <!-- Interval selector -->
        <v-card class="mb-2" variant="outlined">
          <v-card-text class="pa-2">
            <div class="text-caption text-grey font-weight-medium mb-1">INTERVAL</div>
            <v-btn-toggle
              v-model="interval"
              mandatory
              density="compact"
              color="primary"
              class="d-flex flex-wrap"
              @update:model-value="onIntervalChange"
            >
              <v-btn value="1m" size="x-small">1m</v-btn>
              <v-btn value="5m" size="x-small">5m</v-btn>
              <v-btn value="15m" size="x-small">15m</v-btn>
              <v-btn value="1h" size="x-small">1h</v-btn>
              <v-btn value="1d" size="x-small">1d</v-btn>
            </v-btn-toggle>
          </v-card-text>
        </v-card>

        <!-- Indicators -->
        <v-card variant="outlined">
          <div class="ind-header">Indicators</div>
          <v-divider />
          <template v-for="(ind, idx) in indicatorDefs" :key="ind.id">
            <div class="ind-row">
              <span class="ind-swatch" :style="{ background: ind.color }"></span>
              <span class="ind-label">{{ ind.label }}</span>
              <div class="ind-controls">
                <input
                  v-if="enabledIndicators[ind.id]"
                  v-model.number="indicatorParams[ind.id].period"
                  type="number"
                  min="1"
                  class="period-input"
                  @change="() => onParamChange(ind.id)"
                  @input="() => onParamChange(ind.id)"
                />
                <v-switch
                  v-model="enabledIndicators[ind.id]"
                  density="compact"
                  hide-details
                  :color="ind.color"
                  @update:model-value="val => onIndicatorToggle(ind.id, val)"
                  class="ind-switch"
                />
              </div>
            </div>
            <v-divider v-if="idx < indicatorDefs.length - 1" />
          </template>
          <v-divider />
          <div class="ind-row">
            <span class="ind-swatch" style="background: #ffb300"></span>
            <span class="ind-label">Volume profile</span>
            <div class="ind-controls">
              <v-switch
                v-model="profileOn"
                density="compact"
                hide-details
                color="#ffb300"
                class="ind-switch"
                @update:model-value="applyVolumeProfile"
              />
            </div>
          </div>
        </v-card>
      </v-col>

      <!-- Chart area -->
      <v-col cols="12" md="9" lg="10" class="pa-0 tv-chart-col">
        <div v-if="activeTicker && chartData.length" class="tv-snapshot">
          <div class="snap-cell">
            <span class="snap-label">Last</span>
            <span class="snap-value">{{ formatPrice(lastClose) }}</span>
          </div>
          <div class="snap-cell">
            <span class="snap-label">Change</span>
            <span class="snap-value" :class="periodChange >= 0 ? 'text-success' : 'text-error'">
              {{ periodChange >= 0 ? '+' : '' }}{{ periodChange.toFixed(2) }}%
            </span>
          </div>
          <div class="snap-cell">
            <span class="snap-label">High</span>
            <span class="snap-value">{{ formatPrice(periodHigh) }}</span>
          </div>
          <div class="snap-cell">
            <span class="snap-label">Low</span>
            <span class="snap-value">{{ formatPrice(periodLow) }}</span>
          </div>
          <div class="snap-cell">
            <span class="snap-label">Avg volume</span>
            <span class="snap-value">{{ formatVolume(avgVolume) }}</span>
          </div>
          <div class="snap-cell">
            <span class="snap-label">Bars</span>
            <span class="snap-value">{{ chartData.length }}</span>
          </div>
        </div>
        <div
          v-if="!activeTicker"
          class="d-flex align-center justify-center text-grey tv-placeholder"
        >
          <div class="text-center">
            <v-icon size="64" color="grey-lighten-1">mdi-chart-candlestick</v-icon>
            <p class="mt-4 text-body-2">Search and select a ticker to view its chart</p>
          </div>
        </div>

        <div
          v-else-if="chartLoading"
          class="d-flex align-center justify-center tv-placeholder"
        >
          <v-progress-circular indeterminate color="primary" />
        </div>

        <v-alert v-else-if="chartError" type="error" class="ma-4">
          {{ chartError }}
        </v-alert>

        <CandleChart
          v-else-if="chartData.length > 0"
          ref="tradeChart"
          :data="chartData"
          :height="chartHeight"
          :show-volume="true"
          @chart-ready="onChartReady"
        />
      </v-col>
    </v-row>
  </div>
</template>

<script>
import { ref, reactive, computed, watch, onMounted, onUnmounted, nextTick } from 'vue'
import CandleChart from './candleChart.vue'
import { list, compute, volumeProfile } from './indicators.js'
import { API_BASE_URL } from '../config.js'

function getAuthToken() {
  const nameEQ = 'auth_token='
  const cookies = document.cookie.split(';')
  for (let cookie of cookies) {
    cookie = cookie.trim()
    if (cookie.indexOf(nameEQ) === 0) {
      return cookie.substring(nameEQ.length)
    }
  }
  return ''
}

export default {
  name: 'TradingViewer',
  components: { CandleChart },

  props: {
    focusTicker: { type: String, default: '' },
    focusNonce: { type: Number, default: 0 },
  },

  setup(props) {
    const searchQuery = ref('')
    const searchResults = ref([])
    const searchTimeout = ref(null)
    const activeTicker = ref('')
    const activeTickerName = ref('')
    const interval = ref('1d')
    const chartData = ref([])
    const chartLoading = ref(false)
    const chartError = ref('')
    const chartHeight = ref(600)
    const chartReady = ref(false)
    const tradeChart = ref(null)
    const profileOn = ref(false)
    const profileLines = []
    let chartRequest = 0

    const holdings = ref([])
    const pinnedSymbols = ref([])

    const indicatorDefs = list()

    const enabledIndicators = reactive(
      Object.fromEntries(indicatorDefs.map(d => [d.id, false]))
    )
    const indicatorParams = reactive(
      Object.fromEntries(indicatorDefs.map(d => [d.id, { ...d.defaultParams }]))
    )
    const activeSeries = {}

    function updateChartHeight() {
      chartHeight.value = Math.max(400, window.innerHeight - 100)
    }

    // Search
    function debouncedSearch() {
      clearTimeout(searchTimeout.value)
      searchTimeout.value = setTimeout(doSearch, 400)
    }

    async function doSearch() {
      if (!searchQuery.value || searchQuery.value.length < 2) {
        searchResults.value = []
        return
      }
      const q = searchQuery.value.trim()
      let type
      if (/^[A-Z]{2}[A-Z0-9]{9,10}$/i.test(q)) {
        type = 'isin'
      } else if (q.includes('.')) {
        type = 'ticker'
      } else {
        type = 'name'
      }
      try {
        const res = await fetch(
          `${API_BASE_URL}/api/search?identifier=${encodeURIComponent(q)}&search_type=${type}`,
          { headers: { 'Authorization': `Bearer ${getAuthToken()}` } }
        )
        searchResults.value = res.ok ? await res.json() : []
      } catch {
        searchResults.value = []
      }
    }

    function clearSearch() {
      searchQuery.value = ''
      searchResults.value = []
    }

    async function selectTicker(result) {
      activeTicker.value = result.ticker
      activeTickerName.value = result.name
      searchResults.value = []
      searchQuery.value = ''
      await loadChart()
    }

    async function loadWatchlist() {
      const token = getAuthToken()
      try {
        const res = await fetch(`${API_BASE_URL}/api/portfolio/holdings`, {
          headers: { 'Authorization': `Bearer ${token}` }
        })
        holdings.value = res.ok ? await res.json() : []
      } catch {
        holdings.value = []
      }
      await loadPins()
    }

    async function loadPins() {
      try {
        const res = await fetch(`${API_BASE_URL}/api/pins`, {
          headers: { 'Authorization': `Bearer ${getAuthToken()}` }
        })
        pinnedSymbols.value = res.ok ? await res.json() : []
      } catch {
        pinnedSymbols.value = []
      }
    }

    function isPinned(symbol) {
      return pinnedSymbols.value.some(p => p.symbol === symbol)
    }

    async function pinSymbol(symbol, name) {
      if (!symbol) return
      try {
        await fetch(`${API_BASE_URL}/api/pins`, {
          method: 'POST',
          headers: {
            'Authorization': `Bearer ${getAuthToken()}`,
            'Content-Type': 'application/json'
          },
          body: JSON.stringify({ symbol, name: name || '' })
        })
        await loadPins()
      } catch {
        // ignore, the list stays unchanged
      }
    }

    async function unpinSymbol(symbol) {
      if (!symbol) return
      try {
        await fetch(`${API_BASE_URL}/api/pins?symbol=${encodeURIComponent(symbol)}`, {
          method: 'DELETE',
          headers: { 'Authorization': `Bearer ${getAuthToken()}` }
        })
        await loadPins()
      } catch {
        // ignore, the list stays unchanged
      }
    }

    function pinActive() {
      pinSymbol(activeTicker.value, activeTickerName.value)
    }

    async function selectSymbol(symbol, name) {
      activeTicker.value = symbol
      activeTickerName.value = name || ''
      await loadChart()
    }

    async function loadChart() {
      if (!activeTicker.value) return
      const requestId = ++chartRequest
      chartLoading.value = true
      chartError.value = ''
      chartData.value = []
      chartReady.value = false
      profileLines.length = 0
      Object.keys(activeSeries).forEach(id => delete activeSeries[id])

      try {
        const res = await fetch(
          `${API_BASE_URL}/api/get_price?ticker=${encodeURIComponent(activeTicker.value)}&last_updates_unix_timestamp=0&interval=${interval.value}`,
          { headers: { 'Authorization': `Bearer ${getAuthToken()}` } }
        )
        if (!res.ok) throw new Error(`HTTP ${res.status}`)
        const data = await res.json()
        if (requestId !== chartRequest) return
        chartData.value = data || []
        if (chartData.value.length === 0) {
          chartError.value = 'No data available for this ticker.'
        }
      } catch (e) {
        if (requestId === chartRequest) chartError.value = e.message || 'Failed to load chart data'
      } finally {
        if (requestId === chartRequest) chartLoading.value = false
      }
    }

    function onIntervalChange() {
      if (activeTicker.value) loadChart()
    }

    const lastClose = computed(() => {
      const last = chartData.value[chartData.value.length - 1]
      return last ? Number(last.close) : 0
    })
    const firstClose = computed(() => {
      const first = chartData.value[0]
      return first ? Number(first.close) : 0
    })
    const periodChange = computed(() => (firstClose.value > 0
      ? (lastClose.value - firstClose.value) / firstClose.value * 100
      : 0))
    const periodHigh = computed(() => chartData.value.reduce((high, bar) => Math.max(high, Number(bar.high) || 0), 0))
    const periodLow = computed(() => chartData.value.reduce((low, bar) => Math.min(low, Number(bar.low) || Infinity), Infinity))
    const avgVolume = computed(() => {
      if (!chartData.value.length) return 0
      const total = chartData.value.reduce((sum, bar) => sum + (Number(bar.volume) || 0), 0)
      return Math.round(total / chartData.value.length)
    })
    const formatPrice = (value) => (Number.isFinite(value) ? Number(value).toFixed(2) : '-')
    const formatVolume = (value) => {
      if (!Number.isFinite(value)) return '-'
      if (value >= 1e9) return (value / 1e9).toFixed(2) + 'B'
      if (value >= 1e6) return (value / 1e6).toFixed(2) + 'M'
      if (value >= 1e3) return (value / 1e3).toFixed(1) + 'K'
      return String(value)
    }

    function onChartReady() {
      chartReady.value = true
      nextTick(() => {
        applyAllEnabledIndicators()
        if (profileOn.value) applyVolumeProfile(true)
      })
    }

    function clearProfileLines() {
      const series = tradeChart.value?.getCandleSeries?.()
      if (!series) return
      for (const line of profileLines) series.removePriceLine(line)
      profileLines.length = 0
    }

    function applyVolumeProfile(enabled) {
      clearProfileLines()
      if (!enabled || !tradeChart.value || !chartData.value.length) return
      const profile = volumeProfile(buildCandles())
      const series = tradeChart.value.getCandleSeries?.()
      if (!profile || !series) return
      const line = (price, color, title) => profileLines.push(series.createPriceLine({
        price,
        color,
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: true,
        title,
      }))
      line(profile.poc, '#ffb300', 'POC')
      line(profile.vah, '#8d6e63', 'VAH')
      line(profile.val, '#8d6e63', 'VAL')
    }

    function applyAllEnabledIndicators() {
      for (const id of Object.keys(enabledIndicators)) {
        if (enabledIndicators[id]) applyIndicator(id)
      }
    }

    function buildCandles() {
      return chartData.value.map(d => ({
        time: d.timestamp,
        open: d.open,
        high: d.high,
        low: d.low,
        close: d.close,
        volume: d.volume
      }))
    }

    function applyIndicator(id) {
      if (!tradeChart.value || !chartData.value.length) return
      let data
      try {
        data = compute(id, buildCandles(), indicatorParams[id])
      } catch {
        return
      }
      if (!data || data.length === 0) return

      removeIndicatorSeries(id)

      const def = indicatorDefs.find(d => d.id === id)
      const series = tradeChart.value.addLineSeries({
        color: def.color,
        lineWidth: 1.5,
        priceLineVisible: false,
        lastValueVisible: true,
        title: id,
        crosshairMarkerVisible: false
      })
      if (series) {
        series.setData(data)
        activeSeries[id] = series
      }
    }

    function removeIndicatorSeries(id) {
      if (activeSeries[id] && tradeChart.value) {
        tradeChart.value.removeSeries(activeSeries[id])
        delete activeSeries[id]
      }
    }

    function onIndicatorToggle(id, val) {
      if (val) {
        nextTick(() => applyIndicator(id))
      } else {
        removeIndicatorSeries(id)
      }
    }

    function onParamChange(id) {
      if (enabledIndicators[id]) nextTick(() => applyIndicator(id))
    }

    watch(chartData, () => {
      nextTick(() => {
        if (chartReady.value) applyAllEnabledIndicators()
      })
    })

    // A click on a ticker elsewhere in the app opens it here.
    function applyFocus() {
      if (!props.focusTicker) return
      selectSymbol(props.focusTicker, '')
    }

    watch(() => props.focusNonce, () => applyFocus())

    onMounted(() => {
      updateChartHeight()
      window.addEventListener('resize', updateChartHeight)
      loadWatchlist().then(applyFocus)
    })

    onUnmounted(() => {
      window.removeEventListener('resize', updateChartHeight)
    })

    return {
      searchQuery,
      searchResults,
      activeTicker,
      activeTickerName,
      interval,
      chartData,
      chartLoading,
      chartError,
      chartHeight,
      tradeChart,
      profileOn,
      lastClose,
      periodChange,
      periodHigh,
      periodLow,
      avgVolume,
      formatPrice,
      formatVolume,
      applyVolumeProfile,
      indicatorDefs,
      enabledIndicators,
      indicatorParams,
      debouncedSearch,
      clearSearch,
      selectTicker,
      onIntervalChange,
      onChartReady,
      onIndicatorToggle,
      onParamChange,
      holdings,
      pinnedSymbols,
      loadWatchlist,
      isPinned,
      pinSymbol,
      unpinSymbol,
      pinActive,
      selectSymbol
    }
  }
}
</script>

<style scoped>
.tv-root {
  height: calc(100vh - 100px);
  overflow: hidden;
}

.tv-snapshot {
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
  padding: 8px 14px;
  border-bottom: 1px solid rgba(var(--v-border-color), 0.12);
}

.snap-cell {
  display: flex;
  flex-direction: column;
}

.snap-label {
  font-size: 10px;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: rgba(var(--v-theme-on-surface), 0.55);
}

.snap-value {
  font-size: 13px;
  font-weight: 600;
}

@media (max-width: 959px) {
  .tv-root {
    height: auto;
    overflow: visible;
  }

  .tv-panel {
    height: auto;
    max-height: none;
  }

  .tv-chart-col {
    height: 62vh;
  }
}

.tv-panel {
  overflow-y: auto;
  height: 100%;
}

.tv-chart-col {
  height: 100%;
}

.tv-placeholder {
  height: 100%;
  min-height: 400px;
}

.search-results {
  max-height: 200px;
  overflow-y: auto;
  border: 1px solid rgba(var(--v-border-color), 0.12);
  border-radius: 4px;
  background-color: rgb(var(--v-theme-surface));
}

.search-results .v-list-item {
  border-bottom: 1px solid rgba(var(--v-border-color), 0.08);
  cursor: pointer;
}

.search-results .v-list-item:last-child {
  border-bottom: none;
}

.search-results .v-list-item:hover {
  background-color: rgba(var(--v-theme-primary), 0.08);
}

.watchlist-row {
  cursor: pointer;
  min-height: 32px;
}

.watchlist-row:hover {
  background-color: rgba(var(--v-theme-primary), 0.08);
}

.watchlist-active {
  background-color: rgba(var(--v-theme-primary), 0.16);
}

.ind-header {
  font-size: 0.75rem;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: rgba(var(--v-theme-on-surface), 0.6);
  padding: 8px 10px 6px;
}

.ind-row {
  display: flex;
  align-items: center;
  padding: 4px 10px;
  gap: 8px;
  min-height: 44px;
}

.ind-swatch {
  width: 8px;
  height: 8px;
  border-radius: 2px;
  flex-shrink: 0;
}

.ind-label {
  font-size: 0.85rem;
  flex-grow: 1;
  color: rgba(var(--v-theme-on-surface), 0.87);
}

.ind-controls {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.period-input {
  width: 44px;
  background: rgba(var(--v-theme-on-surface), 0.06);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.18);
  border-radius: 4px;
  color: rgba(var(--v-theme-on-surface), 0.87);
  font-size: 0.8rem;
  text-align: center;
  padding: 3px 4px;
  outline: none;
  -moz-appearance: textfield;
}

.period-input::-webkit-inner-spin-button,
.period-input::-webkit-outer-spin-button {
  -webkit-appearance: none;
}

.period-input:focus {
  border-color: rgba(var(--v-theme-primary), 0.7);
  background: rgba(var(--v-theme-primary), 0.08);
}

.ind-switch {
  margin: 0;
  padding: 0;
}
</style>
