// Reporter: junta los hallazgos anotados y el resultado de cada caso en dos JSON estables,
// que la Pasada #2 compara contra la #1 (scripts/comparar-pasadas.js).
const fs = require('node:fs');
const path = require('node:path');

class ReporteHallazgos {
  constructor({ salida }) { this.salida = salida; this.casos = []; this.hallazgos = []; }

  onTestEnd(test, resultado) {
    const id = `${path.basename(test.location.file)} › ${test.titlePath().slice(3).join(' › ')}`;
    this.casos.push({ id, estado: resultado.status, duracionMs: resultado.duration,
      error: resultado.error ? String(resultado.error.message || '').split('\n')[0].slice(0, 300) : null });
    for (const nota of test.annotations.filter(a => a.type === 'hallazgo')) {
      this.hallazgos.push({ caso: id, ...JSON.parse(nota.description) });
    }
  }

  onEnd(resultado) {
    fs.mkdirSync(this.salida, { recursive: true });
    const orden = { critico: 0, alto: 1, medio: 2, bajo: 3 };
    this.hallazgos.sort((a, b) => orden[a.severidad] - orden[b.severidad] || a.caso.localeCompare(b.caso));
    this.casos.sort((a, b) => a.id.localeCompare(b.id));
    fs.writeFileSync(path.join(this.salida, 'casos.json'), JSON.stringify({ estado: resultado.status, casos: this.casos }, null, 2));
    fs.writeFileSync(path.join(this.salida, 'hallazgos.json'), JSON.stringify(this.hallazgos, null, 2));
    const cuenta = s => this.hallazgos.filter(h => h.severidad === s).length;
    console.log(`\nHallazgos: ${cuenta('critico')} críticos · ${cuenta('alto')} altos · ${cuenta('medio')} medios · ${cuenta('bajo')} bajos → ${this.salida}`);
  }
}

module.exports = ReporteHallazgos;
