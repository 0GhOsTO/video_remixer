import { FormEvent, useEffect, useState } from 'react';

type JobStatus = {
  jobId: string;
  status: 'uploaded' | 'queued' | 'processing' | 'complete' | 'failed';
  message?: string;
  progress?: number;
  error?: string;
  outputUrl?: string;
};

const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:3001';

export default function App() {
  const [music, setMusic] = useState<File | null>(null);
  const [video, setVideo] = useState<File | null>(null);
  const [useGpu, setUseGpu] = useState(false);
  const [jobId, setJobId] = useState('');
  const [job, setJob] = useState<JobStatus | null>(null);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!jobId || job?.status === 'complete' || job?.status === 'failed') return;

    const timer = window.setInterval(async () => {
      try {
        const response = await fetch(`${API_BASE}/api/jobs/${jobId}`);
        if (!response.ok) throw new Error('Could not load job status.');
        setJob(await response.json());
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Status polling failed.');
      }
    }, 1500);

    return () => window.clearInterval(timer);
  }, [jobId, job?.status]);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError('');
    setJob(null);
    setJobId('');

    if (!music || !video) {
      setError('Choose one music file and one video file.');
      return;
    }

    const formData = new FormData();
    formData.append('music', music);
    formData.append('video', video);
    formData.append('useGpu', String(useGpu));

    setSubmitting(true);
    try {
      const response = await fetch(`${API_BASE}/api/jobs`, {
        method: 'POST',
        body: formData,
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Upload failed.');
      setJobId(data.jobId);
      setJob({ jobId: data.jobId, status: 'queued', message: 'Queued', progress: 0 });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed.');
    } finally {
      setSubmitting(false);
    }
  }

  const outputUrl = job?.outputUrl ? `${API_BASE}${job.outputUrl}` : '';

  return (
    <main className="app">
      <section className="panel">
        <h1>Music-Driven Video Remixer</h1>
        <p className="description">
          Upload music and a video with sound. The local worker matches video clips to the music pitch pattern and exports a remixed MP4.
        </p>

        <form onSubmit={handleSubmit} className="form">
          <label>
            Music/audio file
            <input type="file" accept="audio/*" onChange={(event) => setMusic(event.target.files?.[0] || null)} />
          </label>

          <label>
            Video file
            <input type="file" accept="video/*" onChange={(event) => setVideo(event.target.files?.[0] || null)} />
          </label>

          <label className="checkbox">
            <input type="checkbox" checked={useGpu} onChange={(event) => setUseGpu(event.target.checked)} />
            Enable optional GPU mode
          </label>

          <button type="submit" disabled={submitting}>
            {submitting ? 'Uploading...' : 'Process'}
          </button>
        </form>

        {job && (
          <div className="status">
            <strong>Status:</strong> {job.status}
            {typeof job.progress === 'number' && <span> · {job.progress}%</span>}
            {job.message && <p>{job.message}</p>}
          </div>
        )}

        {(error || job?.error) && <p className="error">{error || job?.error}</p>}

        {outputUrl && (
          <div className="result">
            <video src={outputUrl} controls />
            <a href={outputUrl} download>
              Download final MP4
            </a>
          </div>
        )}
      </section>
    </main>
  );
}
