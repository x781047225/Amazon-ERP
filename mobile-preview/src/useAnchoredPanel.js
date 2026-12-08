import {ref,watch,nextTick,onBeforeUnmount} from 'vue'
export function useAnchoredPanel(opened,trigger,panel,width=()=>null){
 const position=ref({});let observer
 function place(){
  const a=trigger.value?.getBoundingClientRect(),p=panel.value;if(!a||!p)return
  const viewport=window.visualViewport,w=viewport?.width||innerWidth,h=viewport?.height||innerHeight,ox=viewport?.offsetLeft||0,oy=viewport?.offsetTop||0
  const requestedWidth=width(),pw=Math.min(requestedWidth??p.getBoundingClientRect().width,w-24),ph=Math.min(p.scrollHeight,h-24),below=oy+h-a.bottom-8,above=a.top-oy-8
  const top=below>=ph||below>=above?a.bottom+6:Math.max(oy+12,a.top-ph-6)
  position.value={position:'fixed',width:requestedWidth==null?'max-content':pw+'px',maxWidth:(w-24)+'px',left:Math.max(ox+12,Math.min(a.right-pw,ox+w-pw-12))+'px',top:Math.min(top,oy+h-48)+'px',maxHeight:Math.max(48,(below>=ph||below>=above?oy+h-top-12:ph))+'px'}
 }
 function scroll(e){if(panel.value?.contains(e.target))return;opened.value=false}
 function cleanup(){observer?.disconnect();window.removeEventListener('scroll',scroll,true);window.removeEventListener('resize',place);window.visualViewport?.removeEventListener('resize',place)}
 watch(opened,async v=>{cleanup();if(!v)return;await nextTick();place();observer=new ResizeObserver(place);if(panel.value)observer.observe(panel.value);window.addEventListener('scroll',scroll,true);window.addEventListener('resize',place);window.visualViewport?.addEventListener('resize',place)})
 onBeforeUnmount(cleanup)
 return position
}
