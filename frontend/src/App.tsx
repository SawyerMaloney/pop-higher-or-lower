import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { getTopScores, makeGuess, saveScore, startGame } from "./api/client";
import type { CountryPublic, ScoreRead } from "./api/client";

interface Slot {
  country: CountryPublic;
  roundsOnScreen: number;
  revealedPopulation: number | null;
  outcome: "winner" | "loser" | null;
  selected: boolean;
}

const freshSlot = (country: CountryPublic): Slot => ({
  country,
  roundsOnScreen: 0,
  revealedPopulation: null,
  outcome: null,
  selected: false,
});

const fmt = (n: number) => n.toLocaleString("en-US");

export default function App() {
  const [slots, setSlots] = useState<Slot[]>([]);
  const [score, setScore] = useState(0);
  const [locked, setLocked] = useState(false);
  const [gameOver, setGameOver] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [playerName, setPlayerName] = useState("");
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [leaderboard, setLeaderboard] = useState<ScoreRead[]>([]);
  const [leaderboardError, setLeaderboardError] = useState<string | null>(null);

  const loadGame = useCallback(async () => {
    setLoading(true);
    setError(null);
    setGameOver(false);
    setScore(0);
    setLocked(false);
    setSaveMessage(null);
    try {
      const countries = await startGame();
      setSlots(countries.map(freshSlot));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start game");
      setSlots([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadGame();
  }, [loadGame]);

  const loadLeaderboard = useCallback(async () => {
    try {
      setLeaderboard(await getTopScores(10));
      setLeaderboardError(null);
    } catch (err) {
      setLeaderboardError(
        err instanceof Error ? err.message : "Failed to load scores",
      );
    }
  }, []);

  useEffect(() => {
    void loadLeaderboard();
  }, [loadLeaderboard]);

  async function guess(index: number) {
    if (locked || gameOver || slots.length !== 2) return;
    const selected = slots[index];
    const other = slots[1 - index];
    setLocked(true);
    setError(null);

    let result;
    try {
      result = await makeGuess({
        selected_country_id: selected.country.id,
        other_country_id: other.country.id,
        selected_rounds_on_screen: selected.roundsOnScreen,
        other_rounds_on_screen: other.roundsOnScreen,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Guess failed");
      setLocked(false);
      return;
    }

    // Reveal both populations and mark winner/loser.
    setSlots((prev) =>
      prev.map((slot, i) => {
        const source = i === index ? result.selected : result.other;
        const isWinner = result.correct ? i === index : i !== index;
        return {
          ...slot,
          revealedPopulation: source.population,
          outcome: isWinner ? "winner" : "loser",
          selected: i === index,
        };
      }),
    );

    if (!result.correct) {
      setGameOver(true); // locked stays true
      return;
    }

    setScore((s) => s + 1);

    // Both cards completed another round; the replacement takes over from
    // the longest-on-screen card (server decides, ties go to the loser).
    // The card that stays keeps its revealed population and incremented age.
    const replacedId = result.replaced_country_id ?? other.country.id;
    const replacement = result.replacement;
    setSlots((prev) =>
      prev.map((slot) => ({
        ...slot,
        roundsOnScreen: slot.roundsOnScreen + 1,
      })),
    );
    window.setTimeout(() => {
      setSlots((prev) =>
        prev.map((slot) => {
          if (slot.country.id === replacedId && replacement) {
            return freshSlot(replacement);
          }
          return { ...slot, outcome: null, selected: false };
        }),
      );
      setLocked(false);
    }, 1400);
  }

  async function onSaveScore(event: FormEvent) {
    event.preventDefault();
    const name = playerName.trim();
    if (!name || saving) return;
    setSaving(true);
    setSaveMessage(null);
    try {
      await saveScore({ player_name: name, streak: score });
      setSaveMessage(`Score saved. Thanks, ${name}!`);
      void loadLeaderboard();
    } catch (err) {
      setSaveMessage(err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="app">
      <header className="hud">
        <div className="title">Higher or Lower?</div>
        <div className="score-pill">Score {score}</div>
      </header>

      {error && (
        <div className="banner" role="alert">
          <span>{error}</span>
          <button type="button" onClick={() => void loadGame()}>
            Retry
          </button>
        </div>
      )}

      <main className="pair">
        {slots.length === 0 && (
          <div className="pair-message">
            {loading ? "Loading…" : "No countries loaded."}
          </div>
        )}
        <div className="vs" aria-hidden="true">VS</div>
        {slots.map((slot, i) => (
          <button
            key={slot.country.id}
            type="button"
            className={`card${slot.outcome ? ` ${slot.outcome}` : ""}${slot.selected ? " selected" : ""}`}
            disabled={locked || gameOver}
            aria-label={`${slot.country.name} — guess higher`}
            onClick={() => guess(i)}
          >
            <img
              src={`/${slot.country.flag_file_path}`}
              alt={`Flag of ${slot.country.name}`}
            />
            <span className="name">{slot.country.name}</span>
            <span className="population">
              {slot.revealedPopulation === null
                ? "?"
                : fmt(slot.revealedPopulation)}
            </span>
            <span className="hint">Select if higher</span>
          </button>
        ))}
      </main>

      {gameOver && (
        <div className="overlay">
          <section className="sheet" aria-label="Game over">
            <h2>Game over</h2>
            <p className="final-score">
              Final score: <strong>{score}</strong>
            </p>
            <form onSubmit={onSaveScore}>
              <label>
                Your name to save your score
                <input
                  type="text"
                  maxLength={100}
                  required
                  value={playerName}
                  onChange={(e) => setPlayerName(e.target.value)}
                />
              </label>
              <button type="submit" disabled={saving || saveMessage !== null}>
                Save score
              </button>
            </form>
            {saveMessage && <p className="save-message" role="status">{saveMessage}</p>}

            <section className="leaderboard" aria-label="Top scores">
              <h3>Top scores</h3>
              {leaderboardError ? (
                <p className="error" role="alert">{leaderboardError}</p>
              ) : leaderboard.length === 0 ? (
                <p className="empty">No scores yet — be the first.</p>
              ) : (
                <ol>
                  {leaderboard.map((row, i) => (
                    <li key={row.id}>
                      <span className="rank">{i + 1}.</span>
                      <span className="player">{row.player.name}</span>
                      <span className="date">
                        {new Date(row.created_at).toLocaleDateString()}
                      </span>
                      <span className="streak">{row.streak}</span>
                    </li>
                  ))}
                </ol>
              )}
            </section>

            <button
              type="button"
              className="play-again"
              onClick={() => void loadGame()}
            >
              Play again
            </button>
          </section>
        </div>
      )}
    </div>
  );
}
