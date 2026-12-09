"use strict";
const api=async(u,o)=>{const r=await fetch(u,o);if(!r.ok)throw new Error((await r.json().catch(()=>({}))).detail||("HTTP "+r.status));return r.status===204?null:r.json();};
const postJ=(u,b)=>api(u,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b||{})});
const del=(u)=>api(u,{method:"DELETE"});
const esc=s=>(s==null?"":String(s)).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const nf=n=>(n==null?"—":Number(n).toLocaleString("tr-TR"));
const host=u=>(u||"").replace(/^https?:\/\//,"").replace(/\/$/,"");
const $=id=>document.getElementById(id);

const SEV={error:"Hata",warning:"Uyarı",notice:"Bilgi"};
const PRIO=p=>p>=8?"critical":p>=6?"high":p>=4?"medium":"low";
const PRIOL={critical:"Critical",high:"High",medium:"Medium",low:"Low"};

function gauge(score){
  const s=score==null?0:score, r=46, c=2*Math.PI*r, off=c*(1-s/100);
  const col=s>=70?"var(--ok)":s>=40?"var(--warn)":"var(--error)";
  return `<svg width="120" height="120" viewBox="0 0 120 120" class="ring">
    <circle cx="60" cy="60" r="${r}" fill="none" stroke="var(--surface-3)" stroke-width="10"/>
    <circle cx="60" cy="60" r="${r}" fill="none" stroke="${col}" stroke-width="10" stroke-linecap="round"
      stroke-dasharray="${c}" stroke-dashoffset="${off}"/>
    <text x="60" y="60" transform="rotate(90 60 60)" text-anchor="middle" dy="0.1em"
      font-size="26" font-weight="760" fill="var(--text)">${score==null?"—":score}</text>
    <text x="60" y="60" transform="rotate(90 60 60)" text-anchor="middle" dy="1.6em"
      font-size="10" fill="var(--faint)">/ 100</text></svg>`;
}
function bars(rows,lk,vk){
  if(!rows||!rows.length)return empty("Veri yok","Önce veri içe aktar veya tara.");
  const max=Math.max(...rows.map(r=>r[vk]),1);
  return rows.map(r=>`<div class="barrow"><div class="lbl" title="${esc(r[lk])}">${esc(r[lk])}</div>
    <div class="track"><div class="fill" style="width:${Math.round(100*r[vk]/max)}%"></div></div>
    <div class="num">${nf(r[vk])}</div></div>`).join("");
}
function empty(title,sub,ic){return `<div class="empty"><div class="ic">${ic||"◍"}</div><div><b>${esc(title)}</b></div>
  <div class="muted" style="margin-top:4px">${esc(sub||"")}</div></div>`;}
function sevBadge(s){return `<span class="badge ${s}"><span class="dotb ${s}"></span>${SEV[s]||s}</span>`;}

const App={
  view:"overview", data:{}, aiBusy:false,
  async init(){
    $("nav").addEventListener("click",e=>{const a=e.target.closest("a[data-v]");if(a)this.go(a.dataset.v);});
    try{const h=await api("/health");$("domain").innerHTML=`<option>${esc(h.target)}</option>`;}catch(_){}
    this.refreshCounts();
    this.go("overview");
  },
  async refreshCounts(){
    try{const t=await api("/technical/health");if(t.errors!=null)$("nc-tech").textContent=(t.errors+t.warnings)||"";}catch(_){}
    try{const s=await api("/strategy");$("nc-strat").textContent=s.length||"";}catch(_){}
    try{const b=await api("/execution/tasks");const e=$("nc-exec");if(e)e.textContent=b.filter(t=>t.status!=='completed'&&t.status!=='rejected').length||"";}catch(_){}
    try{const r=await api("/review/queue");const e=$("nc-review");if(e)e.textContent=r.counts.total||"";}catch(_){}
    try{const n=await api("/notifications?unread=true");const e=$("nc-notif");if(e)e.textContent=n.unread||"";}catch(_){}
    try{const o=await api("/opportunities/counts");const e=$("nc-opp");if(e)e.textContent=o.inbox||"";}catch(_){}
    try{const w=await api("/workflows");const e=$("nc-wf");if(e)e.textContent=(w.counts.waiting_approval||w.counts.active)||"";}catch(_){}
  },
  go(v){
    this.view=v;
    document.querySelectorAll("#nav a").forEach(a=>a.classList.toggle("active",a.dataset.v===v));
    const title={overview:"Overview",ecosystem:"Ecosystem Dashboard 2.0",review:"Review & Approval Center",learning:"SEO Strategy Learning",notifications:"Notifications",bridge:"Cross-Project Bridge",
      opportunities:"SEO Opportunity Queue",search:"Unified Search",cperf:"Content Performance",rules:"Automation Rule Builder",dataquality:"Data Quality",
      operations:"SEO Operations",search:"Search Performance",urls:"URL Intelligence",keywords:"Keyword Intelligence",
      clusters:"Keyword Clusters",cannibalization:"Cannibalization",
      content_studio:"Content Studio",content_library:"Content Library",content:"Content Intelligence",technical:"Technical SEO",competitors:"Competitor Analysis",
      agents:"AI Agents",workflow:"AI Workflow",strategy:"SEO Strategy",execution:"Execution Center",experiments:"Experiment Analytics",growth:"Growth Intelligence",
      monitoring:"Unified Monitoring",automation:"Cross-Project Automation",
      site:"Site Intelligence",architecture:"Site Architecture",crawl_history:"Crawl History",
      crawl_manager:"Crawl Manager",crawl_compare:"Crawl Comparison",reports:"Site-wide Reports",
      crawler:"Site Crawler",sitemap:"Sitemap Explorer",links:"Internal Link Analyzer",imports:"Import Manager",
      wfcenter:"Workflow Center",health:"Operations & Health",backups:"Backup & Recovery",audit:"Audit Trail",
      growthval:"Growth Validation",explab:"Experiment Lab",oppoutcomes:"Opportunity Outcomes",aiquality:"AI Decision Quality",
      modeleval:"Local Model Evaluation",contentintel:"Content Intelligence",growthcycle:"Growth Cycle",evlearning:"Evidence Learning",
      geo:"GEO Görünürlük",model:"AI Model",activity:"Agent Activity",settings:"Settings"}[v]||v;
    $("crumb").textContent=title;$("ptitle").textContent=title;$("pageactions").innerHTML="";$("updated").textContent="";
    $("content").innerHTML='<div class="skeleton" style="height:80px"></div>';
    (this.views[v]||this.views.overview).call(this).catch(e=>$("content").innerHTML=`<div class="card"><div class="empty"><div class="ic">⚠</div><b>${esc(e.message)}</b></div></div>`);
    this.aiFor(v);
  },
  stamp(){$("updated").textContent="Güncellendi: "+new Date().toLocaleTimeString("tr-TR").slice(0,5);},
  actions(html){$("pageactions").innerHTML=html;},
  async geoScore(btn){
    const url=($("geo-url").value||"").trim(); const out=$("geo-score-out");
    if(!url){out.innerHTML='<span class="badge warning">Önce bir URL gir.</span>';return;}
    btn.disabled=true; out.innerHTML='<div class="skeleton" style="height:70px"></div>';
    try{
      const d=await api("/geo/content-score?url="+encodeURIComponent(url));
      if(d.error){out.innerHTML=`<span class="badge error">${esc(d.error)}</span>`;return;}
      const c=d.components, bar=(l,v)=>`<div class="barrow"><div class="lbl">${l}</div><div class="track"><div class="fill" style="width:${v}%"></div></div><div class="num">${v}</div></div>`;
      out.innerHTML=`<div class="flex between mb3"><b style="font-size:12px">${esc(d.url)}</b><span style="font-size:24px;font-weight:720">${d.geo_content_score}<span class="muted" style="font-size:13px">/100</span></span></div>
        ${bar('Makro · yapı (%45)',c.macro)}${bar('Mezo · liste/paragraf (%40)',c.meso)}${bar('Mikro · vurgu/FAQ (%15)',c.micro)}
        <div class="mt2"><b style="font-size:12px">Öneriler</b>${(d.recommendations||[]).length?('<ul style="margin:6px 0;padding-left:18px">'+d.recommendations.map(r=>`<li style="font-size:12px;color:var(--dim);margin:3px 0">${esc(r)}</li>`).join('')+'</ul>'):'<div class="muted mt2" style="font-size:12px">Güçlü yapı — belirgin eksik yok.</div>'}</div>`;
    }catch(e){out.innerHTML=`<span class="badge error">${esc(e.message)}</span>`;}
    finally{btn.disabled=false;}
  },
  async geoAudit(btn){
    const out=$("geo-score-out"); btn.disabled=true; out.innerHTML='<div class="skeleton" style="height:90px"></div>';
    try{
      const d=await api("/geo/content-audit?limit=12");
      const rows=(d.lowest||[]).map(r=>`<tr class="clickable" onclick="$('geo-url').value='${esc(r.url)}'"><td>${esc(r.url.replace('https://','').replace('http://',''))}</td><td><b style="color:${r.score>=80?'var(--ok)':r.score>=60?'var(--warn)':'var(--error)'}">${r.score}</b></td></tr>`).join('');
      out.innerHTML=`<div class="muted mb3" style="font-size:12px">${d.pages_scored} sayfa · ortalama ${d.avg_score} · en düşük skor = en büyük AI-alıntı fırsatı (satıra tıkla → URL'yi doldurur)</div>
        <table class="tbl"><tr><th>Sayfa</th><th>Skor</th></tr>${rows||'<tr><td colspan="2" class="muted">Sayfa yok</td></tr>'}</table>`;
    }catch(e){out.innerHTML=`<span class="badge error">${esc(e.message)}</span>`;}
    finally{btn.disabled=false;}
  },

  // ===== AI panel =====
  async aiFor(v){
    const ctx={overview:"genel SEO durumu",technical:"teknik SEO sorunları",content:"içerik kalitesi",
      keywords:"anahtar kelime fırsatları",strategy:"strateji öncelikleri",competitors:"rakip boşlukları"}[v];
    const st=$("ai-status");if(!st)return;  // AI paneli dar ekranda yoksa sessizce atla
    st.textContent=ctx?`Bu ekran: ${ctx}. "Analiz et" ile yerel model değerlendirmesi al.`:"Bu modül için AI analizi yok.";
    try{
      const [h,opp,miss]=await Promise.all([api("/technical/health").catch(()=>({})),
        api("/queries/opportunities?limit=3").catch(()=>[]),api("/content/missing").catch(()=>[])]);
      const sev=`${h.errors||0} hata · ${h.warnings||0} uyarı`;
      $("aibody").innerHTML=`
       <div class="ai-sec"><div class="t">SEO Değerlendirmesi</div>
         <div class="gauge"><div style="width:64px">${gauge(h.score)}</div>
         <div><div class="dim">Sağlık skoru</div><div style="font-size:12px;margin-top:3px">${sev}</div></div></div></div>
       <div class="ai-sec"><div class="t">En önemli sorunlar</div>
         ${(h.errors||h.warnings)?`<div class="ai-item">${h.errors||0} kritik hata düzeltilmeli</div><div class="ai-item">${h.warnings||0} uyarı incelenmeli</div>`:'<div class="ai-item muted">Tarama yok veya sorun yok.</div>'}</div>
       <div class="ai-sec"><div class="t">En iyi fırsatlar</div>
         ${opp.length?opp.map(o=>`<div class="ai-item">${esc(o.query)} — ${o.position}. konum</div>`).join(""):'<div class="ai-item muted">Veri yok.</div>'}</div>
       <div class="ai-sec"><div class="t">İçerik fırsatı</div>
         ${miss.length?miss.slice(0,3).map(m=>`<div class="ai-item">${esc(m.query)} (${nf(m.impressions)} gösterim)</div>`).join(""):'<div class="ai-item muted">Önce sayfaları tara + içerik analizi.</div>'}</div>
       <div class="ai-sec"><div class="t">Yerel model yorumu</div><div id="ai-text" class="muted" style="font-size:12.5px">Henüz çalıştırılmadı.</div>
         <div class="muted mt2" style="font-size:11px">Dayanak: Search Console + crawler + içerik analizi (yalnızca özet veri yerel modele gider).</div></div>`;
    }catch(_){}
  },
  async runAI(){
    if(this.aiBusy)return;this.aiBusy=true;const t=$("ai-text");if(t)t.textContent="Yerel model düşünüyor…";
    $("ai-run").disabled=true;
    try{let r;try{r=await api("/strategy/insight");}catch(e){if(/strateji olustur/i.test(e.message)){await postJ("/strategy/build");r=await api("/strategy/insight");}else throw e;}
      if(t){t.style.whiteSpace="pre-wrap";t.classList.remove("muted");t.textContent=r.insight;}}
    catch(e){if(t)t.innerHTML=`<span style="color:var(--error)">${esc(e.message)}</span>`;}
    finally{this.aiBusy=false;$("ai-run").disabled=false;}
  },
  toggleAI(){$("app").classList.toggle("ai-collapsed");},

  // ===== Drawer =====
  openDrawer(html){const d=$("drawer");d.innerHTML=html;d.classList.add("open");},
  closeDrawer(){$("drawer").classList.remove("open");},

  views:{
    async overview(){
      const d=await api("/overview");App.data.ov=d;App.stamp();
      App.actions(`<button class="btn" onclick="App.go('crawler')">Site tara</button><button class="btn primary" onclick="App.go('strategy')">Strateji</button>`);
      const k=d.kpis,h=d.health;
      const ICN={clicks:'<svg viewBox="0 0 24 24"><path d="M3 3l7 17 2.5-6.5L19 11z"/></svg>',impr:'<svg viewBox="0 0 24 24"><path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7S1 12 1 12z"/><circle cx="12" cy="12" r="3"/></svg>',ctr:'<svg viewBox="0 0 24 24"><line x1="19" y1="5" x2="5" y2="19"/><circle cx="6.5" cy="6.5" r="2.5"/><circle cx="17.5" cy="17.5" r="2.5"/></svg>',pos:'<svg viewBox="0 0 24 24"><path d="M21 10c0 7-9 12-9 12s-9-5-9-12a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/></svg>',pages:'<svg viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/></svg>',warn:'<svg viewBox="0 0 24 24"><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h16.9a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>'};
      const stat=(icn,lab,val,cls='')=>`<div class="stat ${cls}"><div class="ic">${icn}</div><div class="lab">${lab}</div><div class="val">${val}</div></div>`;
      $("content").innerHTML=`
       <div class="stats-grid">
        ${stat(ICN.clicks,'Tıklama',nf(k.clicks))}
        ${stat(ICN.impr,'Gösterim',nf(k.impressions))}
        ${stat(ICN.ctr,'Ort. CTR',(k.avg_ctr*100).toFixed(1)+'%')}
        ${stat(ICN.pos,'Ort. Konum',k.avg_position??'—')}
        ${stat(ICN.pages,'Taranan sayfa',nf(k.crawled_pages))}
        ${stat(ICN.warn,'Kritik sorun',nf(k.critical_issues),k.critical_issues?'bad':'ok')}
       </div>
       <div class="card mb4"><div class="hd"><h3>SEO Health Score</h3><span class="sub">türetilmiş</span></div>
         <div class="hero-ring"><div class="ringwrap">${gauge(h.score)}</div>
           <div><div class="row" style="gap:10px;flex-wrap:wrap"><span class="badge error">${h.errors||0} hata</span><span class="badge warning">${h.warnings||0} uyarı</span><span class="badge notice">${h.notices||0} bilgi</span></div>
           <div class="muted mt2" style="font-size:11.5px">Sayfa ${h.components?.pages_ok??0}% · konum ${h.components?.position??0}% · içerik ${h.components?.content??0}%</div></div></div></div>
       <div class="grid cols-2 mb4">
        <div class="card lb"><div class="hd"><h3>Top sorgular</h3><span class="sub">gösterime göre</span></div>${bars(d.top_queries,"query","impressions")}</div>
        <div class="card"><div class="hd"><h3>Keyword Opportunities</h3><span class="sub">8–30 konum</span></div>
          ${d.opportunities.length?qtbl(d.opportunities):empty("Fırsat yok","Search Console verisi içe aktar.")}</div>
       </div>
       <div class="grid cols-2 mb4">
        <div class="card"><div class="hd"><h3>Top Performing Pages</h3></div>
          ${d.top_pages.length?`<table class="tbl"><tr><th>URL</th><th>Niyet</th><th>Sorgu</th><th>Skor</th></tr>
            ${d.top_pages.map(p=>`<tr><td class="url">${esc(host(p.url))}</td><td><span class="chip">${esc(p.intent)}</span></td><td>${p.matched}</td><td><b>${Math.round(p.score)}</b></td></tr>`).join("")}</table>`:empty("Sayfa yok","Technical SEO'da tara, sonra içerik analizini çalıştır.")}</div>
        <div class="card"><div class="hd"><h3>Content Opportunities</h3></div>
          ${d.content_opportunities.length?qtbl(d.content_opportunities,true):empty("Boşluk yok","Tara + içerik analizi çalıştır.")}</div>
       </div>
       <div class="card"><div class="hd"><h3>AI Recommendations</h3><button class="btn sm" onclick="App.go('strategy')">Tümü</button></div>
        ${d.recommendations.length?d.recommendations.map(t=>`<div class="flex between" style="padding:8px 0;border-bottom:1px solid var(--border-soft)">
          <div><span class="badge ${PRIO(t.priority)}">${PRIOL[PRIO(t.priority)]}</span> ${esc(t.title)}</div>
          <span class="muted" style="font-size:11px">${esc(t.data_source||"")}</span></div>`).join(""):empty("Öneri yok",'SEO Strategy → "Strateji oluştur".')}</div>`;
      function qtbl(rows,miss){return `<table class="tbl"><tr><th>Sorgu</th><th>${miss?"Gösterim":"Tık/Gös"}</th><th>Konum</th></tr>
        ${rows.map(r=>`<tr><td>${esc(r.query)}</td><td>${miss?nf(r.impressions):nf(r.clicks)+" / "+nf(r.impressions)}</td><td>${r.position}</td></tr>`).join("")}</table>`;}
    },

    async geo(){
      const [audit,ref,vis]=await Promise.all([api("/geo/ai-crawler-audit"),api("/geo/ai-referral"),api("/geo/visibility")]);
      App.stamp();
      const read=audit.ai_readiness_score??0;
      const sim=(vis.layers&&vis.layers['3_local_simulation'])||{};
      const I={bot:'<svg viewBox="0 0 24 24"><rect x="4" y="8" width="16" height="12" rx="2"/><path d="M12 8V4M9 14h.01M15 14h.01"/></svg>',
        pct:'<svg viewBox="0 0 24 24"><line x1="19" y1="5" x2="5" y2="19"/><circle cx="6.5" cy="6.5" r="2.5"/><circle cx="17.5" cy="17.5" r="2.5"/></svg>',
        file:'<svg viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/></svg>',
        link:'<svg viewBox="0 0 24 24"><path d="M10 13a5 5 0 0 0 7 0l2-2a5 5 0 0 0-7-7l-1 1"/><path d="M14 11a5 5 0 0 0-7 0l-2 2a5 5 0 0 0 7 7l1-1"/></svg>'};
      const st=(ic,lab,val,cls='')=>`<div class="stat ${cls}"><div class="ic">${ic}</div><div class="lab">${lab}</div><div class="val">${val}</div></div>`;
      const yn=b=>b?'<span class="badge ok">var</span>':'<span class="badge warning">yok</span>';
      const botRows=(audit.bots||[]).map(b=>`<tr><td>${esc(b.bot)}${b.critical?' <span class="chip">kritik</span>':''}</td>
        <td class="dim" style="font-size:11px">${esc(b.purpose||'')}</td>
        <td>${b.blocked?'<span class="badge error">engelli</span>':'<span class="badge ok">açık</span>'}</td></tr>`).join('');
      // Gerçek aktivite (log)
      let actHtml;
      if(ref.status==='ok'){
        const refs=ref.ai_referrals||{}, crawls=ref.ai_bot_crawls||{};
        const rr=Object.keys(refs).length?`<table class="tbl"><tr><th>AI Kaynağı</th><th>Ziyaret</th></tr>
          ${Object.entries(refs).map(([k,v])=>`<tr><td>${esc(k)}</td><td><b>${nf(v.visits)}</b></td></tr>`).join('')}</table>`
          :'<div class="muted" style="font-size:12px">Bu logda AI yönlendirmesi yok.</div>';
        const cc=Object.keys(crawls).length?`<table class="tbl mt2"><tr><th>AI Botu</th><th>Tarama</th></tr>
          ${Object.entries(crawls).map(([k,v])=>`<tr><td>${esc(k)}</td><td><b>${nf(v.hits)}</b></td></tr>`).join('')}</table>`
          :'<div class="muted mt2" style="font-size:12px">Bu logda AI bot taraması yok.</div>';
        actHtml=`<div class="muted mb3" style="font-size:11.5px">Log: ${esc(ref.log_file)} · ${nf(ref.lines_parsed)} satır · ${ref.date_range?esc(ref.date_range[0])+' → '+esc(ref.date_range[1]):''}</div>
          <b style="font-size:12px">AI Yönlendirme Trafiği (gerçek)</b>${rr}
          <div class="mt2"></div><b style="font-size:12px">AI Bot Taraması (gerçek)</b>${cc}`;
      } else {
        actHtml=empty("Erişim logu yok","Sunucu erişim logunu data/raw/access.log olarak koy (Apache/Nginx combined), sayfayı yenile. Otomatik alternatif: GA4 (OAuth).");
      }
      $("content").innerHTML=`
       <div class="stats-grid">
        ${st(I.pct,'AI Hazırlık',read+'/100',read>=100?'ok':read>=60?'':'bad')}
        ${st(I.bot,'Kritik botlar',audit.critical_bots_allowed||'—')}
        ${st(I.file,'robots.txt',audit.robots_txt&&audit.robots_txt.present?'✓':'—')}
        ${st(I.link,'llms.txt',audit.llms_txt&&audit.llms_txt.present?'✓':'—')}
       </div>
       <div class="grid cols-2 mb4">
        <div class="card"><div class="hd"><h3>AI Erişim (robots.txt)</h3><span class="sub">kritik bot ${esc(audit.critical_bots_allowed||'')}</span></div>
          <div class="hero-ring"><div class="ringwrap">${gauge(read)}</div>
            <div><div class="muted" style="font-size:12px">${(audit.notes||[]).map(n=>esc(n)).join('<br>')||'AI botları siteyi tarayabiliyor.'}</div></div></div>
          <table class="tbl mt2"><tr><th>Bot</th><th>Amaç</th><th>Durum</th></tr>${botRows}</table></div>
        <div class="card"><div class="hd"><h3>Gerçek Aktivite (log)</h3><span class="sub">crawl + referral</span></div>${actHtml}</div>
       </div>
       <div class="card mb4"><div class="hd"><h3>Yerel Simülasyon</h3><span class="badge warning">dış görünürlük DEĞİL</span></div>
         <div class="muted" style="font-size:12.5px">Durum: <b>${esc(sim.status||'—')}</b> — bu, yerel modelin markayı nasıl "gördüğü"nün tekrarlanabilir bir ölçümüdür; gerçek ChatGPT/Gemini/Perplexity görünürlüğü <b>değildir</b>.</div></div>
       <div class="card mb4"><div class="hd"><h3>İçerik Skoru (GEO-SFE)</h3><span class="sub">AI-alıntı hazırlığı · makro/mezo/mikro</span></div>
         <div class="row"><input class="input" id="geo-url" placeholder="https://orhankartopu.com/bir-sayfa/" style="flex:1;min-width:220px">
           <button class="btn primary" onclick="App.geoScore(this)">Skorla</button>
           <button class="btn" onclick="App.geoAudit(this)">Site denetimi</button></div>
         <div id="geo-score-out" class="mt2"><div class="muted" style="font-size:12px">Bir URL gir ve skorla; ya da tüm sitenin kendi sayfalarını denetle (en düşük skor = en büyük fırsat).</div></div></div>
       <div class="card" style="border-color:var(--glass-br-h)"><div class="muted" style="font-size:12px">ℹ ${esc(vis.honest_note||'')}</div></div>`;
    },

    async search(){
      const d=await api("/search-performance");App.stamp();const s=d.summary;
      $("content").innerHTML=`
       <div class="kpis mb4">
        <div class="kpi"><div class="k">Tıklama</div><div class="v">${nf(s.clicks)}</div></div>
        <div class="kpi"><div class="k">Gösterim</div><div class="v">${nf(s.impressions)}</div></div>
        <div class="kpi"><div class="k">Ort. CTR</div><div class="v">${(s.avg_ctr*100).toFixed(1)}%</div></div>
        <div class="kpi"><div class="k">Ort. Konum</div><div class="v">${s.avg_position}</div></div></div>
       <div class="card mb4"><div class="hd"><h3>Clicks vs Impressions</h3><span class="sub">en iyi sorgular</span></div>
        <table class="tbl"><tr><th>Sorgu</th><th>Tıklama</th><th>Gösterim</th><th>CTR</th><th>Konum</th></tr>
        ${d.top_by_clicks.map(r=>`<tr><td>${esc(r.query)}</td><td>${nf(r.clicks)}</td><td>${nf(r.impressions)}</td>
          <td>${r.impressions?((r.clicks/r.impressions*100).toFixed(1)+"%"):"—"}</td><td>${r.position}</td></tr>`).join("")||`<tr><td colspan=5>${empty("Veri yok","CSV içe aktar.")}</td></tr>`}</table></div>
       <div class="card"><div class="hd"><h3>Fırsatlar</h3><span class="sub">8–30 konum, yüksek gösterim</span></div>
        <table class="tbl"><tr><th>Sorgu</th><th>Gösterim</th><th>Konum</th></tr>
        ${d.opportunities.map(r=>`<tr><td>${esc(r.query)}</td><td>${nf(r.impressions)}</td><td>${r.position}</td></tr>`).join("")||`<tr><td colspan=3>${empty("Fırsat yok")}</td></tr>`}</table></div>`;
    },

    async keywords(){
      App.actions(`<select class="input" id="kord" onchange="App.go('keywords')" style="width:auto"><option value="clicks">Tıklama</option><option value="impressions">Gösterim</option><option value="position">Konum</option></select>`);
      const ord=(document.getElementById("kord")||{}).value||"clicks";
      const [top,miss]=await Promise.all([api("/queries/top?limit=50&order="+ord),api("/content/missing")]);
      App.stamp();
      const buckets={"1-3":0,"4-10":0,"11-20":0,"21+":0};
      top.forEach(r=>{const p=r.position;buckets[p<=3?"1-3":p<=10?"4-10":p<=20?"11-20":"21+"]++;});
      $("content").innerHTML=`
       <div class="kpis mb4">
        <div class="kpi"><div class="k">Toplam sorgu</div><div class="v">${top.length}</div></div>
        <div class="kpi good"><div class="k">İlk 3</div><div class="v">${buckets["1-3"]}</div></div>
        <div class="kpi warn"><div class="k">Quick wins (4–10)</div><div class="v">${buckets["4-10"]}</div></div>
        <div class="kpi"><div class="k">İçerik fırsatı</div><div class="v">${miss.length}</div></div></div>
       <div class="card mb4"><div class="hd"><h3>Konum dağılımı</h3></div>
        ${bars(Object.entries(buckets).map(([k,v])=>({k,v})),"k","v")}</div>
       <div class="card mb4"><div class="hd"><h3>Keywords</h3><span class="sub">${top.length} sorgu</span></div>
        <table class="tbl"><tr><th>Sorgu</th><th>Tıklama</th><th>Gösterim</th><th>Konum</th></tr>
        ${top.map(r=>`<tr><td>${esc(r.query)}</td><td>${nf(r.clicks)}</td><td>${nf(r.impressions)}</td><td>${r.position}</td></tr>`).join("")||`<tr><td colspan=4>${empty("Veri yok","CSV içe aktar.")}</td></tr>`}</table></div>
       <div class="card"><div class="hd"><h3>Keyword Opportunities (eşleşmeyen)</h3></div>
        ${miss.length?`<table class="tbl"><tr><th>Sorgu</th><th>Gösterim</th><th>Konum</th></tr>
         ${miss.map(r=>`<tr><td>${esc(r.query)}</td><td>${nf(r.impressions)}</td><td>${r.position}</td></tr>`).join("")}</table>`:empty("Eşleşmeyen sorgu yok","Önce sayfaları tara.")}</div>`;
    },

    async content(){
      App.actions(`<button class="btn primary" onclick="App.runContent(this)">İçerik analizini çalıştır</button>`);
      const [rows,miss]=await Promise.all([api("/content"),api("/content/missing")]);App.stamp();
      const noTitle=0; // puan bazli ozet
      const intents={};rows.forEach(r=>intents[r.intent]=(intents[r.intent]||0)+1);
      const avg=rows.length?Math.round(rows.reduce((a,r)=>a+r.score,0)/rows.length):0;
      $("content").innerHTML=`
       <div class="kpis mb4">
        <div class="kpi"><div class="k">Content Score (ort.)</div><div class="v">${rows.length?avg:"—"}</div></div>
        <div class="kpi"><div class="k">Analiz edilen sayfa</div><div class="v">${rows.length}</div></div>
        <div class="kpi"><div class="k">İçerik fırsatı</div><div class="v">${miss.length}</div></div>
        <div class="kpi"><div class="k">Niyet türü</div><div class="v">${Object.keys(intents).length}</div></div></div>
       <div class="grid cols-2 mb4">
        <div class="card"><div class="hd"><h3>Search Intent dağılımı</h3></div>
          ${Object.keys(intents).length?bars(Object.entries(intents).map(([k,v])=>({k,v})),"k","v"):empty("Analiz yok","Çalıştır.")}</div>
        <div class="card"><div class="hd"><h3>Content Opportunities</h3></div>
          ${miss.length?`<table class="tbl"><tr><th>Sorgu</th><th>Gösterim</th></tr>${miss.map(m=>`<tr><td>${esc(m.query)}</td><td>${nf(m.impressions)}</td></tr>`).join("")}</table>`:empty("Boşluk yok")}</div></div>
       <div class="card"><div class="hd"><h3>Page Content Quality</h3><span class="sub">${rows.length} sayfa</span></div>
        ${rows.length?`<table class="tbl"><tr><th>URL</th><th>Niyet</th><th>Sorgu</th><th>Skor</th><th>Öneri</th></tr>
         ${rows.map(r=>`<tr class="clickable" onclick='App.contentDetail(${JSON.stringify(r).replace(/'/g,"&#39;")})'>
           <td class="url">${esc(host(r.url))}</td><td><span class="chip">${esc(r.intent)}</span></td>
           <td>${r.matched_queries.length}</td><td><b>${Math.round(r.score)}</b></td>
           <td class="muted" style="max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc((r.suggestions||"").slice(0,80))}</td></tr>`).join("")}</table>`
         :empty("Analiz yok","Önce Technical SEO'da siteyi tara, sonra bu analizi çalıştır.","✎")}</div>`;
    },

    async technical(){
      App.actions(`<div class="row"><input class="input" id="curl" placeholder="orhankartopu.com" style="width:200px"><input class="input" id="cmax" type="number" value="20" style="width:70px"><button class="btn primary" onclick="App.crawl(this)">Tara</button></div>`);
      const [h,cats,issues,pages]=await Promise.all([api("/technical/health"),api("/technical/categories"),api("/technical/issues"),api("/pages?site=self")]);
      App.stamp();App.data.issues=issues;App.data.pages=pages;
      const catCards=Object.entries(cats).map(([name,c])=>`
        <div class="card" style="padding:12px">
          <div class="flex between"><b style="font-size:12.5px">${esc(name)}</b>${c.measured?"":'<span class="chip">ölçülmedi</span>'}</div>
          ${c.measured?`<div class="row mt2" style="gap:10px">
            <span class="badge error">${c.error}</span><span class="badge warning">${c.warning}</span><span class="badge notice">${c.notice}</span></div>`
            :'<div class="muted mt2" style="font-size:11.5px">Henüz ölçmüyoruz.</div>'}</div>`).join("");
      $("content").innerHTML=`
       <div class="kpis mb4">
        <div class="card" style="padding:14px"><div class="gauge">${gauge(h.score)}<div><div class="dim">Health Score</div>
          <div class="muted" style="font-size:11px;margin-top:3px">${h.pages} sayfa tarandı</div></div></div></div>
        <div class="kpi"><div class="k">Pages Crawled</div><div class="v">${nf(h.pages)}</div></div>
        <div class="kpi bad"><div class="k">Errors</div><div class="v">${nf(h.errors)}</div></div>
        <div class="kpi warn"><div class="k">Warnings</div><div class="v">${nf(h.warnings)}</div></div>
        <div class="kpi"><div class="k">Notices</div><div class="v">${nf(h.notices)}</div></div></div>
       <div class="card mb4"><div class="hd"><h3>Issue Categories</h3></div>
        <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(170px,1fr))">${catCards}</div></div>
       <div class="card">
        <div class="tabs"><button class="active" onclick="App.techTab(this,'issues')">All Issues</button><button onclick="App.techTab(this,'pages')">All Pages</button></div>
        <div class="row mb3"><select class="input" id="fsev" onchange="App.techFilter()" style="width:auto"><option value="">Tüm severity</option><option value="error">Hata</option><option value="warning">Uyarı</option><option value="notice">Bilgi</option></select>
          <input class="input" id="fq" placeholder="URL ara…" oninput="App.techFilter()" style="width:220px"></div>
        <div id="techtable"></div></div>`;
      App.techTab(null,"issues",true);
    },

    async competitors(){
      App.actions(`<div class="row"><input class="input" id="cd" placeholder="rakip-alan.com" style="width:200px"><input class="input" id="cm" type="number" value="10" style="width:70px"><button class="btn primary" onclick="App.addComp(this)">Ekle ve tara</button></div>`);
      const [list,cmp]=await Promise.all([api("/competitors"),api("/competitors/compare").catch(()=>({content_gaps:[],shared_keywords:[],competitors:{},self_pages:0,competitor_pages:0}))]);
      App.stamp();
      $("content").innerHTML=`
       <div class="kpis mb4">
        <div class="kpi"><div class="k">Rakip</div><div class="v">${list.length}</div></div>
        <div class="kpi"><div class="k">Kendi sayfa</div><div class="v">${cmp.self_pages}</div></div>
        <div class="kpi"><div class="k">Rakip sayfa</div><div class="v">${cmp.competitor_pages}</div></div>
        <div class="kpi"><div class="k">İçerik boşluğu</div><div class="v">${cmp.content_gaps.length}</div></div></div>
       <div class="card mb4"><div class="hd"><h3>Rakip domainler</h3></div>
        ${list.length?`<table class="tbl"><tr><th>Domain</th><th>Taranan sayfa</th><th></th></tr>
          ${list.map(c=>`<tr><td>${esc(c.domain)}</td><td>${cmp.competitors[c.domain]||0}</td><td style="text-align:right"><button class="btn sm" onclick="App.delComp('${esc(c.domain)}')">Sil</button></td></tr>`).join("")}</table>`
          :empty("Rakip yok","Yukarıdan rakip alan adı ekle.","⚔")}</div>
       <div class="grid cols-2">
        <div class="card"><div class="hd"><h3>Content Gap</h3><span class="sub">rakipte var, sizde yok</span></div>
          ${cmp.content_gaps.length?`<table class="tbl"><tr><th>Anahtar kelime</th><th>Rakip sayfa</th></tr>${cmp.content_gaps.map(g=>`<tr><td>${esc(g.keyword)}</td><td>${g.competitor_pages}</td></tr>`).join("")}</table>`:empty("Boşluk yok","Rakip tara.")}</div>
        <div class="card"><div class="hd"><h3>Keyword Overlap</h3></div>
          ${cmp.shared_keywords.length?`<div class="chips">${cmp.shared_keywords.map(k=>`<span class="chip">${esc(k.keyword)} · ${k.count}</span>`).join("")}</div>`:empty("Ortak kelime yok")}</div></div>`;
    },

    async strategy(){
      App.actions(`<button class="btn" onclick="App.buildStrat(this)">Yeniden oluştur</button>`);
      const rows=await api("/strategy");App.stamp();
      const byb={critical:[],high:[],medium:[],low:[]};rows.forEach(t=>byb[PRIO(t.priority)].push(t));
      if(!rows.length){$("content").innerHTML=`<div class="card">${empty("Strateji yok",'“Yeniden oluştur” ile SC + içerik + teknik bulgulardan görevler üret.',"◎")}</div>`;return;}
      $("content").innerHTML=`<div class="kpis mb4">
        <div class="kpi bad"><div class="k">Critical</div><div class="v">${byb.critical.length}</div></div>
        <div class="kpi warn"><div class="k">High</div><div class="v">${byb.high.length}</div></div>
        <div class="kpi"><div class="k">Medium</div><div class="v">${byb.medium.length}</div></div>
        <div class="kpi"><div class="k">Low</div><div class="v">${byb.low.length}</div></div></div>
       <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(300px,1fr))">
        ${rows.map(t=>`<div class="taskcard ${PRIO(t.priority)}">
          <div class="flex between mb3"><span class="badge ${PRIO(t.priority)}">${PRIOL[PRIO(t.priority)]}</span>
            <span class="chip">${esc(t.category||"")}</span></div>
          <div style="font-weight:600;margin-bottom:8px">${esc(t.title)}</div>
          <div class="kv" style="grid-template-columns:90px 1fr">
            <div class="k">Etki</div><div>${"●".repeat(t.impact)}<span class="muted">${"○".repeat(5-t.impact)}</span></div>
            <div class="k">Efor</div><div>${"●".repeat(t.effort)}<span class="muted">${"○".repeat(5-t.effort)}</span></div>
            <div class="k">Öncelik</div><div><b>${t.priority}</b></div>
            <div class="k">Dayanak</div><div class="muted">${esc(t.data_source||"")}</div></div>
          <div class="muted mt2" style="font-size:12px">${esc(t.rationale||"")}</div></div>`).join("")}</div>`;
    },

    async experiments(){
      const a=await api("/experiments2/analytics");App.stamp();const rows=a.experiments;const v=a.by_verdict;
      $("content").innerHTML=`
       <div class="kpis mb4">
        <div class="kpi"><div class="k">Toplam deney</div><div class="v">${a.total}</div></div>
        <div class="kpi good"><div class="k">Başarılı</div><div class="v">${v.success||0}</div></div>
        <div class="kpi warn"><div class="k">Belirsiz</div><div class="v">${v.inconclusive||0}</div></div>
        <div class="kpi bad"><div class="k">Başarısız</div><div class="v">${v.fail||0}</div></div>
        <div class="kpi"><div class="k">Bekleyen</div><div class="v">${a.pending}</div></div></div>
       <div class="card mb4"><div class="hd"><h3>Yeni deney</h3><span class="sub">önce/sonra performans snapshot'larıyla ölçülür</span></div>
        <div class="row mb3"><input class="input" id="en" placeholder="deney adı" style="flex:1">
          <select class="input" id="ect" style="width:190px">${["title","meta_description","content_update","internal_linking","heading","technical_fix","content_expansion"].map(c=>`<option value="${c}">${c}</option>`).join("")}</select></div>
        <div class="row mb3"><input class="input" id="eu" placeholder="hedef URL (https://…)" style="flex:1"><input class="input" id="ek" placeholder="hedef kelime" style="width:180px"></div>
        <div class="row"><input class="input" id="eh" placeholder="hipotez" style="flex:1"><input class="input" id="ed" type="date" style="width:160px"><button class="btn primary" onclick="App.createExp2(this)">Oluştur</button></div></div>
       <div class="card"><div class="hd"><h3>Deneyler (before / after)</h3></div>
        ${rows.length?`<table class="tbl"><tr><th>Ad</th><th>URL</th><th>Tür</th><th>Değişim</th><th>Δ Tık / Δ Konum</th><th>Karar</th><th></th></tr>
         ${rows.map(e=>`<tr class="clickable" onclick="App.expDetail('${e.id}')"><td>${esc(e.name||e.hypothesis||"—")}</td><td class="url">${esc(host(e.url))}</td>
           <td><span class="chip">${esc(e.change_type||e.area||"")}</span></td><td>${esc(e.change_date||"—")}</td>
           <td class="url">${e.result?((e.result.delta_clicks>=0?'+':'')+e.result.delta_clicks+" / "+(e.result.delta_position>=0?'+':'')+e.result.delta_position):"—"}</td>
           <td><span class="badge ${e.verdict==='success'?'ok':e.verdict==='fail'?'error':'warning'}">${esc(e.verdict)}</span></td>
           <td><button class="btn sm" onclick="event.stopPropagation();App.evalExp('${e.id}')">Değerlendir</button></td></tr>`).join("")}</table>`
         :empty("Deney yok","Bir SEO değişikliği için deney oluştur; snapshot verisi geldikçe sonuç ölçülür.","🧪")}</div>`;
    },

    async crawler(){
      App.actions(`<div class="row"><input class="input" id="curl2" placeholder="orhankartopu.com" style="width:220px"><input class="input" id="cmax2" type="number" value="25" style="width:70px"><button class="btn primary" onclick="App.crawl2(this)">Taramayı başlat</button></div>`);
      const pages=await api("/pages?site=self");App.stamp();
      $("content").innerHTML=`<div class="card"><div class="hd"><h3>Son tarama</h3><span class="sub">${pages.length} sayfa</span></div>
        ${pages.length?`<table class="tbl"><tr><th>URL</th><th>Status</th><th>Kelime</th><th>İç bağlantı</th><th>Sorun</th></tr>
         ${pages.map(p=>`<tr><td class="url">${esc(host(p.url))}</td><td>${p.status||"—"}</td><td>${p.word_count}</td><td>${p.internal_links}</td><td>${p.issues.length}</td></tr>`).join("")}</table>`
         :empty("Tarama yok","Yukarıdan bir alan adı tara.","🕷")}</div>`;
    },

    async sitemap(){
      const pages=await api("/pages?site=self");App.stamp();
      $("content").innerHTML=`<div class="card"><div class="hd"><h3>Sitemap Explorer</h3></div>
        <div class="muted mb3" style="font-size:12.5px">XML sitemap ayrıştırma henüz eklenmedi; aşağıda crawler'ın bulduğu URL ağacı var.</div>
        ${pages.length?`<table class="tbl"><tr><th>URL</th><th>Status</th><th>Canonical</th></tr>
         ${pages.map(p=>`<tr><td class="url">${esc(host(p.url))}</td><td>${p.status||"—"}</td><td class="url">${esc(host(p.canonical||"")||"—")}</td></tr>`).join("")}</table>`:empty("URL yok","Önce Site Crawler ile tara.","🗺")}</div>`;
    },

    async links(){
      const [pages,tech]=await Promise.all([api("/pages?site=self"),api("/technical")]);App.stamp();
      const sorted=[...pages].sort((a,b)=>b.internal_links-a.internal_links);
      $("content").innerHTML=`
       <div class="kpis mb4">
        <div class="kpi"><div class="k">Taranan sayfa</div><div class="v">${pages.length}</div></div>
        <div class="kpi bad"><div class="k">Kırık iç bağlantı</div><div class="v">${tech.broken_links.length}</div></div>
        <div class="kpi"><div class="k">Toplam iç bağlantı</div><div class="v">${nf(pages.reduce((a,p)=>a+p.internal_links,0))}</div></div></div>
       <div class="card mb4"><div class="hd"><h3>Sayfa başına iç bağlantı</h3></div>
        ${bars(sorted.slice(0,12).map(p=>({k:host(p.url),v:p.internal_links})),"k","v")}</div>
       <div class="card"><div class="hd"><h3>Kırık iç bağlantılar</h3></div>
        ${tech.broken_links.length?`<table class="tbl"><tr><th>Hedef URL</th><th>Status</th></tr>${tech.broken_links.map(b=>`<tr><td class="url">${esc(host(b.to_url))}</td><td><span class="badge error">${b.status}</span></td></tr>`).join("")}</table>`:empty("Kırık bağlantı yok","Tarama temiz.","✓")}</div>`;
    },

    async imports(){
      App.actions(`<div class="row"><input class="input" id="fn" placeholder="dosya.csv" style="width:200px"><button class="btn" onclick="App.imp('search-console',this)">Search Console</button><button class="btn" onclick="App.imp('analytics',this)">Analytics</button></div>`);
      const d=await api("/dashboard");App.stamp();const rows=d.imports||[];
      $("content").innerHTML=`<div class="card"><div class="hd"><h3>İçe aktarma geçmişi</h3></div>
        ${rows.length?`<table class="tbl"><tr><th>Tür</th><th>Dosya</th><th>Satır</th><th>Tarih</th></tr>
         ${rows.map(r=>`<tr><td><span class="chip">${esc(r.kind)}</span></td><td>${esc(r.filename)}</td><td>${nf(r.rows)}</td><td class="muted">${(r.created_at||"").slice(0,16).replace("T"," ")}</td></tr>`).join("")}</table>`:empty("İçe aktarma yok","data/raw içine CSV koy ve yukarıdan aktar.","⇪")}</div>`;
    },

    async model(){
      const h=await api("/health");App.stamp();
      $("content").innerHTML=`<div class="grid cols-2">
        <div class="card"><div class="hd"><h3>Aktif model</h3></div>
          <div class="kv"><div class="k">Model</div><div><b>qwen2.5:3b</b> (yerel)</div>
            <div class="k">Durum</div><div><span class="badge ${h.status==='ok'?'ok':'error'}">${esc(h.status)}</span></div>
            <div class="k">Sağlayıcı</div><div>Ollama · dış API yok</div></div></div>
        <div class="card"><div class="hd"><h3>Not</h3></div>
          <div class="muted" style="font-size:12.5px">Tüm AI çıkarımları yerelde (Ollama) çalışır. Model yönetimi ve değişimi Local AI Control Center servisinden yapılır. Gerçek SEO verisi dışarı gönderilmez; yerel modele yalnızca özet gider.</div></div></div>`;
    },

    async activity(){
      const d=await api("/dashboard");App.stamp();const rows=d.imports||[];
      $("content").innerHTML=`<div class="card"><div class="hd"><h3>Agent Activity</h3></div>
        ${rows.length?`<table class="tbl"><tr><th>İşlem</th><th>Ayrıntı</th><th>Satır</th><th>Zaman</th></tr>
         ${rows.map(r=>`<tr><td><span class="chip">import</span></td><td>${esc(r.filename)} (${esc(r.kind)})</td><td>${nf(r.rows)}</td><td class="muted">${(r.created_at||"").slice(0,16).replace("T"," ")}</td></tr>`).join("")}</table>`:empty("Etkinlik yok","İçe aktarma/tarama yaptıkça burada görünür.","◷")}</div>`;
    },

    async urls(){
      const rows=await api("/urls");App.stamp();
      const indexed=rows.filter(r=>r.status&&r.status<400).length;
      const withIssues=rows.filter(r=>r.issues>0).length;
      const avg=rows.filter(r=>r.content_score!=null);
      const avgScore=avg.length?Math.round(avg.reduce((a,r)=>a+r.content_score,0)/avg.length):0;
      $("content").innerHTML=`
       <div class="kpis mb4">
        <div class="kpi"><div class="k">Toplam URL</div><div class="v">${rows.length}</div></div>
        <div class="kpi good"><div class="k">Erişilebilir (2xx)</div><div class="v">${indexed}</div></div>
        <div class="kpi"><div class="k">Ort. içerik skoru</div><div class="v">${rows.length?avgScore:"—"}</div></div>
        <div class="kpi ${withIssues?'bad':''}"><div class="k">Sorunlu URL</div><div class="v">${withIssues}</div></div></div>
       <div class="card"><div class="hd"><h3>URL envanteri</h3><input class="input" id="uq" placeholder="URL ara…" oninput="App.urlFilter()" style="width:220px"></div>
        <div id="urltbl">${App._urlTable(rows)}</div></div>`;
      App.data.urls=rows;
    },
    async operations(){
      const o=await api("/operations");App.stamp();
      $("content").innerHTML=`
       <div class="kpis mb4">
        <div class="kpi"><div class="k">Açık görev</div><div class="v">${o.open_tasks}</div></div>
        <div class="kpi ${o.priority_issue_count?'bad':''}"><div class="k">Öncelikli sorun</div><div class="v">${o.priority_issue_count}</div></div>
        <div class="kpi"><div class="k">Aktif crawler</div><div class="v">${o.active_crawls.length}</div></div>
        <div class="kpi"><div class="k">Aktif deney</div><div class="v">${o.active_experiments}</div></div>
        <div class="kpi"><div class="k">Bekleyen içerik</div><div class="v">${o.pending_content_count}</div></div>
        <div class="kpi good"><div class="k">Tamamlanan iş</div><div class="v">${o.completed_tasks}</div></div></div>
       <div class="grid cols-2 mb4">
        <div class="card"><div class="hd"><h3>Açık SEO görevleri</h3><button class="btn sm" onclick="App.go('execution')">Execution</button></div>
          ${o.open_tasks_list.length?o.open_tasks_list.map(t=>`<div class="flex between" style="padding:7px 0;border-bottom:1px solid var(--border-soft)"><div><span class="badge ${PRIO(t.priority)}">${PRIOL[PRIO(t.priority)]}</span> ${esc(t.title)}</div><span class="chip">${esc(t.status)}</span></div>`).join(""):empty("Görev yok")}</div>
        <div class="card"><div class="hd"><h3>Öncelikli sorunlar</h3><button class="btn sm" onclick="App.go('technical')">Technical</button></div>
          ${o.priority_issues.length?o.priority_issues.map(i=>`<div style="padding:6px 0;border-bottom:1px solid var(--border-soft)"><span class="badge error">${esc(i.issue)}</span> <span class="url">${esc(host(i.url))}</span></div>`).join(""):empty("Kritik sorun yok","✓")}</div></div>
       <div class="grid cols-2 mb4">
        <div class="card"><div class="hd"><h3>Aktif crawler</h3><button class="btn sm" onclick="App.go('crawl_manager')">Crawl Manager</button></div>
          ${o.active_crawls.length?o.active_crawls.map(j=>`<div class="flex between" style="padding:6px 0"><span class="chip">${esc(j.status)}</span><span>${j.done}/${j.total}</span></div>`).join(""):empty("Aktif tarama yok")}</div>
        <div class="card"><div class="hd"><h3>Bekleyen içerik</h3><button class="btn sm" onclick="App.go('content_library')">Content</button></div>
          ${o.pending_content.length?o.pending_content.map(c=>`<div class="flex between" style="padding:6px 0"><span>${esc(c.title)}</span><span class="chip">${esc(c.status)}</span></div>`).join(""):empty("Bekleyen içerik yok")}</div></div>
       <div class="card"><div class="hd"><h3>Son AI ajan çalışmaları</h3></div>
         ${o.agent_runs.length?`<table class="tbl"><tr><th>Ajan</th><th>Görev</th><th>Durum</th><th>Zaman</th></tr>
          ${o.agent_runs.map(r=>`<tr><td><span class="chip">${esc(r.agent_key)}</span></td><td class="muted">${esc((r.task||"").slice(0,48))}</td><td><span class="badge ${r.status==='done'?'ok':'warning'}">${esc(r.status)}</span></td><td class="muted">${(r.created_at||"").slice(11,19)}</td></tr>`).join("")}</table>`:empty("Çalışma yok")}</div>`;
    },
    async content_library(){
      App.actions(`<button class="btn primary" onclick="App.newDoc()">+ Yeni içerik</button>`);
      const docs=await api("/content-studio/docs");App.stamp();
      $("content").innerHTML=`<div class="card"><div class="hd"><h3>Content Library</h3><span class="sub">${docs.length} doküman</span></div>
       ${docs.length?`<table class="tbl"><tr><th>Başlık</th><th>Hedef kelime</th><th>Durum</th><th>SEO</th><th>v</th><th>Güncelleme</th></tr>
        ${docs.map(d=>`<tr class="clickable" onclick="App.openEditor('${d.id}')"><td><b>${esc(d.title)}</b></td><td class="muted">${esc(d.keyword||"—")}</td>
          <td><span class="chip">${esc(d.status)}</span></td><td>${Math.round(d.seo_score)}</td><td>${d.version}</td>
          <td class="muted">${(d.updated_at||"").slice(0,16).replace("T"," ")}</td></tr>`).join("")}</table>`
        :empty("İçerik yok",'“Yeni içerik” ile taslak oluştur; editörde yaz, SEO skoru ve AI asistanı ile geliştir.',"✎")}</div>`;
    },
    async content_studio(){
      const id=App.data.editorDoc;
      if(!id){await this.content_library();return;}
      const d=await api("/content-studio/docs/"+id);App.stamp();App.data.doc=d;
      App.actions(`<button class="btn" onclick="App.go('content_library')">← Library</button><button class="btn primary" onclick="App.saveDoc(this)">Kaydet</button>`);
      const seo=d.seo;
      $("content").innerHTML=`<div style="display:grid;grid-template-columns:1fr 320px;gap:14px">
        <div>
          <input class="input mb3" id="d-title" value="${esc(d.title)}" placeholder="Başlık">
          <div class="row mb3"><input class="input" id="d-kw" value="${esc(d.keyword||'')}" placeholder="hedef kelime" style="flex:1">
            <select class="input" id="d-status" style="width:150px">${["idea","brief","draft","in_review","approved","published","archived"].map(s=>`<option ${s===d.status?'selected':''}>${s}</option>`).join("")}</select></div>
          <textarea class="input" id="d-body" style="min-height:52vh;font-family:var(--mono);line-height:1.6" placeholder="# Başlık\n\nMarkdown içerik…">${esc(d.body||"")}</textarea>
          <div class="muted mt2" id="d-wc" style="font-size:11.5px">${seo.word_count} kelime · ${seo.headings} başlık</div>
        </div>
        <div>
          <div class="card mb3"><div class="hd"><h3>SEO Score</h3></div>
            <div class="gauge">${gauge(seo.score)}<div class="muted" style="font-size:11.5px">
              ${Object.entries(seo.components).map(([k,v])=>`<div>${k}: ${v}</div>`).join("")}</div></div></div>
          <div class="card mb3"><div class="hd"><h3>AI Asistan</h3><span class="sub">öneri, otomatik uygulanmaz</span></div>
            <div class="chips mb3">${["brief","outline","titles","intro","improve","meta","faq","coverage"].map(a=>`<button class="btn sm ghost" onclick="App.assist('${a}',this)">${a}</button>`).join("")}</div>
            <div id="assist-out" class="muted" style="font-size:12.5px;white-space:pre-wrap;max-height:200px;overflow:auto">Bir araç seç.</div></div>
          <div class="card mb3"><div class="hd"><h3>İç bağlantı önerileri</h3></div>
            ${d.internal_links.length?d.internal_links.map(l=>`<div class="url" style="padding:3px 0">${esc(host(l.url))} <span class="muted">(${l.relevance})</span></div>`).join(""):'<div class="muted" style="font-size:12px">Hedef kelime gir.</div>'}</div>
          <div class="card mb3"><div class="hd"><h3>Eksik konular</h3></div>
            ${d.missing_topics.length?d.missing_topics.map(m=>`<div style="padding:3px 0;font-size:12px">${esc(m.query)} <span class="muted">(${nf(m.impressions)})</span></div>`).join(""):'<div class="muted" style="font-size:12px">—</div>'}</div>
          <div class="card"><div class="hd"><h3>Versiyonlar</h3></div><div id="d-versions"></div></div>
        </div></div>`;
      this.loadVersions(id);
    },
    async crawl_manager(){
      App.actions(`<div class="row"><input class="input" id="clim" type="number" value="30" style="width:80px"><button class="btn primary" onclick="App.crawlStart(this)">Toplu tarama başlat</button></div>`);
      const jobs=await api("/crawl-manager/jobs");App.stamp();App.data.jobs=jobs;
      const running=jobs.some(j=>j.status==="running");
      $("content").innerHTML=`<div class="card"><div class="hd"><h3>Crawl Jobs</h3><span class="sub">${running?"bir iş çalışıyor":"hazır"}</span></div>
       ${jobs.length?`<table class="tbl"><tr><th>ID</th><th>Domain</th><th>Durum</th><th>İlerleme</th><th>Başarısız</th><th>İşlem</th></tr>
        ${jobs.map(j=>`<tr><td class="url">${j.id.slice(0,8)}</td><td>${esc(j.domain)}</td>
          <td><span class="badge ${j.status==='done'?'ok':j.status==='running'?'info':j.status==='canceled'?'error':'warning'}">${esc(j.status)}</span></td>
          <td><div class="track" style="width:120px"><div class="fill" style="width:${j.total?Math.round(100*j.done/j.total):0}%"></div></div> ${j.done}/${j.total}</td>
          <td>${j.failed}</td>
          <td>${j.status==='running'?`<button class="btn sm" onclick="App.crawlCtl('${j.id}','pause')">Duraklat</button> <button class="btn sm danger" onclick="App.crawlCtl('${j.id}','cancel')">İptal</button>`:j.status==='paused'?`<button class="btn sm" onclick="App.crawlResume('${j.id}')">Devam</button>`:''}</td></tr>`).join("")}</table>`
        :empty("Tarama işi yok",'Sitemap URL\'lerini kontrollü biçimde taramak için "Toplu tarama başlat".',"🕷")}</div>`;
      if(running)setTimeout(()=>{if(App.view==='crawl_manager')App.crawl_manager();},3000);
    },
    async crawl_compare(){
      const h=(await api("/site/crawl-history")).filter(r=>r.source==='crawl'||r.pages);App.stamp();
      $("content").innerHTML=`<div class="card mb4"><div class="hd"><h3>İki taramayı karşılaştır</h3></div>
        <div class="row"><select class="input" id="ra" style="width:auto">${h.map(r=>`<option value="${r.id}">${(r.started_at||"").slice(0,16)} · ${r.pages||r.sitemap_urls||0}</option>`).join("")}</select>
          <span>→</span><select class="input" id="rb" style="width:auto">${h.map(r=>`<option value="${r.id}">${(r.started_at||"").slice(0,16)} · ${r.pages||r.sitemap_urls||0}</option>`).join("")}</select>
          <button class="btn sm" onclick="App.crawlCompare()">Karşılaştır</button></div></div>
        <div id="ccmp">${h.length<2?empty("En az iki tarama gerekli","Crawl Manager'da birkaç tarama çalıştır."):''}</div>`;
    },
    async reports(){
      const r=await api("/crawl-manager/report");App.stamp();
      $("content").innerHTML=`
       <div class="kpis mb4">
        <div class="kpi"><div class="k">Toplam sayfa</div><div class="v">${r.total_pages}</div></div>
        <div class="kpi ${r.missing_title?'bad':''}"><div class="k">Title yok</div><div class="v">${r.missing_title}</div></div>
        <div class="kpi ${r.missing_meta?'warn':''}"><div class="k">Meta yok</div><div class="v">${r.missing_meta}</div></div>
        <div class="kpi ${r.missing_h1?'warn':''}"><div class="k">H1 yok</div><div class="v">${r.missing_h1}</div></div>
        <div class="kpi ${r.duplicate_title?'warn':''}"><div class="k">Duplicate title</div><div class="v">${r.duplicate_title}</div></div>
        <div class="kpi ${r.broken_links?'bad':''}"><div class="k">Kırık bağlantı</div><div class="v">${r.broken_links}</div></div>
        <div class="kpi"><div class="k">Redirect</div><div class="v">${r.redirects}</div></div>
        <div class="kpi ${r.image_alt_problems?'warn':''}"><div class="k">Görsel alt sorunu</div><div class="v">${r.image_alt_problems}</div></div></div>
       <div class="card"><div class="hd"><h3>Sorun dağılımı</h3><span class="sub">${r.pages_with_issues} sorunlu sayfa</span></div>
        ${Object.keys(r.issue_counts).length?`<table class="tbl">${Object.entries(r.issue_counts).map(([k,v])=>`<tr><td>${esc(k)}</td><td>${v} sayfa</td></tr>`).join("")}</table>`:empty("Sorun yok veya tarama yapılmadı","✓")}</div>`;
    },
    async agents(){
      const [defs,runs]=await Promise.all([api("/agents"),api("/agents/runs")]);App.stamp();
      const specialists=defs.filter(d=>d.key!=="master");
      $("content").innerHTML=`
       <div class="card mb4"><div class="hd"><h3>Master SEO Agent</h3><span class="sub">görevi uygun uzmana yönlendirir</span></div>
        <div class="row"><input class="input" id="mtask" placeholder="Örn: Teknik SEO sorunlarını önceliklendir" style="flex:1"><button class="btn primary" onclick="App.runMaster(this)">Çalıştır</button></div>
        <div id="mout" class="mt2"></div></div>
       <div class="card mb4"><div class="hd"><h3>Uzman ajanlar</h3><span class="sub">${specialists.length} ajan · sıralı çalışır (16 GB)</span></div>
        <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(280px,1fr))">
         ${specialists.map(a=>`<div class="taskcard" style="border-left-color:var(--accent)">
           <div class="flex between mb3"><b>${esc(a.name)}</b></div>
           <div class="muted" style="font-size:12px;min-height:34px">${esc(a.description)}</div>
           <div class="chips mt2">${a.tools.map(t=>`<span class="chip">${esc(t)}</span>`).join("")}</div>
           <div class="row mt2"><input class="input" id="t-${a.key}" placeholder="görev (boş=otomatik)" style="flex:1"><button class="btn sm" onclick="App.runAgent('${a.key}',this)">Çalıştır</button></div>
           <div id="o-${a.key}" class="muted mt2" style="font-size:12px"></div></div>`).join("")}</div></div>
       <div class="card"><div class="hd"><h3>Çalışma geçmişi</h3></div>
        ${runs.length?`<table class="tbl"><tr><th>Ajan</th><th>Görev</th><th>Durum</th><th>Süre</th><th>Token</th><th>Zaman</th></tr>
         ${runs.map(r=>`<tr><td><span class="chip">${esc(r.agent_key)}</span></td><td class="muted">${esc((r.task||"").slice(0,50))}</td>
           <td><span class="badge ${r.status==='done'?'ok':r.status==='error'?'error':'warning'}">${esc(r.status)}</span></td>
           <td>${r.duration_ms?Math.round(r.duration_ms)+" ms":"—"}</td><td>${r.tokens||"—"}</td><td class="muted">${(r.created_at||"").slice(11,19)}</td></tr>`).join("")}</table>`:empty("Çalışma yok","Bir ajan çalıştır.","✦")}</div>`;
    },
    async execution(){
      App.actions(`<div class="row"><button class="btn" onclick="App.fromStrategy(this)">Stratejiden görev üret</button><button class="btn primary" onclick="App.newTask()">+ Görev</button></div>`);
      const board=await api("/execution/board");App.stamp();App.data.board=board;
      const cols=[["backlog","Backlog"],["planned","Planned"],["in_progress","In Progress"],["review","Review"],["completed","Completed"],["rejected","Rejected"]];
      const total=Object.values(board).reduce((a,v)=>a+v.length,0);
      if(!total){$("content").innerHTML=`<div class="card">${empty("Görev yok",'“Stratejiden görev üret” ile önceliklendirilmiş görevleri Kanban’a aktar.',"◳")}</div>`;return;}
      $("content").innerHTML=`<div style="overflow-x:auto"><div style="display:flex;gap:12px;min-width:900px">
        ${cols.map(([k,label])=>`<div style="flex:1;min-width:150px">
          <div class="flex between mb3" style="padding:0 4px"><b style="font-size:12.5px">${label}</b><span class="chip">${board[k].length}</span></div>
          ${board[k].map(t=>App._taskCard(t,k)).join("")||'<div class="empty" style="padding:16px;font-size:12px">—</div>'}
        </div>`).join("")}</div></div>`;
    },
    async growth(){
      App.actions(`<div class="row"><input class="input" id="gf" placeholder="dosya.csv" style="width:130px"><input class="input" id="gs" type="date" style="width:140px"><input class="input" id="ge" type="date" style="width:140px"><button class="btn primary" onclick="App.growthImport(this)">Snapshot ekle</button></div>`);
      const [trend,tasks]=await Promise.all([api("/growth/trend"),api("/execution/tasks")]);App.stamp();App.data.ranges=trend.ranges||[];
      const done=tasks.filter(t=>t.status==='completed').length;
      if(!trend.has_data){$("content").innerHTML=`<div class="card">${empty("Tarih bazlı veri yok",trend.message,"📈")}</div>
        <div class="card mt2"><div class="hd"><h3>Snapshot nasıl eklenir</h3></div>
        <div class="muted" style="font-size:12.5px">Search Console'dan bir tarih aralığının sorgu CSV'sini <span class="mono">data/raw</span> içine koy, üstten dosya adı + başlangıç/bitiş tarihini gir ve "Snapshot ekle". İki ayrı dönem eklediğinde karşılaştırma açılır.</div></div>`;return;}
      const rngs=trend.ranges;
      $("content").innerHTML=`
       <div class="card mb4"><div class="hd"><h3>Organik tıklama (dönemler)</h3><span class="sub">${rngs.length} snapshot</span></div>
        ${bars(rngs.map(r=>({k:r.date_start,v:r.clicks})),"k","v")}</div>
       <div class="card mb4"><div class="hd"><h3>Dönem karşılaştırma</h3>
         <div class="row"><select class="input" id="cb" style="width:auto">${rngs.map(r=>`<option value="${r.date_start}">${r.date_start}</option>`).join("")}</select>
         <span>→</span><select class="input" id="ca" style="width:auto">${rngs.map((r,i)=>`<option value="${r.date_start}" ${i===rngs.length-1?'selected':''}>${r.date_start}</option>`).join("")}</select>
         <button class="btn sm" onclick="App.growthCompare()">Karşılaştır</button></div></div>
        <div id="cmp"></div></div>
       <div class="kpis"><div class="kpi good"><div class="k">Tamamlanan görev</div><div class="v">${done}</div></div></div>`;
      if(rngs.length>=2){document.getElementById("cb").value=rngs[0].date_start;App.growthCompare();}
    },
    async site(){
      App.actions(`<div class="row"><input class="input" id="sd" placeholder="orhankartopu.com" style="width:200px"><button class="btn primary" onclick="App.siteDiscover(this)">Keşfet (sitemap/robots)</button></div>`);
      const ov=await api("/site/overview");App.stamp();
      if(ov.crawled===0){$("content").innerHTML=`<div class="card">${empty("Tarama yok","Önce Site Crawler ile tara, sonra 'Keşfet' ile sitemap/robots analizini çalıştır.","🧭")}</div>`;return;}
      $("content").innerHTML=`
       <div class="kpis mb4">
        <div class="kpi"><div class="k">Taranan sayfa</div><div class="v">${ov.crawled}</div></div>
        <div class="kpi"><div class="k">Sitemap URL</div><div class="v">${ov.sitemap}</div></div>
        <div class="kpi ${ov.orphans.length?'warn':''}"><div class="k">Orphan sayfa</div><div class="v">${ov.orphans.length}</div></div>
        <div class="kpi"><div class="k">Redirect</div><div class="v">${ov.redirects.length}</div></div>
        <div class="kpi"><div class="k">Max derinlik</div><div class="v">${ov.max_depth}</div></div></div>
       <div class="grid cols-2 mb4">
        <div class="card"><div class="hd"><h3>Sitemap'te var, taranmadı</h3><span class="sub">${ov.in_sitemap_not_crawled.length}</span></div>
          ${ov.in_sitemap_not_crawled.length?`<div style="max-height:220px;overflow:auto">${ov.in_sitemap_not_crawled.map(u=>`<div class="url" style="padding:3px 0">${esc(host(u))}</div>`).join("")}</div>`:empty("Hepsi tarandı veya sitemap yok")}</div>
        <div class="card"><div class="hd"><h3>Tarandı, sitemap'te yok</h3><span class="sub">${ov.crawled_not_in_sitemap.length}</span></div>
          ${ov.crawled_not_in_sitemap.length?`<div style="max-height:220px;overflow:auto">${ov.crawled_not_in_sitemap.map(u=>`<div class="url" style="padding:3px 0">${esc(host(u))}</div>`).join("")}</div>`:empty("Uyumlu")}</div></div>
       <div class="grid cols-2">
        <div class="card"><div class="hd"><h3>Orphan sayfalar</h3><span class="sub">iç bağlantısı yok</span></div>
          ${ov.orphans.length?ov.orphans.map(u=>`<div class="url" style="padding:3px 0">${esc(host(u))}</div>`).join(""):empty("Orphan yok","✓")}</div>
        <div class="card"><div class="hd"><h3>Canonical uyumsuzluğu</h3></div>
          ${ov.canonical_mismatch.length?ov.canonical_mismatch.map(c=>`<div style="padding:4px 0" class="url">${esc(host(c.url))} → ${esc(host(c.canonical))}</div>`).join(""):empty("Uyumsuzluk yok","✓")}</div></div>`;
    },
    async architecture(){
      const a=await api("/site/architecture");App.stamp();
      $("content").innerHTML=`
       <div class="kpis mb4"><div class="kpi"><div class="k">Sayfa</div><div class="v">${a.page_count}</div></div>
        <div class="kpi"><div class="k">Seviye (derinlik)</div><div class="v">${a.levels.length}</div></div>
        <div class="kpi"><div class="k">İç bağlantı kenarı</div><div class="v">${nf(a.edges.length)}</div></div></div>
       ${a.levels.length?a.levels.map(l=>`<div class="card mb3"><div class="hd"><h3>Derinlik ${l.depth}</h3><span class="sub">${l.pages.length} sayfa</span></div>
         <div class="chips">${l.pages.map(p=>`<span class="chip" title="${esc(p.url)}">${esc(host(p.url).split('/').pop()||host(p.url))} · ${p.internal_links}🔗</span>`).join("")}</div></div>`).join("")
         :empty("Mimari verisi yok","Derinlik bilgisi için yeni bir tarama yap (eski taramalarda derinlik yok).","🗂")}`;
    },
    async crawl_history(){
      const h=await api("/site/crawl-history");App.stamp();
      $("content").innerHTML=`<div class="card"><div class="hd"><h3>Crawl History</h3><span class="sub">${h.length} kayıt</span></div>
       ${h.length?`<table class="tbl"><tr><th>Kaynak</th><th>Sayfa</th><th>Sitemap URL</th><th>Not</th><th>Tarih</th></tr>
        ${h.map(r=>`<tr><td><span class="chip">${esc(r.source)}</span></td><td>${r.pages||"—"}</td><td>${r.sitemap_urls||"—"}</td>
          <td class="muted">${esc(r.note||"")}</td><td class="muted">${(r.started_at||"").slice(0,16).replace("T"," ")}</td></tr>`).join("")}</table>`
        :empty("Kayıt yok","Site Crawler veya Site Intelligence çalıştır.","⏱")}</div>`;
    },
    async clusters(){
      App.actions(`<button class="btn primary" onclick="App.buildClusters(this)">Cluster oluştur</button>`);
      const cl=await api("/keywords/clusters");App.stamp();
      $("content").innerHTML=`<div class="kpis mb4"><div class="kpi"><div class="k">Cluster</div><div class="v">${cl.length}</div></div>
        <div class="kpi"><div class="k">Toplam sorgu</div><div class="v">${cl.reduce((a,c)=>a+c.size,0)}</div></div></div>
       ${cl.length?`<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(320px,1fr))">
        ${cl.map(c=>`<div class="card"><div class="flex between mb3"><b>${esc(c.label)}</b><span class="chip">${esc(c.intent)}</span></div>
         <div class="muted mb3" style="font-size:11.5px">${c.size} sorgu · ${nf(c.impressions)} gösterim</div>
         <table class="tbl"><tr><th>Sorgu</th><th>Gös</th><th>Konum</th><th>URL</th></tr>
          ${c.members.map(m=>`<tr><td>${esc(m.query)}</td><td>${nf(m.impressions)}</td><td>${m.position}</td><td class="url">${m.url?esc(host(m.url).split('/').pop()||'/'):'—'}</td></tr>`).join("")}</table></div>`).join("")}</div>`
        :empty("Cluster yok",'“Cluster oluştur” ile sorgular benzerlik + niyet + URL eşlemesine göre gruplanır.',"◎")}`;
    },
    async cannibalization(){
      const rows=await api("/keywords/cannibalization");App.stamp();
      $("content").innerHTML=`<div class="card"><div class="hd"><h3>Keyword Cannibalization</h3><span class="sub">aynı sorguya birden fazla URL</span></div>
       <div class="muted mb3" style="font-size:12.5px">Aynı sorgu için birden çok sayfanın eşleşmesi, sayfaların birbiriyle yarışması anlamına gelebilir. İçerik analizi eşleşmelerine dayanır.</div>
       ${rows.length?rows.map(r=>`<div class="taskcard medium mb3"><div class="flex between"><b>${esc(r.query)}</b><span class="badge warning">${r.urls.length} URL</span></div>
        <div class="mt2">${r.urls.map(u=>`<div class="url" style="padding:2px 0">${esc(host(u.url))} <span class="muted">(${u.overlap})</span></div>`).join("")}</div></div>`).join("")
        :empty("Cannibalization yok","Önce içerik analizi çalıştır (Content Intelligence).","✓")}</div>`;
    },
    async workflow(){
      App.actions(`<div class="row"><input class="input" id="wgoal" placeholder="Hedef: örn. teknik ve içerik fırsatlarını birlikte değerlendir" style="width:380px"><button class="btn primary" onclick="App.runWorkflow(this)">Çalıştır</button></div>`);
      const wfs=await api("/orchestration/workflows");App.stamp();
      $("content").innerHTML=`
       <div class="card mb4"><div class="hd"><h3>Multi-Agent Orchestration</h3><span class="sub">orkestratör alt görevlere ayırır, uzmanlar sıralı çalışır</span></div>
         <div class="muted" style="font-size:12.5px">Bir hedef gir; Master orkestratör görevi 3 alt göreve kadar böler, uygun uzman ajanlara sırayla dağıtır (16 GB), sonuçları birleştirir. Yerel 3B modelde birkaç dakika sürebilir.</div>
         <div id="wf-live" class="mt2"></div></div>
       <div class="card"><div class="hd"><h3>İş akışı geçmişi</h3></div>
        ${wfs.length?`<table class="tbl"><tr><th>Hedef</th><th>Durum</th><th>Adım</th><th>Zaman</th></tr>
         ${wfs.map(w=>`<tr class="clickable" onclick="App.wfDetail('${w.id}')"><td>${esc(w.goal)}</td>
           <td><span class="badge ${w.status==='done'?'ok':w.status==='error'?'error':'info'}">${esc(w.status)}</span></td>
           <td>${w.steps}</td><td class="muted">${(w.created_at||'').slice(11,19)}</td></tr>`).join("")}</table>`:empty("İş akışı yok","Bir hedef çalıştır.","⚙")}</div>`;
    },
    async monitoring(){
      const m=await api("/monitoring");App.stamp();const c=m.database.counts;
      $("content").innerHTML=`
       <div class="kpis mb4">
        <div class="kpi good"><div class="k">SEO servisi</div><div class="v">Aktif</div></div>
        <div class="kpi ${m.lacc_service.up?'good':'bad'}"><div class="k">Control Center</div><div class="v" style="font-size:18px">${m.lacc_service.up?'Aktif':'Kapalı'}</div></div>
        <div class="kpi ${m.ollama.up?'good':'bad'}"><div class="k">Ollama</div><div class="v" style="font-size:18px">${m.ollama.version||'—'}</div></div>
        <div class="kpi"><div class="k">Model yanıt (ort.)</div><div class="v" style="font-size:18px">${m.model_avg_response_ms?Math.round(m.model_avg_response_ms)+' ms':'—'}</div></div>
        <div class="kpi ${m.agent_errors?'warn':''}"><div class="k">Ajan hatası</div><div class="v">${m.agent_errors}</div></div>
        <div class="kpi"><div class="k">Aktif crawl</div><div class="v">${m.active_crawls}</div></div></div>
       <div class="grid cols-2 mb4">
        <div class="card"><div class="hd"><h3>Servisler</h3></div>
          <table class="tbl"><tr><td>SEO Analyzer</td><td><span class="badge ok">çalışıyor</span> ${esc(m.seo_service.target)}</td></tr>
            <tr><td>Local AI Control Center</td><td>${m.lacc_service.up?`<span class="badge ok">çalışıyor</span> ${m.lacc_service.ms} ms`:`<span class="badge error">kapalı</span> <span class="muted">${esc(m.lacc_service.url)}</span>`}</td></tr>
            <tr><td>Ollama</td><td>${m.ollama.up?`<span class="badge ok">${esc(m.ollama.version)}</span> · ${esc(m.ollama.model)}`:'<span class="badge error">erişilemiyor</span>'}</td></tr></table></div>
        <div class="card"><div class="hd"><h3>Sistem</h3></div>
          <table class="tbl"><tr><td>Veritabanı</td><td>${esc(m.database.path)} · ${m.database.size_kb} KB</td></tr>
            <tr><td>Disk (boş/toplam)</td><td>${m.disk.free_gb} / ${m.disk.total_gb} GB</td></tr>
            <tr><td>Bellek</td><td class="muted">${esc(m.memory)}</td></tr>
            <tr><td>Görev kuyruğu</td><td>${m.task_queue.in_progress} çalışıyor / ${m.task_queue.total} toplam</td></tr></table></div></div>
       <div class="card"><div class="hd"><h3>Veritabanı kayıtları</h3></div>
        <div class="kpis">${Object.entries(c).map(([k,v])=>`<div class="kpi"><div class="k">${esc(k)}</div><div class="v">${nf(v)}</div></div>`).join("")}</div></div>`;
    },
    async automation(){
      App.actions(`<button class="btn" onclick="App.runEnabled(this)">Etkin kuralları çalıştır</button>`);
      const [rules,runs]=await Promise.all([api("/automation/rules"),api("/automation/runs")]);App.stamp();
      $("content").innerHTML=`
       <div class="card mb4"><div class="hd"><h3>Otomasyon kuralları</h3><span class="sub">öneri üretir; kullanıcı onayı olmadan yayınlamaz</span></div>
        ${rules.map(r=>`<div class="flex between" style="padding:10px 0;border-bottom:1px solid var(--border-soft)">
          <div><b>${esc(r.name)}</b><div class="muted" style="font-size:11.5px">tetik: ${esc(r.trigger)} → ${esc(r.action)}</div></div>
          <div class="row"><span class="badge ${r.enabled?'ok':'neutral'}">${r.enabled?'etkin':'kapalı'}</span>
            <button class="btn sm ghost" onclick="App.toggleRule('${r.id}',${r.enabled?0:1})">${r.enabled?'Kapat':'Aç'}</button>
            <button class="btn sm" onclick="App.runRule('${r.id}')">Çalıştır</button></div></div>`).join("")}</div>
       <div class="card"><div class="hd"><h3>Otomasyon geçmişi</h3></div>
        ${runs.length?`<table class="tbl"><tr><th>Kural</th><th>Tetik</th><th>Üretilen</th><th>Detay</th><th>Zaman</th></tr>
         ${runs.map(r=>`<tr><td>${esc(r.rule_name)}</td><td><span class="chip">${esc(r.trigger)}</span></td><td>${r.created}</td>
           <td class="muted">${esc(r.detail||'')}</td><td class="muted">${(r.created_at||'').slice(11,19)}</td></tr>`).join("")}</table>`:empty("Çalışma yok","Bir kuralı çalıştır.","⚡")}</div>`;
    },
    async opportunities(){
      App.actions(`<button class="btn primary" onclick="App.oppScan(this)">Fırsatları tara</button>`);
      const ops=await api("/opportunities");App.stamp();
      const byType={};ops.forEach(o=>byType[o.type]=(byType[o.type]||0)+1);
      $("content").innerHTML=`
       <div class="card mb4"><div class="hd"><h3>Opportunity Inbox</h3><span class="sub">${ops.length} fırsat · deterministik skor</span></div>
         <div class="muted" style="font-size:12px">Skor kod tarafında hesaplanır (etki, trafik potansiyeli, konum, CTR açığı, efor); AI yalnızca yorum için. Detayda bileşenler görünür.</div></div>
       ${ops.length?ops.map(o=>`<div class="taskcard ${o.score>=70?'critical':o.score>=50?'high':o.score>=30?'medium':'low'} mb3">
         <div class="flex between"><div><span class="chip">${esc(o.type)}</span> <b>${esc(o.title)}</b></div>
           <div class="row"><span class="badge ${o.data_confidence==='high'?'ok':o.data_confidence==='medium'?'info':'neutral'}">veri: ${esc(o.data_confidence)}</span><span style="font-size:18px;font-weight:700;color:var(--accent)">${Math.round(o.score)}</span></div></div>
         <div class="muted mt2" style="font-size:11.5px">kaynak: ${esc(o.source)} · etki ${o.impact}/efor ${o.effort}${o.url?' · '+esc(host(o.url)):''}${o.keywords?' · '+esc(o.keywords):''}</div>
         <details class="mt2"><summary class="muted" style="font-size:11.5px">skor bileşenleri (deterministik)</summary>
           <div class="mono" style="font-size:11px;margin-top:4px">${Object.entries(o.evidence.components||{}).map(([k,v])=>`${k}: ${Math.round(v)}`).join(" · ")}</div></details>
         <div class="row mt2"><button class="btn sm" onclick="App.oppAct('${o.id}','create_task',this)">Görev oluştur</button>
           <button class="btn sm ghost" onclick="App.oppAct('${o.id}','create_brief',this)">Brief oluştur</button>
           <button class="btn sm danger" onclick="App.oppAct('${o.id}','dismiss',this)">Yoksay</button></div></div>`).join("")
         :empty("Fırsat yok",'"Fırsatları tara" ile teknik, keyword, içerik ve yamyamlaşma kaynaklarından fırsat üret.',"◎")}`;
    },
    async search(){
      App.actions(`<div class="row"><input class="input" id="gq" placeholder="Ekosistem genelinde ara…" style="width:320px" onkeydown="if(event.key==='Enter')App.doSearch()"><button class="btn primary" onclick="App.doSearch()">Ara</button></div>`);
      const hist=await api("/search/history").catch(()=>[]);App.stamp();
      $("content").innerHTML=`<div id="sr"><div class="card"><div class="muted">İki projede (SEO + Control Center bilgi tabanı) ara: görev, içerik, URL, keyword, workflow, doküman…</div>
        ${hist.length?`<div class="mt2 muted" style="font-size:12px">Son aramalar: ${hist.map(h=>`<span class="chip" style="cursor:pointer" onclick="document.getElementById('gq').value='${esc(h.query)}';App.doSearch()">${esc(h.query)}</span>`).join(" ")}</div>`:''}</div></div>`;
    },
    async cperf(){
      const [rows,refresh]=await Promise.all([api("/content-performance"),api("/content-performance/refresh")]);App.stamp();
      $("content").innerHTML=`
       <div class="card mb4"><div class="hd"><h3>Content Performance</h3><span class="sub">içerik ↔ Search Console</span></div>
        ${rows.length?`<table class="tbl"><tr><th>Doküman</th><th>URL</th><th>Tık</th><th>Gös</th><th>Konum</th><th>Eşleşme</th></tr>
         ${rows.map(r=>`<tr><td>${esc(r.title)}</td><td class="url">${esc(host(r.url||'')||'—')}</td>
           <td>${nf(r.performance.clicks)}</td><td>${nf(r.performance.impressions)}</td><td>${r.performance.position||'—'}</td>
           <td><span class="badge ${r.match_confidence==='high'?'ok':r.match_confidence==='none'?'neutral':'warning'}">${esc(r.match_confidence)}</span></td></tr>`).join("")}</table>`
         :empty("İçerik yok","Content Studio'da doküman oluştur.","✎")}</div>
       <div class="card"><div class="hd"><h3>Content Refresh Opportunities</h3></div>
        ${refresh.length?refresh.map(o=>`<div class="taskcard medium mb3"><div class="flex between"><b>${esc(o.title)}</b><span class="badge ${o.confidence==='high'?'ok':'neutral'}">veri: ${esc(o.confidence)}</span></div>
          <div class="muted mt2" style="font-size:12px">${esc(o.reason)}</div>
          <div class="muted mt2" style="font-size:11px">gözlem: gös ${nf(o.observed.impressions)} · konum ${o.observed.position||'—'} · CTR ${((o.observed.ctr||0)*100).toFixed(1)}%</div></div>`).join("")
         :empty("Güncelleme fırsatı yok","Sayfa bazlı Search Console verisi (page sütunu) olmadığında bu analiz sınırlıdır.","↻")}</div>`;
    },
    async rules(){
      const d=await api("/rules");const runs=await api("/rules/runs").catch(()=>[]);App.stamp();App.data.rulemeta=d;
      App.actions(`<button class="btn primary" onclick="App.newRule()">+ Kural</button>`);
      $("content").innerHTML=`
       <div class="card mb4"><div class="hd"><h3>Automation Rules</h3><span class="sub">Trigger → Condition → Action → Approval → Execution</span></div>
        ${d.rules.length?d.rules.map(r=>`<div class="taskcard ${r.enabled?'low':'medium'} mb3">
          <div class="flex between"><b>${esc(r.name)}</b>
            <div class="row"><span class="badge ${r.enabled?'ok':'neutral'}">${r.enabled?'etkin':'kapalı'}</span>
              <button class="btn sm ghost" onclick="App.ruleToggle('${r.id}',${r.enabled?0:1})">${r.enabled?'Kapat':'Aç'}</button>
              <button class="btn sm" onclick="App.ruleRun('${r.id}',true)">Simüle</button>
              <button class="btn sm danger" onclick="App.ruleDelete('${r.id}')">Sil</button></div></div>
          <div class="muted mt2" style="font-size:12px">tetik: <b>${esc(r.trigger)}</b> · koşul: ${r.conditions.map(c=>`${esc(c.field)} ${esc(c.op)} ${esc(c.value)}`).join(` ${r.logic} `)||'(yok)'} → aksiyon: <b>${esc(r.action)}</b>${r.requires_approval?' · onay gerekli':''}</div>
          <div class="muted mt2" style="font-size:11px">cooldown ${r.cooldown_sec}s · çalıştırma ${r.exec_count}${r.max_exec?'/'+r.max_exec:''} · loop koruması aktif</div></div>`).join("")
         :empty("Kural yok",'"+ Kural" ile tetik, koşul ve aksiyon tanımla.',"⚡")}</div>
       <div class="card"><div class="hd"><h3>Çalışma geçmişi</h3></div>
        ${runs.length?`<table class="tbl"><tr><th>Kural</th><th>Eşleşti</th><th>Durum</th><th>Üretilen</th><th>Detay</th><th>Zaman</th></tr>
         ${runs.map(r=>`<tr><td>${esc(r.rule_name)}</td><td>${r.matched?'✓':'—'}</td><td><span class="chip">${esc(r.status)}</span></td><td>${r.created}</td><td class="muted">${esc(r.detail||'')}</td><td class="muted">${(r.created_at||'').slice(11,19)}</td></tr>`).join("")}</table>`:empty("Çalışma yok")}</div>`;
    },
    async dataquality(){
      const q=await api("/data-quality");App.stamp();
      $("content").innerHTML=`
       <div class="card mb4"><div class="hd"><h3>Data Quality</h3><span class="sub">gerçek veri ↔ tahmin ayrımı</span></div>
        <table class="tbl"><tr><th>Kontrol</th><th>Durum</th><th>Ayrıntı</th></tr>
         ${q.checks.map(c=>`<tr><td>${esc(c.check)}</td><td><span class="badge ${c.status==='ok'||c.status==='high'?'ok':c.status==='warning'||c.status==='low'?'warning':c.status==='insufficient'?'neutral':'error'}">${esc(c.status)}</span></td><td class="muted">${esc(c.detail)}</td></tr>`).join("")}</table></div>
       <div class="card"><div class="hd"><h3>Veri katmanları</h3></div>
        <div class="kv" style="grid-template-columns:140px 1fr">
          <div class="k">Observed</div><div>${esc(q.data_layers.observed)}</div>
          <div class="k">Deterministic</div><div>${esc(q.data_layers.deterministic)}</div>
          <div class="k">AI Interpretation</div><div>${esc(q.data_layers.ai_interpretation)}</div></div>
        <div class="muted mt2" style="font-size:11.5px">Rapor sırası: Observed Data → Deterministic Analysis → AI Interpretation → Recommended Action</div></div>`;
    },
    async ecosystem(){
      const e=await api("/ecosystem");App.stamp();const m=e.monitoring;
      $("content").innerHTML=`
       <div class="kpis mb4">
        <div class="kpi good"><div class="k">SEO servisi</div><div class="v">Aktif</div></div>
        <div class="kpi ${m.lacc_service.up?'good':'bad'}"><div class="k">Control Center</div><div class="v" style="font-size:18px">${m.lacc_service.up?'Aktif':'Kapalı'}</div></div>
        <div class="kpi ${m.ollama.up?'good':'bad'}"><div class="k">Ollama</div><div class="v" style="font-size:18px">${m.ollama.version||'—'}</div></div>
        <div class="kpi ${e.review.total?'warn':''}"><div class="k">Bekleyen onay</div><div class="v">${e.review.total}</div></div>
        <div class="kpi ${e.notifications_unread?'warn':''}"><div class="k">Okunmamış bildirim</div><div class="v">${e.notifications_unread}</div></div>
        <div class="kpi"><div class="k">Aktif crawl</div><div class="v">${m.active_crawls}</div></div></div>
       <div class="card"><div class="hd"><h3>Activity Feed</h3><span class="sub">iki projeden olaylar</span></div>
        ${e.activity.length?`<table class="tbl"><tr><th>Sistem</th><th>Olay</th><th>Başlık</th><th>Durum</th><th>Zaman</th></tr>
         ${e.activity.map(a=>`<tr><td><span class="chip">${esc(a.system)}</span></td><td>${esc(a.event_type)}</td><td>${esc(a.title)}</td>
           <td>${a.status?`<span class="badge ${a.status==='done'?'ok':'warning'}">${esc(a.status)}</span>`:''}</td><td class="muted">${(a.created_at||'').slice(11,19)}</td></tr>`).join("")}</table>`
         :empty("Aktivite yok","Workflow/crawl/köprü çalıştıkça burada görünür.","◷")}</div>`;
    },
    async review(){
      const q=await api("/review/queue");App.stamp();
      $("content").innerHTML=`
       <div class="kpis mb4">
        <div class="kpi"><div class="k">Bekleyen</div><div class="v">${q.counts.total}</div></div>
        <div class="kpi"><div class="k">İçerik</div><div class="v">${q.counts.content}</div></div>
        <div class="kpi"><div class="k">Görev</div><div class="v">${q.counts.task}</div></div>
        <div class="kpi"><div class="k">Cross-project</div><div class="v">${q.counts.cross_task}</div></div></div>
       ${q.items.length?q.items.map(it=>`<div class="taskcard medium mb3">
         <div class="flex between"><div><span class="chip">${esc(it.type)}</span> <b>${esc(it.title)}</b></div>
           <span class="muted" style="font-size:11px">${esc(it.source)}${it.agent?' · '+esc(it.agent):''}</span></div>
         <div class="muted mt2" style="font-size:12px">${esc(it.detail)}${it.url?' · '+esc(host(it.url)):''}</div>
         <div class="muted mt2" style="font-size:11.5px">→ ${esc(it.proposed)}</div>
         <div class="row mt2"><button class="btn sm" onclick="App.reviewAct('${it.type}','${it.ref_id}','approve',this)">Onayla</button>
           <button class="btn sm danger" onclick="App.reviewAct('${it.type}','${it.ref_id}','reject',this)">Reddet</button>
           <button class="btn sm ghost" onclick="App.reviewAct('${it.type}','${it.ref_id}','defer',this)">Ertele</button></div></div>`).join("")
         :empty("Onay bekleyen yok","İçerik taslakları, önerilen görevler ve cross-project devirleri burada toplanır.","✓")}`;
    },
    async learning(){
      App.actions(`<button class="btn primary" onclick="App.runLearning(this)">Analiz et</button>`);
      const ls=await api("/learning");App.stamp();
      $("content").innerHTML=`<div class="card mb4"><div class="hd"><h3>SEO Strategy Learning</h3></div>
         <div class="muted" style="font-size:12.5px">Geçmiş deney, görev ve performans verisinden siteye özgü bulgular. <b>Korelasyon ≠ nedensellik</b>; yetersiz veri açıkça belirtilir.</div></div>
        ${ls.length?ls.map(l=>`<div class="taskcard ${l.confidence==='high'?'low':l.confidence==='medium'?'medium':'high'} mb3" style="border-left-color:${l.confidence==='high'?'var(--ok)':l.confidence==='medium'?'var(--info)':'var(--faint)'}">
          <div class="flex between"><b style="font-size:13px">${esc(l.finding)}</b><span class="badge ${l.confidence==='high'?'ok':l.confidence==='medium'?'info':'neutral'}">güven: ${esc(l.confidence)}</span></div>
          <div class="muted mt2" style="font-size:12px">kategori: ${esc(l.category)} · dayanak: ${esc(l.evidence)}</div></div>`).join("")
          :empty("Bulgu yok",'"Analiz et" ile geçmiş veriden öğrenilmiş bulgular üret.',"◎")}`;
    },
    async notifications(){
      App.actions(`<button class="btn ghost" onclick="App.readAll(this)">Tümünü okundu yap</button>`);
      const n=await api("/notifications");App.stamp();
      $("content").innerHTML=`<div class="card"><div class="hd"><h3>Notification Center</h3><span class="sub">${n.unread} okunmamış</span></div>
        ${n.items.length?n.items.map(x=>`<div class="flex between" style="padding:9px 0;border-bottom:1px solid var(--border-soft);${x.read?'opacity:.55':''}">
          <div><span class="badge ${x.priority==='high'||x.priority==='critical'?'error':x.kind==='service_down'?'warning':'neutral'}">${esc(x.kind)}</span>
            <b>${esc(x.title)}</b><div class="muted" style="font-size:11.5px">${esc(x.detail||'')} · ${esc(x.category||'')}</div></div>
          <div class="row">${x.read?'<span class="muted" style="font-size:11px">okundu</span>':`<button class="btn sm ghost" onclick="App.readNotif(${x.id})">Okundu</button>`}
            <span class="muted" style="font-size:11px">${(x.created_at||'').slice(11,19)}</span></div></div>`).join("")
          :empty("Bildirim yok","Workflow, crawl, köprü, servis olayları burada görünür.","🔔")}</div>`;
    },
    async bridge(){
      App.actions(`<div class="row"><input class="input" id="brsum" placeholder="Control Center'a devredilecek görev özeti" style="width:360px"><button class="btn primary" onclick="App.bridgeSend(this)">Devret</button></div>`);
      const tasks=await api("/bridge/tasks");App.stamp();
      $("content").innerHTML=`<div class="card mb4"><div class="hd"><h3>Cross-Project Bridge</h3><span class="sub">AI SEO Analyzer → Local AI Control Center</span></div>
         <div class="muted" style="font-size:12.5px">Görevi Control Center'ın yerel ajanına devreder, sonucu geri alır. Servis kapalıysa SEO çalışmaya devam eder (görev 'offline' kaydedilir).</div><div id="br-msg" class="mt2"></div></div>
        <div class="card"><div class="hd"><h3>Devir geçmişi</h3></div>
         ${tasks.length?`<table class="tbl"><tr><th>Özet</th><th>Tür</th><th>Durum</th><th>Sonuç</th><th>Zaman</th></tr>
          ${tasks.map(t=>`<tr><td>${esc((t.summary||'').slice(0,50))}</td><td><span class="chip">${esc(t.task_type)}</span></td>
            <td><span class="badge ${t.status==='done'?'ok':t.status==='offline'?'warning':t.status==='error'?'error':'info'}">${esc(t.status)}</span></td>
            <td class="muted">${esc((t.result||t.error||'').slice(0,50))}</td><td class="muted">${(t.created_at||'').slice(11,19)}</td></tr>`).join("")}</table>`
          :empty("Devir yok","Bir görevi Control Center'a devret.","⇄")}</div>`;
    },
    async settings(){
      const h=await api("/health");App.stamp();
      $("content").innerHTML=`<div class="card" style="max-width:560px"><div class="hd"><h3>Ayarlar</h3></div>
        <div class="kv"><div class="k">Hedef site</div><div><b>${esc(h.target)}</b></div>
          <div class="k">Servis</div><div>127.0.0.1 (yalnızca yerel)</div>
          <div class="k">Model</div><div>qwen2.5:3b · Ollama</div>
          <div class="k">Dış AI API</div><div><span class="badge ok">yok</span></div>
          <div class="k">Veri</div><div>SQLite (yerel), gerçek veri dışarı gitmez</div></div>
        <div class="muted mt2" style="font-size:11.5px">Model değişimi ve ajan yönetimi Local AI Control Center'dan yapılır.</div></div>`;
    },
    async wfcenter(){
      const f=App.data.wfFilter||"";
      App.actions(`<div class="row">
        ${["","active","waiting_approval","paused","completed","failed"].map(s=>`<button class="btn sm ${f===s?'primary':'ghost'}" onclick="App.wfFilter('${s}')">${({"":"Tümü",active:"Aktif",waiting_approval:"Onay bekleyen",paused:"Duraklatılmış",completed:"Tamamlanan",failed:"Hatalı"})[s]}</button>`).join("")}
        <button class="btn primary" onclick="App.wfNew()">+ Workflow</button></div>`);
      const d=await api("/workflows"+(f?("?state="+f):""));App.stamp();App.data.wfdefs=d.definitions;
      const c=d.counts;
      const label=s=>({content_growth:"İçerik Büyümesi",technical_seo:"Teknik SEO",autonomous_opportunity:"Otonom Fırsat",cross_project:"Projeler Arası"})[s]||s;
      $("content").innerHTML=`
       <div class="kpis mb4">
        <div class="kpi"><div class="k">Toplam</div><div class="v">${c.total}</div></div>
        <div class="kpi ${c.active?'good':''}"><div class="k">Aktif</div><div class="v">${c.active}</div></div>
        <div class="kpi ${c.waiting_approval?'warn':''}"><div class="k">Onay bekleyen</div><div class="v">${c.waiting_approval}</div></div>
        <div class="kpi ${c.paused?'warn':''}"><div class="k">Duraklatılmış</div><div class="v">${c.paused}</div></div>
        <div class="kpi"><div class="k">Tamamlanan</div><div class="v">${c.completed}</div></div>
        <div class="kpi ${c.failed?'bad':''}"><div class="k">Hatalı</div><div class="v">${c.failed}</div></div></div>
       <div class="card"><div class="hd"><h3>Workflow'lar</h3><span class="sub">açık durum makinesi · her geçiş doğrulanır ve kaydedilir</span></div>
        ${d.workflows.length?d.workflows.map(w=>`<div class="taskcard ${w.failure?'critical':w.paused?'medium':w.state==='completed'?'low':w.state==='cancelled'?'low':'high'} mb3" style="cursor:pointer" onclick="App.wfOpen('${w.id}')">
          <div class="flex between"><div><span class="chip">${esc(label(w.type))}</span> <b class="mono">${esc(w.id)}</b></div>
            <div class="row">${w.paused?'<span class="badge warning">duraklatıldı</span>':''}${w.failure?'<span class="badge error">hata</span>':''}<span class="badge ${w.state==='completed'?'ok':w.state==='cancelled'?'neutral':'info'}">${esc(w.state)}</span></div></div>
          <div class="muted mt2" style="font-size:11px">oluşturuldu ${(w.created_at||'').slice(0,19).replace('T',' ')} · güncellendi ${(w.updated_at||'').slice(11,19)}${w.failure?' · '+esc(w.failure):''}</div></div>`).join("")
         :empty("Workflow yok",'"+ Workflow" ile içerik büyümesi, teknik SEO, otonom fırsat veya projeler arası bir iş akışı başlat.',"⇄")}</div>`;
    },
    async health(){
      const [eco,wf,au,bk,hf]=await Promise.all([api("/ecosystem").catch(()=>null),api("/workflows").catch(()=>({counts:{}})),
        api("/audit?limit=1").catch(()=>({summary:{}})),api("/backups").catch(()=>({backups:[]})),api("/health/full").catch(()=>null)]);
      App.stamp();
      const m=eco?eco.monitoring:null;const c=wf.counts||{};const lastbk=(bk.backups||[])[0];
      const NM='<span class="badge neutral">Ölçülmedi</span>';
      // Dalga 1 tam denetim (yeşil-kırmızı tek ekran): DB integrity, veri tazeliği, Ollama, LACC, disk, LAN…
      const diag=hf?hf.diagnosis:null, checks=(hf&&hf.checks)||[];
      const BC=s=>({pass:'ok',warning:'warning',fail:'error'}[s]||'neutral');
      const BL=s=>({pass:'OK',warning:'uyarı',fail:'HATA'}[s]||'—');
      const sysCard=hf?`
       <div class="card mb4"><div class="hd"><h3>Sistem Sağlığı</h3><span class="sub">${esc((diag&&diag.summary)||'tam denetim')}</span></div>
        <div class="kpis mb3">
          <div class="kpi good"><div class="k">Geçti</div><div class="v">${(diag&&diag.passed)||0}</div></div>
          <div class="kpi warn"><div class="k">Uyarı</div><div class="v">${(diag&&diag.warnings)||0}</div></div>
          <div class="kpi ${(diag&&diag.failed)?'bad':''}"><div class="k">Hata</div><div class="v">${(diag&&diag.failed)||0}</div></div>
        </div>
        <table class="tbl"><tr><th>Kontrol</th><th>Sonuç</th><th>Durum</th></tr>
         ${checks.map(ch=>`<tr><td>${esc(ch.id)}</td><td class="dim" style="font-size:11.5px">${esc(ch.result||'')}</td><td><span class="badge ${BC(ch.status)}">${BL(ch.status)}</span></td></tr>`).join('')}</table></div>`:'';
      $("content").innerHTML=sysCard+`
       <div class="card mb4"><div class="hd"><h3>Servis Sağlığı</h3><span class="sub">ölçülen değerler</span></div>
        <div class="kv" style="grid-template-columns:200px 1fr">
          <div class="k">SEO servisi</div><div><span class="badge ok">aktif</span> 127.0.0.1:8100</div>
          <div class="k">Control Center (LACC)</div><div>${m?(m.lacc_service.up?'<span class="badge ok">aktif</span>':'<span class="badge error">kapalı</span>'):NM}</div>
          <div class="k">Ollama (yerel model)</div><div>${m?(m.ollama.up?'<span class="badge ok">aktif</span> '+esc(m.ollama.version||''):'<span class="badge error">kapalı</span>'):NM}</div>
          <div class="k">Aktif crawl</div><div>${m?m.active_crawls:NM}</div></div></div>
       <div class="card mb4"><div class="hd"><h3>Workflow Durumu</h3></div>
        <div class="kv" style="grid-template-columns:200px 1fr">
          <div class="k">Toplam / Aktif</div><div>${c.total||0} / ${c.active||0}</div>
          <div class="k">Onay bekleyen</div><div>${c.waiting_approval||0}</div>
          <div class="k">Hatalı / Duraklatılmış</div><div>${c.failed||0} / ${c.paused||0}</div></div></div>
       <div class="card mb4"><div class="hd"><h3>Yedekleme</h3></div>
        <div class="kv" style="grid-template-columns:200px 1fr">
          <div class="k">Son yedek</div><div>${lastbk?((lastbk.created_at||'').slice(0,19).replace('T',' ')+' · '+'<span class="badge '+(lastbk.status==='ok'?'ok':'warning')+'">'+esc(lastbk.status)+'</span>'):'<span class="badge neutral">yedek yok</span>'}</div>
          <div class="k">Toplam yedek</div><div>${(bk.backups||[]).length}</div></div>
        <div class="row mt2"><button class="btn sm primary" onclick="App.bkCreate(this)">Şimdi yedekle</button><button class="btn sm ghost" onclick="App.go('backups')">Yedekleri yönet</button></div></div>
       <div class="card"><div class="hd"><h3>Denetim İzi</h3></div>
        <div class="kv" style="grid-template-columns:200px 1fr">
          <div class="k">Toplam kayıt</div><div>${(au.summary||{}).total||0}</div>
          <div class="k">Katman ayrımı</div><div class="muted" style="font-size:11.5px">${esc((au.summary||{}).layer_separation||'Observed → Deterministic → AI → Decision → Execution → Result → Learning')}</div></div>
        <div class="row mt2"><button class="btn sm ghost" onclick="App.go('audit')">Denetim izini aç</button></div>
        <div class="muted mt2" style="font-size:11px">Ölçülemeyen değerler "Ölçülmedi" olarak işaretlenir; tahmin edilmez.</div></div>`;
    },
    async backups(){
      App.actions(`<button class="btn primary" onclick="App.bkCreate(this)">+ Yedek al</button>`);
      const d=await api("/backups");App.stamp();
      $("content").innerHTML=`
       <div class="card mb4"><div class="hd"><h3>Yedekleme & Kurtarma</h3><span class="sub">her iki SQLite veritabanı · bütünlük kontrollü</span></div>
        <div class="muted" style="font-size:11.5px">Yedekler SQLite online backup API ile tutarlı alınır ve PRAGMA integrity_check'ten geçirilir. Otomatik geri yükleme yapılmaz; geri yükleme öncesi mevcut DB güvenlik kopyası alınır.</div></div>
       <div class="card">
        ${d.backups.length?d.backups.map(b=>`<div class="taskcard ${b.status==='ok'?'low':'critical'} mb3">
          <div class="flex between"><div><b class="mono">#${esc(String(b.id||'').slice(0,8))}</b> <span class="muted">${(b.created_at||'').slice(0,19).replace('T',' ')}</span></div>
            <span class="badge ${b.status==='ok'?'ok':'error'}">${esc(b.status)}</span></div>
          <div class="muted mt2" style="font-size:11.5px">${(b.files||[]).map(f=>`${esc(f.label)} (${f.bytes?Math.round(f.bytes/1024)+' KB':'—'}) <span class="badge ${f.integrity==='ok'?'ok':'error'}">${esc(f.integrity||f.error||'?')}</span>`).join(" · ")}${b.note?' · '+esc(b.note):''}</div>
          <div class="row mt2"><button class="btn sm ghost" onclick="App.bkVerify('${esc(b.id)}',this)">Doğrula</button>
            ${(b.files||[]).filter(f=>f.integrity==='ok').map(f=>`<button class="btn sm danger" onclick="App.bkRestore('${esc(b.id)}','${esc(f.label)}',this)">${esc(f.label)} geri yükle</button>`).join("")}</div></div>`).join("")
         :empty("Yedek yok",'"+ Yedek al" ile ilk yedeği oluştur.',"⇆")}</div>`;
    },
    async audit(){
      const cat=App.data.auditCat||"";
      const d=await api("/audit?limit=200"+(cat?("&category="+cat):""));App.stamp();
      const names={observed:"Gözlem",deterministic:"Deterministik",ai:"AI Yorumu",user_decision:"Kullanıcı Kararı",execution:"Uygulama",result:"Sonuç",learning:"Öğrenme",system:"Sistem"};
      App.actions(`<div class="row"><button class="btn sm ${cat===''?'primary':'ghost'}" onclick="App.auditFilter('')">Tümü</button>
        ${d.categories.map(c=>`<button class="btn sm ${cat===c?'primary':'ghost'}" onclick="App.auditFilter('${c}')">${names[c]||c}</button>`).join("")}</div>`);
      const by=d.summary.by_category||{};
      $("content").innerHTML=`
       <div class="card mb4"><div class="hd"><h3>Denetim İzi</h3><span class="sub">birleşik, değiştirilemez kayıt · katmanlar ayrı</span></div>
        <div class="muted" style="font-size:11.5px">${esc(d.summary.layer_separation||'')}</div>
        <div class="row mt2" style="flex-wrap:wrap;gap:6px">${Object.entries(by).map(([k,v])=>`<span class="chip">${names[k]||k}: ${v}</span>`).join("")}</div></div>
       <div class="card">
        ${d.entries.length?`<table class="tbl"><tr><th>Zaman</th><th>Katman</th><th>Eylem</th><th>Nesne</th><th>Aktör</th><th>Detay</th></tr>
         ${d.entries.map(e=>`<tr><td class="muted">${(e.created_at||'').slice(5,19).replace('T',' ')}</td>
           <td><span class="badge ${e.category==='ai'?'info':e.category==='user_decision'?'warning':e.category==='result'||e.category==='learning'?'ok':'neutral'}">${names[e.category]||e.category}</span></td>
           <td class="mono" style="font-size:11px">${esc(e.action)}</td><td class="muted" style="font-size:11px">${esc(e.ref_type||'')}${e.ref_id?(' '+esc(e.ref_id)):''}</td>
           <td class="muted">${esc(e.actor||'')}</td><td class="muted" style="font-size:11px">${esc(e.detail||'')}</td></tr>`).join("")}</table>`
         :empty("Kayıt yok","İşlemler yapıldıkça denetim izi burada birikir.","▦")}</div>`;
    },
    async growthval(){
      const d=await api("/growth-validation");App.stamp();const x=d.dashboard;const run=d.active_run;
      App.actions(run?`<span class="badge info">Dönem: ${run.start_date} → ${run.end_date} (${esc(run.status)})</span> <button class="btn sm ghost" onclick="App.gvWeekly()">Haftalık rapor</button> <button class="btn sm" onclick="App.gvExtend('${run.id}')">+30 gün</button>`:`<button class="btn primary" onclick="App.gvStart()">30-Günlük doğrulamayı başlat</button>`);
      const a=x.ecosystem_activity, s=x.seo_outcomes, oq=x.opportunity_quality, aq=x.ai_quality, ex=x.experiments, dq=x.data_quality;
      const U=v=>v==='unknown'||v==null?'<span class="badge neutral">bilinmiyor</span>':nf(v);
      $("content").innerHTML=`
       <div class="card mb4" style="border-color:var(--accent)"><div class="muted" style="font-size:11.5px">⚖ ${esc(x.honesty)}</div></div>
       <div class="card mb4"><div class="hd"><h3>Ekosistem Aktivitesi</h3></div>
        <div class="kpis">
         <div class="kpi"><div class="k">Fırsat bulundu</div><div class="v">${a.opportunities_discovered}</div></div>
         <div class="kpi"><div class="k">Kabul</div><div class="v">${a.opportunities_accepted}</div></div>
         <div class="kpi"><div class="k">Görev tamam</div><div class="v">${a.tasks_completed}/${a.tasks_created}</div></div>
         <div class="kpi"><div class="k">Deney</div><div class="v">${a.experiments}</div></div>
         <div class="kpi"><div class="k">Aktif workflow</div><div class="v">${a.active_workflows}</div></div>
         <div class="kpi"><div class="k">Otomasyon</div><div class="v">${a.automation_executions}</div></div></div></div>
       <div class="card mb4"><div class="hd"><h3>SEO Sonuçları</h3><span class="sub">ölçülen · bilinmeyen 0 değildir</span></div>
        <div class="kv" style="grid-template-columns:200px 1fr">
         <div class="k">Tık (taban → son)</div><div>${U(s.baseline_clicks)} → ${U(s.latest_clicks)}${s.clicks_change!=null?` (${s.clicks_change>=0?'+':''}${s.clicks_change})`:''}</div>
         <div class="k">Gösterim (taban → son)</div><div>${U(s.baseline_impressions)} → ${U(s.latest_impressions)}${s.impressions_change!=null?` (${s.impressions_change>=0?'+':''}${s.impressions_change})`:''}</div>
         <div class="k">Ölçülen URL</div><div>${U(s.urls_measured)}</div></div>
        ${s.note?`<div class="muted mt2" style="font-size:11.5px">⚠ ${esc(s.note)}</div>`:''}</div>
       <div class="grid2">
        <div class="card"><div class="hd"><h3>Fırsat Kalitesi</h3></div>
         <div class="kv" style="grid-template-columns:150px 1fr"><div class="k">Örneklem</div><div>${oq.sample_size} (ölçülen ${oq.measured})</div>
          <div class="k">Veri güveni</div><div><span class="badge ${oq.data_confidence==='high'?'ok':oq.data_confidence==='medium'?'info':'neutral'}">${esc(oq.data_confidence)}</span></div>
          <div class="k">Kabul oranı</div><div>${oq.acceptance_rate!=null?(oq.acceptance_rate*100).toFixed(0)+'%':'—'}</div></div></div>
        <div class="card"><div class="hd"><h3>AI Kalitesi</h3></div>
         <div class="kv" style="grid-template-columns:150px 1fr"><div class="k">Toplam öneri</div><div>${aq.total}</div>
          <div class="k">Faydalı oranı</div><div>${aq.helpful_rate!=null?(aq.helpful_rate*100).toFixed(0)+'%':'—'}</div>
          <div class="k">Olumlu sonuç</div><div>${aq.positive_outcome_rate!=null?(aq.positive_outcome_rate*100).toFixed(0)+'%':'<span class="muted">ölçülmedi</span>'}</div></div>
         <div class="muted mt2" style="font-size:11px">${esc(aq.note)}</div></div>
        <div class="card"><div class="hd"><h3>Deneyler</h3></div>
         <div class="row" style="gap:14px"><span>Aktif: <b>${ex.active}</b></span><span style="color:var(--accent)">Olumlu: <b>${ex.positive_signals}</b></span><span style="color:var(--error)">Olumsuz: <b>${ex.negative_signals}</b></span><span class="muted">Belirsiz: <b>${ex.inconclusive}</b></span></div></div>
        <div class="card"><div class="hd"><h3>Veri Kalitesi</h3></div>
         <div class="kv" style="grid-template-columns:170px 1fr"><div class="k">SC satır</div><div>${dq.search_console_rows}</div>
          <div class="k">URL-seviye satır</div><div>${dq.url_level_rows||'<span class="badge neutral">yok</span>'}</div>
          <div class="k">Eşleşme güveni</div><div><span class="badge ${dq.matching_confidence==='high'?'ok':'warning'}">${esc(dq.matching_confidence)}</span></div>
          <div class="k">Atıf</div><div>${dq.unreliable_attribution?'<span class="badge warning">sınırlı</span>':'<span class="badge ok">güvenilir</span>'}</div></div></div>
       </div>`;
    },
    async explab(){
      const f=App.data.explabF||"";const d=await api("/experiment-lab"+(f?("?status="+f):""));App.stamp();App.data.explabMeta=d;
      App.actions(`<button class="btn primary" onclick="App.explabNew()">+ Deney</button>`);
      const s=d.summary;const names={planned:"Planlandı",approved:"Onaylı",implemented:"Uygulandı",measuring:"Ölçülüyor",completed:"Tamam",inconclusive:"Belirsiz",reverted:"Geri alındı",cancelled:"İptal"};
      $("content").innerHTML=`
       <div class="kpis mb4">
        <div class="kpi ${s.active?'good':''}"><div class="k">Aktif</div><div class="v">${s.active}</div></div>
        <div class="kpi"><div class="k">Olumlu sinyal</div><div class="v" style="color:var(--accent)">${s.positive_signals}</div></div>
        <div class="kpi"><div class="k">Olumsuz</div><div class="v" style="color:var(--error)">${s.negative_signals}</div></div>
        <div class="kpi"><div class="k">Belirsiz</div><div class="v">${s.inconclusive}</div></div></div>
       <div class="card"><div class="hd"><h3>Deney Lab</h3><span class="sub">taslak üretimi ≠ uygulandı · ölçüm yetersizse belirsiz</span></div>
        ${d.experiments.length?d.experiments.map(e=>`<div class="taskcard ${e.verdict==='success'?'low':e.verdict==='fail'?'critical':'medium'} mb3" style="cursor:pointer" onclick="App.explabOpen('${e.id}')">
          <div class="flex between"><div><span class="chip">${esc(e.change_type||'')}</span> <b>${esc(e.name||e.url)}</b></div>
            <div class="row"><span class="badge ${e.data_quality==='high'?'ok':e.data_quality==='none'?'neutral':'warning'}">veri: ${esc(e.data_quality||'?')}</span><span class="badge ${e.status==='completed'?'ok':e.status==='inconclusive'?'neutral':'info'}">${names[e.status]||e.status}</span></div></div>
          <div class="muted mt2" style="font-size:11.5px">${esc(host(e.url||''))}${e.verdict?' · sonuç: '+esc(e.verdict):''}${e.confidence?' · güven: '+esc(e.confidence):''}</div></div>`).join("")
         :empty("Deney yok",'"+ Deney" ile başlık/meta/içerik deneyi planla.',"🧪")}</div>`;
    },
    async oppoutcomes(){
      const d=await api("/opportunity-outcomes");App.stamp();const c=d.calibration;
      $("content").innerHTML=`
       <div class="card mb4"><div class="hd"><h3>Fırsat Sonuç Takibi & Kalibrasyon</h3><span class="sub">deterministik skor korunur · otomatik değişmez</span></div>
        <div class="kv" style="grid-template-columns:200px 1fr">
         <div class="k">Örneklem</div><div>${c.sample_size} fırsat</div>
         <div class="k">Ölçülen sonuç</div><div>${c.measured_outcomes} · eksik ${c.missing_outcomes}</div>
         <div class="k">Veri güveni</div><div><span class="badge ${c.data_confidence==='high'?'ok':c.data_confidence==='medium'?'info':'neutral'}">${esc(c.data_confidence)}</span></div>
         <div class="k">Kabul oranı</div><div>${c.acceptance.acceptance_rate!=null?(c.acceptance.acceptance_rate*100).toFixed(0)+'%':'—'} (${c.acceptance.accepted}/${c.acceptance.total})</div></div>
        <div class="mt2">${c.recommendations.map(r=>`<div class="ai-item" style="font-size:12px">${r.requires_approval?'<span class="badge warning">onay gerekir</span> ':''}${esc(r.text)} <span class="muted">(${esc(r.evidence)})</span></div>`).join("")}</div>
        <div class="muted mt2" style="font-size:11px">${esc(c.note)}</div></div>
       <div class="card mb4"><div class="hd"><h3>Skor Aralığı × Sonuç</h3></div>
        <table class="tbl"><tr><th>Aralık</th><th>Adet</th><th>Kabul</th><th>Ölçülen</th><th>Olumlu</th><th>Olumsuz</th></tr>
         ${Object.entries(c.score_distribution).map(([k,v])=>`<tr><td><b>${esc(k)}</b></td><td>${v.count}</td><td>${v.accepted}</td><td>${v.measured}</td><td style="color:var(--accent)">${v.positive}</td><td style="color:var(--error)">${v.negative}</td></tr>`).join("")||'<tr><td colspan=6 class="muted">Veri yok</td></tr>'}</table></div>
       <div class="card"><div class="hd"><h3>Sonuçlar</h3></div>
        ${d.outcomes.length?`<table class="tbl"><tr><th>Skor</th><th>Tür</th><th>Karar</th><th>Uygulandı</th><th>Sonuç</th><th>Güven</th></tr>
         ${d.outcomes.slice(0,30).map(o=>`<tr><td><b>${Math.round(o.original_score)}</b></td><td>${esc(o.type)}</td><td><span class="chip">${esc(o.user_decision)}</span></td><td>${o.implementation_verified?'✓':'—'}</td>
          <td><span class="badge ${o.outcome==='positive'?'ok':o.outcome==='negative'?'error':'neutral'}">${esc(o.outcome)}</span></td><td class="muted">${esc(o.outcome_confidence)}</td></tr>`).join("")}</table>`:empty("Sonuç yok")}</div>`;
    },
    async aiquality(){
      const d=await api("/ai-quality");App.stamp();const o=d.summary.overall;
      $("content").innerHTML=`
       <div class="kpis mb4">
        <div class="kpi"><div class="k">Toplam öneri</div><div class="v">${o.total}</div></div>
        <div class="kpi"><div class="k">Faydalı oranı</div><div class="v">${o.helpful_rate!=null?(o.helpful_rate*100).toFixed(0)+'%':'—'}</div></div>
        <div class="kpi"><div class="k">Uygulandı</div><div class="v">${o.executed}</div></div>
        <div class="kpi"><div class="k">Olumlu sonuç</div><div class="v">${o.positive_outcome_rate!=null?(o.positive_outcome_rate*100).toFixed(0)+'%':'—'}</div></div></div>
       <div class="card mb4" style="border-color:var(--accent)"><div class="muted" style="font-size:11.5px">⚖ ${esc(o.note)}</div></div>
       <div class="card mb4"><div class="hd"><h3>Geri Bildirim Dağılımı</h3></div>
        <div class="row" style="flex-wrap:wrap;gap:6px">${Object.entries(o.feedback_breakdown).map(([k,v])=>`<span class="chip">${esc(k)}: ${v}</span>`).join("")}</div></div>
       <div class="card"><div class="hd"><h3>Ajan Performansı</h3></div>
        <table class="tbl"><tr><th>Ajan</th><th>Öneri</th><th>Faydalı %</th><th>Kabul %</th><th>Olumlu sonuç %</th></tr>
         ${Object.entries(d.summary.by_agent).map(([a,m])=>`<tr><td><b>${esc(a)}</b></td><td>${m.total}</td><td>${m.helpful_rate!=null?(m.helpful_rate*100).toFixed(0):'—'}</td><td>${m.acceptance_rate!=null?(m.acceptance_rate*100).toFixed(0):'—'}</td><td>${m.positive_outcome_rate!=null?(m.positive_outcome_rate*100).toFixed(0):'—'}</td></tr>`).join("")||'<tr><td colspan=5 class="muted">Henüz öneri kaydı yok</td></tr>'}</table></div>
       <div class="card mt4"><div class="hd"><h3>Son Öneriler</h3></div>
        ${d.recommendations.length?d.recommendations.slice(0,20).map(r=>`<div class="taskcard low mb3"><div class="flex between"><b>${esc(r.agent)} · ${esc(r.task_type)}</b>${r.feedback?`<span class="badge ${['helpful','partially_helpful'].includes(r.feedback)?'ok':'warning'}">${esc(r.feedback)}</span>`:'<span class="badge neutral">bekliyor</span>'}</div>
          <div class="muted mt2" style="font-size:12px">${esc((r.recommendation||'').slice(0,160))}</div>
          <div class="row mt2">${['helpful','partially_helpful','incorrect','unsupported','too_generic'].map(f=>`<button class="btn sm ghost" onclick="App.aiqFb('${r.id}','${f}')">${f}</button>`).join("")}</div></div>`).join(""):empty("Öneri kaydı yok","Ekosistem AI önerileri burada izlenir; geri bildirim ile kalite ölçülür.","◈")}</div>`;
    },
    async modeleval(){
      const d=await api("/model-eval");App.stamp();
      App.actions(`<button class="btn primary" onclick="App.modelEvalRun(this)">Değerlendirmeyi çalıştır</button>`);
      $("content").innerHTML=`
       <div class="card mb4"><div class="hd"><h3>Yerel Model Değerlendirme</h3><span class="sub">yalnızca yerel Ollama · deterministik notlama</span></div>
        <div class="kv" style="grid-template-columns:200px 1fr"><div class="k">Toplam test</div><div>${d.total}</div>
         <div class="k">Geçen</div><div>${d.passed} ${d.pass_rate!=null?`(${(d.pass_rate*100).toFixed(0)}%)`:''}</div></div>
        <div class="row mt2" style="flex-wrap:wrap;gap:6px">${Object.entries(d.by_suite).map(([k,v])=>`<span class="chip">${esc(k)}: ${v.passed}/${v.total}</span>`).join("")}</div>
        <div class="muted mt2" style="font-size:11px">Tek değerlendirmeyle model otomatik değiştirilmez.</div></div>
       <div class="card"><div class="hd"><h3>Son Testler</h3></div>
        ${d.recent.length?`<table class="tbl"><tr><th>Suite</th><th>Test</th><th>Sonuç</th><th>Hata türü</th><th>Süre</th></tr>
         ${d.recent.map(r=>`<tr><td>${esc(r.suite)}</td><td class="muted">${esc(r.test_case)}</td><td><span class="badge ${r.passed?'ok':'error'}">${r.passed?'geçti':'kaldı'}</span></td><td class="muted">${esc(r.error_category||'—')}</td><td class="muted">${r.duration_ms?r.duration_ms+'ms':'—'}</td></tr>`).join("")}</table>`:empty("Test yok",'"Değerlendirmeyi çalıştır" ile yerel modeli test et (Ollama gerekir).',"◉")}</div>`;
    },
    async contentintel(){
      const d=await api("/content-intelligence");App.stamp();
      const names={losing_traffic:"Trafik kaybı",declining_rankings:"Sıralama düşüşü",impressions_no_clicks:"Gösterim var tık yok",should_expand:"Genişlet",competing_url:"Rakip URL",should_consolidate:"Birleştir",leave_unchanged:"Dokunma"};
      $("content").innerHTML=`
       <div class="card mb4"><div class="hd"><h3>İçerik Performans Zekâsı</h3><span class="sub">deterministik sınıflama · otomatik yazım/yayın yok</span></div>
        <div class="row" style="flex-wrap:wrap;gap:6px">${Object.entries(d.counts).map(([k,v])=>`<span class="chip">${names[k]||k}: ${v}</span>`).join("")}</div>
        <div class="muted mt2" style="font-size:11px">${esc(d.note)}</div></div>
       <div class="card">${d.items.length?d.items.map(it=>`<div class="taskcard ${it.classification==='leave_unchanged'?'low':it.expected_impact>=4?'critical':'medium'} mb3">
         <div class="flex between"><div><span class="chip">${names[it.classification]||it.classification}</span> <b>${esc(it.title)}</b></div>
           <div class="row"><span class="badge ${it.confidence==='high'?'ok':it.confidence==='none'?'neutral':'warning'}">veri: ${esc(it.confidence)}</span><span class="muted">etki ${it.expected_impact}/efor ${it.effort}</span></div></div>
         <div class="muted mt2" style="font-size:12px">${esc(it.reason)}</div>
         <div class="muted mt2" style="font-size:11px">gözlem: gös ${nf(it.evidence.impressions)} · tık ${nf(it.evidence.clicks)} · konum ${it.evidence.position||'—'} · kaynak: ${esc(it.data_source)} (${esc(it.date_range)})</div>
         <div class="mt2" style="font-size:12px">→ <b>${esc(it.recommended_action)}</b></div></div>`).join(""):empty("Sayfa yok","Önce site tara + Search Console import.","▦")}</div>`;
    },
    async growthcycle(){
      const d=await api("/growth-cycle");App.stamp();
      App.actions(`<button class="btn primary" onclick="App.cycleRun(this)">Döngüyü çalıştır (manuel)</button>`);
      $("content").innerHTML=`
       <div class="card mb4"><div class="hd"><h3>Kontrollü Büyüme Döngüsü</h3><span class="sub">${d.enabled?'<span class="badge ok">etkin</span>':'<span class="badge error">kapalı</span>'} · limit ${d.max_runs_per_day}/gün · cooldown ${d.cooldown_sec}s</span></div>
        <div class="muted" style="font-size:11.5px">${esc(d.safety)}</div></div>
       <div class="card"><div class="hd"><h3>Çalışma Geçmişi</h3></div>
        ${d.runs.length?`<table class="tbl"><tr><th>Mod</th><th>Durum</th><th>Üretilen fırsat</th><th>Engel</th><th>Zaman</th></tr>
         ${d.runs.map(r=>`<tr><td>${esc(r.mode)}</td><td><span class="badge ${r.status==='completed'?'ok':r.status==='blocked'?'warning':'error'}">${esc(r.status)}</span></td><td>${r.opportunities_created}</td><td class="muted" style="font-size:11px">${esc(r.blocked_reason||'—')}</td><td class="muted">${(r.created_at||'').slice(5,16).replace('T',' ')}</td></tr>`).join("")}</table>`:empty("Çalışma yok",'"Döngüyü çalıştır" ile kontrollü bir tur başlat (veri kalite kapısı + onay gerektirir).',"⟳")}</div>`;
    },
    async evlearning(){
      const d=await api("/learning-v2");App.stamp();const s=d.summary;
      App.actions(`<button class="btn primary" onclick="App.learnGen(this)">Öğrenme üret</button>`);
      $("content").innerHTML=`
       <div class="card mb4" style="border-color:var(--accent)"><div class="muted" style="font-size:11.5px">⚖ ${esc(s.note)}</div></div>
       <div class="grid2 mb4">
        <div class="card"><div class="hd"><h3>Ne işe yaradı</h3></div>${s.what_worked.length?s.what_worked.map(t=>`<div class="ai-item" style="font-size:12px">✓ ${esc(t)}</div>`).join(""):'<div class="muted">Yeterli kanıt yok.</div>'}</div>
        <div class="card"><div class="hd"><h3>Ne işe yaramadı</h3></div>${s.what_didnt.length?s.what_didnt.map(t=>`<div class="ai-item" style="font-size:12px">✗ ${esc(t)}</div>`).join(""):'<div class="muted">Yeterli kanıt yok.</div>'}</div>
        <div class="card"><div class="hd"><h3>Belirsiz / veri gerek</h3></div>${s.uncertain.length?s.uncertain.map(t=>`<div class="ai-item muted" style="font-size:12px">? ${esc(t)}</div>`).join(""):'<div class="muted">—</div>'}</div>
        <div class="card"><div class="hd"><h3>Önerilen sonraki deney</h3></div>${s.next_experiment.length?s.next_experiment.map(t=>`<div class="ai-item" style="font-size:12px">→ ${esc(t)}</div>`).join(""):'<div class="muted">—</div>'}</div></div>
       <div class="card"><div class="hd"><h3>Öğrenme Kayıtları (${s.total})</h3><span class="sub">sürümlü · kaynaklı · ${s.reviewed} gözden geçirildi</span></div>
        ${d.records.length?d.records.slice(0,30).map(r=>`<div class="taskcard ${r.actionable?'medium':'low'} mb3"><div class="flex between"><div><span class="chip">${esc(r.category)}</span> <b style="font-size:12.5px">${esc(r.statement)}</b></div>
          <span class="badge ${r.confidence==='medium'?'info':r.confidence==='high'?'ok':'neutral'}">${esc(r.confidence)}</span></div>
          <div class="muted mt2" style="font-size:11px">kaynak: ${esc(r.source_type)} · sürüm ${r.version} · kanıt: ${esc(JSON.stringify(r.evidence).slice(0,80))}</div></div>`).join(""):empty("Kayıt yok",'"Öğrenme üret" ile gerçek sonuçlardan kanıt-öncelikli öğrenme çıkar.',"✦")}</div>`;
    },
  },

  // ===== actions =====
  // ----- Workflow Center -----
  wfFilter(s){App.data.wfFilter=s;this.go("wfcenter");},
  async wfNew(){
    const defs=App.data.wfdefs||{};
    const label={content_growth:"İçerik Büyümesi (A)",technical_seo:"Teknik SEO (B)",autonomous_opportunity:"Otonom Fırsat (C)",cross_project:"Projeler Arası (D)"};
    const t=prompt("Workflow türü:\n"+Object.keys(defs).map((k,i)=>`${i+1}) ${label[k]||k}`).join("\n")+"\n\n1-4 arası bir sayı girin:");
    if(!t)return;const keys=Object.keys(defs);const idx=parseInt(t,10)-1;if(isNaN(idx)||idx<0||idx>=keys.length){alert("Geçersiz seçim.");return;}
    try{await postJ("/workflows",{type:keys[idx],input:{}});this.go("wfcenter");this.refreshCounts();}catch(e){alert(e.message);}
  },
  async wfOpen(id){
    const w=await api("/workflows/"+id);const defs=(App.data.wfdefs||{})[w.type]||{states:[],approvals:[],terminal:[]};
    const names={content_growth:"İçerik Büyümesi",technical_seo:"Teknik SEO",autonomous_opportunity:"Otonom Fırsat",cross_project:"Projeler Arası"};
    const nextBtns=(w.allowed_next||[]).filter(s=>s!=='cancelled').map(s=>`<button class="btn sm" onclick="App.wfTo('${id}','${s}')">→ ${esc(s)}</button>`).join("");
    const inApproval=(w.approval_states||[]).includes(w.state);
    const stateChain=defs.states.map(s=>{const done=defs.states.indexOf(s)<defs.states.indexOf(w.state);const cur=s===w.state;
      return `<span class="chip" style="${cur?'background:var(--accent);color:#06221b;font-weight:700':done?'opacity:.5':''}">${esc(s)}</span>`;}).join(" ");
    this.openDrawer(`<div class="dh"><b>${esc(names[w.type]||w.type)}</b> <span class="mono muted">${esc(w.id)}</span><button class="x" onclick="App.closeDrawer()">×</button></div>
      <div class="pad">
        <div class="row mb3"><span class="badge ${w.is_terminal?'ok':w.paused?'warning':'info'}">${esc(w.state)}</span>${w.paused?'<span class="badge warning">duraklatıldı</span>':''}${w.failure?'<span class="badge error">hata</span>':''}${w.approval_required?'<span class="badge neutral">onay gerekli</span>':''}</div>
        ${w.failure?`<div class="card mb3" style="border-color:var(--error)"><div class="muted" style="font-size:12px">⚠ ${esc(w.failure)}</div></div>`:''}
        <div class="mb3" style="line-height:2">${stateChain}</div>
        <div class="card mb3"><div class="hd"><h3>İşlemler</h3></div><div class="row" style="flex-wrap:wrap;gap:6px">
          ${w.is_terminal?'<span class="muted">Workflow tamamlandı; işlem yok.</span>':`
          ${inApproval?`<button class="btn sm primary" onclick="App.wfAct('${id}','approve')">Onayla</button><button class="btn sm danger" onclick="App.wfAct('${id}','reject')">Reddet</button>`:`<button class="btn sm primary" onclick="App.wfAct('${id}','advance')">İlerlet</button>`}
          ${nextBtns}
          ${w.paused?`<button class="btn sm" onclick="App.wfAct('${id}','resume')">Devam ettir</button>`:`<button class="btn sm ghost" onclick="App.wfAct('${id}','pause')">Duraklat</button>`}
          ${w.failure?`<button class="btn sm" onclick="App.wfAct('${id}','retry')">Tekrar dene</button>`:''}
          <button class="btn sm danger" onclick="App.wfAct('${id}','cancel')">İptal et</button>`}
        </div></div>
        <div class="card"><div class="hd"><h3>Geçiş geçmişi (${(w.timeline||[]).length})</h3></div>
          ${(w.timeline||[]).map(t=>`<div class="ai-item" style="font-size:11.5px">${(t.created_at||'').slice(11,19)} · <b>${esc(t.from_state||'∅')}→${esc(t.to_state)}</b> <span class="muted">${esc(t.note||'')} (${esc(t.actor||'')})</span></div>`).join("")}</div>
      </div>`);
  },
  async wfAct(id,action){try{await postJ("/workflows/"+id+"/"+action,{});this.closeDrawer();this.go("wfcenter");this.refreshCounts();}catch(e){alert(e.message);}},
  async wfTo(id,to_state){try{await postJ("/workflows/"+id+"/transition",{to_state});this.closeDrawer();this.go("wfcenter");this.refreshCounts();}catch(e){alert(e.message);}},
  // ----- Backup -----
  async bkCreate(btn){btn.disabled=true;const o=btn.textContent;btn.textContent="Yedekleniyor…";try{const r=await postJ("/backups",{});this.go("backups");}catch(e){alert(e.message);}finally{btn.disabled=false;btn.textContent=o;}},
  async bkVerify(id,btn){btn.disabled=true;try{const r=await api("/backups/"+id+"/verify");alert(r.ok?"Bütünlük doğrulandı ✓":"Doğrulama başarısız:\n"+JSON.stringify(r.files,null,1));}catch(e){alert(e.message);}finally{btn.disabled=false;}},
  async bkRestore(id,label,btn){if(!confirm(`'${label}' veritabanı #${id} yedeğinden geri yüklenecek.\n\nMevcut DB'nin güvenlik kopyası alınacak. Geri yükleme sonrası servisi yeniden başlatın.\n\nDevam edilsin mi?`))return;btn.disabled=true;try{const r=await postJ("/backups/"+id+"/restore",{label});alert("Geri yüklendi ✓\n"+r.note+"\nÖnceki DB: "+(r.previous_saved_to||'—'));}catch(e){alert(e.message);}finally{btn.disabled=false;}},
  // ----- Audit -----
  auditFilter(c){App.data.auditCat=c;this.go("audit");},
  // ----- Phase 8: Growth Validation -----
  async gvStart(){if(!confirm("30 günlük gerçek-dünya doğrulama dönemi başlatılsın mı? (taban anlık görüntü alınır)"))return;try{await postJ("/growth-validation/start",{days:30});this.go("growthval");}catch(e){alert(e.message);}},
  async gvExtend(id){if(!confirm("Doğrulama dönemi +30 gün uzatılsın mı?"))return;try{await postJ("/growth-validation/"+id+"/extend",{});this.go("growthval");}catch(e){alert(e.message);}},
  async gvWeekly(){try{const r=await api("/growth-validation/weekly");const w=r.week_focus||{};this.openDrawer(`<div class="dh"><b>Haftalık Rapor — Hafta ${r.current_week||'?'}</b><button class="x" onclick="App.closeDrawer()">×</button></div><div class="pad"><h3>${esc(w.title||'')}</h3><pre class="mono" style="font-size:11px;white-space:pre-wrap">${esc(JSON.stringify(w,null,2))}</pre><div class="muted mt2" style="font-size:11px">${esc(r.note||'')}</div></div>`);}catch(e){alert(e.message);}},
  // ----- Experiment Lab -----
  async explabNew(){
    const meta=App.data.explabMeta||{change_types:[]};
    const url=prompt("Deney URL'si:");if(!url)return;
    const name=prompt("Deney adı:");if(!name)return;
    const ct=prompt("Değişiklik türü:\n"+meta.change_types.map((t,i)=>`${i+1}) ${t}`).join("\n")+"\n\n1-"+meta.change_types.length+" arası:");
    const idx=parseInt(ct,10)-1;if(isNaN(idx)||idx<0||idx>=meta.change_types.length){alert("Geçersiz tür.");return;}
    const hyp=prompt("Hipotez (opsiyonel):")||"";const desc=prompt("Değişiklik açıklaması (opsiyonel):")||"";
    try{await postJ("/experiment-lab",{name,url,hypothesis:hyp,change_type:meta.change_types[idx],change_description:desc});this.go("explab");}catch(e){alert(e.message);}
  },
  async explabOpen(id){
    const e=await api("/experiment-lab/"+id);
    const btns=[];
    if(e.status==='planned')btns.push(`<button class="btn sm primary" onclick="App.explabAct('${id}','approve')">Onayla</button>`);
    if(['planned','approved'].includes(e.status))btns.push(`<button class="btn sm" onclick="App.explabImpl('${id}')">Uygulandı olarak işaretle</button>`);
    if(e.implemented_date&&!['completed','inconclusive','reverted','cancelled'].includes(e.status))btns.push(`<button class="btn sm primary" onclick="App.explabAct('${id}','measure')">Ölç</button>`);
    if(!['reverted','cancelled'].includes(e.status)){btns.push(`<button class="btn sm ghost" onclick="App.explabLessons('${id}')">Ders ekle</button>`);btns.push(`<button class="btn sm danger" onclick="App.explabAct('${id}','cancel')">İptal</button>`);}
    const r=e.result||{};
    this.openDrawer(`<div class="dh"><b>${esc(e.name||e.url)}</b><button class="x" onclick="App.closeDrawer()">×</button></div><div class="pad">
      <div class="row mb3"><span class="badge info">${esc(e.status)}</span><span class="badge ${e.data_quality==='high'?'ok':'warning'}">veri: ${esc(e.data_quality||'?')}</span>${e.verdict?`<span class="badge ${e.verdict==='success'?'ok':e.verdict==='fail'?'error':'neutral'}">${esc(e.verdict)}</span>`:''}${e.confidence?`<span class="badge neutral">güven: ${esc(e.confidence)}</span>`:''}</div>
      <div class="kv" style="grid-template-columns:130px 1fr"><div class="k">URL</div><div class="url">${esc(e.url)}</div><div class="k">Tür</div><div>${esc(e.change_type||'')}</div><div class="k">Hipotez</div><div>${esc(e.hypothesis||'—')}</div>
       <div class="k">Taban</div><div>tık ${e.baseline.clicks||0} · gös ${e.baseline.impressions||0} · konum ${e.baseline.position||'—'}</div>
       <div class="k">Uygulama</div><div>${e.implemented_date||'<span class="muted">henüz değil</span>'}</div></div>
      ${r.delta_clicks!=null?`<div class="card mt3"><div class="hd"><h3>Ölçüm</h3></div><div class="kv" style="grid-template-columns:130px 1fr"><div class="k">Δ Tık</div><div>${r.delta_clicks}</div><div class="k">Δ Konum</div><div>${r.delta_position}</div><div class="k">Eşzamanlı değişiklik</div><div>${r.concurrent_changes||0}</div></div>${(r.notes||[]).map(n=>`<div class="muted mt2" style="font-size:11px">⚠ ${esc(n)}</div>`).join("")}</div>`:''}
      ${e.lessons?`<div class="card mt3"><div class="hd"><h3>Dersler</h3></div><div style="font-size:12px">${esc(e.lessons)}</div></div>`:''}
      <div class="row mt3" style="flex-wrap:wrap;gap:6px">${btns.join("")}</div></div>`);
  },
  async explabAct(id,action){try{await postJ("/experiment-lab/"+id+"/"+action,{});this.closeDrawer();this.go("explab");}catch(e){alert(e.message);}},
  async explabImpl(id){const d=prompt("Uygulama tarihi (YYYY-MM-DD, boş=bugün):")||null;try{await postJ("/experiment-lab/"+id+"/implement",{implemented_date:d});this.closeDrawer();this.go("explab");}catch(e){alert(e.message);}},
  async explabLessons(id){const l=prompt("Çıkarılan ders:");if(!l)return;try{await postJ("/experiment-lab/"+id+"/lessons",{lessons:l});this.closeDrawer();this.go("explab");}catch(e){alert(e.message);}},
  // ----- AI Quality / Model Eval / Cycle / Learning -----
  async aiqFb(id,fb){try{await postJ("/ai-quality/"+id+"/feedback",{feedback:fb});this.go("aiquality");}catch(e){alert(e.message);}},
  async modelEvalRun(btn){btn.disabled=true;btn.textContent="Çalışıyor…";try{const r=await postJ("/model-eval/run",{});if(r.error)alert(r.error);this.go("modeleval");}catch(e){alert(e.message);btn.disabled=false;}},
  async cycleRun(btn){btn.disabled=true;try{const r=await postJ("/growth-cycle/run",{});if(r.status==='blocked')alert("Engellendi: "+r.reason);this.go("growthcycle");}catch(e){alert(e.message);btn.disabled=false;}},
  async learnGen(btn){btn.disabled=true;try{await postJ("/learning-v2/generate",{});this.go("evlearning");}catch(e){alert(e.message);btn.disabled=false;}},
  techTab(btn,tab,first){
    if(!first){document.querySelectorAll(".tabs button").forEach(b=>b.classList.remove("active"));btn.classList.add("active");}
    this._techTab=tab;this.techFilter();
  },
  techFilter(){
    const tab=this._techTab||"issues";const sev=($("fsev")||{}).value||"";const q=(($("fq")||{}).value||"").toLowerCase();
    const el=$("techtable");if(!el)return;
    if(tab==="issues"){
      let rows=App.data.issues||[];
      if(sev)rows=rows.filter(r=>r.severity===sev);
      if(q)rows=rows.filter(r=>r.url.toLowerCase().includes(q)||r.issue.toLowerCase().includes(q));
      el.innerHTML=rows.length?`<table class="tbl"><tr><th>Severity</th><th>Category</th><th>Issue</th><th>URL</th><th>Tespit</th></tr>
        ${rows.map((r,i)=>`<tr class="clickable" onclick="App.issueDetail(${i})"><td>${sevBadge(r.severity)}</td><td><span class="chip">${esc(r.category)}</span></td>
          <td>${esc(r.issue)}</td><td class="url">${esc(host(r.url))}</td><td class="muted">${esc(r.detected||"—")}</td></tr>`).join("")}</table>`
        :empty("Sorun yok","Filtreye uyan sorun yok ya da tarama temiz.","✓");
      App.data.issuesFiltered=rows;
    }else{
      let rows=App.data.pages||[];
      if(q)rows=rows.filter(r=>r.url.toLowerCase().includes(q));
      el.innerHTML=rows.length?`<table class="tbl"><tr><th>URL</th><th>Status</th><th>Kelime</th><th>Sorun</th></tr>
        ${rows.map(p=>`<tr><td class="url">${esc(host(p.url))}</td><td>${p.status||"—"}</td><td>${p.word_count}</td>
          <td>${p.issues.length?p.issues.map(i=>`<span class="badge warning" style="margin:1px">${esc(i)}</span>`).join(""):'<span class="badge ok">temiz</span>'}</td></tr>`).join("")}</table>`
        :empty("Sayfa yok","Önce tara.");
    }
  },
  issueDetail(i){
    const r=(App.data.issuesFiltered||App.data.issues||[])[i];if(!r)return;
    this.openDrawer(`<div class="dh"><div><div class="flex" style="gap:8px">${sevBadge(r.severity)}<span class="chip">${esc(r.category)}</span></div>
      <h3 style="margin:8px 0 0;font-size:15px">${esc(r.issue)}</h3></div><button class="btn sm" onclick="App.closeDrawer()">✕</button></div>
      <div class="db">
       <div><div class="muted" style="font-size:11px;text-transform:uppercase;letter-spacing:.05em">Etkilenen URL</div><div class="url mt2">${esc(r.url)}</div></div>
       <div><div class="muted" style="font-size:11px;text-transform:uppercase">SEO etkisi</div><div class="mt2">${esc(r.impact||"—")}</div></div>
       <div><div class="muted" style="font-size:11px;text-transform:uppercase">Nasıl düzeltilir</div><div class="mt2">${esc(r.fix||"—")}</div></div>
       <div><div class="muted" style="font-size:11px;text-transform:uppercase">Tespit</div><div class="mt2">${esc(r.detected||"—")}</div></div>
      </div>`);
  },
  contentDetail(r){
    this.openDrawer(`<div class="dh"><div><span class="chip">${esc(r.intent)}</span><h3 style="margin:8px 0 0;font-size:14px">${esc(host(r.url))}</h3></div>
      <button class="btn sm" onclick="App.closeDrawer()">✕</button></div>
      <div class="db">
       <div><div class="muted" style="font-size:11px;text-transform:uppercase">Content Score</div><div style="font-size:24px;font-weight:720" class="mt2">${Math.round(r.score)}</div></div>
       <div><div class="muted" style="font-size:11px;text-transform:uppercase">Eşleşen sorgular</div>
        ${r.matched_queries.length?`<table class="tbl mt2"><tr><th>Sorgu</th><th>Tık</th><th>Konum</th></tr>${r.matched_queries.map(q=>`<tr><td>${esc(q.query)}</td><td>${nf(q.clicks)}</td><td>${q.position}</td></tr>`).join("")}</table>`:'<div class="muted mt2">Eşleşen sorgu yok.</div>'}</div>
       <div><div class="muted" style="font-size:11px;text-transform:uppercase">Öneriler</div><div class="mt2">${esc(r.suggestions||"—")}</div></div>
      </div>`);
  },
  async crawl(btn){await this._crawl(btn,"curl","cmax");this.go("technical");},
  async crawl2(btn){await this._crawl(btn,"curl2","cmax2");this.go("crawler");},
  async _crawl(btn,iu,im){btn.disabled=true;const url=($(iu).value||"").trim()||null;const mp=parseInt($(im).value)||20;
    const old=btn.textContent;btn.textContent="Taranıyor…";
    try{await postJ("/crawl",{url,max_pages:mp});this.refreshCounts();}
    catch(e){alert(e.message);}finally{btn.disabled=false;btn.textContent=old;}},
  async runContent(btn){btn.disabled=true;const o=btn.textContent;btn.textContent="Analiz ediliyor…";
    try{await postJ("/content/analyze");this.go("content");}catch(e){alert(e.message);}finally{btn.disabled=false;btn.textContent=o;}},
  async buildStrat(btn){btn.disabled=true;try{await postJ("/strategy/build");this.refreshCounts();this.go("strategy");}catch(e){alert(e.message);}finally{btn.disabled=false;}},
  async addComp(btn){const d=($("cd").value||"").trim();if(!d)return;btn.disabled=true;const o=btn.textContent;btn.textContent="Taranıyor…";
    try{await postJ("/competitors",{domain:d,max_pages:parseInt($("cm").value)||10});this.go("competitors");}catch(e){alert(e.message);}finally{btn.disabled=false;btn.textContent=o;}},
  async delComp(d){await del("/competitors/"+encodeURIComponent(d));this.go("competitors");},
  async createExp(btn){const url=($("eu").value||"").trim();if(!url)return;btn.disabled=true;
    try{await postJ("/experiments",{url,area:$("ea").value||"içerik",hypothesis:$("eh").value,change_date:$("ed").value});this.go("experiments");}catch(e){alert(e.message);}finally{btn.disabled=false;}},
  async evalExp(id){await postJ("/experiments/"+id+"/evaluate");this.go("experiments");},

  // ===== Phase 2 =====
  async siteDiscover(btn){btn.disabled=true;const dom=($("sd").value||"").trim()||null;const o=btn.textContent;btn.textContent="Keşfediliyor…";
    try{const r=await postJ("/site/discover",{domain:dom});alert(`Sitemap: ${r.sitemap_urls} URL · robots ${r.robots_found?"bulundu":"yok"}`);this.go("site");}
    catch(e){alert(e.message);}finally{btn.disabled=false;btn.textContent=o;}},
  async buildClusters(btn){btn.disabled=true;try{await postJ("/keywords/build");this.go("clusters");}catch(e){alert(e.message);}finally{btn.disabled=false;}},
  async growthImport(btn){const fn=($("gf").value||"").trim(),s=$("gs").value,e=$("ge").value;if(!fn||!s||!e){alert("Dosya adı ve tarih aralığı gerekli.");return;}
    btn.disabled=true;try{await postJ("/growth/import",{filename:fn,date_start:s,date_end:e});this.go("growth");}catch(ex){alert(ex.message);}finally{btn.disabled=false;}},
  async growthCompare(){const b=$("cb").value,a=$("ca").value;const el=$("cmp");if(!el)return;if(b===a){el.innerHTML='<div class="muted">Farklı iki dönem seç.</div>';return;}
    el.innerHTML='<span class="muted">Hesaplanıyor…</span>';
    try{const r=await api(`/growth/compare?before=${encodeURIComponent(b)}&after=${encodeURIComponent(a)}`);
      if(r.error){el.innerHTML=`<div class="muted">${esc(r.error)}</div>`;return;}
      const tbl=(rows,dk)=>rows.length?`<table class="tbl"><tr><th>Sorgu</th><th>Δ Tık</th><th>Δ Konum</th></tr>${rows.map(x=>`<tr><td>${esc(x.query)}</td><td style="color:${x.delta_clicks>=0?'var(--ok)':'var(--error)'}">${x.delta_clicks>0?'+':''}${x.delta_clicks}</td><td>${x.delta_position>0?'+':''}${x.delta_position}</td></tr>`).join("")}</table>`:'<div class="muted">—</div>';
      el.innerHTML=`<div class="grid cols-2">
        <div><div class="muted mb3" style="font-size:11px;text-transform:uppercase">Büyüyen kelimeler</div>${tbl(r.growing_keywords)}</div>
        <div><div class="muted mb3" style="font-size:11px;text-transform:uppercase">Gerileyen kelimeler</div>${tbl(r.declining_keywords)}</div>
        <div><div class="muted mb3" style="font-size:11px;text-transform:uppercase">Yeni sorgular</div>${r.new_keywords.length?r.new_keywords.map(x=>`<div style="padding:2px 0">${esc(x.query)}</div>`).join(""):'<div class="muted">—</div>'}</div>
        <div><div class="muted mb3" style="font-size:11px;text-transform:uppercase">Kaybolan sorgular</div>${r.lost_keywords.length?r.lost_keywords.map(x=>`<div style="padding:2px 0">${esc(x.query)}</div>`).join(""):'<div class="muted">—</div>'}</div></div>`;}
    catch(e){el.innerHTML=`<span class="err">${esc(e.message)}</span>`;}},
  async imp(kind,btn){const fn=($("fn").value||"").trim();if(!fn)return;btn.disabled=true;
    try{await postJ("/import/"+kind,{filename:fn});this.go("imports");}catch(e){alert(e.message);}finally{btn.disabled=false;}},

  // ===== URL Intelligence =====
  _urlTable(rows){
    if(!rows.length)return empty("URL yok","Önce Technical SEO / Site Crawler ile tara.","◍");
    return `<table class="tbl"><tr><th>URL</th><th>Status</th><th>Niyet</th><th>Skor</th><th>Tık</th><th>Gös</th><th>Konum</th><th>Sorun</th></tr>
      ${rows.map((r,i)=>`<tr class="clickable" onclick="App.urlDetail('${encodeURIComponent(r.url)}')">
        <td class="url">${esc(host(r.url))}</td><td>${r.status||"—"}</td>
        <td>${r.intent?`<span class="chip">${esc(r.intent)}</span>`:"—"}</td>
        <td>${r.content_score!=null?"<b>"+r.content_score+"</b>":"—"}</td>
        <td>${nf(r.clicks)}</td><td>${nf(r.impressions)}</td><td>${r.position||"—"}</td>
        <td>${r.issues?`<span class="badge warning">${r.issues}</span>`:'<span class="badge ok">0</span>'}</td></tr>`).join("")}</table>`;
  },
  urlFilter(){const q=(($("uq")||{}).value||"").toLowerCase();const rows=(App.data.urls||[]).filter(r=>r.url.toLowerCase().includes(q));
    $("urltbl").innerHTML=App._urlTable(rows);},
  async urlDetail(enc){
    const url=decodeURIComponent(enc);
    this.openDrawer('<div class="db"><div class="skeleton" style="height:60px"></div></div>');
    try{const p=await api("/urls/detail?url="+encodeURIComponent(url));const t=p.technical,l=p.links,sc=p.search_console;
      this.openDrawer(`<div class="dh"><div><div class="muted" style="font-size:11px">URL INTELLIGENCE</div>
         <h3 style="margin:4px 0 0;font-size:14px">${esc(host(url))}</h3></div><button class="btn sm" onclick="App.closeDrawer()">✕</button></div>
       <div class="db">
        <div class="kpis" style="grid-template-columns:1fr 1fr">
          <div class="kpi"><div class="k">İçerik skoru</div><div class="v">${p.content?Math.round(p.content.score):"—"}</div></div>
          <div class="kpi"><div class="k">Sorun</div><div class="v">${p.issues.length}</div></div></div>
        <div><div class="muted" style="font-size:11px;text-transform:uppercase">Teknik</div>
          <div class="kv mt2"><div class="k">Status</div><div>${t.status||"—"}</div>
            <div class="k">Title</div><div>${esc(t.title||"—")} <span class="muted">(${t.title_len})</span></div>
            <div class="k">Meta</div><div>${esc(t.meta_description||"—")} <span class="muted">(${t.meta_len})</span></div>
            <div class="k">H1</div><div>${esc(t.h1||"—")} <span class="muted">(${t.h1_count})</span></div>
            <div class="k">Canonical</div><div class="url">${esc(host(t.canonical||"")||"—")}</div>
            <div class="k">Kelime</div><div>${t.word_count}</div>
            <div class="k">Görsel</div><div>${t.images_total} (${t.images_missing_alt} alt eksik)</div></div></div>
        <div><div class="muted" style="font-size:11px;text-transform:uppercase">İç/Dış bağlantı</div>
          <div class="kv mt2"><div class="k">Gelen (iç)</div><div>${l.inbound_internal}</div>
            <div class="k">Giden (iç)</div><div>${l.outbound_internal}</div><div class="k">Giden (dış)</div><div>${l.outbound_external}</div></div></div>
        <div><div class="muted" style="font-size:11px;text-transform:uppercase">Search Console</div>
          ${sc.metrics.impressions?`<div class="kv mt2"><div class="k">Tıklama</div><div>${nf(sc.metrics.clicks)}</div>
            <div class="k">Gösterim</div><div>${nf(sc.metrics.impressions)}</div><div class="k">CTR</div><div>${(sc.metrics.ctr*100).toFixed(1)}%</div>
            <div class="k">Konum</div><div>${sc.metrics.position||"—"}</div></div>`
            :'<div class="muted mt2" style="font-size:12px">Bu URL için sayfa bazlı Search Console verisi yok (sorgu export\'unda page sütunu yoksa boş olur).</div>'}
          ${sc.queries.length?`<table class="tbl mt2"><tr><th>Sorgu</th><th>Tık</th><th>Konum</th></tr>${sc.queries.slice(0,8).map(q=>`<tr><td>${esc(q.query)}</td><td>${nf(q.clicks)}</td><td>${q.position}</td></tr>`).join("")}</table>`:""}</div>
        <div><div class="muted" style="font-size:11px;text-transform:uppercase">Sorunlar</div>
          ${p.issues.length?p.issues.map(i=>`<div style="padding:7px 0;border-bottom:1px solid var(--border-soft)"><span class="badge ${i.severity}">${esc(i.issue)}</span><div class="muted mt2" style="font-size:12px">${esc(i.fix||"")}</div></div>`).join(""):'<div class="muted mt2">Sorun yok.</div>'}</div>
        <div><div class="muted" style="font-size:11px;text-transform:uppercase">AI önerileri</div><div class="mt2" style="font-size:12.5px">${esc(p.ai_suggestions||"—")}</div></div>
       </div>`);
    }catch(e){this.openDrawer(`<div class="db"><div class="err">${esc(e.message)}</div><button class="btn sm" onclick="App.closeDrawer()">Kapat</button></div>`);}
  },

  // ===== Content Studio =====
  async makeBrief(btn){const kw=($("brk").value||"").trim();if(!kw)return;this.briefFor(kw,btn);},
  async briefFor(kw,btn){const el=$("brief");if(el){el.classList.remove("muted");el.textContent="Content Strategist ajanı çalışıyor…";}
    if(btn)btn.disabled=true;
    try{const r=await postJ("/agents/content_strategist/run",{task:`'${kw}' için içerik brief'i: arama niyeti, başlık ve alt başlık önerileri, kapsanacak konular, meta title/description.`});
      if(el){el.style.whiteSpace="pre-wrap";el.textContent=r.output;}}
    catch(e){if(el)el.innerHTML=`<span class="err">${esc(e.message)}</span>`;}finally{if(btn)btn.disabled=false;}},

  // ===== AI Agents =====
  async runMaster(btn){const task=($("mtask").value||"").trim();if(!task)return;btn.disabled=true;const out=$("mout");
    out.innerHTML='<span class="muted">Master yönlendiriyor, uzman ajan çalışıyor…</span>';
    try{const r=await postJ("/agents/master/run",{task});
      out.innerHTML=`<div class="ai-sec"><div class="t">↳ ${esc(r.routing_reason||"")}</div><div style="white-space:pre-wrap;font-size:13px">${esc(r.output)}</div>
        <div class="muted mt2" style="font-size:11px">${r.tokens} token · ${Math.round(r.duration_ms)} ms · model qwen2.5:3b</div></div>`;}
    catch(e){out.innerHTML=`<span class="err">${esc(e.message)}</span>`;}finally{btn.disabled=false;}},
  async runAgent(key,btn){const task=($("t-"+key).value||"").trim()||"Mevcut verilere göre öneri ver.";btn.disabled=true;const o=$("o-"+key);
    o.textContent="Çalışıyor…";
    try{const r=await postJ("/agents/"+key+"/run",{task});o.style.whiteSpace="pre-wrap";o.textContent=r.output;}
    catch(e){o.innerHTML=`<span class="err">${esc(e.message)}</span>`;}finally{btn.disabled=false;this.refreshCounts();}},

  // ===== Execution Center =====
  _taskCard(t,status){
    const next={backlog:"planned",planned:"in_progress",in_progress:"review",review:"completed"}[status];
    const lbl={planned:"Planla",in_progress:"Başla",review:"İncele",completed:"Tamamla"};
    return `<div class="taskcard ${PRIO(t.priority)}" style="margin-bottom:8px;padding:11px">
      <div class="flex between mb3"><span class="badge ${PRIO(t.priority)}">${PRIOL[PRIO(t.priority)]}</span><span class="muted" style="font-size:11px">P${t.priority}</span></div>
      <div style="font-size:12.5px;font-weight:600;cursor:pointer" onclick="App.taskDetail('${t.id}')">${esc(t.title)}</div>
      <div class="muted mt2" style="font-size:11px">E${t.impact}/Ç${t.effort} · ${esc(t.category||t.source||"")}</div>
      <div class="row mt2" style="gap:5px">
        ${next?`<button class="btn sm" onclick="App.taskMove('${t.id}','${next}')">→ ${lbl[next]}</button>`:""}
        ${status!=='rejected'&&status!=='completed'?`<button class="btn sm" onclick="App.taskMove('${t.id}','rejected')">Reddet</button>`:""}</div></div>`;
  },
  async taskMove(id,status){try{await postJ("/execution/tasks/"+id+"/status",{status});this.go("execution");this.refreshCounts();}catch(e){alert(e.message);}},
  async fromStrategy(btn){btn.disabled=true;try{const r=await postJ("/execution/from-strategy");this.go("execution");this.refreshCounts();}catch(e){alert(e.message);}finally{btn.disabled=false;}},
  async newTask(){const title=prompt("Görev başlığı:");if(!title)return;await postJ("/execution/tasks",{title});this.go("execution");this.refreshCounts();},
  async taskDetail(id){const t=await api("/execution/tasks/"+id);
    this.openDrawer(`<div class="dh"><div><span class="badge ${PRIO(t.priority)}">${PRIOL[PRIO(t.priority)]}</span><h3 style="margin:6px 0 0;font-size:14px">${esc(t.title)}</h3></div><button class="btn sm" onclick="App.closeDrawer()">✕</button></div>
      <div class="db">
       <div class="kv"><div class="k">Durum</div><div><span class="chip">${esc(t.status)}</span></div>
         <div class="k">Etki / Efor</div><div>${t.impact} / ${t.effort}</div><div class="k">Öncelik</div><div><b>${t.priority}</b></div>
         <div class="k">Kategori</div><div>${esc(t.category||"—")}</div><div class="k">Kaynak</div><div>${esc(t.source||"—")}</div>
         ${t.url?`<div class="k">URL</div><div class="url">${esc(host(t.url))}</div>`:""}</div>
       <div><div class="muted" style="font-size:11px;text-transform:uppercase">Açıklama / gerekçe</div><div class="mt2">${esc(t.description||"—")}</div></div>
       <div><div class="muted" style="font-size:11px;text-transform:uppercase">Kanıt</div>
         ${t.evidence.length?t.evidence.map(e=>`<div class="mt2" style="font-size:12.5px"><span class="chip">${esc(e.kind)}</span> ${esc(e.detail)}</div>`).join(""):'<div class="muted mt2">Kanıt yok.</div>'}</div>
       <div class="row"><button class="btn sm" onclick="App.taskMove('${t.id}','in_progress')">Başla</button><button class="btn sm" onclick="App.taskMove('${t.id}','completed')">Tamamla</button></div>
      </div>`);
  },

  // ===== Phase 3: Content Studio =====
  async newDoc(){const title=prompt("İçerik başlığı:");if(!title)return;const kw=prompt("Hedef kelime (opsiyonel):")||"";
    const d=await postJ("/content-studio/docs",{title,keyword:kw});App.data.editorDoc=d.id;this.go("content_studio");},
  openEditor(id){App.data.editorDoc=id;this.go("content_studio");},
  async saveDoc(btn){const id=App.data.editorDoc;if(!id)return;btn.disabled=true;
    const body={title:$("d-title").value,keyword:$("d-kw").value,status:$("d-status").value,body:$("d-body").value,note:"düzenleme"};
    try{await api("/content-studio/docs/"+id,{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});this.go("content_studio");}
    catch(e){alert(e.message);}finally{btn.disabled=false;}},
  async assist(action,btn){const id=App.data.editorDoc;if(!id)return;const out=$("assist-out");out.classList.remove("muted");out.textContent="Yerel model çalışıyor…";
    btn.disabled=true;
    try{const r=await postJ("/content-studio/docs/"+id+"/assist",{action});out.textContent=r.suggestion;}
    catch(e){out.innerHTML=`<span class="err">${esc(e.message)}</span>`;}finally{btn.disabled=false;}},
  async loadVersions(id){const vs=await api("/content-studio/docs/"+id+"/versions");const el=$("d-versions");if(!el)return;
    el.innerHTML=vs.length?vs.map(v=>`<div class="flex between" style="padding:5px 0;border-bottom:1px solid var(--border-soft)">
      <span>v${v.version} <span class="muted">${esc(v.note||"")}</span></span><button class="btn sm ghost" onclick="App.revertVersion('${id}',${v.version})">Geri dön</button></div>`).join(""):'<div class="muted" style="font-size:12px">Henüz versiyon yok.</div>';},
  async revertVersion(id,v){if(!confirm("v"+v+" sürümüne dönülsün mü?"))return;await postJ("/content-studio/docs/"+id+"/revert/"+v);this.go("content_studio");},

  // ===== Phase 3: Experiments 2.0 =====
  async createExp2(btn){const url=($("eu").value||"").trim();if(!url){alert("URL gerekli");return;}btn.disabled=true;
    try{await postJ("/experiments2",{url,name:$("en").value,keyword:$("ek").value,change_type:$("ect").value,hypothesis:$("eh").value,change_date:$("ed").value});this.go("experiments");}
    catch(e){alert(e.message);}finally{btn.disabled=false;}},
  async expDetail(id){const a=await api("/experiments2/analytics");const e=a.experiments.find(x=>x.id===id);if(!e)return;
    this.openDrawer(`<div class="dh"><div><span class="chip">${esc(e.change_type||"")}</span><h3 style="margin:6px 0 0;font-size:14px">${esc(e.name||e.hypothesis||host(e.url))}</h3></div><button class="btn sm" onclick="App.closeDrawer()">✕</button></div>
      <div class="db"><div class="kv"><div class="k">URL</div><div class="url">${esc(host(e.url))}</div>
        <div class="k">Hedef kelime</div><div>${esc(e.keyword||"—")}</div><div class="k">Hipotez</div><div>${esc(e.hypothesis||"—")}</div>
        <div class="k">Değişim tarihi</div><div>${esc(e.change_date||"—")}</div><div class="k">Karar</div><div><span class="badge ${e.verdict==='success'?'ok':e.verdict==='fail'?'error':'warning'}">${esc(e.verdict)}</span></div></div>
       <div><div class="muted" style="font-size:11px;text-transform:uppercase">Önce (baseline)</div><div class="mt2 mono">tık ${e.baseline.clicks||0} · gös ${e.baseline.impressions||0} · konum ${e.baseline.position||"—"} <span class="chip">${esc(e.baseline.source||"")}</span></div></div>
       ${e.result?`<div><div class="muted" style="font-size:11px;text-transform:uppercase">Sonra</div><div class="mt2 mono">tık ${e.result.clicks} · konum ${e.result.position||"—"} · Δtık ${e.result.delta_clicks} · Δkonum ${e.result.delta_position}</div>
         ${(e.result.notes||[]).map(n=>`<div class="muted mt2" style="font-size:12px">⚠ ${esc(n)}</div>`).join("")}</div>`:'<div class="muted">Henüz değerlendirilmedi.</div>'}
       <button class="btn sm" onclick="App.evalExp('${e.id}')">Değerlendir</button></div>`);},

  // ===== Phase 3: Crawl Manager =====
  async crawlStart(btn){btn.disabled=true;const limit=parseInt($("clim").value)||30;
    try{const r=await postJ("/crawl-manager/start",{limit});if(r.error){alert(r.error);}this.go("crawl_manager");}
    catch(e){alert(e.message);}finally{btn.disabled=false;}},
  async crawlCtl(id,action){await postJ("/crawl-manager/jobs/"+id+"/"+action);this.go("crawl_manager");},
  async crawlResume(id){await postJ("/crawl-manager/jobs/"+id+"/resume");this.go("crawl_manager");},
  // ===== Phase 6 =====
  async oppScan(btn){btn.disabled=true;const o=btn.textContent;btn.textContent="Taranıyor…";
    try{const r=await postJ("/opportunities/scan");this.go("opportunities");this.refreshCounts();}
    catch(e){alert(e.message);}finally{btn.disabled=false;btn.textContent=o;}},
  async oppAct(id,action,btn){btn.disabled=true;try{const r=await postJ("/opportunities/"+id+"/act",{action});this.go("opportunities");this.refreshCounts();}catch(e){alert(e.message);btn.disabled=false;}},
  async doSearch(){const q=($("gq").value||"").trim();if(!q)return;const sr=$("sr");sr.innerHTML='<div class="card"><span class="muted">Aranıyor…</span></div>';
    try{const r=await postJ("/search",{query:q});
      const groups={};r.results.forEach(x=>{(groups[x.type]=groups[x.type]||[]).push(x);});
      sr.innerHTML=`<div class="muted mb3">${r.count} sonuç${r.knowledge_base?` · ${r.knowledge_base} bilgi tabanı (Control Center)`:''} ${r.lacc_reachable?'':'<span class="badge neutral">Control Center erişilemedi</span>'}</div>
        ${Object.entries(groups).map(([t,items])=>`<div class="card mb3"><b>${esc(t)} (${items.length})</b>
          ${items.map(i=>`<div style="padding:5px 0;border-bottom:1px solid var(--border-soft)"><span class="chip">${esc(i.source==='local-ai-control-center'?'LACC':'SEO')}</span> ${esc(i.title)}</div>`).join("")}</div>`).join("")||empty("Sonuç yok","Başka bir terim dene.")}`;}
    catch(e){sr.innerHTML=`<div class="err">${esc(e.message)}</div>`;}},
  async newRule(){
    const name=prompt("Kural adı:");if(!name)return;
    const trigger=prompt("Tetik (keyword_opportunity, technical_issue, crawl_completed, manual…):","manual")||"manual";
    const field=prompt("Koşul alanı (örn: impressions) — boş bırakılabilir:","")||"";
    let conditions=[];
    if(field){const op=prompt("Operatör (gt, lt, eq, gte, contains):","gt")||"gt";const value=prompt("Değer:","1000")||"";conditions=[{field,op,value}];}
    const action=prompt("Aksiyon (create_notification, create_task, add_to_review, run_analysis):","create_notification")||"create_notification";
    await postJ("/rules",{name,trigger,conditions,action,requires_approval:true,cooldown_sec:300});
    this.go("rules");},
  async ruleToggle(id,en){await postJ("/rules/"+id+"/toggle",{enabled:!!en});this.go("rules");},
  async ruleRun(id,sim){const r=await postJ("/rules/"+id+"/run",{ctx:{impressions:2000,title:"Manuel tetik"},simulate:!!sim});
    alert(`Durum: ${r.status}\nEşleşme: ${r.matched}\n${r.detail||''}`);this.go("rules");},
  async ruleDelete(id){if(!confirm("Kural silinsin mi?"))return;await del("/rules/"+id);this.go("rules");},

  // ===== Phase 5: Integration =====
  async reviewAct(type,id,action,btn){btn.disabled=true;
    try{await postJ("/review/act",{type,ref_id:id,action});this.go("review");this.refreshCounts();}
    catch(e){alert(e.message);btn.disabled=false;}},
  async runLearning(btn){btn.disabled=true;try{await postJ("/learning/analyze");this.go("learning");}catch(e){alert(e.message);}finally{btn.disabled=false;}},
  async readAll(btn){await postJ("/notifications/read-all");this.go("notifications");this.refreshCounts();},
  async readNotif(id){await postJ("/notifications/"+id+"/read");this.go("notifications");this.refreshCounts();},
  async bridgeSend(btn){const s=($("brsum").value||"").trim();if(!s)return;btn.disabled=true;const m=$("br-msg");
    m.innerHTML='<span class="muted">Control Center\'a devrediliyor (yerel ajan çalışıyor)…</span>';
    try{const r=await postJ("/bridge/send",{summary:s});
      m.innerHTML=r.status==='done'?`<div class="ai-sec"><div class="t">Sonuç</div><div style="white-space:pre-wrap;font-size:12.5px">${esc(r.result||'')}</div></div>`
        :`<span class="badge ${r.status==='offline'?'warning':'error'}">${esc(r.status)}</span> ${esc(r.error||r.duplicate?'zaten devredilmiş':'')}`;
      this.go('bridge');}
    catch(e){m.innerHTML=`<span class="err">${esc(e.message)}</span>`;}finally{btn.disabled=false;}},

  // ===== Phase 4: Orchestration & Automation =====
  async runWorkflow(btn){const goal=($("wgoal").value||"").trim();if(!goal)return;btn.disabled=true;
    const live=$("wf-live");live.innerHTML='<span class="muted">Orkestratör alt görevlere ayırıyor…</span>';
    try{const r=await postJ("/orchestration/run",{goal});const wid=r.workflow_id;
      const poll=async()=>{const w=await api("/orchestration/workflows/"+wid);
        if(w.status==='running'){live.innerHTML=`<span class="muted">Çalışıyor… (${w.step_list.length} adım tamam) — yerel 3B, lütfen bekleyin</span>`;setTimeout(poll,4000);}
        else{btn.disabled=false;this.wfRender(live,w);App.refreshCounts&&App.refreshCounts();}};
      poll();}
    catch(e){live.innerHTML=`<span class="err">${esc(e.message)}</span>`;btn.disabled=false;}},
  wfRender(el,w){el.innerHTML=`<div class="mb3">${w.step_list.map(s=>`<div class="taskcard ${s.status==='done'?'low':'medium'}" style="margin-bottom:8px;padding:10px">
      <div class="flex between"><span class="chip">${esc(s.agent_key)}</span><span class="badge ${s.status==='done'?'ok':'error'}">${esc(s.status)} · ${s.attempts} deneme</span></div>
      <div class="muted mt2" style="font-size:12px">${esc(s.task)}</div>
      <div class="mt2" style="font-size:12.5px;white-space:pre-wrap">${esc((s.output||'').slice(0,400))}</div></div>`).join("")}</div>
    <div class="card" style="background:var(--surface-2)"><b>Birleştirilmiş sonuç</b><div class="mt2" style="white-space:pre-wrap;font-size:13px">${esc(w.result||'')}</div></div>`;},
  async wfDetail(wid){const w=await api("/orchestration/workflows/"+wid);this.openDrawer(`<div class="dh"><div><div class="muted" style="font-size:11px">WORKFLOW</div><h3 style="margin:4px 0 0;font-size:14px">${esc(w.goal)}</h3></div><button class="btn sm" onclick="App.closeDrawer()">✕</button></div><div class="db" id="wfd"></div>`);
    this.wfRender($("wfd"),w);},
  async runEnabled(btn){btn.disabled=true;try{await postJ("/automation/run-enabled");this.go("automation");}catch(e){alert(e.message);}finally{btn.disabled=false;}},
  async toggleRule(id,en){await postJ("/automation/rules/"+id+"/toggle",{enabled:!!en});this.go("automation");},
  async runRule(id){await postJ("/automation/rules/"+id+"/run");this.go("automation");this.refreshCounts();},

  async crawlCompare(){const a=$("ra").value,b=$("rb").value,el=$("ccmp");if(a===b){el.innerHTML='<div class="muted">Farklı iki tarama seç.</div>';return;}
    el.innerHTML='<span class="muted">Karşılaştırılıyor…</span>';
    try{const r=await api(`/crawl-manager/compare?run_a=${a}&run_b=${b}`);
      const lst=(arr,f)=>arr.length?arr.map(f).join(""):'<div class="muted">—</div>';
      el.innerHTML=`<div class="grid cols-2">
        <div class="card"><b>Yeni URL (${r.new_urls.length})</b>${lst(r.new_urls,u=>`<div class="url">${esc(host(u))}</div>`)}</div>
        <div class="card"><b>Kaybolan URL (${r.lost_urls.length})</b>${lst(r.lost_urls,u=>`<div class="url">${esc(host(u))}</div>`)}</div>
        <div class="card"><b>Title değişimi (${r.title_changes.length})</b>${lst(r.title_changes,c=>`<div class="url">${esc(host(c.url))}</div>`)}</div>
        <div class="card"><b>Status değişimi (${r.status_changes.length})</b>${lst(r.status_changes,c=>`<div class="url">${esc(host(c.url))}: ${c.from}→${c.to}</div>`)}</div></div>`;}
    catch(e){el.innerHTML=`<span class="err">${esc(e.message)}</span>`;}},
};
document.addEventListener("DOMContentLoaded",()=>App.init());

/* ===== Dalga 3: web panel UX — katlanir nav, Cmd+K paleti, hareket, KPI count-up ===== */
(function(){
  const reduce = window.matchMedia && matchMedia('(prefers-reduced-motion:reduce)').matches;

  // 1) go() sarmala: section degisiminde icerik giris animasyonu
  if (window.App && typeof App.go === 'function'){
    const _go = App.go.bind(App);
    App.go = function(v){ _go(v); const c=document.getElementById('content');
      if(c && !reduce){ c.classList.remove('view-anim'); void c.offsetWidth; c.classList.add('view-anim'); } };
  }

  // 2) katlanir nav gruplari (localStorage'da durum)
  function setupGroups(){
    const nav=document.getElementById('nav'); if(!nav) return;
    const kids=[...nav.children]; const groups=[]; let cur=null;
    kids.forEach(el=>{ if(el.classList.contains('group')){cur={header:el,links:[]};groups.push(cur);} else if(cur){cur.links.push(el);} });
    groups.forEach(g=>{
      const key='oracle.grp:'+g.header.textContent.trim();
      const sub=document.createElement('div'); sub.className='nav-sub';
      g.links.forEach(a=>sub.appendChild(a)); g.header.after(sub);
      g.header.classList.add('grp-toggle');
      g.header.insertAdjacentHTML('beforeend','<span class="caret">▸</span>');
      if(localStorage.getItem(key)==='1'){ g.header.classList.add('collapsed'); sub.classList.add('collapsed'); }
      g.header.addEventListener('click',()=>{ const now=g.header.classList.toggle('collapsed');
        sub.classList.toggle('collapsed',now); try{localStorage.setItem(key, now?'1':'0');}catch(_){} });
    });
  }

  // 3) Cmd+K komut paleti (nav + eylemler)
  function setupPalette(){
    const navItems=[...document.querySelectorAll('#nav a[data-v]')].map(a=>({
      type:'Sayfa', label:a.textContent.replace(/\s*\d+\s*$/,'').trim(), run:()=>App.go(a.dataset.v)}));
    const seen=new Set(); const pages=navItems.filter(i=>{const k=i.label.toLowerCase(); if(seen.has(k))return false; seen.add(k); return true;});
    const actions=[
      {type:'Eylem',label:'Bu sayfayi yenile',run:()=>App.go(App.view)},
      {type:'Eylem',label:'AI panelini ac/kapat',run:()=>App.toggleAI&&App.toggleAI()},
    ];
    const all=[...actions,...pages];
    const ov=document.createElement('div'); ov.className='cmdk-overlay'; ov.hidden=true;
    ov.innerHTML='<div class="cmdk"><input type="text" placeholder="Ara: sayfa / eylem…"><div class="cmdk-list"></div><div class="cmdk-hint"><span>↑↓ gez</span><span>↵ seç</span><span>Esc kapat</span></div></div>';
    document.body.appendChild(ov);
    const inp=ov.querySelector('input'), list=ov.querySelector('.cmdk-list'); let sel=0, cur=[];
    const render=(q)=>{ q=(q||'').toLowerCase().trim();
      cur=q? all.filter(i=>i.label.toLowerCase().includes(q)) : all;
      cur=cur.slice(0,40); sel=0;
      list.innerHTML = cur.length? cur.map((i,ix)=>`<div class="cmdk-item${ix===0?' sel':''}" data-ix="${ix}"><span class="tag">${i.type}</span><span>${i.label}</span></div>`).join('')
        : '<div class="cmdk-empty">Eslesme yok</div>';
    };
    const setSel=(n)=>{ const items=[...list.querySelectorAll('.cmdk-item')]; if(!items.length)return;
      sel=(n+items.length)%items.length; items.forEach((el,ix)=>el.classList.toggle('sel',ix===sel));
      items[sel].scrollIntoView({block:'nearest'}); };
    const open=()=>{ ov.hidden=false; inp.value=''; render(''); setTimeout(()=>inp.focus(),0); };
    const close=()=>{ ov.hidden=true; };
    const choose=()=>{ const i=cur[sel]; if(i){ close(); i.run(); } };
    inp.addEventListener('input',()=>render(inp.value));
    inp.addEventListener('keydown',e=>{ if(e.key==='ArrowDown'){e.preventDefault();setSel(sel+1);}
      else if(e.key==='ArrowUp'){e.preventDefault();setSel(sel-1);}
      else if(e.key==='Enter'){e.preventDefault();choose();}
      else if(e.key==='Escape'){close();} });
    list.addEventListener('click',e=>{ const it=e.target.closest('.cmdk-item'); if(it){ sel=+it.dataset.ix; choose(); } });
    ov.addEventListener('click',e=>{ if(e.target===ov) close(); });
    document.addEventListener('keydown',e=>{ if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){ e.preventDefault(); ov.hidden?open():close(); } });
  }

  // 4) KPI count-up (yalniz tam sayilar; %/ondalik/"—" atlanir; reduced-motion'da kapali)
  function animateVal(el){
    if(el.dataset.counted) return; const raw=el.textContent.trim();
    if(!/^\d{1,3}(\.\d{3})*$/.test(raw) && !/^\d+$/.test(raw)){ el.dataset.counted='1'; return; }
    const target=parseInt(raw.replace(/\./g,''),10); el.dataset.counted='1';
    if(!(target>0) || reduce) return;
    const dur=520, t0=performance.now();
    const step=(t)=>{ const p=Math.min(1,(t-t0)/dur); const val=Math.round(target*(1-Math.pow(1-p,3)));
      el.textContent=val.toLocaleString('tr-TR'); if(p<1)requestAnimationFrame(step); else el.textContent=raw; };
    requestAnimationFrame(step);
  }
  function setupCountUp(){
    const c=document.getElementById('content'); if(!c)return;
    const scan=()=>c.querySelectorAll('.kpi .v').forEach(animateVal);
    new MutationObserver(scan).observe(c,{childList:true,subtree:true}); scan();
  }

  document.addEventListener('DOMContentLoaded',()=>{ try{setupGroups();}catch(_){}
    try{setupPalette();}catch(_){} try{setupCountUp();}catch(_){} });
})();
