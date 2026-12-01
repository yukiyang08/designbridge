/**
 * 家具 90° 旋轉：2D 編輯器與 3D 預覽共用，兩邊轉出來的結果才一致。
 * 整件家具繞中心轉（長寬用公尺對調再換回比例，非正方形房間才不會變形），轉完超出牆就推回牆內；
 * 有正面的家具一併更新 front（far/near/left/right），後端箭頭、生圖、3D 都照使用者的方向。
 */
export const CW = { up: 'right', right: 'down', down: 'left', left: 'up' }
export const SCREEN_TO_FRONT = { up: 'far', down: 'near', left: 'left', right: 'right' }
export const FRONT_TO_SCREEN = { far: 'up', near: 'down', left: 'left', right: 'right' }
// 桌几、盆栽、地毯等四面都一樣的家具不標正面
export const NO_FRONT_TYPES = new Set([
  'coffee_table', 'side_table', 'dining_table', 'desk', 'plant', 'rug', 'carpet', 'lamp', 'bean_bag', 'drying_rack',
])
export const hasFront = (item) => !!item && !NO_FRONT_TYPES.has(item.type)
// 使用者轉過的以 front 為準（後端健檢回來前就要看得到），其餘用後端推算的朝向
export const faceOf = (item, facing) => (hasFront(item)
  ? FRONT_TO_SCREEN[item.front] || facing?.[item.id] || '' : '')

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v))

export function rotateItem(item, times, { roomW, roomD, bounds = { x0: 0, x1: 1, y0: 0, y1: 1 }, facing } = {}) {
  let rotation = item.rotation || 0
  let face = faceOf(item, facing) || 'up'
  for (let i = 0; i < times; i++) {
    rotation = (rotation + 90) % 360
    face = CW[face]
  }
  let { x, y, w, h } = item
  if (times % 2) {
    const b = bounds
    const cx = x + w / 2, cy = y + h / 2
    w = Math.min((item.h * roomD) / roomW, b.x1 - b.x0)
    h = Math.min((item.w * roomW) / roomD, b.y1 - b.y0)
    x = clamp(cx - w / 2, b.x0, b.x1 - w)
    y = clamp(cy - h / 2, b.y0, b.y1 - h)
  }
  const next = { ...item, x, y, w, h, rotation }
  if (hasFront(item)) next.front = SCREEN_TO_FRONT[face]
  return next
}
