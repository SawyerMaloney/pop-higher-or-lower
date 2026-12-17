import { useEffect, useState } from "react";
import {
  getAfricaCountries,
  getAfricaGame,
  guessAfrica,
  revealAfricaAnswer,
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

function normalizeName(name: string): string {
  return name
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .trim()
    .toLowerCase();
}

function formatHintValue(value: unknown): string {
  if (Array.isArray(value)) return value.join(", ");
  return String(value);
}

export default function AfricaGame() {
  const [visitorId] = useState(getOrCreateVisitorId);
  const [state, setState] = useState<AfricaGameState | null>(null);
  const [pool, setPool] = useState<AfricaCountryOption[]>([]);
  const [guessText, setGuessText] = useState("");
  const [listOpen, setListOpen] = useState(false);
  const [highlight, setHighlight] = useState(-1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [answer, setAnswer] = useState<string | null>(null);
  const [autoHint, setAutoHint] = useState(false);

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

  // A peeked answer belongs to one step only.
  useEffect(() => {
    setAnswer(null);
  }, [state?.current_rank]);

  const matchedCountry = pool.find(
    (c) => normalizeName(c.name) === normalizeName(guessText),
  );

  const filteredPool = pool.filter((c) =>
    normalizeName(c.name).includes(normalizeName(guessText)),
  );

  function pickSuggestion(name: string) {
    setGuessText(name);
    setListOpen(false);
    setHighlight(-1);
  }

  async function onGuess() {
    if (!state || !matchedCountry || busy || complete) return;
    setBusy(true);
    setError(null);
    const prevLevel = state.current_step.hint_level;
    try {
      const next = await guessAfrica(state.game_id, visitorId, matchedCountry.country_id);
      setAutoHint(
        next.last_guess !== null &&
          !next.last_guess.correct &&
          next.current_step.hint_level > prevLevel,
      );
      applyState(next);
      setGuessText("");
      setListOpen(false);
      setHighlight(-1);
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
      setAutoHint(false);
      applyState(await revealAfricaHint(state.game_id, visitorId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Hint failed");
    } finally {
      setBusy(false);
    }
  }

  async function onShowAnswer() {
    if (!state || busy || complete) return;
    setBusy(true);
    setError(null);
    try {
      const res = await revealAfricaAnswer(state.game_id, visitorId);
      setAnswer(res.answer);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reveal the answer");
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
      setAnswer(null);
      setAutoHint(false);
      setGuessText("");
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
                  : `Not ${state.last_guess.guessed_country}.${autoHint ? " Hint revealed." : ""}`}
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
              {state.current_step.hint_level >= 4 && (
                <button
                  type="button"
                  className="africa-button africa-button-show-answer"
                  disabled={busy || complete}
                  onClick={() => void onShowAnswer()}
                >
                  Show answer
                </button>
              )}
              {answer && <p className="africa-answer">Answer: {answer}</p>}
            </section>

            <section className="africa-panel" aria-label="Guess">
              <h2>Next country</h2>
              <form
                className="africa-guess-row"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (listOpen && highlight >= 0 && filteredPool[highlight]) {
                    pickSuggestion(filteredPool[highlight].name);
                    return;
                  }
                  void onGuess();
                }}
              >
                <div className="africa-suggest-wrap">
                  <input
                    aria-label="Next country"
                    type="text"
                    placeholder="Type a country…"
                    autoComplete="off"
                    role="combobox"
                    aria-expanded={listOpen}
                    aria-controls="africa-suggestions"
                    value={guessText}
                    disabled={busy || complete}
                    onChange={(e) => {
                      setGuessText(e.target.value);
                      setListOpen(true);
                      const q = normalizeName(e.target.value);
                      setHighlight(
                        pool.some((c) => normalizeName(c.name).includes(q)) ? 0 : -1,
                      );
                    }}
                    onFocus={() => setListOpen(true)}
                    onBlur={() => setListOpen(false)}
                    onKeyDown={(e) => {
                      if (e.key === "ArrowDown") {
                        e.preventDefault();
                        setListOpen(true);
                        setHighlight((h) =>
                          filteredPool.length
                            ? Math.min(h + 1, filteredPool.length - 1)
                            : h,
                        );
                      } else if (e.key === "ArrowUp") {
                        e.preventDefault();
                        setHighlight((h) => Math.max(h - 1, 0));
                      } else if (e.key === "Escape") {
                        setListOpen(false);
                      } else if (e.key === "Enter") {
                        // Explicit: implicit form submission is blocked
                        // while the Guess button is disabled.
                        e.preventDefault();
                        if (listOpen && highlight >= 0 && filteredPool[highlight]) {
                          pickSuggestion(filteredPool[highlight].name);
                        } else {
                          void onGuess();
                        }
                      }
                    }}
                  />
                  {listOpen && filteredPool.length > 0 && (
                    <ul
                      id="africa-suggestions"
                      className="africa-suggestions"
                      role="listbox"
                      aria-label="Country suggestions"
                    >
                      {filteredPool.map((c, i) => (
                        <li
                          key={c.country_id}
                          role="option"
                          aria-selected={i === highlight}
                          className={i === highlight ? "highlighted" : undefined}
                          onMouseDown={(e) => {
                            e.preventDefault();
                            pickSuggestion(c.name);
                          }}
                          onMouseEnter={() => setHighlight(i)}
                        >
                          {c.name}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
                <button
                  type="button"
                  className="africa-button"
                  disabled={busy || complete || !matchedCountry}
                  onClick={() => void onGuess()}
                >
                  Guess
                </button>
              </form>
              {guessText.trim() && !matchedCountry && (
                <p className="africa-empty">Pick a country from the list.</p>
              )}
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
