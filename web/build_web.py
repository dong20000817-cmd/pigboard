#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把原型（design-only）改造成接真实数据的页面：
  prototype/app_template.html  --(本脚本)-->  v2/web/app_template.html
  v2/web/app_template.html + web/data/latest.json  -->  v2/web/index.html

改造成 5 处：数据适配层、实时轮询、健康度面板、缺历史时的空态、启动流程。
"""

import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "..", "prototype", "app_template.html")
TPL = os.path.join(ROOT, "web", "app_template.html")
DATA = os.path.join(ROOT, "web", "data", "latest.json")
OUT = os.path.join(ROOT, "web", "index.html")

ADAPTER = r"""const $RAW = __DATA__;
let DATA = adapt($RAW);

/* ========== 数据适配：latest.json → 视图结构 ========== */
function adapt(j){
  const M=(j&&j.modules)||{}, H=(j&&j.health)||{};
  const sp=M.hog_spot||{}, fu=M.dce_futures||{}, cu=M.cull_sow_ratio||{},
        fr=M.frozen_inventory||{}, so=M.sow_inventory||{};
  const win={};
  Object.keys(sp.windows||{}).forEach(k=>{const w=sp.windows[k];
    win[k]={change_pct:w.change_pct||0,change_abs:w.change_abs||0,high:w.high||0,low:w.low||0};});
  const spot={
    value:sp.value||0,prev:sp.prev||0,chg:sp.chg||0,pct:sp.pct||0,yoy:sp.yoy||0,mom:sp.mom||0,
    stat_date:sp.stat_date||'',unit:sp.unit||'元/公斤',
    series:(sp.series||[]).slice(-120),windows:win,
    pig_feed_ratio:+(sp.pig_feed_ratio||0),extras:sp.extras||{}
  };
  const contracts=(fu.contracts||[]).map(c=>({code:c.code,close:c.close,change_abs:c.change_abs,
    change_pct:c.change_pct,volume:c.volume,open_interest:c.open_interest}));
  const futures={
    price:fu.price||0,prev:fu.prev||0,chg:fu.chg||0,pct:fu.pct||0,
    open:fu.open||0,high:fu.high||0,low:fu.low||0,main:fu.main||'',
    trade_date:fu.trade_date||'',contracts:contracts,
    total_oi:fu.total_oi||0,total_vol:fu.total_vol||0,
    daily:fu.daily||[],intraday:loadIntra(fu.trade_date)
  };
  const fres=(fr.sources||[]).filter(s=>s.id!=='unknown').map(s=>({
    id:s.id,name:s.label||s.id,date:s.date,value:s.value,
    sample:/涌益/.test(s.label||'')?'样本屠宰企业':'重点屠宰企业',
    prev:(s.series&&s.series.length>1)?s.series[s.series.length-2][1]:s.value
  }));
  const frozen={sources:fres,series:fr.series||[],date:fr.date||''};
  const cull={value:cu.value||0,prev:cu.prev||0,date:cu.date||'',
    series:cu.series||[],median:cu.median_price,ref:cu.discount_ref,
    regions:(cu.regions||[]).map(r=>({name:r.name,price:r.price,
      disc:r.discount?r.discount+'折':'—',
      chg:/上调/.test(r.title||'')?'上调':(/下调/.test(r.title||'')?'下调':'持平')}))};
  const sow={value:so.value||0,benchmark:so.benchmark||3750,qoq:so.pct||0,yoy:so.yoy||0,
    date:so.stat_date||'',publish:so.publish_date||'',
    points:(so.points||[]).map(p=>({d:(p.label||p.date||'').replace('年','/').replace('季度末',''),
                                   v:p.value}))};
  const news=((j.news&&j.news.items)||[]).map(n=>{
    const tag=n.tag||'行业';
    return {company:tag.split('·')[0]||'行业',kind:/公告/.test(tag)?'公告':'资讯',
            title:n.title,url:n.url||'',time:String(n.date||'').slice(5,16)};
  });
  return {meta:{generated_at:(j&&j.generated_at)||'',version:(j&&j.version)||''},
          health:H,spot:spot,futures:futures,frozen:frozen,cull:cull,sow:sow,news:news};
}

const HEALTH_NAME={hog_spot:'生猪均价',dce_futures:'生猪期货',frozen_inventory:'冻品库容',
  cull_sow_ratio:'淘汰母猪',sow_inventory:'能繁母猪',news:'行业资讯'};
function healthRows(){
  return Object.keys(HEALTH_NAME).map(k=>{
    const h=DATA.health[k]||{}, st=h.status||'ok';
    const dot=st==='ok'?'ok':(st==='stale'?'warn':'bad');
    const at=(h.checked_at||'').slice(11,16);
    return {key:k,name:HEALTH_NAME[k],status:st,dot:dot,
            time:k==='dce_futures'?'实时':(at||'—')};
  });
}
function healthSummary(){
  const rows=healthRows(), bad=rows.filter(r=>r.status!=='ok').length;
  return bad?`${bad} 项滞后`:'全部正常';
}
"""

LIVE = r"""/* ========== 盘中实时：手机直连东方财富（5 秒） ========== */
const live={on:true,timer:null,fails:0};
function todayStr(){const d=new Date();
  return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;}
function intraKey(){return 'pb_intra_'+(DATA.futures.trade_date||todayStr());}
function loadIntra(){try{const raw=localStorage.getItem(intraKey());const a=raw?JSON.parse(raw):[];
  return Array.isArray(a)&&a.length?a:[];}catch(e){return[];}}
function saveIntra(a){try{localStorage.setItem(intraKey(),JSON.stringify(a.slice(-260)));}catch(e){}}
function tradingNow(){const d=new Date(),day=d.getDay();
  if(day===0||day===6)return false;
  const m=d.getHours()*60+d.getMinutes();
  return (m>=540&&m<690)||(m>=810&&m<900);}

async function pollFutures(){
  const f=DATA.futures;
  try{
    const r=await fetch('https://futsseapi.eastmoney.com/list/114?order=asc&sort=dm&sorttype=1&pageSize=60&pageIndex=0&_='+Date.now(),{cache:'no-store'});
    if(!r.ok) throw new Error('HTTP '+r.status);
    const j=await r.json();
    const list=(j.data&&j.data.list)||j.list||[];
    const rows=list.map(x=>{
      const code=String(x.dm||'').replace(/^nf/,'');
      return {code:code,close:+x.p,prev:+x.zjsj,open:+x.o,high:+x.h,low:+x.l,
              volume:+(x.vol||0),open_interest:+(x.ccl||0)};
    }).filter(x=>x.code.indexOf('LH')===0&&x.close>0&&x.prev>0);
    if(!rows.length) throw new Error('无合约数据');
    rows.forEach(x=>{x.change_abs=Math.round(x.close-x.prev);
      x.change_pct=+(x.change_abs/x.prev*100).toFixed(2);});
    const main=(rows.filter(x=>x.code===f.main)[0])||
               rows.slice().sort((a,b)=>b.open_interest-a.open_interest)[0];
    f.contracts=rows; f.main=main.code;
    f.price=main.close;f.prev=main.prev;f.chg=main.change_abs;f.pct=main.change_pct;
    f.open=main.open||f.open;f.high=main.high||f.high;f.low=main.low||f.low;
    f.total_oi=rows.reduce((s,x)=>s+x.open_interest,0);
    f.total_vol=rows.reduce((s,x)=>s+x.volume,0);
    if(tradingNow()){
      const t=new Date(),hh=String(t.getHours()).padStart(2,'0')+':'+String(t.getMinutes()).padStart(2,'0');
      const a=loadIntra();
      if(!a.length) a.push(['09:00',f.open||f.price]);
      if(a[a.length-1][0]===hh) a[a.length-1][1]=main.close; else a.push([hh,main.close]);
      saveIntra(a); f.intraday=a;
    }
    live.fails=0;
    paintLive();
  }catch(err){
    live.fails++;
    const n=$('#liveTag'); if(n&&live.fails>2) n.hidden=true;
  }
}
function paintLive(){
  const f=DATA.futures,c=cls(f.chg);
  const p=$('#futPrice'); if(p)p.textContent=fmt(f.price);
  const sp=$('#futDelta'); if(sp){sp.className='sub';sp.innerHTML=`<span class="${c}">${arrow(f.chg)} ${Math.abs(f.chg)}（${sgn(f.pct)}${f.pct.toFixed(2)}%）</span> · ${f.main}`;}
  const dp=$('#dFutPrice'); if(dp)dp.innerHTML=`${fmt(f.price)}<span class="u">元/吨</span>`;
  const dd=$('#dFutDelta'); if(dd){dd.className='delta '+c;
    dd.innerHTML=`${arrow(f.chg)} ${Math.abs(f.chg)} <small>${sgn(f.pct)}${f.pct.toFixed(2)}%</small>`;}
  const lt=$('#liveTag'); if(lt)lt.hidden=!tradingNow();
  if(current==='futures'&&futMode==='intraday') paintFut();
  if(current==='futures'){const kv=$('#futKV'); if(kv)kv.innerHTML=futKV();}
}
function schedulePoll(){
  clearTimeout(live.timer);
  const wait=tradingNow()?(live.fails?(live.fails>2?60000:15000):5000):30000;
  live.timer=setTimeout(async()=>{await pollFutures();schedulePoll();},wait);
}
$('#btnLive').onclick=async()=>{
  toast(tradingNow()?'刷新中…':'非交易时段，取最近收盘价');
  await pollFutures();
  toast('已更新 · '+new Date().toTimeString().slice(0,5));
};
$('#btnRefresh').onclick=async()=>{
  toast('正在刷新…');
  await Promise.all([refreshData(),pollFutures()]);
  toast('已是最新 · '+new Date().toTimeString().slice(0,5));
};
function stamp(){
  const t=DATA.meta.generated_at?new Date(DATA.meta.generated_at):new Date();
  const w=['周日','周一','周二','周三','周四','周五','周六'][t.getDay()];
  $('#brandSub').textContent=`${t.getMonth()+1}月${t.getDate()}日 ${w} · ${String(t.getHours()).padStart(2,'0')}:${String(t.getMinutes()).padStart(2,'0')} 更新`;
}
async function refreshData(){
  try{
    const r=await fetch('data/latest.json?_='+Date.now(),{cache:'no-store'});
    if(!r.ok) return false;
    const j=await r.json();
    if(!j||!j.modules) return false;
    if(j.generated_at&&DATA.meta.generated_at&&j.generated_at<=DATA.meta.generated_at) return false;
    DATA=adapt(j); renderFeed(); stamp();
    if(current) openDetail(current);
    return true;
  }catch(e){return false;}
}
"""

BOOT_OLD = """renderFeed();
const _hash=location.hash.replace('#','');
if(_hash && DETAIL[_hash]) setTimeout(()=>openDetail(_hash),60);"""

BOOT_NEW = """renderFeed();
stamp();
paintLive();
refreshData();
pollFutures().then(schedulePoll);
const _hash=location.hash.replace('#','');
if(_hash && DETAIL[_hash]) setTimeout(()=>openDetail(_hash),60);"""


def main():
    s = open(SRC, encoding="utf-8").read()
    n = 0

    def rep(old, new, cnt=1):
        nonlocal s, n
        assert old in s, "anchor not found: " + old[:60]
        s = s.replace(old, new, cnt)
        n += 1

    rep("const DATA = __DATA__;", ADAPTER)

    # 健康度卡片
    rep('const rows=[["生猪均价","07:58"],["生猪期货","3秒前"],["冻品库容","11-29"],["淘汰母猪","13:52"]];',
        "const rows=healthRows().map(r=>[r.name,r.time]);")
    rep('<span class="tag" style="background:#E8F6EF;color:#00A870">全部正常</span>',
        '<span class="tag" style="background:#E8F6EF;color:#00A870">${healthSummary()}</span>')
    rep('${rows.map(r=>`<div class="health" style="padding:6px 0"><span class="dot"></span>',
        '${rows.map(r=>`<div class="health" style="padding:6px 0"><span class="dot"></span>')

    # 均价详情的机构价格表 → 真实 extras
    rep("""  <div class="panel">
    <h3>机构一致预期</h3>
    <table>
      <tr><td>内三元</td><td class="num">10.09</td><td class="up">+0.13</td></tr>
      <tr><td>土杂猪</td><td class="num">9.58</td><td class="up">+0.03</td></tr>
      <tr><td>玉米（元/吨）</td><td class="num">2,308</td><td class="up">+3</td></tr>
      <tr><td>豆粕（元/吨）</td><td class="num">3,040</td><td class="down">-2</td></tr>
    </table>
  </div>""",
        """  <div class="panel">
    <h3>同日其他口径</h3>
    <table>${Object.entries(s.extras||{}).filter(([k])=>k!=='猪粮比').map(([k,v])=>{
      const ch=+(v.change||0), u=v.unit||'元/公斤';
      return `<tr><td>${k}</td><td class="num">${fmt(v.value,2)}</td><td class="${cls(ch)}">${sgn(ch)}${ch}</td><td class="hint" style="margin:0">${u}</td></tr>`;
    }).join('')}</table>
  </div>""")

    # 淘汰母猪详情
    rep("""      <div><i>涌益高胎</i><b class="num">${c.weekly.high}%</b></div>
      <div><i>涌益低胎</i><b class="num">${c.weekly.low}%</b></div>""",
        """      <div><i>区域中位价</i><b class="num">${c.median?c.median.toFixed(2):'—'}</b></div>
      <div><i>参考折价</i><b class="num">${c.ref?c.ref+'折':'—'}</b></div>""")
    rep("""    </div>
  </div>
  <div class="panel"><h3>今日区域报价（Mysteel）</h3>""",
        """    </div>
  </div>
  <div class="panel"><h3>今日区域报价（Mysteel）</h3>""")
    rep('<td class="num">${r.price.toFixed(2)}</td>', '<td class="num">${r.price?r.price.toFixed(2):\'—\'}</td>')
    rep('<td class="num">${r.disc}</td>', '<td class="num">${r.disc}</td>')

    # 猪粮比详情
    rep("""      <div><i>玉米</i><b class="num">2,308</b></div>
      <div><i>豆粕</i><b class="num">3,040</b></div>
      <div><i>猪粮比</i><b class="num">${s.pig_feed_ratio}</b></div>
      <div><i>自繁自养</i><b class="num down">-186 元/头</b></div>""",
        """      <div><i>玉米</i><b class="num">${(s.extras['玉米']||{}).value?fmt(s.extras['玉米'].value):'—'}</b></div>
      <div><i>豆粕</i><b class="num">${(s.extras['豆粕']||{}).value?fmt(s.extras['豆粕'].value):'—'}</b></div>
      <div><i>猪粮比</i><b class="num">${s.pig_feed_ratio.toFixed(2)}</b></div>
      <div><i>盈亏参考</i><b class="num">6.00</b></div>""")
    rep('<div class="hint">每公斤猪价可换 4.26 公斤玉米</div>',
        '<div class="hint">每公斤猪价可换 ${s.pig_feed_ratio.toFixed(2)} 公斤玉米</div>')

    # 详情里的图表守卫（历史不足时给空态）
    rep("""  if(key==='cull'){ mountChart($('#cullChart'),DATA.cull.series.map(x=>x[1]),{w:340,h:230,color:DATA.cull.value>=DATA.cull.prev?'#F5334E':'#00A870',lw:2.2,ref:65});
    const ax=$('#cullAxis'); if(ax) ax.innerHTML=`<span>${DATA.cull.series[0][0].slice(5)}</span><span>${DATA.cull.series[20][0].slice(5)}</span><span>${DATA.cull.date.slice(5)}</span>`; }""",
        """  if(key==='cull'){ const ser=DATA.cull.series;
    if(ser.length>=3){ mountChart($('#cullChart'),ser.map(x=>x[1]),{w:340,h:230,color:DATA.cull.value>=DATA.cull.prev?'#F5334E':'#00A870',lw:2.2,ref:65});
      const ax=$('#cullAxis'); if(ax) ax.innerHTML=`<span>${ser[0][0].slice(5)}</span><span>${ser[Math.floor(ser.length/2)][0].slice(5)}</span><span>${DATA.cull.date.slice(5)}</span>`; }
    else { $('#cullChart').innerHTML='<div class="empty">曲线累计中 · 已记录 '+ser.length+' 天<br>满一周后自动成线</div>'; $('#cullAxis').innerHTML=''; } }""")
    rep("""  if(key==='frozen'){ mountChart($('#frozenChart'),DATA.frozen.series.map(x=>x[1]),{w:340,h:180,color:'#00A870',lw:2.2});
    const ax=$('#frozenAxis'); if(ax) ax.innerHTML=`<span>${DATA.frozen.series[0][0]}</span><span>${DATA.frozen.series[6][0]}</span><span>${DATA.frozen.series.at(-1)[0]}</span>`; }""",
        """  if(key==='frozen'){ const ser=DATA.frozen.series;
    if(ser.length>=3){ mountChart($('#frozenChart'),ser.map(x=>x[1]),{w:340,h:180,color:'#00A870',lw:2.2});
      const ax=$('#frozenAxis'); if(ax) ax.innerHTML=`<span>${ser[0][0]}</span><span>${ser[Math.floor(ser.length/2)][0]}</span><span>${ser[ser.length-1][0]}</span>`; }
    else { $('#frozenChart').innerHTML='<div class="empty">曲线累计中 · 已记录 '+ser.length+' 周<br>机构周报每周六更新</div>'; $('#frozenAxis').innerHTML=''; } }""")

    rep("""    <div class="delta ${cls(srcs[0].value-srcs[0].prev)}" style="margin-top:6px">${arrow(srcs[0].value-srcs[0].prev)} ${(srcs[0].value-srcs[0].prev).toFixed(2)}pp <small>周环比</small></div>""",
        """    <div class="delta" style="margin-top:6px">${Math.abs(srcs[0].value-srcs[0].prev)<0.005?'<span class="flat">持平</span><small>周环比</small>':`${arrow(srcs[0].value-srcs[0].prev)} ${(srcs[0].value-srcs[0].prev).toFixed(2)}pp <small>周环比</small>`}</div>""")
    rep("""    <div class="delta ${cls(c.value-c.prev)}" style="margin-top:6px">${arrow(c.value-c.prev)} ${Math.abs(c.value-c.prev).toFixed(1)}pp <small>日环比</small></div>""",
        """    <div class="delta" style="margin-top:6px">${Math.abs(c.value-c.prev)<0.05?'<span class="flat">持平</span><small>日环比</small>':`${arrow(c.value-c.prev)} ${Math.abs(c.value-c.prev).toFixed(1)}pp <small>日环比</small>`}</div>""")

    # 新闻头
    rep('<div class="hint">行业 + 5 家龙头（牧原/温氏/海大/新希望/神农）· 每日 07:00 自动生成</div>',
        '<div class="hint">行业 + ${Object.keys(DATA.news.reduce((o,n)=>(o[n.company]=1,o),{})).length-1} 家上市公司 · 每日 07:00 自动生成</div>')

    # 期货卡片：涨跌 span 加 id，供实时刷新
    rep('<div class="sub"><span class="${c}">${arrow(f.chg)} ${Math.abs(f.chg)}（${sgn(f.pct)}${f.pct.toFixed(2)}%）</span> · ${f.main}</div>',
        '<div class="sub" id="futDelta"><span class="${c}">${arrow(f.chg)} ${Math.abs(f.chg)}（${sgn(f.pct)}${f.pct.toFixed(2)}%）</span> · ${f.main}</div>')
    # 期货详情 KV 可刷新
    rep("""    <div class="kv">
      <div><i>今开</i><b class="num">${fmt(f.open)}</b></div>
      <div><i>昨结</i><b class="num">${fmt(f.prev)}</b></div>
      <div><i>成交</i><b class="num">${fmt(f.total_vol)}</b></div>
      <div><i>持仓</i><b class="num">${fmt(f.total_oi)}</b></div>
    </div>""",
        """    <div class="kv" id="futKV">${futKV()}</div>""")
    rep("let futMode='intraday';",
        """function futKV(){const f=DATA.futures;return `
      <div><i>今开</i><b class="num">${fmt(f.open)}</b></div>
      <div><i>昨结</i><b class="num">${fmt(f.prev)}</b></div>
      <div><i>成交</i><b class="num">${fmt(f.total_vol)}</b></div>
      <div><i>持仓</i><b class="num">${fmt(f.total_oi)}</b></div>`;}
let futMode='intraday';""")

    # 分时：无数据时默认日线
    rep("function paintFut(){\n  const f=DATA.futures;",
        "function paintFut(){\n  const f=DATA.futures;\n  if(futMode==='intraday'&&f.intraday.length<2){$('#futChart').innerHTML='<div class=\"empty\">今日暂无分时<br>盘中打开页面即自动记录</div>';$('#futAxis').innerHTML='';return;}")
    rep("if(key==='futures'){ paintFut();", "if(key==='futures'){ if(DATA.futures.intraday.length<2) futMode='day'; paintFut();")

    rep("if(key==='futures'){ if(DATA.futures.intraday.length<2) futMode='day'; paintFut();",
        "if(key==='futures'){ futMode=DATA.futures.intraday.length<2?'day':'intraday'; $$('#futSeg button').forEach(b=>b.classList.toggle('on',b.dataset.k===futMode)); paintFut();")
    rep("      if(live.on) $('#detailLive').hidden=false; }",
        "      $('#detailLive').hidden=!tradingNow(); }")
    rep("连续交易 09:00–11:30 / 13:30–15:00，无夜盘。盘中每 3 秒刷新。",
        "连续交易 09:00–11:30 / 13:30–15:00，无夜盘。盘中每 5 秒刷新。")

    # 期货 spark：无分时用最近日线
    rep("mountChart($('#futSpark'),DATA.futures.intraday.map(x=>x[1]),{w:150,h:52,color:DATA.futures.chg>=0?'#F5334E':'#00A870',fill:true});",
        "const spk=DATA.futures.intraday.length>1?DATA.futures.intraday.map(x=>x[1]):DATA.futures.daily.slice(-20).map(x=>x[1]);\n  if(spk.length>1) mountChart($('#futSpark'),spk,{w:150,h:52,color:DATA.futures.chg>=0?'#F5334E':'#00A870',fill:true});")

    # 数据源详情页接 health
    rep("""DETAIL.me=()=>{
  const rows=[
    ["生猪均价","正常","今日 07:58","明日 07:30"],
    ["生猪期货","正常","3 秒前","连续交易时段"],
    ["冻品库容率","正常","11-29 09:12","每周六"],
    ["淘汰母猪比","正常","今日 13:52","每日 10:00–14:00"],
    ["能繁母猪","正常","10-29 10:05","2027-01-20"],
    ["行业资讯","正常","今日 07:00","每日 07:00"],
  ];""",
        """DETAIL.me=()=>{
  const NEXT={hog_spot:'明日 07:00',dce_futures:'盘中每 5 秒',frozen_inventory:'每周六 07:00',
    cull_sow_ratio:'每日 10:00–14:00',sow_inventory:'季度（1/4/7/10 月）',news:'每日 07:00'};
  const rows=healthRows().map(r=>[r.name,r.status==='ok'?'正常':'滞后',r.time,NEXT[r.key]||'—']);""")
    rep("""    <div class="health"><span class="dot"></span><span class="nm">每 3 秒（盘中）</span><span class="st"><b>开启</b>仅期货</span></div>""",
        """    <div class="health"><span class="dot"></span><span class="nm">每 5 秒（盘中）</span><span class="st"><b>开启</b>仅期货</span></div>""")

    # 盘中：演示 tick → 真实轮询
    start = s.index("/* ========== 盘中演示 ========== */")
    end = s.index("/* ========== 启动 ========== */")
    s = s[:start] + LIVE + "\n" + s[end:]
    n += 1

    rep(BOOT_OLD, BOOT_NEW)

    # 空态样式
    rep("</style>", ".empty{padding:26px 0;text-align:center;color:#9AA0A8;font-size:12px;line-height:1.8}\n</style>")

    os.makedirs(os.path.dirname(TPL), exist_ok=True)
    open(TPL, "w", encoding="utf-8").write(s)

    data = json.load(open(DATA, encoding="utf-8"))
    html = s.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    open(OUT, "w", encoding="utf-8").write(html)
    print(f"patched {n} anchors → {TPL}")
    print(f"built {OUT} ({(len(html)/1024):.0f} KB)")


if __name__ == "__main__":
    main()
