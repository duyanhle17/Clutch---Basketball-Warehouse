#!/usr/bin/env python3
"""Query -> labels: fine-tuned encoders versus an LLM, on test.jsonl.

  encoders  BERT-base, multilingual-e5-base, bge-m3, each fine-tuned as a word tagger on
            train.jsonl (train_tagger.py); spans are mapped to values by clutch/label_model.py
  LLM       GLM (z-ai/glm-5.3-flash) through NVIDIA NIM, few-shot prompt, no training. It returns
            the model name it read; that text goes through the same catalogue resolver as the
            tagger's MODEL span, so both are judged on the same terms.

Per query, each label (type, model, brand, colour, size, max_price) is right when it equals the
gold value, absence included. "exact" = every label right. Latency is per query.

    python tests/search_eval/eval_understanding.py                 # all taggers found + LLM
    python tests/search_eval/eval_understanding.py --llm-n 0       # taggers only
Needs NVIDIA_API_KEY (code_web/.env.local) for the LLM.
"""
import argparse
import json
import os
import re
import statistics
import time
import urllib.error
import urllib.request

from common import HERE, ROOT, load_catalogue, read_jsonl, write_jsonl

from clutch.label_model import LabelTagger, ModelNames, parse_price, parse_size

FIELDS = ['type', 'model', 'brand', 'colour', 'size', 'max_price']


def norm(labels):
    """Comparable form. When a stocked model is named, its brand and type are implied ("Anta KT8" is an
    ANTA shoe), so they are not scored for that query; applied to gold and prediction alike."""
    l = dict(labels or {})
    if l.get('model'):
        l.pop('brand', None)
        l.pop('type', None)
    return {'type': l.get('type'), 'model': tuple(sorted(l['model'])) if 'model' in l else None,
            'brand': (l.get('brand') or None) and str(l['brand']).upper(), 'colour': (l.get('colour') or None) and str(l['colour']).lower(),
            'size': (l.get('size') or None) and str(l['size']), 'max_price': int(l['max_price']) if l.get('max_price') else None}


def report(name, golds, preds, times, extra=''):
    """Scores only the labels the query really has.

    per label  accuracy over the queries whose gold has that label (a query without a size does not
               count for size)
    micro      all correct labels / all gold labels, e.g. (400 + 600 + 900) / (500 + 700 + 1000)
    spurious   labels the model invented for a query that does not have them (not in micro, reported apart)
    exact      share of queries with every label right and nothing invented
    """
    res = {'method': name, 'n': len(golds)}
    correct = total = spurious = 0
    for f in FIELDS:
        have = [(g[f], p[f]) for g, p in zip(golds, preds) if g[f] is not None]
        ok = sum(gv == pv for gv, pv in have)
        res[f] = round(ok / len(have), 3) if have else None
        res[f + '_n'] = len(have)
        correct, total = correct + ok, total + len(have)
        spurious += sum(g[f] is None and p[f] is not None for g, p in zip(golds, preds))
    res['micro'] = round(correct / total, 3) if total else None
    res['labels'], res['spurious'] = total, spurious
    res['exact'] = round(statistics.mean(g == p for g, p in zip(golds, preds)), 3)
    t = sorted(times)
    res['p50_ms'], res['p95_ms'] = round(t[len(t) // 2], 1), round(t[max(0, int(len(t) * 0.95) - 1)], 1)
    cell = lambda f: f'{f} {res[f]:.2f}' if res[f] is not None else f'{f} -'
    print(f"{name:<38} micro {res['micro']:.3f} ({correct}/{total})  exact {res['exact']:.3f}  "
          + '  '.join(cell(f) for f in FIELDS) + f"  spurious {spurious}  p50 {res['p50_ms']} ms {extra}", flush=True)
    return res


# ------------------------------------------------------------------ LLM through NVIDIA NIM
PROMPT = """You read a shopping query for a basketball store (Vietnamese or English, maybe without accents or with typos)
and return ONLY a JSON object with these keys, null when the query does not say it:
"type": "SHOE", "SOCKS", "BAG" or "SLEEVE" (giày/shoes=SHOE, tất/vớ=SOCKS, balo/túi=BAG, băng tay/băng chân/bó gối/ống tay=SLEEVE)
"model": the shoe model, line or player name exactly as written in the query (e.g. "lebron 19", "harden", "kyrie")
"brand": NIKE, ADIDAS, ANTA, PEAK, LI-NING, RIGORER, JORDAN, TOMMUP, STANCE or GBR
"colour": one of black, white, red, pink, blue, green, yellow, orange, purple, grey, brown, teal (xanh = blue)
"size": the size as text, e.g. "42", "42.5", "M"
"max_price": integer VND (2 triệu = 2tr = 2 củ = 2m = 2000000)

Query: lebron 19 xanh size 42
{"type": null, "model": "lebron 19", "brand": null, "colour": "blue", "size": "42", "max_price": null}
Query: tat nike mau trang duoi 1tr
{"type": "SOCKS", "model": null, "brand": "NIKE", "colour": "white", "size": null, "max_price": 1000000}
Query: """


def load_env():
    f = ROOT / '.env.local'
    if f.exists():
        for line in f.read_text(encoding='utf-8').splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip())


SYSTEM = ("You are a parser, not a chat assistant. Output exactly one JSON object with the keys "
          "type, model, brand, colour, size, max_price, in that order, using null for anything the query "
          "does not state. No explanation, no markdown, no code fence, no text before or after the JSON.")


def nim_chat(model, text, key, retries=2, timeout=60):
    payload = {'model': model, 'temperature': 0, 'max_tokens': 1500,
               'response_format': {'type': 'json_object'},            # ask the server for JSON only
               # reasoning models (GLM, Qwen, Nemotron) otherwise may think at length before answering
               'chat_template_kwargs': {'enable_thinking': False, 'thinking': False},
               'messages': [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': PROMPT + text}]}
    for attempt in range(retries + 1):
        body = json.dumps(payload).encode()
        req = urllib.request.Request('https://integrate.api.nvidia.com/v1/chat/completions', data=body,
                                     headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())['choices'][0]['message'].get('content') or ''
        except urllib.error.HTTPError as e:
            if e.code == 400 and 'response_format' in payload:      # model without JSON mode: prompt alone
                payload.pop('response_format')
                continue
            if attempt == retries:
                raise
            time.sleep(5 * (attempt + 1))
        except Exception:
            if attempt == retries:
                raise
            time.sleep(5 * (attempt + 1))
    return ''


def run_llm(test, model, names):
    load_env()
    key = os.environ.get('NVIDIA_API_KEY')
    if not key:
        print('LLM skipped: set NVIDIA_API_KEY in code_web/.env.local')
        return None
    preds, times, bad, empty, failed = [], [], 0, 0, 0
    for n, q in enumerate(test, 1):
        t = time.perf_counter()
        try:
            text = nim_chat(model, q['query'], key)
            failed = 0
        except Exception as e:
            text, failed = '', failed + 1
            print('  request failed:', str(e)[:120], flush=True)
            if failed >= 3 and n <= 5:
                print(f'  {model}: service not answering, skipped', flush=True)
                return None
        times.append((time.perf_counter() - t) * 1000)
        text = re.sub(r'<think>.*?</think>', '', text, flags=re.S)
        if not text.strip():
            empty += 1
        m = re.search(r'\{.*\}', text, re.S)
        try:
            raw = json.loads(m.group(0)) if m else {}
        except json.JSONDecodeError:
            raw, bad = {}, bad + 1
        labels = {}
        if raw.get('type'):
            labels['type'] = str(raw['type']).upper()
        if raw.get('model'):
            labels['model'] = names.resolve(str(raw['model']))
        for k in ('brand', 'colour'):
            if raw.get(k):
                labels[k] = raw[k]
        if raw.get('size'):
            labels['size'] = parse_size(str(raw['size'])) or str(raw['size'])
        if raw.get('max_price'):
            labels['max_price'] = parse_price(str(raw['max_price'])) if not isinstance(raw['max_price'], (int, float)) else raw['max_price']
        preds.append(norm(labels))
        if n % 25 == 0:
            print(f'  LLM {n}/{len(test)}', flush=True)
    return preds, times, f'({bad} non-JSON, {empty} empty answers)'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--taggers', nargs='*', default=None, help='model dirs; default: every data/models/tagger-*')
    ap.add_argument('--llms', nargs='*', default=['z-ai/glm-5.3-flash', 'qwen/qwen4-35b-a3b'])
    ap.add_argument('--llm-n', type=int, default=300)
    ap.add_argument('--test', default='test.jsonl', help='test.jsonl (seen wordings) or test_novel.jsonl (new words)')
    ap.add_argument('--out', default='results_understanding.jsonl')
    ap.add_argument('--normalisers', nargs='*', default=['trigram', 'embed'],
                    help='span -> value: character trigrams (no AI) or multilingual-e5 embeddings')
    args = ap.parse_args()
    _app, products = load_catalogue()
    names = ModelNames(products)
    test = read_jsonl(HERE / 'data' / args.test)
    golds = [norm(q['labels']) for q in test]
    dirs = args.taggers if args.taggers is not None else sorted(str(p) for p in (HERE / 'data' / 'models').glob('tagger-*'))
    results = []
    for d in dirs:
        tagger = LabelTagger(d)
        tagger.set_catalogue(products)
        for normaliser in args.normalisers:
            if normaliser == 'embed':
                tagger.use_embedding_normaliser()
            tagger.parse('warm up')
            preds, times = [], []
            for q in test:
                labels, _spans, ms = tagger.parse(q['query'])
                preds.append(norm(labels))
                times.append(ms)
            name = 'encoder ' + d.rstrip('/\\').split('tagger-')[-1] + ' +' + normaliser
            results.append(report(name, golds, preds, times))
    for llm in (args.llms if args.llm_n else []):
        sub = test[:args.llm_n]
        out = run_llm(sub, llm, names)
        if out:
            results.append(report('LLM ' + llm, golds[:len(sub)], *out))
    write_jsonl(HERE / 'data' / args.out, results)


if __name__ == '__main__':
    main()
