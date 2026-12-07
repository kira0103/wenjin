import { describe, expect, it } from 'vitest';
import { adjustFormatsForEdit, adjustPuaMarksForEdit, applyFormat, codePointToUtf16, countPua, cpLength, formatSegments, normalizeFormats, splitPuaSegments, utf16ToCodePoint } from './unitFormats';

describe('unit formats', () => {
  it('applies, replaces and clears a format range', () => {
    const first = applyFormat([], 20, 2, 6, 'small');
    expect(first).toEqual([{ start: 2, end: 6, style: 'small' }]);
    const replaced = applyFormat(first, 20, 4, 8, 'kai');
    expect(replaced).toEqual([{ start: 2, end: 4, style: 'small' }, { start: 4, end: 8, style: 'kai' }]);
    expect(applyFormat(replaced, 20, 0, 10, null)).toEqual([]);
  });

  it('merges adjacent equal styles and clamps ranges', () => {
    expect(normalizeFormats([{ start: 5, end: 9, style: 'small' }, { start: 0, end: 5, style: 'small' }], 20))
      .toEqual([{ start: 0, end: 9, style: 'small' }]);
    expect(normalizeFormats([{ start: -3, end: 99, style: 'hei' }], 10)).toEqual([{ start: 0, end: 10, style: 'hei' }]);
  });

  it('keeps format offsets stable for insertions and deletions', () => {
    const formats = [{ start: 5, end: 10, style: 'small' as const }];
    const inserted = adjustFormatsForEdit(formats, 'abcdeFGHIJxyz', 'abcde123FGHIJxyz');
    expect(inserted).toEqual([{ start: 5, end: 13, style: 'small' }]);
    const deleted = adjustFormatsForEdit(formats, 'abcdeFGHIJxyz', 'abcdeFGHxyz');
    expect(deleted).toEqual([{ start: 5, end: 8, style: 'small' }]);
  });

  it('converts between UTF-16 selection indices and code point offsets', () => {
    const text = '甲𤣥乙';
    expect(cpLength(text)).toBe(3);
    expect(utf16ToCodePoint(text, 1)).toBe(1);
    expect(utf16ToCodePoint(text, 3)).toBe(2);
    expect(codePointToUtf16(text, 2)).toBe(3);
  });

  it('splits content into preview segments', () => {
    const segments = formatSegments('甲乙丙丁', [{ start: 1, end: 3, style: 'small' }]);
    expect(segments).toEqual([
      { text: '甲' },
      { text: '乙丙', style: 'small' },
      { text: '丁' },
    ]);
  });

  it('marks private-use characters and counts them', () => {
    const text = '甲\uE7E8乙\uEA20丙';
    expect(splitPuaSegments(text)).toEqual([
      { text: '甲', pua: false },
      { text: '\uE7E8', pua: true },
      { text: '乙', pua: false },
      { text: '\uEA20', pua: true },
      { text: '丙', pua: false },
    ]);
    expect(countPua(text)).toBe(2);
    expect(countPua('普通文本')).toBe(0);
  });

  it('adds a green provenance mark when an editor PUA becomes a normal character', () => {
    expect(adjustPuaMarksForEdit([], '甲\uEA20乙', '甲玄乙')).toEqual([{ start: 1, end: 2 }]);
    expect(adjustPuaMarksForEdit([], '甲\uEA20乙', '甲\uEA20乙')).toEqual([]);
    expect(adjustPuaMarksForEdit([{ start: 1, end: 2 }], '甲玄乙', '甲\uEA20乙')).toEqual([]);
    expect(adjustPuaMarksForEdit([{ start: 1, end: 2 }], '甲玄乙', '新甲玄乙')).toEqual([{ start: 2, end: 3 }]);
  });
});
