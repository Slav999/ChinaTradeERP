<template>
  <div class="notification-center" ref="root">
    <button
      type="button"
      class="notification-button"
      :title="$t('Notifications')"
      @click="togglePanel"
    >
      <i class="bi bi-bell fs-4"></i>
      <span v-if="unreadCount" class="notification-badge">{{ unreadCount > 99 ? '99+' : unreadCount }}</span>
      <span class="small mt-1 d-none d-lg-block">{{ $t('Notifications') }}</span>
    </button>

    <Teleport to="body">
    <div v-if="isOpen" ref="panel" class="notification-panel shadow" :style="{ top: toastTop }">
      <div class="notification-header">
        <span><strong>{{ $t('Notifications') }}</strong><small>{{ $t('Work events and reminders') }}</small></span>
        <button v-if="unreadCount" class="btn btn-link btn-sm p-0" @click="markAllRead">
          {{ $t('Mark all as read') }}
        </button>
      </div>
      <div class="d-flex gap-2 px-3 py-2 border-bottom" role="group" :aria-label="$t('Notification filter')">
        <button v-for="filter in ['all', 'unread']" :key="filter" type="button" class="btn btn-sm" :class="notificationFilter === filter ? 'btn-primary' : 'btn-outline-secondary'" :aria-pressed="notificationFilter === filter" :disabled="fetching" @click="setFilter(filter)">{{ $t(filter === 'all' ? 'All' : 'Unread') }}</button>
      </div>
      <div v-if="isLoading" class="text-muted text-center py-4">{{ $t('Loading...') }}</div>
      <div v-else-if="!items.length" class="text-muted text-center py-4">{{ $t(notificationFilter === 'unread' ? 'No unread notifications' : 'No notifications') }}</div>
      <template v-else>
        <div
          v-for="item in items"
          :key="item.key"
          class="notification-item"
          :class="{ unread: !item.is_read }"
        >
          <button type="button" class="notification-open" @click="openNotification(item)">
            <span class="notification-icon" :class="`severity-${item.severity}`">
              <i :class="item.kind === 'note_reminder' ? 'bi bi-journal-text' : ['supplier_submission', 'payment_receipt', 'logistics_upload'].includes(item.kind) ? 'bi bi-file-earmark-check' : item.kind === 'stock_weekly' ? 'bi bi-calendar-check' : 'bi bi-exclamation-triangle'"></i>
            </span>
            <span class="notification-copy">
              <span class="notification-title" :data-i18n-skip="item.kind === 'note_reminder' ? '' : null">{{ item.title }}</span>
              <span class="notification-message" :class="{'note-reminder-copy':item.kind === 'note_reminder'}" :data-i18n-skip="item.kind === 'note_reminder' ? '' : null">{{ item.message }}</span>
              <span class="notification-time">{{ formatDate(item.created_at) }}</span>
            </span>
            <span v-if="!item.is_read" class="unread-dot"></span>
          </button>
          <div class="notification-actions">
            <button v-if="item.payload?.waybill" type="button" class="btn btn-link btn-sm p-0" @click.stop="copyWaybill(item)">
              <i class="bi bi-copy me-1"></i>{{ $t(copiedWaybillKey === item.key ? 'Copied' : 'Copy waybill number') }}
            </button>
            <a v-if="item.payload?.document_url" :href="item.payload.document_url" class="small" target="_blank" rel="noopener">{{ $t('Download document') }}</a>
            <span v-if="copyErrorKey === item.key" class="small text-danger" role="status">{{ $t('Unable to copy number.') }}</span>
            <button type="button" class="notification-dismiss btn-close" :title="$t('Hide notification')" :aria-label="$t('Hide notification')" @click.stop="hideNotification(item)"></button>
          </div>
        </div>
        <button v-if="hasMore" type="button" class="btn btn-link btn-sm w-100 py-2" :disabled="fetching" @click="loadMore">{{ $t('Show more') }}</button>
      </template>
    </div>

    <TransitionGroup name="toast" tag="div" class="toast-stack" :style="{ top: toastTop }" aria-live="polite">
      <div v-for="toast in toasts" :key="toast.key" class="notification-toast shadow" :class="`toast-${toast.severity}`">
        <button type="button" class="toast-body" @click="openNotification(toast)">
          <strong :data-i18n-skip="toast.kind === 'note_reminder' ? '' : null">{{ toast.title }}</strong>
          <span :class="{'note-reminder-copy':toast.kind === 'note_reminder'}" :data-i18n-skip="toast.kind === 'note_reminder' ? '' : null">{{ toast.message }}</span>
        </button>
        <div class="toast-actions">
          <button v-if="toast.payload?.waybill" type="button" class="btn btn-link btn-sm p-0" @click.stop="copyWaybill(toast)">
            <i class="bi bi-copy me-1"></i>{{ $t(copiedWaybillKey === toast.key ? 'Copied' : 'Copy waybill number') }}
          </button>
          <a v-if="toast.payload?.document_url" :href="toast.payload.document_url" class="small" target="_blank" rel="noopener">{{ $t('Download document') }}</a>
          <span v-if="copyErrorKey === toast.key" class="small text-danger" role="status">{{ $t('Unable to copy number.') }}</span>
          <button type="button" class="btn-close btn-close-sm ms-auto" :title="$t('Hide notification')" :aria-label="$t('Hide notification')" @click="removeToast(toast.key)"></button>
        </div>
      </div>
    </TransitionGroup>
    </Teleport>
  </div>
</template>

<script>
import axios, { AUTH_SESSION_KEY } from '../axios'
import { playNotificationSound } from '../utils/notificationSound'
import { accessState } from '../access'

export default {
  name: 'NotificationCenter',
  data() {
    return {
      notificationFilter: 'all',
      items: [],
      loadedPages: 1,
      hasMore: false,
      fetching: false,
      unreadCount: 0,
      isOpen: false,
      isLoading: false,
      toasts: [],
      timer: null,
      realtimeConnected: false,
      notificationsDisposed: false,
      initialized: false,
      toastTop: '120px',
      navResizeObserver: null,
      soundScope: '',
      knownSoundKeys: new Set(),
      copiedWaybillKey: '',
      copyErrorKey: '',
      copyTimer: null,
    }
  },
  mounted() {
    window.addEventListener('realtime-refresh', this.handleRealtimeRefresh)
    window.addEventListener('realtime-status', this.handleRealtimeStatus)
    document.addEventListener('click', this.handleOutsideClick)
    window.addEventListener('warehouse-stock-changed', this.fetchNotifications)
    window.addEventListener('notifications-updated', this.fetchNotifications)
    document.addEventListener('visibilitychange', this.handleVisibilityChange)
    this.fetchNotifications()
    this.timer = window.setInterval(this.pollNotifications, 30000)
    this.updateToastTop()
    const nav = this.$refs.root?.closest('nav')
    if (nav && window.ResizeObserver) {
      this.navResizeObserver = new ResizeObserver(this.updateToastTop)
      this.navResizeObserver.observe(nav)
    }
    window.addEventListener('resize', this.updateToastTop)
  },
  beforeUnmount() {
    window.removeEventListener('realtime-refresh', this.handleRealtimeRefresh)
    window.removeEventListener('realtime-status', this.handleRealtimeStatus)
    this.notificationsDisposed = true
    document.removeEventListener('visibilitychange', this.handleVisibilityChange)
    this.stopPolling()
    document.removeEventListener('click', this.handleOutsideClick)
    window.removeEventListener('warehouse-stock-changed', this.fetchNotifications)
    window.removeEventListener('notifications-updated', this.fetchNotifications)
    window.clearTimeout(this.copyTimer)
    if (this.navResizeObserver) this.navResizeObserver.disconnect()
    window.removeEventListener('resize', this.updateToastTop)
  },
  methods: {
    handleRealtimeRefresh(event) { if (!event.detail?.topics || event.detail.topics.includes('notifications')) this.fetchNotifications() },
    handleRealtimeStatus(event) { this.realtimeConnected = Boolean(event.detail?.connected) },
    pollNotifications() { if (!this.realtimeConnected) return this.fetchNotifications() },
    stopPolling() {
      if (this.timer !== null) window.clearInterval(this.timer)
      this.timer = null
    },
    handleVisibilityChange() {
      if (!document.hidden && !this.notificationsDisposed) this.fetchNotifications()
    },
    async setFilter(filter) {
      if (this.fetching || this.notificationFilter === filter) return
      this.notificationFilter = filter
      this.loadedPages = 1
      this.isLoading = true
      try { await this.fetchNotifications() } finally { this.isLoading = false }
    },
    async copyWaybill(item) {
      const value = item.payload?.waybill;
      if (!value) return;
      let copied = false;
      try {
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(value);
          copied = true;
        }
      } catch { /* Fall back to selection copying. */ }
      if (!copied) {
        const input = document.createElement('textarea');
        input.value = value;
        input.setAttribute('readonly', '');
        input.style.cssText = 'position:fixed;left:-9999px;top:0';
        document.body.appendChild(input);
        try { input.select(); copied = document.execCommand('copy'); }
        catch { copied = false; }
        finally { input.remove(); }
      }
      this.copiedWaybillKey = copied ? item.key : '';
      this.copyErrorKey = copied ? '' : item.key;
      window.clearTimeout(this.copyTimer);
      this.copyTimer = window.setTimeout(() => { this.copiedWaybillKey = ''; this.copyErrorKey = ''; }, 2500);
    },
    async fetchNotifications() {
      if (this.notificationsDisposed || !localStorage.getItem(AUTH_SESSION_KEY) || this.fetching) return
      this.fetching = true
      const scope = `${accessState.user?.id}:${accessState.user?.company_id}`
      try {
        if (this.soundScope && scope !== this.soundScope) this.loadedPages = 1
        const { data } = await axios.get('/api/notifications/', {params:{limit:50,unread_only:this.notificationFilter === 'unread'}})
        const nextItems = [...(data.results || [])]
        let hasMore = data.has_more
        let offset = data.next_offset
        for (let page = 1; page < this.loadedPages && hasMore; page++) {
          if (this.notificationsDisposed) return
          const response = await axios.get('/api/notifications/', {params:{limit:50,offset,unread_only:this.notificationFilter === 'unread'}})
          nextItems.push(...response.data.results)
          hasMore = response.data.has_more
          offset = response.data.next_offset
        }
        if (this.notificationsDisposed || scope !== `${accessState.user?.id}:${accessState.user?.company_id}`) return
        this.hasMore = Boolean(hasMore)
        const keys = new Set(nextItems.map(item => item.key))
        this.toasts = this.toasts.filter(toast => !['note_reminder','order_deadline','order_assignment'].includes(toast.kind) || keys.has(toast.key))
        const freshSound = scope === this.soundScope
          ? (data.results || []).find(item => !item.is_read && !this.knownSoundKeys.has(item.key))
          : null
        if (scope === this.soundScope) this.knownSoundKeys.forEach(key => keys.add(key))
        this.soundScope = scope
        this.knownSoundKeys = new Set([...keys].slice(0, 1000))
        if (freshSound) playNotificationSound(`notification:${scope}:${freshSound.key}`)
        this.showNewToasts(data.results || [])
        this.items = nextItems
        this.unreadCount = data.unread_count || 0
        this.initialized = true
      } catch {
        // Notification polling must never interrupt normal application work.
      } finally {
        this.fetching = false
      }
    },
    async loadMore() {
      if (this.fetching) return
      this.loadedPages += 1
      await this.fetchNotifications()
    },
    showNewToasts(nextItems) {
      const seen = new Set(JSON.parse(sessionStorage.getItem('seen_notifications') || '[]'))
      const fresh = nextItems.filter(item => !item.is_read && !seen.has(item.key)).slice(0, 3)
      if (!fresh.length) return
      this.toasts.push(...fresh)
      fresh.forEach(item => {
        seen.add(item.key)
        window.setTimeout(() => this.removeToast(item.key), 8000)
      })
      sessionStorage.setItem('seen_notifications', JSON.stringify([...seen].slice(-100)))
    },
    togglePanel() {
      this.isOpen = !this.isOpen
      if (this.isOpen) this.fetchNotifications()
    },
    handleOutsideClick(event) {
      if (this.isOpen && this.$refs.root && !this.$refs.root.contains(event.target) && !this.$refs.panel?.contains(event.target)) this.isOpen = false
    },
    async markRead(item) {
      if (item.is_read) return
      item.is_read = true
      this.unreadCount = Math.max(0, this.unreadCount - 1)
      try {
        await axios.post('/api/notifications/read/', { kind: item.kind, source_id: item.source_id })
      } catch {
        await this.fetchNotifications()
      }
    },
    async markAllRead() {
      this.items.forEach(item => { item.is_read = true })
      this.unreadCount = 0
      try {
        await axios.post('/api/notifications/read-all/', {})
      } finally {
        await this.fetchNotifications()
      }
    },
    async hideNotification(item) {
      this.items = this.items.filter(current => current.key !== item.key)
      this.removeToast(item.key)
      if (!item.is_read) this.unreadCount = Math.max(0, this.unreadCount - 1)
      try {
        await axios.post('/api/notifications/hide/', { kind: item.kind, source_id: item.source_id })
      } catch {
        await this.fetchNotifications()
      }
    },
    async openNotification(item) {
      await this.markRead(item)
      this.removeToast(item.key)
      this.isOpen = false
      if (item.kind === 'note_reminder') {
        window.dispatchEvent(new CustomEvent('open-personal-note', {detail:item.payload}))
        return
      }
      if (item.kind === 'order_deadline' && item.action?.path === this.$route.path &&
          (item.action?.query?.planned_receipt_date || item.action?.query?.supplier_receipt_date)) {
        window.dispatchEvent(new CustomEvent('order-receipt-filter', {detail:item.action}))
      }
      if (item.action?.path === '/warehouse' && this.$route.path === '/warehouse') {
        window.dispatchEvent(new CustomEvent('open-stock-control'))
      } else {
        await this.$router.push(item.action || { path: '/warehouse', query: { stockControl: '1' } })
      }
    },
    removeToast(key) {
      this.toasts = this.toasts.filter(item => item.key !== key)
    },
    updateToastTop() {
      this.$nextTick(() => {
        const bottom = this.$refs.root?.closest('nav')?.getBoundingClientRect().bottom || 0
        this.toastTop = `${Math.max(12, Math.round(bottom) + 12)}px`
      })
    },
    formatDate(value) {
      if (!value) return ''
      return new Date(value).toLocaleString(undefined, { dateStyle: 'short', timeStyle: 'short' })
    },
  },
}
</script>

<style scoped>
.severity-info { color: var(--bs-primary); background: var(--bs-primary-bg-subtle); }
.toast-info { border-left: 3px solid var(--bs-primary); }
.notification-center { position: relative; }
.notification-button { align-items: center; background: transparent; border: 0; color: #444; display: flex; flex-direction: column; padding: .5rem .75rem; position: relative; }
.notification-button:hover { color: #0d6efd; }
.notification-badge { background: #dc3545; border: 2px solid #fff; border-radius: 999px; color: #fff; font-size: .65rem; font-weight: 700; line-height: 1; min-width: 20px; padding: 3px 5px; position: absolute; right: 5px; top: 2px; }
.notification-panel { background: #fff; border: 1px solid #dee2e6; border-radius: .75rem; max-height: min(70vh, 560px); overflow-y: auto; position: fixed; right: 1rem; width: min(420px, calc(100vw - 24px)); z-index: 1045; }
.notification-header { align-items: center; border-bottom: 1px solid #e9ecef; display: flex; justify-content: space-between; padding: .9rem 1rem; position: sticky; top: 0; background: #fff; z-index: 1; }
.notification-header span { display: flex; flex-direction: column; }
.notification-header small { color: #868e96; font-size: .7rem; font-weight: 400; margin-top: .1rem; }
.notification-item { background: #fff; border-bottom: 1px solid #f0f1f2; width: 100%; }
.notification-item:hover { background: #f8f9fa; }
.notification-item.unread { background: #f3f7ff; }
.notification-open { align-items: flex-start; background: transparent; border: 0; display: flex; gap: .75rem; min-width: 0; width: 100%; padding: .85rem 1rem .5rem; text-align: left; }
.notification-actions { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem .9rem; padding: 0 1rem .85rem 3.875rem; }
.notification-dismiss { margin: 0 0 0 auto; flex-shrink: 0; opacity: .45; }
.notification-dismiss:hover { opacity: .8; }
.notification-icon { align-items: center; border-radius: 50%; display: inline-flex; flex: 0 0 34px; height: 34px; justify-content: center; }
.severity-danger { background: #f8d7da; color: #842029; }
.severity-warning { background: #fff3cd; color: #664d03; }
.notification-copy { display: flex; flex: 1; flex-direction: column; min-width: 0; }
.notification-title { color: #212529; font-size: .9rem; font-weight: 700; }
.notification-message { color: #495057; font-size: .82rem; line-height: 1.35; margin-top: .15rem; overflow-wrap: anywhere; }
.note-reminder-copy { display:-webkit-box; -webkit-box-orient:vertical; -webkit-line-clamp:4; overflow:hidden; white-space:pre-wrap; }
.notification-time { color: #868e96; font-size: .72rem; margin-top: .35rem; }
.unread-dot { background: #0d6efd; border-radius: 50%; flex: 0 0 8px; height: 8px; margin-top: .4rem; }
.toast-stack { display: flex; flex-direction: column; gap: .65rem; position: fixed; right: 1.25rem; transition: top .2s ease; width: min(390px, calc(100vw - 2rem)); z-index: 1044; }
.notification-toast { animation: toast-in .25s ease-out; background: #fff; border-left: 4px solid #0d6efd; border-radius: .6rem; display: flex; flex-direction: column; overflow: hidden; }
.notification-toast.toast-danger { border-left-color: #dc3545; }
.notification-toast.toast-warning { border-left-color: #ffc107; }
.toast-body { background: transparent; border: 0; display: flex; flex-direction: column; width: 100%; padding: .85rem 1rem .5rem; text-align: left; }
.toast-body strong { font-size: .9rem; }
.toast-body span { color: #495057; font-size: .82rem; margin-top: .2rem; overflow-wrap: anywhere; }
.toast-actions { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem .9rem; width: 100%; padding: 0 1rem .75rem; }
@keyframes toast-in { from { opacity: 0; transform: translateX(24px); } to { opacity: 1; transform: translateX(0); } }
.toast-enter-active, .toast-leave-active { transition: opacity .3s ease, transform .3s ease; }
.toast-enter-from { opacity: 0; transform: translateX(24px); }
.toast-leave-to { opacity: 0; transform: translateY(-24px); }
@media (max-width: 991.98px) { .notification-panel { right: 12px; } .toast-stack { right: 1rem; } }
</style>
