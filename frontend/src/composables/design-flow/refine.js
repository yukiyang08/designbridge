import { computed, ref } from 'vue'
import { jsonFetch } from '@/config/api'
import {
  requestState,
  error, result,
  refineCanvasRef, manualMaskPath, lastGeneratedImage, refineHistory, spacePhotoPath, spaceImage,
  outputAspect, textPrompt, planSource, cadActiveRoomId, projectId, spaceInfo,
} from './state'
import { uploadFile } from './common'
import { snapshotCurrentCadRoom } from './cad'

/* ══ Step: 微調編輯 ══════════════════════════════════════ */

// 微調只讓圖模糊，不能用全域 loading（會把整個步驟換成載入畫面、編輯器跟著卸載）
export const refining = ref(false)

export async function handleMaskReady(blob) {
  const file = new File([blob], 'mask.png', { type: 'image/png' })
  manualMaskPath.value = await uploadFile(file)
}

export const canUndoRefine = computed(() => {
  const last = refineHistory.value.at(-1)
  return !!last && last.to === lastGeneratedImage.value?.path
})

export function undoRefine() {
  if (!canUndoRefine.value) return
  const { from } = refineHistory.value.pop()
  lastGeneratedImage.value = from
  // 耗時紀錄也退回上一版：拿掉最後一輪微調
  let runs = result.value?.timing_runs || []
  if (runs.at(-1)?.kind === 'quotation') runs = runs.slice(0, -1)   // 微調後那張圖的估價
  const timing_runs = runs.at(-1)?.kind === 'refine' ? runs.slice(0, -1) : runs
  result.value = { ...(result.value || {}), generated_image_path: from.path, generated_image_url: from.url, quotation_result: null, timing_runs }
  if (planSource.value === 'cad' && cadActiveRoomId.value) snapshotCurrentCadRoom()
}

export async function submitRefine() {
  if (!textPrompt.value.trim()) { error.value = '請輸入調整需求'; return }
  const requestId = ++requestState.current
  error.value = ''
  refining.value = true
  try {
    let mask_image_path
    const maskBlob = await refineCanvasRef.value?.getMaskBlob()
    if (maskBlob) {
      mask_image_path = await uploadFile(new File([maskBlob], 'mask.png', { type: 'image/png' }))
      manualMaskPath.value = mask_image_path
    }

    const initial_image_path = lastGeneratedImage.value?.path
      || spacePhotoPath.value
      || (spaceImage.file ? await uploadFile(spaceImage.file) : undefined)

    const res = await jsonFetch('/api/generate', {
      text_prompt: textPrompt.value,
      initial_image_path,
      no_style_reference: true,
      refine_mode: true,
      output_aspect: outputAspect.value,
      mask_image_path,
      prior_timing_runs: result.value?.timing_runs || undefined,   // 串上前面流程的耗時
      // 帶上這間的風格：微調結果會存成這間房的最新紀錄，沒有風格的話，重開後「套用到其他房間」會說還沒完成
      plan: result.value?.style_params ? { style_params: result.value.style_params } : undefined,
      project_id: projectId.value,
      ...spaceInfo(),
    })
    if (!res.ok) throw new Error(`${res.status}`)
    const data = await res.json()
    // 後端所有修圖服務都失敗時會回傳原圖副本（backend=placeholder），不能當成功
    if (data.backend === 'placeholder') throw new Error('AI 修圖服務沒有產生新圖，請查看後端訊息（例如 fal.ai 額度用完）')
    if (requestId === requestState.current) {
      const before = lastGeneratedImage.value
      result.value = {
        ...(result.value || {}), ...data,
        // 局部修改不跑風格搜尋、回傳 null；保留原本的，整層套用風格才拿得到
        style_params: data.style_params || result.value?.style_params || null,
        quotation_result: null,   // 圖變了，舊報價作廢
      }
      if (data.generated_image_path) {
        if (before?.path) refineHistory.value.push({ from: before, to: data.generated_image_path })
        lastGeneratedImage.value = { path: data.generated_image_path, url: data.generated_image_url || null }
      }
      // 微調也是同一間房的最新結果，重新存一次快照，回來看到的才是微調後的版本
      if (planSource.value === 'cad' && cadActiveRoomId.value) snapshotCurrentCadRoom()
    }
  } catch (e) {
    if (requestId === requestState.current) error.value = `微調失敗：${e.message}`
  } finally {
    if (requestId === requestState.current) refining.value = false
  }
}
