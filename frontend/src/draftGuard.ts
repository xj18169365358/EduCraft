import { onMounted, onUnmounted } from 'vue'

const LEAVE = 'educraft:leave-draft'

export function attachDraftGuard(hasChanges: () => boolean) {
  function protect(event: Event) {
    if (hasChanges()) event.preventDefault()
  }
  onMounted(() => {
    window.addEventListener('beforeunload', protect)
    window.addEventListener(LEAVE, protect)
  })
  onUnmounted(() => {
    window.removeEventListener('beforeunload', protect)
    window.removeEventListener(LEAVE, protect)
  })
}

export function allowLeavingDraft() {
  return window.dispatchEvent(new Event(LEAVE, { cancelable: true })) ||
    window.confirm('当前有未保存的修改。确定离开此页吗？')
}
