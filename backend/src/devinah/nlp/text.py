"""Tokenization, stemming, and sentence splitting tuned for scientific PDFs."""

import re
from functools import lru_cache

from nltk.stem.snowball import SnowballStemmer
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

# Words that are frequent in every paper and carry no topical signal.
PAPER_WORDS = {
    "al",
    "et",
    "fig",
    "figure",
    "figures",
    "table",
    "tables",
    "eq",
    "equation",
    "section",
    "paper",
    "papers",
    "work",
    "works",
    "propose",
    "proposed",
    "approach",
    "approaches",
    "method",
    "methods",
    "result",
    "results",
    "show",
    "shows",
    "shown",
    "use",
    "uses",
    "used",
    "using",
    "based",
    "also",
    "however",
    "respectively",
    "different",
    "high",
    "low",
    "new",
    "novel",
    "existing",
    "state",
    "art",
    "ieee",
    "conference",
    "proceedings",
    "vol",
    "pp",
    "doi",
    "arxiv",
    "preprint",
    "http",
    "https",
    "www",
    "com",
    "org",
    "university",
    "et al",
    "e g",
    "i e",
    "via",
    "etc",
    "thus",
    "order",
    "given",
    "way",
}
STOP_WORDS = frozenset(ENGLISH_STOP_WORDS | PAPER_WORDS)
# Words people put around a search that are not about the topic.
QUERY_FILLER = frozenset(
    "paper papers article articles study studies research show list find give search "
    "related regarding about topic topics publication publications me please want look".split()
)

TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)*")
_STEMMER = SnowballStemmer("english")
_ABBREVIATIONS = (
    "et al.",
    "e.g.",
    "i.e.",
    "fig.",
    "figs.",
    "eq.",
    "eqs.",
    "vs.",
    "etc.",
    "sec.",
    "ref.",
    "refs.",
    "no.",
    "approx.",
    "resp.",
    "cf.",
    "tab.",
    "dr.",
    "mr.",
    "ms.",
    "prof.",
    "st.",
)
_SENTENCE_END = re.compile(r"(?<=[.!?])[\"')\]]*\s+(?=[A-Z0-9(\[])")


@lru_cache(maxsize=200_000)
def stem(word: str) -> str:
    return _STEMMER.stem(word)


def tokenize(text: str) -> list[str]:
    """Lower-case content words; drops stop words and bare numbers."""
    return [
        token
        for token in TOKEN_RE.findall(text.casefold())
        if len(token) > 1 and token not in STOP_WORDS and not token.isdigit()
    ]


def stems(text: str) -> list[str]:
    return [stem(token) for token in tokenize(text)]


def split_sentences(text: str) -> list[str]:
    """Split on sentence punctuation without breaking 'et al.', 'Fig. 3', or decimals."""
    protected = text
    for abbreviation in _ABBREVIATIONS:
        pattern = re.compile(re.escape(abbreviation), re.IGNORECASE)
        protected = pattern.sub(lambda m: m.group(0).replace(".", "\x00"), protected)
    sentences = []
    for part in _SENTENCE_END.split(protected):
        sentence = " ".join(part.replace("\x00", ".").split())
        if sentence:
            sentences.append(sentence)
    return sentences


def clean_join(lines: list[str]) -> str:
    """Join PDF lines, repairing words hyphenated across line breaks."""
    text = ""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if text.endswith("-") and line[:1].islower() and len(text) > 1 and text[-2].isalpha():
            text = text[:-1] + line
        elif text:
            text += " " + line
        else:
            text = line
    return text


def overlap(question_stems: set[str], text: str) -> float:
    """Fraction of question stems that appear in the text."""
    if not question_stems:
        return 0.0
    return len(question_stems & set(stems(text))) / len(question_stems)
