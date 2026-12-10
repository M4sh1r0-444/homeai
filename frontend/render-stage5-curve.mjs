import {readFileSync,writeFileSync} from 'node:fs';
import {chromium} from 'playwright';
const path='../docs/test-reports/evidence/';
const data=JSON.parse(readFileSync(path+'t11-curve.json','utf8')),rows=data.samples;
const lo=Math.floor(Math.min(...rows.flatMap(r=>[r.Tin,r.Tout,r.Tset])))-1,hi=Math.ceil(Math.max(...rows.flatMap(r=>[r.Tin,r.Tout,r.Tset])))+1;
const x=i=>70+i/(rows.length-1)*850,y=v=>60+(hi-v)/(hi-lo)*290;
const lines=[['Tin','Indoor temperature','#14685f'],['Tout','Outdoor temperature','#b98532'],['Tset','Confirmed target','#6a68a1']];
let svg=`<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="520" viewBox="0 0 1000 520"><rect width="1000" height="520" fill="#f5f8f5"/><g font-family="Arial, sans-serif" fill="#1d3836"><text x="60" y="28" font-size="20" font-weight="bold">T11 thermal cycle · seed 42 · 60x</text><text x="60" y="48" font-size="12">Fixed clock + real virtual-device ACK + MySQL · ${rows.length} recorded samples</text>`;
for(let v=lo;v<=hi;v+=2)svg+=`<path d="M70 ${y(v)}H930" stroke="#dce5de"/><text x="30" y="${y(v)+4}" font-size="12">${v}°C</text>`;
lines.forEach(([key,label,color],n)=>{svg+=`<polyline points="${rows.map((r,i)=>`${x(i)},${y(r[key])}`).join(' ')}" fill="none" stroke="${color}" stroke-width="${key==='Tin'?3:2}"/><rect x="${65+n*280}" y="375" width="18" height="3" fill="${color}"/><text x="${90+n*280}" y="381" font-size="14">${label}</text>`;});
const start=Date.parse(rows[0].simulationAt);
for(let i=0;i<rows.length;i+=Math.ceil(rows.length/5)){svg+=`<text x="${x(i)}" y="368" font-size="12">${Math.round((Date.parse(rows[i].simulationAt)-start)/60000)} min</text>`;}
svg+=`<text x="30" y="446" font-size="12">ON</text><text x="30" y="482" font-size="12">OFF</text><path d="M70 490H930" stroke="#91afa0"/><polyline points="${rows.flatMap((r,i)=>i?[`${x(i)},${rows[i-1].power?430:478}`,`${x(i)},${r.power?430:478}`]:[`${x(i)},${r.power?430:478}`]).join(' ')}" fill="none" stroke="#14685f" stroke-width="3"/>`;
for(const t of data.transitions){const i=t.index;svg+=`<circle cx="${x(i)}" cy="${y(rows[i].Tin)}" r="5" fill="#a72d28"/><text x="${Math.min(x(i)+8,840)}" y="${y(rows[i].Tin)-(t.power?18:-24)}" font-size="13" fill="#a72d28">ACK: ${t.power?'ON':'OFF'}</text>`;}
svg+='</g></svg>';
writeFileSync(path+'t11-curve.svg',svg);
const browser=await chromium.launch({channel:'chrome',headless:true});
const page=await browser.newPage({viewport:{width:1000,height:520}});
await page.setContent(`<style>body{margin:0}</style>${svg}`);
await page.screenshot({path:path+'t11-curve.png'});
await browser.close();
process.stdout.write(`Rendered ${rows.length} actual samples and ${data.transitions.length} ACK transitions.\n`);
