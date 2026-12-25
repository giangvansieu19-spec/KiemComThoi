// Shared by the editor and the browser picker. These are hints, not proof of a change.
const locatorRisk=(()=>{
 const generated=/(?:^|[^\w-])(?:(?:mat-|cdk-|ng-|p[r]?_?id|mui-|radix-|ember|react-select-|headlessui-|rc_select_|el-id-|chakra-|downshift-|mantine-)[\w:-]*\d|:r[\w-]+:|(?:css|jss|sc)-(?=[a-z\d]*\d)[a-z\d]{5,})/i
 const opaque=/[a-f\d]{8}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{12}|(?:^|[^a-z\d])[a-f\d]{12,}(?![a-z\d])/i
 const code=/\d{6,}|(?:^|[^a-zA-Z\d])[a-zA-Z]{2,}[-_]\d{3,}(?!\d)|\b[A-Z]{2,}\d{3,}\b/
 const dateTime=/(?:^|\D)(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4}|\d{1,2}:\d{2}(?::\d{2})?)(?!\d)/
 const counter=/\(\s*\d+\+?\s*\)|\d+(?:[.,]\d+)?\s*(?:%|₫|VND\b)|(?:^|\s)\d+\s*\/\s*\d+(?:\s|$)/i
 const route=/\/\d+(?=\/|[?#'"\]]|$)|[?&](?:[\w-]*id|key|token|session|ts|timestamp)=[^&\s'"\]]+/i
 const positional=/:nth-(?:last-)?(?:of-type|child)\s*\(|^css=html\s*>|^css=.*\s>\s|^(?:xpath=)?\/html(?:\/|\[)|^(?:xpath=|\/\/).*\[\s*\d+\s*\]/i
 const technical=s=>generated.test(s)||opaque.test(s)||code.test(s)||/(?:^|[-_:])\d+(?:$|[-_:])/.test(s)
 function content(s){
  if(dateTime.test(s)||counter.test(s)||/(?:[$€£¥₫]\s*\d|\d[\d., ]*\s*(?:USD|EUR|VNĐ|GBP|JPY|đ)($|\s))/i.test(s))return 'value'
  if(code.test(s)||opaque.test(s))return 'code'
  return ''
 }
 function classify(query){
  const s=query.replace(/\{\{[a-z_][\p{L}\p{N}_]*\}\}/giu,'_')
  if(positional.test(s))return 'position'
  if(/^(?:css=|xpath=|\/\/|\(\/\/|\/html\/)/i.test(s)){
   if(route.test(s))return 'route'
   if(generated.test(s)||/(?:#|@?id\s*=\s*["']?)(?:\d+|[\w:-]*[-_:]\d+)(?![\w-])/i.test(s))return 'id'
   if(opaque.test(s))return 'id'
   if(/(?:\.|@?class\s*=\s*["'])(?:active|selected|disabled|is-active|is-selected|ng-star-inserted|mat-focused)(?=$|[ '":.#\]])/.test(s))return 'state'
  }
  return content(s)
 }
 // Return categories only. Never transfer input values or link parameters.
 function inspect(node){
  const get=key=>node.getAttribute?.(key)||''
  const flags=[]
  if(technical(get('id')))flags.push('id')
  if(['name','data-testid','data-test','data-cy','formcontrolname'].some(k=>technical(get(k))))flags.push('attribute')
  if(generated.test(get('class'))||opaque.test(get('class')))flags.push('class')
  const link=get('href')||get('routerlink')
  if(link&&(route.test(link)||content(link)))flags.push('route')
  if(!node.isContentEditable&&!['input','select','textarea'].includes(node.localName)){
   const text=content(get('aria-label'))||content((node.innerText||'').slice(0,180))
   if(text)flags.push(text)
  }
  return flags
 }
 return {classify,inspect,technical}
})()
