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
const active = computed(() => data.value?.spaces[activeIdx.value] || null)
const kind = ref('render')   // render | plan | cad
const planSvgUrl = computed(() =>
  data.value?.plan_svg ? `data:image/svg+xml;charset=utf-8,${encodeURIComponent(data.value.plan_svg)}` : '')
const kinds = computed(() => !active.value ? [] : [
  { key: 'render', label: '渲染', icon: 'mdi:image-outline', url: active.value.image_url },
  { key: 'plan', label: '配置圖', icon: 'mdi:sofa-outline', url: active.value.floor_plan_url },
  { key: 'cad', label: '整層平面', icon: 'mdi:floor-plan', url: planSvgUrl.value },
].filter(k => k.url))
const shown = computed(() => kinds.value.find(k => k.key === kind.value) || kinds.value[0] || null)
const styles = computed(() => [...new Set((data.value?.spaces || []).map(s => s.style).filter(Boolean))])

// 同一個頁面換 token（瀏覽器上一頁／下一頁）時要重新載入
watch(() => route.params.token, async token => {
  data.value = null
  error.value = ''
  activeIdx.value = 0
  kind.value = 'render'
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
          <p v-if="data?.spaces.length" class="meta">
            <span><Icon icon="mdi:door-open" aria-hidden="true" /> {{ data.spaces.length }} 個空間</span>
            <span v-for="s in styles" :key="s"><Icon icon="mdi:palette-outline" aria-hidden="true" /> {{ s }}</span>
          </p>
        </div>
        <div class="head-actions">
          <button v-if="data" type="button" class="db-btn db-btn--ghost db-btn--sm" @click="shareThis">
            <Icon :icon="copied ? 'mdi:check' : 'mdi:share-variant-outline'" aria-hidden="true" />{{ copied ? '已複製' : '分享' }}
          </button>
          <router-link to="/" class="db-btn db-btn--sm"><Icon icon="mdi:creation-outline" aria-hidden="true" />我也要設計</router-link>
        </div>
      </header>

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
            :class="['tab', { on: i === activeIdx }]" :aria-pressed="i === activeIdx" @click="activeIdx = i"
          >
            <img v-if="s.image_url" :src="s.image_url" alt="" class="tab-thumb" />
            {{ s.name }}
          </button>
        </nav>

        <figure class="stage">
          <img
            v-if="shown" :src="shown.url" :alt="`${active.name} ${shown.label}`"
            :class="['main-img', { plan: shown.key !== 'render' }]" @click="zoomed = true"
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

        <section class="info">
          <h2 class="space-name">{{ active.name }}</h2>
          <span v-if="active.style" class="chip"><Icon icon="mdi:palette-outline" aria-hidden="true" /> {{ active.style }}</span>
          <blockquote v-if="active.prompt" class="prompt">
            <Icon icon="mdi:format-quote-open" class="quote-ico" aria-hidden="true" />
            {{ active.prompt }}
          </blockquote>
        </section>

        <section v-if="active.pano_url" class="pano">
          <h3><Icon icon="mdi:panorama-variant-outline" aria-hidden="true" /> 360° 環景</h3>
          <PanoramaViewer :key="active.pano_url" :image-url="active.pano_url" />
        </section>
      </template>
    </div>

    <div v-if="zoomed && shown" class="lightbox" role="dialog" aria-label="放大檢視" @click="zoomed = false">
      <img :src="shown.url" alt="" :class="{ plan: shown.key !== 'render' }" />
      <button type="button" class="lightbox-x" aria-label="關閉"><Icon icon="mdi:close" aria-hidden="true" /></button>
    </div>
  </div>
</template>

<style scoped>
.shared { margin: 1.25rem auto 3rem; padding: 1.75rem 1.75rem 2.5rem; max-width: 960px; }
.head { display: flex; align-items: flex-end; justify-content: space-between; gap: 1rem; flex-wrap: wrap; margin-bottom: 1.4rem; }
.head-text { min-width: 0; }
.eyebrow { margin: 0 0 0.3rem; display: flex; align-items: center; gap: 0.3rem; font-size: 0.78rem; letter-spacing: 0.06em; color: var(--db-accent-ink); }
.title { margin: 0; font-family: var(--db-font-display); font-style: italic; font-weight: 500; font-size: 1.8rem; color: var(--db-text); line-height: 1.25; }
.meta { margin: 0.4rem 0 0; display: flex; flex-wrap: wrap; gap: 0.2rem 0.9rem; font-size: 0.85rem; color: var(--db-text-soft); }
.meta span { display: inline-flex; align-items: center; gap: 0.25rem; }
.head-actions { display: flex; gap: 0.5rem; flex: none; }
.head-actions .db-btn { text-decoration: none; }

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
.sk-tabs { height: 44px; width: 60%; margin-bottom: 1rem; }
.sk-img { aspect-ratio: 4 / 3; }
@keyframes sh { to { background-position: -200% 0; } }

.tabs { display: flex; flex-wrap: wrap; gap: 0.5rem; margin-bottom: 1rem; }
.tab {
  display: inline-flex; align-items: center; gap: 0.45rem; padding: 0.25rem 0.9rem 0.25rem 0.25rem;
  border: 1px solid var(--db-line-strong); border-radius: var(--db-radius-pill);
  background: #fff; color: var(--db-text); font: inherit; font-size: 0.9rem; cursor: pointer;
  transition: border-color 0.16s, background 0.16s;
}
.tab:hover { border-color: var(--db-accent-deep); }
.tab.on { background: var(--db-ink); border-color: var(--db-ink); color: #fff; }
.tab-thumb { width: 32px; height: 32px; border-radius: 50%; object-fit: cover; }

.stage { position: relative; margin: 0 0 1.1rem; border-radius: var(--db-radius-chip); overflow: hidden; background: var(--db-chip-soft); }
.main-img { width: 100%; display: block; cursor: zoom-in; }
/* 平面圖多半是透明底、比例不一：白底、限高、完整顯示 */
.main-img.plan { background: #fff; aspect-ratio: 4 / 3; max-height: 70vh; object-fit: contain; padding: 1rem; box-sizing: border-box; }
.lightbox img.plan { background: #fff; }
.kinds {
  position: absolute; left: 12px; top: 12px; display: flex; gap: 2px; padding: 3px;
  border-radius: var(--db-radius-pill); background: rgba(255, 255, 255, 0.94); box-shadow: 0 1px 4px rgba(0, 0, 0, 0.15);
}
.kind {
  display: inline-flex; align-items: center; gap: 0.25rem; padding: 0.3rem 0.8rem; border: 0;
  border-radius: var(--db-radius-pill); background: none; color: var(--db-text); font: inherit; font-size: 0.8rem; cursor: pointer;
}
.kind.on { background: var(--db-ink); color: #fff; }
.no-img { display: flex; align-items: center; justify-content: center; gap: 0.4rem; aspect-ratio: 4 / 3; color: var(--db-placeholder); }
.zoom-btn {
  position: absolute; right: 12px; bottom: 12px; display: grid; place-items: center; width: 40px; height: 40px;
  border: 0; border-radius: 50%; background: rgba(255, 255, 255, 0.92); color: var(--db-text);
  font-size: 1.2rem; cursor: pointer; box-shadow: 0 1px 4px rgba(0, 0, 0, 0.15);
}
.zoom-btn:hover { background: #fff; }

.info { display: flex; flex-wrap: wrap; align-items: center; gap: 0.5rem 0.75rem; }
.space-name { margin: 0; font-family: var(--db-font-display); font-style: italic; font-weight: 500; font-size: 1.25rem; color: var(--db-text); }
.chip {
  display: inline-flex; align-items: center; gap: 0.25rem; padding: 0.15rem 0.7rem;
  border-radius: var(--db-radius-pill); background: var(--db-chip); color: var(--db-accent-ink); font-size: 0.8rem;
}
.prompt {
  position: relative; flex: 1 0 100%; margin: 0.3rem 0 0; padding: 0.9rem 1.1rem 0.9rem 2.6rem;
  border-left: 3px solid var(--db-accent); border-radius: 0 var(--db-radius-chip) var(--db-radius-chip) 0;
  background: var(--db-chip-soft); line-height: 1.7; color: var(--db-text); font-size: 0.95rem;
}
.quote-ico { position: absolute; left: 0.75rem; top: 0.85rem; font-size: 1.3rem; color: var(--db-accent-deep); }

.pano { margin-top: 1.75rem; }
.pano h3 { display: flex; align-items: center; gap: 0.35rem; margin: 0 0 0.7rem; font-size: 1rem; font-weight: 600; color: var(--db-text); }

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
@media (max-width: 560px) {
  .shared { margin-top: 0.75rem; padding: 1.1rem 1rem 1.75rem; }
  .title { font-size: 1.35rem; }
  .head { align-items: stretch; }
  .head-actions { width: 100%; }
  .head-actions .db-btn { flex: 1; }
  .tabs { flex-wrap: nowrap; overflow-x: auto; margin: 0 -1rem 0.85rem; padding: 0 1rem 0.2rem; scrollbar-width: none; }
  .tabs::-webkit-scrollbar { display: none; }
  .tab { flex: none; }
  .prompt { font-size: 0.9rem; }
  .kind { padding: 0.45rem 0.7rem; }
}
</style>
