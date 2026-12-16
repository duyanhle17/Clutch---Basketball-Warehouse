"""Text search (UC-05.1, and UC-05.2 after the transcript is confirmed).

Three parts, matching the components of Chapter 5:

  QueryService.parse()   rule-based: reads explicit conditions out of a Vietnamese or English
                         query (kind, accessory type, brand, cut, colour, size, price, court)
                         and leaves the free text. These conditions become hard filters or
                         boosts, so "giày cổ cao" never returns low-cut shoes because an
                         embedding judged them "close".
  Retrievers             score the free text against each product document:
                           keyword   weighted token match (the original baseline)
                           tfidf     TF-IDF with character n-grams (no AI, robust to typos)
                           semantic  cosine similarity of sentence embeddings (AI)
  TextSearchEngine       hybrid = W_SEM * semantic + W_LEX * tfidf (+ attribute boosts), then
                         the Ranking Service in service.py filters by the current catalogue.

The embedding model is optional. It loads in a background thread; until it is ready, or if
sentence-transformers is not installed, the engine answers with the lexical retrievers and
reports which engine was used (NFR-06: AI failure never blocks search).
"""
import hashlib
import math
import os
import re
import threading
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / 'data' / 'text_index'

# Default model: multilingual (Vietnamese + English), ~280 MB, runs on CPU.
DEFAULT_MODEL = os.environ.get('CLUTCH_TEXT_MODEL', 'intfloat/multilingual-e5-base')
MODELS = {   # name -> (query prefix, document prefix); e5 models are trained with these prefixes
    'intfloat/multilingual-e5-base': ('query: ', 'passage: '),
    'intfloat/multilingual-e5-small': ('query: ', 'passage: '),
    'sentence-transformers/all-MiniLM-L6-v2': ('', ''),
    'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2': ('', ''),
    'BAAI/bge-m3': ('', ''),
}
W_SEM, W_LEX, W_ATTR = 0.6, 0.4, 0.15     # hybrid weights; see tests/eval_search.py for the calibration
# Below this raw cosine a product counts as "not related" unless the lexical retriever also matched.
# Embedding models put unrelated text at very different levels (e5 rarely goes below 0.7).
SEM_FLOOR = {'intfloat/multilingual-e5-base': 0.80, 'intfloat/multilingual-e5-small': 0.80, 'BAAI/bge-m3': 0.45}
LEX_FLOOR = 0.05


def fold(text):
    """Lower case, strip Vietnamese diacritics (đ -> d), keep letters, digits and spaces."""
    text = (text or '').replace('đ', 'd').replace('Đ', 'D')
    text = unicodedata.normalize('NFD', text)
    text = ''.join(ch for ch in text if unicodedata.category(ch) != 'Mn')
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s.-]', ' ', text.lower())).strip()


# ------------------------------------------------------------------ Query Service
# Every pattern is matched on the folded text (no diacritics), longest first.
KIND_WORDS = [
    (r'\b(tat|vo|socks?)\b', ('ACCESSORY', 'SOCKS')),
    (r'\b(balo|ba lo|tui|bag|backpack)\b', ('ACCESSORY', 'BAG')),
    (r'\b(bang (tay|chan|goi)|bo (co|goi)|sleeves?|bang co)\b', ('ACCESSORY', 'SLEEVE')),
    (r'\b(lot giay|de lot|insoles?)\b', ('ACCESSORY', 'INSOLE')),
    (r'\b(day giay|laces?|shoelaces?)\b', ('ACCESSORY', 'LACES')),
    (r'\b(phu kien|accessor(y|ies))\b', ('ACCESSORY', None)),
    (r'\b(giay|shoes?|sneakers?|giay bong ro)\b', ('SHOE', None)),
]
CUT_WORDS = [(r'\b(co cao|high ?(top|cut)|cao co)\b', 'HIGH'), (r'\b(co thap|low ?(top|cut)|thap co)\b', 'LOW'),
             (r'\b(co lung|co vua|co trung|mid ?(top|cut)?)\b', 'MID')]
COURT_WORDS = [(r'\b(ngoai troi|san xi mang|outdoor)\b', 'OUTDOOR'), (r'\b(trong nha|san go|indoor)\b', 'INDOOR')]
COLOUR_WORDS = [  # folded word -> English colour used in the catalogue
    (r'\bxanh (duong|bien|navy)\b', 'blue'), (r'\bxanh (la|reu|olive)\b', 'green'), (r'\bxanh ngoc\b', 'teal'),
    (r'\bden\b', 'black'), (r'\btrang\b', 'white'), (r'\bdo\b', 'red'), (r'\bhong\b', 'pink'),
    (r'\bvang\b', 'yellow'), (r'\bcam\b', 'orange'), (r'\btim\b', 'purple'), (r'\b(xam|ghi)\b', 'grey'),
    (r'\bnau\b', 'brown'), (r'\bkem\b', 'beige'), (r'\bxanh\b', 'blue'),
    (r'\b(black|white|red|pink|yellow|orange|purple|grey|gray|brown|beige|blue|navy|green|teal|gold|camo)\b', None),
]
COLOUR_ALIASES = {'gray': 'grey', 'navy': 'blue', 'gold': 'yellow', 'teal': 'blue', 'cream': 'beige',
                  'violet': 'purple', 'lavender': 'purple', 'aqua': 'blue', 'cyan': 'blue'}
BRAND_WORDS = [(r'\b(li ?-?ning|lining)\b', 'LI-NING'), (r'\bnike\b', 'NIKE'), (r'\badidas\b', 'ADIDAS'),
               (r'\banta\b', 'ANTA'), (r'\bpeak\b', 'PEAK'), (r'\bjordan\b', 'JORDAN'), (r'\brigorer\b', 'RIGORER'),
               (r'\bpuma\b', 'PUMA'), (r'\bclutch\b', 'CLUTCH'), (r'\btommup\b', 'TOMMUP')]
SIZE_RE = r'\b(?:size|sz|co|so|szie)\s*(\d{2}(?:[.,]5)?|xs|s|m|l|xl)\b'
MONEY_RE = r'(\d+(?:[.,]\d+)?)\s*(trieu|tr|m|k|nghin|ngan|d|vnd|000)?\b'
MAX_RE = r'\b(?:duoi|re hon|it hon|khong qua|toi da|under|below|less than|max|<)\s*' + MONEY_RE
MIN_RE = r'\b(?:tren|hon|tu|over|above|more than|min|>)\s*' + MONEY_RE
CHEAP = r'\b(gia re|re|cheap|budget)\b'


def _money(num, unit):
    v = float(num.replace(',', '.'))
    unit = unit or ''
    if unit in ('trieu', 'tr', 'm'):
        v *= 1_000_000
    elif unit in ('k', 'nghin', 'ngan'):
        v *= 1_000
    elif v < 100:                 # "duoi 2" in a shoe shop means 2 million
        v *= 1_000_000
    return int(v)


class ParsedQuery:
    def __init__(self, raw):
        self.raw, self.text = raw, fold(raw)
        self.kind = self.acc_type = self.brand = self.cut = self.court = self.size = None
        self.model, self.model_ids, self.model_asked = None, set(), False
        self.colours, self.max_price, self.min_price = [], None, None

    def understood(self):
        d = {k: getattr(self, k) for k in ('kind', 'acc_type', 'model', 'brand', 'cut', 'court', 'size', 'max_price', 'min_price')}
        d['colours'] = self.colours
        return {k: v for k, v in d.items() if v}


def _flat(text):
    return re.sub(r'\s+', ' ', re.sub(r'[.\-#/]', ' ', fold(text))).strip()


class ModelLexicon:
    """Names that point at products: full model names, model lines and signature players.

    Built from the current catalogue, so a new model is recognised without code changes.
      "lebron 19"   -> Lebron 19            (model)
      "lebron"      -> every LeBron model   (line)
      "kyrie"       -> models of Kyrie Irving (player)
    """

    BRAND_WORDS = {'nike', 'adidas', 'anta', 'peak', 'li', 'ning', 'lining', 'rigorer', 'jordan', 'puma', 'clutch'}
    GENERIC = {'air', 'zoom', 'the', 'low', 'mid', 'high', 'pro', 'flash', 'speed', 'shadow', 'light', 'star', 'giay',
               'tat', 'balo', 'bang', 'series', 'beast', 'cement'}

    def __init__(self, products):
        self.entries = {}                      # alias -> (label, set of product ids)

        def add(alias, label, pid):
            alias = _flat(alias)
            if len(alias) < 3 or alias in self.BRAND_WORDS or alias.isdigit():
                return
            if alias in self.GENERIC:
                return
            lab, ids = self.entries.get(alias, (label, set()))
            ids.add(pid)
            self.entries[alias] = (lab if lab == label else alias.title(), ids)

        for p in products:
            name = _flat(p.name)
            words = name.split()
            add(name, p.name, p.product_id)
            if words and words[0] in self.BRAND_WORDS:          # "anta kai 3" -> "kai 3"
                rest = [w for w in words if w not in self.BRAND_WORDS]
                add(' '.join(rest), p.name, p.product_id)
                words = rest
            line = []
            for w in words:                                      # "harden vol 6" -> "harden vol", "harden"
                if re.search(r'\d', w):
                    break
                line.append(w)
            if line and p.KIND == 'SHOE':
                add(' '.join(line), ' '.join(line).title(), p.product_id)
                add(line[0], line[0].title(), p.product_id)
            player = getattr(p, 'signature_player', None)
            if player:
                add(player, player, p.product_id)
                for part in player.split():
                    if len(part) >= 4:
                        add(part, player, p.product_id)
        # well-known lines and players the shop may not stock: asking for them is still a model label
        # (that matches nothing), so "kyrie xanh" never turns into "any blue shoe"
        from .catalog_import import LINES
        for key, player, _cut, _cush in LINES:
            for alias, label in ((key, key.strip().title()), (player or '', player or '')):
                a = _flat(alias)
                if len(a) >= 3 and a not in self.entries and a not in self.GENERIC and a not in self.BRAND_WORDS:
                    self.entries[a] = (label, set())
                if player and len(player.split()[0]) >= 4:
                    first = _flat(player.split()[0])
                    if first not in self.entries and first not in self.GENERIC:
                        self.entries[first] = (player, set())
        self.aliases = sorted(self.entries, key=len, reverse=True)

    def find(self, flat_text):
        """Longest alias found in the text -> (label, product ids, alias) or None."""
        padded = f' {flat_text} '
        for a in self.aliases:
            if f' {a} ' in padded:
                label, ids = self.entries[a]
                return label, set(ids), a
        return None


FILLERS = re.compile(r'\b(mau|color|colour|loai|cho|va|and|with|voi|giay bong ro|bong ro|basketball|san|tim|kiem|toi|minh|'
                     r'can|muon|mua|shop|co|ban|ai|con|khong|ko|nao|nam|nu|doi|mot|cai|i want|find|need|please|the|a|for|of)\b')


def drop_fillers(folded):
    """Words that ask but carry no product meaning (\"mình cần\", \"tìm\", \"cho tôi\")."""
    return re.sub(r'\s+', ' ', FILLERS.sub(' ', folded)).strip()


class QueryService:
    @staticmethod
    def parse(raw, lexicon=None):
        q = ParsedQuery(raw)
        t = ' ' + q.text + ' '
        if lexicon:                                              # model / line / player first: "kai 3" is not a size
            flat = ' ' + _flat(raw or '') + ' '
            hit = lexicon.find(flat.strip())
            if hit:
                q.model, q.model_ids, alias = hit
                q.model_asked = True
                t = ' ' + re.sub(r'\s+', ' ', flat.replace(f' {alias} ', ' ', 1)) + ' '

        def take(pattern):
            nonlocal t
            m = re.search(pattern, t)
            if m:
                t = t[:m.start()] + ' ' + t[m.end():]
            return m

        for pat, val in COURT_WORDS:          # before colours: "san" words would not clash, but keep order stable
            if take(pat):
                q.court = val
                break
        for pat, val in CUT_WORDS:
            if take(pat):
                q.cut = val
                break
        m = take(SIZE_RE)
        if m:
            q.size = m.group(1).replace(',', '.').upper() if not m.group(1)[0].isdigit() else m.group(1).replace(',', '.')
        m = take(MAX_RE)
        if m:
            q.max_price = _money(m.group(1), m.group(2))
        m = take(MIN_RE)
        if m:
            q.min_price = _money(m.group(1), m.group(2))
        if take(CHEAP) and not q.max_price:
            q.max_price = 1_000_000
        for pat, val in KIND_WORDS:
            if take(pat):
                q.kind, q.acc_type = val
                break
        for pat, val in BRAND_WORDS:
            if take(pat):
                q.brand = val
                break
        raw_low = (raw or '').lower()
        accented = any(ord(ch) > 127 for ch in raw_low)
        # folded words that are also common non-colour words: tìm (search) / tím, đó / đỏ, hông / hồng
        if re.match(r'\s*tim\b', t) and ('tìm' in raw_low or 'tím' not in raw_low):
            t = re.sub(r'^\s*tim( kiem)?\b', ' ', t)
        for word, real in (('tim', 'tím'), ('do', 'đỏ'), ('hong', 'hồng')):
            if accented and real not in raw_low and not re.search(r'\bmau ' + word + r'\b', t):
                t = re.sub(r'\b' + word + r'\b', ' ', t)
        while True:
            for pat, val in COLOUR_WORDS:
                m = take(pat)
                if m:
                    c = val or COLOUR_ALIASES.get(m.group(1), m.group(1))
                    if c not in q.colours:
                        q.colours.append(c)
                    break
            else:
                break
        q.free_text = drop_fillers(t)
        return q


# ------------------------------------------------------------------ product documents
VI_CUT = {'LOW': 'cổ thấp', 'MID': 'cổ lửng', 'HIGH': 'cổ cao'}
VI_COURT = {'INDOOR': 'sân trong nhà', 'OUTDOOR': 'sân ngoài trời', 'BOTH': 'sân trong nhà và ngoài trời'}
VI_ACC = {'SOCKS': 'tất vớ', 'INSOLE': 'lót giày', 'LACES': 'dây giày', 'SLEEVE': 'băng tay băng chân', 'BAG': 'balo túi'}
VI_COLOUR = {'black': 'đen', 'white': 'trắng', 'red': 'đỏ', 'pink': 'hồng', 'blue': 'xanh dương', 'navy': 'xanh navy',
             'green': 'xanh lá', 'yellow': 'vàng', 'orange': 'cam', 'purple': 'tím', 'grey': 'xám', 'brown': 'nâu',
             'beige': 'kem', 'teal': 'xanh ngọc', 'gold': 'vàng gold'}


def colour_tokens(colour_names):
    words = set(fold(' '.join(colour_names)).split())
    return {COLOUR_ALIASES.get(w, w) for w in words if w in VI_COLOUR or w in COLOUR_ALIASES}


def product_document(p):
    """Bilingual text that the retrievers index: catalogue fields plus Vietnamese attribute words."""
    spec = dict(p.get_specification())
    colours = list(dict.fromkeys(s.color for s in p.skus))
    parts = [p.name, p.brand, p.description, ' '.join(colours)]
    if p.KIND == 'SHOE':
        parts += ['giày bóng rổ basketball shoes', VI_CUT.get(p.cut, ''), VI_COURT.get(p.court_type, ''),
                  'đệm ' + (p.cushioning or ''), spec.get('Signature line') or '']
    else:
        parts += ['phụ kiện bóng rổ accessory', VI_ACC.get(p.accessory_type, ''), p.material or '']
    parts.append('màu ' + ' '.join(VI_COLOUR[c] for c in sorted(colour_tokens(colours))))
    return '. '.join(x for x in parts if x)


# ------------------------------------------------------------------ retrievers
class KeywordRetriever:
    name = 'keyword'

    def fit(self, docs):
        self.docs = [set(fold(d).split()) for d in docs]

    def scores(self, text):
        tokens = fold(text).split()
        if not tokens:
            return [0.0] * len(self.docs)
        out = []
        for words in self.docs:
            hit = sum(any(w == t or (len(t) >= 3 and w.startswith(t)) for w in words) for t in tokens)
            out.append(hit / len(tokens))
        return out


class TfidfRetriever:
    """Word + character n-gram TF-IDF, cosine similarity. Pure Python, no AI."""
    name = 'tfidf'

    @staticmethod
    def _features(text):
        words = fold(text).split()
        feats = list(words) + [a + '_' + b for a, b in zip(words, words[1:])]
        for w in words:
            w = f' {w} '
            feats += [w[i:i + 3] for i in range(len(w) - 2)]
        return feats

    def fit(self, docs):
        tfs = []
        df = {}
        for d in docs:
            tf = {}
            for f in self._features(d):
                tf[f] = tf.get(f, 0) + 1
            tfs.append(tf)
            for f in tf:
                df[f] = df.get(f, 0) + 1
        n = len(docs)
        self.idf = {f: math.log((1 + n) / (1 + c)) + 1 for f, c in df.items()}
        self.vecs = [self._norm({f: (1 + math.log(c)) * self.idf[f] for f, c in tf.items()}) for tf in tfs]

    @staticmethod
    def _norm(v):
        n = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {k: x / n for k, x in v.items()}

    def scores(self, text):
        tf = {}
        for f in self._features(text):
            if f in self.idf:
                tf[f] = tf.get(f, 0) + 1
        if not tf:
            return [0.0] * len(self.vecs)
        q = self._norm({f: (1 + math.log(c)) * self.idf[f] for f, c in tf.items()})
        return [sum(w * d.get(f, 0.0) for f, w in q.items()) for d in self.vecs]


class SemanticRetriever:
    """Sentence embeddings (sentence-transformers) on CPU; document vectors cached on disk."""

    def __init__(self, model_name=DEFAULT_MODEL):
        self.model_name, self.model = model_name, None
        self.q_prefix, self.d_prefix = MODELS.get(model_name) or (
            ('query: ', 'passage: ') if 'e5' in model_name.lower() else ('', ''))   # fine-tuned copies keep them
        self.name = 'semantic:' + model_name.split('/')[-1]

    def load(self):
        from sentence_transformers import SentenceTransformer     # optional dependency
        self.model = SentenceTransformer(self.model_name, device='cpu')
        return self

    def fit(self, docs):
        import numpy as np
        key = hashlib.sha1(('\n'.join(docs) + self.model_name).encode()).hexdigest()[:16]
        f = CACHE_DIR / f"{self.model_name.replace('/', '__')}_{key}.npy"
        if f.exists():
            self.matrix = np.load(f)
        else:
            self.matrix = self.model.encode([self.d_prefix + d for d in docs], normalize_embeddings=True,
                                            batch_size=32, show_progress_bar=False)
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            np.save(f, self.matrix)

    def scores(self, text):
        v = self.model.encode([self.q_prefix + text], normalize_embeddings=True, show_progress_bar=False)[0]
        return (self.matrix @ v).tolist()


# ------------------------------------------------------------------ engine
def _minmax(xs):
    lo, hi = min(xs, default=0), max(xs, default=0)
    return [(x - lo) / (hi - lo) if hi > lo else 0.0 for x in xs]


class TextSearchEngine:
    """Builds the indexes for the current catalogue and scores a parsed query.

    rebuild() is cheap for the lexical retrievers; the semantic one re-encodes only when the
    product documents change (a Staff description edit), using the disk cache otherwise.
    """

    def __init__(self, model_name=DEFAULT_MODEL, load_model=True):
        self.lock = threading.Lock()
        self.signature, self.ids, self.docs, self.lexicon = None, [], [], None
        self.tagger, self.tagger_error, self._tagger_tried, self._tagger_catalogue, self._products = None, None, False, None, []
        self.keyword, self.tfidf = KeywordRetriever(), TfidfRetriever()
        self.semantic, self.semantic_error = None, None
        self._sem_ready = threading.Event()
        if load_model and model_name:
            threading.Thread(target=self._load, args=(model_name,), daemon=True).start()

    def _load(self, model_name):
        try:
            self._sem_candidate = SemanticRetriever(model_name).load()
            self._sem_ready.set()
        except Exception as e:                  # missing package, no network for the first download, ...
            self.semantic_error = f'{type(e).__name__}: {e}'[:200]

    def understand(self, raw):
        """Query -> labels. With a trained tagger (CLUTCH_TAGGER or the default bge-m3 tagger,
        best on both test sets in round 2) the encoder
        reads the labels; without one, the rule parser below is the fallback (NFR-06)."""
        if self.tagger is None and not self._tagger_tried:
            self._tagger_tried = True
            path = Path(os.environ.get('CLUTCH_TAGGER', str(ROOT / 'tests' / 'search_eval' / 'data' / 'models'
                                                         / 'tagger-bge-m3')))
            if os.environ.get('CLUTCH_AI', '1') != '0' and (path / 'vocab.json').exists():
                try:
                    from .label_model import LabelTagger
                    self.tagger = LabelTagger(path)
                except Exception as e:
                    self.tagger_error = f'{type(e).__name__}: {e}'[:200]
        if self.tagger is None:
            return QueryService.parse(raw, self.lexicon), 'rules'
        if self._tagger_catalogue is not self.signature:
            self.tagger.set_catalogue(self._products)
            self._tagger_catalogue = self.signature
        labels, spans, _ms = self.tagger.parse(raw)
        q = ParsedQuery(raw)
        t = labels.get('type')
        if t == 'SHOE':
            q.kind = 'SHOE'
        elif t:
            q.kind, q.acc_type = 'ACCESSORY', t
        if 'model' in labels:
            q.model_asked = True
            q.model = ', '.join(labels['model']) or next((txt for k, txt in spans if k == 'MODEL'), '?')
            names = set(labels['model'])
            q.model_ids = {p.product_id for p in self._products if p.name in names}
        q.brand, q.size, q.max_price = labels.get('brand'), labels.get('size'), labels.get('max_price')
        q.colours = [labels['colour']] if labels.get('colour') else []
        tagged = {w for _k, txt in spans for w in txt.split()}
        q.free_text = drop_fillers(fold(' '.join(w for w in (raw or '').split() if w not in tagged)))
        return q, 'tagger:' + self.tagger.dir.name

    def wait_for_model(self, timeout=None):
        return self._sem_ready.wait(timeout)

    def status(self):
        ready = self._sem_ready.is_set()
        return {'semantic_model': self._sem_candidate.model_name if ready else None,
                'semantic_loading': not self._sem_ready.is_set() and not self.semantic_error,
                'semantic_error': self.semantic_error, 'documents': len(self.ids),
                'label_model': self.tagger.dir.name if self.tagger else 'rules (no tagger trained)',
                'label_model_error': self.tagger_error}

    def ensure_index(self, products):
        sig = tuple((p.product_id, p.updated_at, len(p.skus)) for p in products)
        with self.lock:
            sem_pending = self._sem_ready.is_set() and self.semantic is None
            if sig == self.signature and not sem_pending:
                return
            self.ids = [p.product_id for p in products]
            self.docs = [product_document(p) for p in products]
            self.keyword.fit(self.docs)
            self.tfidf.fit(self.docs)
            self.lexicon = ModelLexicon(products)
            self._products = list(products)
            if self._sem_ready.is_set():
                cand = self._sem_candidate
                cand.fit(self.docs)
                self.semantic = cand
            self.signature = sig

    def score(self, free_text, method='hybrid', raw_query=None):
        """Returns ({product_id: score}, engine name actually used).

        Lexical retrievers get the folded free text; the embedding model gets the original query
        with its diacritics ("êm" and "em" mean different things to it)."""
        if not free_text:
            return {pid: 0.0 for pid in self.ids}, 'filters-only'
        if method in ('semantic', 'hybrid') and not self.semantic:
            method = 'tfidf'                    # graceful fallback while the model loads or if it failed
        if method == 'keyword':
            s, name = self.keyword.scores(free_text), 'keyword'
        elif method == 'tfidf':
            s, name = [x if x > LEX_FLOOR else 0.0 for x in self.tfidf.scores(free_text)], 'tfidf'
        else:
            raw = self.semantic.scores(raw_query or free_text)
            lex_raw = self.tfidf.scores(free_text)
            floor = SEM_FLOOR.get(self.semantic.model_name, -1.0)   # uncalibrated model: no cut
            related = [r >= floor or l > LEX_FLOOR for r, l in zip(raw, lex_raw)]
            if method == 'semantic':
                s, name = [max(r, 1e-6) for r in raw], self.semantic.name
            else:
                sem, lex = _minmax(raw), _minmax(lex_raw)
                s = [max(W_SEM * a + W_LEX * b, 1e-6) for a, b in zip(sem, lex)]
                name = 'hybrid(' + self.semantic.name + ' + tfidf)'
            s = [x if ok else 0.0 for x, ok in zip(s, related)]
        return dict(zip(self.ids, s)), name


def attribute_bonus(p, q):
    """Soft matches that should lift, not exclude: colour, court and brand-less signature words."""
    bonus = 0.0
    if q.colours:
        have = colour_tokens(s.color for s in p.skus)
        bonus += W_ATTR * sum(c in have for c in q.colours) / len(q.colours)
    if q.court and getattr(p, 'court_type', None) in (q.court, 'BOTH'):
        bonus += W_ATTR / 2
    return bonus


def timed(fn, *args):
    t = time.perf_counter()
    out = fn(*args)
    return out, (time.perf_counter() - t) * 1000
