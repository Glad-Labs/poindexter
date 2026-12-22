/* ──────────────────────────────────────────────────────────────
   Poindexter Operator Console — drill-in detail drawer.
   Verbose readout + action footer, dispatched by entity type.
   ────────────────────────────────────────────────────────────── */

/* ─── QA REVIEW — why the gate decided what it decided ──────────
   Renders PXQa.summarize() output: the headline (veto reason first),
   then rails grouped VETO → ADVISORY OBJECTION → PASSED, each with its
   score and feedback preview. Passes are collapsed behind a toggle so
   the reason for a flag is the first thing on screen. Every rail is
   the real rail — nothing is fabricated or hidden; an empty summary
   says so (feedback_no_dummy_data). */
function QaRailRow({ r, tone }) {
  const chip =
    tone === 'veto'
      ? ['red', 'VETO']
      : tone === 'adv'
        ? ['amber', 'ADVISORY']
        : ['mint', 'PASS'];
  return (
    <div style={{ marginBottom: 8 }}>
      <div
        className="mono"
        style={{
          fontSize: 11,
          display: 'flex',
          justifyContent: 'space-between',
          gap: 8,
        }}
      >
        <span
          className="c-text"
          style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}
        >
          <span className={`tag tag--${chip[0]}`} style={{ marginRight: 6 }}>
            {chip[1]}
          </span>
          {r.reviewer}
        </span>
        <span className="c-muted tnum">
          {r.score != null ? `${Math.round(r.score)}/100` : '—'}
        </span>
      </div>
      {r.feedback ? (
        <p
          className="c-dim"
          style={{ fontSize: 11, margin: '3px 0 0', lineHeight: 1.45 }}
        >
          {r.feedback}
        </p>
      ) : null}
    </div>
  );
}

function QaReview({ qa }) {
  const [showPasses, setShowPasses] = React.useState(false);
  const bad = qa.flagged || qa.vetoes.length > 0;
  return (
    <>
      <div className="section-label">
        QA review
        {qa.finalScore != null
          ? ` · gate score ${Math.round(qa.finalScore)}/100`
          : ''}
      </div>
      <p
        className="mono"
        style={{ fontSize: 11, margin: '0 0 10px', lineHeight: 1.5 }}
      >
        <span
          className={`tag ${bad ? 'tag--red' : 'tag--mint'}`}
          style={{ marginRight: 6 }}
        >
          {bad ? '⚑ FLAGGED' : '✓ PASSED'}
        </span>
        {qa.headline}
      </p>
      {qa.vetoes.map((r) => (
        <QaRailRow key={r.reviewer} r={r} tone="veto" />
      ))}
      {qa.advisoryFails.map((r) => (
        <QaRailRow key={r.reviewer} r={r} tone="adv" />
      ))}
      {qa.passes.length ? (
        <>
          <button
            type="button"
            className="mbtn"
            style={{ fontSize: 10, padding: '2px 8px', marginBottom: 8 }}
            onClick={() => setShowPasses((v) => !v)}
          >
            {showPasses ? 'Hide' : 'Show'} {qa.passes.length} passing rail
            {qa.passes.length === 1 ? '' : 's'}
          </button>
          {showPasses
            ? qa.passes.map((r) => (
                <QaRailRow key={r.reviewer} r={r} tone="pass" />
              ))
            : null}
        </>
      ) : null}
      {qa.source === 'none' ? (
        <p className="c-dim" style={{ fontSize: 11, margin: 0 }}>
          This draft carries no rail breakdown — open the trace for the run
          detail.
        </p>
      ) : null}
    </>
  );
}

function DL({ rows }) {
  return (
    <dl className="dl">
      {rows.map(([k, v], i) => (
        <React.Fragment key={i}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </React.Fragment>
      ))}
    </dl>
  );
}

/* Publish-slot picker logic lives in schedule-helpers.js (window.PXSchedule)
   so the node:test + vm suite can exercise it without a DOM — same split as
   chat-helpers.js / kpis.js. Only the rendering stays here. */
const {
  toLocalInput,
  slotPresets,
  slotState: computeSlotState,
  leadLabel,
} = window.PXSchedule;

// Gate-2 asset preview — the operator's only way to see/hear a pending
// medium before deciding (the file lives only on local disk until approved,
// so there's no plain <a href> or <video src> that could reach it without
// the console's own OAuth token). Fetches the bytes via PX.api.mediaPreviewBlob
// (authenticated) and plays them from a blob: URL — no server-side Range
// support needed since the whole (short) file is already in memory.
function MediaPreviewPlayer({ postId, medium }) {
  const [state, setState] = useState({ status: 'idle', url: '' });
  useEffect(() => {
    let alive = true;
    let objectUrl = '';
    if (!window.PX.api.isLive() || !postId || !medium) {
      setState({ status: 'unavailable', url: '' });
      return undefined;
    }
    setState({ status: 'loading', url: '' });
    window.PX.api
      .mediaPreviewBlob(postId, medium)
      .then((blob) => {
        if (!alive) return;
        objectUrl = URL.createObjectURL(blob);
        setState({ status: 'ready', url: objectUrl });
      })
      .catch((err) => {
        if (alive) setState({ status: 'error', url: '', error: err.message });
      });
    return () => {
      alive = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [postId, medium]);

  // The composed YouTube thumbnail of the long video or the Short (it uploads
  // with it, so it is reviewed with it). Absent → the player renders exactly
  // as before.
  const [thumb, setThumb] = useState('');
  useEffect(() => {
    let alive = true;
    let thumbUrl = '';
    setThumb('');
    if (
      (medium !== 'video' && medium !== 'video_short') ||
      !postId ||
      !window.PX.api.isLive() ||
      !window.PX.api.mediaThumbnailBlob
    )
      return undefined;
    window.PX.api
      .mediaThumbnailBlob(postId, medium)
      .then((blob) => {
        if (!alive || !blob) return;
        thumbUrl = URL.createObjectURL(blob);
        setThumb(thumbUrl);
      })
      .catch(() => {
        if (alive) setThumb('');
      });
    return () => {
      alive = false;
      if (thumbUrl) URL.revokeObjectURL(thumbUrl);
    };
  }, [postId, medium]);

  const note = (text, cls) => (
    <p className={`mono ${cls}`} style={{ fontSize: 11, marginTop: 8 }}>
      {text}
    </p>
  );
  if (state.status === 'unavailable')
    return note(
      'Connect to a live worker to preview the rendered file.',
      'c-dim'
    );
  if (state.status === 'loading') return note('Loading preview…', 'c-dim');
  if (state.status === 'error')
    return note(`Preview unavailable — ${state.error}`, 'c-red');
  if (state.status !== 'ready') return null;

  if (medium === 'podcast')
    return (
      <audio controls src={state.url} style={{ width: '100%', marginTop: 8 }} />
    );
  return (
    <>
      {thumb ? (
        <figure style={{ margin: '8px 0 0' }}>
          <img
            src={thumb}
            alt="YouTube thumbnail for this video"
            style={
              medium === 'video_short'
                ? { height: 320, borderRadius: 4, display: 'block' }
                : { width: '100%', borderRadius: 4, display: 'block' }
            }
          />
          <figcaption
            className="mono c-dim"
            style={{ fontSize: 11, marginTop: 4 }}
          >
            YouTube thumbnail — uploads with this video
          </figcaption>
        </figure>
      ) : null}
      <video
        controls
        src={state.url}
        poster={thumb || undefined}
        style={{ width: '100%', marginTop: 8, borderRadius: 4, maxHeight: 320 }}
      />
    </>
  );
}

function Drawer({ entity, onClose, actions, schedule, spacingHours }) {
  const open = !!entity;
  // Reject-with-feedback sub-state for the approve drawer. Two-gate model:
  // Approve STAGES the post; Reject sends it back to edit with operator notes.
  const [rejectOpen, setRejectOpen] = useState(false);
  const [feedback, setFeedback] = useState('');
  // Media reject: the reason chips (GET /api/media-approval/reject-reasons)
  // and the one picked. A media reject now says why, so the grade can be
  // checked against the operator's calls (none of them said why before
  // 2026-10-18). Reuses rejectOpen/feedback for the panel and the note.
  const [mediaReasons, setMediaReasons] = useState(null);
  const [mediaReason, setMediaReason] = useState('');
  // Slot-picker sub-state, same shape as rejectOpen: an inline panel that
  // takes over the body extension + footer rather than a nested modal.
  // `slot` is a datetime-local string (local wall clock, no zone).
  const [scheduleOpen, setScheduleOpen] = useState(false);
  const [slot, setSlot] = useState('');
  // Images sub-state (third inline panel): the "text is fine, an image is
  // bad" path. Neither action is a reject — the draft stays awaiting
  // approval and only images change. `imgList` is the fetched thumbnail
  // strip; `imgSel` the chosen regen target ('featured' | 'inline:N');
  // `imgBusy` blocks double-submits ('' | 'rebuild' | 'regen').
  const [imagesOpen, setImagesOpen] = useState(false);
  const [imgList, setImgList] = useState({ status: 'idle', items: [] });
  const [imgSel, setImgSel] = useState(null);
  const [imgPrompt, setImgPrompt] = useState('');
  const [allowStock, setAllowStock] = useState(false);
  const [imgBusy, setImgBusy] = useState('');
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  // Reset the reject panel whenever the drawer target changes. An entity
  // opened with `openReject` (the inbox row's ✕ quick-action) lands straight
  // on the "Reason for sending back" textarea instead of the action footer,
  // so operator notes can be typed without a second click.
  useEffect(() => {
    setRejectOpen(!!(entity && entity.openReject));
    setFeedback('');
    setMediaReason('');
    setScheduleOpen(false);
    setSlot('');
    setImagesOpen(false);
    setImgList({ status: 'idle', items: [] });
    setImgSel(null);
    setImgPrompt('');
    setAllowStock(false);
    setImgBusy('');
  }, [entity]);

  // Fetch the reject reasons the first time a media reject panel opens.
  useEffect(() => {
    const kind = entity && entity.data && entity.data.kind;
    if (!rejectOpen || kind !== 'media' || mediaReasons) return;
    let alive = true;
    window.PX.api
      .mediaRejectReasons()
      .then((r) => alive && setMediaReasons(Array.isArray(r) ? r : []))
      .catch(() => alive && setMediaReasons([]));
    return () => {
      alive = false;
    };
  }, [rejectOpen, entity, mediaReasons]);

  // Load the draft's image list when the Images panel opens. The task detail
  // read serves content from the same max-version pipeline_versions row the
  // regen route rewrites (content_tasks view), so the inline numbering the
  // strip shows is the numbering the server will act on. Live-only, same as
  // MediaPreviewPlayer: mock mode has no draft body to parse, and a
  // fabricated strip would misreport what a click regenerates.
  const imagesEntityId =
    imagesOpen && entity && entity.type === 'inbox'
      ? (entity.data.detail && entity.data.detail.task) || entity.data.id
      : null;
  useEffect(() => {
    if (!imagesEntityId) return undefined;
    if (!window.PX.api.isLive()) {
      setImgList({ status: 'unavailable', items: [] });
      return undefined;
    }
    let alive = true;
    setImgList({ status: 'loading', items: [] });
    window.PX.api
      .getTask(imagesEntityId)
      .then((t) => {
        if (!alive) return;
        const items = window.PXImages.listImages(
          (t && t.content) || '',
          t && t.featured_image_url
        );
        setImgList({ status: 'ready', items });
      })
      .catch((err) => {
        if (alive)
          setImgList({ status: 'error', items: [], error: err.message });
      });
    return () => {
      alive = false;
    };
  }, [imagesEntityId]);

  // Derived slot state, shared by the picker body and its footer so the
  // hint text and the Schedule button can never disagree about whether the
  // chosen time is usable.
  const slotState = computeSlotState(slot);
  const queueDepth = (schedule && schedule.rows && schedule.rows.length) || 0;

  let title = '',
    eyebrow = '',
    body = null,
    foot = null;

  if (entity) {
    const e = entity.data;
    switch (entity.type) {
      case 'inbox': {
        const d = e.detail || {};
        if (e.kind === 'approve') {
          eyebrow = 'CONTENT · AWAITING APPROVAL';
          title = e.title;
          body = (
            <>
              {d.featured_image_url ? (
                <>
                  <div className="section-label">Featured image</div>
                  <img
                    src={d.featured_image_url}
                    alt=""
                    loading="lazy"
                    style={{
                      width: '100%',
                      borderRadius: 8,
                      border: '1px solid var(--gl-hairline-strong)',
                      marginBottom: 12,
                      display: 'block',
                    }}
                  />
                </>
              ) : null}
              {d.audio_url ? (
                <>
                  <div className="section-label">
                    Podcast episode
                    {d.task_type ? ` · ${d.task_type}` : ''}
                  </div>
                  {/* The artifact IS the audio (architect plan runs) — a
                      blog-style empty draft preview here read as broken. */}
                  <audio
                    controls
                    preload="metadata"
                    src={d.audio_url}
                    style={{ width: '100%', margin: '4px 0 10px' }}
                  />
                </>
              ) : null}
              <div
                className="section-label"
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                }}
              >
                <span>{d.audio_url ? 'Notes' : 'Draft preview'}</span>
                {d.preview_url ? (
                  <a
                    className="mbtn mbtn--ghost"
                    href={d.preview_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    title="Open the rendered draft in a new tab"
                    style={{ textDecoration: 'none' }}
                  >
                    <Icon name="link" size={12} />
                    Open preview
                  </a>
                ) : null}
              </div>
              <div className="preview">
                <h4>{e.title}</h4>
                <p>
                  {d.excerpt || (
                    <span className="c-dim">No preview available.</span>
                  )}
                </p>
                {d.topic ? (
                  <p className="mono c-dim" style={{ fontSize: 10 }}>
                    {d.topic}
                    {e.age ? ` · ${e.age}` : ''}
                  </p>
                ) : null}
              </div>
              {d.quality != null ? (
                <>
                  <div className="section-label">
                    Quality · {Math.round(d.quality)}/100
                  </div>
                  {Array.isArray(d.breakdown) && d.breakdown.length ? (
                    d.breakdown.map(([k, v]) => (
                      <div key={k} style={{ marginBottom: 8 }}>
                        <div
                          className="mono"
                          style={{
                            fontSize: 11,
                            display: 'flex',
                            justifyContent: 'space-between',
                            marginBottom: 3,
                          }}
                        >
                          <span className="c-muted">{k}</span>
                          <span className="c-text tnum">{v}</span>
                        </div>
                        <Meter
                          value={v}
                          max={100}
                          color={v >= 80 ? 'mint' : 'amber'}
                        />
                      </div>
                    ))
                  ) : (
                    <Meter
                      value={Math.round(d.quality)}
                      max={100}
                      color={d.quality >= 80 ? 'mint' : 'amber'}
                    />
                  )}
                </>
              ) : null}
              {d.qa ? <QaReview qa={d.qa} /> : null}
              <div className="section-label">Routing</div>
              <DL
                rows={[
                  ['Topic', d.topic || '—'],
                  ['Stage', d.pipeline || 'awaiting_approval'],
                  ['Task', d.task || e.id],
                ]}
              />
              {rejectOpen ? (
                <div className="field" style={{ marginTop: 14 }}>
                  <label>Rejection notes</label>
                  <textarea
                    autoFocus
                    rows={3}
                    value={feedback}
                    onChange={(ev) => setFeedback(ev.target.value)}
                    placeholder="What needs to change — or why this topic should be dropped?"
                    style={{ resize: 'vertical' }}
                  />
                  <p
                    className="c-dim"
                    style={{ fontSize: 11, margin: '6px 0 0', lineHeight: 1.5 }}
                  >
                    <b>Send back to edit</b> regenerates the post and returns it
                    here for review. <b>Reject for good</b> closes the task out
                    — nothing regenerates. Use it for a bad topic or a quiet-day
                    dev diary you don&rsquo;t want written at all. Only the
                    images wrong? Cancel and use <b>Images</b> instead — it
                    rebuilds them without touching the text.
                  </p>
                </div>
              ) : null}
              {imagesOpen ? (
                <div className="field" style={{ marginTop: 14 }}>
                  <label>Images — rebuild without touching the text</label>
                  {imgList.status === 'unavailable' ? (
                    <p className="mono c-dim" style={{ fontSize: 11 }}>
                      Connect to a live worker to manage draft images.
                    </p>
                  ) : imgList.status === 'loading' ? (
                    <p className="mono c-dim" style={{ fontSize: 11 }}>
                      Loading draft images…
                    </p>
                  ) : imgList.status === 'error' ? (
                    <p className="mono c-red" style={{ fontSize: 11 }}>
                      Could not load the draft — {imgList.error}
                    </p>
                  ) : imgList.status === 'ready' &&
                    imgList.items.length === 0 ? (
                    <p className="mono c-dim" style={{ fontSize: 11 }}>
                      This draft has no images yet — <b>Rebuild all</b> plans
                      and generates a fresh set from the text.
                    </p>
                  ) : (
                    <>
                      <p
                        className="c-dim"
                        style={{
                          fontSize: 11,
                          margin: '0 0 8px',
                          lineHeight: 1.5,
                        }}
                      >
                        Pick one image to regenerate, or rebuild them all. The
                        text is never touched; the draft stays here for review.
                      </p>
                      <div
                        style={{
                          display: 'flex',
                          gap: 8,
                          flexWrap: 'wrap',
                          marginBottom: 8,
                        }}
                      >
                        {imgList.items.map((img) => (
                          <button
                            key={img.which}
                            type="button"
                            title={`${img.label} — click to select for regen`}
                            onClick={() => {
                              setImgSel(img.which);
                              setImgPrompt(
                                window.PXImages.defaultPrompt(
                                  img,
                                  (e.detail && e.detail.topic) || e.title || ''
                                )
                              );
                            }}
                            style={{
                              width: 104,
                              padding: 0,
                              cursor: 'pointer',
                              background: 'transparent',
                              border:
                                imgSel === img.which
                                  ? '2px solid var(--gl-cyan)'
                                  : '1px solid var(--gl-hairline-strong)',
                              borderRadius: 6,
                              overflow: 'hidden',
                            }}
                          >
                            <img
                              src={img.url}
                              alt={img.alt || img.label}
                              loading="lazy"
                              style={{
                                width: '100%',
                                height: 64,
                                objectFit: 'cover',
                                display: 'block',
                              }}
                            />
                            <span
                              className="mono"
                              style={{
                                display: 'block',
                                fontSize: 10,
                                padding: '3px 4px',
                                color:
                                  imgSel === img.which
                                    ? 'var(--gl-cyan)'
                                    : 'var(--gl-dim)',
                              }}
                            >
                              {img.label}
                            </span>
                          </button>
                        ))}
                      </div>
                      {imgSel ? (
                        <>
                          <label style={{ marginTop: 6 }}>
                            New-image prompt · {imgSel}
                          </label>
                          <textarea
                            rows={2}
                            value={imgPrompt}
                            onChange={(ev) => setImgPrompt(ev.target.value)}
                            placeholder="What should this image show?"
                            style={{ resize: 'vertical' }}
                          />
                        </>
                      ) : null}
                    </>
                  )}
                  <label
                    className="mono c-dim"
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: 6,
                      fontSize: 11,
                      marginTop: 8,
                      cursor: 'pointer',
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={allowStock}
                      onChange={(ev) => setAllowStock(ev.target.checked)}
                      style={{ margin: 0 }}
                    />
                    Allow stock-photo fallback on full rebuild (otherwise a
                    failed generation fails the rebuild loudly)
                  </label>
                  <p
                    className="c-dim"
                    style={{ fontSize: 11, margin: '6px 0 0', lineHeight: 1.5 }}
                  >
                    <b>Rebuild all</b> queues a pipeline job that re-plans every
                    image from the article text — the draft refreshes here when
                    it finishes. <b>Regenerate selected</b> renders one image
                    now from your prompt; it can take a few minutes on the GPU.
                  </p>
                </div>
              ) : null}
              {scheduleOpen ? (
                <div className="field" style={{ marginTop: 14 }}>
                  <label>Publish slot</label>
                  <div
                    style={{
                      display: 'flex',
                      gap: 6,
                      flexWrap: 'wrap',
                      marginBottom: 8,
                    }}
                  >
                    {slotPresets(schedule, spacingHours).map(([label, d]) => (
                      <button
                        key={label}
                        type="button"
                        className="mbtn mbtn--ghost"
                        style={{ padding: '5px 9px', fontSize: 11 }}
                        onClick={() => setSlot(toLocalInput(d))}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                  <input
                    autoFocus
                    type="datetime-local"
                    value={slot}
                    min={toLocalInput(new Date())}
                    onChange={(ev) => setSlot(ev.target.value)}
                  />
                  <p
                    className="c-dim"
                    style={{ fontSize: 11, margin: '6px 0 0', lineHeight: 1.5 }}
                  >
                    {slotState.valid ? (
                      <>
                        Publishes{' '}
                        <b>
                          {slotState.date.toLocaleString([], {
                            weekday: 'short',
                            month: 'short',
                            day: 'numeric',
                            hour: '2-digit',
                            minute: '2-digit',
                          })}
                        </b>{' '}
                        — in {leadLabel(slotState.lead)}, your local time.
                        {queueDepth > 0 ? (
                          <>
                            {' '}
                            {queueDepth} post{queueDepth === 1 ? '' : 's'}{' '}
                            already queued.
                          </>
                        ) : null}
                      </>
                    ) : slotState.reason === 'past' ? (
                      <span className="c-amber">
                        That slot is in the past — the publisher sweeps every
                        60s, so it would ship almost immediately. Pick a future
                        time.
                      </span>
                    ) : (
                      <>
                        Approving stages the post; the slot promotes it to the
                        publish queue. Nothing goes live until the time you
                        pick.
                      </>
                    )}
                  </p>
                </div>
              ) : null}
            </>
          );
          // Two explicit reject buttons, no implicit default — the CLI learned
          // this the hard way (an omitted --retry/--final silently regenerated
          // a duplicate topic), so the console asks the same question outright:
          // regenerate (rejected_retry) vs close out (rejected_final).
          foot = rejectOpen ? (
            <>
              <button
                className="mbtn mbtn--amber"
                style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
                title="rejected_retry — the pipeline rewrites it and it comes back here"
                onClick={() => {
                  e.detail = { ...(e.detail || {}), feedback };
                  actions.reject(e);
                }}
              >
                <Icon name="retry" size={13} />
                Send back to edit
              </button>
              <button
                className="mbtn mbtn--danger"
                style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
                title="rejected_final — closes the task out, nothing regenerates"
                onClick={() => {
                  e.detail = { ...(e.detail || {}), feedback };
                  actions.reject(e, { final: true });
                }}
              >
                <Icon name="x" size={13} />
                Reject for good
              </button>
              <button
                className="mbtn mbtn--ghost"
                style={{ padding: '10px 14px' }}
                onClick={() => {
                  setRejectOpen(false);
                  setFeedback('');
                }}
              >
                Cancel
              </button>
            </>
          ) : scheduleOpen ? (
            <>
              <button
                className="mbtn mbtn--primary"
                style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
                disabled={!slotState.valid}
                title={
                  slotState.valid
                    ? 'Approve + queue for publish at the chosen time'
                    : 'Pick a future time first'
                }
                onClick={() => actions.schedule(e, slotState.date)}
              >
                <Icon name="check" size={13} />
                Schedule
              </button>
              <button
                className="mbtn mbtn--ghost"
                style={{ padding: '10px 14px' }}
                onClick={() => {
                  setScheduleOpen(false);
                  setSlot('');
                }}
              >
                Cancel
              </button>
            </>
          ) : imagesOpen ? (
            <>
              <button
                className="mbtn mbtn--amber"
                style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
                disabled={imgBusy !== '' || imgList.status === 'unavailable'}
                title="Queue the image_rebuild pipeline — every image re-planned from the text; the body is never touched"
                onClick={async () => {
                  setImgBusy('rebuild');
                  const res = await actions.rebuildImages(e, { allowStock });
                  // Success closes the drawer (entity reset clears state);
                  // only the failure path needs the button back.
                  if (!res) setImgBusy('');
                }}
              >
                <Icon name="refresh" size={13} />
                {imgBusy === 'rebuild' ? 'Queuing…' : 'Rebuild all'}
              </button>
              <button
                className="mbtn mbtn--primary"
                style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
                disabled={
                  imgBusy !== '' ||
                  !imgSel ||
                  !imgPrompt.trim() ||
                  imgList.status !== 'ready'
                }
                title={
                  imgSel
                    ? `Render a new ${imgSel} image from the prompt and swap it into the draft — a real GPU render, can take a few minutes`
                    : 'Select an image in the strip first'
                }
                onClick={async () => {
                  const which = imgSel;
                  setImgBusy('regen');
                  const res = await actions.regenImage(
                    e,
                    which,
                    imgPrompt.trim()
                  );
                  setImgBusy('');
                  if (res && res.new_url) {
                    // Swap the fresh URL into the strip in place. If the
                    // operator moved on (entity change reset the list to
                    // []), this maps over nothing — no stale resurrect.
                    setImgList((prev) => ({
                      ...prev,
                      items: prev.items.map((img) =>
                        img.which === which ? { ...img, url: res.new_url } : img
                      ),
                    }));
                  }
                }}
              >
                <Icon name="image" size={13} />
                {imgBusy === 'regen' ? 'Rendering…' : 'Regenerate selected'}
              </button>
              <button
                className="mbtn mbtn--ghost"
                style={{ padding: '10px 14px' }}
                title={
                  imgBusy === 'regen'
                    ? 'Close — the render keeps going server-side and lands on the draft when done'
                    : 'Back to the approve actions'
                }
                onClick={() => {
                  setImagesOpen(false);
                  setImgSel(null);
                  setImgPrompt('');
                }}
              >
                Cancel
              </button>
            </>
          ) : (
            <>
              <button
                className="mbtn mbtn--primary"
                style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
                title="Stage for publish — does not go live"
                onClick={() => actions.approve(e)}
              >
                <Icon name="check" size={13} />
                Approve
              </button>
              <button
                className="mbtn"
                style={{ padding: '10px 14px' }}
                title="Approve + pick a publish slot"
                onClick={() => {
                  // Seed the input with the first preset so the picker
                  // opens on a valid, confirmable slot rather than an
                  // empty box with a disabled button.
                  const first = slotPresets(schedule, spacingHours)[0];
                  setSlot(toLocalInput(first[1]));
                  setScheduleOpen(true);
                }}
              >
                Schedule
              </button>
              {d.task_type !== 'podcast' ? (
                // The surgical middle path between Approve and Reject: the
                // text is fine, an image is bad. Rebuild/regen images on the
                // draft without a reject (a reject regenerates the text too).
                // Hidden for podcast tasks — their artifact is audio.
                <button
                  className="mbtn"
                  style={{ padding: '10px 14px' }}
                  title="Rebuild all images or regenerate one — never touches the text"
                  onClick={() => setImagesOpen(true)}
                >
                  <Icon name="image" size={13} />
                  Images
                </button>
              ) : null}
              <button
                className="mbtn mbtn--ghost mbtn--danger"
                style={{ padding: '10px 14px' }}
                onClick={() => setRejectOpen(true)}
              >
                <Icon name="x" size={13} />
                Reject
              </button>
            </>
          );
        } else if (e.kind === 'fail') {
          eyebrow = 'PIPELINE · FAILED TASK';
          title = `Task #${d.task}`;
          body = (
            <>
              <div className="section-label">Failure</div>
              <div
                className="preview"
                style={{ borderLeftColor: 'var(--gl-red)' }}
              >
                <p className="mono c-red" style={{ margin: 0, fontSize: 12 }}>
                  {d.error}
                </p>
              </div>
              <div className="section-label">Trace</div>
              <div className="gl-log" style={{ fontSize: 11 }}>
                {d.trace}
              </div>
              <div className="section-label">Context</div>
              <DL
                rows={[
                  ['Topic', d.topic],
                  ['Stage', d.stage],
                  ['Retries', `${d.retries} / 3`],
                  ['Last run', d.lastRun],
                ]}
              />
            </>
          );
          foot = (
            <>
              <button
                className="mbtn mbtn--amber"
                style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
                onClick={() => actions.retry(e)}
              >
                <Icon name="retry" size={13} />
                Retry task
              </button>
              <button
                className="mbtn"
                style={{ padding: '10px 14px' }}
                onClick={() => actions.skipStage(e)}
              >
                Skip stage
              </button>
              <button
                className="mbtn mbtn--danger mbtn--ghost"
                style={{ padding: '10px 14px' }}
                onClick={() => actions.kill(e)}
              >
                <Icon name="kill" size={13} />
                Kill
              </button>
            </>
          );
        } else if (e.kind === 'alert') {
          eyebrow = `ALERT · ${d.severity?.toUpperCase()}`;
          title = e.title;
          body = (
            <>
              <div className="section-label">Detail</div>
              <p className="gl-body" style={{ fontSize: 13, marginTop: 0 }}>
                {d.detail}
              </p>
              <div className="section-label">Recommended</div>
              <div className="preview">
                <p style={{ margin: 0 }}>{d.recommend}</p>
              </div>
              <div className="section-label">Source</div>
              <DL
                rows={[
                  ['Probe', d.probe],
                  ['Origin', d.source],
                  ['Severity', d.severity],
                  ['First seen', d.firstSeen],
                ]}
              />
            </>
          );
          foot = (
            <>
              <button
                className="mbtn mbtn--primary"
                style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
                onClick={() => actions.ack(e)}
              >
                <Icon name="check" size={13} />
                Acknowledge
              </button>
              <button
                className="mbtn mbtn--amber"
                style={{ padding: '10px 14px' }}
                onClick={() => actions.runProbe(e)}
              >
                <Icon name="bolt" size={13} />
                Re-run probe
              </button>
              <button
                className="mbtn mbtn--ghost"
                style={{ padding: '10px 14px' }}
                onClick={() => actions.snooze(e)}
              >
                Snooze 1h
              </button>
            </>
          );
        } else if (e.kind === 'drift') {
          eyebrow = 'OPERATOR URL DRIFT';
          title = d.surface;
          body = (
            <>
              <div className="section-label">Failure</div>
              <DL
                rows={[
                  [
                    'URL',
                    <span
                      className="c-amber"
                      style={{ wordBreak: 'break-all' }}
                    >
                      {d.url}
                    </span>,
                  ],
                  ['Error', <span className="c-red">{d.error}</span>],
                  ['First seen', d.firstSeen],
                ]}
              />
              <div className="section-label">Recommended fix</div>
              <p className="gl-body" style={{ fontSize: 13, marginTop: 0 }}>
                {d.recommend}
              </p>
              <div className="gl-log" style={{ fontSize: 11 }}>
                <span className="c-mint">$</span> {d.fix}
              </div>
            </>
          );
          foot = (
            <>
              <button
                className="mbtn mbtn--primary"
                style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
                onClick={() => actions.fix(e)}
              >
                <Icon name="bolt" size={13} />
                Apply fix
              </button>
              <button
                className="mbtn"
                style={{ padding: '10px 14px' }}
                onClick={() => actions.runProbe(e)}
              >
                Re-probe
              </button>
            </>
          );
        } else if (e.kind === 'media') {
          eyebrow = `MEDIA · ${(e.detail.medium || '').toUpperCase()} · GATE 2`;
          title = e.detail.title;
          body = (
            <>
              <div className="section-label">Rendered asset</div>
              <div
                className="preview"
                style={{ borderLeftColor: 'var(--gl-mint)' }}
              >
                <h4 style={{ fontSize: 16 }}>{e.detail.title}</h4>
                <p className="mono c-dim" style={{ margin: 0, fontSize: 11 }}>
                  {e.detail.medium}
                  {e.detail.dur ? ` · ${e.detail.dur}` : ''} · quality{' '}
                  {e.detail.quality ?? '—'}
                  {e.detail.shots ? ` · ${e.detail.shots} shots` : ''}
                </p>
                <MediaPreviewPlayer
                  postId={e.detail.post_id}
                  medium={e.detail.medium}
                />
              </div>
              {e.detail.youtube_title ? (
                <>
                  <div className="section-label">
                    YouTube — uploads with this Short
                  </div>
                  <DL
                    rows={[
                      ['Title', e.detail.youtube_title],
                      ['Description', e.detail.youtube_description || '—'],
                    ]}
                  />
                </>
              ) : null}
              <div className="section-label">Pipeline</div>
              <DL
                rows={[
                  ['Medium', e.detail.medium],
                  ['Duration', e.detail.dur || '—'],
                  ['Quality', e.detail.quality ?? '—'],
                  ['Stage', e.detail.stage],
                  ['Shot list', e.detail.shots || '—'],
                ]}
              />
              {rejectOpen ? (
                <div className="field" style={{ marginTop: 14 }}>
                  <label>Why reject it?</label>
                  <div
                    style={{
                      display: 'flex',
                      flexWrap: 'wrap',
                      gap: 6,
                      margin: '4px 0 10px',
                    }}
                  >
                    {mediaReasons === null ? (
                      <span className="mono c-dim" style={{ fontSize: 11 }}>
                        Loading reasons…
                      </span>
                    ) : mediaReasons.length === 0 ? (
                      <span className="mono c-dim" style={{ fontSize: 11 }}>
                        No reasons configured (media_reject_reasons). Say why in
                        the note.
                      </span>
                    ) : (
                      mediaReasons.map((r) => (
                        <button
                          key={r.code}
                          type="button"
                          aria-pressed={mediaReason === r.code}
                          className={
                            mediaReason === r.code ? 'mbtn mbtn--amber' : 'mbtn'
                          }
                          style={{ padding: '6px 10px', fontSize: 12 }}
                          onClick={() =>
                            setMediaReason(mediaReason === r.code ? '' : r.code)
                          }
                        >
                          {r.label}
                        </button>
                      ))
                    )}
                  </div>
                  <textarea
                    rows={2}
                    value={feedback}
                    onChange={(ev) => setFeedback(ev.target.value)}
                    placeholder="Anything specific? (optional, e.g. voice cracks at 0:12)"
                    style={{ resize: 'vertical' }}
                  />
                  <p
                    className="c-dim"
                    style={{ fontSize: 11, margin: '6px 0 0', lineHeight: 1.5 }}
                  >
                    The reason is stored with the rejection, so the media grade
                    can be checked against your calls.
                  </p>
                </div>
              ) : null}
            </>
          );
          // Gate-2 approve/reject → media-approval decide (not the post-approval
          // reject). Reject opens the reason panel first; the handlers close
          // the drawer + roll back on failure.
          const needsReason = !!(mediaReasons && mediaReasons.length);
          foot = rejectOpen ? (
            <>
              <button
                className="mbtn mbtn--danger"
                style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
                disabled={needsReason && !mediaReason}
                title={
                  needsReason && !mediaReason
                    ? 'Pick a reason first'
                    : 'Reject — it regenerates'
                }
                onClick={() =>
                  actions.mediaReject(e.detail, {
                    reason: mediaReason,
                    notes: feedback,
                  })
                }
              >
                <Icon name="x" size={13} />
                Reject
              </button>
              <button
                className="mbtn mbtn--ghost"
                style={{ padding: '10px 14px' }}
                onClick={() => {
                  setRejectOpen(false);
                  setMediaReason('');
                  setFeedback('');
                }}
              >
                Cancel
              </button>
            </>
          ) : (
            <>
              <button
                className="mbtn mbtn--primary"
                style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
                onClick={() => actions.mediaApprove(e.detail)}
              >
                <Icon name="check" size={13} />
                Approve · clear for dispatch
              </button>
              <button
                className="mbtn mbtn--danger mbtn--ghost"
                style={{ padding: '10px 14px' }}
                onClick={() => setRejectOpen(true)}
              >
                <Icon name="x" size={13} />
                Reject
              </button>
            </>
          );
        } else if (e.kind === 'social') {
          const draft = d.draft || {};
          const pcfg = draft.platform_config || {};
          const pcfgRows = Object.entries(pcfg).map(([k, v]) => [
            k,
            typeof v === 'object' ? JSON.stringify(v) : String(v),
          ]);
          eyebrow = `SOCIAL · ${String(
            draft.platform || 'draft'
          ).toUpperCase()} · AWAITING APPROVAL`;
          // A clean, non-truncated header. The inbox row's `e.title` is a
          // `trunc(content, 60)` label for the narrow list — reusing it here
          // showed a clipped "…" in a drawer that has room for the full copy
          // (which the preview below renders in full).
          title = `${String(draft.platform || 'social').replace(/^./, (c) =>
            c.toUpperCase()
          )} promo`;
          body = (
            <>
              <div className="section-label">Post preview</div>
              <div
                className="preview"
                style={{ borderLeftColor: 'var(--gl-amber)' }}
              >
                {draft.content ? (
                  <p
                    style={{
                      margin: 0,
                      whiteSpace: 'pre-wrap',
                      lineHeight: 1.5,
                    }}
                  >
                    {draft.content}
                  </p>
                ) : (
                  <p className="c-dim" style={{ margin: 0 }}>
                    No content on this draft.
                  </p>
                )}
              </div>
              {pcfgRows.length ? (
                <>
                  <div className="section-label">Platform options</div>
                  <DL rows={pcfgRows} />
                </>
              ) : null}
              <div className="section-label">Routing</div>
              <DL
                rows={[
                  ['Platform', draft.platform || '—'],
                  ['Status', draft.status || 'pending'],
                  [
                    'Linked post',
                    draft.post_id ? String(draft.post_id).slice(0, 8) : '—',
                  ],
                  ['Retries', String(draft.retry_count ?? 0)],
                  ['Queued', e.age || '—'],
                ]}
              />
              {draft.error ? (
                <>
                  <div className="section-label">Last error</div>
                  <div
                    className="preview"
                    style={{ borderLeftColor: 'var(--gl-red)' }}
                  >
                    <p
                      className="mono c-dim"
                      style={{ margin: 0, fontSize: 11 }}
                    >
                      {draft.error}
                    </p>
                  </div>
                </>
              ) : null}
            </>
          );
          // Approve → queue the draft to Postiz; reject → mark it rejected. Both
          // handlers accept the inbox item (they unwrap detail.draft), close the
          // drawer, and roll the optimistic removal back on failure.
          foot = (
            <>
              <button
                className="mbtn mbtn--primary"
                style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
                title="Approve — queues this draft for posting via Postiz"
                onClick={() => actions.socialApproveDraft(e)}
              >
                <Icon name="check" size={13} />
                Post · queue for Postiz
              </button>
              <button
                className="mbtn mbtn--danger mbtn--ghost"
                style={{ padding: '10px 14px' }}
                onClick={() => actions.socialRejectDraft(e)}
              >
                <Icon name="x" size={13} />
                Reject
              </button>
            </>
          );
        } else if (e.kind === 'gate') {
          // Graph approval gate (kind='gate' — /api/gates/pending rows). The
          // artifact is the operator-review payload the approval_gate atom
          // captured; for seo_refresh_gate that's the PROPOSED seo_title /
          // seo_description (the actual thing approval republishes). Other
          // gates fall back to a generic artifact listing so a future gate
          // never opens a blank drawer (the #2363 lesson).
          const a = d.artifact || {};
          const gateName = d.gate_name || 'gate';
          const isSeoMeta = !!(a.seo_title || a.seo_description);
          const generic = Object.entries(a)
            .filter(([k]) => !['gate', 'task_id'].includes(k))
            .map(([k, v]) => [
              k,
              typeof v === 'object' ? JSON.stringify(v) : String(v),
            ]);
          eyebrow = `PIPELINE · PAUSED · ${String(gateName).toUpperCase()}`;
          title = a.title || e.title;
          body = (
            <>
              {isSeoMeta ? (
                <>
                  <div className="section-label">
                    Proposed meta · goes live on approve
                  </div>
                  <div
                    className="preview"
                    style={{ borderLeftColor: 'var(--gl-amber)' }}
                  >
                    <h4 style={{ fontSize: 15 }}>
                      {a.seo_title || (
                        <span className="c-dim">(title unchanged)</span>
                      )}
                    </h4>
                    <p style={{ margin: 0, lineHeight: 1.5 }}>
                      {a.seo_description || (
                        <span className="c-dim">(description unchanged)</span>
                      )}
                    </p>
                  </div>
                  <div className="section-label">Current post</div>
                  <DL
                    rows={[
                      ['Title', a.title || '—'],
                      ['Slug', a.post_slug || '—'],
                      ['Target query', a.target_query || '(page-level)'],
                      // Lock-2 graduation progress ("3/5 trailing clean
                      // approvals toward auto-publish") — present only on
                      // gates with a graduation_setting configured.
                      ...(a.graduation_progress
                        ? [['Autonomy', a.graduation_progress]]
                        : []),
                    ]}
                  />
                </>
              ) : generic.length ? (
                <>
                  <div className="section-label">Under review</div>
                  <DL rows={generic} />
                </>
              ) : (
                <div className="preview">
                  <p className="c-dim" style={{ margin: 0 }}>
                    No review artifact on this gate.
                  </p>
                </div>
              )}
              <div className="section-label">Routing</div>
              <DL
                rows={[
                  ['Gate', gateName],
                  ['Task', String(d.task_id || e.id).slice(0, 8)],
                  ['Status', d.status || 'awaiting_gate'],
                  ['Paused', e.age || '—'],
                ]}
              />
            </>
          );
          // Approve → records the approval and resumes the paused graph from
          // its checkpoint server-side (202; a failed resume rolls back and
          // the row reappears on the next poll). Reject → dismisses the run.
          foot = (
            <>
              <button
                className="mbtn mbtn--primary"
                style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
                title="Approve — resume the paused pipeline"
                onClick={() => actions.gateApprove(e)}
              >
                <Icon name="check" size={13} />
                Approve · resume pipeline
              </button>
              <button
                className="mbtn mbtn--danger mbtn--ghost"
                style={{ padding: '10px 14px' }}
                title="Reject — dismiss this run"
                onClick={() => actions.gateReject(e)}
              >
                <Icon name="x" size={13} />
                Reject
              </button>
            </>
          );
        }
        break;
      }
      case 'service': {
        eyebrow = 'CONTAINER';
        title = e.name;
        body = (
          <>
            <div className="section-label">Status</div>
            <DL
              rows={[
                [
                  'State',
                  <StatusText
                    kind={
                      e.status === 'ok'
                        ? 'ok'
                        : e.status === 'warn'
                          ? 'warn'
                          : 'err'
                    }
                  >
                    {e.status === 'ok'
                      ? 'healthy'
                      : e.status === 'warn'
                        ? 'degraded'
                        : 'down'}
                  </StatusText>,
                ],
                ['Image', e.img],
                ['Port', e.port || '—'],
                ['Uptime', e.uptime],
                ['Last probe', e.probe],
              ]}
            />
            <div className="section-label">Resources</div>
            <div style={{ marginBottom: 10 }}>
              <div
                className="mono"
                style={{
                  fontSize: 11,
                  display: 'flex',
                  justifyContent: 'space-between',
                  marginBottom: 3,
                }}
              >
                <span className="c-muted">CPU</span>
                <span className="c-text tnum">
                  {dash(e.cpu, (v) => v + '%')}
                </span>
              </div>
              <Meter
                value={e.cpu}
                max={100}
                color={e.cpu > 80 ? 'amber' : ''}
              />
            </div>
            <div>
              <div
                className="mono"
                style={{
                  fontSize: 11,
                  display: 'flex',
                  justifyContent: 'space-between',
                  marginBottom: 3,
                }}
              >
                <span className="c-muted">Memory</span>
                <span className="c-text tnum">
                  {dash(e.mem, (v) => v + ' MB')}
                </span>
              </div>
              <Meter
                value={e.mem}
                max={12000}
                color={e.mem > 9000 ? 'amber' : ''}
              />
            </div>
          </>
        );
        foot = (
          <>
            <button
              className="mbtn mbtn--primary"
              style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
              onClick={() => actions.restart(e)}
            >
              <Icon name="retry" size={13} />
              Restart
            </button>
            <button
              className="mbtn"
              style={{ padding: '10px 14px' }}
              onClick={() => actions.probe(e)}
            >
              <Icon name="bolt" size={13} />
              Probe
            </button>
            <button
              className="mbtn mbtn--ghost"
              style={{ padding: '10px 14px' }}
              onClick={() => actions.logs(e)}
            >
              Logs
            </button>
          </>
        );
        break;
      }
      case 'gpu': {
        const g = e;
        eyebrow = 'HARDWARE';
        title = `GPU · ${g.name || 'GPU 0'}`;
        // Live keeps a rolling window of real samples (one per 3 s poll), so
        // the heading counts them. It used to say "last hour" over the
        // seed's 26 demo points.
        const gLive = window.PX.api.isLive();
        const nHist = (g.utilHist || []).length;
        body = (
          <>
            <div className="section-label">Live telemetry</div>
            <DL
              rows={[
                ['Utilization', dash(g.util, (v) => v + '%')],
                ['Temperature', dash(g.temp, (v) => v + '°C')],
                ['Power', `${dash(g.power)} / ${dash(g.powerMax)} W`],
                ['VRAM', `${dash(g.vramUsed)} / ${dash(g.vramTotal)} GB`],
                ['Fan', dash(g.fan, (v) => v + '%')],
                [
                  'Clock',
                  g.clockMax != null
                    ? `${dash(g.clock)} / ${g.clockMax} MHz`
                    : dash(g.clock, (v) => v + ' MHz'),
                ],
                ['Driver', g.driver || '— · not exported'],
              ]}
            />
            <div className="section-label">
              {gLive
                ? `Utilization · last ${nHist} sample${nHist === 1 ? '' : 's'} (3 s apart)`
                : 'Utilization · last hour'}
            </div>
            <div
              style={{
                background: 'var(--gl-surface)',
                padding: '12px 10px',
                border: '1px solid var(--gl-hairline)',
              }}
            >
              <Sparkline data={g.utilHist} color="var(--gl-cyan)" height={64} />
            </div>
            <div className="section-label">VRAM by process</div>
            {(g.procs || []).length === 0 && (
              <div className="mono c-dim" style={{ fontSize: 11 }}>
                — no per-process VRAM series is exported
              </div>
            )}
            {(g.procs || []).map((p) => (
              <div key={p.name} style={{ marginBottom: 9 }}>
                <div
                  className="mono"
                  style={{
                    fontSize: 11,
                    display: 'flex',
                    justifyContent: 'space-between',
                    marginBottom: 3,
                  }}
                >
                  <span className="c-muted">{p.name}</span>
                  <span className="c-text tnum">{p.vram} GB</span>
                </div>
                <Meter value={p.vram} max={g.vramTotal} />
              </div>
            ))}
          </>
        );
        foot = (
          <button
            className="mbtn mbtn--ghost"
            style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
            onClick={onClose}
          >
            Close
          </button>
        );
        break;
      }
      case 'task': {
        eyebrow = `PIPELINE · ${e.stage.toUpperCase()}`;
        title = `Task #${e.id}`;
        body = (
          <>
            <div className="section-label">Task</div>
            <div
              className="preview"
              style={{ borderLeftColor: 'var(--gl-cyan)' }}
            >
              <h4 style={{ fontSize: 15 }}>{e.topic}</h4>
            </div>
            <div className="section-label">State</div>
            <DL
              rows={[
                ['Stage', e.stage],
                [
                  'Status',
                  <StatusText
                    kind={{ ok: 'ok', fail: 'err', run: 'run' }[e.status]}
                  >
                    {e.status}
                  </StatusText>,
                ],
                ['Quality', e.quality ?? '—'],
                ['Model', e.model],
                ['Age', e.age],
              ]}
            />
          </>
        );
        foot =
          e.status === 'fail' ? (
            <>
              <button
                className="mbtn mbtn--amber"
                style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
                onClick={() => actions.retry(e)}
              >
                <Icon name="retry" size={13} />
                Retry
              </button>
              <button
                className="mbtn mbtn--danger mbtn--ghost"
                style={{ padding: '10px 14px' }}
                onClick={() => actions.kill(e)}
              >
                <Icon name="kill" size={13} />
                Kill
              </button>
            </>
          ) : e.status === 'run' ? (
            <>
              <button
                className="mbtn mbtn--danger mbtn--ghost"
                style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
                onClick={() => actions.kill(e)}
              >
                <Icon name="kill" size={13} />
                Cancel task
              </button>
              <button
                className="mbtn mbtn--ghost"
                style={{ padding: '10px 14px' }}
                onClick={onClose}
              >
                Close
              </button>
            </>
          ) : (
            <button
              className="mbtn mbtn--ghost"
              style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
              onClick={onClose}
            >
              Close
            </button>
          );
        break;
      }
      case 'pipeline': {
        const p = e;
        eyebrow = 'PIPELINE OVERVIEW';
        title = 'Content Pipeline';
        body = (
          <>
            <div className="section-label">Throughput · last 30 days</div>
            {p.perDay && p.perDay.length ? (
              <div
                style={{
                  background: 'var(--gl-surface)',
                  padding: 12,
                  border: '1px solid var(--gl-hairline)',
                }}
              >
                <MiniBars
                  data={p.perDay}
                  color="cyan"
                  labels={['30d ago', 'today']}
                  height={90}
                />
              </div>
            ) : (
              // Live has no per-day throughput read; this chart used to be
              // the seed's 30 demo bars in live mode.
              <div
                className="mono c-dim"
                style={{
                  fontSize: 11,
                  padding: '10px 12px',
                  border: '1px dashed var(--gl-hairline)',
                }}
              >
                Per-day throughput — no console read yet
              </div>
            )}
            <div className="section-label">Stage distribution</div>
            {p.stages.map((s) => (
              <div key={s.name} style={{ marginBottom: 8 }}>
                <div
                  className="mono"
                  style={{
                    fontSize: 11,
                    display: 'flex',
                    justifyContent: 'space-between',
                    marginBottom: 3,
                  }}
                >
                  <span className="c-muted">{s.name}</span>
                  <span className="c-text tnum">{dash(s.count)}</span>
                </div>
                <Meter
                  value={s.count}
                  max={Math.max(...p.stages.map((x) => x.count || 0)) || 1}
                  color={s.state === 'warn' ? 'amber' : ''}
                />
              </div>
            ))}
            <div className="section-label">SLO</div>
            <DL
              rows={[
                [
                  'Success rate',
                  typeof p.successRate === 'number' ? p.successRate + '%' : '—',
                ],
                ['Avg completion', dash(p.avgCompletion)],
                // A typed-in figure, not a read: mock only.
                !window.PX.api.isLive() && ['Cadence', '0.8 / 1.0 per day'],
              ].filter(Boolean)}
            />
          </>
        );
        foot = (
          <>
            <button
              className="mbtn mbtn--primary"
              style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
              onClick={() => actions.runPipeline()}
            >
              <Icon name="play" size={13} />
              Trigger run
            </button>
            <button
              className="mbtn"
              style={{ padding: '10px 14px' }}
              onClick={() => actions.openPrefect()}
            >
              Open Prefect
            </button>
          </>
        );
        break;
      }
      case 'brain': {
        const b = e;
        eyebrow = 'SEMANTIC MEMORY';
        title = 'Brain';
        body = (
          <>
            <MemorySearch sources={b.bySource} />
            <div className="section-label">Corpus · by writer</div>
            <table
              className="tbl"
              style={{ border: '1px solid var(--gl-hairline)' }}
            >
              <thead>
                <tr>
                  <th>Writer</th>
                  <th className="num">Vectors</th>
                  <th className="num">Age</th>
                </tr>
              </thead>
              <tbody>
                {(b.byWriter || []).map((w, i) => {
                  const a = w.age;
                  const ageStr =
                    a == null
                      ? '—'
                      : a < 60
                        ? a + 's'
                        : a < 3600
                          ? Math.floor(a / 60) + 'm'
                          : a < 86400
                            ? Math.floor(a / 3600) + 'h'
                            : Math.floor(a / 86400) + 'd';
                  return (
                    <tr key={i}>
                      <td className={w.stale ? 'c-amber' : 'c-text'}>
                        {w.key}
                        {w.stale ? ' · stale' : ''}
                      </td>
                      <td className="num tnum">
                        {(w.count || 0).toLocaleString()}
                      </td>
                      <td className={`num ${w.stale ? 'c-amber' : 'c-dim'}`}>
                        {ageStr}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            {/* growth + recent are brain_queue/daemon internals (no HTTP route)
                — present in mock, honest-empty in live (feedback_no_dummy_data). */}
            {b.growth && b.growth.length > 0 && (
              <>
                <div className="section-label">Embeddings · growth (30d)</div>
                <div
                  style={{
                    background: 'var(--gl-surface)',
                    padding: 12,
                    border: '1px solid var(--gl-hairline)',
                  }}
                >
                  <MiniBars
                    data={b.growth}
                    color="cyan"
                    labels={['30d', 'today']}
                    height={80}
                  />
                </div>
              </>
            )}
            {b.recent && b.recent.length > 0 && (
              <>
                <div className="section-label">Recently embedded</div>
                <table
                  className="tbl"
                  style={{ border: '1px solid var(--gl-hairline)' }}
                >
                  <thead>
                    <tr>
                      <th>Source</th>
                      <th>Preview</th>
                      <th className="num">When</th>
                    </tr>
                  </thead>
                  <tbody>
                    {b.recent.map((r, i) => (
                      <tr key={i}>
                        <td className="c-cyan">
                          {r.src}#{r.id}
                        </td>
                        <td className="truncate" title={r.preview}>
                          {r.preview}
                        </td>
                        <td className="num c-dim">{r.at}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
            <div className="section-label">Memory</div>
            <DL
              rows={[
                [
                  'Total vectors',
                  dash(b.totalEmbeddings, (n) => n.toLocaleString()),
                ],
                [
                  'Model',
                  b.model ? b.model + (b.dim ? ` · ${b.dim}d` : '') : '—',
                ],
                [
                  'Queue depth',
                  b.queueDepth == null ? '— · no HTTP route' : b.queueDepth,
                ],
                [
                  'Last cycle',
                  b.lastCycle == null ? '— · no HTTP route' : b.lastCycle,
                ],
              ]}
            />
          </>
        );
        // Embed-trigger has no HTTP route — offer it only in mock (queueDepth
        // known); live mode shows no fake action button.
        foot =
          b.queueDepth != null ? (
            <button
              className="mbtn mbtn--amber"
              style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
              onClick={() => actions.embed()}
            >
              <Icon name="bolt" size={13} />
              Trigger embed cycle
            </button>
          ) : null;
        break;
      }
      case 'cost': {
        const c = e;
        eyebrow = 'COST CONTROL';
        title = 'Cost — spend, energy, infra';
        // Empty arrays mean live mode with no backend route — show an explicit
        // "backend read pending" note rather than a fabricated chart/table
        // (feedback_no_dummy_data).
        const pending = (label) => (
          <div
            className="mono c-dim"
            style={{
              fontSize: 11,
              padding: '10px 12px',
              border: '1px dashed var(--gl-hairline)',
            }}
          >
            {label} — backend read pending (no HTTP route yet)
          </div>
        );
        const energyUsd = c.electricityUsdMonth;
        const cUsd = (v) => dash(v, (n) => '$' + Number(n).toFixed(2));
        const cLive = window.PX.api.isLive();
        body = (
          <>
            <div className="section-label">LLM/API spend · 30 days</div>
            {c.daily && c.daily.length ? (
              <div
                style={{
                  background: 'var(--gl-surface)',
                  padding: 12,
                  border: '1px solid var(--gl-hairline)',
                }}
              >
                <MiniBars
                  data={c.daily}
                  color="amber"
                  labels={['30d', 'today']}
                  height={80}
                />
              </div>
            ) : (
              pending('Daily spend series')
            )}
            <div className="section-label">LLM spend by model</div>
            {c.byModel && c.byModel.length ? (
              <table
                className="tbl"
                style={{ border: '1px solid var(--gl-hairline)' }}
              >
                <thead>
                  <tr>
                    <th>Model</th>
                    <th className="num">Calls</th>
                    <th className="num">Tokens</th>
                    <th className="num">kWh</th>
                  </tr>
                </thead>
                <tbody>
                  {c.byModel.map((m) => (
                    <tr key={m.model}>
                      <td className="c-cyan">{m.model}</td>
                      <td className="num">{m.calls.toLocaleString()}</td>
                      <td className="num">{m.tokens}</td>
                      <td className="num c-amber">{m.kwh}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              pending('By-model breakdown')
            )}
            <div className="section-label">Budget · spend vs cap</div>
            <DL
              rows={[
                ['Month to date', cUsd(c.monthToDate)],
                ['Monthly cap', dash(c.budget, (b) => '$' + b)],
                ['Projected', cUsd(c.projected)],
                [
                  'Daily burn',
                  c.dailyBurn != null ? cUsd(c.dailyBurn) + '/day' : '—',
                ],
                ['Status', c.status || '—'],
              ]}
            />
            <div className="section-label">Infra &amp; energy</div>
            <DL
              rows={[
                // Infra + Agent API are typed-in figures with no read
                // behind them (no by-provider cost route): mock only.
                !cLive && ['Infra', '$0/mo · self-hosted'],
                [
                  'Energy',
                  energyUsd != null
                    ? `$${energyUsd.toFixed(2)}/mo · ${window.PX.api.electricitySourceNote(c.electricitySource, c.electricityCoveragePct)}`
                    : '— pending',
                ],
                !cLive && [
                  'Agent API',
                  '$' + (c.agentApiMonth ?? 0).toFixed(2) + '/mo',
                ],
              ].filter(Boolean)}
            />
            <div
              className="mono c-dim"
              style={{ fontSize: 10.5, marginTop: 8 }}
            >
              {cLive ? '' : c.agentApiNote}
            </div>
          </>
        );
        foot = (
          <button
            className="mbtn"
            style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
            onClick={() => actions.editBudget()}
          >
            <Icon name="settings" size={13} />
            Edit budget
          </button>
        );
        break;
      }
      case 'findings': {
        const fd = e;
        eyebrow = 'PROBE FINDINGS · #461';
        title = 'Findings — routing triage';
        const rows = fd.findings || [];
        // Read-only: findings are delivered by the brain's router (watermark-
        // based). No ack/route footer — the drawer is a triage view.
        const SEVT = {
          critical: 'red',
          warn: 'amber',
          warning: 'amber',
          info: 'cyan',
        };
        const STAT = { PENDING: 'amber', routed: 'mint', 'log-only': 'cyan' };
        body = (
          <>
            <div className="section-label">Counts · {fd.hours || 168}h</div>
            <DL
              rows={[
                ['Emitted', String((fd.counts && fd.counts.emitted) || 0)],
                [
                  'Pending delivery',
                  String((fd.counts && fd.counts.pending) || 0),
                ],
                ['Route watermark', 'id ' + (fd.watermark || 0)],
              ]}
            />
            <div className="section-label">By severity</div>
            <div
              style={{
                display: 'flex',
                gap: 6,
                flexWrap: 'wrap',
                marginBottom: 10,
              }}
            >
              {(fd.by_severity || []).map((s) => (
                <span
                  key={s.severity}
                  className={`tag tag--${SEVT[s.severity] || 'cyan'}`}
                >
                  {s.severity} · {s.count}
                </span>
              ))}
            </div>
            <div className="section-label">Kind → delivery policy</div>
            <table
              className="tbl"
              style={{ border: '1px solid var(--gl-hairline)' }}
            >
              <thead>
                <tr>
                  <th>Kind</th>
                  <th className="num">Count</th>
                  <th>Delivery</th>
                </tr>
              </thead>
              <tbody>
                {(fd.by_kind || []).map((k) => (
                  <tr key={k.kind}>
                    <td className="c-cyan">{k.kind}</td>
                    <td className="num">{k.count}</td>
                    <td>
                      {(fd.delivery_by_kind && fd.delivery_by_kind[k.kind]) ||
                        'route'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="section-label">Latest findings</div>
            {rows.length === 0 ? (
              <div className="mono c-dim" style={{ fontSize: 11 }}>
                No findings in the window.
              </div>
            ) : (
              rows.map((row) => (
                <div
                  key={row.id}
                  style={{
                    marginBottom: 8,
                    paddingBottom: 8,
                    borderBottom: '1px solid var(--gl-hairline)',
                  }}
                >
                  <div
                    className="mono"
                    style={{
                      fontSize: 11,
                      display: 'flex',
                      justifyContent: 'space-between',
                    }}
                  >
                    <span className="c-text">{row.kind}</span>
                    <span className={`tag tag--${STAT[row.status] || 'cyan'}`}>
                      {row.status}
                    </span>
                  </div>
                  <div className="c-dim" style={{ fontSize: 11, marginTop: 2 }}>
                    {row.title || '—'}
                  </div>
                  <div
                    className="mono c-dim"
                    style={{ fontSize: 10, marginTop: 2 }}
                  >
                    {row.severity} · {row.source} · → {row.delivery} · id{' '}
                    {row.id}
                  </div>
                </div>
              ))
            )}
          </>
        );
        break;
      }
      case 'revenue': {
        const r = e;
        // Pre-revenue (billing gated) → honest empty state, no fabricated
        // charts. Fills in once the revenue engine records a real sale.
        const rLive = !!r.live && (r.month > 0 || (r.byType || []).length > 0);
        eyebrow = rLive ? 'REVENUE · LEMON SQUEEZY' : 'REVENUE · PRE-REVENUE';
        title = 'Revenue';
        body = !rLive ? (
          <>
            <div className="section-label">Status</div>
            <div
              className="c-dim"
              style={{ fontSize: 12, lineHeight: 1.6, padding: '4px 0' }}
            >
              Billing isn’t live yet. The Lemon Squeezy store and Pro
              subscription are built but gated — no orders have been placed, so
              there’s nothing to chart. This view fills in the moment the
              revenue engine records a first sale.
            </div>
          </>
        ) : (
          <>
            <div className="section-label">Daily revenue · 30 days</div>
            <div
              style={{
                background: 'var(--gl-surface)',
                padding: 12,
                border: '1px solid var(--gl-hairline)',
              }}
            >
              <MiniBars
                data={r.daily}
                color="cyan"
                labels={['30d', 'today']}
                height={80}
              />
            </div>
            <div className="section-label">By product type</div>
            {r.byType.map(([name, amt]) => (
              <div key={name} style={{ marginBottom: 8 }}>
                <div
                  className="mono"
                  style={{
                    fontSize: 11,
                    display: 'flex',
                    justifyContent: 'space-between',
                    marginBottom: 3,
                  }}
                >
                  <span className="c-muted">{name}</span>
                  <span className="c-text tnum">${amt}</span>
                </div>
                <Meter
                  value={amt}
                  max={r.byType.length ? r.byType[0][1] : 1}
                  color={name.includes('sub') ? 'amber' : 'mint'}
                />
              </div>
            ))}
            <div className="section-label">Top earning posts</div>
            <table
              className="tbl"
              style={{ border: '1px solid var(--gl-hairline)' }}
            >
              <thead>
                <tr>
                  <th>Post</th>
                  <th className="num">Orders</th>
                  <th className="num">Revenue</th>
                </tr>
              </thead>
              <tbody>
                {r.topPosts.map((p, i) => (
                  <tr key={i}>
                    <td className="truncate" title={p.title}>
                      {p.title}
                    </td>
                    <td className="num">{p.orders}</td>
                    <td className="num c-mint">${p.rev}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="section-label">Recent events</div>
            {r.recent.map((ev, i) => (
              <div
                key={i}
                className="svc"
                style={{
                  gridTemplateColumns: 'auto 1fr auto',
                  padding: '6px 0',
                  cursor: 'default',
                }}
              >
                <span
                  className={`tag tag--${ev.kind === 'refund' ? 'amber' : ev.kind === 'sub' ? 'mint' : 'cyan'}`}
                >
                  {ev.kind}
                </span>
                <span className="svc__name truncate" style={{ fontSize: 11 }}>
                  {ev.what}
                  <small>{ev.src}</small>
                </span>
                <span
                  className={`svc__metric ${ev.amt < 0 ? 'c-amber' : 'c-mint'}`}
                >
                  {ev.amt < 0 ? '-' : ''}${Math.abs(ev.amt)}
                </span>
              </div>
            ))}
          </>
        );
        foot = (
          <button
            className="mbtn mbtn--ghost"
            style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
            onClick={() => actions.openLemon()}
          >
            <Icon name="link" size={13} />
            Open Lemon Squeezy
          </button>
        );
        break;
      }
      case 'qa': {
        const Q = e;
        eyebrow = 'QA RAILS';
        title = 'Multi-Model Review';
        body = (
          <>
            <div className="section-label">Throughput</div>
            <DL
              rows={[
                ['Pass rate', Q.passRate + '%'],
                ['Rejection rate', Q.rejectionRate + '%'],
                ['RAG fallback', Q.ragFallback],
              ]}
            />
            <div className="section-label">Rejection reasons · 7d</div>
            {Q.reasons.map(([name, n]) => (
              <div key={name} style={{ marginBottom: 8 }}>
                <div
                  className="mono"
                  style={{
                    fontSize: 11,
                    display: 'flex',
                    justifyContent: 'space-between',
                    marginBottom: 3,
                  }}
                >
                  <span className="c-muted">{name}</span>
                  <span className="c-text tnum">{n}</span>
                </div>
                <Meter value={n} max={Q.reasons[0][1]} color="amber" />
              </div>
            ))}
            <div className="section-label">Hallucination guardrails</div>
            <table
              className="tbl"
              style={{ border: '1px solid var(--gl-hairline)' }}
            >
              <thead>
                <tr>
                  <th>Rule</th>
                  <th className="num">Rate / 5m</th>
                </tr>
              </thead>
              <tbody>
                {Q.hallucination.map((h) => (
                  <tr key={h.rule}>
                    <td>{h.rule}</td>
                    <td className={`num c-${h.tone}`}>{h.rate.toFixed(1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="section-label">Approval rate by writer model</div>
            {Q.byModel.map((m) => (
              <div key={m.model} style={{ marginBottom: 8 }}>
                <div
                  className="mono"
                  style={{
                    fontSize: 11,
                    display: 'flex',
                    justifyContent: 'space-between',
                    marginBottom: 3,
                  }}
                >
                  <span className="c-muted">
                    {m.model} · {m.tasks} tasks
                  </span>
                  <span className="c-text tnum">{m.appr}%</span>
                </div>
                <Meter
                  value={m.appr}
                  max={100}
                  color={m.appr >= 85 ? 'mint' : 'amber'}
                />
              </div>
            ))}
          </>
        );
        foot = (
          <button
            className="mbtn mbtn--ghost"
            style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
            onClick={onClose}
          >
            Close
          </button>
        );
        break;
      }
      case 'kpi': {
        eyebrow = 'METRIC';
        title = e.label;
        body = (
          <>
            <div className="section-label">Trend · 30 points</div>
            <div
              style={{
                background: 'var(--gl-surface)',
                padding: 12,
                border: '1px solid var(--gl-hairline)',
              }}
            >
              <Sparkline
                data={e.spark}
                color={
                  e.tone === 'amber'
                    ? 'var(--gl-amber)'
                    : e.tone === 'alert'
                      ? 'var(--gl-red)'
                      : e.tone === 'mint'
                        ? 'var(--gl-mint)'
                        : 'var(--gl-cyan)'
                }
                height={70}
              />
            </div>
            <div className="section-label">Current</div>
            <DL
              rows={[
                ['Value', (e.unit === '$' ? '$' : '') + e.value],
                ['Change', e.deltaLabel],
              ]}
            />
          </>
        );
        foot = (
          <button
            className="mbtn mbtn--ghost"
            style={{ flex: 1, justifyContent: 'center', padding: '10px' }}
            onClick={onClose}
          >
            Close
          </button>
        );
        break;
      }
    }
  }

  return (
    <>
      <div className={`drawer-scrim ${open ? 'open' : ''}`} onClick={onClose} />
      <aside
        className={`drawer ${open ? 'open' : ''}`}
        role="dialog"
        aria-modal="true"
      >
        {entity && (
          <>
            <header className="drawer__head">
              <div>
                <div className="topbar__eyebrow" style={{ marginBottom: 4 }}>
                  {eyebrow}
                </div>
                <div className="drawer__title">{title}</div>
              </div>
              <button
                className="drawer__close"
                onClick={onClose}
                aria-label="Close"
              >
                <Icon name="close" size={16} />
              </button>
            </header>
            <div className="drawer__body">{body}</div>
            {foot && <footer className="drawer__foot">{foot}</footer>}
          </>
        )}
      </aside>
    </>
  );
}

window.Drawer = Drawer;
