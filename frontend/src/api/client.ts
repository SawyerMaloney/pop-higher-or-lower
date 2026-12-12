import type { components } from "./schema";

export type CountryPublic = components["schemas"]["CountryPublic"];
export type GuessRequest = components["schemas"]["GuessRequest"];
export type GuessResponse = components["schemas"]["GuessResponse"];
export type ScoreCreate = components["schemas"]["ScoreCreate"];
export type ScoreRead = components["schemas"]["ScoreRead"];

async function parseJson<T>(resp: Response): Promise<T> {
  if (!resp.ok) {
    throw new Error(`Request failed (${resp.status})`);
  }
  return (await resp.json()) as T;
}

export async function startGame(): Promise<CountryPublic[]> {
  return parseJson<CountryPublic[]>(await fetch("/api/game/start"));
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

export async function getTopScores(limit = 10): Promise<ScoreRead[]> {
  return parseJson<ScoreRead[]>(await fetch(`/api/scores/top?limit=${limit}`));
}
