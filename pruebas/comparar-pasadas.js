// Compara dos pasadas de QA (casos y hallazgos). Cualquier diferencia se lista y el proceso sale con código 1.
// Uso: node comparar-pasadas.js pasada-1 pasada-2
const fs = require('node:fs');
const path = require('node:path');

const [a, b] = process.argv.slice(2);
if (!a || !b) { console.error('Uso: node comparar-pasadas.js <pasada-base> <pasada-nueva>'); process.exit(2); }
const leer = (pasada, archivo) => JSON.parse(fs.readFileSync(path.resolve(__dirname, '../outputs/qa', pasada, archivo), 'utf8'));
// Lo que cambia entre corridas sin ser una diferencia de producto: números, fechas, correos y códigos generados.
const normal = t => String(t || '').replace(/[\w.+-]+@[\w.-]+/g, '<correo>').replace(/HL-[A-F0-9]{20}/gi, '<codigo>')
  .replace(/\d{1,2}\/\d{1,2}(\/\d{2,4})?( a las)? ?\d{1,2}:\d{2}(:\d{2})?/g, '<fecha>').replace(/\d+/g, '#');

const casos = p => new Map(leer(p, 'casos.json').casos.map(c => [normal(c.id), c.estado]));
const hallazgos = p => new Set(leer(p, 'hallazgos.json').map(h => `${h.severidad} | ${h.dimension} | ${normal(h.caso)} | ${normal(h.titulo)}`));

const diferencias = [];
const [ca, cb] = [casos(a), casos(b)];
for (const [id, estado] of ca) {
  if (!cb.has(id)) diferencias.push(`Caso que ya no corre: ${id}`);
  else if (cb.get(id) !== estado) diferencias.push(`Caso con otro resultado: ${id} (${estado} → ${cb.get(id)})`);
}
for (const id of cb.keys()) if (!ca.has(id)) diferencias.push(`Caso nuevo: ${id} (${cb.get(id)})`);
const [ha, hb] = [hallazgos(a), hallazgos(b)];
for (const h of ha) if (!hb.has(h)) diferencias.push(`Hallazgo que desapareció: ${h}`);
for (const h of hb) if (!ha.has(h)) diferencias.push(`Hallazgo nuevo: ${h}`);

const informe = [`# Comparación ${a} → ${b}`, '', diferencias.length ? `**${diferencias.length} diferencias. Frenar y revisar.**` : '**Sin diferencias.**', '',
  ...diferencias.map(d => `- ${d}`)].join('\n');
fs.writeFileSync(path.resolve(__dirname, '../outputs/qa', b, `comparacion-con-${a}.md`), informe + '\n');
console.log(informe);
process.exit(diferencias.length ? 1 : 0);
