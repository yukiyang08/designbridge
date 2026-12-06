<script setup>
/**
 * 個人專區 — Figma MacBook Air - 14
 *
 * 設計稿的側欄只有「歷史設計 / 家具收藏」，白色主面板是空的。這裡補上第三項
 * 「家具查詢」：那是既有的 /furniture 頁，舊版靠工作台的浮動按鈕進入，新版工作台
 * 沒有浮動按鈕了，不給它一個入口就會變成沒人找得到的孤兒頁。
 */
import { onMounted } from 'vue'
import { RouterLink } from 'vue-router'
import { useAuth } from '@/composables/useAuth'
import { useMe } from '@/composables/useMe'
import AppNav from '@/components/shell/AppNav.vue'
import { useFurnitureSelection } from '@/composables/useFurnitureSelection'
import sceneBg from '@/assets/figma/room-bg.webp'

const { selectedCount } = useFurnitureSelection()
const { user, signOut } = useAuth()

const { me, refreshMe } = useMe()
onMounted(refreshMe)   // 點數會變，進個人專區時拿最新的

const SECTIONS = [
  {
    to: '/cart',
    label: '家具收藏',
    desc: '在估價與家具查詢中收藏的商品，集中在這裡對照價格與購買連結。',
  },
]
</script>

<template>
  <div class="db-scene account" :style="{ '--db-scene-image': `url(${sceneBg})` }">
    <AppNav />

    <div class="db-card account-card">
      <main class="main">
        <h1 class="title">個人專區</h1>
        <p class="lead">
          {{ user?.user_metadata?.name || user?.email }}
          <span v-if="user?.user_metadata?.name">（{{ user.email }}）</span>
          · <a href="#" @click.prevent="signOut">登出</a>
        </p>
        <p v-if="me?.role === 'pending'" class="lead credits">
          目前僅限受邀帳號：伺服器資源有限，暫時只開放受邀使用。
          <RouterLink to="/#features">先看看範例作品 →</RouterLink>
        </p>
        <p v-else-if="me" class="lead credits">
          {{ me.role === 'admin' ? '管理員（生圖不扣點）' : `剩餘生圖點數：${me.credits} 點` }}
        </p>

        <div class="cards">
          <RouterLink v-for="s in SECTIONS" :key="s.to" :to="s.to" class="entry">
            <h2>
              {{ s.label }}
              <span v-if="s.to === '/cart' && selectedCount" class="count">{{ selectedCount }}</span>
            </h2>
            <p>{{ s.desc }}</p>
            <span class="go">前往 →</span>
          </RouterLink>
          <RouterLink v-if="me?.role === 'admin'" to="/admin" class="entry">
            <h2>後台管理</h2>
            <p>查看所有帳號，設定角色與生圖點數。</p>
            <span class="go">前往 →</span>
          </RouterLink>
        </div>
      </main>
    </div>
  </div>
</template>

<style scoped>
.account { display: flex; flex-direction: column; padding-bottom: 3rem; }

.account-card {
  display: grid;
  grid-template-columns: 1fr;
  min-height: 560px;
  margin-top: 1.25rem;
  overflow: hidden;
}

/* 設計稿的側欄是白底、純文字連結 */
.side {
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
  padding: 2rem 1rem;
  border-right: 1px solid var(--db-line);
}
.side-item {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.65rem 0.85rem;
  border-radius: var(--db-radius-chip);
  color: var(--db-text);
  font-family: var(--db-font-display);
  font-style: normal;
  font-size: 1.1rem;
  text-decoration: none;
  transition: background 0.16s, color 0.16s;
}
.side-item:hover { background: var(--db-chip-soft); }
.side-item.router-link-active { background: var(--db-accent); color: var(--db-on-accent); }

.main { padding: 2.5rem clamp(1.5rem, 3vw, 2.75rem); }

.title {
  margin: 0 0 0.4rem;
  font-family: var(--db-font-display);
  font-style: italic;
  font-weight: 500;
  font-size: 1.9rem;
  color: var(--db-text);
}
.lead { margin: 0 0 2rem; color: var(--db-text-soft); }
.lead:has(+ .credits) { margin-bottom: 0.4rem; }

.cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 1.25rem;
}

.entry {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  padding: 1.35rem;
  border: 2px solid var(--db-line);
  border-radius: var(--db-radius-chip);
  color: inherit;
  text-decoration: none;
  transition: border-color 0.16s, transform 0.16s, box-shadow 0.16s;
}
.entry:hover {
  border-color: var(--db-accent);
  transform: translateY(-3px);
  box-shadow: var(--db-shadow-soft);
}
.entry h2 {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin: 0;
  font-family: var(--db-font-display);
  font-style: italic;
  font-weight: 500;
  font-size: 1.2rem;
}
.entry p {
  margin: 0;
  flex: 1;
  font-size: 0.86rem;
  line-height: 1.7;
  color: var(--db-text-soft);
}
.go { color: var(--db-accent-deep); font-size: 0.85rem; }

.count {
  display: inline-grid;
  place-items: center;
  min-width: 20px; height: 20px;
  padding: 0 6px;
  border-radius: var(--db-radius-pill);
  background: var(--db-accent);
  color: var(--db-on-accent);
  font-family: var(--db-font-body);
  font-style: normal;
  font-size: 0.7rem;
}
.side-item.router-link-active .count { background: #fff; color: var(--db-accent-deep); }

@media (max-width: 780px) {
  .account-card { grid-template-columns: 1fr; }
  .side {
    flex-direction: row;
    overflow-x: auto;
    border-right: none;
    border-bottom: 1px solid var(--db-line);
    padding: 1rem;
  }
  .side-item { white-space: nowrap; }
}
@media (prefers-reduced-motion: reduce) {
  .entry:hover { transform: none; }
}
</style>
