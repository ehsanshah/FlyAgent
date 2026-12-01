const SAMPLE_INTERVAL_MS = 60;

export function createVoiceMeter(onLevel: (level: number) => void) {
  const audioWindow = window as typeof window & { webkitAudioContext?: typeof AudioContext };
  const AudioContextClass = audioWindow.AudioContext ?? audioWindow.webkitAudioContext;
  if (!AudioContextClass) return undefined;

  let context: AudioContext;
  try {
    context = new AudioContextClass();
  } catch {
    return undefined;
  }
  // Resume from the same tap that requests microphone access on mobile browsers.
  void context.resume().catch(() => {});

  let timer: number | undefined;
  let source: MediaStreamAudioSourceNode | undefined;

  function stop() {
    if (timer !== undefined) window.clearInterval(timer);
    timer = undefined;
    source?.disconnect();
    source = undefined;
    if (context.state !== "closed") void context.close().catch(() => {});
  }

  function connect(stream: MediaStream) {
    try {
      const analyser = context.createAnalyser();
      analyser.fftSize = 1024;
      const samples = new Uint8Array(analyser.fftSize);
      source = context.createMediaStreamSource(stream);
      source.connect(analyser);

      timer = window.setInterval(() => {
        if (context.state !== "running") return;
        analyser.getByteTimeDomainData(samples);
        let energy = 0;
        for (const sample of samples) {
          const amplitude = (sample - 128) / 128;
          energy += amplitude * amplitude;
        }
        const rms = Math.sqrt(energy / samples.length);
        onLevel(Math.max(0, Math.min(1, (rms - 0.008) * 6)));
      }, SAMPLE_INTERVAL_MS);
    } catch {
      // Metering is optional. A failure here does not interrupt the recording.
      stop();
    }
  }

  return { connect, stop };
}
