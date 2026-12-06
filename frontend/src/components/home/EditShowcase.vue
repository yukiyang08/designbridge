<script setup>
/**
 * 首頁「生成後再修」示範：拖曳家具、局部微調兩個分頁，都在 demo-nordic 上操作。
 * 家具輪廓沿用 QuoteShowcase 的 SAM 2 輪廓；微調結果是把沙發輪廓內的像素調色，示意「只改塗抹範圍」，不呼叫後端。
 */
import { ref, reactive, computed, watch, onBeforeUnmount } from 'vue'
import { Icon } from '@iconify/vue'
import { prefersReducedMotion } from '@/composables/useScrollProgress'
import room from '@/assets/home/demo-nordic.webp'
import outlines from '@/assets/home/qs-outlines.json'

const W = 1024, H = 576
const pathOf = key => `M${outlines[key].map(([x, y]) => `${(x * W).toFixed(1)} ${(y * H).toFixed(1)}`).join('L')}Z`
const bboxOf = key => {
  const xs = outlines[key].map(p => p[0] * W), ys = outlines[key].map(p => p[1] * H)
  return { x0: Math.min(...xs), y0: Math.min(...ys), x1: Math.max(...xs), y1: Math.max(...ys) }
}

const tab = ref('move')
const reduced = prefersReducedMotion()

/* ── 拖曳家具 ── */
const ITEMS = [
  { key: 'chair', name: '椅子' },
  { key: 'stool', name: '椅凳' },
].map(it => {
  const b = bboxOf(it.key)
  return { ...it, d: pathOf(it.key), b, foot: [(b.x0 + b.x1) / 2, b.y1] }
})
const pos = reactive(Object.fromEntries(ITEMS.map(it => [it.key, { dx: 0, dy: 0 }])))
const dragging = ref(null)
const moved = computed(() => ITEMS.some(it => pos[it.key].dx || pos[it.key].dy))
const svgEl = ref(null)
let last = null

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v))
function setPos(it, dx, dy) {
  pos[it.key].dx = clamp(dx, -it.b.x0 + 10, W - it.b.x1 - 10)
  pos[it.key].dy = clamp(dy, -60, H - it.b.y1 - 4)
}
// 往畫面下方（離鏡頭近）移就放大一點，模擬實際工具的透視縮放
function transformOf(it) {
  const { dx, dy } = pos[it.key]
  const s = 1 + dy / H * 0.9
  const [fx, fy] = it.foot
  return `translate(${fx + dx} ${fy + dy}) scale(${s}) translate(${-fx} ${-fy})`
}
function down(it, e) {
  dragging.value = it.key
  last = [e.clientX, e.clientY]
  e.currentTarget.setPointerCapture(e.pointerId)
}
function move(it, e) {
  if (dragging.value !== it.key) return
  const k = W / svgEl.value.getBoundingClientRect().width
  setPos(it, pos[it.key].dx + (e.clientX - last[0]) * k, pos[it.key].dy + (e.clientY - last[1]) * k)
  last = [e.clientX, e.clientY]
}
const up = () => { dragging.value = null }
function key(it, e) {
  const step = e.shiftKey ? 40 : 12
  const map = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }
  if (!(e.key in map)) return
  e.preventDefault()
  setPos(it, pos[it.key].dx + map[e.key][0], pos[it.key].dy + map[e.key][1])
}
const resetMove = () => ITEMS.forEach(it => { pos[it.key].dx = 0; pos[it.key].dy = 0 })

/* ── 局部微調：塗抹 → 輸入需求 → 重繪中 → 完成 ── */
const SOFA = pathOf('sofa')
// SAM 的沙發輪廓把前面的小圓几也包進去了：挖掉桌面與四支桌腳（evenodd），換色才不會染到圓几
const TABLE_HOLE = 'M811.8 510.6A82 33 8 1 0 974.2 533.4A82 33 8 1 0 811.8 510.6Z'
  + [845, 865, 887, 918].map(x => `M${x} 556h11v24h-11Z`).join('')
// 粗筆刷來回塗過沙發
const BRUSH = 'M700 372 L995 362 L705 425 L1005 418 L705 482 L1000 470 L715 540 L790 548'
const PROMPT = '沙發換成墨綠色絨布'
const stage = ref(reduced ? 4 : 0)   // 0 原圖、1 塗抹、2 描述、3 重繪中、4 完成
const showOriginal = ref(false)
let timers = []
const clearTimers = () => { timers.forEach(clearTimeout); timers = [] }
function play() {
  clearTimers()
  showOriginal.value = false
  if (reduced) { stage.value = 4; return }
  stage.value = 0
  ;[[1, 80], [2, 1500], [3, 2700], [4, 4300]].forEach(([s, t]) => timers.push(setTimeout(() => { stage.value = s }, t)))
}
watch(tab, t => { if (t === 'refine' && stage.value === 0) play() })
onBeforeUnmount(clearTimers)

const STEPS = ['塗抹想改的地方', '用一句話說要改成什麼', '只重繪塗抹範圍，其他不動']
const refineStatus = computed(() => ['', '正在塗抹範圍…', `需求：「${PROMPT}」`, 'AI 重繪中…', '完成：只有沙發換了，其餘畫面保持原樣。'][stage.value])
</script>

<template>
  <section class="es" aria-labelledby="es-h">
    <header class="head">
      <p class="eyebrow">生成之後</p>
      <h2 id="es-h">不滿意哪裡，就改哪裡</h2>
      <p class="lead">不用整張重來。家具位置不對就直接拖，某個角落想換，就塗一塗、說一句話。</p>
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
        <svg ref="svgEl" :viewBox="`0 0 ${W} ${H}`" class="art" :class="{ grabbing: dragging }">
          <defs>
            <clipPath v-for="it in ITEMS" :id="`es-clip-${it.key}`" :key="it.key"><path :d="it.d" /></clipPath>
            <clipPath id="es-clip-sofa"><path :d="SOFA + TABLE_HOLE" clip-rule="evenodd" /></clipPath>
            <filter id="es-velvet" color-interpolation-filters="sRGB">
              <!-- 依亮度上墨綠，保留原本的皺褶與明暗 -->
              <feColorMatrix type="matrix" values="0.03 0.059 0.011 0 0.02  0.105 0.207 0.039 0 0.06  0.075 0.148 0.028 0 0.05  0 0 0 1 0" />
            </filter>
          </defs>
          <image :href="room" :width="W" :height="H" />

          <template v-if="tab === 'move'">
            <!-- 原位置：實際工具在套用前也是留一塊空位，套用後由 AI 補好 -->
            <path
              v-for="it in ITEMS" v-show="pos[it.key].dx || pos[it.key].dy" :key="`g-${it.key}`"
              :d="it.d" class="ghost"
            />
            <g
              v-for="it in ITEMS" :key="it.key" class="piece" :class="{ on: dragging === it.key }"
              :transform="transformOf(it)" tabindex="0" role="button"
              :aria-label="`${it.name}：拖曳或用方向鍵移動`"
              @pointerdown="down(it, $event)" @pointermove="move(it, $event)" @pointerup="up" @pointercancel="up"
              @keydown="key(it, $event)"
            >
              <image :href="room" :width="W" :height="H" :clip-path="`url(#es-clip-${it.key})`" />
              <path :d="it.d" class="outline" />
            </g>
          </template>

          <template v-else>
            <g :class="['after', { on: stage >= 4 && !showOriginal }]" clip-path="url(#es-clip-sofa)">
              <image :href="room" :width="W" :height="H" filter="url(#es-velvet)" />
            </g>
            <path :d="BRUSH" pathLength="1" :class="['brush', { on: stage >= 1, gone: stage >= 4 }]" />
            <path :d="SOFA + TABLE_HOLE" fill-rule="evenodd" :class="['busy', { on: stage === 3 }]" />
          </template>
        </svg>

        <p v-if="tab === 'refine' && stage >= 2" class="prompt" aria-hidden="true">
          <Icon icon="mdi:creation-outline" />{{ PROMPT }}
        </p>
        <span v-if="tab === 'move' && !moved" class="drag-hint" aria-hidden="true">
          <Icon icon="mdi:gesture-swipe-horizontal" /> 拖拖看椅子
        </span>
      </div>

      <div class="side">
        <template v-if="tab === 'move'">
          <h3>直接在效果圖上拖動家具</h3>
          <p>AI 會先把圖裡的每件家具框出來，點一下就能拖；越往前放會跟著透視變大。放好後按「套用」，原本的位置、接縫與光影由 AI 補好。</p>
          <p class="status" role="status">{{ moved ? '移好了：實際工具按「套用」就會重新補好原位置。' : '試試看：拖動畫面中的椅子或椅凳，也可以用方向鍵。' }}</p>
          <button type="button" class="ghost-btn" :disabled="!moved" @click="resetMove">
            <Icon icon="mdi:undo-variant" aria-hidden="true" />復原
          </button>
        </template>
        <template v-else>
          <h3>塗一塗、說一句，只改那一塊</h3>
          <ol class="steps">
            <li v-for="(s, i) in STEPS" :key="s" :class="{ on: stage >= [1, 2, 4][i] }">
              <b>{{ i + 1 }}</b>{{ s }}
            </li>
          </ol>
          <p class="status" role="status">{{ refineStatus }}</p>
          <div class="btns">
            <button type="button" class="ghost-btn" @click="play">
              <Icon icon="mdi:replay" aria-hidden="true" />{{ stage === 4 ? '重播' : '播放示範' }}
            </button>
            <button
              v-if="stage === 4" type="button" class="ghost-btn" :aria-pressed="showOriginal"
              @click="showOriginal = !showOriginal"
            >
              <Icon icon="mdi:compare-horizontal" aria-hidden="true" />{{ showOriginal ? '看微調後' : '看原圖' }}
            </button>
          </div>
        </template>
      </div>
    </div>
    <p class="note">示範：在範例圖上模擬操作，實際結果由 AI 依你的圖與描述重繪。</p>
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

.body { display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 1.3fr); gap: clamp(1rem, 3vw, 2.5rem); align-items: center; }
.frame { position: relative; border-radius: var(--db-radius-card); overflow: hidden; box-shadow: var(--db-shadow-card); background: var(--db-accent-soft); }
.art { display: block; width: 100%; height: auto; touch-action: pan-y; user-select: none; }

.ghost { fill: rgba(246, 244, 240, 0.78); stroke: rgba(49, 49, 49, 0.55); stroke-width: 2; stroke-dasharray: 7 6; }
.piece { cursor: grab; outline: none; touch-action: none; }
.art.grabbing, .art.grabbing .piece { cursor: grabbing; }
.piece .outline { fill: none; stroke: #fff; stroke-width: 2.5; stroke-dasharray: 6 5; opacity: 0.85; transition: opacity 0.2s; }
.piece.on image { filter: drop-shadow(0 10px 10px rgba(0, 0, 0, 0.3)); }
.piece.on .outline { opacity: 0; }
.piece:focus-visible .outline { stroke: var(--db-accent-ink); stroke-width: 4; stroke-dasharray: none; opacity: 1; }

.brush {
  fill: none; stroke: rgba(201, 160, 110, 0.55); stroke-width: 48; stroke-linecap: round; stroke-linejoin: round;
  stroke-dasharray: 1; stroke-dashoffset: 1; transition: stroke-dashoffset 1.3s ease-in-out, opacity 0.5s;
}
.brush.on { stroke-dashoffset: 0; }
.brush.gone { opacity: 0; }
.busy { fill: rgba(255, 255, 255, 0.25); stroke: #fff; stroke-width: 3; stroke-dasharray: 10 8; opacity: 0; transition: opacity 0.3s; }
.busy.on { opacity: 1; animation: march 0.8s linear infinite; }
@keyframes march { to { stroke-dashoffset: -18; } }
.after { opacity: 0; transition: opacity 0.8s ease; }
.after.on { opacity: 1; }

.prompt {
  position: absolute; left: 50%; bottom: 1rem; transform: translateX(-50%); display: inline-flex; align-items: center; gap: 0.4rem;
  margin: 0; padding: 0.5rem 1rem; border-radius: var(--db-radius-pill); background: rgba(20, 18, 14, 0.7);
  color: #fff; font-size: 0.92rem; white-space: nowrap; backdrop-filter: blur(6px); pointer-events: none;
}
.drag-hint {
  position: absolute; left: 50%; top: 1rem; transform: translateX(-50%); display: inline-flex; align-items: center; gap: 0.35rem;
  padding: 0.35rem 0.9rem; border-radius: var(--db-radius-pill); background: rgba(255, 255, 255, 0.92);
  color: var(--db-text); font-size: 0.85rem; box-shadow: 0 1px 4px rgba(0, 0, 0, 0.15); pointer-events: none;
}

.side h3 { margin: 0 0 0.7rem; font-family: var(--db-font-display); font-style: italic; font-weight: 500; font-size: 1.35rem; line-height: 1.4; color: var(--db-text); }
.side p { margin: 0 0 0.9rem; line-height: 1.85; color: var(--db-text-soft); }
.side .status {
  padding: 0.7rem 0.9rem; border-left: 2px solid var(--db-accent-ink); background: var(--db-accent-soft);
  font-size: 0.9rem; line-height: 1.7; min-height: 3.2em;
}
.steps { list-style: none; margin: 0 0 1rem; padding: 0; display: grid; gap: 0.6rem; }
.steps li { display: flex; align-items: center; gap: 0.6rem; color: var(--db-text-soft); transition: color 0.3s; }
.steps b {
  display: grid; place-items: center; flex: none; width: 1.6rem; height: 1.6rem; border-radius: 50%;
  border: 1px solid var(--db-line-strong); font-family: var(--db-font-num); font-size: 0.8rem; font-weight: 600; transition: background 0.3s, color 0.3s;
}
.steps li.on { color: var(--db-text); }
.steps li.on b { background: var(--db-text); border-color: var(--db-text); color: #fff; }
.btns { display: flex; flex-wrap: wrap; gap: 0.5rem; }
.ghost-btn {
  display: inline-flex; align-items: center; gap: 0.35rem; min-height: 44px; padding: 0 1.1rem;
  border: 1px solid var(--db-line-strong); border-radius: var(--db-radius-pill); background: #fff;
  font: inherit; font-size: 0.9rem; color: var(--db-text); cursor: pointer;
}
.ghost-btn:hover:not(:disabled) { border-color: var(--db-text); }
.ghost-btn:disabled { opacity: 0.45; cursor: default; }
.ghost-btn:focus-visible { outline: 3px solid var(--db-accent-ink); outline-offset: 2px; }
.note { margin: 0.9rem 0 0; text-align: center; font-size: 0.8rem; color: var(--db-text-soft); }

@media (max-width: 760px) {
  .body { grid-template-columns: 1fr; }
  .prompt { font-size: 0.82rem; bottom: 0.6rem; }
}
@media (prefers-reduced-motion: reduce) {
  .brush, .busy, .after, .steps li, .steps b, .piece .outline { transition: none; }
  .busy.on { animation: none; }
}
</style>
