<script setup>
/** 唯讀分享頁：不用登入，看各空間的效果圖、前後對照、尺寸、風格參考、家具清單與環景。 */
import { ref, computed, watch, defineAsyncComponent, onMounted, onBeforeUnmount } from 'vue'
import { useRoute } from 'vue-router'
import { Icon } from '@iconify/vue'
import { apiUrl } from '@/config/api'
import sceneBg from '@/assets/figma/room-bg.webp'

const PanoramaViewer = defineAsyncComponent(() => import('@/components/PanoramaViewer.vue'))

const route = useRoute()
const data = ref(null)
const error = ref('')
const activeIdx = ref(0)
const zoomed = ref(false)
const copied = ref(false)
const split = ref(50)   // 前後對照分隔線 %
const active = computed(() => data.value?.spaces[activeIdx.value] || null)
const kind = ref('render')   // render | compare | plan | cad
const planSvgUrl = computed(() =>
  data.value?.plan_svg ? `data:image/svg+xml;charset=utf-8,${encodeURIComponent(data.value.plan_svg)}` : '')
const kinds = computed(() => !active.value ? [] : [
  { key: 'render', label: '效果圖', icon: 'mdi:image-outline', url: active.value.image_url },
  { key: 'compare', label: '前後對照', icon: 'mdi:compare-horizontal', url: active.value.source_photo_url && active.value.image_url },
  { key: 'plan', label: '配置圖', icon: 'mdi:sofa-outline', url: active.value.floor_plan_url },
  { key: 'cad', label: '整層平面', icon: 'mdi:floor-plan', url: planSvgUrl.value },
].filter(k => k.url))
const shown = computed(() => kinds.value.find(k => k.key === kind.value) || kinds.value[0] || null)
const isPlan = computed(() => shown.value && ['plan', 'cad'].includes(shown.value.key))
const zoomUrl = computed(() => (shown.value?.key === 'compare' ? active.value.image_url : shown.value?.url))
const styles = computed(() => [...new Set((data.value?.spaces || []).map(s => s.style).filter(Boolean))])

const area = s => (s?.dims?.w && s?.dims?.d ? s.dims.w * s.dims.d : 0)
const fmtArea = m2 => `${m2.toFixed(1)} m²（約 ${(m2 / 3.3058).toFixed(1)} 坪）`
const budget = s => (s?.furniture || []).reduce((n, f) => n + (f.price || 0), 0)
const totalArea = computed(() => (data.value?.spaces || []).reduce((n, s) => n + area(s), 0))
const totalBudget = computed(() => (data.value?.spaces || []).reduce((n, s) => n + budget(s), 0))
const nt = n => `NT$ ${Math.round(n).toLocaleString()}`
// IKEA 全名後面帶顏色、尺寸，卡片只留第一段
const shortName = (name = '') => name.split(/[,，]/)[0].trim()

function pick(i) {
  activeIdx.value = i
  kind.value = 'render'
  split.value = 50
}

// 同一個頁面換 token（瀏覽器上一頁／下一頁）時要重新載入
watch(() => route.params.token, async token => {
  data.value = null
  error.value = ''
  pick(0)
  try {
    const res = await fetch(apiUrl(`/api/shared/${encodeURIComponent(token)}`))
    if (!res.ok) throw new Error(res.status)
    const body = await res.json()
    if (token === route.params.token) data.value = body
  } catch (e) {
    error.value = e.message === '404' ? '這個分享連結已失效' : '無法載入設計'
  }
}, { immediate: true })

async function shareThis() {
  const url = location.href
  if (navigator.share) {
    try { await navigator.share({ title: data.value?.title, url }) } catch { /* 使用者取消 */ }
    return
  }
  try {
    await navigator.clipboard.writeText(url)
    copied.value = true
    setTimeout(() => { copied.value = false }, 1500)
  } catch { /* 不能複製就算了，網址列還在 */ }
}

const onEsc = e => { if (e.key === 'Escape') zoomed.value = false }
onMounted(() => window.addEventListener('keydown', onEsc))
onBeforeUnmount(() => window.removeEventListener('keydown', onEsc))
</script>

<template>
  <div class="db-scene" :style="{ '--db-scene-image': `url(${sceneBg})` }">
    <div class="db-card shared">
      <header class="head">
        <div class="head-text">
          <p class="eyebrow"><Icon icon="mdi:home-outline" aria-hidden="true" /> DesignBridge 室內設計分享</p>
          <h1 class="title">{{ data?.title || 'DesignBridge' }}</h1>
        </div>
        <div class="head-actions">
          <button v-if="data" type="button" class="db-btn db-btn--ghost db-btn--sm" @click="shareThis">
            <Icon :icon="copied ? 'mdi:check' : 'mdi:share-variant-outline'" aria-hidden="true" />{{ copied ? '已複製' : '分享' }}
          </button>
          <router-link to="/" class="db-btn db-btn--sm"><Icon icon="mdi:creation-outline" aria-hidden="true" />我也要設計</router-link>
        </div>
      </header>

      <dl v-if="data?.spaces.length" class="stats">
        <div><dt>空間</dt><dd>{{ data.spaces.length }}</dd></div>
        <div v-if="totalArea"><dt>總面積</dt><dd>{{ (totalArea / 3.3058).toFixed(1) }}<small> 坪</small></dd></div>
        <div v-if="totalBudget"><dt>家具預算</dt><dd><small>NT$ </small>{{ totalBudget.toLocaleString() }}</dd></div>
        <div v-if="styles.length" class="stat-styles"><dt>風格</dt><dd>{{ styles.join('・') }}</dd></div>
      </dl>

      <div v-if="error" class="state">
        <span class="state-ico" aria-hidden="true"><Icon icon="mdi:link-variant-off" /></span>
        <p class="state-title">{{ error }}</p>
        <p class="hint">請向分享者索取新的連結。</p>
      </div>
      <div v-else-if="!data" aria-busy="true">
        <div class="sk sk-tabs"></div>
        <div class="sk sk-img"></div>
      </div>
      <div v-else-if="!data.spaces.length" class="state">
        <span class="state-ico" aria-hidden="true"><Icon icon="mdi:image-off-outline" /></span>
        <p class="state-title">這個設計還沒有完成的圖</p>
      </div>

      <template v-else>
        <nav v-if="data.spaces.length > 1" class="tabs" aria-label="空間">
          <button
            v-for="(s, i) in data.spaces" :key="i" type="button"
            :class="['tab', { on: i === activeIdx }]" :aria-pressed="i === activeIdx" @click="pick(i)"
          >
            <img v-if="s.image_url" :src="s.image_url" alt="" class="tab-thumb" loading="lazy" />
            <span class="tab-name">{{ s.name || `空間 ${i + 1}` }}</span>
          </button>
        </nav>

        <figure class="stage">
          <template v-if="shown?.key === 'compare'">
            <div class="compare">
              <img :src="active.image_url" :alt="`${active.name} 改造後`" class="main-img" draggable="false" />
              <img
                :src="active.source_photo_url" :alt="`${active.name} 改造前`" class="before" draggable="false"
                :style="{ clipPath: `inset(0 ${100 - split}% 0 0)` }"
              />
              <span class="divider" :style="{ left: split + '%' }" aria-hidden="true">
                <span class="knob"><Icon icon="mdi:arrow-left-right" /></span>
              </span>
              <span class="tag tag-l" aria-hidden="true">改造前</span>
              <span class="tag tag-r" aria-hidden="true">改造後</span>
              <input v-model.number="split" type="range" min="0" max="100" class="split" aria-label="改造前後比較" />
            </div>
          </template>
          <img
            v-else-if="shown" :src="shown.url" :alt="`${active.name} ${shown.label}`"
            :class="['main-img', { plan: isPlan }]" @click="zoomed = true"
          />
          <div v-else class="no-img"><Icon icon="mdi:image-off-outline" aria-hidden="true" /> 沒有圖片</div>
          <div v-if="kinds.length > 1" class="kinds" role="group" aria-label="圖片類型">
            <button
              v-for="k in kinds" :key="k.key" type="button" :class="['kind', { on: k.key === shown?.key }]"
              :aria-pressed="k.key === shown?.key" @click="kind = k.key"
            ><Icon :icon="k.icon" aria-hidden="true" /> {{ k.label }}</button>
          </div>
          <button v-if="shown" type="button" class="zoom-btn" aria-label="放大檢視" @click="zoomed = true">
            <Icon icon="mdi:arrow-expand" aria-hidden="true" />
          </button>
        </figure>

        <div class="detail">
          <section class="info">
            <div class="info-head">
              <h2 class="space-name">{{ active.name }}</h2>
              <span v-if="active.style" class="chip"><Icon icon="mdi:palette-outline" aria-hidden="true" /> {{ active.style }}</span>
            </div>
            <ul class="facts">
              <li v-if="area(active)">
                <Icon icon="mdi:ruler-square" aria-hidden="true" />
                <span>{{ active.dims.w }} × {{ active.dims.d }} m・{{ fmtArea(area(active)) }}</span>
              </li>
              <li v-if="active.furniture?.length">
                <Icon icon="mdi:sofa-single-outline" aria-hidden="true" />
                <span>{{ active.furniture.length }} 件家具・預算 {{ nt(budget(active)) }}</span>
              </li>
            </ul>
            <blockquote v-if="active.prompt" class="prompt">
              <Icon icon="mdi:format-quote-open" class="quote-ico" aria-hidden="true" />
              {{ active.prompt }}
            </blockquote>
          </section>

          <figure v-if="active.style_ref_url" class="ref">
            <img :src="active.style_ref_url" alt="風格參考圖" loading="lazy" />
            <figcaption><Icon icon="mdi:image-filter-vintage" aria-hidden="true" /> 風格參考</figcaption>
          </figure>
        </div>

        <section v-if="active.furniture?.length" class="furn">
          <div class="sec-head">
            <h3><Icon icon="mdi:sofa-outline" aria-hidden="true" /> 家具清單</h3>
            <p class="furn-total">合計 <strong>{{ nt(budget(active)) }}</strong></p>
          </div>
          <ul class="furn-grid">
            <li v-for="(f, i) in active.furniture" :key="i" class="furn-card">
              <component
                :is="f.url ? 'a' : 'div'" :href="f.url || undefined" target="_blank" rel="noopener"
                class="furn-link"
              >
                <span class="furn-img">
                  <img v-if="f.image_url" :src="f.image_url" alt="" loading="lazy" />
                  <Icon v-else icon="mdi:sofa-outline" aria-hidden="true" />
                  <span v-if="f.used" class="used">二手</span>
                </span>
                <span class="furn-label">{{ f.label }}</span>
                <span class="furn-name" :title="f.name">{{ f.image_url ? shortName(f.name) : 'AI 估價' }}</span>
                <span class="furn-price">{{ nt(f.price) }}<Icon v-if="f.url" icon="mdi:open-in-new" aria-hidden="true" /></span>
              </component>
            </li>
          </ul>
        </section>

        <section v-if="active.pano_url" class="pano">
          <div class="sec-head"><h3><Icon icon="mdi:panorama-variant-outline" aria-hidden="true" /> 360° 環景</h3></div>
          <PanoramaViewer :key="active.pano_url" :image-url="active.pano_url" />
        </section>

        <footer class="cta">
          <p>這份設計由 DesignBridge AI 生成：上傳平面圖或房間照片，就能得到效果圖、家具清單與預算。</p>
          <router-link to="/" class="db-btn"><Icon icon="mdi:creation-outline" aria-hidden="true" />我也要設計</router-link>
        </footer>
      </template>
    </div>

    <div v-if="zoomed && zoomUrl" class="lightbox" role="dialog" aria-label="放大檢視" @click="zoomed = false">
      <img :src="zoomUrl" alt="" :class="{ plan: isPlan }" />
      <button type="button" class="lightbox-x" aria-label="關閉"><Icon icon="mdi:close" aria-hidden="true" /></button>
    </div>
  </div>
</template>

<style scoped>
.shared { margin: 1.25rem auto 3rem; padding: 1.75rem 1.75rem 2.5rem; max-width: 1080px; }
.head { display: flex; align-items: flex-end; justify-content: space-between; gap: 1rem; flex-wrap: wrap; margin-bottom: 1.1rem; }
.head-text { min-width: 0; }
.eyebrow { margin: 0 0 0.3rem; display: flex; align-items: center; gap: 0.3rem; font-size: 0.78rem; letter-spacing: 0.06em; color: var(--db-accent-ink); }
.title { margin: 0; font-family: var(--db-font-display); font-style: italic; font-weight: 500; font-size: clamp(1.5rem, 3vw, 2.2rem); color: var(--db-text); line-height: 1.25; text-wrap: balance; }
.head-actions { display: flex; gap: 0.5rem; flex: none; }
.head-actions .db-btn { text-decoration: none; }

/* 整份設計的摘要數字 */
.stats {
  display: flex; flex-wrap: wrap; margin: 0 0 1.4rem; padding: 0.9rem 0;
  border-top: 1px solid var(--db-line); border-bottom: 1px solid var(--db-line);
}
.stats > div { padding: 0 1.4rem; border-left: 1px solid var(--db-line); }
.stats > div:first-child { padding-left: 0; border-left: 0; }
.stats dt { font-size: 0.75rem; letter-spacing: 0.08em; color: var(--db-text-soft); }
.stats dd { margin: 0.15rem 0 0; font-family: var(--db-font-num); font-size: 1.35rem; font-weight: 600; color: var(--db-text); }
.stats small { font-size: 0.8rem; font-weight: 500; color: var(--db-text-soft); }
.stat-styles dd { font-family: var(--db-font-display); font-style: italic; font-weight: 500; font-size: 1.15rem; }

.hint { margin: 0; color: var(--db-text-soft); font-size: 0.9rem; }
.state { display: flex; flex-direction: column; align-items: center; gap: 0.4rem; padding: 3.5rem 0; text-align: center; }
.state-ico {
  display: grid; place-items: center; width: 68px; height: 68px; margin-bottom: 0.4rem; border-radius: 50%;
  background: var(--db-chip-soft); color: var(--db-accent-ink); font-size: 2rem;
}
.state-title { margin: 0; font-family: var(--db-font-display); font-style: italic; font-size: 1.15rem; color: var(--db-text); }

.sk {
  border-radius: var(--db-radius-chip);
  background: linear-gradient(90deg, #f1efea, #f8f6f2, #f1efea); background-size: 200% 100%;
  animation: sh 1.2s infinite;
}
.sk-tabs { height: 72px; width: 60%; margin-bottom: 1rem; }
.sk-img { aspect-ratio: 16 / 9; }
@keyframes sh { to { background-position: -200% 0; } }

/* 空間切換：縮圖卡，一眼看出每個房間長什麼樣 */
.tabs { display: flex; gap: 0.6rem; margin-bottom: 1rem; overflow-x: auto; padding-bottom: 0.2rem; scrollbar-width: thin; }
.tab {
  flex: none; display: flex; flex-direction: column; gap: 0.3rem; width: 116px; padding: 4px;
  border: 1.5px solid transparent; border-radius: var(--db-radius-chip);
  background: none; color: var(--db-text-soft); font: inherit; font-size: 0.85rem; cursor: pointer; text-align: left;
  transition: border-color 0.16s, color 0.16s;
}
.tab:hover { color: var(--db-text); border-color: var(--db-line-strong); }
.tab.on { border-color: var(--db-ink); color: var(--db-text); font-weight: 600; }
.tab:focus-visible { outline: 3px solid var(--db-accent-ink); outline-offset: 2px; }
.tab-thumb { width: 100%; aspect-ratio: 4 / 3; border-radius: calc(var(--db-radius-chip) - 4px); object-fit: cover; background: var(--db-chip-soft); }
.tab-name { padding: 0 0.2rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.stage { position: relative; margin: 0 0 1.5rem; border-radius: var(--db-radius-card); overflow: hidden; background: var(--db-chip-soft); box-shadow: var(--db-shadow-soft); }
.main-img { width: 100%; display: block; cursor: zoom-in; }
/* 平面圖多半是透明底、比例不一：白底、限高、完整顯示 */
.main-img.plan { background: #fff; aspect-ratio: 4 / 3; max-height: 70vh; object-fit: contain; padding: 1rem; box-sizing: border-box; }
.lightbox img.plan { background: #fff; }
.kinds {
  position: absolute; left: 12px; top: 12px; display: flex; flex-wrap: wrap; gap: 2px; padding: 3px;
  border-radius: var(--db-radius-pill); background: rgba(255, 255, 255, 0.94); box-shadow: 0 1px 4px rgba(0, 0, 0, 0.15);
}
.kind {
  display: inline-flex; align-items: center; gap: 0.25rem; padding: 0.35rem 0.85rem; border: 0;
  border-radius: var(--db-radius-pill); background: none; color: var(--db-text); font: inherit; font-size: 0.82rem; cursor: pointer;
}
.kind.on { background: var(--db-ink); color: #fff; }
.kind:focus-visible { outline: 2px solid var(--db-accent-ink); outline-offset: 1px; }
.no-img { display: flex; align-items: center; justify-content: center; gap: 0.4rem; aspect-ratio: 4 / 3; color: var(--db-placeholder); }
.zoom-btn {
  position: absolute; right: 12px; top: 12px; display: grid; place-items: center; width: 44px; height: 44px;
  border: 0; border-radius: 50%; background: rgba(255, 255, 255, 0.92); color: var(--db-text);
  font-size: 1.2rem; cursor: pointer; box-shadow: 0 1px 4px rgba(0, 0, 0, 0.15); z-index: 2;
}
.zoom-btn:hover { background: #fff; }

/* 前後對照：效果圖定尺寸，原照疊在上面裁左半；原生 range 蓋滿整張圖負責拖曳與鍵盤 */
.compare { position: relative; user-select: none; }
.compare .main-img { cursor: default; }
.before { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; pointer-events: none; }
.divider { position: absolute; top: 0; bottom: 0; width: 2px; margin-left: -1px; background: #fff; box-shadow: 0 0 12px rgba(0, 0, 0, 0.35); pointer-events: none; }
.knob {
  position: absolute; top: 50%; left: 50%; display: grid; place-items: center; width: 44px; height: 44px;
  transform: translate(-50%, -50%); border-radius: 50%; background: #fff; color: var(--db-text); font-size: 1.3rem;
  box-shadow: 0 4px 14px rgba(20, 18, 14, 0.35);
}
.split { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: ew-resize; touch-action: pan-y; }
.compare:has(.split:focus-visible) .knob { outline: 3px solid var(--db-accent-ink); outline-offset: 3px; }
.tag {
  position: absolute; bottom: 1rem; padding: 0.3rem 0.9rem; border-radius: var(--db-radius-pill);
  background: rgba(20, 18, 14, 0.62); color: #fff; font-family: var(--db-font-display); font-size: 0.9rem;
  backdrop-filter: blur(6px); pointer-events: none;
}
.tag-l { left: 1rem; }
.tag-r { right: 1rem; }

.detail { display: grid; grid-template-columns: 1fr auto; gap: 1.5rem; align-items: start; }
.info { min-width: 0; }
.info-head { display: flex; flex-wrap: wrap; align-items: center; gap: 0.5rem 0.75rem; }
.space-name { margin: 0; font-family: var(--db-font-display); font-style: italic; font-weight: 500; font-size: 1.5rem; color: var(--db-text); }
.chip {
  display: inline-flex; align-items: center; gap: 0.25rem; padding: 0.15rem 0.7rem;
  border-radius: var(--db-radius-pill); background: var(--db-chip); color: var(--db-accent-ink); font-size: 0.8rem;
}
.facts { display: flex; flex-wrap: wrap; gap: 0.3rem 1.25rem; margin: 0.6rem 0 0; padding: 0; list-style: none; font-size: 0.9rem; color: var(--db-text-soft); }
.facts li { display: inline-flex; align-items: center; gap: 0.35rem; }
.facts li > svg { color: var(--db-accent-ink); font-size: 1.05rem; }
.prompt {
  position: relative; margin: 0.9rem 0 0; padding: 0.9rem 1.1rem 0.9rem 2.6rem;
  border-left: 3px solid var(--db-accent); border-radius: 0 var(--db-radius-chip) var(--db-radius-chip) 0;
  background: var(--db-chip-soft); line-height: 1.75; color: var(--db-text); font-size: 0.95rem;
}
.quote-ico { position: absolute; left: 0.75rem; top: 0.85rem; font-size: 1.3rem; color: var(--db-accent-deep); }
.ref { margin: 0; width: 200px; }
.ref img { display: block; width: 100%; aspect-ratio: 4 / 3; object-fit: cover; border-radius: var(--db-radius-chip); box-shadow: var(--db-shadow-soft); }
.ref figcaption { display: flex; align-items: center; gap: 0.3rem; margin-top: 0.4rem; font-size: 0.8rem; color: var(--db-text-soft); }

.sec-head { display: flex; align-items: baseline; justify-content: space-between; gap: 1rem; margin: 0 0 0.8rem; }
.sec-head h3 { display: flex; align-items: center; gap: 0.35rem; margin: 0; font-size: 1.05rem; font-weight: 600; color: var(--db-text); }

.furn { margin-top: 2rem; }
.furn-total { margin: 0; font-size: 0.9rem; color: var(--db-text-soft); }
.furn-total strong { font-family: var(--db-font-num); font-size: 1.15rem; color: var(--db-text); }
.furn-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 0.9rem; margin: 0; padding: 0; list-style: none; }
.furn-link {
  display: flex; flex-direction: column; gap: 0.15rem; height: 100%; padding: 0.6rem; box-sizing: border-box;
  border: 1px solid var(--db-line); border-radius: var(--db-radius-chip); background: #fff;
  color: inherit; text-decoration: none; transition: border-color 0.16s, box-shadow 0.16s;
}
a.furn-link:hover { border-color: var(--db-line-strong); box-shadow: var(--db-shadow-soft); }
a.furn-link:focus-visible { outline: 3px solid var(--db-accent-ink); outline-offset: 2px; }
.furn-img {
  position: relative; display: grid; place-items: center; aspect-ratio: 1; margin-bottom: 0.4rem;
  border-radius: calc(var(--db-radius-chip) - 4px); background: #f6f5f2; color: var(--db-placeholder); font-size: 2rem; overflow: hidden;
}
.furn-img img { width: 100%; height: 100%; object-fit: contain; mix-blend-mode: multiply; }
.used { position: absolute; top: 6px; left: 6px; padding: 0.05rem 0.5rem; border-radius: var(--db-radius-pill); background: var(--db-ink); color: #fff; font-size: 0.72rem; }
.furn-label { font-size: 0.75rem; color: var(--db-accent-ink); }
.furn-name { font-size: 0.88rem; color: var(--db-text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.furn-price { display: flex; align-items: center; gap: 0.3rem; margin-top: auto; padding-top: 0.3rem; font-family: var(--db-font-num); font-weight: 600; color: var(--db-text); }
.furn-price svg { font-size: 0.85rem; color: var(--db-text-soft); }

.pano { margin-top: 2rem; }

.cta {
  display: flex; align-items: center; justify-content: space-between; gap: 1rem; flex-wrap: wrap;
  margin-top: 2.5rem; padding: 1.25rem 1.5rem; border-radius: var(--db-radius-chip); background: var(--db-chip-soft);
}
.cta p { margin: 0; flex: 1 1 18rem; line-height: 1.7; color: var(--db-text-soft); font-size: 0.92rem; }
.cta .db-btn { text-decoration: none; }

.lightbox {
  position: fixed; inset: 0; z-index: 60; display: grid; place-items: center; padding: 1rem;
  background: rgba(0, 0, 0, 0.88); cursor: zoom-out;
}
.lightbox img { max-width: 100%; max-height: 100%; object-fit: contain; }
.lightbox-x {
  position: absolute; top: 12px; right: 12px; display: grid; place-items: center; width: 44px; height: 44px;
  border: 0; border-radius: 50%; background: rgba(255, 255, 255, 0.15); color: #fff; font-size: 1.4rem; cursor: pointer;
}

@media (prefers-reduced-motion: reduce) { .sk { animation: none; } }
@media (max-width: 720px) {
  .detail { grid-template-columns: 1fr; }
  .ref { width: 100%; max-width: 280px; }
}
@media (max-width: 560px) {
  .shared { margin-top: 0.75rem; padding: 1.1rem 1rem 1.75rem; }
  .head { align-items: stretch; }
  .head-actions { width: 100%; }
  .head-actions .db-btn { flex: 1; }
  .stats > div { padding: 0 0.9rem; }
  .stats dd { font-size: 1.1rem; }
  .stat-styles { flex-basis: 100%; padding: 0.6rem 0 0 !important; border-left: 0 !important; }
  .tabs { margin: 0 -1rem 0.85rem; padding: 0 1rem 0.2rem; scrollbar-width: none; }
  .tabs::-webkit-scrollbar { display: none; }
  .tab { width: 92px; }
  .stage { margin-left: -1rem; margin-right: -1rem; border-radius: 0; }
  .kind { padding: 0.45rem 0.7rem; }
  .prompt { font-size: 0.9rem; }
  .furn-grid { grid-template-columns: repeat(2, 1fr); gap: 0.6rem; }
}
</style>
