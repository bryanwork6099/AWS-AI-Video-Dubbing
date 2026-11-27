import { useEffect, useRef, useState } from 'react'
import './App.css'

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL
const POLL_INTERVAL = 5000

const STATUS_LABELS = {
  UPLOADING: 'Uploading video',
  VALIDATING: 'Validating video',
  VALIDATION_REQUESTED: 'Starting validation',
  VALIDATED: 'Video validated',
  TRANSCRIBING: 'Transcribing English audio',
  LANGUAGE_VALIDATED: 'Checking source language',
  TRANSLATING: 'Translating into Japanese',
  SYNTHESIZING: 'Generating Japanese speech',
  DUBBING: 'Generating dubbed audio',
  DUBBING_STARTED: 'Dubbing started',
  PROCESSING: 'Combining video and audio',
  COMPLETED: 'Dubbing completed',
  REJECTED: 'Video rejected',
  FAILED: 'Processing failed',
}

const ACTIVE_STATUSES = [
  'UPLOADING',
  'VALIDATING',
  'VALIDATION_REQUESTED',
  'VALIDATED',
  'TRANSCRIBING',
  'LANGUAGE_VALIDATED',
  'TRANSLATING',
  'SYNTHESIZING',
  'DUBBING',
  'DUBBING_STARTED',
  'PROCESSING',
]

function App() {
  const [file, setFile] = useState(null)
  const [job, setJob] = useState(null)
  const [phase, setPhase] = useState('idle')
  const [error, setError] = useState('')
  const [isDragging, setIsDragging] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [refreshing, setRefreshing] = useState(false)
  const [copied, setCopied] = useState(false)
  const inputRef = useRef(null)

  const isProcessing = job && ACTIVE_STATUSES.includes(job.status)

  async function copyTranslation() {
    if (!job?.translated_text) return

    try {
      await navigator.clipboard.writeText(job.translated_text)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch (err) {
      setError('Unable to copy the Japanese translation.')
    }
  }

  function selectFile(selectedFile) {
    setError('')
    setJob(null)
    setPhase('idle')

    if (!selectedFile) {
      setFile(null)
      return
    }

    if (!selectedFile.name.toLowerCase().endsWith('.mp4')) {
      setFile(null)
      setError('Only MP4 video files are accepted.')
      return
    }

    if (selectedFile.type && selectedFile.type !== 'video/mp4') {
      setFile(null)
      setError('The selected file must be an MP4 video.')
      return
    }

    if (selectedFile.size === 0) {
      setFile(null)
      setError('The selected video is empty.')
      return
    }

    setFile(selectedFile)
  }

  async function readResponse(response) {
    const data = await response.json().catch(() => ({}))

    if (!response.ok) {
      throw new Error(data.error || `Request failed (${response.status})`)
    }

    return data
  }

  async function startDubbing(event) {
    event.preventDefault()

    if (!file || isSubmitting) return

    setIsSubmitting(true)
    setError('')
    setJob(null)

    try {
      setPhase('creating')

      // Step 1: Create an upload job.
      const createResponse = await fetch(`${API_BASE_URL}/jobs`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ filename: file.name }),
      })

      const uploadJob = await readResponse(createResponse)

      if (!uploadJob.job_id || !uploadJob.upload_url) {
        throw new Error('The API did not return a valid upload URL.')
      }

      setJob({
        job_id: uploadJob.job_id,
        status: 'UPLOADING',
        original_filename: file.name,
        source_language: 'English',
        target_language: 'Japanese',
      })

      // Step 2: Upload the video directly to S3.
      setPhase('uploading')

      const uploadResponse = await fetch(uploadJob.upload_url, {
        method: 'PUT',
        headers: { 'Content-Type': 'video/mp4' },
        body: file,
      })

      if (!uploadResponse.ok) {
        throw new Error(`S3 upload failed (${uploadResponse.status}).`)
      }

      // Step 3: Tell the API that the upload is complete.
      setPhase('submitting')

      const completeResponse = await fetch(
        `${API_BASE_URL}/jobs/${uploadJob.job_id}/complete`,
        { method: 'POST' },
      )

      const completion = await readResponse(completeResponse)

      setJob((previous) => ({
        ...previous,
        status: completion.status || 'VALIDATION_REQUESTED',
      }))

      setPhase('tracking')
      setFile(null)

      if (inputRef.current) {
        inputRef.current.value = ''
      }
    } catch (err) {
      setError(err.message || 'Something went wrong while starting the job.')
      setPhase('error')
    } finally {
      setIsSubmitting(false)
    }
  }

  // Poll the API while the job is processing.
  useEffect(() => {
    if (!job?.job_id || !ACTIVE_STATUSES.includes(job.status)) return

    let cancelled = false
    let timeoutId

    async function pollStatus() {
      try {
        const response = await fetch(
          `${API_BASE_URL}/jobs/${job.job_id}`,
        )

        const data = await readResponse(response)

        if (cancelled) return

        setJob(data)

        if (data.status === 'COMPLETED') {
          setPhase('completed')
        } else if (data.status === 'REJECTED' || data.status === 'FAILED') {
          setPhase('error')
        } else {
          timeoutId = setTimeout(pollStatus, POLL_INTERVAL)
        }
      } catch (err) {
        if (!cancelled) {
          setError(`Unable to retrieve job status: ${err.message}`)
          timeoutId = setTimeout(pollStatus, POLL_INTERVAL)
        }
      }
    }

    timeoutId = setTimeout(pollStatus, 1000)

    return () => {
      cancelled = true
      clearTimeout(timeoutId)
    }
  }, [job?.job_id, job?.status])

  async function refreshJob() {
    if (!job?.job_id) return

    setRefreshing(true)
    setError('')

    try {
      const response = await fetch(`${API_BASE_URL}/jobs/${job.job_id}`)
      const data = await readResponse(response)
      setJob(data)

      if (data.status === 'COMPLETED') {
        setPhase('completed')
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setRefreshing(false)
    }
  }

  function resetApplication() {
    setFile(null)
    setJob(null)
    setError('')
    setPhase('idle')

    if (inputRef.current) {
      inputRef.current.value = ''
    }
  }

  const statusLabel = job
    ? STATUS_LABELS[job.status] || job.status
    : 'Waiting for upload'

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="/">
          <span className="brand-icon">声</span>
          <span>DubStudio</span>
        </a>
        <span className="topbar-tag">AI VIDEO TRANSLATION</span>
      </header>

      <section className="hero-section">
        <div className="eyebrow">
          <span className="eyebrow-dot" />
          POWERED BY AWS AI
        </div>

        <h1>
          Every voice has a story.
          <br />
          <span>Tell yours in Japanese.</span>
        </h1>

        <p className="hero-description">
          Transform your English videos into Japanese-dubbed experiences
          with AI-powered transcription, translation and speech generation.
        </p>

        <div className="language-flow">
          <div className="language-chip">
            <span className="language-flag">🇬🇧</span>
            <span>English</span>
          </div>
          <span className="flow-arrow">→</span>
          <div className="language-chip">
            <span className="language-flag">🇯🇵</span>
            <span>Japanese</span>
          </div>
        </div>
      </section>

      <section className="workspace">
        <div className="section-heading">
          <div>
            <span className="section-kicker">YOUR WORKSPACE</span>
            <h2>Start dubbing</h2>
          </div>
          <span className="format-badge">MP4 SUPPORTED</span>
        </div>

        {!job && (
          <form onSubmit={startDubbing}>
            <div
              className={`upload-zone ${isDragging ? 'dragging' : ''} ${file ? 'has-file' : ''}`}
              onDragOver={(event) => {
                event.preventDefault()
                setIsDragging(true)
              }}
              onDragLeave={() => setIsDragging(false)}
              onDrop={(event) => {
                event.preventDefault()
                setIsDragging(false)
                selectFile(event.dataTransfer.files?.[0])
              }}
            >
              <input
                ref={inputRef}
                type="file"
                accept=".mp4,video/mp4"
                hidden
                onChange={(event) => selectFile(event.target.files?.[0])}
              />

              {file ? (
                <>
                  <div className="upload-icon file-icon">MP4</div>
                  <h3>{file.name}</h3>
                  <p>{(file.size / (1024 * 1024)).toFixed(2)} MB</p>
                  <button
                    type="button"
                    className="text-button"
                    onClick={() => selectFile(null)}
                  >
                    Remove video
                  </button>
                </>
              ) : (
                <>
                  <div className="upload-icon">↑</div>
                  <h3>Drop your video here</h3>
                  <p>or select an MP4 file from your computer</p>
                  <button
                    type="button"
                    className="browse-button"
                    onClick={() => inputRef.current?.click()}
                  >
                    Browse files
                  </button>
                  <span className="upload-note">
                    MP4 format only · Video must contain an audio stream
                  </span>
                </>
              )}
            </div>

            {error && <div className="alert error-alert">{error}</div>}

            <div className="configuration-row">
              <div className="config-item">
                <span className="config-label">SOURCE LANGUAGE</span>
                <strong>🇬🇧 English</strong>
              </div>
              <div className="config-arrow">→</div>
              <div className="config-item">
                <span className="config-label">TARGET LANGUAGE</span>
                <strong>🇯🇵 Japanese</strong>
              </div>
            </div>

            <button
              type="submit"
              className="primary-button"
              disabled={!file || isSubmitting}
            >
              {isSubmitting ? 'Starting your dubbing job...' : 'Start AI dubbing'}
              {!isSubmitting && <span>→</span>}
            </button>
          </form>
        )}

        {job && (
          <div className="job-panel">
            <div className="job-header">
              <div>
                <span className="section-kicker">DUBBING JOB</span>
                <h3>{job.original_filename || 'Your video'}</h3>
                <span className="job-id">Job ID: {job.job_id}</span>
              </div>
              <span className={`status-pill ${job.status.toLowerCase()}`}>
                {job.status}
              </span>
            </div>

            <div className="progress-area">
              <div className="progress-heading">
                <strong>{statusLabel}</strong>
                <button
                  type="button"
                  className="text-button"
                  onClick={refreshJob}
                  disabled={refreshing}
                >
                  {refreshing ? 'Refreshing...' : 'Refresh status'}
                </button>
              </div>

              {isProcessing && (
                <div className="progress-track">
                  <div className="progress-indeterminate" />
                </div>
              )}

              <p className="status-description">
                {job.status === 'COMPLETED'
                  ? 'Your Japanese-dubbed video is ready.'
                  : job.status === 'REJECTED'
                    ? job.rejection_reason || 'The uploaded video did not pass validation.'
                    : job.status === 'FAILED'
                      ? job.failure_reason || 'The dubbing process encountered an error.'
                      : 'Your video is being processed. This page will update automatically.'}
              </p>
            </div>

            {error && <div className="alert error-alert">{error}</div>}

            {job.status === 'COMPLETED' && job.playback_url && (
              <div className="result-section">
                <div className="result-heading">
                  <span className="success-icon">✓</span>
                  <div>
                    <h3>Your dubbed video is ready</h3>
                    <p>English video · Japanese audio</p>
                  </div>
                </div>

                <video
                  className="video-player"
                  controls
                  playsInline
                  preload="metadata"
                  src={job.playback_url}
                >
                  Your browser does not support video playback.
                </video>


                {job.translated_text && (
                  <div className="translation-section">
                    <div className="translation-heading">
                      <div>
                        <h3>Japanese Translation</h3>
                        <p>Full translated transcript</p>
                      </div>

                      <button
                        type="button"
                        className="copy-button"
                        onClick={copyTranslation}
                      >
                        {copied ? 'Copied ✓' : 'Copy Text'}
                      </button>
                    </div>

                    <div className="translation-text" lang="ja">
                      {job.translated_text}
                    </div>
                  </div>
                )}
                <div className="result-actions">
                  <a
                    className="primary-button download-button"
                    href={job.download_url}
                  >
                    Download Japanese MP4 ↓
                  </a>
                </div>

                <p className="expiry-note">
                  Video links expire after 15 minutes. Refresh the job if a link expires.
                </p>
              </div>
            )}

            {(job.status === 'REJECTED' || job.status === 'FAILED') && (
              <button
                type="button"
                className="primary-button"
                onClick={resetApplication}
              >
                Try another video →
              </button>
            )}

            {job.status === 'COMPLETED' && (
              <button
                type="button"
                className="secondary-button"
                onClick={resetApplication}
              >
                Dub another video
              </button>
            )}
          </div>
        )}
      </section>

      <section className="process-section">
        <span className="section-kicker">HOW IT WORKS</span>
        <div className="process-grid">
          <div className="process-card">
            <span className="process-number">01</span>
            <h3>Upload</h3>
            <p>Choose your English MP4 video.</p>
          </div>
          <div className="process-card">
            <span className="process-number">02</span>
            <h3>Translate</h3>
            <p>AI transcribes and translates the speech.</p>
          </div>
          <div className="process-card">
            <span className="process-number">03</span>
            <h3>Dub</h3>
            <p>Japanese speech is generated and synchronized.</p>
          </div>
          <div className="process-card">
            <span className="process-number">04</span>
            <h3>Download</h3>
            <p>Watch and download your completed video.</p>
          </div>
        </div>
      </section>

      <footer className="footer">
        <span>DubStudio · AI Video Dubbing Platform</span>
        <span>Powered by AWS</span>
      </footer>
    </main>
  )
}

export default App
