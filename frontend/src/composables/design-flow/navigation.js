import { cancelCadBatch } from './cadBatch'
import {
  steps, stepIndex, error, planSource,
  floorPlanUrl, floorPlanPath, sceneGraph, editPlacements, layoutViewMode, layoutRenderConfig,
  floorPlanUpload, uploadedPlanUrl, uploadedPlanPath, uploadTotalPing, detectedRooms, planParseIssue,
  cadPlanResult, cadActiveRoomId, cadRoomStatus, cadRoomSnapshots, openingEdits, cadOverview, cadDetectedPlacements,
  spacePhoto, spacePhotoPath, spaceImage, styleRefImage, photoDetection, photoLayoutError,
  photoVersions, photoCurrent, photoBusy, photoStyleId, photoStylePrompt, photoPlanPrompt,
  result, loading, extraPrompt,
  styleCandidates, styleCandidatePool, candidatesSearched, confirmedStyle, matchedStylePreview,
  lastGeneratedImage, manualMaskPath, refineHistory, textPrompt,
  panoUrl, panoError, panoLoading, quotationError,
  timers, saveDraft, projectId,
} from './state'

export function goStep(i) {
  stepIndex.value = Math.max(0, Math.min(steps.value.length - 1, i))
  error.value = ''
}
export function nextStep() { goStep(stepIndex.value + 1) }
export function prevStep() { goStep(stepIndex.value - 1) }

// 用步驟 key（而不是絕對 index）跳頁——同一個 key 在不同入口路徑（generate/upload/cad…）
// 對應到的 index 不一樣，呼叫端不用自己 import steps 再 findIndex。
export function goToStepKey(key) {
  goStep(steps.value.findIndex(s => s.key === key))
}

export function confirmDiscard(msg = '目前生成的設計會被清除，確定重新開始嗎？') {
  const hasWork = !!result.value || photoVersions.value.length > 1 || Object.keys(cadRoomStatus.value || {}).length > 0
  return !hasWork || window.confirm(msg)
}

export function startFlow(source) {
  resetFlow()
  planSource.value = source
  stepIndex.value = 0
  saveDraft()   // 路由守衛靠它判斷「是從入口頁進來的」
}

export function resetFlow() {
  projectId.value = crypto.randomUUID()
  planSource.value = 'generate'
  stepIndex.value = 0
  floorPlanUrl.value = ''
  floorPlanPath.value = ''
  sceneGraph.value = null
  editPlacements.value = []
  clearTimeout(timers.floorPlanUpdate); timers.floorPlanUpdate = null
  clearTimeout(timers.search); timers.search = null
  layoutViewMode.value = '2d'
  layoutRenderConfig.value = null
  floorPlanUpload.remove()
  uploadedPlanUrl.value = ''
  uploadedPlanPath.value = ''
  uploadTotalPing.value = null   // 坪數決定比例尺，沿用上一張圖（例如單間浴室）的值會把整層縮成幾坪
  detectedRooms.value = []
  planParseIssue.value = null
  cadPlanResult.value = null
  cadActiveRoomId.value = null
  cadRoomStatus.value = {}
  cadRoomSnapshots.value = {}
  cadDetectedPlacements.value = {}
  cadOverview.value = false
  openingEdits.value = {}
  cancelCadBatch()
  spacePhoto.remove()
  spacePhotoPath.value = ''
  photoDetection.value = null
  photoLayoutError.value = ''
  photoVersions.value = []
  photoCurrent.value = 0
  photoBusy.value = ''
  photoStyleId.value = ''
  photoStylePrompt.value = ''
  photoPlanPrompt.value = ''
  spaceImage.remove()
  styleRefImage.remove()
  result.value = null
  extraPrompt.value = ''   // 描述會存進草稿，不清掉的話上一個設計打的字會帶進新的設計
  error.value = ''
  loading.value = false
  styleCandidates.value = []
  styleCandidatePool.value = []
  candidatesSearched.value = false
  confirmedStyle.value = null
  matchedStylePreview.value = null
  lastGeneratedImage.value = null
  manualMaskPath.value = ''
  refineHistory.value = []
  textPrompt.value = ''
  panoUrl.value = null
  panoError.value = ''
  panoLoading.value = false
  quotationError.value = ''
}
