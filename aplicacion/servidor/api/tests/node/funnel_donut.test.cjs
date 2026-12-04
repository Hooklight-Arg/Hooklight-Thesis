const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(path.resolve(__dirname,'../../../../grafana/plugins/hooklight-donut-panel/module.js'),'utf8');
const exported={};
vm.runInNewContext(source,{Intl,System:{register(dependencies,factory){
 const module=factory((key,value)=>{exported[key]=value;});
 module.setters[0]({PanelPlugin:class {constructor(component){this.component=component;}}});
 module.setters[1]({createElement:(type,props,...children)=>({type,props,children})});
 module.setters[2]({useTheme2:()=>({isDark:false,colors:{text:{primary:'#17324d'}}})});
 module.execute();
}}});
function frame(verify,guard){return [{fields:[{name:'Verify',type:'number',values:[verify]},{name:'Guard',type:'number',values:[guard]}]}];}

test('usage shares use visible totals with exact product colors',()=>{
 const result=exported.segments(frame(24,20));
 assert.equal(result[0].name,'Verify');assert.equal(result[0].color,'#18b98b');
 assert.equal(result[1].name,'Guard');assert.equal(result[1].color,'#244b70');
 assert.equal(result[0].value,24);assert.equal(result[1].value,20);
 assert.ok(Math.abs(result[0].fraction+result[1].fraction-1)<1e-12);
});
test('null hidden products do not become zero usage or invented shares',()=>{
 assert.equal(exported.segments(frame(null,null)).length,0);
 const one=exported.segments(frame(24,null));
 assert.equal(one.length,1);assert.equal(one[0].fraction,1);
 assert.equal(exported.segments(frame(NaN,Infinity)).length,0);
});
test('single product produces a complete finite ring without effects',()=>{
 const result=exported.plugin.component({data:{series:frame(24,null)},width:300,height:200});
 const text=JSON.stringify(result);
 assert.ok(text.includes('100%'));assert.ok(!/NaN|Infinity|gradient|filter|animation|transition|boxShadow/.test(text));
 const ring=exported.ring(-Math.PI/2,Math.PI*1.5);
 assert.equal((ring.match(/A82/g)||[]).length,2);
 assert.equal((ring.match(/A52/g)||[]).length,2);
});
test('unknown and nonnumeric fields never expose their values in the visual',()=>{
 const fields=[...frame(24,20)[0].fields,{name:'email',type:'string',values:['private@example.test']}];
 const result=exported.plugin.component({data:{series:[{fields}]},width:300,height:200});
 assert.ok(!JSON.stringify(result).includes('private@example.test'));
});
