#!/usr/bin/env python3
"""Fine-tunes image search on the shop's own photos: frozen DINOv2-small + a small trained head.

Why a head and not the whole network: there are ~108 catalogue photos and ~140 extra-angle photos.
Retraining 22 M parameters on that would memorise them. DINOv2 stays frozen (its 384-number
vector is already a good description of a shoe); only a projection head is trained:

    v = normalise(x + W2 · gelu(W1 · x))         x = DINOv2 vector (384), residual so it starts as identity

Training objective (metric learning, InfoNCE): a query photo must be closer to the catalogue photo
of ITS colourway than to every other catalogue photo:
    loss = cross_entropy( cos(head(query), head(catalogue_k)) / 0.05 ,  k = its colourway )

Data (the catalogue photos are the index; queries are what a customer would send)
  queries  = extra-angle photos from the product pages (tools/crawl_gallery.py)
             + augmented catalogue photos (crop, tilt, flip, coloured background, blur, far)
  split "photo" (default)  angle 2 -> train (20% of colourways held out as dev), angle 3 -> test
                           the shop's catalogue is fixed, the head may learn every product
  split "model"            half of the shoe models -> train/dev, the other half -> test
                           harder: test products were never seen in training

Checkpoint: best dev Top-1 over at most --max-epochs (early stop after --patience epochs).
Output: data/models/dino-head-<split>.pt + dino-head-<split>.json (log and test result).

    python tests/search_eval/finetune_dino.py --split photo
    python tests/search_eval/finetune_dino.py --split model
"""
import argparse
import json
import random
import statistics
import time
from pathlib import Path

from common import HERE, ROOT, load_catalogue

from clutch.image_search import ImageEncoder, build_head, flatten
from eval_image import AUGS, augment

PHOTOS = HERE / 'data' / 'photos'


def new_head():
    """The head of clutch/image_search.build_head, with the second layer zeroed: it starts as zero-shot DINOv2."""
    import torch.nn as nn
    head = build_head()
    nn.init.zeros_(head.fc2.weight)
    nn.init.zeros_(head.fc2.bias)
    return head


def metrics(q, idx, q_cls, idx_cls, idx_model, q_model):
    import torch
    sims = q @ idx.T
    order = sims.argsort(dim=1, descending=True)
    top1, r5, mrr, mod = [], [], [], []
    for i in range(len(q)):
        ranked = [idx_cls[k] for k in order[i].tolist()]
        rank = ranked.index(q_cls[i]) + 1
        top1.append(rank == 1)
        r5.append(rank <= 5)
        mrr.append(1 / rank)
        mod.append(idx_model[order[i, 0].item()] == q_model[i])
    m = lambda xs: round(statistics.mean(xs), 3) if xs else None
    return {'top1': m(top1), 'recall5': m(r5), 'mrr': m(mrr), 'top1_model': m(mod), 'n': len(q)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--split', choices=['photo', 'model'], default='photo')
    ap.add_argument('--max-epochs', type=int, default=60)
    ap.add_argument('--patience', type=int, default=10)
    ap.add_argument('--lr', type=float, default=1e-3)
    ap.add_argument('--aug-rounds', type=int, default=3, help='augmented copies of each catalogue photo per kind')
    args = ap.parse_args()

    import torch
    from PIL import Image
    torch.manual_seed(7)
    rnd = random.Random(7)
    _app, products = load_catalogue()

    # ---- the index: one catalogue photo per colourway
    cat_imgs, cat_cls, cat_model, src_of = [], [], [], {}
    for p in products:
        for i, im in enumerate(p.images):
            cat_imgs.append(flatten(Image.open(ROOT / 'static' / im['image_url'].lstrip('/'))))
            cat_cls.append((p.product_id, i))
            cat_model.append(p.product_id)
            src_of[Path(im['image_url']).stem] = (p.product_id, i)

    # ---- extra-angle photos, named <source id>_<angle>.jpg
    extras = []                       # (class, model, angle, image)
    for f in sorted(PHOTOS.glob('*_*.jpg')):
        sid, angle = f.stem.split('_')
        if sid in src_of:
            try:
                extras.append((src_of[sid], src_of[sid][0], int(angle), flatten(Image.open(f))))
            except Exception:
                pass
    print(f'{len(cat_imgs)} catalogue photos (index), {len(extras)} extra-angle photos')

    # ---- split
    shoe_models = sorted({e[1] for e in extras})
    rnd.shuffle(shoe_models)
    if args.split == 'photo':
        cls = sorted({e[0] for e in extras})
        rnd.shuffle(cls)
        dev_cls = set(cls[:max(1, len(cls) // 5)])
        train_q = [e for e in extras if e[2] == 2 and e[0] not in dev_cls]
        dev_q = [e for e in extras if e[2] == 2 and e[0] in dev_cls]
        test_q = [e for e in extras if e[2] != 2]
        aug_from = list(range(len(cat_imgs)))
    else:
        half = set(shoe_models[:len(shoe_models) // 2])
        dev_models = set(list(half)[:max(1, len(half) // 5)])
        train_q = [e for e in extras if e[1] in half and e[1] not in dev_models]
        dev_q = [e for e in extras if e[1] in dev_models]
        test_q = [e for e in extras if e[1] not in half]
        aug_from = [k for k, m in enumerate(cat_model) if m in half and m not in dev_models or m not in set(shoe_models)]
    print(f'split {args.split}: train {len(train_q)} photos (+ augmented catalogue), dev {len(dev_q)}, test {len(test_q)}')
    if not test_q or not dev_q:
        raise SystemExit('not enough extra-angle photos yet: run tools/crawl_gallery.py first')

    # ---- frozen DINOv2 features, computed once
    enc = ImageEncoder('dinov2-small')
    t0 = time.time()
    feat = lambda imgs: torch.tensor([v for k in range(0, len(imgs), 32) for v in enc.encode(imgs[k:k + 32])])
    idx_x = feat(cat_imgs)
    aug_imgs, aug_cls = [], []
    for k in aug_from:
        for _ in range(args.aug_rounds):
            for a in AUGS:
                aug_imgs.append(augment(cat_imgs[k], a, rnd))
                aug_cls.append(cat_cls[k])
    tr_x = torch.cat([feat([e[3] for e in train_q]), feat(aug_imgs)]) if train_q else feat(aug_imgs)
    tr_cls = [e[0] for e in train_q] + aug_cls
    dev_x, test_x = feat([e[3] for e in dev_q]), feat([e[3] for e in test_q])
    print(f'features for {len(cat_imgs) + len(tr_cls) + len(dev_q) + len(test_q)} images in {time.time() - t0:.0f} s')

    cls_index = {c: k for k, c in enumerate(cat_cls)}
    tr_y = torch.tensor([cls_index[c] for c in tr_cls])
    dev_cls, test_cls = [e[0] for e in dev_q], [e[0] for e in test_q]
    dev_model, test_model = [e[1] for e in dev_q], [e[1] for e in test_q]
    zero = {'dev': metrics(dev_x, idx_x, dev_cls, cat_cls, cat_model, dev_model),
            'test': metrics(test_x, idx_x, test_cls, cat_cls, cat_model, test_model)}
    print('zero-shot DINOv2  dev', zero['dev'], '\n                  test', zero['test'])

    head = new_head()
    opt = torch.optim.AdamW(head.parameters(), lr=args.lr, weight_decay=0.01)
    best, best_state, best_epoch, waited, log = -1.0, None, 0, 0, []
    for epoch in range(1, args.max_epochs + 1):
        head.train()
        perm = torch.randperm(len(tr_y))
        total = 0.0
        for b in range(0, len(perm), 64):
            ids = perm[b:b + 64]
            q, protos = head(tr_x[ids]), head(idx_x)
            loss = torch.nn.functional.cross_entropy(q @ protos.T / 0.05, tr_y[ids])
            opt.zero_grad()
            loss.backward()
            opt.step()
            total += loss.item()
        head.eval()
        with torch.no_grad():
            d = metrics(head(dev_x), head(idx_x), dev_cls, cat_cls, cat_model, dev_model)
        score = d['top1'] + 0.01 * d['mrr']
        log.append({'epoch': epoch, 'loss': round(total, 4), **{f'dev_{k}': v for k, v in d.items()}})
        if score > best:
            best, best_epoch, waited = score, epoch, 0
            best_state = {k: v.clone() for k, v in head.state_dict().items()}
        else:
            waited += 1
        if epoch % 5 == 0 or waited == 0:
            print(f'epoch {epoch:>3} loss {total:8.3f}  dev top1 {d["top1"]:.3f}  mrr {d["mrr"]:.3f}' + ('  *best' if waited == 0 else ''), flush=True)
        if waited >= args.patience:
            print(f'early stop at epoch {epoch}')
            break

    head.load_state_dict(best_state)
    head.eval()
    with torch.no_grad():
        ft = {'dev': metrics(head(dev_x), head(idx_x), dev_cls, cat_cls, cat_model, dev_model),
              'test': metrics(head(test_x), head(idx_x), test_cls, cat_cls, cat_model, test_model)}
    print(f'best epoch {best_epoch}\nzero-shot  test {zero["test"]}\nfine-tuned test {ft["test"]}')
    out = HERE / 'data' / 'models'
    out.mkdir(parents=True, exist_ok=True)
    torch.save(best_state, out / f'dino-head-{args.split}.pt')
    (out / f'dino-head-{args.split}.json').write_text(json.dumps(
        {'split': args.split, 'best_epoch': best_epoch, 'lr': args.lr, 'zero_shot': zero, 'fine_tuned': ft,
         'train_photos': len(train_q), 'train_queries_total': len(tr_cls), 'epochs': log}, indent=1), encoding='utf-8')
    print('saved', out / f'dino-head-{args.split}.pt')


if __name__ == '__main__':
    main()
