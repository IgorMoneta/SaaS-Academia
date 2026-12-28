import { useCallback, useEffect, useRef, useState } from 'react';

import { api, hasToken, onSessionExpired, setToken } from '../api.js';
import { normalizeState, readLegacyData, removeLegacyData, scrubLegacyPasswords } from './store.js';

const SAVE_DELAY = 350;
const RETRY_DELAY = 5000;

/**
 * Sessão e dados do usuário logado.
 * status: 'loading' | 'offline' | 'anonymous' | 'ready'
 *
 * Só grava depois de ter carregado os dados do servidor, uma gravação por vez,
 * informando a revisão conhecida: um estado antigo nunca sobrescreve um novo.
 */
export function useAccount() {
  const [status, setStatus] = useState(hasToken() ? 'loading' : 'anonymous');
  const [account, setAccount] = useState(null);
  const [db, setDb] = useState(null);
  const [notice, setNotice] = useState('');
  const [saveError, setSaveError] = useState('');

  // sync.current guarda a sessão atual; null quando não há sessão.
  const sync = useRef(null);

  const close = useCallback((message = '') => {
    if (sync.current) window.clearTimeout(sync.current.timer);
    sync.current = null;
    setToken('');
    setAccount(null);
    setDb(null);
    setSaveError('');
    setNotice(message);
    setStatus('anonymous');
  }, []);

  const open = useCallback(({ user, state, revision }) => {
    const normalized = normalizeState(state);
    sync.current = { db: normalized, revision, dirty: false, saving: null, timer: 0 };
    setAccount(user);
    setDb(normalized);
    setSaveError('');
    setStatus('ready');
  }, []);

  const load = useCallback(async () => {
    setStatus('loading');
    try {
      open(await api('/state'));
    } catch (error) {
      if (error.status !== 401) setStatus('offline');
    }
  }, [open]);

  useEffect(() => {
    const hasLegacyData = scrubLegacyPasswords();
    onSessionExpired(() => close('Sua sessao expirou. Entre novamente.'));
    if (hasToken()) load();
    else if (hasLegacyData) {
      setNotice('As contas antigas foram desativadas por seguranca. Crie sua conta de novo com o mesmo email para recuperar os treinos salvos neste navegador, e use uma senha nova.');
    }
  }, [close, load]);

  const flush = useCallback(() => {
    const session = sync.current;
    if (!session) return Promise.resolve();
    window.clearTimeout(session.timer);
    if (session.saving) return session.saving;
    if (!session.dirty) return Promise.resolve();

    const schedule = (delay) => {
      window.clearTimeout(session.timer);
      session.timer = window.setTimeout(flush, delay);
    };

    const save = async () => {
      const sent = session.db;
      session.dirty = false;
      try {
        const { revision } = await api('/state', { method: 'PUT', body: { state: sent, revision: session.revision } });
        session.revision = revision;
        if (sync.current === session) setSaveError('');
      } catch (error) {
        if (sync.current !== session) return;
        session.dirty = true;
        if (error.status === 409) {
          try {
            const latest = await api('/state');
            if (sync.current !== session) return;
            const remote = normalizeState(latest.state);
            if (JSON.stringify(remote) === JSON.stringify(normalizeState(sent))) {
              // A gravação anterior chegou ao servidor, só a resposta se perdeu.
              session.revision = latest.revision;
              session.dirty = session.db !== sent;
              setSaveError('');
            } else {
              open(latest);
              setNotice('Seus dados foram alterados em outro dispositivo ou aba. Carregamos a versao mais recente; confira se sua ultima alteracao aparece.');
            }
            return;
          } catch {
            // Cai no aviso abaixo e tenta de novo.
          }
        }
        if (sync.current !== session) return;
        const permanent = error.status === 413 || error.status === 422;
        setSaveError(permanent ? error.message : 'Alteracoes ainda nao salvas. Tentando novamente...');
        if (!permanent) schedule(RETRY_DELAY);
        session.failed = true;
      }
    };

    session.failed = false;
    session.saving = save().finally(() => {
      session.saving = null;
      if (sync.current === session && session.dirty && !session.failed) schedule(SAVE_DELAY);
    });
    return session.saving;
  }, [open]);

  const update = useCallback(
    (updater) => {
      const session = sync.current;
      if (!session) return;
      session.db = updater(session.db);
      session.dirty = true;
      setDb(session.db);
      window.clearTimeout(session.timer);
      session.timer = window.setTimeout(flush, SAVE_DELAY);
    },
    [flush]
  );

  useEffect(() => {
    const warn = (event) => {
      if (sync.current?.dirty || sync.current?.saving) event.preventDefault();
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, []);

  const login = async ({ email, senha }) => {
    const session = await api('/auth/login', { method: 'POST', body: { email, senha } });
    setToken(session.token);
    setNotice('');
    open(session);
  };

  /** Cria a conta e devolve true se treinos da versão antiga foram importados. */
  const register = async ({ email, senha, profile }) => {
    const legacy = readLegacyData(email);
    const session = await api('/auth/register', {
      method: 'POST',
      body: { email, senha, state: { ...legacy, profile } },
    });
    removeLegacyData(email);
    setToken(session.token);
    setNotice(legacy ? 'Importamos os treinos que estavam salvos neste navegador.' : '');
    open(session);
    return Boolean(legacy?.workout_plans.length);
  };

  const logout = async () => {
    // Se já havia uma gravação em curso, a segunda chamada envia o restante.
    await flush();
    await flush();
    if (sync.current?.dirty && !window.confirm('Ha alteracoes nao salvas que serao perdidas. Sair mesmo assim?')) return;
    if (!sync.current) return;
    const revoke = api('/auth/logout', { method: 'POST' }).catch(() => {});
    close();
    await revoke;
  };

  return {
    status,
    account,
    db,
    notice,
    saveError,
    update,
    login,
    register,
    logout,
    retry: load,
    forget: () => close(),
    dismissNotice: () => setNotice(''),
  };
}
