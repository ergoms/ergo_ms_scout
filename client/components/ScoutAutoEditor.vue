<script setup>
import { computed } from 'vue'
import { useAppI18n } from '@/i18n/useAppI18n.js'
import { ArrowRight } from '@lucide/vue'
import { validSource } from '../js/workflowState.js'
import { autoBudget } from '../js/crawlLimits.js'

const form = defineModel({ type: Object, required: true })
defineProps({ disabled: Boolean, urlError: String })
defineEmits(['back', 'preview'])
const { t } = useAppI18n()
const budget = computed(() => autoBudget(form.value.autoPages))
const limits = [
  ['max_seconds', 'crawlSeconds', 43200],
  ['max_total_bytes', 'crawlBytes', 1000000000],
  ['frontier_cap', 'frontierCap', 20000],
]
const defaultHost = computed(() =>
  validSource(form.value.url) ? new URL(form.value.url).hostname : 'example.org',
)
</script>

<template>
  <form class="scout-ai-stage" @submit.prevent="$emit('preview')">
    <div class="scout-two-pane">
      <fieldset class="scout-card d-grid gap-3" :disabled="disabled">
        <label class="scout-input-label">
          {{ t('scout.design.auto.start') }}
          <input
            id="scout-auto-url"
            v-model="form.url"
            type="url"
            required
            maxlength="2000"
            class="form-control"
            placeholder="https://example.org/catalog/"
          />
        </label>
        <p v-if="urlError" role="alert" class="scout-warning">{{ urlError }}</p>
        <label class="scout-input-label">
          {{ t('scout.design.auto.scope') }}
          <select id="scout-auto-scope" v-model="form.autoLinks" class="form-select">
            <option value="follow">{{ t('scout.design.auto.follow') }}</option>
            <option value="catalog">{{ t('scout.design.auto.catalog') }}</option>
          </select>
        </label>
        <label class="scout-input-label">
          {{ t('scout.design.auto.filter') }}
          <input
            id="scout-auto-filter"
            v-model="form.autoFilter"
            class="form-control"
            maxlength="300"
            placeholder="/items/"
          />
        </label>
        <div class="row gx-3 gy-0 row-gap-3">
          <label class="col-sm-6 scout-input-label">
            {{ t('scout.flow.crawlPages') }}
            <input
              id="scout-auto-pages"
              v-model.number="form.autoPages"
              class="form-control"
              type="number"
              min="1"
              max="10000"
              required
            />
          </label>
          <label class="col-sm-6 scout-input-label">
            {{ t('scout.flow.depth') }}
            <input
              id="scout-auto-depth"
              v-model.number="form.autoDepth"
              class="form-control"
              type="number"
              min="0"
              max="5"
              required
            />
          </label>
        </div>
        <label class="d-flex align-items-start gap-2">
          <input
            id="scout-auto-pagination"
            v-model="form.autoPagination"
            class="form-check-input flex-shrink-0"
            type="checkbox"
          />
          <span>{{ t('scout.design.auto.pagination') }}</span>
        </label>
        <label class="scout-input-label">
          {{ t('scout.flow.allowedHosts') }}
          <input
            id="scout-auto-hosts"
            v-model="form.autoHosts"
            class="form-control"
            :placeholder="defaultHost"
          />
        </label>
        <label v-if="form.autoDepth > 0" class="d-flex align-items-start gap-2">
          <input
            id="scout-auto-dynamic"
            v-model="form.autoDynamic"
            class="form-check-input flex-shrink-0"
            type="checkbox"
          />
          <span>{{ t('scout.design.auto.dynamic') }}</span>
        </label>
        <div v-if="form.autoDynamic && form.autoDepth > 0" class="d-grid gap-2">
          <label class="scout-input-label">
            {{ t('scout.design.auto.clicks') }}
            <input
              id="scout-auto-clicks"
              v-model.number="form.autoClicks"
              type="number"
              min="1"
              max="20"
              required
              class="form-control"
            />
          </label>
          <small class="scout-muted">{{ t('scout.design.auto.browser') }}</small>
        </div>
        <label class="d-flex align-items-start gap-2">
          <input
            id="scout-auto-images"
            v-model="form.autoImages"
            class="form-check-input flex-shrink-0"
            type="checkbox"
          />
          <span>{{ t('scout.design.auto.images') }}</span>
        </label>
        <div v-if="form.autoImages" class="d-grid gap-2">
          <label class="scout-input-label">
            {{ t('scout.design.auto.imageFilter') }}
            <input
              id="scout-auto-image-filter"
              v-model="form.autoImageFilter"
              class="form-control"
              maxlength="300"
            />
          </label>
          <label class="scout-input-label">
            {{ t('scout.design.auto.imageCount') }}
            <input
              id="scout-auto-image-count"
              v-model.number="form.autoMaxImages"
              type="number"
              min="1"
              max="10000"
              required
              class="form-control"
            />
          </label>
          <small class="scout-muted">{{ t('scout.design.auto.imageHint') }}</small>
        </div>
        <details>
          <summary>{{ t('scout.design.auto.budget') }}</summary>
          <div class="d-grid gap-2 mt-3">
            <label v-for="[key, label, max] in limits" :key="key" class="scout-input-label">
              {{ t('scout.flow.' + label) }}
              <input
                :id="'scout-auto-' + key"
                v-model.number="form.autoBudget[key]"
                :placeholder="String(budget[key])"
                type="number"
                min="1"
                :max="max"
                class="form-control"
              />
            </label>
          </div>
        </details>
      </fieldset>
      <aside class="scout-card">
        <header class="scout-panel-heading">
          <h2>{{ t('scout.design.auto.details') }}</h2>
        </header>
        <p>{{ t('scout.design.auto.bounds') }}</p>
        <p class="scout-muted">{{ t('scout.design.auto.limits') }}</p>
        <p>{{ t('scout.design.auto.stops') }}</p>
        <strong>{{ t('scout.design.startsAfterReview') }}</strong>
      </aside>
    </div>
    <div class="scout-action-dock">
      <button
        type="button"
        class="btn btn-outline-secondary"
        :disabled="disabled"
        @click="$emit('back')"
      >
        {{ t('scout.workspace.changeMode') }}
      </button>
      <button type="submit" class="btn btn-primary" :disabled="disabled">
        {{ t(disabled ? 'scout.flow.preparing' : 'scout.design.auto.preview') }}
        <ArrowRight :size="17" aria-hidden="true" />
      </button>
    </div>
  </form>
</template>
