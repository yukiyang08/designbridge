<script setup>
import { Icon } from '@iconify/vue'
/**
 * 我的設計 — 目前登入者的設計（即歷史紀錄）。一張卡片 = 一個設計（project），
 * 底下分空間（客廳、主臥…），每個空間有多張渲染圖（每次生成／換風格／微調各一張）。
 * 資料來自 /api/history（Supabase designs 表，依 user_id 隔離），前端依 project_id 分組。
 */
import { reactive, ref, computed, watch, nextTick, onMounted, onBeforeUnmount } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { authFetch, jsonFetch } from '@/config/api'
import { cleanDescription } from '@/utils/text'
import { useDesignFlow } from '@/composables/useDesignFlow'
import { useAuth } from '@/composables/useAuth'
import { useFurnitureSelection } from '@/composables/useFurnitureSelection'
import AppNav from '@/components/shell/AppNav.vue'

const router = useRouter()
const route = useRoute()
const { user } = useAuth()
const badImg = reactive({})   // 載入失敗的圖片網址（雲端上傳失敗或網址過期），改顯示「無圖」
const imgOk = (u) => !!u && !badImg[u]
const markBad = (u) => { if (u) badImg[u] = true }
const { startFlow, extraPrompt, selectedStyle, noStyleReference, restoreProject } = useDesignFlow()
const { toggle: toggleFavorite, isSelected: isFavorited } = useFurnitureSelection()

const records = ref([])
const loading = ref(true)
const error = ref('')
const deleting = ref(false)

onMounted(async () => {
  try {
    const res = await authFetch('/api/history')
    if (!res.ok) throw new Error(res.status)
    records.value = await res.json()
  } catch {
    error.value = '無法載入設計'
  } finally {
    loading.value = false
  }
})

// ── 分組：設計 → 空間 → 渲染圖（records 已是新到舊）──
const projects = computed(() => {
  const map = new Map()
  for (const r of records.value) {
    const pid = r.project_id || r.task_id
    if (!map.has(pid)) map.set(pid, [])
    map.get(pid).push(r)
  }
  return [...map].map(([id, renders]) => {
    const spaces = new Map()
    for (const r of renders) {
      const sid = r.space_id || 'main'
      if (!spaces.has(sid)) spaces.set(sid, { id: sid, name: r.space_name || '主要空間', renders: [] })
      spaces.get(sid).renders.push(r)
    }
    const spaceList = [...spaces.values()]
    const cover = renders[0]
    // 整層設計才知道「總共幾間」；單空間／照片設計沒有這個依據
    const totalRooms = cover.cad_summary?.rooms?.length || 0
    const quoted = spaceList.map(s => quoteOf(s.renders[0])).filter(Boolean)
    return {
      id, renders, cover,
      isOwner: cover.role !== 'editor',   // editor = 被邀請共編
      title: cover.title || '未命名設計',
      spaces: spaceList,
      totalRooms,
      doneRooms: spaceList.length,
      doneIds: spaceList.map(s => s.id),
      planUrl: cover.cad_svg_url || '',
      area: cover.cad_summary?.total_m2 || 0,
      quotedCount: quoted.length,
      budget: quoted.reduce((sum, q) => sum + quotationTotal(q), 0),
    }
  })
})

// ── 搜尋與排序（全部在前端：設計已經一次載入）──
const search = ref('')
const sortBy = ref('recent')   // recent | oldest | title
const owner = ref('all')       // all | mine | shared
const hasShared = computed(() => projects.value.some(p => !p.isOwner))
const shownProjects = computed(() => {
  const kw = search.value.trim().toLowerCase()
  const list = projects.value
    .filter(p => owner.value === 'all' || p.isOwner === (owner.value === 'mine'))
    .filter(p => !kw || [p.title, styleLabel(p.cover), ...p.spaces.map(s => s.name)]
      .some(t => (t || '').toLowerCase().includes(kw)))
  if (sortBy.value === 'oldest') list.reverse()
  else if (sortBy.value === 'title') list.sort((a, b) => a.title.localeCompare(b.title, 'zh-Hant'))
  return list
})
// 依時間排序時分段（本週／本月／更早）；依名稱排就不分
function timeBucket(ts) {
  const days = (Date.now() - new Date(ts).getTime()) / 86400000
  return days < 7 ? '本週' : days < 31 ? '本月' : '更早'
}
const groups = computed(() => {
  if (sortBy.value === 'title') return [{ label: '', items: shownProjects.value }]
  const out = []
  for (const p of shownProjects.value) {
    const label = timeBucket(p.cover.timestamp)
    if (out.at(-1)?.label !== label) out.push({ label, items: [] })
    out.at(-1).items.push(p)
  }
  return out
})

// ── 整層平面圖：抓 SVG 原文，已完成的房間上色（同 CadRoomMiniMap 的 .room-rect 結構）──
const planSrc = reactive({})   // planUrl -> svg 原文（'' = 抓失敗）
function loadPlan(url) {
  if (!url || url in planSrc) return
  planSrc[url] = null
  fetch(url).then(r => (r.ok ? r.text() : '')).catch(() => '').then(t => { planSrc[url] = t })
}
// ponytail: 每個整層設計各抓一次 SVG（幾十 KB）；設計很多時再改成卡片進畫面才抓
watch(projects, ps => ps.forEach(p => loadPlan(p.planUrl)), { immediate: true })
// 同一份圖在卡片與詳情都會用，依（圖, 已完成, 目前這間）快取處理結果
const planCache = new Map()
function planMarkup(p, activeId = null, thumb = true) {
  const src = planSrc[p?.planUrl]
  if (!src) return ''
  const key = `${p.planUrl}|${p.doneIds}|${activeId}|${thumb}`
  if (planCache.has(key)) return planCache.get(key)
  const doc = new DOMParser().parseFromString(src, 'image/svg+xml')
  const svg = doc.querySelector('svg')
  if (!svg) return ''
  svg.querySelectorAll('script, foreignObject').forEach(el => el.remove())   // 自家產生的圖，還是保險一下
  const done = new Set(p.doneIds)
  svg.querySelectorAll('.room-rect').forEach(g => {
    const id = g.getAttribute('data-room-id')
    g.classList.toggle('is-done', done.has(id))
    g.classList.toggle('is-active', id === activeId)
  })
  if (thumb) {
    svg.querySelectorAll('.plan-detail').forEach(el => el.remove())
    fitToRooms(svg)
  }
  svg.removeAttribute('width'); svg.removeAttribute('height')
  const out = new XMLSerializer().serializeToString(svg)
  planCache.set(key, out)
  return out
}
// 縮圖不要尺寸線留下的邊距：viewBox 裁到房間本身（同 CadRoomMiniMap.fitSmallBoard）
function fitToRooms(svg) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity
  for (const f of svg.querySelectorAll('.room-floor')) {
    const [x, y, w, h] = ['x', 'y', 'width', 'height'].map(a => parseFloat(f.getAttribute(a)))
    if (![x, y, w, h].every(Number.isFinite)) return
    x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x + w); y1 = Math.max(y1, y + h)
  }
  if (x0 === Infinity) return
  const pad = 26
  svg.setAttribute('viewBox', `${x0 - pad} ${y0 - pad} ${x1 - x0 + pad * 2} ${y1 - y0 + pad * 2}`)
}
// 詳情的平面圖：點房間切到那個空間（沒做過的房間點了沒反應）
function onPlanClick(e) {
  const id = e.target.closest?.('.room-rect')?.getAttribute('data-room-id')
  const s = id && openProject.value?.spaces.find(x => x.id === id)
  if (s) pickSpace(s)
}

// 每個空間取最新一版已有的估價（存過的或剛在詳情按出來的）
const quoteOf = r => quotations[r.task_id]?.data || r.quotation || null

function projectStatus(p) {
  if (!p.totalRooms) return null
  return p.doneRooms >= p.totalRooms
    ? { text: '已完成', cls: 'done' }
    : { text: `進行中 ${p.doneRooms} / ${p.totalRooms} 間`, cls: 'wip' }
}

function relTime(ts) {
  if (!ts) return ''
  const days = Math.floor((Date.now() - new Date(ts).getTime()) / 86400000)
  if (days < 1) return '今天'
  if (days < 30) return `${days} 天前`
  return formatTime(ts).slice(0, 10)
}

// ── 詳情：獨立網址 /designs/:id，上一頁回列表 ──
const openId = computed(() => route.params.id || null)
const activeSpaceId = ref(null)
const activeTaskId = ref(null)
const imgKind = ref('render')   // render | plan | photo

const openProject = computed(() => projects.value.find(p => p.id === openId.value) || null)
const activeSpace = computed(() =>
  openProject.value?.spaces.find(s => s.id === activeSpaceId.value) || openProject.value?.spaces[0] || null)
const activeRender = computed(() =>
  activeSpace.value?.renders.find(r => r.task_id === activeTaskId.value) || activeSpace.value?.renders[0] || null)

const imageKinds = computed(() => {
  const r = activeRender.value
  if (!r) return []
  return [
    { key: 'render', label: '渲染', url: r.generated_image_url },
    { key: 'cad', label: 'CAD', url: r.cad_svg_url },
    { key: 'plan', label: '配置', url: r.floor_plan_url },
    { key: 'photo', label: '原照', url: r.source_photo_url },
  ].filter(k => k.url)
})
const mainImage = computed(() => (imageKinds.value.find(k => k.key === imgKind.value) || imageKinds.value[0])?.url || '')

// 尺寸資訊：整層（CAD 才有）與目前這個空間
const fmt = n => (Math.round(n * 100) / 100).toString()
const dimLines = computed(() => {
  const r = activeRender.value
  if (!r) return []
  const out = []
  const cad = r.cad_summary
  if (cad?.bounding_w_m) {
    out.push(`整層：${fmt(cad.bounding_w_m)} × ${fmt(cad.bounding_d_m)} m，共 ${fmt(cad.total_m2)} m²`)
  }
  const room = cad?.rooms?.find(x => x.id === r.space_id)
  if (room) out.push(`${r.space_name}：${fmt(room.w)} × ${fmt(room.h)} m，${fmt(room.area_m2)} m²`)
  else if (r.space_dims) {
    const { w, d } = r.space_dims
    out.push(`${r.space_name}：${fmt(w)} × ${fmt(d)} m，${fmt(w * d)} m²`)
  }
  return out
})

function openDetail(p) { router.push({ name: 'design', params: { id: p.id } }) }
watch(openId, () => {
  activeSpaceId.value = null
  activeTaskId.value = null
  imgKind.value = 'render'
  zoomed.value = false
  renaming.value = false
  drawerOpen.value = false
})
function pickSpace(s) { activeSpaceId.value = s.id; activeTaskId.value = null; imgKind.value = 'render'; drawerOpen.value = false }
// 從列表點進來的就用上一頁（保留捲動位置）；直接開網址的才 push
function closeDetail() {
  if (window.history.state?.back === '/designs') router.back()
  else router.push('/designs')
}
const zoomed = ref(false)
const drawerOpen = ref(false)   // 手機：底部空間抽屜
// 多空間或整層設計才需要空間清單；單張照片設計直接看圖
const hasRoomsBox = computed(() => !!openProject.value && (openProject.value.spaces.length > 1 || !!planMarkup(openProject.value)))
function roomArea(s) {
  const r = s.renders[0]
  const room = r.cad_summary?.rooms?.find(x => x.id === s.id)
  return room?.area_m2 || (r.space_dims ? r.space_dims.w * r.space_dims.d : 0)
}

// ── 改名（只有擁有者）──
const renaming = ref(false)
const titleDraft = ref('')
const titleInput = ref(null)
function startRename(p) {
  titleDraft.value = p.title
  renaming.value = true
  nextTick(() => titleInput.value?.select())
}
async function saveRename(p) {
  if (!renaming.value) return   // Enter 存完後 blur 又會觸發一次
  const title = titleDraft.value.trim()
  renaming.value = false
  if (!title || title === p.title) return
  try {
    const res = await jsonFetch(`/api/projects/${p.id}/title`, { title }, 'PUT')
    if (!res.ok) throw new Error(res.status)
    for (const r of records.value) if ((r.project_id || r.task_id) === p.id) r.title = title
  } catch {
    alert('改名失敗，請稍後再試')   // 詳情視窗蓋住頁面錯誤列，所以用 alert
  }
}

// ── 刪除 ──
async function removeTasks(ids) {
  deleting.value = true
  try {
    const qs = ids.map(id => `task_ids=${encodeURIComponent(id)}`).join('&')
    const res = await authFetch(`/api/history?${qs}`, { method: 'DELETE' })
    if (!res.ok) throw new Error(res.status)
    const gone = new Set(ids)
    records.value = records.value.filter(r => !gone.has(r.task_id))
    return true
  } catch {
    error.value = '刪除失敗，請稍後再試'
    return false
  } finally {
    deleting.value = false
  }
}

async function deleteProject(p) {
  if (!confirm(`確定刪除「${p.title}」整個設計（${p.renders.length} 張圖）？刪除後無法復原。`)) return
  if (await removeTasks(p.renders.map(r => r.task_id)) && openId.value === p.id) closeDetail()
}

async function deleteRender(r) {
  if (!confirm('確定刪除這張圖？刪除後無法復原。')) return
  if (!(await removeTasks([r.task_id]))) return
  activeTaskId.value = null
  if (!openProject.value) closeDetail()
}

function formatTime(ts) {
  return ts ? ts.replace('T', ' ').slice(0, 16) : ''
}

function styleLabel(r) {
  return r?.style_params?.style_profile_name || null
}

function styleDescription(r) {
  return cleanDescription(r?.gemini_style_description || r?.style_params?.style_summary || '')
}

// ── 家具預算：點了才打 /api/quotation（要辨識畫面家具，約 30 秒）；存過的直接顯示 ──
const quotations = reactive({})   // task_id -> { loading, error, data }

function qState(r) {
  return quotations[r.task_id] ||= { loading: false, error: '', data: r.quotation || null }
}

async function loadQuotation(r) {
  const st = qState(r)
  if (st.data || st.loading) return
  st.loading = true
  st.error = ''
  try {
    const res = await jsonFetch('/api/quotation', {
      image_path: r.generated_image_path,
      structured_requirement: r.structured_requirement || null,
      selected_furniture: [],
      task_id: r.task_id,
    })
    if (!res.ok) throw new Error(`${res.status}`)
    st.data = await res.json()
  } catch {
    st.error = '估價失敗，請稍後再試'
  } finally {
    st.loading = false
  }
}

// 收藏用的格式跟 QuotationPanel 一致，兩邊的收藏狀態才對得上
function toFavoriteItem(item, c) {
  return {
    id: c.id || c.purchase_url || `${item.detected_name}__${c.name}`,
    name: c.name, category: item.category, price: c.price, currency: 'TWD',
    url: c.purchase_url, image_url: c.product_image_url,
  }
}

function quotationTotal(data) {
  return (data?.furniture_list || []).reduce((sum, item) => sum + (item.candidates?.[0]?.price ?? 0), 0)
}

// ── 分享與共編：唯讀連結（不用登入）、邀請連結（登入後成為共編者，可輪流編輯、不能刪除）──
const shareKinds = [
  { key: 'invite', token: 'invite_token', path: 'invite', icon: 'mdi:account-multiple-plus-outline', title: '邀請共同編輯',
    hint: '對方登入後點連結就能加入，可以一起修改與生成，但不能刪除設計。' },
  { key: 'share', token: 'share_token', path: 's', icon: 'mdi:earth', title: '公開檢視連結',
    hint: '任何人有連結都能查看，不用登入，也不能修改。' },
]
// 手機有系統分享選單（LINE、訊息…）就多給一顆按鈕；桌機多半沒有
const canNativeShare = typeof navigator !== 'undefined' && !!navigator.share
async function nativeShare(k) {
  try { await navigator.share({ title: shareProject.value.title, url: linkOf(k) }) } catch { /* 使用者取消 */ }
}
const shareOpen = ref(false)
// Esc 先關最上層：放大圖 → 分享 → 手機抽屜（改名輸入框自己攔下 Esc）；詳情是頁面，用上一頁離開
let closedByKey = false
function onEsc(e) {
  if (e.key !== 'Escape' || renaming.value) return
  if (zoomed.value) zoomed.value = false
  else if (shareOpen.value) { closedByKey = true; shareOpen.value = false }
  else if (drawerOpen.value) drawerOpen.value = false
}
onMounted(() => window.addEventListener('keydown', onEsc))
onBeforeUnmount(() => window.removeEventListener('keydown', onEsc))
// ponytail: 只做開啟時移入焦點、關閉時還原，沒有 Tab 循環鎖定；要完整鎖定再換成原生 <dialog>
const sharePanel = ref(null)
function watchDialog(open, panel) {
  let returnFocus = null
  watch(open, (on, was) => {
    if (on && !was) {
      returnFocus = document.activeElement
      nextTick(() => panel.value?.focus())
    } else if (!on && was) {
      // 只有鍵盤關的才還焦點：滑鼠關的還回去，瀏覽器會在卡片按鈕上畫焦點框
      if (closedByKey) returnFocus?.focus?.()
      closedByKey = false
    }
  })
}
watchDialog(shareOpen, sharePanel)

const shareProject = ref(null)   // 卡片與詳情頁都能開分享，所以不綁 openProject
const sharing = ref(null)
const shareBusy = ref(false)
const shareError = ref('')
const copied = ref('')

let shareSeq = 0   // 只採用最後一次請求的回應，避免切換設計時舊回應蓋掉新的
async function shareRequest(call) {
  const seq = ++shareSeq
  shareBusy.value = true
  shareError.value = ''
  try {
    const res = await call()
    if (!res.ok) throw new Error(res.status)
    const data = await res.json()
    if (seq === shareSeq) sharing.value = data
  } catch {
    if (seq === shareSeq) shareError.value = '操作失敗，請稍後再試'
  } finally {
    if (seq === shareSeq) shareBusy.value = false
  }
}
const sharingUrl = () => `/api/projects/${shareProject.value.id}/sharing`
function openShare(p) {
  shareProject.value = p
  shareOpen.value = true
  sharing.value = null
  shareRequest(() => authFetch(sharingUrl()))
}
function stopShare(k) {
  if (confirm(`停用後，已經傳出去的連結會立刻失效。確定停用「${k.title}」？`)) toggleShare(k, false)
}
const toggleShare = (k, on) => shareRequest(() => jsonFetch(sharingUrl(), { [k.key]: on }, 'PUT'))
const linkOf = k => new URL(router.resolve(`/${k.path}/${sharing.value[k.token]}`).href, location.origin).href
let copiedTimer
async function copyLink(k) {
  try {
    await navigator.clipboard.writeText(linkOf(k))
    copied.value = k.key
    clearTimeout(copiedTimer)
    copiedTimer = setTimeout(() => { copied.value = '' }, 1500)
  } catch {
    shareError.value = '無法自動複製，請手動選取連結'
  }
}
async function removeMember(m) {
  if (!confirm(`確定移除 ${m.email || '這位成員'}？`)) return
  const res = await authFetch(`/api/projects/${shareProject.value.id}/members/${m.user_id}`, { method: 'DELETE' }).catch(() => null)
  if (!res?.ok) { shareError.value = '移除失敗，請稍後再試'; return }
  shareRequest(() => authFetch(sharingUrl()))
}
async function leaveProject(p) {
  if (!confirm(`確定退出「${p.title}」？退出後需要重新取得邀請才能再編輯。`)) return
  const res = await authFetch(`/api/projects/${p.id}/members/${user.value.id}`, { method: 'DELETE' }).catch(() => null)
  if (!res?.ok) { alert('退出失敗，請稍後再試'); return }   // 詳情視窗蓋住頁面錯誤列，所以用 alert
  records.value = records.value.filter(r => (r.project_id || r.task_id) !== p.id)
  closeDetail()
}

// ── 繼續編輯：整層設計從雲端還原平面圖與每間房的結果，落在整層總覽 ──
const restoring = ref(false)
const isCadProject = (p) => !!p?.cover?.cad_summary
async function continueEditing(p) {
  restoring.value = true
  error.value = ''
  try {
    await restoreProject(p.id)
    router.push('/studio')
  } catch (e) {
    error.value = e.message || '無法載入這個設計'
  } finally {
    restoring.value = false
  }
}

// ── 用同樣描述再設計一次：輕量版重用（文字描述＋風格庫風格）──
function reuseDesign(r) {
  startFlow('skip')
  extraPrompt.value = r.text_prompt || ''
  const styleId = r.style_params?.style_profile_id
  if (styleId) {
    selectedStyle.value = styleId
    noStyleReference.value = false
  }
  router.push('/studio')
}
</script>

<template>
  <div class="db-page">
    <AppNav tone="paper" class="db-page-nav" />
    <div v-if="!openId" class="db-page-body designs">
      <header class="head">
        <h1 class="title">我的設計 <span v-if="projects.length" class="count">{{ projects.length }} 個</span></h1>
        <button class="db-btn db-btn--sm" @click="router.push('/start')"><Icon icon="mdi:plus" aria-hidden="true" /> 新的設計</button>
      </header>

      <div v-if="projects.length > 1" class="toolbar">
        <label class="search">
          <Icon icon="mdi:magnify" class="search-icon" aria-hidden="true" />
          <input v-model="search" type="search" placeholder="搜尋名稱、風格或空間" aria-label="搜尋設計" />
        </label>
        <div v-if="hasShared" class="seg" role="group" aria-label="篩選">
          <button
            v-for="o in [{ k: 'all', t: '全部' }, { k: 'mine', t: '我的' }, { k: 'shared', t: '共編給我' }]" :key="o.k"
            type="button" :class="['seg-btn', { on: owner === o.k }]" :aria-pressed="owner === o.k" @click="owner = o.k"
          >{{ o.t }}</button>
        </div>
        <select v-model="sortBy" class="sort" aria-label="排序">
          <option value="recent">最近更新</option>
          <option value="oldest">最久沒更新</option>
          <option value="title">依名稱</option>
        </select>
      </div>

      <p v-if="error" class="db-error err">{{ error }}</p>

      <div v-if="loading" class="grid" aria-busy="true">
        <div v-for="n in 6" :key="n" class="card skeleton"></div>
      </div>
      <div v-else-if="projects.length === 0 && !error" class="empty-state">
        <span class="empty-ico" aria-hidden="true"><Icon icon="mdi:sofa-outline" /></span>
        <p class="empty-title">還沒有任何設計</p>
        <p class="empty-hint">每次生成的設計都會自動存在這裡。</p>
        <button class="db-btn" @click="router.push('/start')">開始新的設計</button>
      </div>

      <p v-else-if="!shownProjects.length" class="empty-hint no-match">
        <Icon icon="mdi:magnify-remove-outline" aria-hidden="true" /> {{ search ? `找不到符合「${search}」的設計` : '這裡還沒有設計' }}
      </p>

      <template v-else>
      <section v-for="g in groups" :key="g.label" class="group">
        <h2 v-if="g.label" class="group-title">{{ g.label }} <span class="count">{{ g.items.length }}</span></h2>
        <div class="grid">
        <article v-for="p in g.items" :key="p.id" class="card" @click="openDetail(p)">
          <div class="card-img-wrap">
            <div class="main-cell">
              <img v-if="imgOk(p.cover.generated_image_url)" :src="p.cover.generated_image_url" alt="" class="card-img" loading="lazy" @error="markBad(p.cover.generated_image_url)" />
              <div v-else class="card-no-img">無圖</div>
            </div>
            <!-- 整層設計：右欄放平面圖，做完的房間上色；其他多空間設計：右欄放其他空間縮圖 -->
            <div v-if="planMarkup(p)" class="plan-col" :title="`${p.doneRooms} / ${p.totalRooms} 間完成`" v-html="planMarkup(p)"></div>
            <div v-else-if="p.spaces.length > 1" class="side-col">
              <div v-for="(s, i) in p.spaces.slice(1, 3)" :key="s.id" class="side-cell" :title="s.name">
                <img v-if="imgOk(s.renders[0].generated_image_url)" :src="s.renders[0].generated_image_url" alt="" class="card-img" loading="lazy" @error="markBad(s.renders[0].generated_image_url)" />
                <span v-if="i === 1 && p.spaces.length > 3" class="more">+{{ p.spaces.length - 3 }}</span>
              </div>
            </div>
            <span v-if="projectStatus(p)" :class="['status', projectStatus(p).cls]"><Icon v-if="projectStatus(p).cls === 'done'" icon="mdi:check" aria-hidden="true" /> {{ projectStatus(p).text }}</span>
            <span v-if="!p.isOwner" class="shared-tag"><Icon icon="mdi:account-multiple-outline" aria-hidden="true" /> 共編</span>
            <button
              v-if="p.isOwner" type="button" class="del-btn" title="刪除整個設計" aria-label="刪除整個設計" :disabled="deleting"
              @click.stop="deleteProject(p)"
            ><Icon icon="mdi:trash-can-outline" aria-hidden="true" /></button>
          </div>
          <div class="card-body">
            <p class="card-title">{{ p.title }}</p>
            <p class="card-meta">
              <span v-if="p.spaces.length > 1"><Icon icon="mdi:door-open" aria-hidden="true" /> {{ p.spaces.length }} 個空間</span>
              <span v-if="p.area"><Icon icon="mdi:ruler-square" aria-hidden="true" /> {{ fmt(p.area) }} m²</span>
              <span v-if="styleLabel(p.cover)"><Icon icon="mdi:palette-outline" aria-hidden="true" /> {{ styleLabel(p.cover) }}</span>
            </p>
            <p v-if="p.quotedCount" class="budget"><Icon icon="mdi:cash-multiple" aria-hidden="true" /> NT$ {{ p.budget.toLocaleString() }}</p>
            <div class="card-foot">
              <span class="card-time"><Icon icon="mdi:clock-outline" aria-hidden="true" /> {{ relTime(p.cover.timestamp) }}</span>
              <div class="card-actions">
                <button type="button" class="icon-btn" title="查看詳情" aria-label="查看詳情" @click.stop="openDetail(p)">
                  <Icon icon="mdi:eye-outline" width="18" aria-hidden="true" />
                </button>
                <button
                  v-if="p.isOwner" type="button" class="icon-btn" title="分享與共編" aria-label="分享與共編"
                  @click.stop="openShare(p)"
                ><Icon icon="mdi:share-variant-outline" width="18" aria-hidden="true" /></button>
                <button
                  v-if="isCadProject(p)" type="button" class="icon-btn primary" title="繼續編輯" aria-label="繼續編輯"
                  :disabled="restoring" @click.stop="continueEditing(p)"
                ><Icon icon="mdi:pencil-outline" width="18" aria-hidden="true" /></button>
              </div>
            </div>
          </div>
        </article>
        </div>
      </section>
      </template>
    </div>

    <!-- 詳情：獨立頁 /designs/:id -->
    <div v-else class="db-page-body detail" :class="{ 'has-drawer': hasRoomsBox }">
      <div v-if="loading" aria-busy="true">
        <div class="skeleton sk-line"></div>
        <div class="skeleton sk-stage"></div>
      </div>
      <div v-else-if="!openProject" class="empty-state">
        <span class="empty-ico" aria-hidden="true"><Icon icon="mdi:file-hidden" /></span>
        <p class="empty-title">找不到這個設計</p>
        <p class="empty-hint">可能已經刪除，或你沒有權限查看。</p>
        <router-link to="/designs" class="db-btn db-btn--sm"><Icon icon="mdi:arrow-left" aria-hidden="true" />回我的設計</router-link>
      </div>

      <template v-else>
        <header class="detail-head">
          <button type="button" class="back-btn" @click="closeDetail"><Icon icon="mdi:arrow-left" aria-hidden="true" /> 我的設計</button>
          <div class="detail-title-row">
            <div class="detail-title-wrap">
              <input
                v-if="renaming" ref="titleInput" v-model="titleDraft" class="title-input" maxlength="60" aria-label="設計名稱"
                @keydown.enter.prevent="saveRename(openProject)" @keydown.esc.stop.prevent="renaming = false" @blur="saveRename(openProject)"
              />
              <h1 v-else class="detail-title">
                {{ openProject.title }}
                <button
                  v-if="openProject.isOwner" type="button" class="rename-btn" title="改名" aria-label="改名"
                  @click="startRename(openProject)"
                ><Icon icon="mdi:pencil-outline" aria-hidden="true" /></button>
              </h1>
              <p class="card-meta detail-meta">
                <span v-if="!openProject.isOwner"><Icon icon="mdi:account-multiple-outline" aria-hidden="true" /> 共編</span>
                <span v-if="projectStatus(openProject)"><Icon icon="mdi:progress-check" aria-hidden="true" /> {{ projectStatus(openProject).text }}</span>
                <span v-if="openProject.area"><Icon icon="mdi:ruler-square" aria-hidden="true" /> {{ fmt(openProject.area) }} m²</span>
                <span v-if="openProject.quotedCount"><Icon icon="mdi:cash-multiple" aria-hidden="true" /> NT$ {{ openProject.budget.toLocaleString() }}</span>
                <span><Icon icon="mdi:clock-outline" aria-hidden="true" /> {{ relTime(openProject.cover.timestamp) }}</span>
              </p>
            </div>
            <div class="detail-actions">
              <button
                v-if="isCadProject(openProject)" type="button" class="db-btn db-btn--sm"
                :disabled="restoring" @click="continueEditing(openProject)"
              ><Icon :icon="restoring ? 'mdi:loading' : 'mdi:pencil-outline'" :class="{ spin: restoring }" aria-hidden="true" />{{ restoring ? '載入中…' : '繼續編輯' }}</button>
              <button v-if="openProject.isOwner" type="button" class="db-btn db-btn--ghost db-btn--sm" @click="openShare(openProject)"><Icon icon="mdi:share-variant-outline" aria-hidden="true" />分享</button>
              <button
                v-if="openProject.isOwner" type="button" class="icon-btn danger" title="刪除整個設計" aria-label="刪除整個設計"
                :disabled="deleting" @click="deleteProject(openProject)"
              ><Icon icon="mdi:trash-can-outline" width="18" aria-hidden="true" /></button>
              <button v-else type="button" class="link-btn" @click="leaveProject(openProject)"><Icon icon="mdi:logout" aria-hidden="true" /> 退出共編</button>
            </div>
          </div>
        </header>

        <div v-if="activeRender" :class="['detail-body', { 'no-side': !hasRoomsBox }]">
          <div class="viewer">
            <div class="stage">
              <img v-if="imgOk(mainImage)" :src="mainImage" @error="markBad(mainImage)" alt="" :class="['main-img', { cover: mainImage === activeRender.generated_image_url }]" title="點擊放大" @click="zoomed = true" />
              <div v-else class="card-no-img">無圖</div>
              <div v-if="imageKinds.length > 1" class="kinds">
                <button
                  v-for="k in imageKinds" :key="k.key" type="button"
                  :class="['kind', { on: k.url === mainImage }]" @click="imgKind = k.key"
                >{{ k.label }}</button>
              </div>
            </div>
            <div v-if="activeSpace.renders.length > 1" class="versions">
              <button
                v-for="(r, i) in activeSpace.renders" :key="r.task_id" type="button"
                :class="['ver', { on: r.task_id === activeRender.task_id }]"
                :title="formatTime(r.timestamp)" @click="activeTaskId = r.task_id; imgKind = 'render'"
              >
                <img v-if="imgOk(r.generated_image_url)" :src="r.generated_image_url" alt="" @error="markBad(r.generated_image_url)" />
                <span>{{ i === 0 ? '最新' : formatTime(r.timestamp).slice(5) }}</span>
              </button>
            </div>
          </div>

          <aside class="side">
            <!-- 空間清單（含整層平面圖）：桌機在右欄，手機收進底部常駐抽屜 -->
            <section v-if="hasRoomsBox" :class="['rooms-box', { open: drawerOpen }]" aria-label="空間">
              <button type="button" class="drawer-bar" :aria-expanded="drawerOpen" @click="drawerOpen = !drawerOpen">
                <Icon icon="mdi:floor-plan" aria-hidden="true" />
                <span class="drawer-now">{{ activeSpace.name }}</span>
                <span class="drawer-count">{{ openProject.totalRooms ? `${openProject.doneRooms} / ${openProject.totalRooms} 間` : `${openProject.spaces.length} 個空間` }}</span>
                <Icon icon="mdi:chevron-up" class="chev" aria-hidden="true" />
              </button>
              <div class="rooms-content">
                <h2 class="side-title">
                  <Icon icon="mdi:floor-plan" aria-hidden="true" /> 空間
                  <span class="count">{{ openProject.totalRooms ? `${openProject.doneRooms} / ${openProject.totalRooms} 間完成` : `${openProject.spaces.length} 個` }}</span>
                </h2>
                <div
                  v-if="planMarkup(openProject, activeSpace.id)" class="plan-board"
                  title="點已設計的房間切換" @click="onPlanClick" v-html="planMarkup(openProject, activeSpace.id)"
                ></div>
                <ul class="rooms">
                  <li v-for="s in openProject.spaces" :key="s.id">
                    <button type="button" :class="['room', { on: s.id === activeSpace.id }]" :aria-current="s.id === activeSpace.id" @click="pickSpace(s)">
                      <img v-if="imgOk(s.renders[0].generated_image_url)" :src="s.renders[0].generated_image_url" alt="" class="room-thumb" @error="markBad(s.renders[0].generated_image_url)" />
                      <span v-else class="room-thumb"></span>
                      <span class="room-text">
                        <strong>{{ s.name }}</strong>
                        <small>{{ [roomArea(s) && `${fmt(roomArea(s))} m²`, `${s.renders.length} 版`].filter(Boolean).join(' · ') }}</small>
                      </span>
                      <span v-if="quoteOf(s.renders[0])" class="room-budget">NT$ {{ quotationTotal(quoteOf(s.renders[0])).toLocaleString() }}</span>
                    </button>
                  </li>
                </ul>
                <p v-if="openProject.totalRooms > openProject.doneRooms" class="rooms-todo">
                  <Icon icon="mdi:information-outline" aria-hidden="true" />
                  還有 {{ openProject.totalRooms - openProject.doneRooms }} 間沒設計{{ isCadProject(openProject) ? '，按「繼續編輯」接著做' : '' }}
                </p>
              </div>
            </section>

          <div class="info">
            <h2 class="info-title">{{ activeSpace.name }}</h2>
            <p class="prompt">{{ activeRender.text_prompt || '（無描述）' }}</p>
            <p class="meta">
              <span v-if="dimLines.length"><Icon icon="mdi:ruler-square" aria-hidden="true" /> {{ dimLines.at(-1).replace(/^[^：]*：/, '') }}</span>
              <span v-if="styleLabel(activeRender)"><Icon icon="mdi:palette-outline" aria-hidden="true" /> {{ styleLabel(activeRender) }}</span>
              <span><Icon icon="mdi:clock-outline" aria-hidden="true" /> {{ formatTime(activeRender.timestamp) }}</span>
            </p>

            <div class="actions">
              <button type="button" class="db-btn db-btn--ghost db-btn--sm" @click="reuseDesign(activeRender)"><Icon icon="mdi:refresh" aria-hidden="true" />再設計一次</button>
              <button v-if="openProject.isOwner" type="button" class="link-btn" :disabled="deleting" @click="deleteRender(activeRender)"><Icon icon="mdi:trash-can-outline" aria-hidden="true" /> 刪除這張</button>
            </div>

            <div class="quotation">
              <button
                v-if="!qState(activeRender).data && !qState(activeRender).loading" type="button"
                class="db-btn db-btn--ghost db-btn--sm" @click="loadQuotation(activeRender)"
              ><Icon icon="mdi:calculator-variant-outline" aria-hidden="true" />查看家具預算</button>
              <p v-if="qState(activeRender).loading" class="q-hint" role="status"><Icon icon="mdi:loading" class="spin" aria-hidden="true" /> 正在辨識畫面中的家具…約需 30 秒</p>
              <p v-else-if="qState(activeRender).error" class="db-error">{{ qState(activeRender).error }}</p>
              <details v-else-if="qState(activeRender).data" class="q-box">
                <summary>
                  <span><Icon icon="mdi:cash-multiple" aria-hidden="true" /> 家具預算</span>
                  <strong>NT$ {{ quotationTotal(qState(activeRender).data).toLocaleString() }}</strong>
                  <Icon icon="mdi:chevron-down" class="chev" aria-hidden="true" />
                </summary>
                <ul class="q-list">
                  <li v-for="(item, idx) in qState(activeRender).data.furniture_list" :key="idx" class="q-item">
                    <img
                      v-if="item.candidates?.[0]?.product_image_url"
                      :src="item.candidates[0].product_image_url" :alt="item.candidates[0].name" class="q-item-img"
                    />
                    <span class="q-item-name">{{ item.candidates?.[0]?.name || item.detected_name }}</span>
                    <span class="q-item-price">NT$ {{ (item.candidates?.[0]?.price ?? 0).toLocaleString() }}</span>
                    <button
                      v-if="item.candidates?.[0]?.purchase_url" type="button" class="q-fav"
                      :class="{ on: isFavorited(toFavoriteItem(item, item.candidates[0])) }"
                      :aria-label="isFavorited(toFavoriteItem(item, item.candidates[0])) ? '取消收藏' : '加入收藏'"
                      :title="isFavorited(toFavoriteItem(item, item.candidates[0])) ? '取消收藏' : '加入收藏'"
                      @click="toggleFavorite(toFavoriteItem(item, item.candidates[0]))"
                    ><Icon :icon="isFavorited(toFavoriteItem(item, item.candidates[0])) ? 'mdi:star' : 'mdi:star-outline'" aria-hidden="true" /></button>
                  </li>
                </ul>
              </details>
            </div>
          </div>
          </aside>
        </div>
      </template>
    </div>

    <!-- 分享與共編（只有擁有者） -->
    <div v-if="shareOpen" class="overlay" @click.self="shareOpen = false">
      <div ref="sharePanel" tabindex="-1" class="panel share-panel" role="dialog" aria-modal="true" :aria-label="`分享 ${shareProject?.title}`">
        <header class="panel-head share-top">
          <span class="share-top-ico" aria-hidden="true"><Icon icon="mdi:share-variant-outline" /></span>
          <div class="share-top-text">
            <h2>分享設計</h2>
            <p>{{ shareProject?.title }}</p>
          </div>
          <button type="button" class="x" aria-label="關閉" @click="shareOpen = false"><Icon icon="mdi:close" aria-hidden="true" /></button>
        </header>
        <p v-if="shareError" class="db-error">{{ shareError }}</p>
        <div v-if="sharing" class="share-body">
          <section v-for="k in shareKinds" :key="k.key" :class="['share-card', { on: sharing[k.token] }]">
            <div class="share-head">
              <span class="share-ico" aria-hidden="true"><Icon :icon="k.icon" /></span>
              <div class="share-text">
                <strong>{{ k.title }}</strong>
                <p>{{ k.hint }}</p>
              </div>
              <span :class="['share-state', { on: sharing[k.token] }]">{{ sharing[k.token] ? '已啟用' : '未啟用' }}</span>
            </div>
            <button
              v-if="!sharing[k.token]" type="button" class="db-btn db-btn--ghost db-btn--sm share-create"
              :disabled="shareBusy" @click="toggleShare(k, true)"
            ><Icon icon="mdi:link-plus" aria-hidden="true" />建立連結</button>
            <template v-else>
              <div class="share-link">
                <Icon icon="mdi:link-variant" class="share-link-ico" aria-hidden="true" />
                <input readonly :value="linkOf(k)" aria-label="連結" @focus="$event.target.select()" />
                <button type="button" :class="['copy-btn', { done: copied === k.key }]" @click="copyLink(k)">
                  <Icon :icon="copied === k.key ? 'mdi:check' : 'mdi:content-copy'" aria-hidden="true" />
                  {{ copied === k.key ? '已複製' : '複製' }}
                </button>
              </div>
              <div class="share-tools">
                <a v-if="k.key === 'share'" :href="linkOf(k)" target="_blank" rel="noopener" class="tool-btn">
                  <Icon icon="mdi:open-in-new" aria-hidden="true" /> 預覽
                </a>
                <button v-if="canNativeShare" type="button" class="tool-btn" @click="nativeShare(k)">
                  <Icon icon="mdi:export-variant" aria-hidden="true" /> 傳送給…
                </button>
                <button type="button" class="tool-btn danger" :disabled="shareBusy" @click="stopShare(k)">
                  <Icon icon="mdi:link-variant-off" aria-hidden="true" /> 停用連結
                </button>
              </div>
            </template>
          </section>

          <section v-if="sharing.invite_token || sharing.members.length" class="share-card">
            <div class="members-head">
              <strong><Icon icon="mdi:account-group-outline" aria-hidden="true" /> 成員</strong>
              <span class="count">{{ sharing.members.length + 1 }} 人</span>
            </div>
            <ul class="members">
              <li>
                <span class="avatar owner" aria-hidden="true">{{ (user?.email || '我')[0].toUpperCase() }}</span>
                <span class="member-name">{{ user?.email || '你' }}</span>
                <span class="role owner"><Icon icon="mdi:crown-outline" aria-hidden="true" /> 擁有者</span>
              </li>
              <li v-for="m in sharing.members" :key="m.user_id">
                <span class="avatar" aria-hidden="true">{{ (m.email || '?')[0].toUpperCase() }}</span>
                <span class="member-name">{{ m.email || m.user_id.slice(0, 8) }}</span>
                <span class="role">共編</span>
                <button
                  type="button" class="member-del" :disabled="shareBusy" title="移除成員" :aria-label="`移除 ${m.email || '成員'}`"
                  @click="removeMember(m)"
                ><Icon icon="mdi:account-remove-outline" aria-hidden="true" /></button>
              </li>
            </ul>
            <p v-if="!sharing.members.length" class="share-empty"><Icon icon="mdi:information-outline" aria-hidden="true" /> 還沒有人加入，把上面的邀請連結傳給對方吧。</p>
          </section>
        </div>
        <div v-else-if="!shareError" class="share-body" aria-busy="true">
          <div v-for="n in 2" :key="n" class="share-card skeleton share-sk"></div>
        </div>
      </div>
    </div>

    <div v-if="zoomed && mainImage" class="lightbox" @click="zoomed = false">
      <img :src="mainImage" alt="" />
    </div>
  </div>
</template>

<style scoped>
.head { display: flex; align-items: center; justify-content: space-between; gap: 1rem; margin-bottom: 1.5rem; }
.title {
  display: flex; align-items: center; gap: 0.6rem; margin: 0;
  font-family: var(--db-font-display); font-style: italic; font-weight: 500;
  font-size: 1.6rem; color: var(--db-text);
}
.toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 0.6rem; margin: -0.5rem 0 1.25rem; }
.search { position: relative; flex: 1 1 240px; max-width: 360px; }
.search-icon { position: absolute; top: 50%; left: 0.85rem; transform: translateY(-50%); color: var(--db-text-soft); pointer-events: none; }
.search input, .sort {
  box-sizing: border-box; min-height: 40px; border: 1px solid var(--db-line-strong); border-radius: var(--db-radius-pill);
  background: #fff; color: var(--db-text); font: inherit; font-size: 0.88rem;
}
.search input { width: 100%; padding: 0 0.9rem 0 2.3rem; }
.sort { padding: 0 0.9rem; cursor: pointer; }
.search input:focus-visible, .sort:focus-visible { outline: none; border-color: var(--db-accent-deep); box-shadow: 0 0 0 3px var(--db-accent-soft); }
.no-match { text-align: center; padding: 3rem 0; }
.count { font-size: 0.85rem; color: var(--db-text-soft); font-style: normal; }
.err { margin: 0 0 1rem; }
.shared-tag {
  position: absolute; top: 10px; left: 10px; display: inline-flex; align-items: center; gap: 0.25rem;
  padding: 0.15rem 0.6rem; border-radius: var(--db-radius-pill);
  background: rgba(255, 255, 255, 0.92); font-size: 0.75rem; color: var(--db-text);
}

/* ── 分享面板 ── */
.share-panel { width: min(540px, 100%); background: var(--db-paper); }
.share-top { justify-content: flex-start; }
.share-top-ico {
  display: grid; place-items: center; flex: 0 0 44px; height: 44px; border-radius: 50%;
  background: var(--db-ink); color: #fff; font-size: 1.25rem;
}
.share-top-text { flex: 1; min-width: 0; }
.share-top-text p { margin: 0.1rem 0 0; font-size: 0.85rem; color: var(--db-text-soft); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.share-body { display: flex; flex-direction: column; gap: 0.8rem; }
.share-card {
  display: flex; flex-direction: column; gap: 0.8rem; padding: 1rem 1.1rem;
  border: 1px solid var(--db-line); border-radius: var(--db-radius-chip); background: #fff;
  transition: border-color 0.16s, box-shadow 0.16s;
}
.share-card.on { border-color: var(--db-accent-deep); box-shadow: 0 2px 10px rgba(28, 24, 18, 0.06); }
.share-sk { height: 116px; border: 0; }
.share-head { display: flex; gap: 0.8rem; align-items: flex-start; }
.share-text { flex: 1; min-width: 0; }
.share-text p { margin: 0.2rem 0 0; font-size: 0.83rem; line-height: 1.55; color: var(--db-text-soft); }
.share-ico {
  display: grid; place-items: center; flex: 0 0 40px; height: 40px; border-radius: 12px;
  background: var(--db-chip); color: var(--db-accent-ink); font-size: 1.3rem;
}
.share-card.on .share-ico { background: var(--db-ink); color: #fff; }
.share-state {
  flex: none; padding: 0.15rem 0.6rem; border-radius: var(--db-radius-pill);
  background: var(--db-chip-soft); color: var(--db-placeholder); font-size: 0.75rem;
}
.share-state.on { background: #e8f1ea; color: var(--db-ok); }
.share-create { align-self: flex-start; }
.share-link {
  display: flex; align-items: center; gap: 0.4rem; padding: 0.3rem 0.3rem 0.3rem 0.75rem;
  border: 1px solid var(--db-line-strong); border-radius: var(--db-radius-pill); background: var(--db-chip-soft);
}
.share-link:focus-within { border-color: var(--db-accent-deep); box-shadow: 0 0 0 3px var(--db-accent-soft); }
.share-link-ico { color: var(--db-text-soft); }
.share-link input {
  flex: 1; min-width: 0; padding: 0.35rem 0; border: 0; background: none; outline: none;
  font-size: 0.85rem; color: var(--db-text); text-overflow: ellipsis;
}
.copy-btn {
  display: inline-flex; align-items: center; gap: 0.3rem; flex: none; min-height: 36px; padding: 0 0.95rem;
  border: 0; border-radius: var(--db-radius-pill); background: var(--db-ink); color: #fff;
  font: inherit; font-size: 0.85rem; cursor: pointer; transition: background 0.16s;
}
.copy-btn:hover { background: #4a4a4a; }
.copy-btn.done { background: var(--db-ok); }
.share-tools { display: flex; flex-wrap: wrap; gap: 0.4rem; }
.tool-btn {
  display: inline-flex; align-items: center; gap: 0.3rem; min-height: 32px; padding: 0 0.75rem;
  border: 1px solid var(--db-line); border-radius: var(--db-radius-pill); background: #fff;
  color: var(--db-text-soft); font: inherit; font-size: 0.8rem; text-decoration: none; cursor: pointer;
  transition: color 0.16s, border-color 0.16s, background 0.16s;
}
.tool-btn:hover:not(:disabled) { color: var(--db-text); border-color: var(--db-line-strong); background: var(--db-chip-soft); }
.tool-btn.danger { margin-left: auto; }
.tool-btn.danger:hover:not(:disabled) { color: var(--db-danger); border-color: var(--db-danger); background: var(--db-danger-soft); }
.tool-btn:disabled { opacity: 0.5; cursor: wait; }
.members-head { display: flex; align-items: center; justify-content: space-between; }
.members-head strong { display: inline-flex; align-items: center; gap: 0.35rem; }
.share-empty { margin: 0; font-size: 0.83rem; color: var(--db-text-soft); display: flex; gap: 0.35rem; align-items: center; }
.members { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.members li { display: flex; align-items: center; gap: 0.6rem; padding: 0.5rem 0; font-size: 0.88rem; border-top: 1px solid var(--db-chip-soft); }
.members li:first-child { border-top: 0; padding-top: 0; }
.member-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.avatar { display: grid; place-items: center; width: 32px; height: 32px; border-radius: 50%; background: var(--db-accent); color: var(--db-on-accent); font-size: 0.85rem; flex-shrink: 0; }
.avatar.owner { background: var(--db-ink); color: #fff; }
.role {
  flex: none; display: inline-flex; align-items: center; gap: 0.2rem; padding: 0.1rem 0.55rem;
  border-radius: var(--db-radius-pill); background: var(--db-chip-soft); color: var(--db-text-soft); font-size: 0.75rem;
}
.role.owner { background: var(--db-chip); color: var(--db-accent-ink); }
.member-del {
  display: grid; place-items: center; width: 34px; height: 34px; flex: none; border: 0; border-radius: 50%;
  background: none; color: var(--db-text-soft); font-size: 1.1rem; cursor: pointer;
}
.member-del:hover:not(:disabled) { background: var(--db-danger-soft); color: var(--db-danger); }

.empty-state { display: flex; flex-direction: column; align-items: center; text-align: center; color: var(--db-text-soft); padding: 4rem 0; }
.empty-ico {
  display: grid; place-items: center; width: 72px; height: 72px; margin-bottom: 0.8rem; border-radius: 50%;
  background: var(--db-chip-soft); color: var(--db-accent-ink); font-size: 2.2rem;
}
.empty-title { margin: 0 0 0.3rem; font-family: var(--db-font-display); font-style: italic; font-size: 1.2rem; color: var(--db-text); }
.empty-hint { font-size: 0.88rem; color: var(--db-placeholder); margin: 0 0 1rem; }
.spin { animation: spin 0.9s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .spin { animation: none; } }

.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(380px, 100%), 1fr)); gap: 1.25rem; }
.card {
  background: #fff; border: 1px solid var(--db-line); border-radius: var(--db-radius-chip);
  overflow: hidden; cursor: pointer;
  transition: transform 0.16s, box-shadow 0.16s, border-color 0.16s;
}
.card:hover { transform: translateY(-3px); box-shadow: var(--db-shadow-soft); border-color: var(--db-accent); }
.skeleton {
  cursor: default;
  background: linear-gradient(90deg, #f1efea, #f8f6f2, #f1efea); background-size: 200% 100%;
  animation: sh 1.2s infinite;
}
.card.skeleton { aspect-ratio: 4 / 3.4; }
@keyframes sh { to { background-position: -200% 0; } }

.card-img-wrap { position: relative; aspect-ratio: 4 / 3; background: var(--db-chip-soft); display: flex; gap: 2px; }
.main-cell { flex: 1 1 0; min-width: 0; }
.side-col { flex: 0 0 32%; display: flex; flex-direction: column; gap: 2px; }
.side-cell { position: relative; flex: 1 1 0; min-height: 0; background: var(--db-chip-soft); }
.more {
  position: absolute; inset: 0; display: grid; place-items: center;
  background: rgba(0, 0, 0, 0.45); color: #fff; font-size: 1rem;
}
.card-img { width: 100%; height: 100%; object-fit: cover; display: block; }
.card-no-img { display: grid; place-items: center; width: 100%; height: 100%; color: var(--db-placeholder); }
.status {
  position: absolute; left: 10px; bottom: 10px; padding: 0.2rem 0.65rem;
  border-radius: var(--db-radius-pill); color: #fff; font-size: 0.78rem;
}
.status.done { background: rgba(46, 125, 80, 0.9); }
.status.wip { background: rgba(190, 120, 20, 0.9); }
.budget { display: flex; align-items: center; gap: 0.3rem; margin: 0.2rem 0 0; font-size: 0.95rem; font-weight: 600; color: var(--db-text); font-variant-numeric: tabular-nums; }
.card-actions { display: flex; gap: 0.5rem; }
.icon-btn {
  display: grid; place-items: center; width: 34px; height: 34px; border: 1px solid #d8d4cb; border-radius: 50%;
  background: #fff; color: var(--db-text); cursor: pointer; transition: transform 0.16s;
}
.icon-btn.primary { border-color: var(--db-accent); background: var(--db-accent); color: var(--db-on-accent); }
.icon-btn:hover:not(:disabled) { transform: scale(1.08); }
.icon-btn:disabled { opacity: 0.5; cursor: wait; }
.card-foot { display: flex; align-items: center; justify-content: space-between; gap: 0.5rem; margin-top: 0.2rem; }
.del-btn {
  position: absolute; top: 10px; right: 10px; width: 30px; height: 30px; border: 0; border-radius: 50%;
  background: rgba(255, 255, 255, 0.9); color: var(--db-text); cursor: pointer; opacity: 0;
  transition: opacity 0.16s;
}
.card:hover .del-btn, .del-btn:focus-visible { opacity: 1; }
@media (hover: none) { .del-btn { opacity: 1; } }
.del-btn:hover { background: #fff; color: var(--db-danger); }
.del-btn:disabled { cursor: not-allowed; }

.card-body { padding: 0.9rem 1.1rem 1.1rem; display: flex; flex-direction: column; gap: 0.3rem; }
.card-title { margin: 0; font-size: 1rem; color: var(--db-text); line-height: 1.4; }
.card-meta { margin: 0; font-size: 0.82rem; color: var(--db-text-soft); display: flex; flex-wrap: wrap; gap: 0.2rem 0.8rem; }
.card-meta:empty { display: none; }
.card-meta span, .card-time { display: inline-flex; align-items: center; gap: 0.25rem; }
.card-time { font-size: 0.75rem; color: var(--db-text-soft); }
.del-btn { display: grid; place-items: center; font-size: 1.05rem; }
.no-match { display: flex; justify-content: center; align-items: center; gap: 0.4rem; }

/* ── 列表：篩選、時間分段、整層平面圖欄 ── */
.seg { display: inline-flex; padding: 3px; gap: 2px; border: 1px solid var(--db-line-strong); border-radius: var(--db-radius-pill); background: #fff; }
.seg-btn {
  min-height: 32px; padding: 0 0.85rem; border: 0; border-radius: var(--db-radius-pill);
  background: none; color: var(--db-text-soft); font: inherit; font-size: 0.85rem; cursor: pointer;
}
.seg-btn:hover { color: var(--db-text); }
.seg-btn.on { background: var(--db-ink); color: #fff; }
.group + .group { margin-top: 2rem; }
.group-title {
  display: flex; align-items: baseline; gap: 0.5rem; margin: 0 0 0.8rem;
  font-family: var(--db-font-display); font-style: italic; font-weight: 500; font-size: 1.1rem; color: var(--db-text);
}
.plan-col {
  flex: 0 0 40%; display: grid; place-items: center; padding: 0.6rem; box-sizing: border-box;
  background: #fff; border-left: 1px solid var(--db-line);
}
.plan-col :deep(svg) { width: 100%; height: 100%; display: block; }
.plan-col :deep(.plan-name) { display: none; }   /* 卡片太小，房名糊成一團；顏色就是進度 */

/* 平面圖上色：做完 = 灰褐、目前這間 = 深色（卡片與詳情共用） */
.plan-col :deep(.room-rect.is-done .room-floor),
.plan-board :deep(.room-rect.is-done .room-floor) { fill: var(--db-accent); }
.plan-board :deep(.room-rect.is-active .room-floor) { fill: var(--db-accent-ink); }
.plan-board :deep(.room-rect.is-active .plan-name) { fill: #fff; }

/* ── 詳情頁 ── */
.detail { padding-bottom: 3rem; }
.sk-line { height: 2.2rem; width: 40%; margin-bottom: 1.2rem; border-radius: 8px; }
.sk-stage { aspect-ratio: 16 / 9; border-radius: var(--db-radius-chip); }
.back-btn {
  display: inline-flex; align-items: center; gap: 0.3rem; margin: 0 0 0.6rem -0.5rem; padding: 0.35rem 0.5rem;
  border: 0; border-radius: var(--db-radius-pill); background: none; color: var(--db-text-soft);
  font: inherit; font-size: 0.88rem; cursor: pointer;
}
.back-btn:hover { background: var(--db-chip-soft); color: var(--db-text); }
.detail-head { margin-bottom: 1.4rem; }
.detail-title-row { display: flex; align-items: flex-end; justify-content: space-between; gap: 1rem; flex-wrap: wrap; }
.detail-title-wrap { flex: 1 1 320px; min-width: 0; display: flex; flex-direction: column; gap: 0.4rem; }
.detail-title {
  display: flex; align-items: center; gap: 0.3rem; margin: 0;
  font-family: var(--db-font-display); font-style: italic; font-weight: 500; font-size: 1.8rem; line-height: 1.25; color: var(--db-text);
}
.detail-meta { font-size: 0.85rem; }
.detail-actions { display: flex; align-items: center; gap: 0.5rem; flex-wrap: wrap; }
.icon-btn.danger:hover:not(:disabled) { color: var(--db-danger); border-color: var(--db-danger); background: var(--db-danger-soft); }
.detail-actions .icon-btn { width: 42px; height: 42px; }

.detail-body { display: grid; grid-template-columns: minmax(0, 1.7fr) minmax(300px, 1fr); gap: 1.75rem; align-items: start; }
.detail-body.no-side { grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr); }
.side { display: flex; flex-direction: column; gap: 1.25rem; min-width: 0; }

.rooms-box { border: 1px solid var(--db-line); border-radius: var(--db-radius-chip); background: #fff; overflow: hidden; }
.drawer-bar { display: none; }
.rooms-content { padding: 1rem 1.1rem; display: flex; flex-direction: column; gap: 0.8rem; }
.side-title { display: flex; align-items: center; gap: 0.35rem; margin: 0; font-size: 0.95rem; font-weight: 600; color: var(--db-text); }
.side-title .count { margin-left: auto; font-weight: 400; }
.plan-board { padding: 0.5rem; border-radius: 8px; background: var(--db-chip-soft); }
.plan-board :deep(svg) { width: 100%; height: auto; max-height: 260px; display: block; }
.plan-board :deep(.room-rect.is-done) { cursor: pointer; }
.plan-board :deep(.room-rect.is-done:not(.is-active):hover .room-floor) { fill: var(--db-accent-deep); }
.plan-board :deep(.plan-name) { font-size: 26px; stroke-width: 5px; transform: translateY(14px); }
.rooms { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 0.3rem; }
.room {
  display: flex; align-items: center; gap: 0.7rem; width: 100%; padding: 0.4rem; border: 1px solid transparent;
  border-radius: 10px; background: none; font: inherit; text-align: left; cursor: pointer; transition: background 0.16s, border-color 0.16s;
}
.room:hover { background: var(--db-chip-soft); }
.room.on { border-color: var(--db-accent-deep); background: var(--db-chip-soft); }
.room-thumb { flex: none; width: 56px; height: 42px; border-radius: 6px; object-fit: cover; background: var(--db-chip); }
.room-text { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.room-text strong { font-size: 0.9rem; font-weight: 600; color: var(--db-text); }
.room-text small { font-size: 0.75rem; color: var(--db-text-soft); }
.room-budget { flex: none; font-size: 0.8rem; color: var(--db-text); font-variant-numeric: tabular-nums; }
.rooms-todo { display: flex; gap: 0.35rem; align-items: flex-start; margin: 0; font-size: 0.8rem; line-height: 1.5; color: var(--db-text-soft); }
.info-title { margin: 0; font-family: var(--db-font-display); font-style: italic; font-weight: 500; font-size: 1.3rem; color: var(--db-text); }

.rename-btn {
  display: grid; place-items: center; width: 36px; height: 36px; border: none; border-radius: 50%;
  background: none; color: var(--db-text-soft); font-size: 1rem; font-style: normal; cursor: pointer;
}
.rename-btn:hover { background: var(--db-chip-soft); color: var(--db-text); }
.title-input {
  width: 100%; box-sizing: border-box; padding: 0.3rem 0.6rem; border: 1px solid var(--db-accent-deep); border-radius: 8px;
  font-family: var(--db-font-display); font-style: italic; font-size: 1.6rem; color: var(--db-text);
}
.title-input:focus { outline: none; box-shadow: 0 0 0 3px var(--db-accent-soft); }

/* ── 分享彈窗外框 ── */
.overlay {
  position: fixed; inset: 0; z-index: 50; display: grid; place-items: center; padding: 1.5rem;
  background: rgba(0, 0, 0, 0.55);
}
.panel {
  max-height: 100%; overflow: auto;
  background: var(--db-card); border-radius: var(--db-radius-card); box-shadow: var(--db-shadow-card);
  padding: 1.25rem 1.5rem 1.75rem;
}
.panel:focus { outline: none; }
.panel-head { display: flex; align-items: center; justify-content: space-between; gap: 1rem; margin-bottom: 0.9rem; }
.panel-head h2 {
  margin: 0; font-family: var(--db-font-display); font-style: italic; font-weight: 500;
  font-size: 1.4rem; color: var(--db-text);
}
.x { display: grid; place-items: center; width: 40px; height: 40px; flex: none; border: 0; border-radius: 50%; background: none; font-size: 1.2rem; cursor: pointer; color: var(--db-text-soft); }
.x:hover { background: var(--db-chip-soft); color: var(--db-text); }

/* ── 圖片檢視 ── */
.viewer { display: flex; flex-direction: column; gap: 0.7rem; min-width: 0; position: sticky; top: 1rem; }
.stage {
  position: relative; aspect-ratio: 4 / 3; max-height: 72vh; width: 100%;
  border-radius: var(--db-radius-chip); background: #fff; border: 1px solid var(--db-line); overflow: hidden;
}
.main-img { width: 100%; height: 100%; object-fit: contain; display: block; cursor: zoom-in; }
.main-img.cover { object-fit: cover; }
.kinds { position: absolute; left: 10px; top: 10px; display: flex; gap: 2px; padding: 3px; border-radius: var(--db-radius-pill); background: rgba(255, 255, 255, 0.94); box-shadow: 0 1px 4px rgba(0, 0, 0, 0.15); }
.kind {
  padding: 0.25rem 0.8rem; border: 0; border-radius: var(--db-radius-pill);
  background: none; font: inherit; font-size: 0.8rem; cursor: pointer; color: var(--db-text);
}
.kind.on { background: var(--db-ink); color: #fff; }
.versions { display: flex; gap: 0.5rem; overflow-x: auto; padding-bottom: 2px; }
.ver { flex: 0 0 104px; padding: 0; border: 2px solid transparent; border-radius: 8px; background: none; cursor: pointer; text-align: center; }
.ver.on { border-color: var(--db-accent-ink); }
.ver img { width: 100%; aspect-ratio: 4 / 3; object-fit: cover; border-radius: 6px; display: block; }
.ver span { font-size: 0.7rem; color: var(--db-text-soft); }
.lightbox {
  position: fixed; inset: 0; z-index: 60; display: grid; place-items: center; padding: 1rem;
  background: rgba(0, 0, 0, 0.85); cursor: zoom-out;
}
.lightbox img { max-width: 100%; max-height: 100%; object-fit: contain; background: #fff; }

.info { display: flex; flex-direction: column; gap: 0.6rem; min-width: 0; }
.prompt { margin: 0; font-size: 0.98rem; line-height: 1.6; color: var(--db-text); }
.actions { display: flex; flex-wrap: wrap; align-items: center; gap: 0.6rem; margin-top: 0.4rem; }

.q-hint { margin: 0; font-size: 0.85rem; color: var(--db-text-soft); display: flex; align-items: center; gap: 0.35rem; }
.q-list { list-style: none; margin: 0 0 0.6rem; padding: 0; display: flex; flex-direction: column; gap: 0.5rem; }
.q-item { display: flex; align-items: center; gap: 0.6rem; }
.q-item-img { width: 36px; height: 36px; object-fit: contain; border-radius: 6px; background: var(--db-chip-soft); flex-shrink: 0; }
.q-item-name {
  flex: 1; min-width: 0; font-size: 0.85rem; color: var(--db-text);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.q-item-price { font-size: 0.85rem; color: var(--db-text); font-variant-numeric: tabular-nums; }
.q-fav {
  display: grid; place-items: center; width: 36px; height: 36px; flex-shrink: 0; border: none; border-radius: 50%;
  background: none; color: var(--db-text-soft); font-size: 1.2rem; cursor: pointer;
}
.q-fav:hover { background: var(--db-chip-soft); color: var(--db-text); }
.q-fav.on { color: var(--db-accent-ink); }
.meta { margin: 0; font-size: 0.85rem; color: var(--db-text-soft); display: flex; flex-wrap: wrap; gap: 0.2rem 0.9rem; }
.meta span { display: inline-flex; align-items: center; gap: 0.25rem; }
.link-btn { display: inline-flex; align-items: center; gap: 0.25rem; border: 0; background: none; padding: 0 0.4rem; font-size: 0.82rem; color: var(--db-text-soft); cursor: pointer; text-decoration: underline; }
.link-btn:hover { color: var(--db-danger); }
.q-box { border-top: 1px dashed #e8e6e1; padding-top: 0.6rem; }
.q-box summary {
  display: flex; justify-content: space-between; align-items: center; cursor: pointer;
  font-size: 0.92rem; color: var(--db-text); list-style: none;
}
.q-box summary::-webkit-details-marker { display: none; }
.q-box .chev { margin-left: 0.4rem; color: var(--db-text-soft); transition: transform 0.16s; }
.q-box[open] .chev { transform: rotate(180deg); }
.q-box summary span { flex: 1; display: inline-flex; align-items: center; gap: 0.35rem; }
.q-box .q-list { margin: 0.7rem 0 0; }

@media (max-width: 900px) {
  .designs { padding: 1.25rem 1rem 2.5rem; }
  .detail-body, .detail-body.no-side { grid-template-columns: 1fr; }
  .viewer { position: static; }
}

/* 手機：空間清單變成底部常駐抽屜（平常一條摘要，點了往上展開） */
@media (max-width: 700px) {
  .detail { padding-inline: 1rem; }
  .detail.has-drawer { padding-bottom: 5.5rem; }
  .detail-title { font-size: 1.35rem; }
  .detail-actions { width: 100%; }
  .detail-actions .db-btn { flex: 1; }
  .rooms-box {
    position: fixed; left: 0; right: 0; bottom: 0; z-index: 40;
    border: 0; border-top: 1px solid var(--db-line); border-radius: var(--db-radius-card) var(--db-radius-card) 0 0;
    box-shadow: 0 -6px 24px rgba(28, 24, 18, 0.12);
  }
  .drawer-bar {
    display: flex; align-items: center; gap: 0.5rem; width: 100%; min-height: 56px; padding: 0 1.1rem;
    border: 0; background: #fff; font: inherit; font-size: 0.92rem; color: var(--db-text); cursor: pointer;
  }
  .drawer-bar::before {
    content: ''; position: absolute; top: 6px; left: 50%; width: 36px; height: 4px; margin-left: -18px;
    border-radius: 2px; background: var(--db-line-strong);
  }
  .drawer-now { font-weight: 600; }
  .drawer-count { margin-left: auto; font-size: 0.8rem; color: var(--db-text-soft); }
  .drawer-bar .chev { transition: transform 0.2s; }
  .rooms-box.open .drawer-bar .chev { transform: rotate(180deg); }
  .rooms-content { display: none; max-height: 60vh; overflow-y: auto; padding-top: 0; }
  .rooms-box.open .rooms-content { display: flex; }
  .side-title { display: none; }
}

@media (max-width: 560px) {
  .overlay { padding: 0; place-items: stretch; }
  .share-panel { width: 100%; max-height: 100%; align-self: end; border-radius: var(--db-radius-card) var(--db-radius-card) 0 0; padding: 0 1rem 1.5rem; }
  .panel-head { position: sticky; top: 0; z-index: 2; margin: 0 -1rem 0.75rem; padding: 0.6rem 0.5rem 0.6rem 1rem; background: var(--db-paper); border-bottom: 1px solid var(--db-line); }
  .panel-head h2 { font-size: 1.15rem; min-width: 0; }
  .tool-btn, .copy-btn { min-height: 40px; }
  .ver { flex-basis: 84px; }
  .prompt { font-size: 0.9rem; }
  /* 觸控點擊範圍 */
  .icon-btn { width: 40px; height: 40px; }
  .del-btn { width: 40px; height: 40px; top: 6px; right: 6px; }
  .x { width: 44px; height: 44px; font-size: 1.3rem; }
}
</style>
