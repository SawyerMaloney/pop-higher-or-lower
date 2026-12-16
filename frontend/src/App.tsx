import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import {
  claimDailyName,
  getDailyLeaderboard,
  getDailyStatus,
  getLeaderboard,
  getSets,
  guessDaily,
  makeGuess,
  saveScore,
  sendTelemetry,
  startDaily,
  startGame,
} from "./api/client";
import type {
  CountryPublic,
  DailyAttemptRun,
  DailyGuessResponse,
  DailyLeaderboardEntry,
  DailyThemePublic,
  GuessResponse,
  LeaderboardWindow,
  ScoreRead,
  SetRead,
} from "./api/client";

// Daily mode is live by default; VITE_DAILY_ENABLED=false is the kill
// switch. The Daily pill only renders when a theme is scheduled for
// today (Eastern), so it self-hides on unscheduled days.
const DAILY_ENABLED = import.meta.env.VITE_DAILY_ENABLED !== "false";

type Mode = "free" | "daily";

interface DailyAttemptState {
  attemptId: number;
  ranked: boolean;
  totalPairs: number;
  attemptsUsed: number;
}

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

/**
 * Shared slot transition for both modes: a slot whose country survives into
 * the next pair keeps its revealed population and ages one round (free
 * play); a slot whose country is gone takes the next incoming country
 * (free-play replacement, or both slots in daily's disjoint pairs).
 */
function applyNextPair(prev: Slot[], nextPair: CountryPublic[]): Slot[] {
  const incoming = nextPair.filter(
    (c) => !prev.some((s) => s.country.id === c.id),
  );
  return prev.map((slot) => {
    if (nextPair.some((c) => c.id === slot.country.id)) {
      return { ...slot, roundsOnScreen: slot.roundsOnScreen + 1, outcome: null, selected: false };
    }
    const fresh = incoming.shift();
    return fresh ? freshSlot(fresh) : slot;
  });
}

const fmtDuration = (seconds: number) => {
  const s = Math.round(seconds);
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`;
};

const HOW_TO_PLAY_KEY = "pop-higher-or-lower:how-to-play:v1";
const DAILY_INFO_KEY = "pop-higher-or-lower:daily-info:v1";
const VISITOR_ID_KEY = "pop-higher-or-lower:visitor_id";
const SET_KEY = "pop-higher-or-lower:set";

interface SetOption extends SetRead {
  outline: string;
}

// Shown until /api/game/sets answers (and if it ever fails).
const FALLBACK_SETS: SetOption[] = [
  { slug: "world", label: "World", country_count: 207, outline: "/continents/world.svg" },
  { slug: "africa", label: "Africa", country_count: 55, outline: "/continents/africa.svg" },
  { slug: "asia", label: "Asia", country_count: 51, outline: "/continents/asia.svg" },
  { slug: "europe", label: "Europe", country_count: 45, outline: "/continents/europe.svg" },
  { slug: "north-america", label: "North America", country_count: 29, outline: "/continents/north-america.svg" },
  { slug: "south-america", label: "South America", country_count: 12, outline: "/continents/south-america.svg" },
  { slug: "oceania", label: "Oceania", country_count: 15, outline: "/continents/oceania.svg" },
];

function getStoredSet(): string {
  try {
    const v = localStorage.getItem(SET_KEY);
    return v && FALLBACK_SETS.some((s) => s.slug === v) ? v : "world";
  } catch {
    return "world";
  }
}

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

function hasSeenHowToPlay(): boolean {
  try {
    return localStorage.getItem(HOW_TO_PLAY_KEY) !== null;
  } catch {
    return true; // storage unavailable: don't nag every load
  }
}

function hasSeenDailyInfo(): boolean {
  try {
    return localStorage.getItem(DAILY_INFO_KEY) !== null;
  } catch {
    return true;
  }
}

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
  const [showHowToPlay, setShowHowToPlay] = useState(() => !hasSeenHowToPlay());
  const [leaderboard, setLeaderboard] = useState<ScoreRead[]>([]);
  const [boardWindow, setBoardWindow] = useState<LeaderboardWindow>("daily");
  const [boardSet, setBoardSet] = useState<string>(() => getStoredSet());
  const [leaderboardError, setLeaderboardError] = useState<string | null>(null);
  const [visitorId] = useState(getOrCreateVisitorId);
  const [mode, setMode] = useState<Mode>("free");
  const modeRef = useRef<Mode>("free");
  const [dailyAvailable, setDailyAvailable] = useState(false);
  const [dailyTheme, setDailyTheme] = useState<DailyThemePublic | null>(null);
  const [dailyAttempt, setDailyAttempt] = useState<DailyAttemptState | null>(null);
  const dailyAttemptRef = useRef<DailyAttemptState | null>(null);
  const [dailyPerfect, setDailyPerfect] = useState(false);
  const [dailyRank, setDailyRank] = useState<number | null>(null);
  const [dailyPct, setDailyPct] = useState<number | null>(null);
  const [dailyDuration, setDailyDuration] = useState<number | null>(null);
  const [dailyAttemptsUsed, setDailyAttemptsUsed] = useState(0);
  const [dailyAttemptRows, setDailyAttemptRows] = useState<DailyAttemptRun[]>([]);
  // Missed-set game-over sheet dismissed via ×: board shows faded tiles
  // with a centered Play again on top (see .pair.ended).
  const [endedReplay, setEndedReplay] = useState(false);
  const [copiedShare, setCopiedShare] = useState(false);
  const [showDailyInfo, setShowDailyInfo] = useState(false);
  const [setsList, setSetsList] = useState<SetOption[]>(FALLBACK_SETS);
  const [activeSet, setActiveSet] = useState<string>(() => getStoredSet());
  const activeSetRef = useRef<string>(getStoredSet());
  const [showSets, setShowSets] = useState(false);
  const [showLeaderboard, setShowLeaderboard] = useState(false);
  const [showDailyBoard, setShowDailyBoard] = useState(false);
  const [dailyBoard, setDailyBoard] = useState<DailyLeaderboardEntry[]>([]);
  const [dailyBoardError, setDailyBoardError] = useState<string | null>(null);
  const sessionIdRef = useRef<string>(crypto.randomUUID());
  const scoreRef = useRef(0);
  const guessesRef = useRef(0);
  const pageViewedRef = useRef(false);

  const closeHowToPlay = useCallback(() => {
    try {
      localStorage.setItem(HOW_TO_PLAY_KEY, "seen");
    } catch {
      // storage unavailable; modal simply reappears next load
    }
    setShowHowToPlay(false);
  }, []);

  const closeDailyInfo = useCallback(() => {
    try {
      localStorage.setItem(DAILY_INFO_KEY, "seen");
    } catch {
      // storage unavailable; modal simply reappears next load
    }
    setShowDailyInfo(false);
  }, []);

  // First visit to Daily mode: explain it, like the how-to-play modal.
  // Waits until any how-to-play modal has been dismissed so they don't stack.
  useEffect(() => {
    if (mode === "daily" && DAILY_ENABLED && !showHowToPlay && !hasSeenDailyInfo()) {
      setShowDailyInfo(true);
    }
  }, [mode, showHowToPlay]);

  useEffect(() => {
    if (!showDailyInfo) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeDailyInfo();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [showDailyInfo, closeDailyInfo]);

  useEffect(() => {
    if (!showHowToPlay) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeHowToPlay();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [showHowToPlay, closeHowToPlay]);

  const loadSession = useCallback(
    async (
      source: "initial" | "play_again" | "retry" = "initial",
      targetMode: Mode = modeRef.current,
    ) => {
      if (source === "play_again") sessionIdRef.current = crypto.randomUUID();
      scoreRef.current = 0;
      guessesRef.current = 0;
      setLoading(true);
      setError(null);
      setGameOver(false);
      setEndedReplay(false);
      setScore(0);
      setLocked(false);
      setSaveMessage(null);
      setDailyPerfect(false);
      setDailyRank(null);
      setDailyPct(null);
      setDailyDuration(null);
      setDailyAttemptsUsed(0);
      setDailyAttemptRows([]);
      setCopiedShare(false);
      try {
        if (targetMode === "daily" && DAILY_ENABLED) {
          const res = await startDaily({
            visitor_id: visitorId,
            session_id: sessionIdRef.current,
          });
          sessionIdRef.current = res.session_id;
          const attempt: DailyAttemptState = {
            attemptId: res.attempt_id,
            ranked: res.ranked,
            totalPairs: res.total_pairs,
            attemptsUsed: res.attempts_used,
          };
          dailyAttemptRef.current = attempt;
          setDailyAttempt(attempt);
          setDailyTheme(res.theme);
          setSlots(res.slots.map(freshSlot));
        } else {
          dailyAttemptRef.current = null;
          setDailyAttempt(null);
          const { countries } = await startGame(
            sessionIdRef.current,
            source,
            visitorId,
            activeSetRef.current,
          );
          setSlots(countries.map(freshSlot));
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to start game");
        setSlots([]);
      } finally {
        setLoading(false);
      }
    },
    [visitorId],
  );

  useEffect(() => {
    void loadSession();
  }, [loadSession]);

  // Daily availability: no Daily pill unless enabled *and* a theme is
  // scheduled for today (Eastern).
  useEffect(() => {
    if (!DAILY_ENABLED) return;
    let cancelled = false;
    getDailyStatus(visitorId)
      .then((s) => {
        if (cancelled) return;
        if (s.available) {
          setDailyAvailable(true);
          setDailyTheme(s.theme ?? null);
        }
      })
      .catch(() => {
        // Fail closed: hide daily, free play keeps working.
      });
    return () => {
      cancelled = true;
    };
  }, [visitorId]);

  const switchMode = useCallback(
    (next: Mode) => {
      if (next === modeRef.current) return;
      modeRef.current = next;
      setMode(next);
      void loadSession("initial", next);
    },
    [loadSession],
  );

  const selectSet = useCallback(
    (slug: string) => {
      setShowSets(false);
      const changed = slug !== activeSetRef.current;
      activeSetRef.current = slug;
      setActiveSet(slug);
      setBoardSet(slug);
      try {
        localStorage.setItem(SET_KEY, slug);
      } catch {
        // storage unavailable; set simply lasts this session
      }
      if (modeRef.current === "daily" || changed) {
        modeRef.current = "free";
        setMode("free");
        void loadSession("play_again", "free");
      }
    },
    [loadSession],
  );

  useEffect(() => {
    if (!showSets) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setShowSets(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [showSets]);

  useEffect(() => {
    if (!showLeaderboard) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setShowLeaderboard(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [showLeaderboard]);

  useEffect(() => {
    if (!showDailyBoard) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setShowDailyBoard(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [showDailyBoard]);

  useEffect(() => {
    let cancelled = false;
    getSets(visitorId)
      .then((sets) => {
        if (!cancelled && sets.length) {
          setSetsList(
            sets.map((s) => ({ ...s, outline: `/continents/${s.slug}.svg` })),
          );
          // A stored set can vanish (e.g. Second Looks dropped below the
          // minimum pool); fall back to World rather than pointing at a
          // set that no longer exists.
          const current = activeSetRef.current;
          if (current !== "world" && !sets.some((s) => s.slug === current)) {
            activeSetRef.current = "world";
            setActiveSet("world");
            setBoardSet("world");
            try {
              localStorage.setItem(SET_KEY, "world");
            } catch {
              // storage unavailable; lasts this session only
            }
          }
        }
      })
      .catch(() => {
        // Fallback list stays in place.
      });
    return () => {
      cancelled = true;
    };
  }, [visitorId]);

  const loadDailyBoard = useCallback(async () => {
    try {
      setDailyBoard(await getDailyLeaderboard());
      setDailyBoardError(null);
    } catch (err) {
      setDailyBoardError(err instanceof Error ? err.message : "Failed to load daily board");
    }
  }, []);

  useEffect(() => {
    if (gameOver && mode === "daily") void loadDailyBoard();
  }, [gameOver, mode, loadDailyBoard]);

  // Telemetry: page_viewed once, client errors, and a best-effort
  // session_ended beacon on pagehide. Never blocks or breaks gameplay.
  useEffect(() => {
    if (!pageViewedRef.current) {
      pageViewedRef.current = true;
      void sendTelemetry({
        event_type: "page_viewed",
        session_id: sessionIdRef.current,
        visitor_id: visitorId,
        details: {
          path: window.location.pathname,
          viewport: window.innerWidth < 900 ? "mobile" : "desktop",
        },
      });
    }
    const onError = (e: ErrorEvent) => {
      void sendTelemetry({
        event_type: "client_error",
        session_id: sessionIdRef.current,
        visitor_id: visitorId,
        details: { message: e.message, source: e.filename, line: e.lineno },
      });
    };
    const onRejection = (e: PromiseRejectionEvent) => {
      void sendTelemetry({
        event_type: "client_error",
        session_id: sessionIdRef.current,
        visitor_id: visitorId,
        details: { message: String(e.reason) },
      });
    };
    const onPageHide = () => {
      void sendTelemetry(
        {
          event_type: "session_ended",
          session_id: sessionIdRef.current,
          visitor_id: visitorId,
          details: { streak: scoreRef.current, guesses: guessesRef.current },
        },
        { beacon: true },
      );
    };
    window.addEventListener("error", onError);
    window.addEventListener("unhandledrejection", onRejection);
    window.addEventListener("pagehide", onPageHide);
    return () => {
      window.removeEventListener("error", onError);
      window.removeEventListener("unhandledrejection", onRejection);
      window.removeEventListener("pagehide", onPageHide);
    };
  }, []);

  const loadLeaderboard = useCallback(async () => {
    try {
      setLeaderboard(await getLeaderboard(boardWindow, 10, boardSet));
      setLeaderboardError(null);
    } catch (err) {
      setLeaderboardError(
        err instanceof Error ? err.message : "Failed to load scores",
      );
    }
  }, [boardWindow, boardSet]);

  useEffect(() => {
    void loadLeaderboard();
  }, [loadLeaderboard]);

  // The board defaults to the set just played (Second Looks has no
  // board, so it lands on World).
  useEffect(() => {
    if (gameOver && mode === "free") {
      setBoardSet(activeSetRef.current === "missed" ? "world" : activeSetRef.current);
    }
  }, [gameOver, mode]);

  async function guess(index: number) {
    if (locked || gameOver || slots.length !== 2) return;
    const selected = slots[index];
    const other = slots[1 - index];
    setLocked(true);
    setError(null);

    const currentMode = modeRef.current;
    const attempt = dailyAttemptRef.current;
    let result: GuessResponse | DailyGuessResponse;
    try {
      if (currentMode === "daily") {
        if (!attempt) throw new Error("Daily attempt missing — please retry");
        result = await guessDaily({
          attempt_id: attempt.attemptId,
          visitor_id: visitorId,
          selected_country_id: selected.country.id,
        });
      } else {
        result = await makeGuess({
          selected_country_id: selected.country.id,
          other_country_id: other.country.id,
          selected_rounds_on_screen: selected.roundsOnScreen,
          other_rounds_on_screen: other.roundsOnScreen,
          session_id: sessionIdRef.current,
          visitor_id: visitorId,
          streak_before: score,
          set_slug: activeSetRef.current,
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Guess failed");
      setLocked(false);
      return;
    }

    guessesRef.current += 1;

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
      scoreRef.current = result.score;
      setScore(result.score);
      setDailyPerfect(false);
      setDailyPct((result as DailyGuessResponse).better_than_pct ?? null);
      setDailyDuration((result as DailyGuessResponse).duration_seconds ?? null);
      setDailyAttemptsUsed((result as DailyGuessResponse).attempts_used ?? 0);
      setDailyAttemptRows((result as DailyGuessResponse).attempt_rows ?? []);
      // Let the reveal/shake play out before the game-over overlay lands.
      window.setTimeout(() => setGameOver(true), 1200);
      return; // locked stays true; game over
    }

    scoreRef.current = result.score;
    setScore(result.score);

    if (result.finished) {
      // Daily perfect run: every pair answered correctly.
      const dailyResult = result as DailyGuessResponse;
      setDailyPerfect(true);
      setDailyRank(dailyResult.rank ?? null);
      setDailyPct(dailyResult.better_than_pct ?? null);
      setDailyDuration(dailyResult.duration_seconds ?? null);
      setDailyAttemptsUsed(dailyResult.attempts_used ?? 0);
      setDailyAttemptRows(dailyResult.attempt_rows ?? []);
      window.setTimeout(() => setGameOver(true), 1200);
      return; // locked stays true; game over
    }

    // Shared transition: staying slot keeps its revealed population and
    // ages; replaced slot (or both, in daily) takes the incoming country.
    const nextPair = result.next_pair ?? null;
    window.setTimeout(() => {
      if (nextPair) setSlots((prev) => applyNextPair(prev, nextPair));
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
      await saveScore({
        player_name: name,
        streak: score,
        session_id: sessionIdRef.current,
        visitor_id: visitorId,
        ...(activeSetRef.current !== "world"
          ? { set_slug: activeSetRef.current }
          : {}),
      });
      setSaveMessage("Saved ✓");
      void loadLeaderboard();
    } catch (err) {
      setSaveMessage(err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  async function onClaimDailyName(event: FormEvent) {
    event.preventDefault();
    const name = playerName.trim();
    const attempt = dailyAttemptRef.current;
    if (!name || !attempt || saving) return;
    setSaving(true);
    setSaveMessage(null);
    try {
      const res = await claimDailyName(attempt.attemptId, visitorId, name);
      setDailyRank(res.rank ?? dailyRank);
      setSaveMessage(res.rank ? `Saved ✓ — rank #${res.rank} today` : "Saved ✓");
      void loadDailyBoard();
    } catch (err) {
      setSaveMessage(err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  const buildDailyShareText = (): string | null => {
    if (!dailyAttempt || !dailyTheme || !dailyPerfect) return null;
    const total = dailyAttempt.totalPairs;
    const rows = dailyAttemptRows.length
      ? dailyAttemptRows
      : [{ correct_count: score, total_pairs: total, perfect: true }];
    const squares = rows
      .map((r) =>
        r.perfect
          ? "🟩".repeat(r.correct_count)
          : `${"🟩".repeat(r.correct_count)}🟥`,
      )
      .join("\n");
    const tries = dailyAttemptsUsed || rows.length;
    const pct = dailyPct !== null ? ` · Better than ${dailyPct}%` : "";
    const stats = `${score}/${total} · ${tries} ${tries === 1 ? "try" : "tries"}${dailyDuration !== null ? ` · ${fmtDuration(dailyDuration)}` : ""}${pct}`;
    return `Higher or Lower Daily · ${dailyTheme.title}\n${squares}\n${stats}\nhttps://population.deignan.dev`;
  };

  const onCopyResult = async () => {
    const text = buildDailyShareText();
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    setCopiedShare(true);
    window.setTimeout(() => setCopiedShare(false), 2500);
  };

  const renderLeaderboard = () => (
    <section className="leaderboard" aria-label="Top scores">
      <h3>
        Longest streaks —{" "}
        {setsList.find((s) => s.slug === boardSet)?.label ?? "World"}
      </h3>
      <div className="set-board-tabs" role="group" aria-label="Leaderboard set">
        {setsList
          .filter((s) => s.slug !== "missed")
          .map((s) => (
          <button
            key={s.slug}
            type="button"
            className={s.slug === boardSet ? "active" : undefined}
            aria-pressed={s.slug === boardSet}
            onClick={() => setBoardSet(s.slug)}
          >
            {s.label}
          </button>
        ))}
      </div>
      <div className="board-tabs" role="group" aria-label="Leaderboard window">
        {(["daily", "weekly", "all_time"] as const).map((w) => (
          <button
            key={w}
            type="button"
            className={w === boardWindow ? "active" : undefined}
            aria-pressed={w === boardWindow}
            onClick={() => setBoardWindow(w)}
          >
            {w === "all_time" ? "All-time" : w[0].toUpperCase() + w.slice(1)}
          </button>
        ))}
      </div>
      {leaderboardError ? (
        <p className="error" role="alert">{leaderboardError}</p>
      ) : leaderboard.length === 0 ? (
        <p className="empty">
          {boardSet !== "world"
            ? `No ${setsList.find((s) => s.slug === boardSet)?.label ?? "World"} streaks yet. Set the first one.`
            : boardWindow === "daily"
              ? "No streaks yet today. Set the first one."
              : boardWindow === "weekly"
                ? "No streaks yet this week. Set the first one."
                : "No streaks yet. Set the first one."}
        </p>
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
  );

  const renderDailyLeaderboard = () => (
    <section className="leaderboard" aria-label="Today's perfect runs">
      <h3>Today's perfect runs</h3>
      {dailyBoardError ? (
        <p className="error" role="alert">
          {dailyBoardError}
        </p>
      ) : dailyBoard.length === 0 ? (
        <p className="empty">No perfect runs yet today.</p>
      ) : (
        <ol>
          {dailyBoard.map((row, i) => (
            <li key={row.attempt_id}>
              <span className="rank">{i + 1}.</span>
              <span className="player">{row.player_name || "Anonymous"}</span>
              <span className="date">
                {fmtDuration(row.duration_seconds)} · {row.attempts_used}{" "}
                {row.attempts_used === 1 ? "try" : "tries"}
              </span>
              <span className="streak">
                {row.correct_count}/{row.total_pairs}
              </span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );

  return (
    <div className="app">
      <header className="hud">
        <div className="wordmark">
          <span className="wm-eyebrow">A population game</span>
          <span className="wm-title">Higher or Lower</span>
        </div>
        <div className="hud-actions">
          <button
            type="button"
            className="help-button"
            aria-label="How to play"
            onClick={() => setShowHowToPlay(true)}
          >
            ?
          </button>
          {mode === "daily" ? (
            dailyAttempt ? (
              <button
                type="button"
                className={
                  dailyAttempt.ranked ? "score-pill" : "score-pill practice-pill"
                }
                aria-label="View leaderboard"
                onClick={() => {
                  void loadDailyBoard();
                  setShowDailyBoard(true);
                }}
              >
                {`${score}/${dailyAttempt.totalPairs}${
                  dailyAttempt.ranked ? "" : " · Practice"
                }`}
              </button>
            ) : (
              <div className="score-pill">
                {`${score}/${dailyTheme?.pair_count ?? "?"}`}
              </div>
            )
          ) : (
            <button
              type="button"
              className="score-pill"
              aria-label="View leaderboard"
              onClick={() => setShowLeaderboard(true)}
            >
              {`Streak ${score}${
                activeSet !== "world"
                  ? ` · ${setsList.find((s) => s.slug === activeSet)?.label ?? activeSet}`
                  : ""
              }`}
            </button>
          )}
          <button
            type="button"
            className="menu-button"
            aria-label="Choose a set"
            onClick={() => setShowSets(true)}
          >
            <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
              <path
                d="M4 7h16M4 12h16M4 17h16"
                stroke="currentColor"
                strokeWidth="2.4"
                strokeLinecap="round"
                fill="none"
              />
            </svg>
          </button>
        </div>
      </header>

      {DAILY_ENABLED && dailyAvailable && (
        <div className="mode-tabs" role="group" aria-label="Game mode">
          <button
            type="button"
            className={mode === "free" ? "active" : undefined}
            aria-pressed={mode === "free"}
            onClick={() => switchMode("free")}
          >
            Free play
          </button>
          <button
            type="button"
            className={mode === "daily" ? "active" : undefined}
            aria-pressed={mode === "daily"}
            onClick={() =>
              mode === "daily" ? setShowDailyInfo(true) : switchMode("daily")
            }
          >
            Daily{dailyTheme ? ` · ${dailyTheme.title}` : ""}
          </button>
        </div>
      )}

      {error && (
        <div className="banner" role="alert">
          <span>{error}</span>
          <button type="button" onClick={() => void loadSession("retry")}>
            Retry
          </button>
        </div>
      )}

      <main className={`pair${endedReplay ? " ended" : ""}`}>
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
          </button>
        ))}
        {endedReplay && (
          <button
            type="button"
            className="ended-replay"
            onClick={() => void loadSession("play_again", "free")}
          >
            Play again
          </button>
        )}
      </main>

      {showHowToPlay && (
        <div
          className="overlay"
          onClick={(e) => {
            if (e.target === e.currentTarget) closeHowToPlay();
          }}
        >
          <section
            className="sheet how-to-play"
            role="dialog"
            aria-modal="true"
            aria-labelledby="how-to-play-title"
          >
            <h2 id="how-to-play-title">How to play</h2>
            <p className="how-to-intro">
              Tap the country with the higher population. Keep guessing
              until you get one wrong.
            </p>
            <button type="button" className="play-again" autoFocus onClick={closeHowToPlay}>
              Start playing
            </button>
          </section>
        </div>
      )}

      {showLeaderboard && (
        <div
          className="overlay"
          onClick={(e) => {
            if (e.target === e.currentTarget) setShowLeaderboard(false);
          }}
        >
          <section
            className="sheet leaderboard-sheet"
            role="dialog"
            aria-modal="true"
            aria-labelledby="leaderboard-title"
          >
            <button
              type="button"
              className="sheet-close"
              aria-label="Close"
              onClick={() => setShowLeaderboard(false)}
            >
              ×
            </button>
            <h2 id="leaderboard-title">Leaderboard</h2>
            {renderLeaderboard()}
          </section>
        </div>
      )}

      {showSets && (
        <div
          className="overlay"
          onClick={(e) => {
            if (e.target === e.currentTarget) setShowSets(false);
          }}
        >
          <section
            className="sheet sets-sheet"
            role="dialog"
            aria-modal="true"
            aria-labelledby="sets-title"
          >
            <button
              type="button"
              className="sheet-close"
              aria-label="Close"
              onClick={() => setShowSets(false)}
            >
              ×
            </button>
            <h2 id="sets-title">Choose a set</h2>
            <p className="final-score">Pairs drawn only from the countries in the set.</p>
            <div className="sets-grid">
              {setsList.map((s) => (
                <button
                  key={s.slug}
                  type="button"
                  className={s.slug === activeSet ? "set-tile active" : "set-tile"}
                  aria-pressed={s.slug === activeSet}
                  onClick={() => selectSet(s.slug)}
                >
                  <img src={s.outline} alt="" />
                  <span className="set-name">{s.label}</span>
                  <span className="set-count">{s.country_count} countries</span>
                </button>
              ))}
            </div>
          </section>
        </div>
      )}

      {showDailyInfo && (
        <div
          className="overlay"
          onClick={(e) => {
            if (e.target === e.currentTarget) closeDailyInfo();
          }}
        >
          <section
            className="sheet how-to-play"
            role="dialog"
            aria-modal="true"
            aria-labelledby="daily-info-title"
          >
            <h2 id="daily-info-title">Daily game</h2>
            <p className="how-to-intro">
              {dailyTheme ? (
                <>
                  Today's theme: {dailyTheme.title}.
                  <br />
                  <br />
                </>
              ) : null}
              Unlimited tries until you solve it. Get all the pairs correct
              to put your name on the leaderboard.
            </p>
            <button type="button" className="play-again" autoFocus onClick={closeDailyInfo}>
              Start playing
            </button>
          </section>
        </div>
      )}

      {gameOver && mode === "free" && (
        <div className="overlay">
          <section className="sheet game-over-sheet" aria-label="Game over">
            {activeSet === "missed" && (
              <button
                type="button"
                className="sheet-close"
                aria-label="Close"
                title="Close"
                onClick={() => {
                  setGameOver(false);
                  setEndedReplay(true);
                }}
              >
                ×
              </button>
            )}
            <h2>Game over</h2>
            <p className="final-score">
              {score === 1 ? (
                <>You got <strong>1</strong> right</>
              ) : (
                <>You got <strong>{score}</strong> in a row</>
              )}
            </p>
            {activeSet !== "missed" && (
              <>
            <form onSubmit={onSaveScore}>
              <label>
                Name for the leaderboard
                <input
                  type="text"
                  maxLength={100}
                  required
                  value={playerName}
                  onChange={(e) => setPlayerName(e.target.value)}
                />
              </label>
              <button type="submit" disabled={saving || saveMessage !== null}>
                Save streak
              </button>
            </form>
            {saveMessage && <p className="save-message" role="status">{saveMessage}</p>}
            {renderLeaderboard()}
              </>
            )}

            <button
              type="button"
              className="play-again"
              onClick={() => void loadSession("play_again", "free")}
            >
              Play again
            </button>
          </section>
        </div>
      )}

      {showDailyBoard && (
        <div
          className="overlay"
          onClick={(e) => {
            if (e.target === e.currentTarget) setShowDailyBoard(false);
          }}
        >
          <section
            className="sheet daily-sheet"
            role="dialog"
            aria-modal="true"
            aria-labelledby="daily-board-title"
          >
            <button
              type="button"
              className="sheet-close"
              aria-label="Close"
              onClick={() => setShowDailyBoard(false)}
            >
              ×
            </button>
            <h2 id="daily-board-title">Daily leaderboard</h2>
            {renderDailyLeaderboard()}
          </section>
        </div>
      )}

      {gameOver && mode === "daily" && dailyAttempt && (
        <div className="overlay">
          <section className="sheet daily-sheet" aria-label="Daily result">
            <button
              type="button"
              className="sheet-close"
              aria-label="Back to free play"
              title="Back to free play"
              onClick={() => switchMode("free")}
            >
              ×
            </button>
            <h2>
              {dailyPerfect
                ? dailyAttempt.ranked
                  ? "Perfect day!"
                  : "Perfect practice run"
                : "Run over"}
            </h2>
            <p className="final-score">
              You got <strong>{score} of {dailyAttempt.totalPairs}</strong> right
              {dailyTheme ? <> — {dailyTheme.title}</> : null}
            </p>
            {dailyAttempt.ranked && dailyPct !== null && (
              <p className="percentile-line">
                You scored better than <strong>{dailyPct}%</strong> of today's players.
              </p>
            )}
            {dailyAttempt.ranked && dailyPerfect && (
              <button type="button" className="copy-result" onClick={() => void onCopyResult()}>
                {copiedShare ? "Copied ✓" : "Copy result"}
              </button>
            )}

            {dailyAttempt.ranked && dailyPerfect ? (
              <>
                <p className="save-message" role="status">
                  {dailyRank ? `Rank #${dailyRank} today` : "Perfect — on today's board"}
                </p>
                <form onSubmit={onClaimDailyName}>
                  <label>
                    Name for the leaderboard
                    <input
                      type="text"
                      maxLength={100}
                      required
                      value={playerName}
                      onChange={(e) => setPlayerName(e.target.value)}
                    />
                  </label>
                  <button type="submit" disabled={saving || saveMessage !== null}>
                    Save name
                  </button>
                </form>
              </>
            ) : dailyAttempt.ranked ? (
              <p className="muted">
                Attempt {dailyAttemptsUsed || 1} — unlimited tries until you solve it.
              </p>
            ) : (
              <p className="muted">Practice run — doesn't count toward today's board.</p>
            )}
            {saveMessage && <p className="save-message" role="status">{saveMessage}</p>}

            {renderDailyLeaderboard()}

            <button
              type="button"
              className="play-again"
              onClick={() => void loadSession("play_again", "daily")}
            >
              {dailyAttempt.ranked && !dailyPerfect
                ? "Try again"
                : dailyAttempt.ranked
                  ? "Practice again"
                  : "Play again"}
            </button>
          </section>
        </div>
      )}
    </div>
  );
}
