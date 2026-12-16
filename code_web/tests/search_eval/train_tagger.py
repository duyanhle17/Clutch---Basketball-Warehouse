#!/usr/bin/env python3
"""Fine-tunes an encoder to tag query words with labels (TYPE, MODEL, BRAND, COLOUR, SIZE, PRICE).

Training protocol
  * at most 10 epochs; after every epoch the model is scored on dev.jsonl (span F1: a label span
    counts only if its type and its exact words are right);
  * the checkpoint with the best dev F1 is kept; training stops early after 3 epochs without
    improvement;
  * learning rate: AdamW, linear decay with 10% warm-up, weight decay 0.01. Each value in --lrs is
    tried and the one with the best dev F1 wins (BERT-base models usually do best between 2e-5 and
    5e-5, large ones such as bge-m3 need smaller steps, 1e-5 to 2e-5).
  * test.jsonl is never used here.

Writes data/models/tagger-<name>/ (model, tokenizer, vocab.json, train_log.json).

    python tests/search_eval/train_tagger.py --base bkai-foundation-models/vietnamese-bi-encoder
    python tests/search_eval/train_tagger.py --base intfloat/multilingual-e5-base --lrs 2e-5 3e-5 5e-5
    python tests/search_eval/train_tagger.py --base BAAI/bge-m3 --lrs 1e-5 2e-5
"""
import argparse
import json
import shutil
import time

from common import HERE, read_jsonl

from clutch.label_model import LABELS, encode_words


def spans_of(tags):
    out, cur = set(), None
    for i, t in enumerate(tags + ['O']):
        if cur and (t == 'O' or t.startswith('B-') or t[2:] != cur[0]):
            out.add((cur[0], cur[1], i))
            cur = None
        if t.startswith('B-') or (t.startswith('I-') and cur is None):
            cur = (t[2:], i)
    return out


def span_f1(golds, preds):
    tp = fp = fn = 0
    for g, p in zip(golds, preds):
        gs, ps = spans_of(g), spans_of(p)
        tp, fp, fn = tp + len(gs & ps), fp + len(ps - gs), fn + len(gs - ps)
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    return 2 * prec * rec / (prec + rec) if prec + rec else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='intfloat/multilingual-e5-base')
    ap.add_argument('--lrs', type=float, nargs='+', default=[3e-5, 5e-5])
    ap.add_argument('--max-epochs', type=int, default=10)
    ap.add_argument('--patience', type=int, default=3)
    ap.add_argument('--batch', type=int, default=16)
    args = ap.parse_args()

    import torch
    from transformers import AutoModelForTokenClassification, AutoTokenizer, get_linear_schedule_with_warmup

    label2id = {l: i for i, l in enumerate(LABELS)}
    train = read_jsonl(HERE / 'data' / 'train.jsonl')
    dev = read_jsonl(HERE / 'data' / 'dev.jsonl')
    kw = {'do_lower_case': False, 'strip_accents': False} if 'vibert' in args.base.lower() else {}
    tok = AutoTokenizer.from_pretrained(args.base, **kw)

    def encode(row):
        ids, owner = encode_words(tok, row['tokens'])
        prev, lab = None, []
        for w in owner:
            lab.append(-100 if w is None or w == prev else label2id[row['tags'][w]])   # first sub-word only
            prev = w
        return ids, lab, owner

    def batches(rows, size, shuffle, gen=None):
        enc = [encode(r) for r in rows]
        order = torch.randperm(len(enc), generator=gen).tolist() if shuffle else list(range(len(enc)))
        for i in range(0, len(order), size):
            chunk = [enc[j] for j in order[i:i + size]]
            n = max(len(c[0]) for c in chunk)
            ids = torch.full((len(chunk), n), tok.pad_token_id)
            mask = torch.zeros((len(chunk), n), dtype=torch.long)
            lab = torch.full((len(chunk), n), -100)
            for k, (x, y, _o) in enumerate(chunk):
                ids[k, :len(x)], mask[k, :len(x)], lab[k, :len(y)] = torch.tensor(x), 1, torch.tensor(y)
            yield ids, mask, lab

    def predict(model, rows):
        model.eval()
        out = []
        with torch.no_grad():
            for r in rows:
                ids, _lab, owner = encode(r)
                logits = model(input_ids=torch.tensor([ids]), attention_mask=torch.ones(1, len(ids), dtype=torch.long)).logits[0]
                pred = logits.argmax(-1).tolist()
                tags, prev = ['O'] * len(r['tokens']), None
                for i, w in enumerate(owner):
                    if w is not None and w != prev:
                        tags[w] = LABELS[pred[i]]
                    prev = w
                out.append(tags)
        return out

    name = args.base.rstrip('/').split('/')[-1]
    out_dir = HERE / 'data' / 'models' / f'tagger-{name}'
    tmp = HERE / 'data' / 'models' / f'_best-{name}'
    log, best_overall = [], (-1.0, None, None)
    t0 = time.time()
    for lr in args.lrs:
        torch.manual_seed(7)
        model = AutoModelForTokenClassification.from_pretrained(
            args.base, num_labels=len(LABELS), id2label=dict(enumerate(LABELS)), label2id=label2id)
        steps = args.max_epochs * ((len(train) + args.batch - 1) // args.batch)
        decay = [p for n, p in model.named_parameters() if not any(k in n for k in ('bias', 'LayerNorm'))]
        rest = [p for n, p in model.named_parameters() if any(k in n for k in ('bias', 'LayerNorm'))]
        opt = torch.optim.AdamW([{'params': decay, 'weight_decay': 0.01}, {'params': rest, 'weight_decay': 0.0}], lr=lr)
        sched = get_linear_schedule_with_warmup(opt, int(0.1 * steps), steps)
        gen = torch.Generator().manual_seed(7)
        best, best_epoch, waited = -1.0, 0, 0
        for epoch in range(1, args.max_epochs + 1):
            model.train()
            total = 0.0
            for ids, mask, lab in batches(train, args.batch, True, gen):
                loss = model(input_ids=ids, attention_mask=mask, labels=lab).loss
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                opt.step(), sched.step(), opt.zero_grad()
                total += loss.item()
            f1 = span_f1([r['tags'] for r in dev], predict(model, dev))
            log.append({'lr': lr, 'epoch': epoch, 'train_loss': round(total, 4), 'dev_span_f1': round(f1, 4)})
            print(f'lr {lr:g} epoch {epoch:>2}  loss {total:8.3f}  dev span-F1 {f1:.4f}'
                  + ('  *best' if f1 > best else ''), flush=True)
            if f1 > best:
                best, best_epoch, waited = f1, epoch, 0
                if f1 > best_overall[0]:
                    model.save_pretrained(tmp)
                    best_overall = (f1, lr, epoch)
            else:
                waited += 1
                if waited >= args.patience:
                    print(f'  early stop: no dev improvement for {args.patience} epochs', flush=True)
                    break
        print(f'lr {lr:g}: best dev span-F1 {best:.4f} at epoch {best_epoch}', flush=True)

    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.move(str(tmp), str(out_dir))
    tok.save_pretrained(out_dir)
    vocab = {'TYPE': {}, 'COLOUR': {}, 'BRAND': {}}
    key = {'TYPE': 'type', 'COLOUR': 'colour', 'BRAND': 'brand'}
    for r in train:
        for kind, start, end in spans_of(r['tags']):
            if kind in vocab and key[kind] in r['labels']:
                vocab[kind][' '.join(r['tokens'][start:end])] = r['labels'][key[kind]]
    (out_dir / 'vocab.json').write_text(json.dumps(vocab, ensure_ascii=False, indent=1), encoding='utf-8')
    f1, lr, epoch = best_overall
    (out_dir / 'train_log.json').write_text(json.dumps({'base': args.base, 'best_dev_span_f1': f1, 'best_lr': lr,
                                                        'best_epoch': epoch, 'epochs': log}, indent=1), encoding='utf-8')
    print(f'saved {out_dir}: best lr {lr:g}, epoch {epoch}, dev span-F1 {f1:.4f}, {time.time() - t0:.0f} s total')


if __name__ == '__main__':
    main()
