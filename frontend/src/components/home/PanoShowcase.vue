<script setup>
/**
 * 首頁「360° 環景」：直接放結果頁用的 PanoramaViewer，可以拖曳環顧。
 * 環景圖是系統實際生成過的一張；three.js 很大，捲到附近才載入。
 */
import { ref, onMounted, onBeforeUnmount, defineAsyncComponent } from 'vue'
import pano from '@/assets/home/pano-living.webp'

const PanoramaViewer = defineAsyncComponent(() => import('@/components/PanoramaViewer.vue'))

const root = ref(null)
const near = ref(false)
let io
onMounted(() => {
  io = new IntersectionObserver(([e]) => {
    if (e.isIntersecting) { near.value = true; io.disconnect() }
  }, { rootMargin: '400px 0px' })
  io.observe(root.value)
})
onBeforeUnmount(() => io?.disconnect())
</script>

<template>
  <section ref="root" class="ps" aria-labelledby="ps-h">
    <header class="head">
      <p class="eyebrow">360° 環景</p>
      <h2 id="ps-h">生成後，<br />站進房間裡看看</h2>
      <p class="lead">效果圖可以延伸成 360° 環景，轉個身就看得到背後那面牆。拖曳畫面就能環顧四周。</p>
    </header>

    <div class="viewer">
      <img loading="lazy" decoding="async" :src="pano" alt="" class="poster" />
      <PanoramaViewer v-if="near" class="pv" :image-url="pano" scroll-friendly :start-yaw="100" />
    </div>
  </section>
</template>

<style scoped>
/* 文字在左、環景在右：跟上一段「標題在上、內容在下」錯開；
   環景圖本身只有 1152×576，視窗開太大會糊，所以不鋪滿整寬 */
.ps {
  display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.7fr); align-items: center; gap: clamp(1.5rem, 5vw, 4rem);
  width: min(1180px, calc(100vw - 3rem)); margin: 0 auto; padding: clamp(2rem, 5vw, 3rem) 0 clamp(3.5rem, 8vw, 6rem);
}
.eyebrow { margin: 0 0 0.6rem; font-size: 0.82rem; letter-spacing: 0.18em; color: var(--db-accent-ink); }
h2 { margin: 0 0 0.9rem; font-family: var(--db-font-display); font-style: italic; font-weight: 500; font-size: clamp(1.7rem, 3vw, 2.4rem); line-height: 1.35; color: var(--db-text); }
.lead { margin: 0; line-height: 1.85; color: var(--db-text-soft); }

.viewer { position: relative; border-radius: var(--db-radius-card); overflow: hidden; box-shadow: var(--db-shadow-card); }
/* 環景圖一直墊在底下：three.js 還在載入或 WebGL 失敗時不會變成一塊黑 */
.poster { display: block; width: 100%; aspect-ratio: 16 / 9; object-fit: cover; }
.viewer .pv { position: absolute; inset: 0; width: 100%; height: 100%; aspect-ratio: auto; max-height: none; min-height: 0; border-radius: 0; background: transparent; }

@media (max-width: 760px) {
  .ps { grid-template-columns: 1fr; }
}
</style>
