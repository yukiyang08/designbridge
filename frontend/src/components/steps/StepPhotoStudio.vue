<script setup>
/**
 * 照片入口（租屋族）。還沒上傳時只引導上傳；上傳後白卡最上方是四個功能（修改風格、調整家具位置、
 * 置換或刪除家具、家具估價清單），不必照順序。每個功能都是左邊大圖、右邊控制欄，
 * 版面沿用其他入口的同一功能。每個動作都以目前這一版為底產生新版本。
 */
import { ref, computed, watch, defineAsyncComponent } from 'vue'
import { Icon } from '@iconify/vue'
import FurnitureMover from '@/components/FurnitureMover.vue'
import LayoutEditor from '@/components/LayoutEditor.vue'
import RefineCanvas from '@/components/RefineCanvas.vue'
import QuotationPanel from '@/components/QuotationPanel.vue'
import FengshuiMiniPlan from '@/components/FengshuiMiniPlan.vue'
import { useDesignFlow } from '@/composables/useDesignFlow'
import { adoptPhotoMove } from '@/composables/design-flow/photoLayout'
import { fengshuiRulesFor, failingOf, describeMove, openingBox } from '@/composables/design-flow/fengshui'
import { jsonFetch } from '@/config/api'
import { furnitureLabel } from '@/config/furniture'

// three.js 很大，切到 3D 才下載（跟平面圖步驟同一個元件）
const LayoutPreview3D = defineAsyncComponent(() => import('@/components/LayoutPreview3D.vue'))

const {
  spacePhoto, spacePhotoPath, photoDetection, photoLayoutError, photoBusy, photoLayoutLoading,
  photoVersions, photoCurrent, photoStylePrompt, photoQuoting, currentVersion, editableFurniture, styleVersionIndex,
  styleOptions, styleDemoImages,
  editPlacements, roomW, roomD, roomTypeForPlan, fengshuiEnabled, photoPlanPrompt,
  uploadPhoto, restylePhoto, refinePhoto, quotePhoto, confirmDiscard,
  autoRelayoutPhoto, resetPhotoLayout, renderPhotoLayout,
} = useDesignFlow()

const TOOLS = [
  { key: 'style',   icon: 'mdi:palette-outline',      title: '修改風格' },
  { key: 'layout',  icon: 'mdi:arrow-all',            title: '調整家具位置' },
  { key: 'replace', icon: 'mdi:swap-horizontal',      title: '置換或刪除家具' },
  { key: 'quote',   icon: 'mdi:receipt-text-outline', title: '家具估價清單' },
]
const hasPhoto = computed(() => !!spacePhotoPath.value && !!photoDetection.value)
const tool = ref('style')
const busy = computed(() => !!photoBusy.value || photoLayoutLoading.value)

function onFile(e) {
  const f = e.target.files?.[0]
  if (!f) return
  spacePhoto.onChange(e)
  tool.value = 'style'
  uploadPhoto(f)
  e.target.value = ''
}

// ── 修改風格 ──
const styles = computed(() => styleOptions.value.filter(o => o.value !== 'auto'))
const styleThumb = (id) => photoVersions.value[styleVersionIndex(id)]?.url || styleDemoImages.value[id]

// ── 調整家具位置：跟結果頁同一套（FurnitureMover），在目前這一版的圖上直接拖家具 ──
// 不帶照片的 scene_graph：後端照「沒有排版相機」的圖處理，家具從圖本身切
const movePlan = computed(() => (currentVersion.value ? { generated_image_path: currentVersion.value.path } : null))

// ── 重新規劃動線：先健檢現況 → AI 重排或自己在平面圖／3D 拖（分數前後、搬了什麼、解決什麼）
//    → 依新位置生成（後端 /api/photo-move，預設走重畫原家具的 regen 版，失敗退回剪貼）並前後對照 ──
const moveMode = ref('drag')   // drag = 照片上直接拖 | ai = 重新規劃動線
const aiView = ref('photo')    // photo = 照片標出問題 | edit = 平面圖拖曳 | 3d = 平面圖＋3D 並排 | compare = 生成後前後對照
const AI_VIEWS = [
  { key: 'photo', icon: 'mdi:image-outline', label: '照片' },
  { key: 'edit', icon: 'mdi:floor-plan', label: '平面圖' },
  { key: '3d', icon: 'mdi:cube-outline', label: '3D' },
]
const aiOpen = computed(() => tool.value === 'layout' && moveMode.value === 'ai')
const posKey = (list) => JSON.stringify((list || []).map(p => [p.id, p.x, p.y, p.w, p.h, p.rotation || 0]))
const layoutChanged = computed(() => posKey(editPlacements.value) !== posKey(photoDetection.value?.baseline))
function onPlacements(next) { editPlacements.value = next }
// 編輯器自己把家具推離門口／牆內緣的校正不收：照片裡家具本來就在那，不算使用者搬了
function onEditorPlacements(next, meta) { if (!meta?.auto) onPlacements(next) }

// 健檢跟平面圖步驟同一支 API，門窗用照片偵測到的
const before = ref(null)   // 照片原本擺法
const after = ref(null)    // 目前的建議擺法（有改動才有）
async function audit(placements) {
  const det = photoDetection.value
  const res = await jsonFetch('/api/fengshui/audit', {
    placements, room_w: roomW.value, room_d: roomD.value, room_type: roomTypeForPlan.value,
    doors: det.doors, windows: det.windows,
    rules: fengshuiEnabled.value ? fengshuiRulesFor(roomTypeForPlan.value) : undefined,
  })
  if (!res.ok) throw new Error(`${res.status}`)
  return res.json()
}
watch(photoDetection, () => { before.value = null; after.value = null; aiView.value = 'photo'; compare.value = null })
watch(aiOpen, async (open) => {
  if (!open || before.value || !photoDetection.value) return
  try { before.value = await audit(photoDetection.value.baseline) } catch { /* 健檢失敗不擋重排 */ }
}, { immediate: true })
let auditTimer = null
let auditSeq = 0
watch([editPlacements, aiOpen], () => {
  clearTimeout(auditTimer)
  const seq = ++auditSeq
  if (!aiOpen.value || !layoutChanged.value) { after.value = null; return }
  auditTimer = setTimeout(async () => {
    const r = await audit(editPlacements.value).catch(() => null)
    if (seq === auditSeq) after.value = r
  }, 400)
})

const baseById = computed(() => Object.fromEntries((photoDetection.value?.baseline || []).map(p => [p.id, p])))
const nameOf = (id) => (id === 'door' ? '門' : furnitureLabel(baseById.value[id]?.type || editPlacements.value.find(p => p.id === id)?.type || id))
const names = (ids) => [...new Set(ids.map(nameOf))].join('、')
const issuesBefore = computed(() => failingOf(before.value))
const issuesAfter = computed(() => failingOf(after.value))
const scores = computed(() => [
  ['風水', before.value?.fengshui?.score, after.value?.fengshui?.score],
  ['動線', before.value?.circulation?.score, after.value?.circulation?.score],
].filter(([, b]) => b != null))
const tone = (s) => (s == null ? '' : s >= 85 ? 'good' : s >= 60 ? 'mid' : 'bad')

// 每件被搬的家具：怎麼搬、因此解決了哪些問題
const changes = computed(() => {
  if (!layoutChanged.value) return []
  const stillBad = new Set(issuesAfter.value.map(f => f.key))
  return editPlacements.value.flatMap(p => {
    const b = baseById.value[p.id]
    if (!b || posKey([b]) === posKey([p])) return []
    const fixed = issuesBefore.value.filter(f => f.offenders.includes(p.id) && !stillBad.has(f.key)).map(f => f.label)
    return [{ id: p.id, ...describeMove(b, p, ['裡', '鏡頭方向']), fixed }]
  })
})
const movedIds = computed(() => changes.value.map(c => c.id))
const removed = computed(() => (layoutChanged.value
  ? Object.keys(baseById.value).filter(id => !editPlacements.value.some(p => p.id === id)) : []))
const miniPlan = computed(() => photoDetection.value && {
  room_w: roomW.value, room_d: roomD.value, placements: editPlacements.value,
  doors: photoDetection.value.doors, windows: photoDetection.value.windows,
})

// 照片上的框：紅 = 有問題、綠虛線 = 會被搬動（框的是原位置）
const photoBoxes = computed(() => {
  const bad = new Set(issuesBefore.value.flatMap(f => f.offenders))
  const moved = new Set(movedIds.value)
  return (photoDetection.value?.furniture_placements || [])
    .map((p, i) => ({ id: p.id || `item_${i}`, box: p.image_box, label: furnitureLabel(p.type) }))
    .filter(b => Array.isArray(b.box) && (bad.has(b.id) || moved.has(b.id)))
    .map(b => ({ ...b, bad: bad.has(b.id), moved: moved.has(b.id) }))
})
const boxStyle = ([x0, y0, x1, y1]) => ({
  left: `${x0 * 100}%`, top: `${y0 * 100}%`, width: `${(x1 - x0) * 100}%`, height: `${(y1 - y0) * 100}%`,
})

// 平面圖與 3D 共用照片偵測到的門窗，換成編輯器的 geometry 格式（side + 沿牆比例 + 公尺寬）
const WALL_TO_SIDE = { far: 'top', near: 'bottom', left: 'left', right: 'right' }
const photoGeometry = computed(() => {
  const det = photoDetection.value
  if (!det) return null
  const openings = [['door', det.doors], ['window', det.windows]].flatMap(([type, list]) => (list || [])
    .filter(o => WALL_TO_SIDE[o.wall])
    .map((o, i) => ({ id: `${type}_${i}`, type, side: WALL_TO_SIDE[o.wall], frac: o.pos ?? 0.5, width: o.width_m ?? 0.9, ref: o })))
  return { wallT: { top: 0.1, left: 0.1, right: 0.1, bottom: 0.1 }, openings }
})
// 使用者在平面圖上修正門窗（照片看不到的門多半是猜的）：寫回偵測結果，健檢跟著重算
function onOpeningChange(id, patch) {
  const o = photoGeometry.value?.openings.find(x => x.id === id)
  if (!o) return
  if (patch.frac != null) o.ref.pos = patch.frac
  if (patch.width != null) o.ref.width_m = patch.width
  Object.assign(o.ref, openingBox(o.ref.wall, o.ref.pos, o.ref.width_m, roomW.value, roomD.value), { assumed: false })
  reauditBefore()
}
let beforeSeq = 0
async function reauditBefore() {
  const seq = ++beforeSeq
  const r = await audit(photoDetection.value.baseline).catch(() => null)
  if (seq === beforeSeq && r) before.value = r
  if (layoutChanged.value) after.value = await audit(editPlacements.value).catch(() => after.value)
}
const scene3d = computed(() => ({ furniture_placements: editPlacements.value }))
const space3d = computed(() => ({ estimated_size: { width: roomW.value, depth: roomD.value } }))

const compare = ref(null)   // { before, after } 生成前後的圖
const split = ref(50)
async function applyLayout() {
  const base = currentVersion.value?.aligned ? currentVersion.value : photoVersions.value[0]
  const count = photoVersions.value.length
  await renderPhotoLayout()
  // 成功時也可能留「提醒」訊息（家具搬到拍不到的地方等），以有沒有多一個版本判斷
  if (photoVersions.value.length === count) return
  compare.value = { before: base.url, after: currentVersion.value.url }
  split.value = 50
  aiView.value = 'compare'
}

// ── 置換或刪除家具（圖上編輯）──
const canvasRef = ref(null)
const drawMode = ref('draw')
const brushSize = ref(35)
const eraserSize = ref(35)
const size = computed({
  get: () => (drawMode.value === 'erase' ? eraserSize.value : brushSize.value),
  set: (v) => { (drawMode.value === 'erase' ? eraserSize : brushSize).value = v },
})
const refineText = ref('')
const hasMask = computed(() => !!canvasRef.value?.hasMask)
async function onRefine() {
  if (busy.value || !hasMask.value || !refineText.value.trim()) return
  await refinePhoto(await canvasRef.value.getMaskBlob(), refineText.value)
  if (!photoLayoutError.value) refineText.value = ''
}

// ── 家具估價清單 ──
// 打開這一頁或換了版本就估目前這張（已估過的不重打）
watch([tool, photoCurrent], () => { if (tool.value === 'quote') quotePhoto() })
const quotation = computed(() => currentVersion.value?.quotation || null)
// 跟結果頁同一個家具推薦面板（含全新／二手切換）；報價記在各版本上，換款等選擇存回目前版本
function savePhotoQuote(q) {
  const idx = photoCurrent.value
  photoVersions.value = photoVersions.value.map((x, i) => (i === idx ? { ...x, quotation: q } : x))
}
</script>

<template>
  <!-- ══ 還沒有照片：只引導上傳 ══ -->
  <div v-if="!hasPhoto" class="ps-intro">
    <label class="drop" :class="{ busy }">
      <input type="file" accept="image/*" hidden :disabled="busy" @change="onFile" />
      <template v-if="!busy">
        <Icon icon="mdi:camera-outline" class="drop-icon" aria-hidden="true" />
        <span class="drop-label">先上傳你現在的房間照片</span>
        <small class="drop-hint">JPG、PNG、WebP，盡量拍到地板與整面牆</small>
        <span class="db-btn drop-btn">選擇照片</span>
      </template>
      <template v-else>
        <div class="spinner"></div>
        <span class="drop-hint">{{ photoBusy || 'AI 處理中…' }}</span>
      </template>
    </label>
    <p v-if="photoLayoutError" class="db-error">{{ photoLayoutError }}</p>
    <ul class="intro-features" aria-label="上傳後可以做的事">
      <li v-for="t in TOOLS" :key="t.key"><Icon :icon="t.icon" width="18" />{{ t.title }}</li>
    </ul>
  </div>

  <!-- ══ 有照片：功能列＋工作區 ══ -->
  <div v-else class="ps">
    <div class="ps-top">
      <nav class="ps-tabs" role="tablist" aria-label="功能">
        <button
          v-for="t in TOOLS" :key="t.key" type="button" role="tab" class="ps-tab"
          :class="{ active: tool === t.key }" :aria-selected="tool === t.key" @click="tool = t.key"
        >
          <Icon :icon="t.icon" width="20" />
          <span>{{ t.title }}</span>
        </button>
      </nav>
      <label class="change-photo" :class="{ disabled: busy }" title="換一張照片會重新開始">
        <!-- 確認放在 input 上：label 的 click 會再轉發一次給 input 並冒泡回 label，放 label 會跳兩次確認 -->
        <input
          type="file" accept="image/*" hidden :disabled="busy" @change="onFile"
          @click="e => confirmDiscard('換照片會清除目前所有版本，確定嗎？') || e.preventDefault()"
        />
        <Icon icon="mdi:camera-retake-outline" width="18" />換照片
      </label>
    </div>

    <p v-if="photoLayoutError" class="db-error ps-error">{{ photoLayoutError }}</p>

    <div class="ps-work">
      <!-- 左：大圖 -->
      <section class="ps-main">
        <div
          class="stage"
          :class="{
            'stage--canvas': tool === 'replace', 'stage--mover': tool === 'layout' && moveMode === 'drag',
            'stage--editor': aiOpen && (aiView === 'edit' || aiView === '3d'), 'stage--split': aiOpen && aiView === '3d',
          }"
        >
          <template v-if="aiOpen">
            <!-- 照片／平面圖／3D 切換：都看同一份 editPlacements，任一邊拖曳另一邊即時跟著動 -->
            <div v-if="aiView !== 'compare'" class="view-seg seg" role="radiogroup" aria-label="檢視方式">
              <button
                v-for="v in AI_VIEWS" :key="v.key" type="button" role="radio"
                :aria-checked="aiView === v.key" :class="{ active: aiView === v.key }" @click="aiView = v.key"
              ><Icon :icon="v.icon" aria-hidden="true" />{{ v.label }}</button>
            </div>
            <LayoutEditor
              v-if="aiView === 'edit' || aiView === '3d'"
              :placements="editPlacements"
              v-model:room-w="roomW"
              v-model:room-d="roomD"
              :room-type="roomTypeForPlan"
              :geometry="photoGeometry"
              :highlight="issuesAfter.flatMap(f => f.offenders)"
              @update:placements="onEditorPlacements"
              @opening-change="onOpeningChange"
            />
            <LayoutPreview3D
              v-if="aiView === '3d'"
              :scene-graph="scene3d"
              :space-info="space3d"
              :geometry="photoGeometry"
              editable
              @layout-changed="onPlacements"
            />
            <!-- 前後對照：新圖在下、原圖疊在上面只露出滑桿左邊 -->
            <div v-if="aiView === 'compare' && compare" class="photo-wrap">
              <img :src="compare.after" alt="新的家具位置" class="photo-img" />
              <img :src="compare.before" alt="" class="cmp-before" :style="{ clipPath: `inset(0 ${100 - split}% 0 0)` }" />
              <span class="cmp-line" :style="{ left: `${split}%` }" aria-hidden="true" />
              <span class="cmp-tag" aria-hidden="true">原本</span>
              <span class="cmp-tag cmp-tag--r" aria-hidden="true">新擺法</span>
              <input v-model.number="split" type="range" min="0" max="100" class="cmp-range" aria-label="拖曳比較原本與新擺法" />
            </div>
            <div v-else-if="aiView === 'photo' || aiView === 'compare'" class="photo-wrap">
              <img :src="photoVersions[0].url" alt="原照片" class="photo-img" />
              <span
                v-for="b in photoBoxes" :key="b.id" class="pbox"
                :class="{ bad: b.bad, moved: b.moved }" :style="boxStyle(b.box)"
              ><em>{{ b.label }}</em></span>
            </div>
          </template>
          <FurnitureMover
            v-else-if="tool === 'layout' && movePlan"
            :key="currentVersion.path"
            :image-url="currentVersion.url"
            :plan="movePlan"
            @applied="adoptPhotoMove"
            @close="tool = 'style'"
          />
          <RefineCanvas
            v-else-if="tool === 'replace'"
            ref="canvasRef" fill :image-url="currentVersion.url" :brush-size="size" :draw-mode="drawMode"
          />
          <img v-else :src="currentVersion.url" :alt="currentVersion.label" class="stage-img" />

          <div v-if="busy" class="ps-busy" role="status">
            <div class="spinner"></div>
            <p>{{ photoBusy || 'AI 處理中…' }}</p>
          </div>
        </div>

        <!-- 每次生成的版本，可以切回去比較或接著改 -->
        <div v-if="photoVersions.length > 1" class="versions" aria-label="版本">
          <button
            v-for="(v, i) in photoVersions" :key="v.path" type="button" class="ver"
            :class="{ active: i === photoCurrent }" :disabled="busy" :title="v.label"
            @click="photoCurrent = i"
          >
            <img :src="v.url" :alt="v.label" />
            <span>{{ v.label }}</span>
          </button>
        </div>
      </section>

      <!-- 右：控制欄 -->
      <aside class="ps-side">
        <!-- 修改風格 -->
        <template v-if="tool === 'style'">
          <label class="field-label" for="style-prompt">想要什麼風格？</label>
          <textarea
            id="style-prompt" v-model="photoStylePrompt" class="db-textarea style-prompt" rows="3"
            placeholder="用一句話描述你想要的樣子，例如：溫暖的木質感、明亮的白色系"
          />
          <button type="button" class="db-btn" :disabled="busy || !photoStylePrompt.trim()" @click="restylePhoto()">
            依描述生成
          </button>
          <p class="side-note">家具位置不變，只換裝潢風格。</p>

          <h3 class="side-title">或直接選一個風格</h3>
          <div class="swap-grid">
            <button
              type="button" class="swap-card generated" :class="{ active: photoCurrent === 0 }"
              :disabled="busy" title="回到原照片" @click="photoCurrent = 0"
            >
              <span class="swap-thumb"><img :src="photoVersions[0].url" alt="原照片" /></span>
              <span class="swap-label">原照片</span>
            </button>
            <button
              v-for="s in styles" :key="s.value" type="button" class="swap-card"
              :class="{ active: currentVersion.styleId === s.value, generated: styleVersionIndex(s.value) >= 0 }"
              :disabled="busy"
              :title="styleVersionIndex(s.value) >= 0 ? `${s.name}，已生成，點一下切換` : `${s.name}，點一下生成`"
              @click="restylePhoto(s.value)"
            >
              <span class="swap-thumb">
                <img v-if="styleThumb(s.value)" :src="styleThumb(s.value)" :alt="s.name" />
                <span v-else class="swap-thumb-empty">＋</span>
                <span v-if="styleVersionIndex(s.value) >= 0" class="swap-done" aria-label="已生成"><Icon icon="mdi:check" aria-hidden="true" /></span>
              </span>
              <span class="swap-label">{{ s.name }}</span>
            </button>
          </div>
        </template>

        <!-- 調整家具位置 -->
        <template v-else-if="tool === 'layout'">
          <div class="seg mode-seg" role="group" aria-label="調整方式">
            <button type="button" :class="{ active: moveMode === 'drag' }" :aria-pressed="moveMode === 'drag'" @click="moveMode = 'drag'">
              <Icon icon="mdi:cursor-move" aria-hidden="true" /> 照片上拖曳
            </button>
            <button type="button" :class="{ active: moveMode === 'ai' }" :aria-pressed="moveMode === 'ai'" @click="moveMode = 'ai'">
              <Icon icon="mdi:floor-plan" aria-hidden="true" /> 重新規劃動線
            </button>
          </div>

          <template v-if="moveMode === 'drag'">
            <p class="side-note">在圖上直接拖曳家具到新位置，可以一次搬好幾件，按「套用」後 AI 會補上原位置並融合光影。</p>
            <p class="side-note">想一次重排整間、看風水動線分數或 3D，改用「重新規劃動線」。</p>
            <p class="side-note">第一次會先辨識圖上的家具，約需 40 秒。每次套用都會多一個版本，可以從下方版本列切回去比較。</p>
          </template>

          <template v-else>
            <!-- 1. 先診斷 -->
            <section class="ai-step">
              <h3 class="step-title"><span class="step-no">1</span>現在的擺法</h3>
              <p v-if="!before" class="side-note">健檢中…</p>
              <template v-else>
                <div v-if="scores.length" class="scores">
                  <span v-for="[k, b] in scores" :key="k" class="score" :class="tone(b)"><b>{{ b }}</b>{{ k }}</span>
                </div>
                <ul v-if="issuesBefore.length" class="issues">
                  <li v-for="f in issuesBefore" :key="f.key">
                    <Icon icon="mdi:alert-circle-outline" aria-hidden="true" />{{ f.label }}<small>{{ names(f.offenders) }}</small>
                  </li>
                </ul>
                <p v-else class="ok-note"><Icon icon="mdi:check-circle-outline" aria-hidden="true" />沒有發現風水或動線問題</p>
              </template>
            </section>

            <!-- 2. AI 建議 -->
            <section class="ai-step">
              <h3 class="step-title"><span class="step-no">2</span>新的擺法</h3>
              <template v-if="!layoutChanged">
                <p class="side-note">讓 AI 依門窗、動線與風水重排同一組家具，或切到「平面圖」「3D」自己拖。</p>
                <label class="field-label" for="plan-prompt">想要怎樣的動線？（選填）</label>
                <textarea
                  id="plan-prompt" v-model="photoPlanPrompt" class="db-textarea" rows="2"
                  placeholder="例如：沙發靠窗、走道留寬一點、書桌不要背對門"
                />
                <div class="side-actions">
                  <button type="button" class="db-btn db-btn--ghost db-btn--sm" :disabled="busy" @click="autoRelayoutPhoto">
                    <Icon icon="mdi:auto-fix" aria-hidden="true" />AI 自動重排
                  </button>
                  <button type="button" class="db-btn db-btn--ghost db-btn--sm" @click="aiView = 'edit'">
                    <Icon icon="mdi:gesture-tap-hold" aria-hidden="true" />自己在平面圖上擺
                  </button>
                </div>
              </template>
              <template v-else>
                <div v-if="after && scores.length" class="scores">
                  <span v-for="[k, b, a] in scores" :key="k" class="score" :class="tone(a)">
                    <b><s>{{ b }}</s>→ {{ a }}</b>{{ k }}
                  </span>
                </div>
                <FengshuiMiniPlan
                  v-if="aiView !== 'edit'" :plan="miniPlan" :offenders="issuesAfter.flatMap(f => f.offenders)"
                  :moved="movedIds" :ghosts="movedIds.map(id => baseById[id])" photo
                />
                <ul class="changes">
                  <li v-for="c in changes" :key="c.id">
                    <strong>{{ c.label }}</strong>{{ c.text }}
                    <small v-if="c.fixed.length"><Icon icon="mdi:check" aria-hidden="true" />解決{{ c.fixed.join('、') }}</small>
                  </li>
                  <li v-if="removed.length" class="muted">沒排進去：{{ names(removed) }}</li>
                </ul>
                <ul v-if="issuesAfter.length" class="issues">
                  <li v-for="f in issuesAfter" :key="f.key">
                    <Icon icon="mdi:alert-circle-outline" aria-hidden="true" />還沒解決：{{ f.label }}<small>{{ names(f.offenders) }}</small>
                  </li>
                </ul>
                <p v-if="aiView === 'edit' || aiView === '3d'" class="side-note">平面圖上方是遠處的牆、下方靠近鏡頭；點一下家具可以旋轉或刪除，門窗也能沿牆拖到正確位置。</p>
                <div class="side-actions">
                  <button type="button" class="db-btn db-btn--ghost db-btn--sm" :disabled="busy" @click="autoRelayoutPhoto">
                    <Icon icon="mdi:refresh" aria-hidden="true" />AI 再排一次
                  </button>
                  <button type="button" class="db-btn db-btn--ghost db-btn--sm" :disabled="busy" title="回到照片原本的擺法" @click="resetPhotoLayout">
                    <Icon icon="mdi:restore" aria-hidden="true" />還原
                  </button>
                </div>
              </template>
            </section>

            <!-- 3. 在照片上搬過去 -->
            <section class="ai-step">
              <h3 class="step-title"><span class="step-no">3</span>在照片上搬過去</h3>
              <template v-if="aiView === 'compare'">
                <p class="side-note">拖曳圖上的分隔線，比較原本與新擺法。</p>
                <div class="side-actions">
                  <button type="button" class="db-btn db-btn--ghost db-btn--sm" @click="aiView = 'photo'">回到建議</button>
                  <button type="button" class="db-btn db-btn--sm" @click="tool = 'style'">接著換風格</button>
                </div>
              </template>
              <template v-else>
                <button type="button" class="db-btn" :disabled="busy || !layoutChanged" @click="applyLayout">
                  <Icon icon="mdi:image-auto-adjust" aria-hidden="true" />依新位置生成
                </button>
                <p class="side-note">沿用照片裡同一件家具重畫到新位置，牆面與其他部分鎖回原照片；某件對不上時那件改用剪貼，被照片邊緣切到的家具留在原位。約 1–2 分鐘。</p>
              </template>
            </section>
          </template>
        </template>

        <!-- 置換或刪除家具 -->
        <template v-else-if="tool === 'replace'">
          <div class="re-tools">
            <div class="seg" role="group" aria-label="工具">
              <button type="button" :class="{ active: drawMode === 'draw' }" @click="drawMode = 'draw'">畫筆</button>
              <button type="button" :class="{ active: drawMode === 'erase' }" @click="drawMode = 'erase'">橡皮擦</button>
            </div>
            <input v-model.number="size" type="range" min="5" max="120" step="5" class="re-slider" aria-label="筆刷大小" />
            <span class="re-size">{{ size }}px</span>
          </div>
          <button type="button" class="re-link" :disabled="!hasMask" @click="canvasRef?.clearMask()">清除塗抹</button>
          <template v-if="editableFurniture.length">
            <h3 class="side-title">快速圈選</h3>
            <div class="chips">
              <button
                v-for="f in editableFurniture" :key="f.id" type="button" class="chip"
                @click="canvasRef?.paintBox(f.box)"
              >{{ f.label }}</button>
            </div>
          </template>
          <label class="field-label" for="refine-text">要怎麼改？</label>
          <textarea
            id="refine-text" v-model="refineText" class="db-textarea" rows="2"
            :placeholder="hasMask ? '例如：刪除、換成淺灰布沙發' : '先在圖上圈出要改的家具'"
          />
          <button type="button" class="db-btn" :disabled="busy || !hasMask || !refineText.trim()" @click="onRefine">執行細節調整</button>
        </template>

        <!-- 家具估價清單 -->
        <QuotationPanel
          v-else :key="currentVersion.path" external class="ps-quote"
          :quotation-data="quotation" :loading="photoQuoting" :error="currentVersion.quoteError || ''"
          @update="savePhotoQuote" @refresh="quotePhoto(true)"
        />
      </aside>
    </div>
  </div>
</template>

<style scoped>
/* ── 上傳引導 ── */
.ps-intro { display: flex; flex-direction: column; gap: 1rem; padding-bottom: 1.5rem; }
.drop {
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 0.7rem;
  min-height: max(360px, calc(100vh - 360px));
  border: 2px dashed var(--db-accent); border-radius: 8px; background: var(--db-chip); cursor: pointer;
  transition: background 0.16s, border-color 0.16s;
}
.drop:hover:not(.busy) { background: var(--db-accent-soft); border-color: var(--db-accent); }
.drop.busy { cursor: progress; }
.drop-icon { font-size: 2.8rem; }
.drop-label { font-family: var(--db-font-display); font-size: 1.7rem; color: var(--db-text); }
.drop-hint { color: var(--db-text-soft); font-size: 0.9rem; }
.drop-btn { margin-top: 0.4rem; pointer-events: none; }
.intro-features { display: flex; justify-content: center; flex-wrap: wrap; gap: 0.5rem 1.5rem; margin: 0; padding: 0; list-style: none; }
.intro-features li { display: inline-flex; align-items: center; gap: 0.35rem; color: var(--db-text-soft); font-size: 0.9rem; }

/* ── 工作台：圖片優先，矮螢幕寧可捲一點也不壓扁圖 ── */
.ps {
  --ps-h: max(560px, calc(100vh - 230px));
  display: flex; flex-direction: column; gap: 0.75rem; height: var(--ps-h); padding-bottom: 0.75rem;
}
.ps-top { display: flex; align-items: center; gap: 1rem; flex-shrink: 0; }
.ps-tabs { flex: 1; display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0.5rem; }
.ps-tab {
  display: flex; align-items: center; justify-content: center; gap: 0.5rem;
  padding: 0.7rem 0.75rem; border: 1px solid #e5e1d8; border-radius: var(--db-radius-pill, 999px);
  background: #fff; color: var(--db-text); font: inherit; font-size: clamp(0.82rem, 1.1vw, 0.98rem); cursor: pointer; min-width: 0;
  transition: background 0.16s, border-color 0.16s, color 0.16s;
}
.ps-tab:hover:not(.active) { border-color: var(--db-accent); background: #f7f6f3; }
.ps-tab span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ps-tab.active { background: var(--db-accent); border-color: var(--db-accent); color: var(--db-on-accent, #fff); }
/* 換照片是次要動作：文字連結樣式，不跟四個功能長得一樣 */
.change-photo {
  flex-shrink: 0; display: inline-flex; align-items: center; gap: 0.3rem;
  color: var(--db-text-soft); font-size: 0.88rem; text-decoration: underline; text-underline-offset: 3px; cursor: pointer;
}
.change-photo:hover { color: var(--db-text); }
.change-photo.disabled { opacity: 0.4; pointer-events: none; }
.ps-error { margin: 0; }

.ps-work { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1fr) clamp(260px, 26vw, 380px); gap: 1.25rem; }
.ps-main { min-height: 0; display: flex; flex-direction: column; gap: 0.6rem; }
.stage {
  position: relative; flex: 1; min-height: 0; display: flex; align-items: center; justify-content: center;
  border-radius: 8px; background: var(--db-chip-soft); overflow: hidden;
}
.stage-img { max-width: 100%; max-height: 100%; object-fit: contain; }
.stage--canvas { background: #1a0d08; }
/* 圖下方還有分頁列與移動工具列，要先扣掉，圖才不會把工具列擠出框外 */
.stage--mover { align-items: stretch; overflow-y: auto; }
.stage--mover :deep(.fm-img) { max-height: calc(var(--ps-h) - 160px); }
/* AI 優化佈局：俯視編輯器撐滿整個框 */
.stage--editor { flex-direction: column; align-items: stretch; justify-content: flex-start; gap: 0.5rem; padding: 0.6rem; background: #fff; border: 1px solid #ebe7e0; overflow: auto; }
.stage--editor :deep(.editor) { flex: 1; min-height: 0; }
/* 平面圖＋3D 並排：平面圖只留畫布（家具面板收起來），3D 在右邊 */
.stage--split { display: grid; grid-template-columns: 1fr 1fr; grid-template-rows: auto minmax(0, 1fr); align-items: start; }
.stage--split .view-seg { grid-column: 1 / -1; }
.stage--split :deep(.palette) { display: none; }
.view-seg { display: inline-flex; align-self: center; justify-self: center; flex-shrink: 0; }
.view-seg button { display: inline-flex; align-items: center; gap: 0.3rem; padding: 0.4rem 0.9rem; }
.stage:not(.stage--editor) > .view-seg { position: absolute; top: 10px; left: 50%; transform: translateX(-50%); z-index: 2; background: #fff; }
.mode-seg { display: flex; }
.mode-seg button { flex: 1; display: inline-flex; align-items: center; justify-content: center; gap: 0.3rem; padding: 0.55rem 0.5rem; }
.side-actions .db-btn, .ps-side > .db-btn { gap: 0.35rem; }

/* ── 右側控制欄 ── */
.ps-side { min-height: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 0.7rem; padding-right: 2px; }
.field-label { font-size: 0.95rem; font-weight: 600; color: var(--db-text); }
.style-prompt { min-height: 96px; background: #fff; border: 2px solid var(--db-accent-ink); font-size: 0.95rem; }
.style-prompt:focus { outline: none; box-shadow: 0 0 0 3px var(--db-accent-soft); }
.side-title { margin: 0.4rem 0 0; font-family: var(--db-font-display); font-style: italic; font-weight: 500; font-size: 1.05rem; color: var(--db-text); }
.side-note { margin: 0; font-size: 0.82rem; color: var(--db-text-soft); line-height: 1.6; }
.side-actions { display: flex; gap: 0.5rem; }
.side-actions .db-btn { flex: 1; min-width: 0; }

/* AI 優化佈局：照片標框＋前後對照 */
.photo-wrap { position: relative; display: inline-block; max-width: 100%; line-height: 0; }
.photo-img { display: block; max-width: 100%; max-height: calc(var(--ps-h) - 150px); }
.pbox { position: absolute; border: 2px dashed var(--db-ok); border-radius: 4px; pointer-events: none; }
.pbox.bad { border-style: solid; border-color: var(--db-danger); background: rgba(180, 68, 58, 0.12); }
.pbox em {
  position: absolute; top: 0; left: 0; padding: 0.15rem 0.4rem; border-bottom-right-radius: 4px;
  background: var(--db-ok); color: #fff; font-style: normal; font-size: 0.72rem; line-height: 1.2; white-space: nowrap;
}
.pbox.bad em { background: var(--db-danger); }
.cmp-before { position: absolute; inset: 0; width: 100%; height: 100%; }
.cmp-line {
  position: absolute; top: 0; bottom: 0; width: 2px; transform: translateX(-1px);
  background: #fff; box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.18); pointer-events: none;
}
.cmp-line::after {
  content: '⇆'; position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%);
  display: grid; place-items: center; width: 34px; height: 34px; border-radius: 50%;
  background: #fff; color: var(--db-text); font-size: 1rem; line-height: 1; box-shadow: 0 2px 6px rgba(0, 0, 0, 0.25);
}
.cmp-tag {
  position: absolute; top: 10px; left: 10px; padding: 0.25rem 0.6rem; border-radius: 999px;
  background: rgba(0, 0, 0, 0.55); color: #fff; font-size: 0.75rem; line-height: 1.2; pointer-events: none;
}
.cmp-tag--r { left: auto; right: 10px; }
.cmp-range { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: ew-resize; }
.photo-wrap:has(.cmp-range:focus-visible) .cmp-line::after { outline: 2px solid var(--db-accent-ink); outline-offset: 2px; }

.ai-step { display: flex; flex-direction: column; gap: 0.55rem; padding-bottom: 0.9rem; border-bottom: 1px solid var(--db-line); }
.ai-step:last-child { border-bottom: none; }
.step-title { display: flex; align-items: center; gap: 0.5rem; margin: 0; font-family: var(--db-font-display); font-style: italic; font-weight: 500; font-size: 1.05rem; }
.step-no {
  display: grid; place-items: center; width: 22px; height: 22px; border-radius: 50%;
  background: var(--db-ink); color: #fff; font-family: var(--db-font-body); font-style: normal; font-size: 0.75rem;
}
.scores { display: flex; gap: 0.5rem; }
.score {
  flex: 1; display: flex; flex-direction: column; align-items: center; padding: 0.45rem 0.3rem;
  border-radius: 8px; background: var(--db-chip-soft); color: var(--db-text-soft); font-size: 0.75rem;
}
.score b { font-family: var(--db-font-num, inherit); font-size: 1.45rem; line-height: 1.15; color: var(--db-text); }
.score s { margin-right: 0.3rem; font-size: 0.9rem; color: var(--db-text-soft); }
.score.good b { color: var(--db-ok); }
.score.mid b { color: var(--db-accent-ink); }
.score.bad b { color: var(--db-danger); }
.issues, .changes { display: flex; flex-direction: column; gap: 0.35rem; margin: 0; padding: 0; list-style: none; font-size: 0.85rem; }
.issues li { display: flex; flex-wrap: wrap; align-items: center; gap: 0.3rem; color: var(--db-danger); }
.issues small, .changes small { color: var(--db-text-soft); font-size: 0.78rem; }
.changes li { line-height: 1.5; }
.changes strong { margin-right: 0.4rem; color: var(--db-ok); }
.changes small { display: flex; align-items: center; gap: 0.2rem; color: var(--db-ok); }
.changes .muted { color: var(--db-text-soft); font-size: 0.8rem; }
.ok-note { display: flex; align-items: center; gap: 0.3rem; margin: 0; color: var(--db-ok); font-size: 0.88rem; }
.ai-step .db-btn { gap: 0.35rem; }

/* 一鍵換風格卡片（同 StepResult，改成直排網格） */
.swap-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0.5rem; }
.swap-card {
  display: flex; flex-direction: column; align-items: center; gap: 0.3rem; min-width: 0;
  padding: 0; border: none; background: none; font-family: var(--db-font-body); cursor: pointer;
}
.swap-thumb {
  position: relative; display: grid; place-items: center; width: 100%; aspect-ratio: 1;
  border-radius: 12px; overflow: hidden; border: 2px solid var(--db-line); background: #f5f3ee;
  transition: border-color 0.16s, box-shadow 0.16s, transform 0.16s;
}
.swap-thumb img { width: 100%; height: 100%; object-fit: cover; display: block; }
.swap-thumb-empty { font-size: 1.4rem; color: var(--db-placeholder); }
.swap-done {
  position: absolute; top: 4px; right: 4px; width: 18px; height: 18px; border-radius: 50%;
  display: grid; place-items: center; background: var(--db-accent); color: #fff; font-size: 0.7rem; line-height: 1;
}
.swap-card:hover:not(:disabled) .swap-thumb { border-color: var(--db-accent); }
.swap-card.active .swap-thumb { border-color: var(--db-accent); box-shadow: 0 0 0 3px var(--db-accent-soft); }
.swap-label { font-size: 0.78rem; color: var(--db-text-soft); text-align: center; line-height: 1.3; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 100%; }
.swap-card.active .swap-label { color: var(--db-text); font-weight: 600; }
.swap-card:disabled { opacity: 0.6; cursor: not-allowed; }

/* 圖上編輯工具（同 RefineEditor） */
.re-tools { display: flex; flex-wrap: wrap; align-items: center; gap: 0.6rem; }
.seg { display: inline-flex; border-radius: 6px; overflow: hidden; background: var(--db-chip-soft); }
.seg button { padding: 0.4rem 0.9rem; border: none; background: none; color: var(--db-text-soft); font-size: 0.88rem; cursor: pointer; }
.seg button.active { background: var(--db-accent); color: var(--db-on-accent, #fff); cursor: default; }
.seg button:not(.active):hover { background: var(--db-chip); }
.re-slider { flex: 1; min-width: 80px; accent-color: var(--db-accent); }
.re-size { min-width: 3.2em; font-size: 0.8rem; color: var(--db-text-soft); font-variant-numeric: tabular-nums; }
.re-link {
  align-self: flex-start; border: none; background: none; padding: 0; color: var(--db-accent-deep); font-size: 0.85rem;
  text-decoration: underline; text-underline-offset: 3px; cursor: pointer;
}
.re-link:disabled { opacity: 0.4; cursor: not-allowed; text-decoration: none; }
.chips { display: flex; flex-wrap: wrap; gap: 0.4rem; }
.chip {
  padding: 0.25rem 0.7rem; border: 1px solid #e2ddd4; border-radius: 999px; background: #fff;
  font: inherit; font-size: 0.82rem; cursor: pointer;
}
.chip:hover { border-color: var(--db-accent); }

/* ── 版本 ── */
.versions { display: flex; gap: 0.5rem; overflow-x: auto; flex-shrink: 0; padding-bottom: 2px; }
.ver {
  flex: 0 0 auto; display: flex; flex-direction: column; gap: 2px; width: 88px; padding: 3px;
  border: 2px solid transparent; border-radius: 8px; background: #fff; cursor: pointer; text-align: left;
}
.ver img { width: 100%; height: 46px; object-fit: cover; border-radius: 5px; }
.ver span { font-size: 0.7rem; color: var(--db-text-soft); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ver.active { border-color: var(--db-accent); }

/* ── 處理中 ── */
.ps-busy {
  position: absolute; inset: 0; z-index: 5; display: flex; flex-direction: column; align-items: center; justify-content: center;
  gap: 0.5rem; background: rgba(255, 255, 255, 0.7); backdrop-filter: blur(2px);
}
.ps-busy p { margin: 0; padding: 0.3rem 0.9rem; border-radius: 999px; background: rgba(255, 255, 255, 0.9); font-weight: 600; }
.spinner {
  width: 34px; height: 34px; border-radius: 50%; border: 3px solid #e5e1d8; border-top-color: var(--db-accent);
  animation: spin 0.9s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }

/* 中等寬度：並排太擠，平面圖在上、3D 在下 */
@media (max-width: 1100px) {
  .stage--split { grid-template-columns: 1fr; grid-template-rows: none; }
}
@media (max-width: 760px) {
  .ps { height: auto; }
  .ps-top { flex-direction: column; align-items: stretch; }
  .ps-work { grid-template-columns: 1fr; }
  /* 手機：分頁一列四格（圖示在上），看圖時不留灰邊，只有畫筆／移動需要畫布高度 */
  .ps-tabs { grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0.35rem; }
  .ps-tab { flex-direction: column; gap: 0.15rem; padding: 0.5rem 0.25rem; border-radius: 12px; font-size: 0.75rem; }
  .stage { min-height: 0; }
  .stage--canvas, .stage--mover { min-height: 360px; }
  .stage--editor { min-height: 420px; }
  .stage--split { grid-template-columns: 1fr; }
  .swap-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); }
  .ps-side { overflow: visible; }
}
</style>
