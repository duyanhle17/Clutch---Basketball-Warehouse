#!/bin/sh
# Every search experiment of the report, in order (round 2 settings). Slow on CPU: bge-m3 alone ~2 h.
#   sh tests/search_eval/run_experiments.sh
# Needs the gallery photos for the image part: python tools/crawl_gallery.py (polite, ~1 h).
set -e
cd "$(dirname "$0")"
export PYTHONIOENCODING=utf-8
F='warn\|xet\|symlink\|regex\|attention mask\|slow image processor'

echo "=== query sets (train/dev/test/test_novel + voice)"
python make_queries.py
python make_queries.py --voice

echo "=== query -> labels: 3 encoders, max 10 epochs, best dev checkpoint"
python train_tagger.py --base BAAI/bge-m3 --lrs 1e-5 2e-5 3e-5 2>&1 | grep -v -i "$F"
python train_tagger.py --base bkai-foundation-models/vietnamese-bi-encoder --lrs 3e-5 2>&1 | grep -v -i "$F"
python train_tagger.py --base intfloat/multilingual-e5-base --lrs 3e-5 2>&1 | grep -v -i "$F"
python eval_understanding.py --llm-n 0 --test test.jsonl --out results_understanding_test.jsonl 2>&1 | grep -v -i "$F"
python eval_understanding.py --llm-n 0 --test test_novel.jsonl --out results_understanding_novel.jsonl 2>&1 | grep -v -i "$F"
# LLM on NVIDIA NIM (needs NVIDIA_API_KEY in code_web/.env.local):
#   python eval_understanding.py --taggers --llms z-ai/glm-5.3-flash --llm-n 300 --test test_novel.jsonl

echo "=== image"
python eval_image.py 2>&1 | grep -v -i "$F"
python finetune_dino.py --split photo 2>&1 | grep -v -i "$F"
python finetune_dino.py --split model 2>&1 | grep -v -i "$F"
python eval_image.py --hard --angle 3 --encoders color-hist-v2 clip-vit-b32 dinov2-small dinov2-small-ft 2>&1 | grep -v -i "$F"
python eval_image_fusion.py 2>&1 | grep -v -i "$F"

echo "=== voice"
python eval_voice.py --prompt none shop 2>&1 | grep -v -i "$F"
echo "=== DONE"
