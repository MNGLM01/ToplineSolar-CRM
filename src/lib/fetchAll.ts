/**
 * Supabase returns at most 1,000 rows per request. fetchAll asks for one page at a time
 * until a page comes back short, so long lists and Excel reports are never cut off.
 * The query must have a stable order (end it with a unique column such as id).
 * Pass `key` for server functions whose order can tie, so a row is never counted twice.
 */
const PAGE = 1000;
const MAX_PAGES = 200; // 200,000 rows: far beyond this business, stops a runaway loop

export async function fetchAll<T>(
  page: (from: number, to: number) => PromiseLike<{ data: unknown; error: unknown }>,
  key?: (row: T) => string,
): Promise<T[]> {
  const out: T[] = [];
  const seen = new Set<string>();
  for (let i = 0; i < MAX_PAGES; i++) {
    const { data, error } = await page(i * PAGE, i * PAGE + PAGE - 1);
    if (error) throw error;
    const rows = (data ?? []) as T[];
    for (const r of rows) {
      if (key) { const k = key(r); if (seen.has(k)) continue; seen.add(k); }
      out.push(r);
    }
    if (rows.length < PAGE) break;
  }
  return out;
}
