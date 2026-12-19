const { chromium } = require('playwright'); const fs=require('fs');
const font=(n,f)=>`@font-face{font-family:'${n}';src:url(data:font/ttf;base64,${fs.readFileSync(f).toString('base64')})}`;
const css=`<style>${font('D','FYP-Display.ttf')}${font('T','FYP-Text.ttf')}*{margin:0;box-sizing:border-box}body{background:transparent}</style>`;
const hex=(cx,cy,r)=>[...Array(6)].map((_,i)=>{const a=(60*i-90)*Math.PI/180;return `${(cx+r*Math.cos(a)).toFixed(1)},${(cy+r*Math.sin(a)).toFixed(1)}`}).join(' ');
const NAVY='#0F1A3A', CREAM='#F4EFE6', BLUE='#4A93FF', BLUED='#2F6BFF';
const badge=`<svg xmlns="http://www.w3.org/2000/svg" width="800" height="800" viewBox="0 0 800 800">
 <polygon points="${hex(400,400,380)}" fill="${BLUE}" stroke="${BLUE}" stroke-width="30" stroke-linejoin="round"/>
 <polygon points="${hex(400,400,330)}" fill="${NAVY}" stroke="${NAVY}" stroke-width="20" stroke-linejoin="round"/>
 <text x="400" y="400" dy=".35em" text-anchor="middle" font-family="D" font-size="300" fill="${CREAM}" letter-spacing="4">FYP</text></svg>`;
function honey(W,H,r,ox,oy,n){ // growing cluster of hex outlines, bottom-right: compounding
  let s='';const w=Math.sqrt(3)*r;
  for(let row=0;row<n;row++)for(let col=0;col<n;col++){const x=W-ox-col*w-(row%2?w/2:0), y=H-oy-row*1.5*r;
    const d=Math.hypot(col,row); if(d>n-1) continue; const op=Math.max(0.06,0.55-d*0.08);
    s+=`<polygon points="${hex(x,y,r*0.9)}" fill="${row+col===0?BLUE:'none'}" stroke="${BLUE}" stroke-width="${r*0.09}" stroke-opacity="${op.toFixed(2)}" stroke-linejoin="round"/>`;}
  return s;}
const cover=S=>`<svg xmlns="http://www.w3.org/2000/svg" width="${S}" height="${S}" viewBox="0 0 1000 1000">
 <rect width="1000" height="1000" fill="${NAVY}"/>${honey(1000,1000,70,40,40,6)}
 <text font-family="D" fill="${CREAM}" font-size="232" x="70" y="330">FOREVER</text>
 <text font-family="D" fill="${CREAM}" font-size="232" x="70" y="545">YOUTH</text>
 <text font-family="D" fill="${BLUE}" font-size="232" x="70" y="760">PASTOR</text>
 <text font-family="T" fill="${CREAM}" font-size="40" x="74" y="860">Faith, love and the power of compounding</text>
 <text font-family="T" fill="${CREAM}" fill-opacity=".7" font-size="34" x="74" y="915">with Jeremy Herr</text></svg>`;
(async()=>{
 const b=await chromium.launch(); const p=await b.newPage();
 const shot=async(svg,w,h,out,type='png',omit=true)=>{await p.setViewportSize({width:w,height:h});await p.setContent(css+svg);await p.evaluate(()=>document.fonts.ready);await p.waitForTimeout(200);await p.screenshot({path:out,type,omitBackground:omit,...(type==='jpeg'?{quality:92}:{})});};
 fs.writeFileSync('badge.svg',badge);
 await shot(badge,800,800,'badge.png');
 await shot(cover(1400),1400,1400,'cover-1400.jpg','jpeg',false);
 await shot(cover(3000),3000,3000,'cover-3000.png','png',false);
 await b.close();})();
