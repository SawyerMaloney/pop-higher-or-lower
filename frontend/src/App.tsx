import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { makeGuess, saveScore, startGame } from "./api/client";
import type { CountryPublic } from "./api/client";

interface Slot {
  country: CountryPublic;
  roundsOnScreen: number;
  revealedPopulation: number | null;
  outcome: "winner" | "loser" | null;
}

const freshSlot = (country: CountryPublic): Slot => ({
  country,
  roundsOnScreen: 0,
  revealedPopulation: null,
  outcome: null,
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
          return { ...slot, outcome: null };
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
    } catch (err) {
      setSaveMessage(err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="page">
      <h1>Higher or Lower?</h1>
      <p>Pick the country with the higher population.</p>
      <div className="score">Score: {score}</div>

      {error && <p className="error" role="alert">{error}</p>}
      {loading && <p>Loading…</p>}

      <main className="pair">
        {slots.map((slot, i) => (
          <button
            key={slot.country.id}
            type="button"
            className={`card${slot.outcome ? ` ${slot.outcome}` : ""}`}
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
        <section className="game-over">
          <h2>Game over</h2>
          <p>
            Final score: <strong>{score}</strong>
          </p>
          <form onSubmit={onSaveScore}>
            <label>
              Your name to save your score:{" "}
              <input
                type="text"
                maxLength={100}
                required
                value={playerName}
                onChange={(e) => setPlayerName(e.target.value)}
              />
            </label>{" "}
            <button type="submit" disabled={saving || saveMessage !== null}>
              Save score
            </button>
          </form>
          {saveMessage && <p role="status">{saveMessage}</p>}
          <button type="button" onClick={() => void loadGame()}>
            Play again
          </button>
        </section>
      )}
    </div>
  );
}
