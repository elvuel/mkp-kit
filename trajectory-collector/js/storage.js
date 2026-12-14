/* Trajectory Collector - localStorage persistence for sessions and settings. */
(function () {
  'use strict';
  const TC = (window.TC = window.TC || {});

  const SESSIONS_KEY = 'mkp.trajectory.sessions.v1';
  const PROFILES_KEY = 'mkp.trajectory.profiles.v1';
  const SETTINGS_KEY = 'mkp.trajectory.settings.v1';
  const SCHEMA = 'mkp-trajectory-session/1';
  const MAX_SESSIONS = 8;
  const MAX_PROFILES = 8;
  const MAX_TOTAL_BYTES = 1200000;
  const MAX_SAMPLES_PER_SESSION = 3000;

  let memorySessions = null; /* fallback when localStorage is unavailable */
  let memoryProfiles = null;
  let memorySettings = null;

  function ls() {
    try {
      return window.localStorage;
    } catch (e) {
      return null;
    }
  }

  function downsample(samples, maxN) {
    if (!samples || samples.length <= maxN) return samples || [];
    const out = [];
    const stride = samples.length / maxN;
    for (let i = 0; i < maxN; i++) out.push(samples[Math.floor(i * stride)]);
    out[out.length - 1] = samples[samples.length - 1];
    return out;
  }

  function loadSessions() {
    const store = ls();
    if (!store) return memorySessions || [];
    try {
      const raw = store.getItem(SESSIONS_KEY);
      if (!raw) return [];
      const arr = JSON.parse(raw);
      return Array.isArray(arr) ? arr : [];
    } catch (e) {
      return [];
    }
  }

  function persist(arr, key, setMem) {
    const store = ls();
    if (!store) {
      setMem(arr);
      return false;
    }
    try {
      store.setItem(key, JSON.stringify(arr));
      return true;
    } catch (e) {
      /* quota exceeded: drop the oldest entries until it fits */
      const trimmed = arr.slice();
      while (trimmed.length > 1) {
        trimmed.pop();
        try {
          store.setItem(key, JSON.stringify(trimmed));
          setMem(trimmed);
          return true;
        } catch (e2) {
          /* keep trimming */
        }
      }
      setMem(trimmed);
      return false;
    }
  }

  function saveSession(session) {
    const arr = loadSessions();
    arr.unshift(session);
    let stored = arr.slice(0, MAX_SESSIONS);
    if (JSON.stringify(stored).length > MAX_TOTAL_BYTES) {
      stored = stored.map((s) => {
        const samples = s.samples || [];
        if (samples.length > MAX_SAMPLES_PER_SESSION) {
          const copy = Object.assign({}, s, {
            samples: downsample(samples, MAX_SAMPLES_PER_SESSION),
            storageNote: 'raw samples decimated for localStorage; export the full session before clearing browser data',
          });
          return copy;
        }
        return s;
      });
    }
    const ok = persist(stored, SESSIONS_KEY, (a) => { memorySessions = a; });
    return { stored, ok };
  }

  function deleteSession(id) {
    const arr = loadSessions().filter((s) => s.id !== id);
    persist(arr, SESSIONS_KEY, (a) => { memorySessions = a; });
    return arr;
  }

  /* In-place patch of a stored session (used by the inline rename); keeps the
     list order and never duplicates the entry the way saveSession would. */
  function updateSession(id, patch) {
    const arr = loadSessions();
    const i = arr.findIndex((s) => s.id === id);
    if (i < 0) return null;
    arr[i] = Object.assign({}, arr[i], patch);
    persist(arr, SESSIONS_KEY, (a) => { memorySessions = a; });
    return arr[i];
  }

  function loadProfiles() {
    const store = ls();
    if (!store) return memoryProfiles || [];
    try {
      const raw = store.getItem(PROFILES_KEY);
      if (!raw) return [];
      const arr = JSON.parse(raw);
      return Array.isArray(arr) ? arr : [];
    } catch (e) {
      return [];
    }
  }

  function saveProfile(entry) {
    const arr = loadProfiles();
    arr.unshift(entry);
    const stored = arr.slice(0, MAX_PROFILES);
    const ok = persist(stored, PROFILES_KEY, (a) => { memoryProfiles = a; });
    return { stored, ok };
  }

  function deleteProfile(id) {
    const arr = loadProfiles().filter((p) => p.id !== id);
    persist(arr, PROFILES_KEY, (a) => { memoryProfiles = a; });
    return arr;
  }

  /* In-place patch of a stored profile entry (used by the inline rename). */
  function updateProfile(id, patch) {
    const arr = loadProfiles();
    const i = arr.findIndex((p) => p.id === id);
    if (i < 0) return null;
    arr[i] = Object.assign({}, arr[i], patch);
    persist(arr, PROFILES_KEY, (a) => { memoryProfiles = a; });
    return arr[i];
  }

  function loadSettings(defaults) {
    const store = ls();
    let saved = null;
    if (store) {
      try {
        saved = JSON.parse(store.getItem(SETTINGS_KEY) || 'null');
      } catch (e) {
        saved = null;
      }
    } else {
      saved = memorySettings;
    }
    return Object.assign({}, defaults, saved && typeof saved === 'object' ? saved : {});
  }

  function saveSettings(patch) {
    const store = ls();
    let current = {};
    try {
      current = JSON.parse((store && store.getItem(SETTINGS_KEY)) || 'null') || {};
    } catch (e) {
      current = {};
    }
    const next = Object.assign({}, current, patch);
    if (store) {
      try {
        store.setItem(SETTINGS_KEY, JSON.stringify(next));
      } catch (e) {
        memorySettings = next;
      }
    } else {
      memorySettings = next;
    }
    return next;
  }

  TC.storage = {
    SCHEMA,
    MAX_SESSIONS,
    MAX_PROFILES,
    loadSessions,
    saveSession,
    deleteSession,
    updateSession,
    loadProfiles,
    saveProfile,
    deleteProfile,
    updateProfile,
    loadSettings,
    saveSettings,
  };
})();