const { chromium } = require('playwright'); const fs=require('fs');
const font=(n,f)=>`@font-face{font-family:'${n}';src:url(data:font/ttf;base64,${fs.readFileSync(f).toString('base64')})}`;
const css=`<style>${font('D','FYP-Display.ttf')}${font('T','FYP-Text.ttf')}*{margin:0}body{background:transparent}</style>`;
const hex=(cx,cy,r)=>[...Array(6)].map((_,i)=>{const a=(60*i-90)*Math.PI/180;return `${(cx+r*Math.cos(a)).toFixed(1)},${(cy+r*Math.sin(a)).toFixed(1)}`}).join(' ');
const NAVY='#0F1A3A', CREAM='#F4EFE6', BLUE='#4A93FF';
function honey(r,cx,cy,n,dir){let s='';const w=Math.sqrt(3)*r;
 for(let row=-n;row<=n;row++)for(let col=0;col<n;col++){const x=cx+dir*(col*w+(Math.abs(row)%2?w/2:0)), y=cy+row*1.5*r;
  const d=Math.hypot(col,row); if(d>n-0.5) continue; const op=Math.max(0.05,0.5-d*0.075);
  s+=`<polygon points="${hex(x,y,r*0.9)}" fill="${d===0?BLUE:'none'}" stroke="${BLUE}" stroke-width="${r*0.09}" stroke-opacity="${op.toFixed(2)}" stroke-linejoin="round"/>`;}return s;}
const badge=(S,bg)=>`<svg xmlns="http://www.w3.org/2000/svg" width="${S}" height="${S}" viewBox="0 0 800 800">${bg?`<rect width="800" height="800" fill="${NAVY}"/>`:''}
 <polygon points="${hex(400,400,bg?300:380)}" fill="${BLUE}" stroke="${BLUE}" stroke-width="30" stroke-linejoin="round"/>
 <polygon points="${hex(400,400,bg?258:330)}" fill="${NAVY}" stroke="${NAVY}" stroke-width="20" stroke-linejoin="round"/>
 <text x="400" y="400" dy=".35em" text-anchor="middle" font-family="D" font-size="${bg?236:300}" fill="${CREAM}" letter-spacing="4">FYP</text></svg>`;
// Banner: safe area for all devices is centre 1546x423 (x 507-2053, y 508.5-931.5)
const banner=`<svg xmlns="http://www.w3.org/2000/svg" width="2560" height="1440" viewBox="0 0 2560 1440">
 <rect width="2560" height="1440" fill="${NAVY}"/>${honey(78,2140,720,7,1)}${honey(78,420,720,5,-1)}
 <text font-family="D" fill="${CREAM}" font-size="150" x="1280" y="690" text-anchor="middle" letter-spacing="2">FOREVER YOUTH <tspan fill="${BLUE}">PASTOR</tspan></text>
 <text font-family="T" fill="${CREAM}" font-size="52" x="1280" y="790" text-anchor="middle">Faith, love and the power of compounding</text>
 <text font-family="T" fill="${CREAM}" fill-opacity=".7" font-size="38" x="1280" y="862" text-anchor="middle">with Jeremy Herr · 22 years a youth pastor</text></svg>`;
(async()=>{const b=await chromium.launch();const p=await b.newPage();
 const shot=async(svg,w,h,out,type='png',omit=true)=>{await p.setViewportSize({width:w,height:h});await p.setContent(css+svg);await p.evaluate(()=>document.fonts.ready);await p.waitForTimeout(200);
  if(out.includes('measure')){return}
  await p.screenshot({path:out,type,omitBackground:omit,...(type==='jpeg'?{quality:93}:{})});};
 await p.setViewportSize({width:2560,height:1440});await p.setContent(css+banner);await p.evaluate(()=>document.fonts.ready);
 console.log(JSON.stringify(await p.evaluate(()=>[...document.querySelectorAll('text')].map(t=>{const r=t.getBBox();return [Math.round(r.x),Math.round(r.y),Math.round(r.x+r.width),Math.round(r.y+r.height)]}))));
 await shot(banner,2560,1440,'fyp-youtube-banner-2560x1440.jpg','jpeg',false);
 await shot(badge(800,true),800,800,'fyp-youtube-picture-800.png','png',false);
 await shot(badge(150,false).replace('width="150" height="150"','width="150" height="150"'),150,150,'fyp-youtube-watermark-150.png');
 await b.close();})();
