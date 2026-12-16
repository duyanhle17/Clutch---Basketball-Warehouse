"""Query -> labels with a fine-tuned encoder (token tagging), the Query Service of UC-05.1.

A transformer encoder (BERT / multilingual-e5 / bge-m3) is fine-tuned to tag each word of a
query: B-/I-TYPE, MODEL, BRAND, COLOUR, SIZE, PRICE or O. The tagged spans are then mapped to
catalogue values:

    span text          -> value
    TYPE / COLOUR / BRAND   nearest wording seen in training (character-trigram similarity)
    MODEL                   nearest model name, line or player of the CURRENT catalogue;
                            a name the shop does not stock gives model = [] (asked, none)
    SIZE                    the number or letter size inside the span
    PRICE                   number x unit (triệu / tr / củ / m = million, k / nghìn = thousand)

tests/search_eval/train_tagger.py trains the model and writes vocab.json next to it.
"""
import json
import math
import re
import time
import unicodedata
from pathlib import Path

LABELS = ['O', 'B-TYPE', 'I-TYPE', 'B-MODEL', 'I-MODEL', 'B-BRAND', 'I-BRAND', 'B-COLOUR', 'I-COLOUR',
          'B-SIZE', 'I-SIZE', 'B-PRICE', 'I-PRICE']


def fold(text):
    text = (text or '').lower().replace('đ', 'd')
    text = ''.join(ch for ch in unicodedata.normalize('NFD', text) if unicodedata.category(ch) != 'Mn')
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s]', ' ', text)).strip()


def trigrams(text):
    t = f'  {fold(text)} '
    grams = {}
    for i in range(len(t) - 2):
        g = t[i:i + 3]
        grams[g] = grams.get(g, 0) + 1
    return grams


def similarity(a, b):
    ga, gb = trigrams(a), trigrams(b)
    dot = sum(v * gb.get(k, 0) for k, v in ga.items())
    na, nb = math.sqrt(sum(v * v for v in ga.values())), math.sqrt(sum(v * v for v in gb.values()))
    return dot / (na * nb) if na and nb else 0.0


def nearest(text, table, floor=0.35):
    """table: {surface: value}. Returns the value of the most similar surface, or None."""
    best, val = 0.0, None
    for surface, value in table.items():
        s = similarity(text, surface)
        if s > best:
            best, val = s, value
    return val if best >= floor else None


def parse_size(span):
    m = re.findall(r'(\d{2}(?:[.,]5)?)|\b(xs|s|m|l|xl|free size)\b', span.lower())
    for num, letter in reversed(m):
        if num:
            return num.replace(',', '.')
        if letter:
            return letter.upper() if letter != 'free size' else 'Free size'
    return None


def parse_price(span):
    f = fold(span)
    m = re.search(r'(\d+(?:[.,]\d+)?)\s*(trieu|tr|cu|m|k|nghin|ngan)?', f)
    if not m:
        return None
    v = float(m.group(1).replace(',', '.'))
    unit = m.group(2) or ''
    if unit in ('trieu', 'tr', 'cu', 'm') or (not unit and v < 100):
        v *= 1_000_000
    elif unit in ('k', 'nghin', 'ngan'):
        v *= 1_000
    return int(v)


# Canonical names of each value (English + the basic Vietnamese word). The embedding normaliser
# compares a tagged span with these and with every wording seen in training.
CANONICAL = {
    'TYPE': {'SHOE': 'giày shoes', 'SOCKS': 'tất socks', 'BAG': 'balo túi bag', 'SLEEVE': 'băng tay băng chân sleeve'},
    'COLOUR': {'black': 'màu đen black', 'white': 'màu trắng white', 'red': 'màu đỏ red', 'pink': 'màu hồng pink',
               'blue': 'màu xanh dương blue', 'green': 'màu xanh lá green', 'yellow': 'màu vàng yellow',
               'orange': 'màu cam orange', 'purple': 'màu tím purple', 'grey': 'màu xám grey', 'brown': 'màu nâu brown',
               'teal': 'màu xanh ngọc teal'},
}


class EmbedNormaliser:
    """Span -> value by meaning: nearest (cosine) among the training wordings and the canonical names,
    with a multilingual sentence encoder. Knows that "sneakers" is close to "shoes" and "xanh biển"
    to "xanh dương" although neither appears in training; the trigram matcher cannot."""

    def __init__(self, vocab, model_name='intfloat/multilingual-e5-base'):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(model_name, device='cpu')
        self.tables = {}
        for kind in ('TYPE', 'COLOUR', 'BRAND'):
            pairs = list(vocab.get(kind, {}).items()) + [(t, v) for v, t in CANONICAL.get(kind, {}).items()]
            texts = [t for t, _v in pairs]
            self.tables[kind] = (self.model.encode(['query: ' + t for t in texts], normalize_embeddings=True),
                                 [v for _t, v in pairs])
        self._cache = {}

    def __call__(self, text, kind):
        key = (kind, text)
        if key not in self._cache:
            mat, values = self.tables[kind]
            v = self.model.encode(['query: ' + text], normalize_embeddings=True)[0]
            self._cache[key] = values[int((mat @ v).argmax())]
        return self._cache[key]


class ModelNames:
    """Model / line / player names of the current catalogue -> product names."""

    def __init__(self, products, outside=('Kyrie', 'Curry', 'Kobe', 'Luka', 'Tatum', 'Giannis', 'Kevin Durant')):
        self.table = {}

        def add(alias, name):
            self.table.setdefault(alias, set()).add(name)

        for p in products:
            add(p.name, p.name)
            words = p.name.split()
            if words[0].upper() in ('ANTA', 'PEAK', 'LI-NING', 'RIGORER') and len(words) > 1:
                add(' '.join(words[1:]), p.name)
            if p.KIND == 'SHOE':
                line = []
                for w in words:
                    if re.search(r'\d', w):
                        break
                    line.append(w)
                if line and len(line) < len(words):
                    add(' '.join(line), p.name)
                player = getattr(p, 'signature_player', None)
                if player:
                    add(player, p.name)
                    add(player.split()[-1], p.name)
        for o in outside:
            self.table.setdefault(o, set())

    def best(self, span):
        best, names = 0.0, None
        for alias, ns in self.table.items():
            s = similarity(span, alias)
            if s > best:
                best, names = s, ns
        return best, names

    def resolve(self, span):
        best, names = self.best(span)
        return sorted(names) if names is not None and best >= 0.45 else []


def encode_words(tok, words, max_len=64):
    """Sub-word ids for a list of words + the word each id came from (None for special tokens).

    Done word by word so it works with every tokenizer, including PhoBERT's (no fast tokenizer,
    so no word_ids()). The first sub-word of each word carries the word's tag."""
    ids, owner = [tok.cls_token_id], [None]
    for i, w in enumerate(words):
        piece = tok(w, add_special_tokens=False)['input_ids'] or [tok.unk_token_id]
        if len(ids) + len(piece) >= max_len - 1:
            break
        ids += piece
        owner += [i] * len(piece)
    return ids + [tok.sep_token_id], owner + [None]


class LabelTagger:
    def __init__(self, model_dir):
        import torch
        from transformers import AutoModelForTokenClassification, AutoTokenizer
        self.torch = torch
        self.dir = Path(model_dir)
        self.tok = AutoTokenizer.from_pretrained(self.dir)
        self.model = AutoModelForTokenClassification.from_pretrained(self.dir).eval()
        self.vocab = json.loads((self.dir / 'vocab.json').read_text(encoding='utf-8'))
        self.names = None
        self.normaliser = 'trigram'
        self._embed = None

    def use_embedding_normaliser(self, model_name='intfloat/multilingual-e5-base'):
        self._embed = EmbedNormaliser(self.vocab, model_name)
        self.normaliser = 'embed'

    def _value(self, text, kind):
        if self._embed is not None and kind in ('TYPE', 'COLOUR'):
            return self._embed(text, kind)
        return nearest(text, self.vocab[kind])

    def set_catalogue(self, products):
        self.names = ModelNames(products)

    def tag(self, words):
        ids, owner = encode_words(self.tok, words)
        with self.torch.no_grad():
            logits = self.model(input_ids=self.torch.tensor([ids]),
                                attention_mask=self.torch.ones(1, len(ids), dtype=self.torch.long)).logits[0]
        pred = logits.argmax(-1).tolist()
        tags, prev = ['O'] * len(words), None
        for i, w in enumerate(owner):
            if w is not None and w != prev:
                tags[w] = self.model.config.id2label[pred[i]]
            prev = w
        return tags

    @staticmethod
    def spans(words, tags):
        out, cur = [], None
        for w, t in zip(words, tags):
            if t == 'O':
                cur = None
                continue
            kind = t[2:]
            if t.startswith('B-') or cur is None or cur[0] != kind:
                cur = [kind, [w]]
                out.append(cur)
            else:
                cur[1].append(w)
        return [(k, ' '.join(ws)) for k, ws in out]

    def parse(self, query):
        """-> (labels, spans, ms). labels uses the keys of the data sets: type, model, brand, colour, size, max_price."""
        t = time.perf_counter()
        words = (query or '').split()
        labels, spans = {}, []
        if words:
            spans = self.spans(words, self.tag(words))
            for kind, text in spans:
                if kind == 'TYPE':
                    v = self._value(text, 'TYPE')
                    if v:
                        labels['type'] = v
                elif kind == 'COLOUR':
                    v = self._value(text, 'COLOUR')
                    if v:
                        labels['colour'] = v
                elif kind == 'BRAND':
                    v = nearest(text, self.vocab['BRAND'])
                    if v:
                        labels['brand'] = v
                    elif self.names and self.names.best(text)[0] >= 0.6 and 'model' not in labels:
                        labels['model'] = self.names.resolve(text)   # e.g. a bare "lebron" read as a brand
                elif kind == 'MODEL':
                    labels['model'] = self.names.resolve(text) if self.names else []
                elif kind == 'SIZE':
                    v = parse_size(text)
                    if v:
                        labels['size'] = v
                elif kind == 'PRICE':
                    v = parse_price(text)
                    if v:
                        labels['max_price'] = v
        return labels, spans, (time.perf_counter() - t) * 1000
