/* Share the actual frontend assets across synthetic API browser harnesses.
 * API responses stay owned by each scenario. No external font is downloaded.
 */
const fs = require('node:fs/promises');
const path = require('node:path');
const assets = path.resolve(__dirname, '../../app/static');
const types = {'.js':'application/javascript','.css':'text/css','.html':'text/html',
  '.png':'image/png','.svg':'image/svg+xml','.woff2':'font/woff2','.ico':'image/x-icon'};
async function serveTestAsset(route) {
  const url = new URL(route.request().url());
  if (['fonts.googleapis.com','fonts.gstatic.com'].includes(url.hostname)) {
    await route.abort();
    return true;
  }
  if (!['127.0.0.1','localhost'].includes(url.hostname)) return false;
  if(url.pathname==='/')return false; // Some controller tests own a minimal root document.
  const match = url.pathname.match(/^\/(?:(operator|intake|recupero|assets)\/)?([a-zA-Z0-9._/-]*)$/);
  if (!match) return false;
  const file = match[2] || (match[1] === 'operator' ? 'operator.html' : 'intake.html');
  if(file.split('/').some(part=>part==='..'||part===''))return false;
  const contentType = types[path.extname(file)];
  if (!contentType) return false;
  try {
    const body = await fs.readFile(path.join(assets, file));
    await route.fulfill({status:200,contentType,body});
    return true;
  } catch (error) {
    if (error.code === 'ENOENT') return false;
    throw error;
  }
}
async function toggleTestTheme(page) {
  // Theme preferences moved into the account menu. Use the visible user flow.
  const toggle=page.locator('#theme-toggle'),account=page.locator('#account-button');
  const opened=!(await toggle.isVisible());
  if(opened)await account.click();
  await toggle.click();
  if(opened&&await account.getAttribute('aria-expanded')==='true')await account.click();
}
module.exports = {serveTestAsset,toggleTestTheme};
