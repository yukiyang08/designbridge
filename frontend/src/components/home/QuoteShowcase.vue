<script setup>
/**
 * 首頁「家具報價」示範：一張設計圖 → 掃描 → 家具沿著輪廓逐一描邊、旁邊浮出名稱與價格，
 * 右邊列出家具庫比對到的商品，預算跟著加總；滑到圖上家具或清單那一行，兩邊一起亮。
 * 資料是真的跑出來的：家具與商品來自 build_quotation，輪廓是 SAM 2 以方框為提示切出來的（outlines.py），
 * 都針對 demo-nordic.jpg；商品圖存在本地。
 */
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { prefersReducedMotion } from '@/composables/useScrollProgress'
import room from '@/assets/home/demo-nordic.webp'
import outlines from '@/assets/home/qs-outlines.json'
import sofa from '@/assets/home/qs-sofa.webp'
import table from '@/assets/home/qs-table.webp'
import tv from '@/assets/home/qs-tv.webp'
import chair from '@/assets/home/qs-chair.webp'
import stool from '@/assets/home/qs-stool.webp'

// 由左到右排，跟掃描方向一致。at：價格標籤指著的那一點（0~1）；side：標籤放在那一點的哪一邊
// 輪廓用圖片的像素座標畫：0~1 座標配 pathLength 的虛線動畫在縮放時會變成點點
const W = 1024, H = 576
const ITEMS = [
  { key: 'tv', cat: '電視櫃', n: 'SKRUVBY 電視收納組合', p: 5598, img: tv, at: [0.03, 0.71], side: 'up-start' },
  { key: 'table', cat: '茶几', n: 'KRAGSTA 咖啡桌，白色', p: 4999, img: table, at: [0.385, 0.83], side: 'left' },
  { key: 'stool', cat: '凳子', n: 'KYRRE 椅凳，樺木', p: 499, img: stool, at: [0.495, 0.6], side: 'left' },
  { key: 'chair', cat: '餐椅', n: 'GRÖNSTA 餐椅，白色/淺棕', p: 1699, img: chair, at: [0.66, 0.53], side: 'up' },
  { key: 'sofa', cat: '沙發', n: 'SÖDERHAMN 三人座沙發', p: 22990, img: sofa, at: [0.85, 0.585], side: 'up' },
].map(it => ({ ...it, d: `M${outlines[it.key].map(([x, y]) => `${(x * W).toFixed(1)} ${(y * H).toFixed(1)}`).join('L')}Z` }))
const TOTAL = ITEMS.reduce((s, i) => s + i.p, 0)
const SCAN_MS = 1100
const GAP_MS = 600

const reduced = prefersReducedMotion()
const root = ref(null)
const scanning = ref(false)
const shown = ref(reduced ? ITEMS.length : 0)
const total = ref(reduced ? TOTAL : 0)
const hovered = ref(-1)
const done = computed(() => shown.value >= ITEMS.length)
// 滑到某件：整張圖壓暗，只挖空那一件的輪廓
const dimPath = computed(() => (hovered.value < 0 ? '' : `M0 0H${W}V${H}H0Z${ITEMS[hovered.value].d}`))

const timers = []
let raf = 0
function play() {
  scanning.value = true
  timers.push(setTimeout(() => { scanning.value = false }, SCAN_MS))
  ITEMS.forEach((_, i) => timers.push(setTimeout(() => { shown.value = i + 1 }, SCAN_MS + GAP_MS * i)))
  const t0 = performance.now() + SCAN_MS
  const dur = GAP_MS * ITEMS.length
  const step = (now) => {
    const k = Math.min(1, Math.max(0, (now - t0) / dur))
    total.value = TOTAL * (1 - Math.pow(1 - k, 3))
    if (k < 1) raf = requestAnimationFrame(step)
  }
  raf = requestAnimationFrame(step)
}

let io
onMounted(() => {
  if (reduced) return
  io = new IntersectionObserver(([e]) => {
    if (e.isIntersecting) { play(); io.disconnect() }
  }, { threshold: 0.45 })
  io.observe(root.value)
})
onBeforeUnmount(() => { io?.disconnect(); timers.forEach(clearTimeout); cancelAnimationFrame(raf) })

const pos = (it) => ({ left: `${it.at[0] * 100}%`, top: `${it.at[1] * 100}%` })
</script>

<template>
  <section ref="root" class="qs" aria-labelledby="qs-h">
    <header class="head">
      <p class="eyebrow">家具報價</p>
      <h2 id="qs-h">設計完，順便算好預算</h2>
      <p class="lead">AI 會沿著輪廓認出圖裡的每件家具，到家具庫找外型最像的商品，標出品項與價格。每張效果圖生成完就自動估價，換風格、改家具也會重算。</p>
    </header>

    <div class="stage" :class="{ done }" @mouseleave="hovered = -1">
      <div class="shot">
        <img loading="lazy" decoding="async" :src="room" alt="北歐風客廳的設計圖" />
        <span v-if="scanning" class="scan" aria-hidden="true"></span>

        <svg class="outlines" :viewBox="`0 0 ${W} ${H}`" preserveAspectRatio="none" aria-hidden="true">
          <path v-if="dimPath" class="dim" :d="dimPath" fill-rule="evenodd" />
          <path
            v-for="(it, i) in ITEMS" :key="it.key" :d="it.d" pathLength="1"
            :class="['shape', { on: i < shown, hot: hovered === i }]" @mouseenter="hovered = i"
          />
        </svg>

        <!-- 圖上只標名稱與價格：小圓點指著家具，標籤浮在旁邊 -->
        <template v-for="(it, i) in ITEMS" :key="`t-${it.key}`">
          <span :class="['pin', { on: i < shown }]" :style="pos(it)" aria-hidden="true"></span>
          <span
            :class="['tag', `side-${it.side}`, { on: i < shown, hot: hovered === i }]" :style="pos(it)"
            aria-hidden="true" @mouseenter="hovered = i"
          >{{ it.cat }}<b>NT$ {{ it.p.toLocaleString() }}</b></span>
        </template>
      </div>

      <!-- 右邊：家具庫比對到的商品（樣式取自結果頁的家具推薦） -->
      <div class="list">
        <ul aria-label="比對到的商品（範例）">
          <li v-for="(it, i) in ITEMS" :key="it.n" :class="{ on: i < shown, hot: hovered === i }" @mouseenter="hovered = i">
            <span class="thumb"><img :src="it.img" alt="" loading="lazy" /></span>
            <span class="info">
              <span class="cat">{{ it.cat }}</span>
              <span class="name">{{ it.n }}</span>
            </span>
            <span class="price">NT$ {{ it.p.toLocaleString() }}</span>
          </li>
        </ul>
        <div class="total">
          <span>預算 · {{ shown }} 件</span>
          <strong>NT$ {{ Math.round(total).toLocaleString() }}</strong>
        </div>
      </div>
    </div>
    <p class="note">示範：實際跑過一次辨識與比對的結果，商品與價格以估價當下的家具庫為準。</p>
  </section>
</template>

<style scoped>
.qs { width: min(1180px, calc(100vw - 3rem)); margin: 0 auto; padding: clamp(3rem, 7vw, 5rem) 0; }
.head { max-width: 40rem; margin-bottom: clamp(1.5rem, 3vw, 2.25rem); }
.eyebrow { margin: 0 0 0.6rem; font-size: 0.82rem; letter-spacing: 0.18em; color: var(--db-accent-ink); }
h2 { margin: 0 0 0.9rem; font-family: var(--db-font-display); font-style: italic; font-weight: 500; font-size: clamp(1.7rem, 3vw, 2.4rem); line-height: 1.35; color: var(--db-text); }
.lead { margin: 0; line-height: 1.85; color: var(--db-text-soft); }

.stage { display: grid; grid-template-columns: minmax(0, 1.8fr) minmax(0, 1fr); gap: clamp(1.25rem, 3vw, 2.5rem); align-items: center; }
.shot { position: relative; border-radius: var(--db-radius-card); overflow: hidden; box-shadow: var(--db-shadow-card); }
.shot > img { display: block; width: 100%; height: auto; }

/* 掃描光 */
.scan {
  position: absolute; inset: 0 auto 0 0; width: 22%;
  background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.55) 80%, #fff);
  mix-blend-mode: soft-light;
  animation: scan 1.1s cubic-bezier(0.45, 0, 0.2, 1) forwards;
}
.scan::after { content: ''; position: absolute; inset: 0 0 0 auto; width: 2px; background: #fff; box-shadow: 0 0 18px 4px rgba(255, 255, 255, 0.8); }
@keyframes scan { from { transform: translateX(-100%); } to { transform: translateX(460%); } }

/* ── 輪廓：沿邊描出來，再淡淡鋪一層白 ── */
.outlines { position: absolute; inset: 0; width: 100%; height: 100%; }
.dim { fill: rgba(24, 20, 16, 0.45); pointer-events: none; }
.shape {
  fill: rgba(255, 255, 255, 0); stroke: #fff; stroke-width: 2.5;
  stroke-linejoin: round; stroke-dasharray: 1; stroke-dashoffset: 1;
  filter: drop-shadow(0 0 3px rgba(0, 0, 0, 0.35));
  transition: stroke-dashoffset 0.9s cubic-bezier(0.4, 0, 0.2, 1), fill 0.4s 0.6s, stroke-width 0.2s;
  pointer-events: none;
}
.shape.on { stroke-dashoffset: 0; fill: rgba(255, 255, 255, 0.14); pointer-events: visiblePainted; }
.stage.done .shape { stroke-width: 2; }
.shape.hot, .stage.done .shape.hot { stroke-width: 3; fill: rgba(255, 255, 255, 0.08); }

/* ── 指著家具的小點 ── */
.pin {
  position: absolute; width: 9px; height: 9px; margin: -4.5px 0 0 -4.5px; border-radius: 50%;
  background: #fff; box-shadow: 0 0 0 3px rgba(255, 255, 255, 0.35), 0 1px 4px rgba(0, 0, 0, 0.3);
  opacity: 0; transform: scale(0); transition: opacity 0.25s 0.5s, transform 0.35s cubic-bezier(0.3, 1.6, 0.5, 1) 0.5s;
}
.pin.on { opacity: 1; transform: none; }

/* ── 名稱＋價格標籤：白色小膠囊，從小點那一側彈出 ── */
.tag {
  --gap: 10px;
  position: absolute; z-index: 1; display: inline-flex; align-items: baseline; gap: 0.45rem;
  padding: 0.3rem 0.7rem; border-radius: var(--db-radius-pill); white-space: nowrap;
  background: rgba(255, 255, 255, 0.92); backdrop-filter: blur(6px); box-shadow: 0 4px 14px rgba(28, 24, 18, 0.2);
  font-size: 0.78rem; color: var(--db-text-soft);
  opacity: 0; transition: opacity 0.3s 0.6s, transform 0.45s cubic-bezier(0.2, 0.9, 0.3, 1.15) 0.6s, background 0.2s, color 0.2s;
}
.tag b { font-weight: 600; font-variant-numeric: tabular-nums; color: var(--db-text); }
.side-up { transform: translate(-50%, calc(-100% - var(--gap) + 6px)); }
.side-up.on { transform: translate(-50%, calc(-100% - var(--gap))); }
.side-up-start { transform: translate(0, calc(-100% - var(--gap) + 6px)); }
.side-up-start.on { transform: translate(0, calc(-100% - var(--gap))); }
.side-left { transform: translate(calc(-100% - var(--gap) + 6px), -50%); }
.side-left.on { transform: translate(calc(-100% - var(--gap)), -50%); }
.tag.on { opacity: 1; }
.tag.hot { z-index: 2; background: var(--db-ink); color: rgba(255, 255, 255, 0.75); }
.tag.hot b { color: #fff; }

/* ── 右邊商品清單 ── */
.list { padding: 0.4rem 1.1rem 0.9rem; border-radius: var(--db-radius-card); background: var(--db-card); box-shadow: var(--db-shadow-soft); }
ul { list-style: none; margin: 0; padding: 0; }
li {
  display: grid; grid-template-columns: 52px minmax(0, 1fr) auto; align-items: center; gap: 0.7rem;
  position: relative; margin: 0 -0.5rem; padding: 0.45rem 0.5rem; border-radius: 10px;
  opacity: 0; transform: translateX(12px);
  transition: opacity 0.35s 0.7s, transform 0.45s cubic-bezier(0.2, 0.8, 0.2, 1) 0.7s, background 0.15s;
}
li.on { opacity: 1; transform: none; }
li.hot { background: var(--db-accent-soft); }
/* 分隔線另外畫成直線：直接用 li 的邊框會跟著圓角彎上去 */
li + li::before { content: ''; position: absolute; top: 0; left: 0.5rem; right: 0.5rem; height: 1px; background: var(--db-line); }
li.hot::before, li.hot + li::before { opacity: 0; }
.thumb { display: grid; place-items: center; width: 52px; height: 52px; border-radius: 10px; background: var(--db-chip-soft); overflow: hidden; }
.thumb img { max-width: 100%; max-height: 100%; object-fit: contain; mix-blend-mode: multiply; }
.info { display: flex; flex-direction: column; min-width: 0; }
.cat { font-size: 0.7rem; letter-spacing: 0.04em; color: var(--db-text-soft); }
.name { font-size: 0.82rem; line-height: 1.4; color: var(--db-text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.price { font-size: 0.85rem; font-weight: 600; font-variant-numeric: tabular-nums; color: var(--db-text); }
.total { display: flex; align-items: baseline; justify-content: space-between; margin-top: 0.5rem; padding-top: 0.7rem; border-top: 2px solid var(--db-text); }
.total span { font-size: 0.85rem; color: var(--db-text-soft); }
.total strong { font-family: var(--db-font-display); font-weight: 500; font-size: 1.6rem; font-variant-numeric: tabular-nums; color: var(--db-text); }
.note { margin: 1rem 0 0; font-size: 0.8rem; color: var(--db-text-soft); }

/* 窄螢幕：清單排到圖下面；圖上標籤只留價格，才不會蓋滿整張圖 */
@media (max-width: 860px) {
  .stage { grid-template-columns: 1fr; }
  li { transition-delay: 0.15s; }
}
@media (max-width: 560px) {
  .tag { padding: 0.2rem 0.5rem; font-size: 0.7rem; }
}
@media (prefers-reduced-motion: reduce) {
  .shape, .pin, .tag, li { transition: none; }
  .scan { display: none; }
}
</style>
