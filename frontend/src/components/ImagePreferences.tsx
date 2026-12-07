import { useEffect, useRef, useState, type ChangeEvent, type DragEvent } from 'react'
import { Check, ImagePlus, Info, LoaderCircle, Sparkles, Upload, X } from 'lucide-react'
import { ApiError } from '../api/client'
import { analyzeImage } from '../api/images'
import type { ImageAnalysis } from '../types/travel'

function safeError(error: unknown) {
  if (!(error instanceof ApiError)) return 'Analisi non disponibile. Riprova.'
  if (error.status === 413) return 'Immagine troppo grande: massimo 4 MB.'
  if (error.status === 422 || error.status === 415) return 'Immagine non valida: usa JPEG o PNG entro i limiti indicati.'
  if (error.status === 409) return 'Conversazione modificata o prenotazione in corso. Recupera lo stato prima di riprovare.'
  if (error.status === 404) return 'Conversazione non disponibile o non accessibile.'
  if (error.status === 429) return 'Limite del provider raggiunto. Riprova più tardi.'
  if (error.status === 504 || error.timedOut) return 'Analisi scaduta. Riprova.'
  return 'Analisi immagini non disponibile. Verifica la configurazione del provider o riprova più tardi.'
}

const categoryLabels: Record<string, string> = { culture: 'cultura', food: 'gastronomia', nature: 'natura',
  relax: 'relax', sport: 'sport', entertainment: 'intrattenimento', adventure: 'avventura' }

export function ImagePreferences({ id, version, disabled, onConfirm, onStale }: {
  id: number; version: string; disabled: boolean; onConfirm: (message: string) => Promise<void>; onStale?: () => Promise<void>
}) {
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState('')
  const [analysis, setAnalysis] = useState<ImageAnalysis | null>(null)
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [dragging, setDragging] = useState(false)
  const dragDepth = useRef(0)
  const request = useRef<AbortController | null>(null)
  const picker = useRef<HTMLInputElement>(null)
  const confirming = useRef(false)
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview) }, [preview])
  useEffect(() => () => request.current?.abort(), [])
  // The parent keys this panel by version and booking/send state. Unmounting
  // aborts analysis, drops suggestions and revokes the local object URL.
  function clear() {
    request.current?.abort()
    request.current = null
    dragDepth.current = 0
    setDragging(false)
    setBusy(false); setFile(null); setPreview(''); setAnalysis(null); setDraft(''); setError('')
    if (picker.current) picker.current.value = ''
  }
  function select(event: ChangeEvent<HTMLInputElement>) {
    choose(event.target.files?.[0])
  }
  function choose(selected?: File) {
    clear()
    if (!selected) return
    if (selected.size > 4 * 1024 * 1024) { setError('Immagine troppo grande: massimo 4 MB.'); return }
    // MIME is only a local hint; the backend verifies real decoded content.
    if (selected.type && !['image/jpeg', 'image/png'].includes(selected.type)) { setError('Seleziona un’immagine JPEG o PNG.'); return }
    setFile(selected)
    setPreview(URL.createObjectURL(selected))
  }
  function dragEnter(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    if (disabled || !event.dataTransfer.types.includes('Files')) return
    dragDepth.current++
    setDragging(true)
  }
  function dragLeave(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    dragDepth.current = Math.max(0, dragDepth.current - 1)
    if (!dragDepth.current) setDragging(false)
  }
  function drop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    dragDepth.current = 0
    setDragging(false)
    if (disabled) return
    if (event.dataTransfer.files.length !== 1) { setError('Carica una sola immagine alla volta.'); return }
    choose(event.dataTransfer.files[0])
  }
  async function analyze() {
    if (!file || request.current || disabled) return
    const controller = new AbortController()
    request.current = controller
    setBusy(true); setError(''); setAnalysis(null)
    try {
      const result = await analyzeImage(id, file, controller.signal)
      if (controller.signal.aborted) return
      if (result.conversation_id !== id || result.conversation_updated_at !== version) {
        setError('Analisi obsoleta. Recupera lo stato e ripeti l’analisi.')
        await onStale?.()
        return
      }
      setAnalysis(result)
      setDraft([...result.activity_categories.map(value => categoryLabels[value] ?? value), ...result.qualitative_preferences].join('; '))
    } catch (failure) {
      if (!controller.signal.aborted) {
        setError(safeError(failure))
        if (failure instanceof ApiError && failure.status === 409) await onStale?.()
      }
    } finally {
      if (!controller.signal.aborted) { request.current = null; setBusy(false) }
    }
  }
  async function confirm() {
    if (confirming.current || disabled || !analysis?.travel_relevant || !draft.trim() || draft.length > 2000) return
    confirming.current = true
    // Explicit additive request. Only the reviewed text enters normal chat;
    // description/uncertainties/raw model output and image bytes never do.
    const message = 'Aggiungi ai miei interessi, conservando quelli già espressi, queste preferenze: '
      + draft.trim() + '. Mantieni invariati budget, date, destinazione e numero di viaggiatori; non prenotare.'
    clear()
    try { await onConfirm(message) } finally { confirming.current = false }
  }
  return <section className="image-preferences" aria-label="Preferenze da immagine">
    <div className={`image-dropzone${dragging ? ' is-dragging' : ''}`} role="group" aria-label="Caricamento immagine"
      aria-disabled={disabled} aria-describedby="image-formats image-privacy" onDragEnter={dragEnter} onDragLeave={dragLeave}
      onDragOver={event => { event.preventDefault(); event.dataTransfer.dropEffect = disabled ? 'none' : 'copy' }} onDrop={drop}>
      <input hidden ref={picker} type="file" accept="image/jpeg,image/png" disabled={disabled} onChange={select} aria-label="Allega un’immagine" />
      {!file ? <>
        <span className="image-upload-icon"><ImagePlus size={21} aria-hidden="true" /></span>
        <div className="image-upload-copy"><strong>{dragging ? 'Rilascia qui la tua immagine' : 'Un’immagine per ispirare il viaggio'}</strong>
          <span>Trascina qui oppure scegli dal dispositivo</span></div>
        <button type="button" className="button secondary image-pick-button" aria-describedby="image-formats image-privacy" disabled={disabled} onClick={() => picker.current?.click()}>
          <Upload size={15} aria-hidden="true" />Scegli immagine</button>
      </> : <div className="image-preview">
        <div className="image-thumbnail">{preview && <img src={preview} alt="Anteprima locale dell’immagine allegata" />}</div>
        <div className="image-file-info"><strong title={file.name}>{file.name}</strong>
          <span>{file.type === 'image/png' ? 'PNG' : file.type === 'image/jpeg' ? 'JPEG' : 'Immagine'} · {new Intl.NumberFormat('it-IT', { maximumFractionDigits: 1 }).format(file.size / 1024)} KB</span>
          <button type="button" className="image-change-button" disabled={disabled} onClick={() => picker.current?.click()}>Cambia immagine</button></div>
        <div className="image-file-actions"><button type="button" className="image-remove-button" onClick={clear} aria-label="Rimuovi immagine" title="Rimuovi immagine"><X size={18} aria-hidden="true" /></button>
          <button type="button" className="button primary" disabled={disabled || busy} onClick={() => void analyze()}>
            {busy ? <LoaderCircle className="spin" size={15} aria-hidden="true" /> : <Sparkles size={15} aria-hidden="true" />}
            {busy ? 'Analisi in corso…' : 'Analizza immagine'}</button></div>
      </div>}
    </div>
    <div className="image-upload-notes"><span id="image-formats">JPEG / PNG · max 4 MB · 12 megapixel</span>
      <p id="image-privacy"><Info size={13} aria-hidden="true" /><span>L’immagine sarà trasmessa a Groq, provider AI esterno. Non caricare dati personali. L’originale non sarà recuperabile dopo il refresh.</span></p></div>
    {busy && <div className="image-analysis-status" role="status"><span className="image-progress" aria-hidden="true" /><span>Analisi dell’immagine…</span></div>}
    {error && <p role="alert" className="notice error">{error}</p>}
    {analysis && <div className="image-suggestions">
      <header className="image-suggestions-heading"><span><Sparkles size={16} aria-hidden="true" /></span>
        <div><h2>Suggerimenti dall’immagine</h2><p>{analysis.description}</p></div></header>
      {analysis.uncertainties.length > 0 && <div className="image-uncertainties"><Info size={14} aria-hidden="true" />
        <ul aria-label="Incertezze dell’analisi">{analysis.uncertainties.map((value, index) => <li key={index}>{value}</li>)}</ul></div>}
      {!analysis.travel_relevant ? <p className="notice">Immagine non pertinente al viaggio. Nessuna preferenza applicata.</p>
        : <><label htmlFor="image-preferences-text">Modifica le preferenze suggerite prima di confermare</label>
          <textarea id="image-preferences-text" rows={2} value={draft} maxLength={2000} disabled={disabled} onChange={event => setDraft(event.target.value)} />
          <p className="image-review-note">Nessuna modifica finché non confermi. Gli interessi approvati verranno aggiunti tramite un messaggio in chat.</p></>}
      <div className="image-review-actions"><button type="button" className="button secondary" onClick={clear}>Scarta suggerimenti</button>
        {analysis.travel_relevant && <button type="button" className="button primary" disabled={disabled || !draft.trim() || draft.length > 2000} onClick={() => void confirm()}><Check size={16} aria-hidden="true" />Conferma preferenze</button>}</div>
    </div>}
  </section>
}
