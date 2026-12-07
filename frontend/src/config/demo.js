// DEMO 模式：使用範例照片時，生成與換風格直接回傳預先生成的圖，不打後端
import { ref } from 'vue'
import detectRooms from './demoDetectRooms.json'
import parseRooms from './demoParseRooms.json'
import gens from './demoGen.json'
import { DEMO_PROMPTS } from './demoPrompts'
import { authFetch } from './api'   // api.js 也 import 本檔；只在呼叫時用到，循環引用沒問題

export const DEMO_MODE = import.meta.env.VITE_DEMO_MODE !== '0'   // demo branch 預設開，要關設 VITE_DEMO_MODE=0
export const demoPhoto = ref(false)   // 目前上傳的是範例照片
export const DEMO_PHOTO_PATH = 'demo/living_room.jpg'
// 照片入口：上傳的檔名是範例照（test1～3）時，選的風格回錄好的 Gemini 結果（public/demo/photo/<照片>_<風格>.webp）
export const demoPhotoName = ref('')
const RECORDED_PHOTOS = ['test1', 'test2', 'test3']
const RECORDED_STYLES = ['modern', 'country', 'classic', 'nordic', 'industrial', 'japanese', 'american', 'luxury']

// DEMO 模式下不管上傳哪張平面圖，都直接用預先解析好的結果（不上傳、不辨識）
export const DEMO_PLAN_PATH = new URL('/demo/floorplan.png', location.origin).href   // 放在前端 public，別台電腦也有
export const isDemoPlan = () => DEMO_MODE
export const demoPlan = ref(false)

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
// fixture 裡的 /demo/... 是前端自己的靜態檔，補成目前網站的完整網址（不依賴任何人的後端或 artifacts/）
const json = (body) => new Response(JSON.stringify(body).replaceAll('"/demo/', `"${location.origin}/demo/`),
  { status: 200, headers: { 'Content-Type': 'application/json' } })

// 客廳假健檢：房間（尺寸）→ 調整前的家具；復原回那組家具就又變差
const fixedRooms = new Map()
const roomKey = (d) => `${d.room_w}|${d.room_d}`
const placementsKey = (ps) => JSON.stringify(ps.map((p) => [p.id, p.x, p.y]))
// 沙發當風水違規、另一件（茶几優先）當擋門
function demoOffenders(ps) {
  const sofa = ps.find((p) => p.type.includes('sofa')) || ps[0]
  const other = ps.find((p) => p !== sofa && /table/.test(p.type)) || ps.find((p) => p !== sofa) || sofa
  return [...new Set([sofa.id, other.id])]
}
async function fakeAudit(data) {
  const res = await authFetch('/api/fengshui/audit', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  })
  const real = res.ok ? await res.json() : {}
  const pre = fixedRooms.get(roomKey(data))
  const good = pre != null && pre !== placementsKey(data.placements)
  const [sofa, other] = demoOffenders(data.placements)
  const passed = (real.fengshui?.rules || []).filter((r) => r.trigger !== 'sofa_not_back_to_window')
    .map((r) => ({ ...r, status: 'pass', offenders: [] }))
  const sofaRule = { trigger: 'sofa_not_back_to_window', label: '沙發不背窗', status: good ? 'pass' : 'fail',
    offenders: good ? [] : [sofa], reason: '沙發背後是窗，坐著背後無靠，風水上稱「背後無靠山」。',
    remedy: '把沙發移到實牆前，或在沙發後加矮櫃當靠山。' }
  return {
    ...real,
    fengshui: { ...real.fengshui, score: good ? 96 : 90, rules: [sofaRule, ...passed] },
    circulation: { ...real.circulation, score: good ? 92 : 40, issues: good ? [] : [{
      kind: 'door_blocked', offenders: [other ?? sofa],
      message: '門口前方被家具擋住，進出要側身繞過。', remedy: '把家具往內移，門前留 80 公分以上通道。' }] },
  }
}

// 平面圖入口各房間：範例 prompt × 三種風格參考圖，圖在 public/demo/gen/<房間>_<prompt>_<風格>.webp
// 整層生成每間都送同一個 prompt 與風格，拿到的就是同一組（以客廳那張為風格參考生成）
const VARIANT_ROOMS = ['room_1', 'room_2', 'room_5', 'room_6', 'room_7', 'room_8', 'room_9', 'room_10']
// 每個 prompt 的三種風格取客廳推薦卡前幾名（第一個是預設選取的）
const VARIANTS = {
  'kids-warm': ['country', 'modern', 'american'],
  'small-bright': ['modern', 'american', 'nordic', 'classic', 'japanese', 'luxury'],   // 後三個補「一鍵換風格」那排
  cafe: ['industrial', 'country', 'american'],
}
// 這個 prompt 沒錄的風格就借同房間其他 prompt 的同風格圖，換風格才不會換回同一張
const pickVariant = (pid, s) => VARIANTS[pid].includes(s) ? [pid, s]
  : Object.entries(VARIANTS).find(([, ss]) => ss.includes(s))?.map((x, i) => (i ? s : x)) || [pid, VARIANTS[pid][0]]

// fixture 是在 Windows 錄的，*_path 都是本機反斜線路徑、檔案也不在伺服器上，送回後端會被判路徑不合法
const stripLocalPaths = (o) => JSON.parse(JSON.stringify(o), (k, v) =>
  typeof v === 'string' && (v.includes('\\') || /^[A-Za-z]:/.test(v)) ? undefined : v)

// 錄好的結果：圖上傳一份到後端換成合法路徑（換風格、報價、搬家具要用），同時假裝生成 5～7 秒
async function canned(hit, imgUrl, styleId) {
  const url = new URL(imgUrl, location.origin).href
  const blob = await (await fetch(url)).blob()
  if (!blob.type.startsWith('image/')) return null   // 圖還沒錄（dev server 回 index.html）就照常打後端
  const body = new FormData()
  body.append('file', new File([blob], url.split('/').pop()))
  const [up] = await Promise.all([authFetch('/api/upload-image', { method: 'POST', body }), sleep(5000 + Math.random() * 2000)])
  if (!up.ok) return up
  return json({
    ...stripLocalPaths(hit),
    task_id: `demo-${crypto.randomUUID()}`,   // 每次結果不同 id，存歷史、環景才不會互蓋
    generated_image_path: (await up.json()).path,
    generated_image_url: url,
    style_params: { ...stripLocalPaths(hit.style_params || {}), style_profile_id: styleId || '' },
  })
}

// 沒命中回 null，呼叫端照常打後端
export async function demoIntercept(path, data) {
  if (demoPlan.value && path === '/api/detect-rooms') {
    await sleep(3000)
    return json(detectRooms)
  }
  // 點進房間先裁切原圖：原圖不在後端（artifacts/ 不進 git），直接回前端的平面圖，只用來「對照原圖」
  if (demoPlan.value && path === '/api/crop-floor-plan') return json({ path: DEMO_PLAN_PATH })
  // 點進房間的家具辨識：房型與尺寸對得上錄好的那間就直接回
  if (demoPlan.value && path === '/api/parse-floor-plan') {
    const hit = Object.values(parseRooms).find((r) => r.room_type === data.room_type
      && Math.abs(r.w - data.room_w) < 0.05 && Math.abs(r.d - data.room_d) < 0.05)
    if (hit) {
      await sleep(2000)
      return json(hit.response)
    }
  }
  // 整層逐間生成與批次套用風格（plan 只帶 style_params）：房間（space_id）加範例 prompt 對得上就直接回
  if (demoPlan.value && path === '/api/generate' && !data.refine_mode) {
    const p = DEMO_PROMPTS.find((x) => (data.text_prompt || '').includes(x.text))
    const vs = VARIANT_ROOMS.includes(data.space_id) && p && VARIANTS[p.id]
    // 每個範例 prompt 錄了三種風格，生成與換風格都回對應的那張
    if (vs) {
      const [pid, style] = pickVariant(p.id, data.style_profile_id)
      const r = await canned({ ...gens[`${data.space_id}|kids-warm`], style_params: undefined },
        `/demo/gen/${data.space_id}_${pid}_${style}.webp`, data.style_profile_id || style)
      if (r) return r
    }
    const hit = !data.plan?.generated_image_path && p && gens[`${data.space_id}|${p.id}`]
    const r = hit && await canned(hit, hit.generated_image_url, hit.style_params?.style_profile_id)
    if (r) return r
  }
  // 平面圖入口的客廳：健檢固定演「風水 90、動線 40」，一鍵調整後變好
  if (demoPlan.value && data.room_type === 'living_room' && path === '/api/fengshui/audit') {
    return json(await fakeAudit(data))
  }
  if (demoPlan.value && data.room_type === 'living_room' && path === '/api/fengshui/fix') {
    const ids = demoOffenders(data.placements)
    // 違規家具往房間中央挪一點，編輯器上看得出有動
    const placements = data.placements.map((p) => !ids.includes(p.id) ? p
      : { ...p, x: Math.min(1 - p.w, Math.max(0, p.x + (p.x + p.w / 2 < 0.5 ? 0.08 : -0.08))) })
    fixedRooms.set(roomKey(data), placementsKey(data.placements))
    await sleep(1500)
    return json({ placements, moved: ids, report: await fakeAudit({ ...data, placements }) })
  }
  // 照片換風格：範例照不管點哪個風格都回同一張錄好的圖；其他照片照常打後端
  const photo = demoPhotoName.value.split('.')[0].toLowerCase()
  // 自己打描述（沒選風格卡）或選「其他」照常打後端
  const rec = data.restyle && RECORDED_PHOTOS.includes(photo) && RECORDED_STYLES.includes(data.style_profile_id)
    && `/demo/photo/${photo}_${data.style_profile_id}.webp`
  if (path === '/api/generate' && rec) {
    const url = new URL(rec, location.origin).href
    // 錄好的圖上傳一份到後端，報價、搬家具等後續步驟才能當下真的跑；同時假裝生成中，讓 loading 動畫跑完
    const body = new FormData()
    body.append('file', new File([await (await fetch(url)).blob()], rec.split('/').pop(), { type: 'image/webp' }))
    const [up] = await Promise.all([authFetch('/api/upload-image', { method: 'POST', body }), sleep(5000)])
    if (!up.ok) return up
    return json({
      status: 'success',
      task_id: `demo-${demoPhotoName.value}`,
      generated_image_path: (await up.json()).path,
      generated_image_url: url,
      style_params: { style_profile_id: data.style_profile_id || '' },
      render_result: { generation_params: { seed: 42, backend: 'demo' } },
      elapsed_time: '5.00s',
      timings: {},
      timing_runs: [],
    })
  }
  return null
}
