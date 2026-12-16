/**
 * The ExportMveOpenTideYaml mutation returns one `message` string. Preflight warnings are appended
 * by the backend as "\nWarnings:\n- <path>: <text>" lines. Split them so the UI can show them as a
 * list instead of burying them in a toast. Pure string handling; no schema change.
 */
export type ExportMessage = { summary: string; warnings: string[] };

export const splitExportMessage = (message?: string | null): ExportMessage => {
  const text = String(message ?? '');
  const marker = text.search(/\r?\n?Warnings:\s*(\r?\n|$)/);
  if (marker < 0) return { summary: text.trim(), warnings: [] };
  const summary = text.slice(0, marker).trim();
  const tail = text.slice(marker).replace(/^\s*Warnings:\s*/, '');
  const warnings = tail
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line.startsWith('- '))
    .map((line) => line.slice(2).trim())
    .filter(Boolean);
  return { summary, warnings };
};
