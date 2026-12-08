// A gesture starts only at the top and never steals a horizontal or multi-touch gesture.
export function pullGesture({threshold=64}={}){
 let start=null,distance=0
 return {
  start(x,y,eligible){start=eligible?{x,y}:null;distance=0;return distance},
  move(x,y,eligible=true){if(!start)return 0;const dx=x-start.x,dy=y-start.y;if(!eligible||dy<0||Math.abs(dx)>Math.abs(dy)){start=null;return distance=0}return distance=Math.min(90,Math.max(0,dy/2))},
  end(){const ready=distance>=threshold;start=null;distance=0;return ready},
  cancel(){start=null;distance=0;return 0},
 }
}
