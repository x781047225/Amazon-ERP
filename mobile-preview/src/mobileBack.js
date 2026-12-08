// One dispatch point for every full-page drill-down. Buttons and edge swipes share it.
export function resolveBackAction({tab,views={},origin,returnToOrigin,home}) {
 const view=views[tab]
 const cameFromAnotherPage=origin?.to===tab
 if(cameFromAnotherPage && (tab==='products'||(tab==='user'&&view?.isNotificationRoot)))return returnToOrigin
 if(view?.canGoBack)return view.back
 if(cameFromAnotherPage)return returnToOrigin
 if(tab==='ranking'||tab==='countrySales')return home
 return null
}
export function canStartBackGesture({canBack,single,overlay,blocked}) {
 return canBack&&single&&!overlay&&!blocked
}
