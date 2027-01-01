export function parseUtcDate(iso: string): Date {
  const trimmed = (iso || '').trim();
  if (!trimmed) return new Date(NaN);
  const hasTz = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(trimmed);
  return new Date(hasTz ? trimmed : `${trimmed}Z`);
}

export function formatLocalTime(iso: string): string {
  try {
    const d = parseUtcDate(iso);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  } catch {
    return '';
  }
}

export function formatLocalDate(iso: string, includeYear = false): string {
  try {
    const d = parseUtcDate(iso);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleDateString([], {
      month: 'short',
      day: 'numeric',
      ...(includeYear ? { year: 'numeric' } : {}),
    });
  } catch {
    return '';
  }
}
