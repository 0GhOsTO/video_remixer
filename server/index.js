const cors = require('cors');
const express = require('express');
const fs = require('fs');
const path = require('path');
const multer = require('multer');
const { spawn } = require('child_process');
const crypto = require('crypto');

const app = express();
const port = process.env.PORT || 3001;
const rootDir = path.resolve(__dirname, '..');
const uploadsDir = path.join(rootDir, 'uploads');
const outputsDir = path.join(rootDir, 'outputs');
const jobsDir = path.join(rootDir, 'jobs');
const workerPath = path.join(rootDir, 'worker', 'process_job.py');
const pythonBin = process.env.PYTHON_BIN || 'python3';
const defaultUseGpu = String(process.env.USE_GPU || 'false').toLowerCase() === 'true';

for (const dir of [uploadsDir, outputsDir, jobsDir]) {
  fs.mkdirSync(dir, { recursive: true });
}

app.use(cors());
app.use(express.json());

const storage = multer.diskStorage({
  destination(req, file, cb) {
    if (!req.jobId) req.jobId = crypto.randomUUID();
    const jobUploadDir = path.join(uploadsDir, req.jobId);
    fs.mkdirSync(jobUploadDir, { recursive: true });
    cb(null, jobUploadDir);
  },
  filename(req, file, cb) {
    const ext = path.extname(file.originalname);
    cb(null, `${file.fieldname}${ext}`);
  },
});

const upload = multer({ storage });

function jobPath(jobId) {
  return path.join(jobsDir, `${jobId}.json`);
}

function writeJob(job) {
  fs.writeFileSync(jobPath(job.jobId), JSON.stringify(job, null, 2));
}

function readJob(jobId) {
  const file = jobPath(jobId);
  if (!fs.existsSync(file)) return null;
  return JSON.parse(fs.readFileSync(file, 'utf8'));
}

function startWorker(job) {
  const useGpu = job.useGpu || defaultUseGpu;
  const args = [
    workerPath,
    '--job-id',
    job.jobId,
    '--music',
    job.musicPath,
    '--video',
    job.videoPath,
    '--output',
    job.outputPath,
    '--jobs-dir',
    jobsDir,
    '--use-gpu',
    String(useGpu),
  ];

  const child = spawn(pythonBin, args, {
    cwd: rootDir,
    stdio: ['ignore', 'pipe', 'pipe'],
  });

  child.stderr.on('data', (chunk) => {
    process.stderr.write(`[worker ${job.jobId}] ${chunk}`);
  });

  child.stdout.on('data', (chunk) => {
    process.stdout.write(`[worker ${job.jobId}] ${chunk}`);
  });

  child.on('error', (error) => {
    const current = readJob(job.jobId) || job;
    writeJob({
      ...current,
      status: 'failed',
      progress: current.progress || 0,
      error: `Could not start worker: ${error.message}`,
    });
  });

  child.on('exit', (code) => {
    const current = readJob(job.jobId) || job;
    if (code !== 0 && current.status !== 'failed') {
      writeJob({
        ...current,
        status: 'failed',
        error: `Worker exited with code ${code}`,
      });
    }
  });
}

app.post('/api/jobs', upload.fields([{ name: 'music', maxCount: 1 }, { name: 'video', maxCount: 1 }]), (req, res) => {
  const music = req.files?.music?.[0];
  const video = req.files?.video?.[0];

  if (!music || !video) {
    return res.status(400).json({ error: 'Music and video files are required.' });
  }

  const jobId = req.jobId;
  const outputFilename = `final_${jobId}.mp4`;
  const useGpu = String(req.body.useGpu || defaultUseGpu).toLowerCase() === 'true';
  const job = {
    jobId,
    status: 'queued',
    message: 'Job queued',
    progress: 0,
    useGpu,
    createdAt: new Date().toISOString(),
    musicPath: music.path,
    videoPath: video.path,
    outputPath: path.join(outputsDir, outputFilename),
    outputUrl: null,
  };

  writeJob({ ...job, status: 'uploaded', message: 'Files uploaded' });
  writeJob(job);
  startWorker(job);
  res.status(201).json({ jobId });
});

app.get('/api/jobs/:jobId', (req, res) => {
  const job = readJob(req.params.jobId);
  if (!job) return res.status(404).json({ error: 'Job not found.' });
  res.json(job);
});

app.get('/api/outputs/:filename', (req, res) => {
  const filename = path.basename(req.params.filename);
  const file = path.join(outputsDir, filename);
  if (!fs.existsSync(file)) return res.status(404).json({ error: 'Output not found.' });
  res.sendFile(file);
});

app.listen(port, () => {
  console.log(`Server listening on http://localhost:${port}`);
});
