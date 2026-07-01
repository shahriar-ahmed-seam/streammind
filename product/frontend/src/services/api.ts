import axios from "axios";

const BASE_URL = process.env.REACT_APP_API_URL || "http://localhost:8000";
// Events are handled by a separate microservice (Kafka producer) on port 8001.
const EVENT_URL = process.env.REACT_APP_EVENT_API_URL || "http://localhost:8001";

const api = axios.create({
  baseURL: BASE_URL,
  timeout: 10_000,
  headers: { "Content-Type": "application/json" },
});

const eventApi = axios.create({
  baseURL: EVENT_URL,
  timeout: 8_000,
  headers: { "Content-Type": "application/json" },
});

// ── Types ─────────────────────────────────────────────────────────────────────

export interface Movie {
  movie_id: string;
  title: string;
  genres: string[];
  year?: number;
  score: number;
  popularity_score?: number;
  avg_rating?: number;
  reason?: string;
}

export interface RecommendResponse {
  user_id: string;
  recommendations: Movie[];
  model_variant: string;
  latency_ms: number;
  cache_hit: boolean;
}

export interface TrendingResponse {
  movies: Movie[];
  count: number;
}

export interface HealthResponse {
  status: string;
  redis_connected: boolean;
  faiss_ready: boolean;
  models_loaded: boolean;
  index_size: number;
}

export interface ABAssignmentResponse {
  user_id: string;
  assignments: Record<string, string>;
}

export type EventType =
  | "watch_movie"
  | "click_movie"
  | "rate_movie"
  | "search_movie";

// ── Helpers ───────────────────────────────────────────────────────────────────

/** Build temporal context the ranking model expects (cyclical hour / day). */
function buildContext(): Record<string, number> {
  const now = new Date();
  return {
    hour_of_day: now.getHours(),
    day_of_week: now.getDay(),
  };
}

// ── Recommendation API (port 8000) ─────────────────────────────────────────────

export async function getRecommendations(
  userId: string,
  numRecs = 20,
  context: Record<string, string | number> = {}
): Promise<RecommendResponse> {
  const { data } = await api.post<RecommendResponse>("/recommend", {
    user_id: userId,
    limit: numRecs,
    context: { ...buildContext(), ...context },
    exclude_watched: true,
  });
  return data;
}

export async function getTrending(limit = 20): Promise<TrendingResponse> {
  const { data } = await api.get<TrendingResponse>("/trending", {
    params: { limit },
  });
  return data;
}

export async function getHealth(): Promise<HealthResponse> {
  const { data } = await api.get<HealthResponse>("/health");
  return data;
}

export async function getMetrics(): Promise<string> {
  const { data } = await api.get<string>("/metrics", {
    headers: { Accept: "text/plain" },
  });
  return data;
}

export async function getABAssignment(
  userId: string
): Promise<ABAssignmentResponse> {
  const { data } = await api.get<ABAssignmentResponse>(
    `/ab-test/assignment/${encodeURIComponent(userId)}`
  );
  return data;
}

export async function getUserHistory(userId: string): Promise<{
  user_id: string;
  watch_count_7d: number;
  avg_rating: number;
  last_active?: string;
}> {
  const { data } = await api.get(
    `/user/${encodeURIComponent(userId)}/history`
  );
  return data;
}

// ── Event API (port 8001) ───────────────────────────────────────────────────────

interface TrackEventOptions {
  rating?: number;
  watchDurationSec?: number;
  query?: string;
  sessionId?: string;
  metadata?: Record<string, unknown>;
}

/**
 * Publish a user interaction event to the Event Service, which forwards it to
 * Kafka. Fire-and-forget: failures are swallowed so UX is never blocked.
 */
export async function trackEvent(
  eventType: EventType,
  userId: string,
  itemId: string | number,
  options: TrackEventOptions = {}
): Promise<void> {
  try {
    await eventApi.post("/events", {
      user_id: userId,
      event_type: eventType,
      item_id: String(itemId),
      rating: options.rating,
      watch_duration_sec: options.watchDurationSec,
      query: options.query,
      session_id: options.sessionId,
      metadata: options.metadata ?? {},
    });
  } catch {
    /* non-blocking telemetry */
  }
}

/** Track an A/B conversion event against the recommendation service. */
export async function trackABEvent(
  userId: string,
  experiment: string,
  eventType: "impression" | "click" | "watch",
  itemId?: string
): Promise<void> {
  try {
    await api.post("/ab-test/track", null, {
      params: {
        user_id: userId,
        experiment,
        event_type: eventType,
        item_id: itemId,
      },
    });
  } catch {
    /* non-blocking */
  }
}

export default api;
