// One shared SSE connection for chat and notifications in this browser tab.
// Events contain no records; consumers reload through the existing authorised APIs.
export function createRealtimeClient({createSource, authenticate, refresh, status, setTimer=setTimeout,
  clearTimer=clearTimeout, setRepeating=setInterval, clearRepeating=clearInterval, random=Math.random}) {
  let source=null, reconnect=null, watchdog=null, debounce=null, reconcile=null
  let generation=0, failures=0, enabled=false, connected=false
  function setStatus(value) { connected=value; status(value) }
  function closeSource() {
    clearTimer(watchdog); watchdog=null
    if(source) { source.close(); source=null }
    setStatus(false)
  }
  function stop() {
    enabled=false; generation++
    clearTimer(reconnect); clearTimer(debounce); clearRepeating(reconcile)
    pendingTopics.clear()
    reconnect=null; debounce=null; reconcile=null
    closeSource()
  }
  let pendingTopics=new Set()
  function changed(topics=['chat','notifications']) {
    for(const topic of topics) pendingTopics.add(topic)
    if(debounce!==null) return
    debounce=setTimer(()=>{debounce=null;const topics=[...pendingTopics];pendingTopics.clear();if(enabled) refresh(topics)},300)
  }
  function failed(token) {
    if(!enabled || token!==generation) return
    closeSource(); generation++
    const retry= generation
    clearTimer(reconnect)
    const delay=Math.min(120000,3000 * 2 ** Math.min(failures++,6) * (1 + random() * 0.2))
    reconnect=setTimer(()=>{reconnect=null;if(enabled && retry===generation) connect()},delay)
  }
  async function connect() {
    if(!enabled) return
    const token=++generation
    try {
      // Uses the standard interceptor to refresh an expired HttpOnly JWT cookie.
      await authenticate()
      if(!enabled || token!==generation) return
      source=createSource()
      source.addEventListener('ready',()=>{
        if(token!==generation || !enabled) return
        clearTimer(watchdog);watchdog=null;failures=0
        setStatus(true);refresh() // Reconcile missed events after every reconnect.
      })
      source.addEventListener('refresh',event=>{
        if(token!==generation || !enabled) return
        try { changed(JSON.parse(event?.data || '{}').topics) } catch { changed() }
      })
      source.onerror=()=>failed(token)
      watchdog=setTimer(()=>failed(token),10000)
    } catch { failed(token) }
  }
  function start() {
    stop();enabled=true;failures=0
    // Deadlines, due notes and stock summaries may become due without any write.
    reconcile=setRepeating(()=>{if(enabled && connected) refresh()},60000)
    connect()
  }
  return {start,stop,isConnected:()=>connected}
}
