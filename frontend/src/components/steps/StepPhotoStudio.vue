<script setup>
/**
 * 照片入口（租屋族）。還沒上傳時只引導上傳；上傳後白卡最上方是四個功能（修改風格、調整家具位置、
 * 置換或刪除家具、家具估價清單），不必照順序。每個功能都是左邊大圖、右邊控制欄，
 * 版面沿用其他入口的同一功能。每個動作都以目前這一版為底產生新版本。
 */
import { ref, computed, watch, defineAsyncComponent } from 'vue'
import { Icon } from '@iconify/vue'
import LayoutEditor from '@/components/LayoutEditor.vue'
import ViewToggle from '@/components/ViewToggle.vue'
import RefineCanvas from '@/components/RefineCanvas.vue'
import QuotationPanel from '@/components/QuotationPanel.vue'
import { useDesignFlow } from '@/composables/useDesignFlow'
import { isEdgeCut } from '@/composables/design-flow/photoLayout'
import { fengshuiRulesFor, failingOf, describeMove, openingBox } from '@/composables/design-flow/fengshui'
import { jsonFetch } from '@/config/api'
import { furnitureLabel } from '@/config/furniture'
import { fitPhotoCamera } from '@/utils/photoProjection'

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

// ── 調整家具位置：照片／2D 平面／3D 立體三種檢視都能直接拖，共用同一份 editPlacements；
//    右欄可依需求或一鍵讓 AI 規劃動線；最後只有一個「依新位置生成」
//    （後端 /api/photo-move，預設重畫原家具的 regen 版，對不上的那件退回剪貼）＋前後對照 ──
const stageView = ref('photo')   // photo | 2d | 3d
const STAGE_VIEWS = [
  { key: 'photo', label: '照片', icon: 'mdi:image-outline' },
  { key: '2d', num: '2D', label: '平面', icon: 'mdi:floor-plan' },
  { key: '3d', num: '3D', label: '立體', icon: 'mdi:cube-outline' },
]
const showCompare = ref(false)   // 照片檢視下顯示生成前後對照
const layoutOpen = computed(() => tool.value === 'layout' && !!photoDetection.value)
const planView = computed(() => layoutOpen.value && stageView.value !== 'photo')
watch(stageView, () => { showCompare.value = false })
const posKey = (list) => JSON.stringify((list || []).map(p => [p.id, p.x, p.y, p.w, p.h, p.rotation || 0]))
const layoutChanged = computed(() => posKey(editPlacements.value) !== posKey(photoDetection.value?.baseline))
function onPlacements(next) { editPlacements.value = next }
// 編輯器自己把家具推離門口／牆內緣的校正不收：照片裡家具本來就在那，不算使用者搬了
function onEditorPlacements(next, meta) { if (!meta?.auto) onPlacements(next) }

// 健檢跟平面圖步驟同一支 API，門窗用照片偵測到的
const before = ref(null)   // 照片原本擺法
const after = ref(null)    // 目前的建議擺法（有改動才有）
const auditFailed = ref(false)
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
watch(photoDetection, () => { before.value = null; after.value = null; stageView.value = 'photo'; showCompare.value = false; compare.value = null })
watch(layoutOpen, async (open) => {
  if (!open || before.value || !photoDetection.value) return
  auditFailed.value = false
  try { before.value = await audit(photoDetection.value.baseline) } catch { auditFailed.value = true /* 健檢失敗不擋重排 */ }
}, { immediate: true })
let auditTimer = null
let auditSeq = 0
watch([editPlacements, layoutOpen], () => {
  clearTimeout(auditTimer)
  const seq = ++auditSeq
  if (!layoutOpen.value || !layoutChanged.value) { after.value = null; return }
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
const shownIssues = computed(() => (layoutChanged.value && after.value ? issuesAfter.value : issuesBefore.value))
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

// ── 照片上拖家具：框的位移用近似相機換算成平面圖位移，反過來 2D／3D 改的位置也畫回照片上 ──
// 底圖用跟生成同一張（換過風格但構圖沒變的版本，或原照片），偵測框才對得上
const layoutBase = computed(() => (currentVersion.value?.aligned ? currentVersion.value : photoVersions.value[0]))
const photoAspect = ref(4 / 3)
function onPhotoLoad(e) {
  const im = e.target
  if (im.naturalWidth && im.naturalHeight) photoAspect.value = im.naturalWidth / im.naturalHeight
}
const detById = computed(() => Object.fromEntries(
  (photoDetection.value?.furniture_placements || []).map((p, i) => [p.id || `item_${i}`, p]),
))
const cam = computed(() => fitPhotoCamera(
  Object.entries(detById.value)
    .filter(([id, d]) => Array.isArray(d.image_box) && baseById.value[id])
    .map(([id, d]) => ({ box: d.image_box, p: baseById.value[id] })),
  roomW.value, roomD.value, photoAspect.value,
))
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v))
// 目前位置在照片上的框：沒動的就是偵測框；動過的依遠近縮放、平移
function boxNow(id, p) {
  const box = detById.value[id]?.image_box
  const b = baseById.value[id]
  if (!box || !b || posKey([b]) === posKey([p])) return box
  const i0 = cam.value.toImage(b), i1 = cam.value.toImage(p)
  const k = clamp(i0.z / i1.z, 0.3, 3)
  const w = (box[2] - box[0]) * k, h = (box[3] - box[1]) * k
  const u = (box[0] + box[2]) / 2 + (i1.u - i0.u), v = box[3] + (i1.v - i0.v)
  return [u - w / 2, v - h, u + w / 2, v]
}
const photoBoxes = computed(() => {
  const issues = layoutChanged.value && after.value ? issuesAfter.value : issuesBefore.value
  const bad = new Set(issues.flatMap(f => f.offenders))
  const moved = new Set(movedIds.value)
  return editPlacements.value.flatMap((p) => {
    const d = detById.value[p.id]
    if (!Array.isArray(d?.image_box)) return []   // 照片拍不到的家具只能在 2D／3D 搬
    return [{
      id: p.id, label: furnitureLabel(p.type), box: boxNow(p.id, p), ghost: moved.has(p.id) ? d.image_box : null,
      bad: bad.has(p.id), moved: moved.has(p.id), locked: isEdgeCut(d.image_box),
    }]
  })
})
const boxStyle = ([x0, y0, x1, y1]) => ({
  left: `${x0 * 100}%`, top: `${y0 * 100}%`, width: `${(x1 - x0) * 100}%`, height: `${(y1 - y0) * 100}%`,
})
const photoWrap = ref(null)
let pdrag = null
function onBoxDown(b, e) {
  if (b.locked || busy.value || !photoWrap.value) return
  e.preventDefault()
  pdrag = {
    id: b.id, rect: photoWrap.value.getBoundingClientRect(), sx: e.clientX, sy: e.clientY,
    u0: (b.box[0] + b.box[2]) / 2, v0: b.box[3], p0: editPlacements.value.find(p => p.id === b.id),
  }
  window.addEventListener('pointermove', onBoxMove)
  window.addEventListener('pointerup', onBoxUp)
}
function onBoxMove(e) {
  if (!pdrag) return
  const { rect, p0, u0, v0 } = pdrag
  const f0 = cam.value.toFloor(u0, v0)
  const f1 = cam.value.toFloor(u0 + (e.clientX - pdrag.sx) / rect.width, v0 + (e.clientY - pdrag.sy) / rect.height)
  const x = clamp(p0.x + f1.cx - f0.cx, 0, 1 - p0.w)
  const y = clamp(p0.y + f1.front - f0.front, 0, 1 - p0.h)
  editPlacements.value = editPlacements.value.map(p => (p.id === pdrag.id ? { ...p, x: +x.toFixed(4), y: +y.toFixed(4) } : p))
}
function onBoxUp() {
  pdrag = null
  window.removeEventListener('pointermove', onBoxMove)
  window.removeEventListener('pointerup', onBoxUp)
}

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
  const base = layoutBase.value
  const count = photoVersions.value.length
  await renderPhotoLayout()
  // 成功時也可能留「提醒」訊息（家具搬到拍不到的地方等），以有沒有多一個版本判斷
  if (photoVersions.value.length === count) return
  compare.value = { before: base.url, after: currentVersion.value.url }
  split.value = 50
  stageView.value = 'photo'
  showCompare.value = true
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
        <!-- 照片／2D 平面／3D 立體：調整家具位置時一直都在，跟平面圖步驟同一組切換 -->
        <div v-if="layoutOpen" class="stage-head">
          <ViewToggle v-model="stageView" :modes="STAGE_VIEWS" />
        </div>
        <div
          class="stage"
          :class="{
            'stage--canvas': tool === 'replace',
            'stage--editor': planView && stageView === '2d', 'stage--3d': planView && stageView === '3d',
          }"
        >
          <LayoutEditor
            v-if="planView && stageView === '2d'"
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
            v-else-if="planView"
            :scene-graph="scene3d"
            :space-info="space3d"
            :geometry="photoGeometry"
            editable
            @layout-changed="onPlacements"
          />
          <template v-else-if="layoutOpen">
            <!-- 前後對照：新圖在下、原圖疊在上面只露出滑桿左邊 -->
            <div v-if="showCompare && compare" class="photo-wrap">
              <img :src="compare.after" alt="新的家具位置" class="photo-img" />
              <img :src="compare.before" alt="" class="cmp-before" :style="{ clipPath: `inset(0 ${100 - split}% 0 0)` }" />
              <span class="cmp-line" :style="{ left: `${split}%` }" aria-hidden="true" />
              <span class="cmp-tag" aria-hidden="true">原本</span>
              <span class="cmp-tag cmp-tag--r" aria-hidden="true">新擺法</span>
              <input v-model.number="split" type="range" min="0" max="100" class="cmp-range" aria-label="拖曳比較原本與新擺法" />
            </div>
            <!-- 照片上直接拖家具框：白框可拖、綠框是搬過的（虛線是原位置）、紅框有風水或動線問題 -->
            <div v-else ref="photoWrap" class="photo-wrap">
              <img :src="layoutBase.url" alt="房間照片" class="photo-img" draggable="false" @load="onPhotoLoad" />
              <span v-for="b in photoBoxes.filter(x => x.ghost)" :key="'g' + b.id" class="pbox ghost" :style="boxStyle(b.ghost)" aria-hidden="true" />
              <span
                v-for="b in photoBoxes" :key="b.id" class="pbox"
                :class="{ bad: b.bad, moved: b.moved, locked: b.locked }" :style="boxStyle(b.box)"
                :title="b.locked ? `${b.label}只拍到一部分，不能搬` : `拖曳搬動${b.label}`"
                @pointerdown="onBoxDown(b, $event)"
              ><em>{{ b.label }}</em></span>
            </div>
          </template>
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
          <p class="side-lead"><Icon icon="mdi:gesture-tap-hold" aria-hidden="true" />在左邊的照片、2D 或 3D 上直接拖家具，三邊會同步。</p>

          <section class="ai-step">
            <h3 class="step-title">動線規劃</h3>
            <label class="field-label" for="plan-prompt">說說你的需求</label>
            <textarea
              id="plan-prompt" v-model="photoPlanPrompt" class="db-textarea" rows="2"
              placeholder="例如：床不要對門、書桌靠窗、走道寬一點"
            />
            <div class="side-actions">
              <button
                type="button" class="db-btn db-btn--ghost db-btn--sm"
                :disabled="busy || !photoPlanPrompt.trim()" @click="autoRelayoutPhoto(photoPlanPrompt)"
              ><Icon icon="mdi:text-box-edit-outline" aria-hidden="true" />依需求重新規劃</button>
              <button type="button" class="db-btn db-btn--ghost db-btn--sm" :disabled="busy" @click="autoRelayoutPhoto('')">
                <Icon icon="mdi:auto-fix" aria-hidden="true" />AI 自動規劃
              </button>
            </div>
          </section>

          <section class="ai-step">
            <h3 class="step-title">
              擺法評分
              <button v-if="layoutChanged" type="button" class="re-link step-aside" :disabled="busy" title="回到照片原本的擺法" @click="resetPhotoLayout">
                <Icon icon="mdi:restore" aria-hidden="true" />還原
              </button>
            </h3>
            <p v-if="!before" class="side-note">{{ auditFailed ? '評分暫時無法使用，仍可直接拖曳或規劃。' : '評分中…' }}</p>
            <div v-else-if="scores.length" class="scores">
              <span v-for="[k, b, a] in scores" :key="k" class="score" :class="tone(layoutChanged && a != null ? a : b)">
                <b v-if="layoutChanged && a != null"><s>{{ b }}</s>→ {{ a }}</b><b v-else>{{ b }}</b>{{ k }}
              </span>
            </div>
            <ul v-if="changes.length || removed.length" class="changes">
              <li v-for="c in changes" :key="c.id">
                <strong>{{ c.label }}</strong>{{ c.text }}
                <small v-if="c.fixed.length"><Icon icon="mdi:check" aria-hidden="true" />解決{{ c.fixed.join('、') }}</small>
              </li>
              <li v-if="removed.length" class="muted">沒排進去：{{ names(removed) }}</li>
            </ul>
            <details v-if="shownIssues.length" class="issue-details">
              <summary>{{ layoutChanged && after ? '還有' : '目前有' }} {{ shownIssues.length }} 個問題</summary>
              <ul class="issues">
                <li v-for="f in shownIssues" :key="f.key">
                  <Icon icon="mdi:alert-circle-outline" aria-hidden="true" />{{ f.label }}<small>{{ names(f.offenders) }}</small>
                </li>
              </ul>
            </details>
            <p v-else-if="before" class="ok-note"><Icon icon="mdi:check-circle-outline" aria-hidden="true" />沒有發現風水或動線問題</p>
          </section>

          <section class="ai-step">
            <template v-if="showCompare && stageView === 'photo'">
              <p class="side-note">拖曳圖上的分隔線，比較原本與新擺法。</p>
              <div class="side-actions">
                <button type="button" class="db-btn db-btn--ghost db-btn--sm" @click="showCompare = false">回到編輯</button>
                <button type="button" class="db-btn db-btn--sm" @click="tool = 'style'">接著換風格</button>
              </div>
            </template>
            <template v-else>
              <button type="button" class="db-btn" :disabled="busy || !layoutChanged" @click="applyLayout">
                <Icon icon="mdi:image-auto-adjust" aria-hidden="true" />依新位置生成
              </button>
              <p class="side-note">{{ layoutChanged ? '把照片裡的家具搬到新位置，房間其他部分不變，約 1–2 分鐘。' : '先拖動家具或讓 AI 規劃，再按這裡生成。' }}</p>
            </template>
          </section>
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
/* AI 優化佈局：俯視編輯器撐滿整個框 */
.stage-head { display: flex; justify-content: flex-end; flex-shrink: 0; }
.stage--editor { align-items: stretch; padding: 0.6rem; background: #fff; border: 1px solid #ebe7e0; overflow: auto; }
/* 3D 立體：畫布撐滿大圖區（元件預設 4:3，這裡改成跟框一樣高） */
.stage--3d { align-items: stretch; }
.stage--3d :deep(.layout-3d-wrap) { flex: 1; min-width: 0; }
.stage--3d :deep(.layout-3d-canvas) { flex: 1; min-height: 0; aspect-ratio: auto; }
.stage--editor :deep(.editor) { flex: 1; min-height: 0; }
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
.pbox {
  position: absolute; border: 2px solid rgba(255, 255, 255, 0.95); border-radius: 4px;
  box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.3); background: rgba(255, 255, 255, 0.06); cursor: grab; touch-action: none;
}
.pbox:hover { background: rgba(255, 255, 255, 0.18); }
.pbox:active { cursor: grabbing; }
.pbox.moved { border-color: var(--db-ok); background: rgba(80, 140, 90, 0.16); }
.pbox.bad { border-color: var(--db-danger); background: rgba(180, 68, 58, 0.14); }
.pbox.locked { cursor: not-allowed; opacity: 0.55; }
.pbox.ghost { border: 2px dashed rgba(255, 255, 255, 0.85); background: rgba(0, 0, 0, 0.12); box-shadow: none; pointer-events: none; }
.pbox em {
  position: absolute; top: 0; left: 0; padding: 0.15rem 0.4rem; border-bottom-right-radius: 4px; pointer-events: none;
  background: rgba(28, 24, 18, 0.7); color: #fff; font-style: normal; font-size: 0.72rem; line-height: 1.2; white-space: nowrap;
}
.pbox.moved em { background: var(--db-ok); }
.pbox.bad em { background: var(--db-danger); }
.photo-img { user-select: none; }
.side-lead { display: flex; gap: 0.4rem; margin: 0; font-size: 0.85rem; line-height: 1.55; color: var(--db-text); }
.side-lead svg { flex-shrink: 0; margin-top: 0.2rem; }
.step-aside { margin-left: auto; display: inline-flex; align-items: center; gap: 0.2rem; font-family: var(--db-font-body); font-style: normal; font-size: 0.8rem; }
.issue-details summary { cursor: pointer; font-size: 0.82rem; color: var(--db-danger); }
.issue-details .issues { margin-top: 0.4rem; }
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

@media (max-width: 760px) {
  .ps { height: auto; }
  .ps-top { flex-direction: column; align-items: stretch; }
  .ps-work { grid-template-columns: 1fr; }
  /* 手機：分頁一列四格（圖示在上），看圖時不留灰邊，只有畫筆／移動需要畫布高度 */
  .ps-tabs { grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0.35rem; }
  .ps-tab { flex-direction: column; gap: 0.15rem; padding: 0.5rem 0.25rem; border-radius: 12px; font-size: 0.75rem; }
  .stage { min-height: 0; }
  .stage--canvas { min-height: 360px; }
  .stage--editor, .stage--3d { min-height: 420px; }
  .swap-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); }
  .ps-side { overflow: visible; }
}
</style>
