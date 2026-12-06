<script setup>
/** 登入前的提示：只開放受邀帳號，沒受邀的人導去看範例作品。用原生 dialog，Esc 與焦點鎖定不用自己做。 */
import { ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Icon } from '@iconify/vue'
import { useAuth } from '@/composables/useAuth'

// ponytail: 範例作品先連首頁；有固定的展示分享連結後改成 /s/<token>
const EXAMPLE_URL = '/#features'

const { loginNext, confirmSignIn } = useAuth()
const router = useRouter()
const dlg = ref(null)

watch(loginNext, v => {
  if (v && !dlg.value.open) dlg.value.showModal()
  else if (!v && dlg.value.open) dlg.value.close()
})

const close = () => { loginNext.value = null }
function seeExamples() {
  close()
  router.push(EXAMPLE_URL)
}
</script>

<template>
  <dialog ref="dlg" class="notice" aria-labelledby="ln-title" @close="close" @click.self="close">
    <div class="body">
      <span class="ico" aria-hidden="true"><Icon icon="mdi:account-lock-outline" /></span>
      <h2 id="ln-title">目前僅限受邀帳號</h2>
      <p>伺服器資源有限，暫時只開放受邀使用。</p>
      <div class="actions">
        <button type="button" class="db-btn" @click="confirmSignIn">
          <Icon icon="mdi:google" aria-hidden="true" />用受邀帳號登入
        </button>
        <button type="button" class="db-btn db-btn--ghost" @click="seeExamples">先看範例作品 →</button>
      </div>
      <button type="button" class="x" aria-label="關閉" @click="close"><Icon icon="mdi:close" aria-hidden="true" /></button>
    </div>
  </dialog>
</template>

<style scoped>
/* 全站 reset 把 margin 歸零，dialog 原生的 margin:auto 置中要補回來 */
.notice {
  margin: auto; width: min(420px, calc(100vw - 2rem)); max-height: calc(100dvh - 2rem); overflow-y: auto; padding: 0; border: 0;
  border-radius: var(--db-radius-card); background: var(--db-card, #fff); box-shadow: var(--db-shadow-card);
}
.notice::backdrop { background: rgba(20, 18, 14, 0.45); backdrop-filter: blur(3px); }
.body { position: relative; display: flex; flex-direction: column; align-items: center; gap: 0.6rem; padding: 2rem 1.75rem 1.6rem; text-align: center; }
.ico {
  display: grid; place-items: center; width: 60px; height: 60px; border-radius: 50%;
  background: var(--db-chip-soft); color: var(--db-accent-ink); font-size: 1.8rem;
}
h2 { margin: 0.2rem 0 0; font-family: var(--db-font-display); font-style: italic; font-weight: 500; font-size: 1.3rem; color: var(--db-text); text-wrap: balance; }
p { margin: 0; line-height: 1.75; font-size: 0.92rem; color: var(--db-text-soft); }
.actions { display: flex; flex-direction: column; gap: 0.5rem; width: 100%; margin-top: 0.8rem; }
.actions .db-btn { justify-content: center; min-height: 44px; }
.x {
  position: absolute; top: 8px; right: 8px; display: grid; place-items: center; width: 44px; height: 44px;
  border: 0; border-radius: 50%; background: none; color: var(--db-text-soft); font-size: 1.3rem; cursor: pointer;
}
.x:hover { background: var(--db-chip-soft); color: var(--db-text); }
.x:focus-visible { outline: 3px solid var(--db-accent-ink); outline-offset: 2px; }

/* 手機：貼底的面板，按鈕在拇指範圍內 */
@media (max-width: 560px) {
  .notice { margin: auto 0 0; width: 100%; max-width: 100%; border-radius: var(--db-radius-card) var(--db-radius-card) 0 0; }
  .body { padding: 1.75rem 1.25rem calc(1.25rem + env(safe-area-inset-bottom)); }
}
</style>
