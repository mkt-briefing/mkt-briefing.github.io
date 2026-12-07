/* 오늘의 브리핑 — 글자 크기 3단계(보통/크게/아주 크게) 조절 */
(function(){
  var KEY="sk_fs_level", LV=["n","l","x"], root=document.documentElement;
  function paint(v){
    root.setAttribute("data-fs", v);
    var bs=document.querySelectorAll(".fs-ctrl button");
    for(var i=0;i<bs.length;i++){
      var on=bs[i].getAttribute("data-fs")===v;
      bs[i].className = on ? "on" : "";
      bs[i].setAttribute("aria-pressed", on ? "true" : "false");
    }
  }
  function saved(){ try{ var v=localStorage.getItem(KEY); return LV.indexOf(v)>=0 ? v : "n"; }catch(e){ return "n"; } }
  function start(){
    paint(root.getAttribute("data-fs") || saved());
    var bs=document.querySelectorAll(".fs-ctrl button");
    for(var i=0;i<bs.length;i++){
      bs[i].addEventListener("click", function(){
        var v=this.getAttribute("data-fs");
        paint(v);
        try{ localStorage.setItem(KEY, v); }catch(e){}
      });
    }
  }
  if(document.readyState==="loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
