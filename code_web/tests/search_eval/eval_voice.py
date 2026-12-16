#!/usr/bin/env python3
"""Voice search: speech recognition models compared on spoken queries (UC-05.2).

Test audio: the 100 queries of voice.jsonl (make_queries.py --voice: test wordings, said correctly)
read aloud by two Vietnamese neural voices (Microsoft edge-tts: HoaiMy, female / NamMinh, male),
alternating. Synthetic speech is cleaner than a customer in a shop, so these numbers are an upper
bound; record real voices into data/voice_real/<id>.wav to score them too (--real).

For each speech model (Whisper base / small / large-v3-turbo):
  WER          word error rate of the transcript (accents and case ignored)
  labels exact transcript -> the trained label tagger -> every label right (end-to-end)
  labels from text   the same tagger on the written query: the ceiling the voice route can reach
  p50 / p95 ms per query, real-time factor (processing time / audio length)

    python tests/search_eval/eval_voice.py                       # make audio once, then score
    python tests/search_eval/eval_voice.py --models whisper-small --tagger data/models/tagger-<name>
"""
import argparse
import asyncio
import statistics
import time

from common import HERE, load_catalogue, read_jsonl, write_jsonl
from eval_understanding import norm, report

from clutch.label_model import LabelTagger, fold
from clutch.speech import MODELS, RATE, SpeechRecognizer

AUDIO = HERE / 'data' / 'voice_audio'
VOICES = ['vi-VN-HoaiMyNeural', 'vi-VN-NamMinhNeural']


async def synth(rows):
    import edge_tts
    AUDIO.mkdir(parents=True, exist_ok=True)
    for k, r in enumerate(rows):
        f = AUDIO / f"{r['id']}.mp3"
        if not f.exists():
            await edge_tts.Communicate(r['query'], VOICES[k % 2]).save(str(f))


def load_audio(path):
    import numpy as np
    import soundfile as sf
    x, rate = sf.read(str(path), dtype='float32', always_2d=True)
    x = x.mean(axis=1)
    if rate != RATE:
        n = int(len(x) * RATE / rate)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype('float32')
    return x


def wer(ref, hyp):
    r, h = fold(ref).split(), fold(hyp).split()
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = d[j]
            d[j] = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev = cur
    return d[len(h)] / max(len(r), 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--models', nargs='*', default=list(MODELS))
    ap.add_argument('--tagger', default=None, help='label model dir (default: bge-m3 tagger)')
    ap.add_argument('--prompt', nargs='*', default=['none', 'shop'], help='none = plain Whisper, shop = prompt with catalogue words')
    args = ap.parse_args()
    rows = read_jsonl(HERE / 'data' / 'voice.jsonl')
    asyncio.run(synth(rows))
    audio = {r['id']: load_audio(AUDIO / f"{r['id']}.mp3") for r in rows}
    print(f'{len(rows)} spoken queries, {sum(len(a) for a in audio.values()) / RATE:.0f} s of audio')

    _app, products = load_catalogue()
    args.tagger = args.tagger or str(HERE / 'data' / 'models' / 'tagger-bge-m3')
    tagger = LabelTagger(args.tagger)
    tagger.set_catalogue(products)
    tagger.use_embedding_normaliser()
    golds = [norm(r['labels']) for r in rows]
    from_text = [norm(tagger.parse(r['query'])[0]) for r in rows]
    ceiling = statistics.mean(g == p for g, p in zip(golds, from_text))
    print(f"label tagger {args.tagger.split('tagger-')[-1]} on the WRITTEN queries (ceiling):")
    report('  typed text (no speech)', golds, from_text, [0.0])

    results = []
    for name, prompt in [(m, pr) for m in args.models for pr in args.prompt]:
        rec = SpeechRecognizer(name)
        if prompt == 'shop':
            rec.set_vocabulary(products)
        rec.transcribe(audio[rows[0]['id']])                       # load + warm up
        errs, exact, times, rtf, samples, preds = [], [], [], [], [], []
        for r, g in zip(rows, golds):
            x = audio[r['id']]
            t = time.perf_counter()
            text, _ms = rec.transcribe(x)
            ms = (time.perf_counter() - t) * 1000
            times.append(ms)
            rtf.append(ms / 1000 / (len(x) / RATE))
            errs.append(wer(r['query'], text))
            preds.append(norm(tagger.parse(text)[0]))
            exact.append(preds[-1] == g)
            if len(samples) < 6 and errs[-1] > 0:
                samples.append((r['query'], text))
        t = sorted(times)
        lab = report(f'  {name} prompt={prompt}', golds, preds, times)
        res = {'asr': name, 'prompt': prompt, 'labels_micro': lab['micro'], 'n': len(rows), 'wer': round(statistics.mean(errs), 3),
               'sentences_without_error': round(statistics.mean(e == 0 for e in errs), 3),
               'labels_exact': round(statistics.mean(exact), 3), 'labels_exact_from_text': round(ceiling, 3),
               'p50_ms': round(t[len(t) // 2]), 'p95_ms': round(t[int(len(t) * 0.95) - 1]),
               'rtf': round(statistics.mean(rtf), 3)}
        results.append(res)
        print(f"{name + ' / ' + prompt:<32} WER {res['wer']:.3f}  no-error sentences {res['sentences_without_error']:.2f}  "
              f"labels exact {res['labels_exact']:.3f} (text {ceiling:.3f})  p50 {res['p50_ms']} ms  RTF {res['rtf']}", flush=True)
        for ref, hyp in samples:
            print(f'    said: {ref}\n    heard: {hyp}')
    write_jsonl(HERE / 'data' / 'results_voice.jsonl', results)


if __name__ == '__main__':
    main()
