// Cache das versões antigas do app, que guardava todas as contas (com senha)
// no navegador. Hoje só é lido para importar os treinos ao criar a conta nova.
const LEGACY_KEY = 'fitsaas_personal_v1_db';

const list = (value) => (Array.isArray(value) ? value : []);

export function normalizeState(state) {
  const profile = state?.profile || {};
  return {
    profile: {
      nome: profile.nome || 'Usuario',
      objetivo: profile.objetivo || 'Hipertrofia',
      meta_semanal: Number(profile.meta_semanal || 4),
      altura: profile.altura ? Number(profile.altura) : null,
      peso: profile.peso ? Number(profile.peso) : null,
      idade: profile.idade ? Number(profile.idade) : null,
      criado_em: profile.criado_em || today(),
    },
    workout_plans: list(state?.workout_plans).map((plan) => ({
      id: plan.id || createId('plan'),
      nome: plan.nome || 'Treino',
      tipo: plan.tipo || 'A',
      created_at: plan.created_at || today(),
    })),
    exercises: list(state?.exercises).map((exercise) => ({
      id: exercise.id || createId('exercise'),
      plan_id: exercise.plan_id,
      nome: exercise.nome || 'Exercicio',
      grupo: exercise.grupo || 'Geral',
      series: Number(exercise.series || 3),
      reps: String(exercise.reps || '8-12'),
      created_at: exercise.created_at || today(),
    })),
    load_logs: list(state?.load_logs).map((log) => ({
      id: log.id || createId('log'),
      exercise_id: log.exercise_id,
      peso_kg: Number(log.peso_kg || 0),
      reps: Number(log.reps || 0),
      data: log.data || today(),
      timestamp: log.timestamp || Date.now(),
    })),
    measurements: list(state?.measurements).map((measurement) => ({
      id: measurement.id || createId('measurement'),
      data: measurement.data || today(),
      peso: measurement.peso ?? null,
      altura: measurement.altura ?? null,
      peito: measurement.peito ?? null,
      cintura: measurement.cintura ?? null,
      braco: measurement.braco ?? null,
      coxa: measurement.coxa ?? null,
      panturrilha: measurement.panturrilha ?? null,
      timestamp: measurement.timestamp || Date.now(),
    })),
  };
}

function readLegacy() {
  try {
    const db = JSON.parse(localStorage.getItem(LEGACY_KEY));
    return list(db?.users).length ? db : null;
  } catch {
    return null;
  }
}

function writeLegacy(db) {
  if (db.users.length) localStorage.setItem(LEGACY_KEY, JSON.stringify(db));
  else localStorage.removeItem(LEGACY_KEY);
}

/** Remove do navegador as senhas em texto puro deixadas pela versão antiga.
 * Devolve true se ainda há dados antigos para importar. */
export function scrubLegacyPasswords() {
  localStorage.removeItem('fitsaas_session_user');
  const db = readLegacy();
  if (!db) return false;
  writeLegacy({ ...db, users: db.users.map(({ senha, ...user }) => user) });
  return true;
}

function splitLegacy(email) {
  const db = readLegacy();
  const user = db?.users.find((item) => sameEmail(item.email, email));
  if (!user) return null;

  const isMine = (item) => (item.user_id || db.users[0].id) === user.id;
  const planIds = new Set(list(db.workout_plans).filter(isMine).map((plan) => plan.id));
  const pick = (mine) => ({
    workout_plans: list(db.workout_plans).filter((item) => isMine(item) === mine),
    exercises: list(db.exercises).filter((item) => planIds.has(item.plan_id) === mine),
    load_logs: list(db.load_logs).filter((item) => isMine(item) === mine),
    measurements: list(db.measurements).filter((item) => isMine(item) === mine),
  });
  return {
    mine: pick(true),
    rest: { users: db.users.filter((item) => item !== user), ...pick(false) },
  };
}

export function readLegacyData(email) {
  return splitLegacy(email)?.mine || null;
}

export function removeLegacyData(email) {
  const legacy = splitLegacy(email);
  if (legacy) writeLegacy(legacy.rest);
}

function sameEmail(a, b) {
  return String(a || '').trim().toLowerCase() === String(b || '').trim().toLowerCase();
}

export function createId(prefix = 'id') {
  return `${prefix}_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
}

export function today() {
  return new Date().toISOString().slice(0, 10);
}
