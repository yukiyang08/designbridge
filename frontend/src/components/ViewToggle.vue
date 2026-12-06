<script setup>
/** 平面圖步驟與照片入口共用的檢視切換（2D 平面／3D 立體…），v-model 是目前的 key。 */
import { Icon } from '@iconify/vue'

defineProps({
  // [{ key, num?, label, icon }]
  modes: { type: Array, required: true },
  ariaLabel: { type: String, default: '檢視模式' },
})
const model = defineModel({ type: String, required: true })
</script>

<template>
  <div class="view-toggle" role="radiogroup" :aria-label="ariaLabel">
    <button
      v-for="m in modes" :key="m.key" type="button" role="radio"
      :aria-checked="model === m.key" :class="{ active: model === m.key }"
      @click="model = m.key"
    >
      <Icon :icon="m.icon" width="18" aria-hidden="true" />
      <template v-if="m.num">{{ m.num }} </template>{{ m.label }}
    </button>
  </div>
</template>

<style scoped>
.view-toggle {
  display: inline-flex;
  padding: 3px;
  border: 1px solid var(--db-line);
  border-radius: var(--db-radius-pill);
  background: var(--db-chip-soft);
}
.view-toggle button {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  min-height: 40px;
  padding: 0 1.1rem 0 0.9rem;
  border: none;
  border-radius: var(--db-radius-pill);
  background: none;
  color: var(--db-text-soft);
  font-family: var(--db-font-body);
  font-size: 0.95rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.18s, color 0.18s, box-shadow 0.18s;
}
.view-toggle button:hover:not(.active) { color: var(--db-text); }
.view-toggle button.active {
  background: var(--db-ink);
  color: #fff;
  box-shadow: 0 2px 8px rgba(28, 24, 18, 0.18);
}
.view-toggle button:focus-visible { outline: 2px solid var(--db-accent-deep); outline-offset: 2px; }
@media (max-width: 640px) {
  .view-toggle { display: flex; width: 100%; }
  .view-toggle button { flex: 1; justify-content: center; min-height: 44px; }
}
</style>
