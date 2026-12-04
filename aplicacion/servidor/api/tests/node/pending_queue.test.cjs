const test=require('node:test'),assert=require('node:assert/strict');
const N=require('../../app/static/operator-navigation.js');
const now=Date.parse('2026-10-22T12:00:00-03:00'),day=86400000;
const at=n=>new Date(now+n*day).toISOString();
function fixture(){return [
 {kind:'organization',id:'A',organization_id:'A',name:'Empresa A',organization_name:'Empresa A',waiting_since:at(-8)},
 {kind:'request',id:'request-A',organization_id:'A',name:'Empresa A',organization_name:'Empresa A',waiting_since:at(-2),review_deadline:at(1),metadata:{review_purpose:'authorization_renewal'}},
 {kind:'intake',id:'intake-A',organization_id:'A',organization_name:'Empresa A',waiting_since:at(-3),state:'correction_requested'},
 ...['one','two'].map(id=>({kind:'revision',id,organization_id:'A',campaign_id:'C',organization_name:'Empresa A',waiting_since:at(-6),metadata:{campaign_name:'Campaña C',approval:id==='two'?{decision:'correction_requested'}:null}})),
 {kind:'campaign',id:'C',campaign_id:'C',organization_id:'A',name:'Campaña C',organization_name:'Empresa A',reason:'campaign_schedule_review',waiting_since:at(-6)},
 {kind:'campaign',id:'healthy',campaign_id:'healthy',organization_id:'A',reason:'live_test_attention',state:'reserved',waiting_since:at(-1)},
 {kind:'campaign',id:'error',campaign_id:'error',organization_id:'B',name:'Campaña error',organization_name:'Empresa B',reason:'live_test_attention',state:'failed_or_uncertain',waiting_since:at(0)},
 {kind:'request',id:'unlinked',organization_id:null,name:'Empresa A',waiting_since:at(-1),metadata:{review_purpose:'new_organization'}}
];}
test('one company and campaign per authoritative identity; keep all decisions and corrections',()=>{
 const rows=fixture(),groups=N.groupReview([...rows,rows[0]],now);
 assert.equal(groups.length,4);const company=groups.find(i=>i.review_key==='organization:A');
 assert.equal(company.sources.length,3);assert.equal(company.review_subtype,'renewal');assert.equal(company.correction_requested,true);
 assert.equal(company.waiting_since,at(-8));assert.equal(company.review_deadline,at(1));
 const campaign=groups.find(i=>i.review_key==='campaign:A:C');assert.equal(campaign.sources.length,3);assert.equal(campaign.kind,'campaign');assert.equal(campaign.id,'C');assert.equal(campaign.name,'Campaña C');assert(campaign.correction_requested);
 assert.equal(N.pendingHref(campaign),'#/campaigns/C');assert.equal(N.reviewType(company),'organizations');
 assert.equal(N.pendingHref(groups.find(i=>i.id==='error')),'#/campaigns/error?tab=problem');
 assert(!groups.some(i=>i.id==='healthy'));assert.equal(groups[0],company);
});
test('do not merge same names without a relationship, or campaigns across tenants',()=>{
 const rows=fixture();rows.push({...rows[3],organization_id:'B'});
 assert.equal(N.groupReview(rows,now).length,5);
 assert.throws(()=>N.groupReview([{kind:'revision',id:'bad'}]),/identificar/);
});
test('two levels combine within a category; corrections and accent-insensitive search intersect',()=>{
 const items=N.groupReview(fixture(),now);
 assert.equal(N.filterReview(items).length,4);assert.equal(N.filterReview(items,{types:['organizations','campaigns']}).length,4);
 assert.equal(N.filterReview(items,{types:['organizations']}).length,2);
 assert.equal(N.filterReview(items,{types:['organizations'],subtypes:['renewal']}).length,1);
 assert.equal(N.filterReview(items,{types:['organizations','campaigns'],subtypes:['renewal','problem']}).length,2);
 assert.equal(N.filterReview(items,{correction:true}).length,2);
 assert.equal(N.filterReview(items,{query:'campana c',correction:true}).length,1);
 assert.equal(N.filterReview(items,{query:'missing'}).length,0);
});
test('approved emails keep a campaign card until the canonical scheduling candidate disappears',()=>{
 const source=fixture().filter(i=>i.kind!=='revision');
 assert(N.groupReview(source,now).some(i=>i.id==='C'));
 assert(!N.groupReview(source.filter(i=>i.reason!=='campaign_schedule_review'),now).some(i=>i.id==='C'));
});
test('filters, stage and compatibility URLs preserve review identity',()=>{
 assert.deepEqual(N.route('#/review?type=organizations,campaigns&sub=renewal,problem&q=valle&correction=1&page=2'),{view:'review',type:'organizations,campaigns',sub:'renewal,problem',query:'valle',correction:'1',page:'2'});
 assert.deepEqual(N.route('#/campaigns/C?tab=review&stage=emails'),{view:'resource',kind:'campaign',id:'C',tab:'review',stage:'emails'});
 assert.throws(()=>N.route('#/campaigns/C?tab=review&stage=send'));
});

test('legacy campaign steps resolve to the new panel without losing their destination',()=>{
 for(const [stage,tab] of [['config',''],['emails','content'],['schedule','schedule']]){
  const r=N.route('#/campaigns/C?tab=review&stage='+stage);
  assert.equal(N.campaignTab(r),tab);
  assert.equal(N.campaignTab(N.route(N.href({kind:'campaign',id:'C'},tab))),tab);
 }
 assert.equal(N.campaignTab(N.route('#/campaigns/C?tab=review')),'review');
 assert.equal(N.campaignTab(N.route('#/campaigns/C?tab=problem')),'problem');
 assert.equal(N.pendingHref({kind:'email',id:'individual'}),'#/emails/individual');
});
