#!/usr/bin/env python3
"""Table B: ranking quality and speed of the text search methods on test.jsonl.

Each method is run twice:
  pipeline  the real search: QueryService reads the conditions, the retriever scores the
            rest, the Ranking Service filters by the current catalogue (what the web uses)
  raw       the retriever alone ranks every product for the whole query (shows what the
            model itself understands, without the rules)

Metrics, at product level (a product counts once even with several matching colourways):
  P@5, R@10, nDCG@10, MRR, p50 / p95 latency in ms.

Usage:
  python tests/search_eval/eval_text.py                      # default model list
  python tests/search_eval/eval_text.py --models intfloat/multilingual-e5-base data/models/e5-ft
"""
import argparse
import math
import statistics
import time

from common import HERE, load_catalogue, read_jsonl, relevant, write_jsonl

DEFAULT_MODELS = ['bert-base-uncased', 'sentence-transformers/all-MiniLM-L6-v2',
                  'intfloat/multilingual-e5-base', 'BAAI/bge-m3']


def metrics(ranked, rel):
    if not rel:
        return None
    hits = [pid in rel for pid in ranked]
    p5 = sum(hits[:5]) / 5
    r10 = sum(hits[:10]) / len(rel)
    dcg = sum(h / math.log2(i + 2) for i, h in enumerate(hits[:10]))
    idcg = sum(1 / math.log2(i + 2) for i in range(min(len(rel), 10)))
    mrr = next((1 / (i + 1) for i, h in enumerate(hits) if h), 0.0)
    return {'P@5': p5, 'R@10': r10, 'nDCG@10': dcg / idcg, 'MRR': mrr}


def summarise(name, rows, times):
    out = {'method': name}
    for k in ('P@5', 'R@10', 'nDCG@10', 'MRR'):
        out[k] = round(statistics.mean(r[k] for r in rows), 3)
    times = sorted(times)
    out['p50_ms'] = round(times[len(times) // 2], 1)
    out['p95_ms'] = round(times[int(len(times) * 0.95) - 1], 1)
    return out


def run_pipeline(app, queries, products, method):
    rows, times = [], []
    by_id = {p.product_id: p for p in products}
    for q in queries:
        rel = {p.product_id for p in products if relevant(p, q['intent'])}
        t = time.perf_counter()
        r = app.search.search_text(q['query'], None, 'keyword', method)
        times.append((time.perf_counter() - t) * 1000)
        m = metrics([i['id'] for i in r['items'] if i['id'] in by_id], rel)
        if m:
            rows.append(m)
    return rows, times


def run_raw(engine, queries, products, method):
    rows, times = [], []
    for q in queries:
        rel = {p.product_id for p in products if relevant(p, q['intent'])}
        t = time.perf_counter()
        if method == 'semantic':                       # the model alone: rank every product, no cut-off
            scores = dict(zip(engine.ids, engine.semantic.scores(q['query'])))
        else:
            scores, _ = engine.score(q['query'].lower(), method, q['query'])
        times.append((time.perf_counter() - t) * 1000)
        ranked = [pid for pid, s in sorted(scores.items(), key=lambda kv: -kv[1]) if method == 'semantic' or s > 0]
        m = metrics(ranked, rel)
        if m:
            rows.append(m)
    return rows, times


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--models', nargs='*', default=DEFAULT_MODELS)
    ap.add_argument('--test', default=str(HERE / 'data' / 'test.jsonl'))
    args = ap.parse_args()
    from clutch.text_search import TextSearchEngine
    app, products = load_catalogue()
    queries = read_jsonl(args.test)
    results = []

    def record(name, rows, times):
        s = summarise(name, rows, times)
        results.append(s)
        print(f"{s['method']:<58} P@5 {s['P@5']:.3f}  R@10 {s['R@10']:.3f}  nDCG {s['nDCG@10']:.3f}  "
              f"MRR {s['MRR']:.3f}  p50 {s['p50_ms']:>7} ms  p95 {s['p95_ms']:>7} ms", flush=True)

    lexical = TextSearchEngine(load_model=False)
    lexical.ensure_index(products)
    app.search.text_engine = lexical
    for method in ('keyword', 'tfidf'):
        record(f'{method} | raw', *run_raw(lexical, queries, products, method))
        record(f'{method} | pipeline', *run_pipeline(app, queries, products, method))
    for model in args.models:
        engine = TextSearchEngine(model_name=model)
        if not engine.wait_for_model(900) or engine.semantic_error:
            print(f'{model}: could not load ({engine.semantic_error})')
            continue
        t = time.perf_counter()
        engine.ensure_index(products)
        print(f'  {model}: indexed {len(products)} products in {time.perf_counter() - t:.1f} s', flush=True)
        app.search.text_engine = engine
        short = model.rstrip('/').split('/')[-1]
        record(f'embedding {short} | raw', *run_raw(engine, queries, products, 'semantic'))
        record(f'embedding {short} | pipeline', *run_pipeline(app, queries, products, 'semantic'))
        record(f'hybrid {short}+tfidf | pipeline', *run_pipeline(app, queries, products, 'hybrid'))
    write_jsonl(HERE / 'data' / 'results_text.jsonl', results)
    print('saved', HERE / 'data' / 'results_text.jsonl')


if __name__ == '__main__':
    main()
