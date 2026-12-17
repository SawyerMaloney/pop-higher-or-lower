import { useEffect, useState } from "react";
import {
  getAfricaCountries,
  getAfricaGame,
  guessAfrica,
  revealAfricaHint,
  startAfricaGame,
} from "./api/client";
import type { AfricaCountryOption, AfricaGameState } from "./api/client";
import "./AfricaGame.css";

const VISITOR_ID_KEY = "pop-higher-or-lower:visitor_id";
const GAME_ID_KEY = "pop-higher-or-lower:africa_game_id";

function getOrCreateVisitorId(): string {
  try {
    let v = localStorage.getItem(VISITOR_ID_KEY);
    if (!v) {
      v = crypto.randomUUID();
      localStorage.setItem(VISITOR_ID_KEY, v);
    }
    return v;
  } catch {
    return crypto.randomUUID();
  }
}

const HINT_LABELS: Record<string, string> = {
  region: "Region",
  population: "Population",
  geography: "Geography",
  neighbors_a: "Neighbors",
  neighbors_b: "Neighbors",
  nearest: "Nearest",
};

function formatHintValue(value: unknown): string {
  if (Array.isArray(value)) return value.join(", ");
  return String(value);
}

export default function AfricaGame() {
  const [visitorId] = useState(getOrCreateVisitorId);
  const [state, setState] = useState<AfricaGameState | null>(null);
  const [pool, setPool] = useState<AfricaCountryOption[]>([]);
  const [selected, setSelected] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const applyState = (next: AfricaGameState) => {
    setState(next);
    try {
      localStorage.setItem(GAME_ID_KEY, next.game_id);
    } catch {
      // storage unavailable; game lasts this page load only
    }
  };

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const countries = await getAfricaCountries();
        if (cancelled) return;
        setPool([...countries].sort((a, b) => a.name.localeCompare(b.name)));
        let stored: string | null = null;
        try {
          stored = localStorage.getItem(GAME_ID_KEY);
        } catch {
          stored = null;
        }
        if (stored) {
          try {
            const existing = await getAfricaGame(stored, visitorId);
            if (!cancelled) applyState(existing);
            return;
          } catch {
            // Stale/unknown game id: fall through and start fresh.
          }
        }
        const fresh = await startAfricaGame(visitorId);
        if (!cancelled) applyState(fresh);
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load the Africa game");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [visitorId]);

  const complete = state?.status === "complete";

  async function onGuess() {
    if (!state || !selected || busy || complete) return;
    setBusy(true);
    setError(null);
    try {
      const next = await guessAfrica(state.game_id, visitorId, Number(selected));
      applyState(next);
      setSelected("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Guess failed");
    } finally {
      setBusy(false);
    }
  }

  async function onHint() {
    if (!state || busy || complete) return;
    setBusy(true);
    setError(null);
    try {
      applyState(await revealAfricaHint(state.game_id, visitorId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Hint failed");
    } finally {
      setBusy(false);
    }
  }

  async function onNewGame() {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      try {
        localStorage.removeItem(GAME_ID_KEY);
      } catch {
        // ignore
      }
      applyState(await startAfricaGame(visitorId));
      setSelected("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start a new game");
    } finally {
      setBusy(false);
    }
  }

  const hints = state ? Object.entries(state.current_step.hints) : [];

  return (
    <div className="app africa-app">
      <header className="hud">
        <div className="wordmark">
          <span className="wm-eyebrow">A population game</span>
          <span className="wm-title">The Africa Game</span>
        </div>
        <div className="score-pill">
          {state
            ? `${state.correct_countries.length}/${state.total_countries}`
            : "…"}
        </div>
      </header>

      <main className="africa-main">
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {!state && !error && <p>Loading…</p>}

        {state && (
          <>
            <p className="africa-progress">
              {complete
                ? "Complete — every country named, largest to smallest."
                : `Country ${state.current_rank} of ${state.total_countries} by land area.`}
            </p>

            {state.last_guess && (
              <p className="africa-feedback" role="status">
                {state.last_guess.correct
                  ? `Correct: ${state.last_guess.guessed_country}`
                  : `Not ${state.last_guess.guessed_country}.`}
              </p>
            )}

            <section className="africa-panel" aria-label="Hints">
              <h2>Hints</h2>
              {hints.length === 0 ? (
                <p className="africa-empty">No hints yet.</p>
              ) : (
                <dl className="africa-hints">
                  {hints.map(([key, value]) => (
                    <div key={key}>
                      <dt>{HINT_LABELS[key] ?? key}</dt>
                      <dd>{formatHintValue(value)}</dd>
                    </div>
                  ))}
                </dl>
              )}
              <button
                type="button"
                className="africa-button"
                disabled={busy || complete || state.current_step.hint_level >= 4}
                onClick={() => void onHint()}
              >
                Hint ({state.current_step.hint_level}/4)
              </button>
            </section>

            <section className="africa-panel" aria-label="Guess">
              <h2>Next country</h2>
              <div className="africa-guess-row">
                <select
                  aria-label="Next country"
                  value={selected}
                  disabled={busy || complete}
                  onChange={(e) => setSelected(e.target.value)}
                >
                  <option value="">Choose a country…</option>
                  {pool.map((c) => (
                    <option key={c.country_id} value={c.country_id}>
                      {c.name}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  className="africa-button"
                  disabled={busy || complete || !selected}
                  onClick={() => void onGuess()}
                >
                  Guess
                </button>
              </div>
              {state.current_step.wrong_guesses.length > 0 && (
                <p className="africa-wrong">
                  Already tried on this one:{" "}
                  {state.current_step.wrong_guesses.join(", ")}
                </p>
              )}
              <button
                type="button"
                className="africa-button africa-button-quiet"
                disabled={busy}
                onClick={() => void onNewGame()}
              >
                New game
              </button>
            </section>

            <section className="africa-panel" aria-label="Correct guesses">
              <h2>Correct so far</h2>
              {state.correct_countries.length === 0 ? (
                <p className="africa-empty">None yet.</p>
              ) : (
                <ol className="africa-correct">
                  {state.correct_countries.map((name) => (
                    <li key={name}>{name}</li>
                  ))}
                </ol>
              )}
            </section>
          </>
        )}
      </main>
    </div>
  );
}
