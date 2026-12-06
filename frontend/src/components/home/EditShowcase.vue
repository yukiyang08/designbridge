<script setup>
/**
 * 首頁「生成後再修」示範：拖曳家具、局部微調各兩個範例，自動輪播，訪客不用操作。
 * 結果圖用 Gemini 編輯範例圖後，只把有改動的範圍貼回原圖，其他像素跟原圖一樣。
 */
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import { Icon } from '@iconify/vue'
import { prefersReducedMotion } from '@/composables/useScrollProgress'
import nordic from '@/assets/home/demo-nordic.webp'
import modern from '@/assets/home/demo-modern.webp'
import japanese from '@/assets/home/demo-japanese.webp'
import move1 from '@/assets/home/edit-move1.webp'
import move2 from '@/assets/home/edit-move2.webp'
import refine1 from '@/assets/home/edit-refine1.webp'
import refine2 from '@/assets/home/edit-refine2.webp'

const W = 1024, H = 576
// 框：[x0, y0, x1, y1]（圖片像素）；筆刷：在要改的範圍來回塗
const EXAMPLES = {
  move: [
    { before: nordic, after: move1, from: [584, 298, 692, 427], to: [303, 300, 445, 493], item: '椅子', caption: '把椅子移到茶几旁' },
    { before: modern, after: move2, from: [812, 490, 968, 576], to: [300, 386, 400, 512], item: '邊几', caption: '把邊几移到茶几左側' },
  ],
  refine: [
    { before: nordic, after: refine1, prompt: '沙發換成黑色皮革', brush: 'M700 372 L995 362 L705 425 L1005 418 L705 482 L1000 470 L715 540 L790 548' },
    { before: japanese, after: refine2, prompt: '地毯換成深藍幾何紋', brush: 'M190 555 L700 548 L240 505 L660 478 L300 440 L600 420' },
  ],
}
// 0 原圖、1 選取／塗抹、2 拖曳／輸入需求、3 AI 處理中、4 結果
const TIMELINE = [[1, 500], [2, 1400], [3, 2900], [4, 3900]]
const NEXT_AT = 7400

const reduced = prefersReducedMotion()
const tab = ref('move')
const idx = ref(0)
const stage = ref(reduced ? 4 : 0)
const ex = computed(() => EXAMPLES[tab.value][idx.value])
const root = ref(null)
let timers = []
let io

const clearTimers = () => { timers.forEach(clearTimeout); timers = [] }
function play(i = idx.value) {
  clearTimers()
  idx.value = i
  if (reduced) { stage.value = 4; return }
  stage.value = 0
  TIMELINE.forEach(([s, t]) => timers.push(setTimeout(() => { stage.value = s }, t)))
  timers.push(setTimeout(() => play((idx.value + 1) % EXAMPLES[tab.value].length), NEXT_AT))
}
watch(tab, () => play(0))
// 捲到才開始播，訪客看得到第一步
onMounted(() => {
  io = new IntersectionObserver(([e]) => {
    if (e.isIntersecting) { if (!timers.length) play(0); io.disconnect() }   // 使用者已經點了範例就不蓋掉
  }, { threshold: 0.4 })
  io.observe(root.value)
})
onBeforeUnmount(() => { clearTimers(); io?.disconnect() })

// 選取框從 from 移到 to：rect 畫在原點、尺寸同 from，用 translate + scale 變到 to（線寬不跟著縮放）
const boxStyle = computed(() => {
  const { from: f, to: t } = ex.value
  const at = stage.value >= 2 ? t : f
  const sx = (at[2] - at[0]) / (f[2] - f[0]), sy = (at[3] - at[1]) / (f[3] - f[1])
  return { transform: `translate(${at[0]}px, ${at[1]}px) scale(${sx}, ${sy})` }
})
const cursorStyle = computed(() => {
  const { from: f, to: t } = ex.value
  const b = stage.value >= 2 ? t : f
  return { transform: `translate(${(b[0] + b[2]) / 2}px, ${(b[1] + b[3]) / 2}px)` }
})
</script>

<template>
  <section ref="root" class="es" aria-labelledby="es-h">
    <header class="head">
      <p class="eyebrow">生成之後</p>
      <h2 id="es-h">{{ tab === 'move' ? '自動偵測家具，自由移動' : '塗一塗、說一句，只改那一塊' }}</h2>
      <p class="lead">
        {{ tab === 'move'
          ? 'AI 自動認出每件家具，位置不對就直接拖，原本的位置和光影會補好。'
          : '想換沙發顏色或地毯花樣，塗抹那一塊再說要改成什麼，其他地方都不動。' }}
      </p>
    </header>

    <div class="tabs" role="group" aria-label="切換示範">
      <button type="button" :aria-pressed="tab === 'move'" @click="tab = 'move'">
        <Icon icon="mdi:cursor-move" aria-hidden="true" />拖曳家具
      </button>
      <button type="button" :aria-pressed="tab === 'refine'" @click="tab = 'refine'">
        <Icon icon="mdi:brush-variant" aria-hidden="true" />局部微調
      </button>
    </div>

    <div class="body">
      <div class="frame">
        <svg :viewBox="`0 0 ${W} ${H}`" class="art" role="img" :aria-label="`${tab === 'move' ? ex.caption : ex.prompt}：修改前後`">
          <image :href="ex.before" :width="W" :height="H" />
          <image :href="ex.after" :width="W" :height="H" :class="['after', { on: stage >= 4 }]" />

          <template v-if="tab === 'move'">
            <!-- 原位置：拖走後留下的虛線空位 -->
            <rect
              :x="ex.from[0]" :y="ex.from[1]" :width="ex.from[2] - ex.from[0]" :height="ex.from[3] - ex.from[1]" rx="6"
              :class="['hole', { on: stage >= 2 && stage < 4 }]"
            />
            <g :class="['box', { on: stage >= 1 && stage < 4, busy: stage === 3 }]" :style="boxStyle">
              <rect :width="ex.from[2] - ex.from[0]" :height="ex.from[3] - ex.from[1]" rx="6" vector-effect="non-scaling-stroke" />
            </g>
            <g :class="['cursor', { on: stage >= 1 && stage < 3, press: stage === 2 }]" :style="cursorStyle">
              <path d="M0 0 L0 34 L9 26 L15 40 L21 37 L15 24 L27 24 Z" />
            </g>
          </template>

          <path
            v-else :key="ex.brush" :d="ex.brush" pathLength="1"
            :class="['brush', { on: stage >= 1, gone: stage >= 4 }]"
          />
        </svg>

        <p v-if="tab === 'refine' && stage >= 2 && stage < 4" class="chip" aria-hidden="true">
          <Icon icon="mdi:creation-outline" />{{ ex.prompt }}
        </p>
        <p v-if="stage === 4" class="chip top" aria-hidden="true">
          <Icon icon="mdi:check-circle-outline" />{{ tab === 'move' ? ex.caption : ex.prompt }}
        </p>
        <span v-if="stage === 3" class="busy-tag" aria-hidden="true"><Icon icon="mdi:creation-outline" /> AI 處理中</span>
      </div>
    </div>
    <p class="note">示範：範例圖由 AI 編輯產生，實際結果依你的圖與描述而不同。</p>
  </section>
</template>

<style scoped>
.es { width: min(1100px, calc(100vw - 3rem)); margin: 0 auto; padding: clamp(2.5rem, 6vw, 5rem) 0; }
.head { text-align: center; margin-bottom: 1.5rem; }
.eyebrow { margin: 0 0 0.6rem; font-size: 0.82rem; letter-spacing: 0.18em; color: var(--db-accent-ink); }
h2 { margin: 0 0 0.9rem; font-family: var(--db-font-display); font-style: italic; font-weight: 500; font-size: clamp(1.7rem, 3.2vw, 2.5rem); line-height: 1.35; text-wrap: balance; color: var(--db-text); }
.lead { max-width: 36rem; margin: 0 auto; line-height: 1.85; color: var(--db-text-soft); }

.tabs { display: flex; justify-content: center; gap: 0.5rem; margin-bottom: 1.2rem; }
.tabs button {
  display: inline-flex; align-items: center; gap: 0.35rem; min-height: 44px; padding: 0 1.2rem;
  border: 1px solid var(--db-text-soft); border-radius: var(--db-radius-pill); background: none;
  font: inherit; font-size: 0.92rem; color: var(--db-text); cursor: pointer; transition: background 0.18s, color 0.18s;
}
.tabs button[aria-pressed='true'] { background: var(--db-text); color: #fff; }
.tabs button:focus-visible { outline: 3px solid var(--db-accent-ink); outline-offset: 2px; }

.body { max-width: 860px; margin: 0 auto; }
.frame { position: relative; border-radius: var(--db-radius-card); overflow: hidden; box-shadow: var(--db-shadow-card); background: var(--db-accent-soft); }
.art { display: block; width: 100%; height: auto; }
.after { opacity: 0; transition: opacity 0.9s ease; }
.after.on { opacity: 1; }

/* 拖曳：原位置空位、選取框、假游標 */
.hole { fill: rgba(246, 244, 240, 0.5); stroke: rgba(49, 49, 49, 0.5); stroke-width: 2; stroke-dasharray: 6 6; opacity: 0; transition: opacity 0.4s; }
.hole.on { opacity: 1; }
/* 只在顯示中才補間位移：換範例時框和游標要瞬間回到起點 */
.box, .cursor { opacity: 0; transition: opacity 0.3s; }
.box.on, .cursor.on { opacity: 1; transition: transform 1.3s cubic-bezier(0.45, 0, 0.25, 1), opacity 0.3s; }
.box rect { fill: rgba(255, 255, 255, 0.12); stroke: #fff; stroke-width: 2.5; stroke-dasharray: 8 6; filter: drop-shadow(0 0 3px rgba(0, 0, 0, 0.45)); }
.box.busy rect { animation: march 0.8s linear infinite; }
.cursor path { fill: #fff; stroke: #1c1b19; stroke-width: 2; stroke-linejoin: round; transition: transform 0.15s; }
.cursor.press path { transform: scale(0.88); }
@keyframes march { to { stroke-dashoffset: -14; } }

/* 微調：筆刷 */
.brush {
  fill: none; stroke: rgba(201, 160, 110, 0.55); stroke-width: 46; stroke-linecap: round; stroke-linejoin: round;
  stroke-dasharray: 1; stroke-dashoffset: 1; transition: stroke-dashoffset 1.2s ease-in-out, opacity 0.6s;
}
.brush.on { stroke-dashoffset: 0; }
.brush.gone { opacity: 0; }

.chip {
  position: absolute; left: 50%; bottom: 1rem; transform: translateX(-50%); display: inline-flex; align-items: center; gap: 0.4rem;
  margin: 0; padding: 0.5rem 1rem; border-radius: var(--db-radius-pill); background: rgba(20, 18, 14, 0.7);
  color: #fff; font-size: 0.92rem; white-space: nowrap; backdrop-filter: blur(6px); pointer-events: none;
}
/* 結果標籤放上方，不擋住改動的地方（家具多在畫面下半） */
.chip.top { top: 1rem; bottom: auto; }
.busy-tag {
  position: absolute; left: 1rem; top: 1rem; display: inline-flex; align-items: center; gap: 0.3rem;
  padding: 0.35rem 0.85rem; border-radius: var(--db-radius-pill); background: rgba(255, 255, 255, 0.92);
  color: var(--db-text); font-size: 0.85rem; box-shadow: 0 1px 4px rgba(0, 0, 0, 0.15);
}

.note { margin: 0.9rem 0 0; text-align: center; font-size: 0.8rem; color: var(--db-text-soft); }

@media (max-width: 760px) {
  .chip { font-size: 0.82rem; bottom: 0.6rem; }
  .chip.top { top: 0.6rem; }
}
@media (prefers-reduced-motion: reduce) {
  .after, .box, .hole, .cursor, .brush { transition: none; }
  .box.busy rect { animation: none; }
}
</style>
