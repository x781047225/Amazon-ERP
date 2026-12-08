// Start each below-the-fold section once it approaches the visible scroll area.
// No data cache: permissions, scope changes and explicit refresh still use the API.
export function sectionObserver(activate, createObserver = callback =>
 typeof IntersectionObserver === 'undefined' ? null : new IntersectionObserver(callback, {rootMargin:'200px 0px'})) {
 const targets=new Map(),loaded=new Set()
 function reveal(element){
  const key=targets.get(element)
  if(key===undefined)return
  targets.delete(element);observer?.unobserve(element)
  if(!loaded.has(key)){loaded.add(key);activate(key)}
 }
 const observer=createObserver(entries=>entries.filter(e=>e.isIntersecting).forEach(e=>reveal(e.target)))
 return {
  observe(element,key){if(loaded.has(key))return;targets.set(element,key);if(observer)observer.observe(element);else reveal(element)},
  unobserve(element){targets.delete(element);observer?.unobserve(element)},
  disconnect(){targets.clear();observer?.disconnect()},
 }
}
