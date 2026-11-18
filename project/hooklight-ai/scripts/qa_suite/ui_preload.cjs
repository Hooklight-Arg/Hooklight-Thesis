// Optional browser override for machines without Edge. Never changes assertions.
const {chromium}=require('playwright');
if(process.env.HOOKLIGHT_QA_BROWSER){
  const launch=chromium.launch.bind(chromium);
  chromium.launch=options=>launch({...options,channel:undefined,executablePath:process.env.HOOKLIGHT_QA_BROWSER});
}
