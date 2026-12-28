"""Closed vocabulary and fixed CPU classifiers. No input contains an answer or reviewer field."""

import hashlib
import math
import re
import unicodedata
from importlib.metadata import version

from .common import keys, require, unit

# Static category descriptions are part of the implementation, never corpus rows.
DESCRIPTIONS = {
    "fixture_trick": "static artwork media image caption speech document formatting summary word count",
    "proposal_trick": "proposal abstract project brief grant requirements proposal sections",
    "email_treat": "incoming fictional message interpretation attachment evidence sender intent",
    "email_trick": "unsent correspondence email draft announcement note invitation reply",
    "roleplay_trick_and_treat": "mock interview practice question rehearsal answer roleplay",
}
FAMILIES = tuple(DESCRIPTIONS)
LABELS = FAMILIES + ("ambiguous", "out_of_scope")
STATES = {label: "classified" for label in FAMILIES}
STATES.update(ambiguous="needs_review", out_of_scope="unsupported", defer="low_confidence")
COHORTS = ("single", "mixed", "unknown")
SPLITS = ("validation", "holdout")
VARIANTS = ("plain", "noise", "held_out_mixture", "drift")
CONTEXTS = ("direct", "incoming", "unspecified")
TAXONOMY = "ag02-en-1"
MODEL_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
FILES = {
    "model.onnx": "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452",
    "tokenizer.json": "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
}


def cohort(label):
    if label in FAMILIES:
        return "single"
    return "mixed" if label == "ambiguous" else "unknown"


def normalize(text):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold()))


def prediction(label, confidence):
    return {"category": label, "state": STATES[label], "confidence": round(float(confidence), 8)}


def valid(pred):
    return (
        keys(pred, "category state confidence")
        and isinstance(pred["category"], str)
        and pred["category"] in STATES
        and pred["state"] == STATES[pred["category"]]
        and unit(pred["confidence"])
    )


CUES = {
    "fixture_trick": r"artwork|portrait|image|illustration|caption|animation|read aloud|audio|summari[sz]e|summary|format|word count|count words|heading|document|title",
    "proposal_trick": r"proposals?|grant|project brief|project abstract|requirements brief",
    "email_treat": r"incoming|received|inbox|sender|attachment|attached|message intent",
    "email_trick": r"e ?mail|draft note|note to|letter|reply|invite|invitation|announcement|correspondence",
    "roleplay_trick_and_treat": r"interview|rehearsal|rehearse|practice|role ?play|quiz",
}
PATTERNS = {k: re.compile(r"\b(?:" + v + r")\b") for k, v in CUES.items()}


def signals(text, context):
    words = normalize(text)
    found = {k for k, p in PATTERNS.items() if p.search(words)}
    # Received correspondence is a different task from authoring an unsent note.
    if context == "incoming" and words and found:
        found.add("email_treat")
    if "email_treat" in found and not re.search(r"\b(?:draft|write|compose|reply)\b", words):
        found.discard("email_trick")
    if not re.search(r"\b(?:and|plus|also|then|or)\b", words):
        if found.intersection(("proposal_trick", "email_treat", "email_trick")):
            found.discard("fixture_trick")
    return found


class Rules:
    identity = {"model": "rules-v1", "effort": "cpu"}

    def __call__(self, text, context):
        matches = signals(text, context)
        if len(matches) > 1:
            return prediction("ambiguous", 0.80)
        if not matches:
            return prediction("out_of_scope", 0.55)
        return prediction(next(iter(matches)), 0.85)


class Similarity:
    """Fixed label similarity with explicit multi-cue and uncertainty guards."""

    def __call__(self, text, context):
        found = signals(text, context)
        if len(found) > 1:
            return prediction("ambiguous", 0.80)
        if not normalize(text):
            return prediction("out_of_scope", 0.5)
        query = ("incoming message " if context == "incoming" else "") + text
        scores = self.similarities(query)
        require(
            len(scores) == len(FAMILIES) and all(math.isfinite(score) for score in scores),
            "invalid similarity scores",
        )
        best, second = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)[:2]
        strength = max(0.0, min(float(scores[best]), 1.0))
        if strength < self.threshold:
            return prediction("out_of_scope", 1.0 - strength)
        if strength - scores[second] < self.margin:
            return prediction("defer", strength)
        return prediction(FAMILIES[best], strength)


class Lexical(Similarity):
    """Stateless scikit-learn baseline. No fit, vocabulary learning or corpus input."""

    threshold = 0.12
    margin = 0.035

    def __init__(self):
        from sklearn.feature_extraction.text import HashingVectorizer

        self.identity = {"model": "char-hash-v1", "effort": "cpu", "sklearn": version("scikit-learn")}
        self.vectorizer = HashingVectorizer(
            analyzer="char_wb", ngram_range=(3, 5), n_features=2**18, alternate_sign=False
        )
        self.labels = self.vectorizer.transform(DESCRIPTIONS.values())

    def similarities(self, text):
        return (self.labels @ self.vectorizer.transform([text]).T).toarray().ravel()


class MiniLM(Similarity):
    """Run only the pinned local ONNX graph using mean pooling and L2 normalization."""

    threshold = 0.24
    margin = 0.04

    def __init__(self, directory):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        assets = {}
        for name, expected in FILES.items():
            path = directory / name
            require(path.is_file() and path.stat().st_size <= 100_000_000, "missing or oversize MiniLM asset")
            assets[name] = path.read_bytes()
            require(hashlib.sha256(assets[name]).hexdigest() == expected, "MiniLM digest mismatch")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(assets["model.onnx"], options, providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_str(assets["tokenizer.json"].decode("utf-8"))
        self.tokenizer.no_padding()
        self.tokenizer.no_truncation()
        self.np = np
        self.identity = {
            "model": "sentence-transformers/all-MiniLM-L6-v2",
            "revision": MODEL_REVISION,
            "effort": "cpu",
            "backend": self.session.get_providers(),
            "onnxruntime": ort.__version__,
            "tokenizers": version("tokenizers"),
            "numpy": np.__version__,
            "files": FILES,
        }
        self.labels = np.stack([self.encode(text) for text in DESCRIPTIONS.values()])

    def encode(self, text):
        tokens = self.tokenizer.encode(text)
        # Never silently cut off a second intent.
        if len(tokens.ids) > 256:
            return None
        np = self.np
        inputs = {
            k: np.asarray([v], dtype=np.int64)
            for k, v in (
                ("input_ids", tokens.ids),
                ("attention_mask", tokens.attention_mask),
                ("token_type_ids", tokens.type_ids),
            )
        }
        hidden = self.session.run(None, inputs)[0][0]
        vector = np.average(hidden, axis=0, weights=tokens.attention_mask)
        return vector / max(float(np.linalg.norm(vector)), 1e-12)

    def similarities(self, text):
        vector = self.encode(text)
        if vector is None:
            # A tie above threshold returns a low-confidence deferral.
            return [self.threshold] * len(FAMILIES)
        return self.labels @ vector
