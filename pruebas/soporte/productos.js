// Uso real de Verify y Guard por API, respetando el freno anti-abuso por IP (espera Retry-After).
const { api } = require('./sesion');

const CONSULTA = { consultation_type: 'email', sender: 'Soporte <aviso@banco-falso.example>', subject: 'Último aviso',
  content: 'Tu cuenta será suspendida hoy. Ingresá en el enlace y confirmá tu clave para evitar el bloqueo.',
  links: ['https://banco-falso.example/verificar'], attachment_names: [], voluntary_submission: true };
const CORREO = { sender: 'Banco Seguro <alertas@banco-seguro-verificacion.example>', subject: 'Acción requerida: verificá tu cuenta',
  body: 'Detectamos un acceso inusual. Ingresá tu contraseña en el siguiente enlace dentro de las próximas 2 horas o tu cuenta será bloqueada.',
  links: ['https://banco-seguro-verificacion.example/login'], attachments: [] };

// Pausas cortas (freno anti-abuso por IP o límite de seguridad por minuto): se espera Retry-After y se reintenta.
// Las cuotas (semanal, mensual o diaria) devuelven un Retry-After largo y se devuelven tal cual.
const esPausaCorta = r => r.status === 429 && (Number(r.headers.get('retry-after')) || 0) <= 90;

async function conFreno(llamada) {
  for (let intento = 0; intento < 40; intento++) {
    const r = await llamada();
    if (!esPausaCorta(r)) return r;
    await new Promise(res => setTimeout(res, (Number(r.headers.get('retry-after')) || 5) * 1000 + 500));
  }
  throw new Error('La pausa corta no se liberó.');
}

const consultarVerify = token => conFreno(() => api('/v1/verify/consultations', { metodo: 'POST', token, cuerpo: CONSULTA }));
const analizarGuard = (token, cabeceras = {}) => conFreno(() => api('/v1/emails/analyze', { metodo: 'POST', token, cuerpo: CORREO, cabeceras }));

module.exports = { CONSULTA, CORREO, consultarVerify, analizarGuard, esPausaCorta };
