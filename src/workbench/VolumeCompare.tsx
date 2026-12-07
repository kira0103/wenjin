import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import { batchApi, type Baseline, type TextComparison, type DiffSpan } from './batchApi';
const marks = /[。，、；：？！“”‘’《》〈〉·—…,.!?;:"'（）()]/g;
const normalize = (text: string) => text.replace(marks, '');
let puaMapRequest: Promise<Record<string, string>> | null = null;
function loadPuaMap() {
  puaMapRequest ||= batchApi.puaMap().catch(error => { puaMapRequest = null; throw error; });
  return puaMapRequest;
}
function normalizePuaText(text: string, mapping: Record<string, string>) {
  return Array.from(text).map(char => {
    const code = char.codePointAt(0) || 0;
    if (code < 0xe000 || code > 0xf8ff) return char;
    return mapping[code.toString(16).toUpperCase()] || char;
  }).join('');
}

export function paragraphCorrespondence(baseline: string, content: string) {
  const a = baseline.split('\n'), b = content.split('\n');
  return a.length === b.length && a.every((line, i) => normalize(line) === normalize(b[i]));
}
export function insertedPunctuation(baseline: string, content: string): { text: string; inserted: boolean }[] | null {
  const source = Array.from(baseline), result = Array.from(content), spans: { text: string; inserted: boolean }[] = [];
  let i = 0;
  for (const char of result) {
    const inserted = source[i] !== char;
    if (!inserted) i++;
    else if (!/^[。，、；：？！“”‘’《》〈〉·—…,.!?;:"'（）()]$/.test(char)) return null;
    const last = spans[spans.length - 1];
    if (last?.inserted === inserted) last.text += char;
    else spans.push({ text: char, inserted });
  }
  return i === source.length ? spans : null;
}
export function VolumeBaseline({ baseline, content, mode, editorRef }: { baseline: Baseline | null; content: string; mode: 'baseline' | 'original'; editorRef: RefObject<HTMLTextAreaElement> }) {
  const reader = useRef<HTMLDivElement>(null), mirror = useRef<HTMLDivElement>(null), syncing = useRef(false);
  const aligned = !!baseline && mode === 'baseline' && paragraphCorrespondence(baseline.baseline, content);
  useEffect(() => {
    const editor = editorRef.current, left = reader.current, right = mirror.current;
    if (!editor || !left || !right || !aligned) return;
    const measure = () => {
      const css = getComputedStyle(editor);
      Object.assign(right.style, { width: `${editor.clientWidth}px`, font: css.font, lineHeight: css.lineHeight, padding: css.padding, letterSpacing: css.letterSpacing, wordBreak: css.wordBreak, overflowWrap: css.overflowWrap });
    };
    const observer = new ResizeObserver(measure); observer.observe(editor); measure();
    const synchronize = (from: HTMLElement, to: HTMLElement, anchors: HTMLElement, targetAnchors: HTMLElement) => {
      if (syncing.current) return;
      const paragraphs = Array.from(anchors.querySelectorAll<HTMLElement>('[data-paragraph]'));
      let index = 0;
      for (let i = 0; i < paragraphs.length; i++) { if (paragraphs[i].getBoundingClientRect().top - anchors.getBoundingClientRect().top + anchors.scrollTop <= from.scrollTop + 20) index = i; else break; }
      const target = targetAnchors.querySelector<HTMLElement>(`[data-paragraph="${index}"]`);
      if (!target) return;
      syncing.current = true;
      to.scrollTop = Math.max(0, target.getBoundingClientRect().top - targetAnchors.getBoundingClientRect().top + targetAnchors.scrollTop - 16);
      requestAnimationFrame(() => { syncing.current = false; });
    };
    const onLeft = () => synchronize(left, editor, left, right);
    const onRight = () => synchronize(editor, left, right, left);
    left.addEventListener('scroll', onLeft); editor.addEventListener('scroll', onRight);
    return () => { observer.disconnect(); left.removeEventListener('scroll', onLeft); editor.removeEventListener('scroll', onRight); };
  }, [aligned, content, baseline?.baseline, editorRef]);
  if (!baseline) return <div className="page-loading">正在读取本卷底文…</div>;
  const text = mode === 'baseline' ? baseline.baseline : baseline.original;
  return <div className="volume-baseline"><header><strong>{baseline.title} · {mode === 'baseline' ? '本卷清洗底文' : '本卷原始录文'}</strong><small>{aligned ? '按段落同步定位；本卷底文保持不变' : mode === 'original' ? '清洗前原文，仅本卷范围' : '存在人工正文或段落改动，暂停同步；请结合差异核对'}</small></header>
    <div className="baseline-text" ref={reader} aria-label="本卷对照底文">{text.split('\n').map((line, i) => <div data-paragraph={i} key={i}>{line}</div>)}</div>
    <div className="editor-paragraph-mirror" ref={mirror} aria-hidden="true">{content.split('\n').map((line, i) => <div data-paragraph={i} key={i}>{line}</div>)}</div>
  </div>;
}
export function PunctuationComparison({ baseline, content, fullscreen = false }: { baseline: string; content: string; fullscreen?: boolean }) {
  const [puaMap, setPuaMap] = useState<Record<string, string> | null>(null);
  const [puaMapError, setPuaMapError] = useState('');
  const baselineText = puaMap ? normalizePuaText(baseline, puaMap) : baseline;
  const contentText = puaMap ? normalizePuaText(content, puaMap) : content;
  const spans = insertedPunctuation(baselineText, contentText);
  const [diff, setDiff] = useState<{ baseline: string; content: string; value: TextComparison } | null>(null);
  const [error, setError] = useState('');
  const leftScroll = useRef<HTMLDivElement>(null);
  const rightScroll = useRef<HTMLDivElement>(null);
  const syncing = useRef(false);
  useEffect(() => {
    let alive = true;
    void loadPuaMap().then(mapping => { if (alive) setPuaMap(mapping); }).catch(e => { if (alive) setPuaMapError(e instanceof Error ? e.message : 'PUA 映射加载失败'); });
    return () => { alive = false; };
  }, []);
  useEffect(() => {
    setError('');
    if (insertedPunctuation(baselineText, contentText)) return;
    let cancelled = false;
    const timer = window.setTimeout(() => { void batchApi.compare(baselineText, contentText).then(value => {
      if (!cancelled) setDiff({ baseline: baselineText, content: contentText, value });
    }).catch(e => { if (!cancelled) setError(e.message); }); }, 200);
    return () => { cancelled = true; window.clearTimeout(timer); };
  }, [baselineText, contentText]);
  useEffect(() => {
    const left = leftScroll.current, right = rightScroll.current;
    if (!left || !right) return;
    const sync = (from: HTMLDivElement, to: HTMLDivElement) => {
      if (syncing.current) return;
      syncing.current = true;
      const fromMax = Math.max(0, from.scrollHeight - from.clientHeight);
      const toMax = Math.max(0, to.scrollHeight - to.clientHeight);
      const ratio = fromMax > 0 ? from.scrollTop / fromMax : 0;
      to.scrollTop = ratio * toMax;
      window.requestAnimationFrame(() => { syncing.current = false; });
    };
    const onLeft = () => sync(left, right);
    const onRight = () => sync(right, left);
    left.addEventListener('scroll', onLeft);
    right.addEventListener('scroll', onRight);
    return () => { left.removeEventListener('scroll', onLeft); right.removeEventListener('scroll', onRight); };
  }, []);
  const value = diff?.baseline === baselineText && diff.content === contentText ? diff.value : null;
  const renderPart = (part: DiffSpan, key: number) => part.kind === 'unchanged' ? <span key={key}>{part.text}</span> :
    <mark key={key} className={`diff-${part.kind}`} data-change-kind={part.kind} title={part.peer ? `对照文字：${part.peer}` : part.kind === 'removed' ? '原文此处文字被删除或移至别处' : part.kind === 'added' ? '新增文字或从别处移入' : '新增标点'}>{part.text}</mark>;
  const insertedParts: DiffSpan[] = spans ? spans.map((span) => ({ text: span.text, kind: span.inserted ? 'punctuation' : 'unchanged', peer: '' })) : [];
  const leftParts: DiffSpan[] = value && !spans ? value.source_spans : [{ text: baselineText, kind: 'unchanged', peer: '' }];
  const rightParts: DiffSpan[] = spans ? insertedParts : value ? value.result_spans : [{ text: contentText, kind: 'unchanged', peer: '' }];
  const renderLines = (parts: DiffSpan[]) => {
    const lines: ReactNode[][] = [[]];
    for (const part of parts) {
      const chunks = part.text.split('\n');
      chunks.forEach((text, index) => {
        if (index > 0) lines.push([]);
        if (text) lines[lines.length - 1].push(renderPart({ ...part, text }, lines.length * 10000 + lines[lines.length - 1].length));
      });
    }
    return lines;
  };
  const leftLines = renderLines(leftParts);
  const rightLines = renderLines(rightParts);
  const puaNote = puaMap ? 'PUA 已先映射为目标字后对比；' : puaMapError ? 'PUA 映射加载失败，暂按原字对比；' : '正在载入 PUA 映射；';
  if (fullscreen) {
    const lineCount = Math.max(leftLines.length, rightLines.length);
    return <div className="punctuation-comparison is-fullscreen">
      <div className="diff-toolbar"><div className="diff-legend"><span className="diff-punctuation">新增标点</span><span className="diff-changed">改字</span><span className="diff-added">新增文字</span><span className="diff-removed">删除的原字</span></div><p className="scope-note diff-note">{spans ? `${puaNote}新增标点已高亮；底本文字与空白顺序保留。` : value ? `${puaNote}有 ${value.changed_groups} 处文字差异，待人工复核。左右按当前点校稿的行对齐；空白与换行差异也保留。` : puaMapError || error || '正在计算文字差异…'}</p></div>
      <div className="diff-pair-headers"><h3>本卷清洗底文</h3><h3>当前点校稿（对齐依据）</h3></div>
      <div className="diff-pair-scroll"><div className="diff-pair-body">
        {Array.from({ length: lineCount }, (_, index) => <div className="diff-pair-row" key={index}>
          <div className="diff-pair-cell"><span className="diff-line-number" aria-hidden="true">{index + 1}</span><span className="diff-line-text">{leftLines[index]?.length ? leftLines[index] : '\u00a0'}</span></div>
          <div className="diff-pair-cell"><span className="diff-line-number" aria-hidden="true">{index + 1}</span><span className="diff-line-text">{rightLines[index]?.length ? rightLines[index] : '\u00a0'}</span></div>
        </div>)}
      </div></div>
    </div>;
  }
  return <div className="punctuation-comparison">
    <p className="scope-note">{spans ? `${puaNote}新增标点已高亮；底本文字与空白顺序保留。` : value ? `${puaNote}有 ${value.changed_groups} 处文字差异，待人工复核。重排按原位置删除和目标位置新增显示；空白与换行差异也保留。` : puaMapError || error || '正在计算文字差异…'}</p>
    <div className="diff-legend"><span className="diff-punctuation">新增标点</span><span className="diff-changed">改字</span><span className="diff-added">新增文字</span><span className="diff-removed">删除的原字</span></div>
    <div className="batch-candidate-compare"><div><h3>本卷清洗底文</h3><div className="diff-scroll" ref={leftScroll}><div className="diff-lines">{leftLines.map((line, index) => <div className="diff-line" key={index}><span className="diff-line-number" aria-hidden="true">{index + 1}</span><span className="diff-line-text">{line.length ? line : '\u00a0'}</span></div>)}</div></div></div><div><h3>当前点校稿</h3><div className="diff-scroll" ref={rightScroll}><div className="diff-lines">{rightLines.map((line, index) => <div className="diff-line" key={index}><span className="diff-line-number" aria-hidden="true">{index + 1}</span><span className="diff-line-text">{line.length ? line : '\u00a0'}</span></div>)}</div></div></div></div>
  </div>;
}
