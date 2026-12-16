#!/usr/bin/env python3
"""Fine-tunes a sentence encoder on train.jsonl (zero-shot vs fine-tuned, Table B).

Training pairs: (query, document of a product that satisfies its intent). The loss is
MultipleNegativesRankingLoss: inside a batch, every other product document is a negative, so
the model learns to put a query close to the products it means and far from the rest.
Only train.jsonl is used; test.jsonl is never seen (different wordings, see make_queries.py).

    python tests/search_eval/finetune_encoder.py --base intfloat/multilingual-e5-base --out data/models/e5-base-ft
    python tests/search_eval/eval_text.py --models intfloat/multilingual-e5-base tests/search_eval/data/models/e5-base-ft
"""
import argparse
import random
import time

from common import HERE, load_catalogue, read_jsonl, relevant


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='intfloat/multilingual-e5-base')
    ap.add_argument('--out', default=str(HERE / 'data' / 'models' / 'e5-base-ft'))
    ap.add_argument('--epochs', type=int, default=1)
    ap.add_argument('--batch', type=int, default=16)
    ap.add_argument('--per-query', type=int, default=3, help='positive documents sampled per query')
    args = ap.parse_args()

    from datasets import Dataset
    from sentence_transformers import SentenceTransformer, losses
    from sentence_transformers.trainer import SentenceTransformerTrainer
    from sentence_transformers.training_args import BatchSamplers, SentenceTransformerTrainingArguments
    from clutch.text_search import MODELS, product_document

    _app, products = load_catalogue()
    docs = {p.product_id: product_document(p) for p in products}
    qp, dp = MODELS.get(args.base, ('', ''))
    rnd = random.Random(7)
    anchors, positives = [], []
    for q in read_jsonl(HERE / 'data' / 'train.jsonl'):
        rel = [p.product_id for p in products if relevant(p, q['intent'])]
        for pid in rnd.sample(rel, min(len(rel), args.per_query)):
            anchors.append(qp + q['query'])
            positives.append(dp + docs[pid])
    print(f'{len(anchors)} training pairs from {len(products)} products')

    model = SentenceTransformer(args.base, device='cpu')
    train = Dataset.from_dict({'anchor': anchors, 'positive': positives})
    targs = SentenceTransformerTrainingArguments(
        output_dir=str(HERE / 'data' / 'models' / '_runs'), num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch, learning_rate=2e-5, warmup_ratio=0.1,
        batch_sampler=BatchSamplers.NO_DUPLICATES,      # the same product twice in a batch would be a false negative
        logging_steps=10, save_strategy='no', report_to='none', use_cpu=True, seed=7)
    t = time.time()
    SentenceTransformerTrainer(model=model, args=targs, train_dataset=train,
                               loss=losses.MultipleNegativesRankingLoss(model)).train()
    model.save(args.out)
    print(f'saved {args.out} after {time.time() - t:.0f} s')


if __name__ == '__main__':
    main()
