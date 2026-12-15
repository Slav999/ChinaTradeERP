import { watch } from 'vue'
import api, { AUTH_SESSION_KEY } from './axios'
import { accessState, setCurrentUser } from './access'
import { createRealtimeClient } from './utils/realtimeClient'

export function installRealtime() {
  const client=createRealtimeClient({
    authenticate: async()=>{
      if(!localStorage.getItem(AUTH_SESSION_KEY)) throw Error('No session')
      const {data}=await api.get('/api/auth/me/')
      setCurrentUser(data)
    },
    createSource:()=>new EventSource(new URL('/api/events/stream/', api.defaults.baseURL || window.location.origin).href,{withCredentials:true}),
    refresh:topics=>window.dispatchEvent(new CustomEvent('realtime-refresh',{detail:{topics}})),
    status:connected=>window.dispatchEvent(new CustomEvent('realtime-status',{detail:{connected}})),
  })
  const sync=()=>{
    if(accessState.user?.id && accessState.user?.company_id && localStorage.getItem(AUTH_SESSION_KEY) && window.EventSource) client.start()
    else client.stop()
  }
  const unwatch=watch([()=>accessState.user?.id,()=>accessState.user?.company_id],sync,{immediate:true})
  const storage=event=>{if(event.key===AUTH_SESSION_KEY) sync()}
  window.addEventListener('storage',storage)
  return ()=>{unwatch();window.removeEventListener('storage',storage);client.stop()}
}
