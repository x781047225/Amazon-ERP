export function operationSource(source?:string){return ({mobile:'移动端',web:'网页端',token:'MCP / API',system:'系统',history:'未标记来源'} as Record<string,string>)[source||'history']||source}
