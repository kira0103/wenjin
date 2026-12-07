import PageHeading from './PageHeading';
import { workspaceStorage as localStorage } from './storage';
import { platform } from './platform';
import { ProjectDeleteConfirmation, type DeletePreview } from './DeleteDialogs';
import { Fragment, lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, Check, ChevronRight, FileDown, FileText, History, LoaderCircle, Maximize2, Minimize2, Plus, Save, Settings2 } from 'lucide-react';
import { api, taskNames, type Material, type MaterialDetail, type ModelPool, type Project, type ResearchUnit, type SikuMatch, type SikuVolume, type UnitNote, type WorkTask, type TaskKind } from './api';
import { Empty, Modal } from './Pages';
import { timeLabel, type ReaderZoom } from './viewState';
import { Wizard } from './Overlays';
import DocumentReader, { positionName } from './DocumentReader';
import { projectNames } from './LibraryViews';
import { VolumePreparation } from './PreprocessViews';
import { BatchPage } from './BatchViews';
import { batchApi, type Baseline } from './batchApi';
import { VolumeBaseline, PunctuationComparison, insertedPunctuation } from './VolumeCompare';
import { FORMAT_STYLES, adjustFormatsForEdit, adjustPuaMarksForEdit, applyFormat, countPua, formatSegmentsWithPua, isCjkCode, normalizePuaMarks, puaDeletionPositions, splitPuaSegments, utf16ToCodePoint, type FormatStyleId } from './unitFormats';

const PdfReader = lazy(() => import('./PdfReader'));

const unitStatus = { working: '整理中', review: '待复核', approved: '已审定' };
const unitKind = { collation: '点校', translation: '翻译', reading: '阅读与笔记' };
const noteNames = { variant: '异文 / 校记', citation: '引文溯源', question: '疑难问题', ai: 'AI 建议' };

export function ProjectOverview({ activity, onBatch, preparedCount, project, materials, units, tasks, onWork, onMaterials, onPreprocess, onImport, onConfigure, onTask, selectedUnitId }: { activity?: { id: string; status: string; total: number; ended: number } | null; onBatch(): void; preparedCount: number; selectedUnitId?: string; project: Project; materials: Material[]; units: ResearchUnit[]; tasks: WorkTask[]; onWork(id?: string): void; onMaterials(): void; onPreprocess(): void; onImport(): void; onConfigure(): void; onTask(id: string): void }) {
  const latest = units.find(u => u.id === selectedUnitId) || [...units].sort((a, b) => b.updated_at.localeCompare(a.updated_at))[0];
  const base = materials.filter(m => m.roles?.includes('base'));
  const isCollation = project.project_type === 'collation';
  const needsBase = isCollation && materials.length > 0 && base.length === 0;
  const complete = units.filter(u => u.status === 'approved').length;
  const pending = units.reduce((sum, u) => sum + (u.notes || []).filter(n => n.status === 'pending').length, 0);
  const steps = isCollation ? [
    { title: '添加底本', done: base.length > 0, text: '导入文件，或从文献库设为底本', action: onMaterials },
    { title: '准备卷文本', done: preparedCount > 0, text: '按卷拆分、还原重文号并清洗', action: onPreprocess },
    { title: '按卷点校与复核', done: units.length > 0, text: '标点、校记，对照底本复核', action: () => onWork() },
  ] : [{ title: isCollation ? '指定底本与版本' : '添加原文与研究材料', done: isCollation ? base.length > 0 : materials.length > 0, text: isCollation ? '导入资料或从文献库选取，并设为底本' : '从文献库添加，或导入文件', action: onMaterials }, { title: isCollation ? '预处理底本文本' : '准备工作文本', done: isCollation ? units.some(u => u.preprocess?.run_id) : materials.some(m => m.extraction_coverage > 0), text: isCollation ? '按卷拆分、还原重文号并清洗' : '有文字可直接使用；扫描件可粘贴录文', action: isCollation ? onPreprocess : onMaterials }, { title: '建立工作单元', done: units.length > 0, text: '选择实际处理范围，可随时补充', action: () => onWork() }, { title: isCollation ? '设置点校约定' : '设置研究与输出规则', done: !!project.rules.trim(), text: isCollation ? '记录字形、标点与校记约定' : '记录术语与输出要求', action: onConfigure }];
  const nextStep = steps.findIndex(step => !step.done);
  return <div className="page-container project-overview"><PageHeading title={project.name} description={project.description || '文献可跨项目使用，工作稿与人工审定保存在当前项目'} actions={<button className="button-secondary" onClick={onConfigure}><Settings2 size={16}/>项目设置</button>}/><section className="continue-card"><div><h2>{latest ? [latest.volume, latest.category, latest.title].filter(Boolean).join(' / ') : isCollation ? '从底本与第一项工作开始' : materials.length ? '建立第一项研究工作' : '为这个项目选择研究文献'}</h2><p>{latest ? `${unitKind[latest.kind]} · ${unitStatus[latest.status]} · 工作稿版本 ${latest.revision}` : (needsBase ? `已有 ${materials.length} 份材料，还没有指定底本` : materials.length ? '文献可跨项目使用，工作稿与研究记录保存在本项目' : (isCollation ? '资料可跨项目复用；工作稿与判断保存在本项目' : '可使用系统文献，也可从个人文献库导入'))}</p></div>{latest ? <button className="button-primary" onClick={() => onWork(latest.id)}>继续工作<ArrowRight size={16} /></button> : needsBase ? <button className="button-primary" onClick={onMaterials}>设置底本<ArrowRight size={16} /></button> : materials.length ? <button className="button-primary" onClick={() => isCollation ? onPreprocess() : onWork()}>{isCollation ? '准备卷文本' : '建立工作单元'}<ArrowRight size={16} /></button> : <div className="action-row"><button className="button-primary" onClick={onMaterials}>{isCollation ? '添加底本' : '从文献库选材'}<ArrowRight size={16} /></button><button className="button-secondary" onClick={onImport}>{isCollation ? '导入底本文件' : '导入个人文献'}</button></div>}</section>{isCollation && activity && <section className="prep-notice"><strong>批量点校 · {activity.ended} / {activity.total} 份文件已结束</strong><p className="scope-note">状态：{activity.status}；可查看进度、用量，或继续未完成批次</p><button className="button-secondary" onClick={onBatch}>查看批次监控</button></section>}{(materials.length||units.length||tasks.length)>0&&<><div className="project-summary"><button onClick={onMaterials}><strong>{materials.length}</strong><span>项目材料</span></button><button onClick={()=>onWork()}><strong>{units.length}</strong><span>工作单元</span></button><div><strong>{complete}</strong><span>已审定</span></div><div><strong>{pending}</strong><span>待核问题</span></div><div><strong>{tasks.filter(t=>['running','queued'].includes(t.status)).length}</strong><span>执行任务</span></div></div><p className="scope-note">进度按已建立范围统计；审定后才计入完成</p></>}<div className="setup-grid">{steps.map((step, i) => <button className={`setup-card ${step.done ? 'setup-done' : ''} ${i === nextStep ? 'setup-next' : ''}`} key={step.title} onClick={step.action}><span className="setup-number">{step.done ? <Check size={16} /> : i + 1}</span><div><h3>{step.title}</h3><p>{step.text}</p><small>{step.done ? '已完成' : i === nextStep ? <>下一步<ChevronRight size={16} /></> : '待准备'}</small></div></button>)}</div>{isCollation && <p className="scope-note">只有底本也能开始；参校本与出处可随后添加</p>}<section className="surface recent-executions"><h2>最近执行记录</h2>{tasks.slice(0, 5).map(t => <button className="task-row task-open-row" key={t.id} onClick={() => onTask(t.id)}><span>{taskNames[t.task_type]} · {t.material_title || '原文'}</span><span>{t.status === 'completed' ? '执行完成，仍需复核' : t.status === 'failed' ? '执行失败' : t.status === 'running' ? '运行中' : t.status === 'paused' ? '已暂停' : '排队中'}</span></button>)}{!tasks.length && <Empty title="还没有执行记录" icon={History}><span>在工作单元运行 AI 建议，或打开材料使用研究助手。</span><div className="action-row"><button className="button-secondary" onClick={onMaterials}>打开项目材料</button><button className="button-secondary" onClick={() => onWork()}>去研究工作</button></div></Empty>}</section></div>;
}

export function ProjectConfigDialog({ project, modelPool, defaultModelName, onClose, onSave, onArchive, onDelete }: { project: Project; modelPool?: ModelPool; defaultModelName?: string; onClose(): void; onSave(project: Project): Promise<void>; onArchive(): Promise<void>; onDelete(preview: DeletePreview): Promise<void> }) {
  const [draft, setDraft] = useState(project), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const [deleting, setDeleting] = useState<DeletePreview | null>(null);
  const modelChoices = (modelPool?.models || []).filter(model => model.selectable !== false);
  const inheritedModelName = (modelPool?.models || []).find(model => model.id === modelPool?.default_model_id)?.name || defaultModelName || '';
  const staleModelId = draft.model_id && !modelChoices.some(model => model.id === draft.model_id) ? draft.model_id : '';
  if (deleting) return <ProjectDeleteConfirmation preview={deleting} onCancel={() => setDeleting(null)} onDelete={onDelete} />;
  return <Modal title="项目类型与研究规则" onClose={() => { if (!busy) onClose(); }}><form onSubmit={e => { e.preventDefault(); setBusy(true); void onSave(draft).catch(e => setError(e.message)).finally(() => setBusy(false)); }}><label className="form-label">项目名称<input value={draft.name} required maxLength={100} onChange={e => setDraft({ ...draft, name: e.target.value })} /></label><label className="form-label">项目类型<select value={draft.project_type} onChange={e => setDraft({ ...draft, project_type: e.target.value as Project['project_type'] })}>{Object.entries(projectNames).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label><label className="form-label">研究目标<textarea value={draft.description} rows={2} maxLength={500} onChange={e => setDraft({ ...draft, description: e.target.value })} /></label><label className="form-label">研究与输出规则<textarea rows={5} value={draft.rules} maxLength={6000} placeholder="例如：保留底本原字；异文写入校记；不确定读法标为待核。" onChange={e => setDraft({ ...draft, rules: e.target.value })} /></label><label className="form-label">研究模型<select value={draft.model_id || ''} onChange={e => setDraft({ ...draft, model_id: e.target.value })}><option value="">继承系统默认（当前：{inheritedModelName || '未配置'}）</option>{staleModelId && <option value={staleModelId}>原选择模型已不可用（沿用系统默认）</option>}{modelChoices.map(model => <option key={model.id} value={model.id}>{model.name}（{model.provider_name}）</option>)}</select></label><p className="scope-note">模型由管理员统一配置，这里只选择本项目使用哪个已发布模型</p><p className="scope-note">调整模板会改变首页推荐，不删除已有材料、工作稿或成果</p>{error && <p className="inline-error" role="alert">{error}</p>}<section className="danger-zone" aria-labelledby="project-danger-title"><h3 className="context-label danger-zone-title" id="project-danger-title">危险区域</h3><p className="danger-zone-note">归档会保留全部资料与稿件；删除会移除项目内工作数据，需要输入项目名确认</p><div className="danger-zone-actions"><button type="button" className="button-secondary" disabled={busy} onClick={() => { setBusy(true); void onArchive().catch(e => setError(e.message)).finally(() => setBusy(false)); }}>归档项目</button><button type="button" className="button-danger" disabled={busy} onClick={() => { setBusy(true); void api.projectDeletePreview(project.id).then(setDeleting).catch(e => setError(e.message)).finally(() => setBusy(false)); }}>删除研究项目</button></div></section><div className="modal-actions"><button type="button" className="button-secondary" disabled={busy} onClick={() => { if (!busy) onClose(); }}>取消</button><button className="button-primary" disabled={busy}>{busy ? '保存中…' : '保存项目设置'}</button></div></form></Modal>;
}

export function CollationWorkspace({ project, units, materials, stage, preparedCount, activity, modelName, modelConfigured, modelHint, onPrepare, onDrafts, onSelect, onCreated, onMaterials, onBatch, onSettings, onDebug, onChanged, batchRun }: { preparedCount: number; activity?: { id: string; status: string; total: number; ended: number } | null; modelName?: string; modelConfigured?: boolean; modelHint?: string; onDebug(attempt?: string): void; onChanged(): Promise<void>; onBatch(run?: string): void; onSettings(): void; batchRun?: string; project: Project; units: ResearchUnit[]; materials: Material[]; stage: 'prepare' | 'batch' | 'drafts'; onPrepare(): void; onDrafts(): void; onSelect(id: string): void; onCreated(unit: ResearchUnit): Promise<void>; onMaterials(): void }) {
  const [creating, setCreating] = useState(false);
  const [lastBatch, setLastBatch] = useState<{ ended: number; total: number } | null>(null);
  useEffect(() => {
    let cancelled = false;
    void batchApi.list(project.id).then(list => { if (!cancelled) setLastBatch(list[0] || null); }).catch(() => { /* 最近批次只用于步骤完成态，读取失败时保持现状。 */ });
    return () => { cancelled = true; };
  }, [project.id, stage, activity?.id, activity?.ended]);
  const baseCount = materials.filter(m => m.roles?.includes('base')).length;
  const latestBatch = activity || lastBatch;
  const steps = [
    { id: 'materials', label: '添加底本', done: baseCount > 0, note: baseCount ? `已添加 ${baseCount} 份` : '待添加', action: onMaterials, current: false },
    { id: 'prepare', label: '准备卷文本', done: preparedCount > 0, note: preparedCount ? `已处理 ${preparedCount} 份底文` : '待准备', action: onPrepare, current: stage === 'prepare' },
    { id: 'batch', label: '批量点校', done: (!!activity && activity.ended > 0) || (!!lastBatch && lastBatch.ended > 0), note: latestBatch ? `已结束 ${latestBatch.ended} / ${latestBatch.total} 份` : '按需执行', action: () => onBatch(), current: stage === 'batch' },
    { id: 'drafts', label: `点校稿（${units.length}）`, done: units.length > 0, note: units.length ? '可逐卷复核' : '待准备', action: onDrafts, current: stage === 'drafts' },
  ];
  return <div className="page-container collation-workspace">
    <PageHeading title={<>古籍点校</>} description={<>按卷准备文本、批量点校，再逐卷复核并人工审定；底本在项目材料中添加</>} actions={<><button className="button-secondary" onClick={() => onDebug()}>点校调试</button>{stage === 'drafts' && <button className="button-primary" disabled={!materials.length} title={!materials.length ? '先添加项目材料' : undefined} onClick={() => setCreating(true)}><Plus size={16} />手动建立点校稿</button>}</>}/>
    <nav className="collation-steps" aria-label="古籍点校步骤">
      {steps.map((step, index) => <Fragment key={step.id}>
        {index > 0 && <ChevronRight size={16} className="collation-step-separator" aria-hidden="true" />}
        <button className={`${step.current ? 'collation-step-current' : ''} ${step.done ? 'collation-step-done' : ''}`} aria-current={step.current ? 'step' : undefined} onClick={step.action}>
          <span className="collation-step-index">{step.done ? <Check size={16} /> : index + 1}</span>
          <span className="collation-step-label">{step.label}</span>
          <small>{step.note}</small>
        </button>
      </Fragment>)}
    </nav>
    <section className="collation-stage" aria-label={stage === 'prepare' ? '准备卷文本' : stage === 'batch' ? '批量点校' : '点校稿'}>
      {stage === 'prepare' ? <VolumePreparation project={project} materials={materials} onCreated={onCreated} onMaterials={onMaterials} onBatch={onBatch} onChanged={onChanged} /> : stage === 'batch' ? <BatchPage project={project} materials={materials} initialRun={batchRun} modelName={modelName} modelConfigured={modelConfigured} modelHint={modelHint} onOpen={onSelect} onPrepare={onPrepare} onSettings={onSettings} onDebug={onDebug} /> : <ResearchList embedded project={project} units={units} materials={materials} onSelect={onSelect} onCreated={onCreated} onMaterials={onMaterials} onPreprocess={onPrepare} onCreate={() => setCreating(true)} />}
    </section>
    {creating && <UnitCreateDialog project={project} materials={materials} onClose={() => setCreating(false)} onCreated={async unit => { await onCreated(unit); setCreating(false); }} />}
  </div>;
}

export function ResearchList({ project, units, materials, onSelect, onCreated, onMaterials, onPreprocess, onCreate, embedded = false }: { embedded?: boolean; onCreate?(): void; project: Project; units: ResearchUnit[]; materials: Material[]; onSelect(id: string): void; onCreated(unit: ResearchUnit): Promise<void>; onMaterials(): void; onPreprocess(): void }) {
  const [creating, setCreating] = useState(false), [filter, setFilter] = useState('all');
  const [selected, setSelected] = useState<string[]>([]), [exportingBatch, setExportingBatch] = useState(false);
  const [batchNotice, setBatchNotice] = useState(''), [batchError, setBatchError] = useState('');
  const startCreate = onCreate || (() => setCreating(true));
  const visible = units.filter(u => filter === 'all' || u.status === filter);
  useEffect(() => { setSelected(current => current.filter(id => units.some(unit => unit.id === id))); }, [units]);
  const visibleIds = visible.map(unit => unit.id);
  const allVisible = visibleIds.length > 0 && visibleIds.every(id => selected.includes(id));
  const toggle = (id: string) => setSelected(current => current.includes(id) ? current.filter(value => value !== id) : [...current, id]);
  const toggleAll = () => setSelected(current => allVisible ? current.filter(id => !visibleIds.includes(id)) : [...new Set([...current, ...visibleIds])]);
  const exportSelected = async () => {
    if (!selected.length) return;
    setExportingBatch(true); setBatchError(''); setBatchNotice('');
    try {
      const file = await api.exportUnitsDocx(selected);
      await platform.saveFile({ filename: file.filename, data: file.data });
      const restored = file.mapped > 0 ? `已自动还原 ${file.mapped} 处私用区字；` : '';
      const preserved = file.preserved > 0 ? `保留 ${file.preserved} 处 PUA 原字，未自动转换；` : '';
      setBatchNotice(file.warnings > 0
        ? `已导出 ${selected.length} 卷（ZIP）；${restored}另有 ${file.warnings} 处无法自动映射，Word 中以 □ 显示，清单见 ZIP 内《_私用区待人工处理清单.txt》，请对照善本处理。`
        : `已导出 ${selected.length} 卷 Word（ZIP，每卷一个文件，仅正文）${preserved ? `；${preserved}` : ''}${restored ? `；${restored}` : ''}。`);
      setSelected([]);
    } catch (e) { setBatchError((e as Error).message); }
    finally { setExportingBatch(false); }
  };
  return <div className={embedded ? "collation-drafts" : "page-container"}>
    {embedded
      ? <div className="collation-drafts-heading"><span className="collation-drafts-title">点校稿</span><span className="scope-note">每卷对应一份持续点校稿，在这里标点、登记校记并人工复核；可勾选多卷一起导出 Word</span></div>
      : <PageHeading title={<>研究工作</>} description={<>按文本范围建立工作单元，持续整理稿件；AI 执行结束后仍需人工审定</>} actions={<button className="button-primary" disabled={!materials.length} title={!materials.length ? '先添加项目材料' : undefined} onClick={() => setCreating(true)}><Plus size={16}/>新建工作单元</button>}/>}
    <div className="filter-buttons" role="group" aria-label="按状态筛选">{[['all', '全部'], ['working', '整理中'], ['review', '待复核'], ['approved', '已审定']].map(([id, label]) => <button key={id} aria-pressed={filter === id} className={filter === id ? 'filter-active' : ''} onClick={() => setFilter(id)}>{label}</button>)}</div>
    {units.length > 0 && <div className="unit-bulkbar" role="group" aria-label="批量导出">
      <label className="unit-bulk-all"><input type="checkbox" checked={allVisible} onChange={toggleAll} />全选本页</label>
      <span className="scope-note">已选 {selected.length} 卷</span>
      <button type="button" className="button-secondary" disabled={!selected.length || exportingBatch} onClick={() => void exportSelected()}><FileDown size={16} />{exportingBatch ? '正在打包…' : `导出所选 Word（${selected.length}）`}</button>
    </div>}
    {batchError && <p className="inline-error" role="alert">{batchError}</p>}
    {batchNotice && <p className="scope-note" role="status">{batchNotice}</p>}
    <div className="unit-list">{visible.map(u => <div className="unit-row-line" key={u.id}>
      <input type="checkbox" className="unit-select" aria-label={`选择 ${u.title}`} checked={selected.includes(u.id)} onChange={() => toggle(u.id)} />
      <button className="unit-row" onClick={() => onSelect(u.id)}><FileText size={18} /><div><strong>{[u.volume, u.category, u.title].filter(Boolean).join(' / ')}</strong><small>{unitKind[u.kind]} · {materials.find(m => m.id === u.material_id)?.title || '历史来源材料'} · {u.location_label || `范围 ${u.page_from}–${u.page_to}`} · 稿件版本 {u.revision} · PUA 高亮（{u.pua_count ?? 0}）</small></div><span className={`unit-status status-${u.status}`}>{unitStatus[u.status]}</span><ArrowRight size={16} /></button>
    </div>)}</div>
    {!visible.length && <Empty title={units.length ? '没有符合条件的工作单元' : embedded ? '还没有点校稿' : '还没有建立工作单元'} icon={FileText}><span>{units.length ? '调整筛选条件查看全部工作单元' : embedded ? '先准备卷文本，或手动建立点校稿；AI 任务不会自动把工作标为完成' : '从一段实际文本建立工作单元，AI 执行结束后仍需人工审定'}</span><div className="action-row">{units.length ? null : materials.length ? <button className="button-secondary" onClick={embedded ? onPreprocess : startCreate}>{embedded ? '准备卷文本' : '建立第一个工作单元'}</button> : <button className="button-secondary" onClick={onMaterials}>添加原文 / 底本</button>}</div></Empty>}
    {creating && <UnitCreateDialog project={project} materials={materials} onClose={() => setCreating(false)} onCreated={async unit => { await onCreated(unit); setCreating(false); }} />}
  </div>;
}

function UnitCreateDialog({ project, materials, onClose, onCreated }: { project: Project; materials: Material[]; onClose(): void; onCreated(unit: ResearchUnit): Promise<void> }) {
  const first = materials.find(m => m.roles?.includes('base')) || materials[0];
  const [draft, setDraft] = useState({ title: '', kind: project.project_type === 'translation' ? 'translation' : project.project_type === 'literature' ? 'reading' : 'collation', volume: '', category: '', material_id: first.id, page_from: 1, page_to: 1, location_label: '', source_text: '' });
  const [busy, setBusy] = useState(false), [error, setError] = useState('');
  const material = materials.find(m => m.id === draft.material_id)!;
  const submit = () => { setBusy(true); setError(''); void api.createUnit(project.id, draft).then(onCreated).catch(e => setError(e.message)).finally(() => setBusy(false)); };
  return <Wizard title="建立研究工作单元" finishLabel={busy ? '建立中…' : '建立并开始工作'} busy={busy} error={error} onClose={() => { if (!busy) onClose(); }} onFinish={submit} steps={[
    { label: '工作信息', nextDisabled: !draft.title.trim(), content: <div className="form-grid"><label className="form-label">工作类型<select value={draft.kind} onChange={e => setDraft({ ...draft, kind: e.target.value })}>{Object.entries(unitKind).map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select></label><label className="form-label">工作单元名称<input required autoFocus value={draft.title} maxLength={200} onChange={e => setDraft({ ...draft, title: e.target.value })} /></label><label className="form-label">原文层级（可选）<input value={draft.volume} maxLength={100} onChange={e => setDraft({ ...draft, volume: e.target.value })} /></label><label className="form-label">原文分组（可选）<input value={draft.category} maxLength={100} onChange={e => setDraft({ ...draft, category: e.target.value })} /></label></div> },
    { label: '底本与范围', content: <>
      <label className="form-label">底本 / 原文附件<select value={draft.material_id} onChange={e => setDraft({ ...draft, material_id: e.target.value, page_from: 1, page_to: 1 })}>{materials.map(m => <option key={m.id} value={m.id}>{m.title} · {m.filename}</option>)}</select></label><div className="form-grid"><label className="form-label">起始{positionName(material)}<input type="number" min={1} max={material.page_count} value={draft.page_from} onChange={e => setDraft({ ...draft, page_from: Number(e.target.value) || 1 })} /></label><label className="form-label">结束{positionName(material)}<input type="number" min={draft.page_from} max={material.page_count} value={draft.page_to} onChange={e => setDraft({ ...draft, page_to: Number(e.target.value) || 1 })} /></label></div><label className="form-label">卷叶 / 印刷页定位说明<input placeholder="例如：卷一，叶三正面，第二栏" maxLength={200} value={draft.location_label} onChange={e => setDraft({ ...draft, location_label: e.target.value })} /></label>
    </> },
    { label: '录文与确认', content: <>
      <label className="form-label">已有录文或工作文本（可选）<textarea rows={4} placeholder="留空读取所选范围。扫描页可粘贴录文；粘贴内容会保存为独立来源快照。" maxLength={100000} value={draft.source_text} onChange={e => setDraft({ ...draft, source_text: e.target.value })} /></label><p className="scope-note">{material.position_kind === 'section' ? 'Word / TXT 使用文字段号，不代表原始排版页码。' : 'PDF 使用实际文件页码；传统卷叶另记录在定位说明中。'}原始文件与录文快照保持不变。</p>    </> },
  ]} />;
}

const EDITOR_FONTS = [
  { id: 'default', label: '默认（阅读字体）', value: '' },
  { id: 'song', label: '宋体', value: '"宋体", SimSun, serif' },
  { id: 'kai', label: '楷体', value: '"楷体", KaiTi, STKaiti, "Kaiti SC", serif' },
  { id: 'fangsong', label: '仿宋', value: '"仿宋", FangSong, STFangsong, serif' },
  { id: 'hei', label: '黑体', value: '"黑体", SimHei, "Microsoft YaHei", sans-serif' },
  { id: 'yahei', label: '微软雅黑', value: '"Microsoft YaHei", "微软雅黑", sans-serif' },
  { id: 'mono', label: '等宽', value: 'Consolas, "Courier New", monospace' },
];
const EDITOR_SIZES = [14, 16, 18, 20, 22, 24, 28];
const EDITOR_LINE_HEIGHTS = [1.5, 1.8, 2.1, 2.4];
const DEFAULT_EDITOR_PREFS = { font: '', size: 16, lineHeight: 1.8 };
const EDITOR_PREFS_KEY = 'shixue-editor-prefs';
const PUA_HIGHLIGHT_KEY = 'shixue-pua-highlight';
// 必须与 shell.css 的 --font-reading 完全一致；高亮层和编辑框字体不一致会导致换行位置不同、标记错位。
const READING_FONT_STACK = "'Source Han Serif SC','Noto Serif SC','Songti SC',serif";

function readPuaHighlight() {
  try { return localStorage.getItem(PUA_HIGHLIGHT_KEY) !== '0'; } catch { return true; }
}

function readEditorPrefs() {
  try {
    const stored = JSON.parse(localStorage.getItem(EDITOR_PREFS_KEY) || 'null');
    if (!stored || typeof stored !== 'object') return { ...DEFAULT_EDITOR_PREFS };
    return {
      font: typeof stored.font === 'string' ? stored.font : DEFAULT_EDITOR_PREFS.font,
      size: EDITOR_SIZES.includes(Number(stored.size)) ? Number(stored.size) : DEFAULT_EDITOR_PREFS.size,
      lineHeight: EDITOR_LINE_HEIGHTS.includes(Number(stored.lineHeight)) ? Number(stored.lineHeight) : DEFAULT_EDITOR_PREFS.lineHeight,
    };
  } catch {
    return { ...DEFAULT_EDITOR_PREFS };
  }
}

// 点校工作稿使用 contentEditable：PUA 高亮和正文在同一层渲染，避免叠层错位。
// 这些函数把 DOM 序列化回纯文本，选区偏移保持为 JS UTF-16 下标（与 AI 选中文字 slicing 一致）。
function serializeEditable(root: Node): string {
  let text = '';
  const walk = (node: Node) => {
    if (node.nodeType === Node.TEXT_NODE) { text += node.nodeValue || ''; return; }
    if (node.nodeType !== Node.ELEMENT_NODE) return;
    const element = node as Element;
    if (element.tagName === 'BR') { text += '\n'; return; }
    if (element.tagName === 'DIV' || element.tagName === 'P' || element.tagName === 'LI') {
      if (text && !text.endsWith('\n')) text += '\n';
    }
    element.childNodes.forEach(walk);
  };
  root.childNodes.forEach(walk);
  if (text === '\n' && root.childNodes.length <= 1) return '';
  return text;
}

function editableOffsetOf(root: HTMLElement, container: Node, offset: number): number {
  try {
    const range = document.createRange();
    range.selectNodeContents(root);
    range.setEnd(container, offset);
    const wrapper = document.createElement('div');
    wrapper.appendChild(range.cloneContents());
    return serializeEditable(wrapper).length;
  } catch {
    return 0;
  }
}

function insertEditableText(value: string): boolean {
  const selection = window.getSelection();
  if (!selection || !selection.rangeCount) return false;
  const range = selection.getRangeAt(0);
  range.deleteContents();
  const node = document.createTextNode(value);
  range.insertNode(node);
  range.setStartAfter(node);
  range.collapse(true);
  selection.removeAllRanges();
  selection.addRange(range);
  return true;
}

function selectEditableRange(root: HTMLElement, start: number, end: number) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let position = 0, startNode: Node | null = null, endNode: Node | null = null, startOffset = 0, endOffset = 0;
  let node = walker.nextNode();
  while (node) {
    const length = (node.nodeValue || '').length;
    if (!startNode && start <= position + length) { startNode = node; startOffset = Math.max(0, start - position); }
    if (!endNode && end <= position + length) { endNode = node; endOffset = Math.max(0, end - position); break; }
    position += length;
    node = walker.nextNode();
  }
  if (!startNode || !endNode) return;
  const range = document.createRange();
  range.setStart(startNode, Math.min(startOffset, startNode.nodeValue?.length || 0));
  range.setEnd(endNode, Math.min(endOffset, endNode.nodeValue?.length || 0));
  const selection = window.getSelection();
  if (!selection) return;
  selection.removeAllRanges();
  selection.addRange(range);
}

export function ResearchEditor({ id, project, materials, tasks, onBack, onChanged, registerLeave, onTask, onDebug }: { onDebug(): void; id: string; project: Project; materials: Material[]; tasks: WorkTask[]; onBack(): void; onChanged(): Promise<void>; registerLeave(callback: (() => Promise<boolean>) | null): void; onTask(id: string): void }) {
  const [draft, setDraft] = useState<ResearchUnit | null>(null), [detail, setDetail] = useState<MaterialDetail | null>(null), [error, setError] = useState('');
  const [baseline, setBaseline] = useState<Baseline | null>(null), [leftMode, setLeftMode] = useState<'siku' | 'baseline' | 'original' | 'source'>('baseline'), [showDiff, setShowDiff] = useState(false), [sourceIssues, setSourceIssues] = useState<{ total: number; items: { start: number; original: string; replacement: string; reason: string; context: string }[] } | null>(null), [issueOffset, setIssueOffset] = useState(0);
  const editorRef = useRef<HTMLTextAreaElement>(null);
  const immersiveShell = useRef<HTMLDivElement>(null);
  const [sourceId, setSourceId] = useState(''), [sourcePage, setSourcePage] = useState(1), [panel, setPanel] = useState<'notes' | 'ai' | 'versions' | null>(null);
  const [saving, setSaving] = useState(false), [dirty, setDirty] = useState(false), [running, setRunning] = useState(false), [taskKind, setTaskKind] = useState<TaskKind>('punctuate'), [selectedTask, setSelectedTask] = useState<WorkTask | null>(null), [version, setVersion] = useState<ResearchUnit | null>(null);
  const [exportingWord, setExportingWord] = useState(false), [exportNotice, setExportNotice] = useState('');
  const [note, setNote] = useState<UnitNote | null>(null);
  const [inputScope, setInputScope] = useState<'whole' | 'selection'>('whole'), [selection, setSelection] = useState<{ start: number; end: number } | null>(null);
  const [siku, setSiku] = useState<SikuMatch | null>(null), [sikuVolumes, setSikuVolumes] = useState<SikuVolume[]>([]), [sikuSeq, setSikuSeq] = useState<number | null>(null), [pdfPage, setPdfPage] = useState(1), [pdfZoom, setPdfZoom] = useState<ReaderZoom>('fit');
  const sikuDefaulted = useRef(false);
  const [immersive, setImmersive] = useState(false);
  const [editorPrefs, setEditorPrefs] = useState(readEditorPrefs);
  const [showPuaHighlight, setShowPuaHighlight] = useState(readPuaHighlight);
  const [formatEpoch, setFormatEpoch] = useState(0);
  const [puaEpoch, setPuaEpoch] = useState(0);
  const pendingPuaDeletions = useRef<{ position: number; at: number }[]>([]);
  const editableRef = useRef<HTMLDivElement>(null);
  const gutterInnerRef = useRef<HTMLDivElement>(null);
  const lineMeasureFrame = useRef<number | null>(null);
  const editableSelection = useRef<{ start: number; end: number } | null>(null);
  const composingRef = useRef(false);
  const restoreSelectionRef = useRef(false);
  const [lineLabels, setLineLabels] = useState<{ line: number; top: number }[]>([]);
  useEffect(() => {
    try { localStorage.setItem(EDITOR_PREFS_KEY, JSON.stringify(editorPrefs)); } catch { /* 仅当前页面生效 */ }
  }, [editorPrefs]);
  useEffect(() => {
    try { localStorage.setItem(PUA_HIGHLIGHT_KEY, showPuaHighlight ? '1' : '0'); } catch { /* 仅当前页面生效 */ }
  }, [showPuaHighlight]);
  const current = useRef<ResearchUnit | null>(null), epoch = useRef(0), acknowledged = useRef(0), inflight = useRef<Promise<boolean> | null>(null);
  const persistRef = useRef<(status?: ResearchUnit['status'], confirm?: boolean) => Promise<boolean>>(async () => true);
  const sourceMaterial = materials.find(m => m.id === sourceId) || (detail?.id === sourceId ? detail : undefined);
  useEffect(() => { let cancelled = false; void api.unit(id).then(unit => { if (cancelled) return; current.current = unit; setDraft(unit); let reader: { materialId?: string; page?: number } = {}; try { reader = JSON.parse(localStorage.getItem(`shixue-unit-reader-${project.id}-${id}`) || '{}'); } catch { /* Fall back to the source anchor. */ } const restored = materials.find(m => m.id === reader.materialId); setSourceId(restored?.id || unit.material_id); setSourcePage(restored ? Math.max(1, Math.min(restored.page_count, Number(reader.page) || 1)) : unit.page_from); setTaskKind(unit.kind === 'translation' ? 'translate' : unit.kind === 'reading' ? 'summary' : 'punctuate'); }).catch(e => { if (!cancelled) setError(e.message); }); return () => { cancelled = true; }; }, [id]);
  useEffect(() => { if (draft?.kind !== 'collation') return; let cancelled = false; void batchApi.baseline(id).then(value => { if (!cancelled) setBaseline(value); }).catch(e => { if (!cancelled) setError(e.message); }); return () => { cancelled = true; }; }, [id, draft?.kind]);
  useEffect(() => {
    if (draft?.kind !== 'collation') { setSiku(null); return; }
    let cancelled = false;
    sikuDefaulted.current = false;
    setPdfPage(1);
    let saved = 0;
    try { saved = Number(localStorage.getItem(`shixue-siku-${id}`) || ''); } catch { saved = 0; }
    setSikuSeq(saved > 0 ? saved : null);
    void (async () => {
      let match: SikuMatch | null = null;
      try { match = await api.unitSiku(id); } catch { /* 接口暂不可用时仍允许在左栏手动选择善本卷 */ }
      if (cancelled) return;
      setSiku(match);
      try { const catalog = await api.sikuVolumes(); if (!cancelled) setSikuVolumes(catalog.volumes); } catch { /* 保留自动匹配结果 */ }
      if (!cancelled && !sikuDefaulted.current && (match?.available || saved > 0)) { sikuDefaulted.current = true; setLeftMode('siku'); }
    })();
    return () => { cancelled = true; };
  }, [id, draft?.kind]);
  useEffect(() => { setSelection(null); }, [id]);
  useEffect(() => {
    if (!immersive) return;
    document.body.classList.add('research-immersive-lock');
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || showDiff || note || version || sourceIssues) return;
      event.preventDefault();
      setImmersive(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.body.classList.remove('research-immersive-lock');
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [immersive, showDiff, note, version, sourceIssues]);
  useEffect(() => { if (sourceIssues === null) return; let cancelled = false; void batchApi.sourceIssues(id, issueOffset).then(value => { if (!cancelled) setSourceIssues(value); }).catch(e => { if (!cancelled) setError(e.message); }); return () => { cancelled = true; }; }, [id, issueOffset, sourceIssues === null]);
  useEffect(() => { if (!sourceId) return; let cancelled = false; setDetail(null); void api.material(sourceId).then(d => { if (!cancelled) setDetail(d); }).catch(e => { if (!cancelled) setError(e.message); }); return () => { cancelled = true; }; }, [sourceId]);
  useEffect(() => { if (sourceId) { try { localStorage.setItem(`shixue-unit-reader-${project.id}-${id}`, JSON.stringify({ materialId: sourceId, page: sourcePage })); } catch { /* Reading state remains available in memory. */ } } }, [sourceId, sourcePage, project.id, id]);
  const update = (change: Partial<ResearchUnit>) => { const value = current.current; if (!value) return; const next = { ...value, ...change, status: value.status === 'approved' ? 'review' as const : change.status || value.status }; ++epoch.current; current.current = next; setDraft(next); setDirty(true); setError(''); };
  const updateContent = (nextContent: string) => {
    const unit = current.current;
    if (!unit) return;
    const oldContent = unit.content || '';
    const formats = adjustFormatsForEdit(unit.formats || [], oldContent, nextContent);
    let pua_marks = adjustPuaMarksForEdit(unit.pua_marks || [], oldContent, nextContent);
    // 手动先删掉 PUA、再输入普通字时，跨两次输入事件保留一次“待补绿”位置。
    const now = Date.now();
    const pending = pendingPuaDeletions.current.filter((item) => now - item.at < 10000);
    for (const position of puaDeletionPositions(oldContent, nextContent)) {
      pending.push({ position, at: now });
    }
    const oldChars = Array.from(oldContent);
    const newChars = Array.from(nextContent);
    const remaining: { position: number; at: number }[] = [];
    for (const item of pending) {
      const code = (newChars[item.position] || '').codePointAt(0) || 0;
      const changed = oldChars[item.position] !== newChars[item.position];
      // 只有“在待补位置新插入字符”才算替换；若只是改了同位置原有的普通字，不能误标绿。
      if (newChars.length > oldChars.length && changed && newChars[item.position] && isCjkCode(code)) {
        pua_marks.push({ start: item.position, end: item.position + 1 });
      } else {
        remaining.push(item);
      }
    }
    pendingPuaDeletions.current = remaining;
    pua_marks = normalizePuaMarks(pua_marks, newChars.length);
    if (JSON.stringify(pua_marks) !== JSON.stringify(unit.pua_marks || [])) setPuaEpoch(value => value + 1);
    update({ content: nextContent, formats, pua_marks });
  };
  const rememberEditableSelection = () => {
    const element = editableRef.current;
    const selected = window.getSelection();
    if (!element || !selected || !selected.rangeCount) return;
    const range = selected.getRangeAt(0);
    if (!element.contains(range.startContainer) || !element.contains(range.endContainer)) return;
    const start = editableOffsetOf(element, range.startContainer, range.startOffset);
    const end = editableOffsetOf(element, range.endContainer, range.endOffset);
    editableSelection.current = { start, end };
    if (end > start) setSelection({ start, end });
  };
  const syncEditable = () => {
    const element = editableRef.current;
    if (!element) return;
    updateContent(serializeEditable(element));
    rememberEditableSelection();
  };
  const syncGutterScroll = useCallback(() => {
    const element = editableRef.current, inner = gutterInnerRef.current;
    if (element && inner) inner.style.transform = `translateY(${-element.scrollTop}px)`;
  }, []);
  const measureLineNumbers = useCallback(() => {
    const element = editableRef.current;
    if (!element) { setLineLabels([]); return; }
    const lines = serializeEditable(element).split('\n');
    const nodes: { node: Text; start: number; end: number }[] = [];
    const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    let node = walker.nextNode(), offset = 0;
    while (node) {
      const value = node.nodeValue || '';
      if (value) {
        nodes.push({ node: node as Text, start: offset, end: offset + value.length });
        offset += value.length;
      }
      node = walker.nextNode();
    }
    const locate = (value: number, bias: 'start' | 'end') => {
      if (!nodes.length) return null;
      if (value >= nodes[nodes.length - 1].end) {
        const last = nodes[nodes.length - 1];
        return { node: last.node, offset: last.end - last.start };
      }
      let low = 0, high = nodes.length - 1;
      while (low < high) {
        const middle = (low + high) >> 1;
        if (nodes[middle].end < value) low = middle + 1; else high = middle;
      }
      if (bias === 'start' && nodes[low].end === value && low + 1 < nodes.length && nodes[low + 1].start === value) low += 1;
      const item = nodes[low];
      if (value < item.start) return null;
      return { node: item.node, offset: Math.min(item.end, value) - item.start };
    };
    const editorRect = element.getBoundingClientRect();
    const computed = getComputedStyle(element);
    const lineHeight = parseFloat(computed.lineHeight) || 28;
    const paddingTop = parseFloat(computed.paddingTop) || 0;
    const measured: ({ top: number; bottom: number } | null)[] = [];
    let cursor = 0;
    for (const line of lines) {
      const start = cursor, end = cursor + line.length;
      let rects: DOMRect[] = [];
      if (end > start) {
        const first = locate(start, 'start'), last = locate(end, 'end');
        if (first && last) {
          try {
            const range = document.createRange();
            range.setStart(first.node, first.offset);
            range.setEnd(last.node, last.offset);
            rects = Array.from(range.getClientRects()).filter(rect => rect.height > 0);
          } catch {
            rects = [];
          }
        }
      }
      measured.push(rects.length ? { top: rects[0].top, bottom: rects[rects.length - 1].bottom } : null);
      cursor = end + 1;
    }
    const positions: number[] = [];
    let lastBottom: number | null = null;
    for (let index = 0; index < lines.length;) {
      const item = measured[index];
      if (item) {
        positions[index] = Math.max(0, item.top - editorRect.top + element.scrollTop);
        lastBottom = item.bottom;
        index += 1;
        continue;
      }
      let next = index;
      while (next < lines.length && !measured[next]) next += 1;
      const nextTop = next < lines.length && measured[next] ? measured[next]!.top : null;
      for (let blank = index; blank < next; blank += 1) {
        let top: number;
        if (lastBottom !== null) {
          top = lastBottom - editorRect.top + element.scrollTop;
          lastBottom += lineHeight;
        } else if (nextTop !== null) {
          top = nextTop - editorRect.top + element.scrollTop - (next - blank) * lineHeight;
        } else {
          top = paddingTop + blank * lineHeight;
        }
        positions[blank] = Math.max(0, top);
      }
      index = next;
    }
    setLineLabels(lines.map((_, index) => ({ line: index + 1, top: positions[index] ?? 0 })));
    syncGutterScroll();
  }, [syncGutterScroll]);
  const scheduleMeasure = useCallback(() => {
    if (lineMeasureFrame.current !== null) cancelAnimationFrame(lineMeasureFrame.current);
    lineMeasureFrame.current = requestAnimationFrame(() => {
      lineMeasureFrame.current = null;
      measureLineNumbers();
    });
  }, [measureLineNumbers]);
  useEffect(() => {
    scheduleMeasure();
  }, [draft?.id, draft?.content, draft?.formats, draft?.pua_marks, formatEpoch, showPuaHighlight, editorPrefs.font, editorPrefs.size, editorPrefs.lineHeight, scheduleMeasure]);
  useEffect(() => {
    const onResize = () => scheduleMeasure();
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [scheduleMeasure]);
  useEffect(() => {
    const element = editableRef.current;
    if (!element || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(() => scheduleMeasure());
    observer.observe(element);
    return () => observer.disconnect();
  }, [draft?.kind, scheduleMeasure]);
  useEffect(() => () => {
    if (lineMeasureFrame.current !== null) cancelAnimationFrame(lineMeasureFrame.current);
  }, []);
  const renderEditable = (content: string, formats: ResearchUnit['formats'], puaMarks: ResearchUnit['pua_marks']) => {
    const element = editableRef.current;
    if (!element) return;
    element.replaceChildren();
    const appendText = (target: Node, text: string) => {
      for (const segment of splitPuaSegments(text)) {
        if (segment.pua && showPuaHighlight) {
          const mark = document.createElement('mark');
          mark.className = 'unit-pua-mark';
          mark.textContent = segment.text;
          target.appendChild(mark);
        } else {
          target.appendChild(document.createTextNode(segment.text));
        }
      }
    };
    for (const segment of formatSegmentsWithPua(content, formats, puaMarks)) {
      if (!segment.style && !segment.puaReplaced) { appendText(element, segment.text); continue; }
      const span = document.createElement('span');
      span.className = [segment.style ? `unit-fmt-${segment.style}` : '', segment.puaReplaced ? 'unit-pua-replaced' : ''].filter(Boolean).join(' ');
      if (segment.puaReplaced) span.title = '原 PUA 字符，已替换为通用字';
      appendText(span, segment.text);
      element.appendChild(span);
    }
  };
  const applyEditorFormat = (style: FormatStyleId | '') => {
    const unit = current.current;
    if (!unit) return;
    const selected = editableSelection.current;
    if (!selected || selected.end <= selected.start) { setError('请先在正文中选中要设置格式的文字'); return; }
    const content = unit.content || '';
    const from = utf16ToCodePoint(content, selected.start), to = utf16ToCodePoint(content, selected.end);
    if (to <= from) return;
    const formats = applyFormat(unit.formats || [], Array.from(content).length, from, to, style || null);
    restoreSelectionRef.current = true;
    update({ formats });
    setFormatEpoch(value => value + 1);
    setError('');
    editableRef.current?.focus();
  };
  useEffect(() => {
    if (draft?.kind !== 'collation') return;
    const element = editableRef.current;
    if (!element || composingRef.current) return;
    if (serializeEditable(element) !== (draft.content || '')) renderEditable(draft.content || '', draft.formats, draft.pua_marks);
  }, [draft?.id, draft?.content, draft?.pua_marks]);
  useEffect(() => {
    if (draft?.kind !== 'collation' || !formatEpoch) return;
    renderEditable(draft.content || '', draft.formats, draft.pua_marks);
    if (restoreSelectionRef.current && editableSelection.current && editableRef.current) {
      selectEditableRange(editableRef.current, editableSelection.current.start, editableSelection.current.end);
      restoreSelectionRef.current = false;
    }
  }, [formatEpoch]);
  useEffect(() => {
    if (draft?.kind !== 'collation' || !puaEpoch || composingRef.current) return;
    renderEditable(draft.content || '', draft.formats, draft.pua_marks);
    if (editableSelection.current && editableRef.current) {
      selectEditableRange(editableRef.current, editableSelection.current.start, editableSelection.current.end);
    }
  }, [puaEpoch]);
  useEffect(() => {
    if (draft?.kind === 'collation') renderEditable(draft.content || '', draft.formats, draft.pua_marks);
  }, [showPuaHighlight]);
  const persist = async (status?: ResearchUnit['status'], confirm = false): Promise<boolean> => {
    if (inflight.current) { const ok = await inflight.current; if (!ok) return false; if (epoch.current === acknowledged.current && !status) return true; return persistRef.current(status, confirm); }
    const snapshot = current.current;
    if (!snapshot || epoch.current === acknowledged.current && !status) return true;
    const savedEpoch = epoch.current;
    setSaving(true);
    const promise = (async () => { try { const saved = await api.saveUnit(snapshot, status || snapshot.status, confirm); acknowledged.current = savedEpoch; const latest = current.current!; const next = savedEpoch === epoch.current ? { ...saved, versions: snapshot.versions, tasks: snapshot.tasks } : { ...latest, revision: saved.revision, status: latest.status === 'approved' ? 'review' as const : latest.status }; current.current = next; setDraft(next); setDirty(epoch.current !== savedEpoch); setError(''); if (status) await onChanged(); return true; } catch (e) { setError(e instanceof Error ? e.message : '保存失败，草稿仍保留在本页'); return false; } finally { inflight.current = null; setSaving(false); } })();
    inflight.current = promise;
    return promise;
  };
  persistRef.current = persist;
  useEffect(() => { registerLeave(() => persistRef.current()); return () => registerLeave(null); }, [registerLeave]);
  useEffect(() => { if (!dirty || saving || error) return; const timer = window.setTimeout(() => { void persistRef.current(); }, 1200); return () => window.clearTimeout(timer); }, [dirty, saving, error, draft?.content, draft?.notes, draft?.formats, draft?.pua_marks]);
  useEffect(() => { const guard = (event: BeforeUnloadEvent) => { if (epoch.current !== acknowledged.current || inflight.current) { event.preventDefault(); event.returnValue = ''; } }; window.addEventListener('beforeunload', guard); return () => window.removeEventListener('beforeunload', guard); }, []);
  useEffect(() => {
    if (!draft?.tasks?.length) return;
    let cancelled = false, timer: number | undefined;
    const load = async () => { try { const t = await api.task(draft.tasks![0]); if (cancelled) return; setSelectedTask(t); if (['running', 'queued'].includes(t.status)) timer = window.setTimeout(() => void load(), 1200); } catch (e) { if (!cancelled) setError((e as Error).message); } };
    void load(); return () => { cancelled = true; window.clearTimeout(timer); };
  }, [draft?.tasks?.[0], tasks.find(t => t.id === draft?.tasks?.[0])?.status]);
  useEffect(() => { setSelection(null); }, [draft?.content]);
  const selectedInput = (unit: ResearchUnit) => {
    const full = unit.kind === 'translation' || !unit.content?.trim() ? unit.original_text || '' : unit.content;
    if (unit.kind !== 'collation' || inputScope !== 'selection') return { text: full };
    if (!selection || selection.end <= selection.start) throw new Error('请先在本卷工作稿中选中要处理的文字。');
    const raw = full.slice(selection.start, selection.end);
    const trimmed = raw.trim();
    if (!trimmed) throw new Error('选区只有空白，请重新选择文字。');
    const utf16Start = selection.start + raw.length - raw.trimStart().length;
    const start = Array.from(full.slice(0, utf16Start)).length;
    return { text: trimmed, start, end: start + Array.from(trimmed).length };
  };
  const run = async () => {
    if (!current.current || !(await persist())) return;
    setRunning(true); setError('');
    try {
      const unit = current.current;
      const input = selectedInput(unit);
      const created = await api.createTask({ project_id: project.id, material_id: unit.material_id, unit_id: unit.id, task_type: taskKind,
        source_text: input.text, unit_text_from: input.start, unit_text_to: input.end, page_from: unit.page_from, page_to: unit.page_to,
        instructions: project.rules || '保留原文，所有判断待人工复核。' });
      const next = { ...unit, tasks: [created.id, ...(unit.tasks || [])] };
      current.current = next; setDraft(next); setSelectedTask(created); setPanel('ai'); await onChanged();
    } catch (e) { setError((e as Error).message); } finally { setRunning(false); }
  };
  const adopt = () => {
    if (!selectedTask?.artifact || !current.current) return;
    const unit = current.current, artifact = selectedTask.artifact;
    const range = artifact.source_context?.unit_selection;
    if (!range && (artifact.source_context?.input_revision !== unit.revision || epoch.current !== acknowledged.current)) { setError('整卷建议的输入版本已经改变，请重新运行建议；当前人工稿已保留。'); return; }
    let content = artifact.content;
    if (range) {
      const characters = Array.from(unit.content || '');
      if (characters.slice(range.start, range.end).join('') !== range.source_text) {
        setError('本次建议的卷内文字已被修改，请重新运行建议；当前完整卷稿已保留。'); return;
      }
      content = characters.slice(0, range.start).join('') + artifact.content + characters.slice(range.end).join('');
    }
    let pua_marks = unit.pua_marks || [];
    if (range) {
      const removed = range.end - range.start;
      const inserted = Array.from(artifact.content).length;
      const delta = inserted - removed;
      pua_marks = pua_marks
        .filter(mark => mark.end <= range.start || mark.start >= range.end)
        .map(mark => mark.start >= range.end ? { start: mark.start + delta, end: mark.end + delta } : mark);
    } else {
      pua_marks = [];
    }
    update({ content, formats: [], pua_marks, status: 'review', notes: [...unit.notes, { id: crypto.randomUUID(), kind: 'ai',
      location: range ? `本卷工作稿字符 ${range.start}–${range.end}` : unit.location_label, base_reading: '', witness_id: '', witness_reading: '',
      decision: `采用 ${taskNames[selectedTask.task_type]}${range ? ' 的卷内选区建议' : ' 为工作稿'}；任务 ${selectedTask.id}`, evidence: 'AI 输出尚需对照原文复核', status: 'pending' }] });
  };
  const exportDraft = async () => { const unit = current.current; if (!unit) return; try { const file = await api.exportUnit(unit); await platform.saveFile({filename:file.filename,data:new TextEncoder().encode(file.content).buffer}); } catch(e) { setError((e as Error).message); } };
  const exportWord = async () => {
    const unit = current.current;
    if (!unit) return;
    setExportingWord(true); setExportNotice('');
    try {
      const file = await api.exportUnitDocx(unit);
      await platform.saveFile({ filename: file.filename, data: file.data });
      const preserved = file.preserved > 0 ? `；保留 ${file.preserved} 处 PUA 原字，未自动转换` : '';
      setExportNotice(file.warnings > 0
        ? `Word 已导出；已自动还原 ${file.mapped} 处私用区字；另有 ${file.warnings} 处无法自动映射，以 □ 显示并附在文末清单，请对照善本处理。`
        : `Word 已导出（仅正文，未包含待核记录）${file.mapped > 0 ? `；已自动还原 ${file.mapped} 处私用区字` : ''}${preserved}。`);
    } catch (e) { setError((e as Error).message); }
    finally { setExportingWord(false); }
  };
  if (!draft) return <div className="page-loading">{error || '正在读取工作稿…'}</div>;
  const puaCount = countPua(draft.content || '');
  const displayStyle = draft.kind === 'collation' ? { fontFamily: editorPrefs.font || READING_FONT_STACK, fontSize: `${editorPrefs.size}px`, lineHeight: editorPrefs.lineHeight } : undefined;
  const material = materials.find(m => m.id === draft.material_id);
  let inputLength = 0; try { inputLength = Array.from(selectedInput(draft).text).length; } catch { /* Select text before requesting a partial suggestion. */ }
  const sikuEffective = sikuSeq !== null
    ? sikuVolumes.find(volume => volume.seq === sikuSeq) || null
    : siku?.available
      ? { seq: siku.seq!, ji: siku.ji!, juan: siku.juan!, pages: siku.pages || 0, file: siku.file || '' }
      : null;
  const sikuFilePath = sikuSeq !== null
    ? (sikuEffective ? `/api/siku/volumes/${sikuSeq}/file` : '')
    : siku?.available ? `/api/units/${encodeURIComponent(id)}/siku/file` : '';
  const chooseSiku = (seq: number | null) => {
    setSikuSeq(seq);
    setPdfPage(1);
    try {
      if (seq) localStorage.setItem(`shixue-siku-${id}`, String(seq));
      else localStorage.removeItem(`shixue-siku-${id}`);
    } catch { /* 手动选择只保留在当前页面 */ }
  };
  return <div ref={immersiveShell} className={`research-editor${immersive ? ' is-immersive' : ''}`}>{immersive && <div className="research-immersive-bar"><strong>{[draft.volume, draft.category, draft.title].filter(Boolean).join(' / ')}</strong><span className="research-immersive-hint">善本影印对照 · 按 Esc 退出</span><span className="actionbar-spacer" /><span className="draft-save-state" role="status">{saving ? '保存中…' : dirty ? '有未保存修改' : `已保存 · 版本 ${draft.revision}`}</span><button className="button-secondary" onClick={() => setImmersive(false)}><Minimize2 size={16} />退出全屏（Esc）</button></div>}{draft.preprocess?.run_id && <div className="prep-provenance">来源：{draft.preprocess.recipe_name} · 处理版本 {draft.preprocess.run_id.slice(0, 8)} · 原文字符 {draft.preprocess.source_start}–{draft.preprocess.source_end}；待核项已带入复核记录。</div>}<div className="research-editor-header"><button className="button-quiet" onClick={onBack}><ArrowLeft size={16} />{project.project_type === 'collation' ? '点校稿' : '研究工作'}</button><div><h1>{[draft.volume, draft.category, draft.title].filter(Boolean).join(' / ')}</h1><small>{unitKind[draft.kind]} · {draft.location_label || `第 ${draft.page_from}–${draft.page_to} ${positionName(material)}`} · <span className={`unit-status status-${draft.status}`}>{unitStatus[draft.status]}</span></small></div><span className="draft-save-state" role="status">{saving ? '保存中…' : dirty ? '有未保存修改' : `已保存 · 版本 ${draft.revision}`}</span><button className="button-secondary" disabled={saving} onClick={() => void persist()} title="自动保存已开启；需要立即保存当前修改时使用"><Save size={16} />另存版本</button><button className="button-secondary" onClick={() => void exportDraft()}>导出稿件</button><button className="button-secondary" disabled={exportingWord} onClick={() => void exportWord()}><FileDown size={16} />{exportingWord ? '导出中…' : '导出 Word'}</button><button className="button-primary" disabled={saving || draft.status === 'approved'} onClick={() => void persist('approved', true)}><Check size={16} />人工审定</button></div>{error && <div className="persistent-error" role="alert">{error}<button className="button-secondary" onClick={() => void persist()}>重试保存</button></div>}{exportNotice && <p className="scope-note" role="status">{exportNotice}</p>}
    <div className="research-actionbar">{draft.kind === 'collation' && <div className="research-mode-tabs" role="tablist" aria-label="原文视图">{[['siku', '善本影印'], ['baseline', '本卷清洗底文'], ['original', '本卷原始录文'], ['source', '查看来源附件']].map(([id, label], index) => <button key={id} type="button" role="tab" id={`research-mode-${id}`} aria-selected={leftMode === id} aria-controls="research-source-panel" tabIndex={leftMode === id ? 0 : -1} className={`research-mode-tab ${leftMode === id ? 'is-active' : ''}`} onClick={() => setLeftMode(id as 'siku' | 'baseline' | 'original' | 'source')} onKeyDown={event => { if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return; event.preventDefault(); const order = ['siku', 'baseline', 'original', 'source'] as const; const next = order[(index + (event.key === 'ArrowRight' ? 1 : order.length - 1)) % order.length]; setLeftMode(next); document.getElementById(`research-mode-${next}`)?.focus(); }}>{label}</button>)}</div>}{draft.kind === 'collation' && <><button className="button-secondary" disabled={!baseline} onClick={() => setShowDiff(true)}>{baseline && insertedPunctuation(baseline.baseline, draft.content || '') === null ? '文字差异（待复核）' : '标点与文字差异'}</button><button className="button-secondary" onClick={() => setImmersive(true)} title="善本影印与工作稿铺满屏幕，按 Esc 退出"><Maximize2 size={16} />全屏对照</button><button className="button-secondary" onClick={onDebug}>点校调试</button></>}{(draft.kind !== 'collation' || leftMode === 'source') && <><label>对照材料<select aria-label="对照材料" value={sourceId} onChange={e => { setSourceId(e.target.value); setSourcePage(1); }}>{!materials.some(m => m.id === draft.material_id) && <option value={draft.material_id}>固定工作输入</option>}{materials.map(m => <option key={m.id} value={m.id}>{m.witness_label ? `${m.witness_label} · ` : ''}{m.filename}</option>)}</select></label><button className="button-quiet" onClick={() => { setSourceId(draft.material_id); setSourcePage(draft.page_from); }}>回到底本出处</button></>}<span className="actionbar-spacer" /><button className="button-secondary" aria-pressed={panel === 'notes'} onClick={() => setPanel(panel === 'notes' ? null : 'notes')}>校记与待核 {draft.notes.filter(n => n.status === 'pending').length}</button><button className="button-secondary" aria-pressed={panel === 'ai'} onClick={() => setPanel(panel === 'ai' ? null : 'ai')}>AI 建议</button><button className="button-secondary" aria-pressed={panel === 'versions'} onClick={async () => { try { if (!(await persist())) return; const fresh = await api.unit(id); const next = { ...current.current!, versions: fresh.versions }; current.current = next; setDraft(next); setPanel(panel === 'versions' ? null : 'versions'); } catch (e) { setError((e as Error).message); } }}><History size={16} />版本</button></div>
    <div className={`research-body ${panel ? 'research-with-panel' : ''} ${draft.kind === 'collation' ? 'research-collation' : ''}`}><section className="research-source" id="research-source-panel" role={draft.kind === 'collation' ? 'tabpanel' : undefined} aria-labelledby={draft.kind === 'collation' ? `research-mode-${leftMode}` : undefined}>{draft.kind === 'collation' && leftMode === 'siku' ? <SikuPanel match={siku} volumes={sikuVolumes} selected={sikuSeq} effective={sikuEffective} filePath={sikuFilePath} page={pdfPage} onPage={setPdfPage} zoom={pdfZoom} onZoom={setPdfZoom} onSelect={chooseSiku} /> : draft.kind === 'collation' && leftMode !== 'source' ? <VolumeBaseline baseline={baseline} content={draft.content || ''} mode={leftMode as 'baseline' | 'original'} editorRef={editorRef} /> : sourceMaterial ? <DocumentReader key={sourceId} material={sourceMaterial} detail={detail} page={sourcePage} onPage={setSourcePage} /> : <div className="empty-block">材料已移出项目，工作稿和来源快照仍保留；请从文献库重新关联原件</div>}</section><section className="research-draft"><div className="draft-heading"><strong>{draft.kind === 'translation' ? '译文工作稿' : draft.kind === 'reading' ? '阅读卡片与研究笔记' : '点校工作稿'}</strong><button className="button-quiet" onClick={() => setVersion({ ...draft, content: draft.original_text, notes: [], formats: [], pua_marks: [], revision: 0 })}>查看原始录文</button></div>{draft.kind === 'collation' && <div className="editor-toolbar" role="toolbar" aria-label="点校工作稿显示与格式设置"><label>显示字体<select aria-label="正文字体" value={editorPrefs.font} onChange={e => setEditorPrefs({ ...editorPrefs, font: e.target.value })}>{EDITOR_FONTS.map(option => <option key={option.id} value={option.value}>{option.label}</option>)}</select></label><label>字号<select aria-label="正文字号" value={editorPrefs.size} onChange={e => setEditorPrefs({ ...editorPrefs, size: Number(e.target.value) })}>{EDITOR_SIZES.map(size => <option key={size} value={size}>{size} 像素</option>)}</select></label><label>行距<select aria-label="正文行距" value={editorPrefs.lineHeight} onChange={e => setEditorPrefs({ ...editorPrefs, lineHeight: Number(e.target.value) })}>{EDITOR_LINE_HEIGHTS.map(value => <option key={value} value={value}>{value.toFixed(1)} 倍</option>)}</select></label><button type="button" className="button-quiet" title="只重置本页显示设置" onClick={() => setEditorPrefs({ ...DEFAULT_EDITOR_PREFS })}>显示默认</button><span className="editor-toolbar-divider" aria-hidden="true" /><label className="editor-format-picker">格式<select aria-label="给选中文字设置格式" defaultValue="" onChange={e => { const value = e.target.value as FormatStyleId | ''; if (value) applyEditorFormat(value); e.currentTarget.value = ''; }}><option value="">设置选中文字格式…</option>{FORMAT_STYLES.map(style => <option key={style.id} value={style.id}>{style.label}</option>)}</select></label><button type="button" className="button-quiet" onClick={() => applyEditorFormat('')}>清除格式</button><button type="button" className="button-quiet" aria-pressed={showPuaHighlight} onClick={() => setShowPuaHighlight(value => !value)}>PUA 高亮（{puaCount}）</button><span className="editor-toolbar-note">格式直接显示在编辑区，并随稿保存、用于 Word 导出；字体/字号/行距只影响本页显示；绿色底纹表示原 PUA 已替换为通用字</span>
</div>}{draft.kind === 'collation' ? <div className="unit-editor-shell"><div className="unit-editor-gutter" aria-hidden="true"><div className="unit-editor-gutter-inner" ref={gutterInnerRef}>{lineLabels.map(item => <span key={item.line} className="unit-editor-line-number" style={{ top: `${item.top}px` }}>{item.line}</span>)}</div></div><div ref={editableRef} className="unit-content-editable" contentEditable suppressContentEditableWarning spellCheck={false} role="textbox" aria-multiline="true" aria-label="工作稿正文" style={displayStyle} data-placeholder="在这里编辑工作稿。输入后自动保存；待核问题处理完毕后再人工审定。" onScroll={syncGutterScroll} onInput={() => { if (!composingRef.current) syncEditable(); }} onBeforeInput={event => { const native = event.nativeEvent as InputEvent; if (native.isComposing) return; if (native.inputType === 'insertParagraph' || native.inputType === 'insertLineBreak') { event.preventDefault(); if (insertEditableText('\n')) syncEditable(); } }} onPaste={event => { event.preventDefault(); const text = event.clipboardData.getData('text/plain'); if (insertEditableText(text)) syncEditable(); }} onCompositionStart={() => { composingRef.current = true; }} onCompositionEnd={() => { composingRef.current = false; syncEditable(); }} onMouseUp={rememberEditableSelection} onKeyUp={rememberEditableSelection} /></div> : <textarea ref={editorRef} className="unit-content-editor" aria-label="工作稿正文" spellCheck={false} value={draft.content || ''} maxLength={10000000} onSelect={e => { const editor = e.currentTarget; if (editor.selectionEnd > editor.selectionStart) setSelection({ start: editor.selectionStart, end: editor.selectionEnd }); }} onChange={e => updateContent(e.target.value)} placeholder="在这里编辑工作稿。输入后自动保存；待核问题处理完毕后再人工审定。" />}</section></div>
    {panel && <section className="research-panel"><div className="panel-heading"><h2>{panel === 'notes' ? '校勘记录、引文溯源与待核问题' : panel === 'ai' ? 'AI 辅助执行与人工采用' : '工作稿历史版本'}</h2><button className="button-quiet" onClick={() => setPanel(null)}>收起</button></div>{panel === 'notes' && <>{draft.preprocess?.run_id && <button className="button-quiet" onClick={() => { setIssueOffset(0); setSourceIssues({ total: 0, items: [] }); }}>查看本卷全部来源待核记录</button>}<button className="button-secondary" onClick={() => setNote({ id: crypto.randomUUID(), kind: 'variant', location: draft.location_label, base_reading: '', witness_id: '', witness_reading: '', decision: '', evidence: '', status: 'pending' })}><Plus size={16} />新增校记 / 引文 / 疑问</button><div className="editor-note-list">{draft.notes.map(n => <article key={n.id}><button className="editor-note-open" onClick={() => setNote({ ...n })}><strong>{noteNames[n.kind]} · {n.location || '位置待补'}</strong><p>{n.base_reading || n.decision || '待补充记录'}</p><small>{n.status === 'pending' ? '待核' : n.status === 'accepted' ? '已确认 / 采用' : '已否决'} · {materials.find(m => m.id === n.witness_id)?.filename || '未指定参校材料'}</small></button></article>)}{!draft.notes.length && <p className="scope-note">记录底本读法、参校异文、处理意见和依据；引文溯源由人工关联出处与卷页</p>}</div></>}{panel === 'ai' && <><div className="action-row">{draft.kind === 'collation' && <select aria-label="本次 AI 处理范围" value={inputScope} onChange={e => setInputScope(e.target.value as 'whole' | 'selection')}><option value="whole">本卷全文</option><option value="selection">本卷选中文字</option></select>}<select aria-label="AI 建议类型" value={taskKind} onChange={e => setTaskKind(e.target.value as TaskKind)}>{Object.entries(taskNames).map(([kind, name]) => <option key={kind} value={kind}>{name}</option>)}</select><button className="button-primary" disabled={running || saving || !inputLength || inputLength > 30000 || !material || !((draft.kind === 'translation' ? draft.original_text : draft.content || draft.original_text)?.trim())} onClick={() => void run()}>{running ? <LoaderCircle className="spin" size={16} /> : null}运行建议</button><span className="scope-note">本次输入 {inputLength.toLocaleString()} / 30,000 字；按项目规则执行，返回结果仍需人工复核。长卷请在工作稿中选中文字，再选择“本卷选中文字”；结果只合并回所选位置，卷文本保持完整。</span></div>{selectedTask && <><p>{taskNames[selectedTask.task_type]} · {selectedTask.status === 'completed' ? '执行完成，待人工复核' : selectedTask.status}</p>{selectedTask.error && <p className="persistent-error">{selectedTask.error}</p>}{selectedTask.artifact && <>{selectedTask.task_type === 'punctuate' && selectedTask.artifact.source_excerpt && !selectedTask.artifact.source_excerpt_truncated ? <PunctuationComparison baseline={selectedTask.artifact.source_excerpt} content={selectedTask.artifact.content} /> : <pre className="ai-result-text">{selectedTask.artifact.content}</pre>}<button className="button-secondary" onClick={adopt}>{selectedTask.artifact.source_context?.unit_selection ? '采用选区建议并合并回本卷' : '采用为工作稿并进入待复核'}</button></>}<button className="button-quiet" onClick={() => onTask(selectedTask.id)}>完整执行记录</button></>}</>}{panel === 'versions' && <div className="version-list">{draft.versions?.map(v => <button className="button-secondary" key={v.revision} onClick={async () => { try { setVersion(await api.unitVersion(id, v.revision)); } catch (e) { setError((e as Error).message); } }}>版本 {v.revision} · {unitStatus[v.status as ResearchUnit['status']]} · <time dateTime={v.created_at}>{timeLabel(v.created_at)}</time></button>)}</div>}</section>}
    {showDiff && baseline && <Modal title={draft.title + ' · 标点与正文对照'} onClose={() => setShowDiff(false)} fullscreen><PunctuationComparison baseline={baseline.baseline} content={draft.content || ''} fullscreen /></Modal>}
    {sourceIssues && <Modal title="本卷全部来源待核记录" onClose={() => setSourceIssues(null)}><p className="scope-note">原始录文字符位置，仅包含本卷范围；请核对后在校记中登记处理意见</p>{sourceIssues.items.map((item, i) => <article className="batch-attempt" key={i}><strong>字符 {item.start} · 原字「{item.original}」改为「{item.replacement}」</strong><p>{item.reason}</p><pre>{item.context}</pre></article>)}<div className="prep-pagination"><button disabled={!issueOffset} onClick={() => setIssueOffset(Math.max(0, issueOffset - 80))}>上一页</button><span>{issueOffset + 1} / {sourceIssues.total}</span><button disabled={issueOffset + 80 >= sourceIssues.total} onClick={() => setIssueOffset(issueOffset + 80)}>下一页</button></div></Modal>}
    {note && <Modal title="校记与复核记录" onClose={() => setNote(null)}><form onSubmit={e => { e.preventDefault(); const u = current.current!; update({ notes: [...u.notes.filter(n => n.id !== note.id), note] }); setNote(null); }}><div className="form-grid"><label className="form-label">记录类型<select value={note.kind} onChange={e => setNote({ ...note, kind: e.target.value as UnitNote['kind'] })}>{Object.entries(noteNames).map(([kind, name]) => <option key={kind} value={kind}>{name}</option>)}</select></label><label className="form-label">原文位置<input value={note.location} maxLength={300} onChange={e => setNote({ ...note, location: e.target.value })} /></label></div><label className="form-label">底本读法 / 引文<textarea value={note.base_reading} maxLength={3000} rows={2} onChange={e => setNote({ ...note, base_reading: e.target.value })} /></label><label className="form-label">参校本 / 出处<select value={note.witness_id} onChange={e => setNote({ ...note, witness_id: e.target.value })}><option value="">未指定</option>{materials.map(m => <option key={m.id} value={m.id}>{m.filename}</option>)}</select></label><label className="form-label">参校读法 / 出处文段<textarea value={note.witness_reading} maxLength={3000} rows={2} onChange={e => setNote({ ...note, witness_reading: e.target.value })} /></label><label className="form-label">处理意见<textarea value={note.decision} maxLength={3000} rows={2} onChange={e => setNote({ ...note, decision: e.target.value })} /></label><label className="form-label">依据与出处卷页<textarea value={note.evidence} maxLength={3000} rows={2} onChange={e => setNote({ ...note, evidence: e.target.value })} /></label><label className="form-label">复核状态<select value={note.status} onChange={e => setNote({ ...note, status: e.target.value as UnitNote['status'] })}><option value="pending">待核</option><option value="accepted">已确认 / 采用</option><option value="rejected">已否决</option></select></label><div className="modal-actions"><button className="button-primary">保存记录</button></div></form></Modal>}
    {version && <Modal title={version.revision ? `工作稿历史版本 ${version.revision}` : '不可变的原始录文快照'} onClose={() => setVersion(null)}><pre className="full-result">{version.content || '此版本正文为空'}</pre>{version.notes.map(n => <p key={n.id}>{noteNames[n.kind]} · {n.decision} · {n.status}</p>)}{version.revision > 0 && <div className="modal-actions"><button className="button-secondary" onClick={() => { update({ content: version.content, notes: version.notes, status: 'review' }); setVersion(null); }}>以此版本恢复工作稿（另存新版本）</button></div>}</Modal>}
  </div>;
}

export function WorkResults({ units, onOpen, onCreateSubmission }: { units: ResearchUnit[]; onOpen(id: string): void; onCreateSubmission?(unit: ResearchUnit): void }) {
  return <section className="unit-results-summary"><h2>持续研究稿件</h2><p className="scope-note">人工审定与 AI 执行结果分别记录；打开稿件查看正文、校记与历史版本</p>{units.map(u => <div className="unit-result-line" key={u.id}><button className="unit-row" onClick={() => onOpen(u.id)}><div><strong>{u.title}</strong><small>{unitKind[u.kind]} · 版本 {u.revision}</small></div><span className={`unit-status status-${u.status}`}>{unitStatus[u.status]}</span><ArrowRight size={16} /></button>{onCreateSubmission && <button className="button-secondary" onClick={() => onCreateSubmission(u)}>创建投稿论文</button>}</div>)}</section>;
}

function SikuPanel({ match, volumes, selected, effective, filePath, page, onPage, zoom, onZoom, onSelect }: {
  match: SikuMatch | null; volumes: SikuVolume[]; selected: number | null;
  effective: { seq: number; ji: string; juan: number; pages: number; file: string } | null;
  filePath: string; page: number; onPage(page: number): void; zoom: ReaderZoom; onZoom(value: ReaderZoom): void; onSelect(seq: number | null): void;
}) {
  const groups = new Map<string, SikuVolume[]>();
  for (const volume of volumes) {
    const list = groups.get(volume.ji);
    if (list) list.push(volume);
    else groups.set(volume.ji, [volume]);
  }
  return <div className="siku-panel">
    <div className="siku-bar">
      <strong>善本影印</strong>
      {effective
        ? <span className="siku-current">{effective.ji} · 第{effective.juan}卷 · <code>{effective.file}</code> · {effective.pages || '?'} 页</span>
        : <span className="siku-current is-empty">{match?.reason || (volumes.length ? '本卷未自动匹配到善本 PDF，可在此手动选择卷次' : '未找到善本按卷 PDF 目录')}</span>}
      <span className="actionbar-spacer" />
      <label className="siku-picker">善本卷
        <select aria-label="选择善本卷" value={selected ?? ''} onChange={event => onSelect(event.target.value ? Number(event.target.value) : null)}>
          <option value="">按单元自动匹配</option>
          {Array.from(groups.entries()).map(([ji, list]) => <optgroup label={ji} key={ji}>{list.slice().sort((a, b) => a.juan - b.juan).map(volume => <option key={volume.seq} value={volume.seq}>{ji} 第{volume.juan}卷 · {volume.file}</option>)}</optgroup>)}
        </select>
      </label>
    </div>
    {filePath
      ? <Suspense fallback={<div className="page-loading">正在打开善本影印…</div>}><PdfReader key={filePath} materialId={effective?.file || 'siku'} filePath={filePath} materialName={effective ? `善本影印 ${effective.ji}第${effective.juan}卷` : '善本影印'} pageCount={Math.max(1, effective?.pages || 1)} page={page} onPageChange={onPage} zoom={zoom} onZoomChange={onZoom} /></Suspense>
      : <div className="empty-block siku-empty"><strong>未打开善本影印</strong><p>{match?.reason || '请确认按卷 PDF 目录与卷表存在，或在左栏上方手动选择卷次。'}</p>{match?.pdf_dir && <p className="scope-note">PDF 目录：{match.pdf_dir}</p>}</div>}
  </div>;
}
