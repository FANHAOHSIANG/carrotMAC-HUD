"use strict";
const el=id=>document.getElementById(id);
const text=(id,v)=>{el(id).textContent=v};
function node(tag,value,cls) {
  const n=document.createElement(tag);
  if (value!=null) n.textContent=value;
  if (cls) n.className=cls;
  return n;
}
const types=["前方","SCC","角 235","角 180","角 430"];
function plot(points){
  const chart=el("chart");
  chart.replaceChildren();
  const svg=(name,attrs,label)=>{
    const n=document.createElementNS("http://www.w3.org/2000/svg",name);
    for(const [k,v] of Object.entries(attrs)) n.setAttribute(k,v);
    if(label) n.textContent=label;
    chart.append(n);
  };
  for(let i=-2;i<=2;i++) svg("line",{x1:180+i*54,x2:180+i*54,y1:6,y2:270,stroke:"#33465b","stroke-dasharray":"5 6"});
  for(let i=-10;i<=30;i+=10){
    const y=200-i*6;
    svg("line",{x1:42,x2:336,y1:y,y2:y,stroke:"#324155"});
    svg("text",{x:5,y:y+4,fill:"#9badc8","font-size":11},i+" m");
  }
  svg("rect",{x:165,y:200,width:30,height:30,rx:7,fill:"#e7f0fa"});
  svg("path",{d:"M172 216 L180 207 L188 216",fill:"none",stroke:"#102238","stroke-width":3});
  for(const [s,id,d,y] of points) {
    if(Math.abs(y)>9||d>32||d< -11) continue;
    const x=180-y*15,cy=200-d*6;
    svg("circle",{cx:x,cy,r:5,fill:s===0?"#61e4ce":s===1?"#ffcf86":types[s]?"#ca98ff":"#acb4c1"});
    svg("text",{x:x+6,y:cy-3,fill:"#d8def0","font-size":10},id);
  }
}
function draw(d){
  const car=d.carState,blind=d["1BA"]?.blind || car?.blind;
  const level=v=>v==null?"—":v===0?"0":String(v);
  const metrics=el("metrics");
  metrics.replaceChildren();
  for(const [title,value] of [["檔位",car?.gear],["車速 km/h",car?.kph?.toFixed(1)],["方向盤 °",car?.steer?.toFixed(1)],
       ["左盲點",level(blind?.[0])],["右盲點",level(blind?.[1])]]) {
    const box=node("div");box.append(node("label",title),node("b",value??"—"));metrics.append(box);
  }
  text("origin","盲點訊號　"+(d["1BA"]?"0x1BA":car?(car.oem?"車況 OEM":"車況綜合"):"未收到"));
  text("rear",car?.rearRaw?"車況後角欄位原值（左縱、右縱、左橫、右橫） "+car.rearRaw.join(" / ")+"，有效性待確認。":"車況後角欄位尚無非零資料。");
  const fields=d["165"]?.groups;
  el("groups").replaceChildren(...["F1","F2","R1","R2","R3"].map((label,i)=>{
    const v=fields?.[i],n=node("div",label,"chip"+(v?" hot":""));n.append(node("b",level(v)));return n;
  }));
  text("park",!d["165"]?"未收到原始停車訊號。":!fields?"未知格式，暫不解讀。":d["165"].pulse?"偵測到倒檔短訊號。":"已收到停車訊號。");
  el("raw").replaceChildren(...["165","16A","1BA","1E5"].map(key=>{
    const box=node("div",null,"raw");
    box.append(node("span","0x"+key),node("code",d[key]?.hex?.match(/../g)?.join(" ")||"未提供"));
    return box;
  }));
  const tr=d.liveTracks,points=tr&&!tr.fault?tr.points:[];
  text("count",tr?.fault?"來源異常":!tr?"未收到":points.length+" 筆");
  plot(points);
  el("points").replaceChildren(...points.map(([s,id,x,y,v,g])=>{
    const row=node("tr");
    row.append(...[(types[s]||"未知")+(g==="display"?" · 顯示":""),id,x.toFixed(2),y.toFixed(2),v.toFixed(2)].map(v=>node("td",v)));
    return row;
  }));
}
let rows=[],play=false,mode=0,epoch=0,start=0,origin=0,busy=false;
function replay(){
  const sec=Number(el("seek").value),ns=start+sec*1e9;
  let lo=0,hi=rows.length;
  while(lo<hi){const m=(lo+hi)>>1;if(rows[m][0]<=ns)lo=m+1;else hi=m;}
  const d={};
  for(let i=lo-1;i>=0&&ns-rows[i][0]<5e8;i--){
    const [,key,value]=rows[i];if(!(key in d))d[key]=value;
  }
  text("at",sec.toFixed(2)+" / "+Number(el("seek").max).toFixed(2)+" s");
  draw(d);
}
// Local replay bookmarks only. Never extrapolate a position or assign a blind spot to an ID.
function compareSides(){
  const panel=el("compare"), history=new Map(),ended=new Set();
  panel.replaceChildren();
  let car,previous,trackTime;
  for(const [ns,key,value] of rows){
    const t=(ns-start)/1e9;
    if(key==="carState") car={t,speed:value.kph/3.6};
    if(key==="liveTracks"){
      if(value.fault || t-trackTime>.15){history.clear();ended.clear();}
      trackTime=t;
      if(value.fault)continue;
      for(const [src,id,x,y,v,group] of value.points){
        if(src!==0||group!=="track")continue;
        const old=history.get(id),dt=t-old?.t;
        const cont=old && dt>0 && dt<.14 && Math.abs(x-old.x-old.v*dt)<1.5 &&
          Math.abs(y-old.y)<1.4 && Math.abs(v-old.v)<3;
        if(old && !cont)ended.add(old);
        const seq=cont?old.seq:[];
        seq.push({t,x});
        while(t-seq[0].t>2.5)seq.shift();
        history.set(id,{id,t,x,y,v,seq,moving:car && t-car.t<.3 && car.speed>7});
      }
    }
    if(key!=="1BA")continue;
    for(const p of ended)if(t-p.t>3)ended.delete(p);
    if(!previous || t-previous.t>.15){history.clear();ended.clear();}
    else for(const side of [0,1]){
      if(previous.val[side]!==0 || !(value.blind[side]>0) || !(t-trackTime<.15))continue;
      for(const p of [...ended,...history.values()]){
        const id=p.id;
        const gap=t-p.t;
        if(!p.moving || gap<.15 || gap>3 || (p.y<0)!==Boolean(side) ||
           p.x<=0 || p.x>3.5 || Math.abs(p.y)<2 || Math.abs(p.y)>4.8 || p.v>-.8 || p.v< -6 ||
           p.t-p.seq[0].t<1 || p.seq[0].x-p.x<1.5)continue;
        const item=node("div",null,"bar");
        const jump=(label,sec)=>{
          const button=node("button",label+" "+sec.toFixed(2)+" s");
          button.onclick=()=>{pause();el("seek").value=sec+1e-6;replay()};
          return button;
        };
        item.append(jump((side?"右":"左")+"前末點 #"+id,p.t),
          node("span",p.x.toFixed(2)+" m　"+p.v.toFixed(2)+" m/s　→　"+gap.toFixed(2)+" 秒後"),
          jump("同側盲點",t));
        panel.append(item);
        ended.delete(p);
        if(history.get(id)===p)history.delete(id);
      }
    }
    previous={t,val:value.blind};
    if(panel.childElementCount>=25)break;
  }
  if(panel.childElementCount)panel.prepend(node("p","同側事件比對 · 僅依時間配對，無法確認為同一輛車。選取任一時間跳至該筆。"));
}
function markers(){
  const menu=el("markers"), prior={};
  menu.replaceChildren(new Option("跳至事件",""));
  for(const [ns,k,v] of rows){
    let val;
    if(k==="carState")val=v.gear;
    if(k==="165"&&v.groups)val=v.groups.map((n,i)=>n?["F1","F2","R1","R2","R3"][i]+"="+n:"").filter(Boolean).join(" ");
    if(k==="1BA"&&v.blind)val=v.blind.map((n,i)=>n?(i?"右":"左")+"盲點 "+n:"").filter(Boolean).join(" ");
    if(val===undefined||prior[k]===val)continue;
    prior[k]=val;
    const t=(ns-start)/1e9;
    if(val&&menu.length<500)menu.add(new Option(t.toFixed(2)+" s　"+val,String(t)));
  }
}
el("markers").onchange=()=>{
  if(el("markers").value==="")return;
  pause();el("seek").value=Number(el("markers").value)+1e-6;replay();
  el("markers").selectedIndex=0;
};
let animation;
function pause(){cancelAnimationFrame(animation);play=false;text("play","播放")}
function animate(now){
  if(!play)return;
  const slider=el("seek");
  slider.value=(now-origin)/1000;
  replay();
  if(Number(slider.value)>=Number(slider.max))pause();
  else animation=requestAnimationFrame(animate);
}
el("play").onclick=()=>{
  if(play){pause();return;}
  if(Number(el("seek").value)>=Number(el("seek").max))el("seek").value=0;
  play=true;origin=performance.now()-Number(el("seek").value)*1000;text("play","暫停");animation=requestAnimationFrame(animate);
};
el("seek").oninput=()=>{pause();replay()};
async function read(url){
  const r=await fetch(url,{signal:AbortSignal.timeout(5000)});
  if(!r.ok)throw Error();return r;
}
async function select(){
  const name=el("files").value,id=++epoch;
  el("compare").replaceChildren();mode=name?1:0;pause();rows=[];draw({});
  el("playbar").hidden=el("save").hidden=true;
  text("err","");text("clock","");text("status","");el("mode").className="";
  if(!name){text("mode","等候 JetLink");return;}
  text("mode","載入回放");
  try{
    const data=await (await read("/log/"+name)).text();
    if(id!==epoch)return;
    if(!data.trim())throw Error();
    rows=data.trim().split("\n").map(v=>JSON.parse(v)).sort((a,b)=>a[0]-b[0]);
    const tail=rows.find(r=>r[1]==="incomplete");
    if(tail)text("err","尾端資料不完整，已略過最後 "+tail[2].discardedBytes+" bytes，僅回放完整訊息。");
    start=rows[0][0];
    el("seek").max=(rows[rows.length-1][0]-start)/1e9;
    markers();compareSides();el("seek").value=0;el("playbar").hidden=el("save").hidden=false;
    el("save").href="/log/"+name;
    text("mode",name.startsWith("rlog-")?"回放 · 行車紀錄":"回放 · Mac 紀錄");
    text("status",rows.length+" 筆　回放不影響背景記錄");replay();
  }catch{if(id===epoch)text("mode","無法讀取，請更新清單")}
}
async function refresh(){
  try{
    const names=await (await read("/files")).json(),s=el("files"),selected=s.value;
    s.replaceChildren(new Option("選取本機紀錄回放",""),...names.map(v=>new Option(v,v)));
    s.value=names.includes(selected)?selected:"";
    if(selected&&!s.value)select();
  }catch{text("err","讀取清單失敗")}
}
async function poll(){
  if(mode||busy)return;
  busy=true;
  const id=epoch;
  try{
    const s=await (await read("/state")).json();
    if(id!==epoch)return;
    const live=Object.keys(s.values).length>0;
    text("mode",s.error?"記錄異常":live?"即時 · 記錄中":"等候 JetLink");
    el("mode").className=live&&!s.error?"on":"";
    text("clock",new Date().toLocaleTimeString());
    text("status",(s.active?s.count+" 筆　":"")+s.importing);
    text("err",s.error);draw(s.values);
  }catch{
    if(id===epoch){text("mode","診斷服務離線");el("mode").className="";draw({});}
  }finally{busy=false}
}
el("files").onchange=select;
el("go").onclick=()=>{el("files").value="";select();poll()};
el("refresh").onclick=refresh;
draw({});refresh();poll();setInterval(poll,200);
