<script setup>
/** 邀請連結落地頁：登入後（路由守衛處理）加入為共編者，再導去「我的設計」。 */
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Icon } from '@iconify/vue'
import { authFetch } from '@/config/api'
import sceneBg from '@/assets/figma/room-bg.webp'

const route = useRoute()
const router = useRouter()
const error = ref('')

onMounted(async () => {
  try {
    const res = await authFetch(`/api/invite/${encodeURIComponent(route.params.token)}`, { method: 'POST' })
    if (!res.ok) throw new Error(res.status)
    router.replace('/designs')
  } catch (e) {
    error.value = e.message === '404' ? '這個邀請連結已失效'
      : e.message === '401' ? '請先登入後再開啟邀請連結' : '加入失敗，請稍後再試'
  }
})
</script>

<template>
  <div class="db-scene" :style="{ '--db-scene-image': `url(${sceneBg})` }">
    <div class="db-card box">
      <span :class="['ico', { bad: error }]" aria-hidden="true">
        <Icon :icon="error ? 'mdi:link-variant-off' : 'mdi:account-multiple-plus-outline'" />
      </span>
      <template v-if="error">
        <p class="db-error">{{ error }}</p>
        <router-link to="/designs" class="db-btn db-btn--sm"><Icon icon="mdi:arrow-left" aria-hidden="true" />回我的設計</router-link>
      </template>
      <p v-else class="msg" aria-busy="true"><Icon icon="mdi:loading" class="spin" aria-hidden="true" /> 正在加入共編…</p>
    </div>
  </div>
</template>

<style scoped>
.box { margin: 4rem auto; padding: 2.25rem 2rem; max-width: 420px; text-align: center; display: flex; flex-direction: column; gap: 1rem; align-items: center; }
.ico {
  display: grid; place-items: center; width: 68px; height: 68px; border-radius: 50%;
  background: var(--db-ink); color: #fff; font-size: 2rem;
}
.ico.bad { background: var(--db-danger-soft); color: var(--db-danger); }
.msg { margin: 0; display: flex; align-items: center; gap: 0.4rem; color: var(--db-text-soft); }
.box .db-btn { text-decoration: none; }
.spin { animation: spin 0.9s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .spin { animation: none; } }
</style>
