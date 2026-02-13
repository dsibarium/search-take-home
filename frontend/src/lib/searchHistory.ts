export type SearchQuery = {
  /** Raw query string entered by the user. */
  query: string;
  /** Unix timestamp in milliseconds when the query was executed. */
  timestamp: number;
};

export type SearchHistory = SearchQuery[];

export type AddToHistoryOptions = {
  /**
   * Maximum number of entries to keep.
   * Defaults to 10 if not provided.
   */
  maxEntries?: number;
};

/**
 * Add a new query to the existing history and return a new history array.
 *
 * TODO (candidate):
 * - Ignore queries that are empty or only whitespace.
 * - Add the new query as the most recent entry with the current timestamp.
 * - Avoid duplicate *adjacent* queries (if the last query has the same text,
 *   update its timestamp instead of adding a new entry).
 * - Trim the history so it never exceeds `maxEntries` (default 10).
 * - Do not mutate the `history` array; always return a new one.
 */
export function addToHistory(
  history: SearchHistory,
  query: string,
  options: AddToHistoryOptions = {},
): SearchHistory {
  const maxEntries = options.maxEntries ?? 10;
  const trimmed = query.trim();

  // Ignore empty / whitespace-only queries.
  if (!trimmed) {
    return history;
  }

  const now = Date.now();

  // If the most-recent entry has the same text, update its timestamp instead
  // of creating a duplicate adjacent entry.
  if (history.length > 0 && history[0].query === trimmed) {
    return [{ query: trimmed, timestamp: now }, ...history.slice(1)].slice(
      0,
      maxEntries,
    );
  }

  // Prepend the new entry and trim to the maximum size.
  return [{ query: trimmed, timestamp: now }, ...history].slice(0, maxEntries);
}

/**
 * Return recent query strings in most-recent-first order.
 *
 * The history is already ordered newest-first by `addToHistory`, so this
 * simply extracts the `query` field from each entry.
 */
export function getRecentQueries(history: SearchHistory): string[] {
  return history.map((entry) => entry.query);
}
