import type { components } from "./schema";

export type CountryPublic = components["schemas"]["CountryPublic"];
export type StartResponse = components["schemas"]["StartResponse"];
export type TelemetryCreate = components["schemas"]["TelemetryCreate"];
export type EventRead = components["schemas"]["EventRead"];
export type GuessRequest = components["schemas"]["GuessRequest"];
export type GuessResponse = components["schemas"]["GuessResponse"];
export type ScoreCreate = components["schemas"]["ScoreCreate"];
export type ScoreRead = components["schemas"]["ScoreRead"];
export type DailyStatusResponse = components["schemas"]["DailyStatusResponse"];
export type DailyStartRequest = components["schemas"]["DailyStartRequest"];
export type DailyStartResponse = components["schemas"]["DailyStartResponse"];
export type DailyGuessRequest = components["schemas"]["DailyGuessRequest"];
export type DailyGuessResponse = components["schemas"]["DailyGuessResponse"];
export type DailyAttemptRun = components["schemas"]["DailyAttemptRun"];
export type DailyNameResponse = components["schemas"]["DailyNameResponse"];
export type DailyLeaderboardEntry = components["schemas"]["DailyLeaderboardEntry"];
export type DailyThemePublic = components["schemas"]["DailyThemePublic"];
export type SetRead = components["schemas"]["SetRead"];
export type AfricaCountryOption = components["schemas"]["AfricaCountryOption"];
export type AfricaGameState = components["schemas"]["AfricaGameStateResponse"];

export async function getAfricaCountries(): Promise<AfricaCountryOption[]> {
  return parseJson<AfricaCountryOption[]>(await fetch("/api/africa/countries"));
}

export async function startAfricaGame(visitorId: string): Promise<AfricaGameState> {
  return parseJson<AfricaGameState>(
    await fetch("/api/africa/games", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ visitor_id: visitorId }),
    }),
  );
}

export async function getAfricaGame(
  gameId: string,
  visitorId: string,
): Promise<AfricaGameState> {
  return parseJson<AfricaGameState>(
    await fetch(`/api/africa/games/${gameId}?visitor_id=${encodeURIComponent(visitorId)}`),
  );
}

export async function guessAfrica(
  gameId: string,
  visitorId: string,
  guessedCountryId: number,
): Promise<AfricaGameState> {
  return parseJson<AfricaGameState>(
    await fetch(`/api/africa/games/${gameId}/guess`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ visitor_id: visitorId, guessed_country_id: guessedCountryId }),
    }),
  );
}

export async function revealAfricaAnswer(
  gameId: string,
  visitorId: string,
): Promise<{ answer: string }> {
  return parseJson<{ answer: string }>(
    await fetch(`/api/africa/games/${gameId}/answer`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ visitor_id: visitorId }),
    }),
  );
}

export async function revealAfricaHint(
  gameId: string,
  visitorId: string,
): Promise<AfricaGameState> {
  return parseJson<AfricaGameState>(
    await fetch(`/api/africa/games/${gameId}/hint`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ visitor_id: visitorId }),
    }),
  );
}

async function parseJson<T>(resp: Response): Promise<T> {
  if (!resp.ok) {
    throw new Error(`Request failed (${resp.status})`);
  }
  return (await resp.json()) as T;
}

export async function startGame(
  sessionId?: string,
  source: "initial" | "play_again" | "retry" = "initial",
  visitorId?: string,
  setSlug?: string,
): Promise<StartResponse> {
  const params = new URLSearchParams({ source });
  if (sessionId) params.set("session_id", sessionId);
  if (visitorId) params.set("visitor_id", visitorId);
  if (setSlug && setSlug !== "world") params.set("set_slug", setSlug);
  return parseJson<StartResponse>(await fetch(`/api/game/start?${params}`));
}

export async function getSets(visitorId?: string): Promise<SetRead[]> {
  const qs = visitorId ? `?visitor_id=${encodeURIComponent(visitorId)}` : "";
  return parseJson<SetRead[]>(await fetch(`/api/game/sets${qs}`));
}

export async function makeGuess(request: GuessRequest): Promise<GuessResponse> {
  return parseJson<GuessResponse>(
    await fetch("/api/game/guess", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
    }),
  );
}

export async function saveScore(payload: ScoreCreate): Promise<ScoreRead> {
  return parseJson<ScoreRead>(
    await fetch("/api/scores/game-over", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  );
}

async function postJson<T>(path: string, payload: unknown): Promise<T> {
  return parseJson<T>(
    await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  );
}

export async function getDailyStatus(visitorId: string): Promise<DailyStatusResponse> {
  return parseJson<DailyStatusResponse>(
    await fetch(`/api/game/daily/status?visitor_id=${encodeURIComponent(visitorId)}`),
  );
}

export async function startDaily(
  payload: DailyStartRequest,
): Promise<DailyStartResponse> {
  return postJson<DailyStartResponse>("/api/game/daily/start", payload);
}

export async function guessDaily(payload: DailyGuessRequest): Promise<DailyGuessResponse> {
  return postJson<DailyGuessResponse>("/api/game/daily/guess", payload);
}

export async function claimDailyName(
  attemptId: number,
  visitorId: string,
  playerName: string,
): Promise<DailyNameResponse> {
  return postJson<DailyNameResponse>(`/api/game/daily/${attemptId}/name`, {
    visitor_id: visitorId,
    player_name: playerName,
  });
}

export async function getDailyLeaderboard(easternDate?: string): Promise<DailyLeaderboardEntry[]> {
  const qs = easternDate ? `?eastern_date=${encodeURIComponent(easternDate)}` : "";
  return parseJson<DailyLeaderboardEntry[]>(await fetch(`/api/game/daily/leaderboard${qs}`));
}

export type LeaderboardWindow = "daily" | "weekly" | "all_time";

export async function getLeaderboard(
  window: LeaderboardWindow = "daily",
  limit = 10,
  setSlug?: string,
): Promise<ScoreRead[]> {
  const setParam =
    setSlug && setSlug !== "world" ? `&set_slug=${encodeURIComponent(setSlug)}` : "";
  return parseJson<ScoreRead[]>(
    await fetch(`/api/scores/leaderboard?window=${window}&limit=${limit}${setParam}`),
  );
}

/** Fire-and-forget telemetry beacon. Never throws into the UI. */
export async function sendTelemetry(
  payload: TelemetryCreate,
  opts: { beacon?: boolean } = {},
): Promise<void> {
  try {
    if (
      opts.beacon &&
      navigator.sendBeacon?.(
        "/api/telemetry",
        new Blob([JSON.stringify(payload)], { type: "application/json" }),
      )
    ) {
      return;
    }
    await fetch("/api/telemetry", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      keepalive: true,
    });
  } catch {
    // Telemetry must never break the game.
  }
}
