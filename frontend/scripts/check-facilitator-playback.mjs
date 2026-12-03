import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

const root = path.resolve(import.meta.dirname, '..');

// 1. Verify SDK method for recording download-url
const sdkSrc = fs.readFileSync(path.join(root, 'src/facilitator/sdk/index.ts'), 'utf8');
assert.match(sdkSrc, /getRecordingDownloadUrl:\s*\(meetingId:\s*string,\s*recordingId:\s*string\)/);
assert.match(sdkSrc, /\/meetings\/\$\{meetingId\}\/ai\/recordings\/\$\{recordingId\}\/download-url/);

// 2. Verify AiPanel playback controls (Play/Pause, Download, <audio controls>, error & refresh)
const panelSrc = fs.readFileSync(path.join(root, 'src/facilitator/meetings-ui/components/ai/AiPanel.tsx'), 'utf8');
assert.match(panelSrc, /RecordingPlaybackControls/);
assert.match(panelSrc, /getRecordingDownloadUrl/);
assert.match(panelSrc, /<audio[\s\S]*controls/);
assert.match(panelSrc, /onError=\{/);
assert.match(panelSrc, /Download/);

// 3. Verify recording-playback helper behavior
const helperSrc = fs.readFileSync(
  path.join(root, 'src/facilitator/meetings-ui/components/ai/recording-playback.ts'),
  'utf8',
);
assert.match(helperSrc, /status !== 'PENDING_UPLOAD' && status !== 'EXPIRED'/);
assert.match(helperSrc, /REFRESH_BUFFER_MS = 15_000/);
assert.match(helperSrc, /This audio recording has expired/);

console.log('FACILITATOR_PLAYBACK_CHECKS_OK');
