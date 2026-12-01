/**
 * 照片 ↔ 平面圖的近似換算，讓使用者在照片上拖家具時能即時對到平面圖座標（反之亦然）。
 * 模型：水平拍攝的針孔相機站在近牆（平面圖 y=1）中間附近，看向遠牆。
 *   照片框底緣 v（家具碰地點）＝ vh + k / z，z = 家具前緣離近牆的公尺數 + 相機退後距離
 *   照片框中心 u ＝ 0.5 + fx·(X − xc) / z，X = 家具中心離房間中線的公尺數
 * vh、k、fx、xc 用偵測結果（照片框 ↔ 後端以地板幾何換算的位置）擬合，資料不夠就用預設值。
 * 只用「位移量」換算（新位置 − 原位置），原位置永遠對得上照片框，擬合誤差只影響搬動距離。
 */
const CAM_BACK = 0.3   // 相機在近牆前方約 30cm（拍照的人站在房間內）

function linfit(xs, ys) {
  const n = xs.length
  const mx = xs.reduce((a, b) => a + b, 0) / n, my = ys.reduce((a, b) => a + b, 0) / n
  let sxx = 0, sxy = 0
  for (let i = 0; i < n; i++) { sxx += (xs[i] - mx) ** 2; sxy += (xs[i] - mx) * (ys[i] - my) }
  if (sxx < 1e-9) return null
  const a = sxy / sxx
  return { a, b: my - a * mx }
}

/**
 * @param items  [{ box:[x0,y0,x1,y1] 0~1, p:{x,y,w,h} 平面圖 }]
 * @param aspect 照片寬 / 高
 */
export function fitPhotoCamera(items, roomW, roomD, aspect = 4 / 3, hfovDeg = 70) {
  const fx0 = 0.5 / Math.tan((hfovDeg * Math.PI) / 360)
  const zOf = (p) => Math.max(0.3, (1 - (p.y + p.h)) * roomD + CAM_BACK)
  const xOf = (p) => (p.x + p.w / 2 - 0.5) * roomW
  // 底緣被畫面切到的看不到碰地點，不拿來擬合
  const ok = items.filter(({ box }) => box && box[3] < 0.97)

  let vh = 0.42, k = fx0 * aspect * 1.4   // 預設：視線略高於畫面中央、眼高約 1.4m
  const fv = ok.length >= 2 && linfit(ok.map(({ p }) => 1 / zOf(p)), ok.map(({ box }) => box[3]))
  if (fv && fv.a > 0.05 && fv.b > 0.1 && fv.b < 0.8) { k = fv.a; vh = fv.b }

  let fx = fx0, xc = 0
  const fu = ok.length >= 2 && linfit(ok.map(({ p }) => xOf(p)), ok.map(({ box, p }) => ((box[0] + box[2]) / 2 - 0.5) * zOf(p)))
  if (fu && fu.a > 0.25 && fu.a < 2.5) { fx = fu.a; xc = -fu.b / fu.a }

  const toImage = (p) => {
    const z = zOf(p)
    return { u: 0.5 + (fx * (xOf(p) - xc)) / z, v: vh + k / z, z }
  }
  // 照片上的底緣中心 (u, v) → 平面圖的家具中心 x 與前緣 y+h（比例座標）
  const toFloor = (u, v) => {
    const z = k / Math.max(v - vh, 0.02)
    const X = ((u - 0.5) * z) / fx + xc
    return { cx: X / roomW + 0.5, front: 1 - (z - CAM_BACK) / roomD }
  }
  return { toImage, toFloor }
}
