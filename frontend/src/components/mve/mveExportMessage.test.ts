import { splitExportMessage } from './mveExportMessage';

describe('splitExportMessage', () => {
  test('plain message has no warnings', () => {
    expect(splitExportMessage('YAML generated')).toEqual({ summary: 'YAML generated', warnings: [] });
  });

  test('backend "Warnings:" suffix is split into one entry per bullet', () => {
    const msg = 'YAML preview (nothing saved, draft unchanged)\nWarnings:\n- time_window_logic.max_total_span_ms: legacy default 800 ms\n- node_config.x: kept as-is';
    expect(splitExportMessage(msg)).toEqual({
      summary: 'YAML preview (nothing saved, draft unchanged)',
      warnings: ['time_window_logic.max_total_span_ms: legacy default 800 ms', 'node_config.x: kept as-is'],
    });
  });

  test('empty, null and undefined are safe', () => {
    expect(splitExportMessage(undefined)).toEqual({ summary: '', warnings: [] });
    expect(splitExportMessage(null)).toEqual({ summary: '', warnings: [] });
    expect(splitExportMessage('')).toEqual({ summary: '', warnings: [] });
  });

  test('a warnings header with no bullets yields no warnings', () => {
    expect(splitExportMessage('Done\nWarnings:')).toEqual({ summary: 'Done', warnings: [] });
  });

  test('a warning that itself contains a colon or dash is kept whole', () => {
    expect(splitExportMessage('Done\nWarnings:\n- a.b: x - y: z').warnings).toEqual(['a.b: x - y: z']);
  });
});
