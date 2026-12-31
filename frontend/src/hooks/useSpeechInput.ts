import { useCallback, useEffect, useRef, useState } from 'react';

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  isFinal: boolean;
  0: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionEventLike {
  results: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionErrorEventLike {
  error: string;
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onspeechstart: (() => void) | null;
  onspeechend: (() => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

declare global {
  interface Window {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  }
}

interface UseSpeechInputOptions {
  currentText: string;
  onTextChange: (text: string) => void;
  onError: (msg: string) => void;
  silenceTimeoutMs?: number;
}

export function useSpeechInput({
  currentText,
  onTextChange,
  onError,
  silenceTimeoutMs = 1200,
}: UseSpeechInputOptions) {
  const [listening, setListening] = useState(false);

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const silenceTimerRef = useRef<number | null>(null);
  const forceAbortTimerRef = useRef<number | null>(null);
  const haloRef = useRef<HTMLSpanElement | null>(null);
  const barRefs = useRef<(HTMLSpanElement | null)[]>([]);
  const speechBoostRef = useRef(0);

  const clearTimers = useCallback(() => {
    if (silenceTimerRef.current !== null) {
      window.clearTimeout(silenceTimerRef.current);
      silenceTimerRef.current = null;
    }
    if (forceAbortTimerRef.current !== null) {
      window.clearTimeout(forceAbortTimerRef.current);
      forceAbortTimerRef.current = null;
    }
  }, []);

  const releaseMic = useCallback(
    (immediate: boolean) => {
      clearTimers();
      const rec = recognitionRef.current;
      if (!rec) {
        setListening(false);
        return;
      }

      if (immediate) {
        rec.onresult = null;
        rec.onspeechstart = null;
        rec.onspeechend = null;
        rec.onerror = null;
        rec.onend = null;
        try {
          rec.abort();
        } catch {
          // ignore if already stopped
        }
        recognitionRef.current = null;
        setListening(false);
        return;
      }

      try {
        rec.stop();
      } catch {
        // ignore
      }
      // Guarantee OS mic release even if browser delays onend after stop()
      forceAbortTimerRef.current = window.setTimeout(() => {
        if (recognitionRef.current === rec) {
          try {
            rec.abort();
          } catch {
            // ignore
          }
          recognitionRef.current = null;
          setListening(false);
        }
      }, 300);
    },
    [clearTimers],
  );

  // Smooth 60 FPS ref-only animation (zero React re-renders)
  useEffect(() => {
    if (!listening) {
      speechBoostRef.current = 0;
      return;
    }
    const multipliers = [0.45, 0.85, 1.0, 0.75, 0.5];
    let rafId = 0;
    const animate = (t: number) => {
      speechBoostRef.current *= 0.9;
      const idleWave = 0.14 + 0.08 * Math.sin(t * 0.008);
      const speechWave = speechBoostRef.current * (0.55 + 0.45 * Math.abs(Math.sin(t * 0.02)));
      const level = Math.min(1, idleWave + speechWave);

      if (haloRef.current) {
        haloRef.current.style.transform = `scale(${1.08 + level * 0.75})`;
        haloRef.current.style.opacity = String(0.22 + level * 0.45);
      }
      multipliers.forEach((mult, idx) => {
        const bar = barRefs.current[idx];
        if (bar) {
          bar.style.height = `${Math.max(22, Math.min(100, (0.2 + level * mult) * 100))}%`;
        }
      });
      rafId = requestAnimationFrame(animate);
    };
    rafId = requestAnimationFrame(animate);
    return () => cancelAnimationFrame(rafId);
  }, [listening]);

  // Cleanup on unmount
  useEffect(() => () => releaseMic(true), [releaseMic]);

  const toggle = useCallback(() => {
    if (listening) {
      releaseMic(true);
      return;
    }

    const SpeechCtor = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechCtor) {
      onError('Speech-to-text is not supported in this browser. Try Chrome, Edge, or Safari.');
      return;
    }

    const rec = new SpeechCtor();
    rec.lang = 'en-IN';
    rec.interimResults = true;
    rec.continuous = false;

    const baseText = currentText.trim();
    const scheduleAutoStop = () => {
      if (silenceTimerRef.current !== null) {
        window.clearTimeout(silenceTimerRef.current);
      }
      silenceTimerRef.current = window.setTimeout(() => {
        releaseMic(false);
      }, silenceTimeoutMs);
    };

    rec.onspeechstart = () => {
      speechBoostRef.current = 0.95;
    };
    rec.onspeechend = () => {
      speechBoostRef.current = 0.25;
      scheduleAutoStop();
    };
    rec.onresult = (event) => {
      speechBoostRef.current = 1.0;
      let finalChunk = '';
      let interimChunk = '';
      for (let i = 0; i < event.results.length; i += 1) {
        const res = event.results[i];
        const txt = res[0]?.transcript || '';
        if (res.isFinal) {
          finalChunk += txt;
        } else {
          interimChunk += txt;
        }
      }
      const spoken = `${finalChunk} ${interimChunk}`.replace(/\s+/g, ' ').trim();
      const combined = baseText ? (spoken ? `${baseText} ${spoken}` : baseText) : spoken;
      onTextChange(combined);
      scheduleAutoStop();
    };
    rec.onerror = (event) => {
      if (event.error !== 'aborted' && event.error !== 'no-speech') {
        onError(`Speech recognition error: ${event.error}`);
      }
      clearTimers();
      recognitionRef.current = null;
      setListening(false);
    };
    rec.onend = () => {
      clearTimers();
      recognitionRef.current = null;
      setListening(false);
    };

    recognitionRef.current = rec;
    setListening(true);
    rec.start();
  }, [clearTimers, currentText, listening, onError, onTextChange, releaseMic, silenceTimeoutMs]);

  return {
    listening,
    toggle,
    haloRef,
    barRefs,
  };
}
