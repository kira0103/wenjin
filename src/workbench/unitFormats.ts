import type { UnitFormatSpan, UnitPuaMark } from './api';

export type FormatStyleId = UnitFormatSpan['style'];

export const FORMAT_STYLES: { id: FormatStyleId; label: string; className: string }[] = [
  { id: 'small', label: '小字', className: 'unit-fmt-small' },
  { id: 'xsmall', label: '小小字', className: 'unit-fmt-xsmall' },
  { id: 'kai', label: '楷体', className: 'unit-fmt-kai' },
  { id: 'fangsong', label: '仿宋', className: 'unit-fmt-fangsong' },
  { id: 'hei', label: '黑体', className: 'unit-fmt-hei' },
];

const STYLE_IDS = new Set<string>(FORMAT_STYLES.map((style) => style.id));

export function normalizeFormats(formats: UnitFormatSpan[] | undefined, length: number): UnitFormatSpan[] {
  const items = (formats || [])
    .filter((item) => item && STYLE_IDS.has(item.style) && Number.isFinite(item.start) && Number.isFinite(item.end) && item.end > item.start)
    .map((item) => ({
      start: Math.max(0, Math.min(length, Math.trunc(item.start))),
      end: Math.max(0, Math.min(length, Math.trunc(item.end))),
      style: item.style,
    }))
    .filter((item) => item.end > item.start)
    .sort((left, right) => left.start - right.start || left.end - right.end);
  const result: UnitFormatSpan[] = [];
  for (const item of items) {
    const last = result[result.length - 1];
    if (!last) { result.push({ ...item }); continue; }
    if (last.style === item.style && item.start <= last.end) {
      last.end = Math.max(last.end, item.end);
      continue;
    }
    const start = Math.max(item.start, last.end);
    if (start < item.end) result.push({ start, end: item.end, style: item.style });
  }
  return result;
}

export function applyFormat(
  formats: UnitFormatSpan[] | undefined,
  length: number,
  start: number,
  end: number,
  style: FormatStyleId | null,
): UnitFormatSpan[] {
  const begin = Math.max(0, Math.min(start, length));
  const finish = Math.max(0, Math.min(end, length));
  if (finish <= begin) return normalizeFormats(formats, length);
  const result: UnitFormatSpan[] = [];
  for (const span of normalizeFormats(formats, length)) {
    if (span.end <= begin || span.start >= finish) { result.push(span); continue; }
    if (span.start < begin) result.push({ start: span.start, end: begin, style: span.style });
    if (span.end > finish) result.push({ start: finish, end: span.end, style: span.style });
  }
  if (style) result.push({ start: begin, end: finish, style });
  return normalizeFormats(result, length);
}

export function cpLength(text: string): number {
  let count = 0;
  for (let index = 0; index < text.length; index++) {
    if ((text.codePointAt(index) || 0) > 0xffff) index++;
    count++;
  }
  return count;
}

export function utf16ToCodePoint(text: string, offset: number): number {
  let count = 0;
  for (let index = 0; index < offset && index < text.length; index++) {
    if ((text.codePointAt(index) || 0) > 0xffff) index++;
    count++;
  }
  return count;
}

export function codePointToUtf16(text: string, offset: number): number {
  if (offset <= 0) return 0;
  let count = 0;
  for (let index = 0; index < text.length; index++) {
    if (count === offset) return index;
    if ((text.codePointAt(index) || 0) > 0xffff) index++;
    count++;
  }
  return text.length;
}

export function adjustFormatsForEdit(
  formats: UnitFormatSpan[] | undefined,
  oldText: string,
  newText: string,
): UnitFormatSpan[] {
  const oldChars = Array.from(oldText);
  const newChars = Array.from(newText);
  const length = Math.min(oldChars.length, newChars.length);
  let prefix = 0;
  while (prefix < length && oldChars[prefix] === newChars[prefix]) prefix++;
  let suffix = 0;
  while (suffix < length - prefix && oldChars[oldChars.length - 1 - suffix] === newChars[newChars.length - 1 - suffix]) suffix++;
  if (prefix === oldChars.length && prefix === newChars.length) return normalizeFormats(formats, oldChars.length);
  const removed = oldChars.length - prefix - suffix;
  const inserted = newChars.length - prefix - suffix;
  const delta = inserted - removed;
  const mapPoint = (point: number) => {
    if (point <= prefix) return point;
    if (point >= prefix + removed) return point + delta;
    return prefix + Math.min(inserted, point - prefix);
  };
  const adjusted = (formats || []).map((span) => ({ start: mapPoint(span.start), end: mapPoint(span.end), style: span.style }))
    .filter((span) => span.end > span.start);
  return normalizeFormats(adjusted, newChars.length);
}

export function isPuaCode(code: number): boolean {
  return code >= 0xe000 && code <= 0xf8ff;
}

export function isCjkCode(code: number): boolean {
  return (code >= 0x3400 && code <= 0x9fff) || (code >= 0x20000 && code <= 0x2fa1f) || (code >= 0xf900 && code <= 0xfaff);
}

export function puaDeletionPositions(oldText: string, newText: string): number[] {
  const oldChars = Array.from(oldText);
  const newChars = Array.from(newText);
  const length = Math.min(oldChars.length, newChars.length);
  let prefix = 0;
  while (prefix < length && oldChars[prefix] === newChars[prefix]) prefix++;
  let suffix = 0;
  while (suffix < length - prefix && oldChars[oldChars.length - 1 - suffix] === newChars[newChars.length - 1 - suffix]) suffix++;
  const middleOld = oldChars.slice(prefix, oldChars.length - suffix);
  const middleNew = newChars.slice(prefix, newChars.length - suffix);
  if (!middleNew.length && middleOld.some((char) => isPuaCode(char.codePointAt(0) || 0))) return [prefix];
  return [];
}

export function normalizePuaMarks(marks: UnitPuaMark[] | undefined, length: number): UnitPuaMark[] {
  const items = (marks || [])
    .filter((mark) => mark && Number.isFinite(mark.start) && Number.isFinite(mark.end) && mark.end > mark.start)
    .map((mark) => ({
      start: Math.max(0, Math.min(length, Math.trunc(mark.start))),
      end: Math.max(0, Math.min(length, Math.trunc(mark.end))),
    }))
    .filter((mark) => mark.end > mark.start)
    .sort((left, right) => left.start - right.start || left.end - right.end);
  const result: UnitPuaMark[] = [];
  for (const mark of items) {
    const last = result[result.length - 1];
    if (last && mark.start <= last.end) {
      last.end = Math.max(last.end, mark.end);
      continue;
    }
    result.push({ ...mark });
  }
  return result;
}

export function adjustPuaMarksForEdit(
  marks: UnitPuaMark[] | undefined,
  oldText: string,
  newText: string,
): UnitPuaMark[] {
  const oldChars = Array.from(oldText);
  const newChars = Array.from(newText);
  const length = Math.min(oldChars.length, newChars.length);
  let prefix = 0;
  while (prefix < length && oldChars[prefix] === newChars[prefix]) prefix++;
  let suffix = 0;
  while (suffix < length - prefix && oldChars[oldChars.length - 1 - suffix] === newChars[newChars.length - 1 - suffix]) suffix++;
  if (prefix === oldChars.length && prefix === newChars.length) return normalizePuaMarks(marks, oldChars.length);
  const removed = oldChars.length - prefix - suffix;
  const inserted = newChars.length - prefix - suffix;
  const delta = inserted - removed;
  const mapPoint = (point: number) => {
    if (point <= prefix) return point;
    if (point >= prefix + removed) return point + delta;
    return prefix + Math.min(inserted, point - prefix);
  };
  const adjusted = (marks || [])
    .map((mark) => ({ start: mapPoint(mark.start), end: mapPoint(mark.end) }))
    .filter((mark) => {
      if (mark.end <= mark.start) return false;
      for (let index = mark.start; index < mark.end; index++) {
        const code = (newChars[index] || '').codePointAt(0) || 0;
        if (code >= 0xe000 && code <= 0xf8ff) return false;
      }
      return true;
    });
  // PUA → 普通字的新编辑也要立即生成绿色标记。
  const middleOld = oldChars.slice(prefix, oldChars.length - suffix);
  const middleNew = newChars.slice(prefix, newChars.length - suffix);
  if (middleOld.length && middleNew.length) {
    const addForPair = (oldIndex: number, newIndex: number) => {
      const oldCode = oldChars[oldIndex].codePointAt(0) || 0;
      const newCode = newChars[newIndex].codePointAt(0) || 0;
      if (isPuaCode(oldCode) && isCjkCode(newCode)) {
        adjusted.push({ start: newIndex, end: newIndex + 1 });
      }
    };
    if (middleOld.length === middleNew.length) {
      for (let index = 0; index < middleNew.length; index++) addForPair(prefix + index, prefix + index);
    } else {
      // 一个 PUA 被替换时，只标记真正对应的一个字，避免把同时插入的标点也标绿。
      for (let index = 0; index < middleOld.length; index++) {
        if (!isPuaCode(oldChars[prefix + index].codePointAt(0) || 0)) continue;
        const target = Math.min(middleNew.length - 1, Math.round(index * middleNew.length / middleOld.length));
        let chosen = -1;
        if (isCjkCode(middleNew[target].codePointAt(0) || 0)) chosen = target;
        for (let distance = 1; chosen < 0 && distance < middleNew.length; distance++) {
          for (const candidate of [target - distance, target + distance]) {
            if (candidate >= 0 && candidate < middleNew.length && isCjkCode(middleNew[candidate].codePointAt(0) || 0)) { chosen = candidate; break; }
          }
        }
        if (chosen >= 0) addForPair(prefix + index, prefix + chosen);
      }
    }
  }
  return normalizePuaMarks(adjusted, newChars.length);
}

export function formatSegmentsWithPua(
  content: string,
  formats: UnitFormatSpan[] | undefined,
  puaMarks: UnitPuaMark[] | undefined,
): { text: string; style?: FormatStyleId; puaReplaced?: boolean }[] {
  const chars = Array.from(content);
  const fSpans = normalizeFormats(formats, chars.length);
  const pSpans = normalizePuaMarks(puaMarks, chars.length);
  const points = new Set<number>([0, chars.length]);
  for (const span of fSpans) { points.add(span.start); points.add(span.end); }
  for (const span of pSpans) { points.add(span.start); points.add(span.end); }
  const ordered = Array.from(points).sort((left, right) => left - right);
  let formatIndex = 0;
  let markIndex = 0;
  const segments: { text: string; style?: FormatStyleId; puaReplaced?: boolean }[] = [];
  for (let index = 0; index < ordered.length - 1; index++) {
    const start = ordered[index];
    const end = ordered[index + 1];
    if (end <= start) continue;
    while (formatIndex < fSpans.length && fSpans[formatIndex].end <= start) formatIndex++;
    while (markIndex < pSpans.length && pSpans[markIndex].end <= start) markIndex++;
    const format = fSpans[formatIndex] && fSpans[formatIndex].start <= start ? fSpans[formatIndex] : undefined;
    const marked = pSpans[markIndex] && pSpans[markIndex].start <= start;
    segments.push({ text: chars.slice(start, end).join(''), style: format?.style, puaReplaced: marked || undefined });
  }
  return segments;
}

export function formatSegments(content: string, formats: UnitFormatSpan[] | undefined): { text: string; style?: FormatStyleId }[] {
  const chars = Array.from(content);
  const spans = normalizeFormats(formats, chars.length);
  const segments: { text: string; style?: FormatStyleId }[] = [];
  let cursor = 0;
  for (const span of spans) {
    if (span.start > cursor) segments.push({ text: chars.slice(cursor, span.start).join('') });
    segments.push({ text: chars.slice(span.start, span.end).join(''), style: span.style });
    cursor = span.end;
  }
  if (cursor < chars.length) segments.push({ text: chars.slice(cursor).join('') });
  return segments;
}

const PUA_PATTERN = /[\uE000-\uF8FF]/g;

export function splitPuaSegments(text: string): { text: string; pua: boolean }[] {
  const segments: { text: string; pua: boolean }[] = [];
  let cursor = 0;
  PUA_PATTERN.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = PUA_PATTERN.exec(text))) {
    if (match.index > cursor) segments.push({ text: text.slice(cursor, match.index), pua: false });
    segments.push({ text: match[0], pua: true });
    cursor = match.index + match[0].length;
  }
  if (cursor < text.length) segments.push({ text: text.slice(cursor), pua: false });
  return segments;
}

export function countPua(text: string): number {
  let count = 0;
  for (const char of text) {
    const code = char.codePointAt(0) || 0;
    if (code >= 0xe000 && code <= 0xf8ff) count++;
  }
  return count;
}
