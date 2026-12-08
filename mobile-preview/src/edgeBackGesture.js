// Lock the initial direction, then tolerate the natural arc of a thumb swipe.
export function edgeBackGesture({edge=56,threshold=48,now=()=>performance.now()}={}){
 let start=null,distance=0,locked=false
 function reset(){start=null;distance=0;locked=false}
 function move(x,y,single=true){
  if(!start)return 0
  if(!single||!Number.isFinite(x)||!Number.isFinite(y)){reset();return 0}
  const dx=x-start.x,dy=Math.abs(y-start.y)
  if(!locked){
   // Ignore initial finger jitter; once vertical scrolling wins, never steal it.
   if(Math.max(Math.abs(dx),dy)<8)return 0
   if(dx<0||dy>Math.max(10,dx*.85)){reset();return 0}
   if(dx<8)return 0
   locked=true
  }
  if(dx<0||dy>Math.max(64,dx*1.5)){reset();return 0}
  distance=Math.max(0,dx)
  return Math.min(distance,120)
 }
 return {
  start(x,y,left,eligible){reset();if(eligible&&x>=left&&x-left<=edge)start={x,y,time:now()}},
  move,
  end(x,y){
   // Safari may deliver the final position only in changedTouches on touchend.
   if(Number.isFinite(x)&&Number.isFinite(y))move(x,y)
   const elapsed=start?Math.max(1,now()-start.time):Infinity
   const ready=locked&&(distance>=threshold||(distance>=28&&distance/elapsed>=.35&&elapsed<=250))
   reset();return ready
  },
  cancel(){reset();return 0},
 }
}
