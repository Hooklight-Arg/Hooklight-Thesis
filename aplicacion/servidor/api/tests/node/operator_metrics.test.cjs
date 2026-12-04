const test=require('node:test'),assert=require('node:assert/strict');
const {funnelSvg,percent}=require('../../app/static/operator-metrics.js');
test('funnel displays every canonical stage and supplied percent without recomputing rates',()=>{
 const html=funnelSvg({sent:100,opened:23,clicked:7,sent_percent:100,open_percent:23,click_percent:7});
 for(const label of ['Enviados','Abrieron','Clickearon','100%','23%','7%'])assert(html.includes(label));
 assert.equal((html.match(/class="metrics-funnel-stage /g)||[]).length,3);
 assert(html.includes('role="img"'));
});
test('missing denominator stays N/D while observed zero is zero percent',()=>{
 assert.equal(percent(null),'N/D');assert.equal(percent(0),'0%');
 const html=funnelSvg({sent:0,opened:0,clicked:0,sent_percent:null,open_percent:null,click_percent:null});
 assert.equal((html.match(/N\/D/g)||[]).length,3);
});
