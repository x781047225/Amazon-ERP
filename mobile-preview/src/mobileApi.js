// Same-origin, HttpOnly cookie sessions. No credentials are persisted in browser storage.
export class ApiError extends Error {
  constructor(message, status = 0) { super(message); this.status = status }
}
export async function mobileApi(path, body, {signal} = {}) {
  const timeout = new AbortController()
  const timer = setTimeout(() => timeout.abort(), path.startsWith('/mobile/financials') ? 120000 : path.startsWith('/mobile/') ? 60000 : 20000)
  const abort = () => timeout.abort()
  signal?.addEventListener('abort', abort, {once: true})
  if (signal?.aborted) timeout.abort()
  try {
    const response = await fetch('/api' + path, {
      method: body === undefined ? 'GET' : 'POST', credentials: 'same-origin',
      cache: 'no-store', signal: timeout.signal,
      headers: {'X-ERP-Client': 'mobile', ...(body === undefined ? {} : {'Content-Type': 'application/json'})},
      ...(body === undefined ? {} : {body: JSON.stringify(body)}),
    })
    let data
    try { data = await response.json() } catch { throw new ApiError('服务暂时不可用，请稍后重试。', response.status) }
    if (!response.ok) {
      if (response.status === 401 && !['/auth/login','/auth/me'].includes(path)) window.dispatchEvent(new Event('mobile:unauthorized'))
      const message = response.status >= 500 ? '服务暂时不可用，请稍后重试。' :
        response.status === 429 ? '尝试次数过多，请五分钟后重试。' :
        typeof data.detail === 'string' ? data.detail : '输入内容不正确，请检查后重试。'
      throw new ApiError(message, response.status)
    }
    return normalizeImages(data)
  } catch (error) {
    if (error instanceof ApiError) throw error
    throw new ApiError(error.name === 'AbortError' ? '请求超时，请检查网络后重试。' : '无法连接服务，请检查网络后重试。')
  } finally {
    clearTimeout(timer)
    signal?.removeEventListener('abort', abort)
  }
}

// Phone traffic stays on the authenticated LAN origin; public image hosts are allowlisted server-side.
export function normalizeImages(value){
 if(Array.isArray(value))return value.map(normalizeImages)
 if(value&&typeof value==='object'){for(const [key,v] of Object.entries(value)){
  if((key==='image_url'||key==='image')&&typeof v==='string'){try{const url=new URL(v);if(['http:','https:'].includes(url.protocol)&&!url.username&&!url.password&&!url.port&&url.pathname.startsWith('/images/')&&['m.media-amazon.com','images-na.ssl-images-amazon.com'].includes(url.hostname)){url.protocol='https:';value[key]='/api/mobile/image?url='+encodeURIComponent(url.href)}}catch{}}
  else if(v&&typeof v==='object')normalizeImages(v)
 }}return value
}

export function listThumbnail(url){
 return url?.startsWith('/api/mobile/image?')?url+'&thumbnail=true':url
}
