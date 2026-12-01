"""A small supervised model that routes a question to the right part of a paper.

TF-IDF word and character n-grams feed a logistic-regression classifier trained on the
labelled examples below. It trains in milliseconds when first used.
"""

from functools import lru_cache

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, make_pipeline

EXAMPLES: dict[str, list[str]] = {
    "summary": [
        "give me a summary",
        "summarize this paper",
        "what is this paper about",
        "overview of the paper",
        "tl;dr",
        "main idea of the paper",
        "brief summary please",
        "what does the paper say",
        "explain the paper in a few sentences",
        "abstract summary",
        "describe the paper",
        "key takeaways",
    ],
    "contribution": [
        "what are the main contributions",
        "what is novel in this work",
        "what do the authors propose",
        "what is new compared to prior work",
        "key contributions of the paper",
        "what problem does this paper solve",
        "what is the proposed method",
        "the novelty of the approach",
        "why is this work important",
        "what gap does the paper address",
    ],
    "datasets": [
        "which datasets did the authors use",
        "what dataset is used for training",
        "what data was used",
        "which benchmark do they evaluate on",
        "training and test data",
        "how many samples are in the dataset",
        "dataset split used",
        "was KITTI used",
        "data collection details",
        "which datasets are used for evaluation",
    ],
    "architecture": [
        "what is the architecture",
        "describe the model architecture",
        "what backbone is used",
        "network structure",
        "how many layers does the model have",
        "encoder and decoder design",
        "what are the components of the model",
        "which modules does the network contain",
        "how does the fusion module work",
        "what is the detection head",
    ],
    "hyperparameters": [
        "what learning rate did they use",
        "batch size",
        "which optimizer was used",
        "weight decay value",
        "hyperparameters of the model",
        "what is the dropout rate",
        "learning rate schedule",
        "momentum and optimizer settings",
        "number of epochs",
        "what values were the hyperparameters set to",
    ],
    "training": [
        "how was the model trained",
        "training details",
        "what hardware was used for training",
        "how long did training take",
        "which GPUs were used",
        "training procedure",
        "implementation details",
        "which framework was used",
        "is the code available",
        "loss function used during training",
    ],
    "evaluation": [
        "what metrics are used",
        "how is the model evaluated",
        "what are the results",
        "how well does it perform",
        "what accuracy does it achieve",
        "evaluation protocol",
        "comparison with baselines",
        "what is the mAP",
        "does it outperform the state of the art",
        "quantitative results",
    ],
    "limitations": [
        "what are the limitations",
        "where does the method fail",
        "weaknesses of the approach",
        "future work",
        "what are the open problems",
        "drawbacks of the method",
        "failure cases",
        "what could be improved",
        "challenges that remain",
        "threats to validity",
    ],
    "definition": [
        "what is a voxel",
        "define bird's eye view",
        "what does BEV mean",
        "what is meant by fusion",
        "explain the term pillar",
        "what is an extended kalman filter",
        "meaning of IoU",
        "what does the acronym stand for",
        "definition of point cloud",
        "what is a transformer",
    ],
}

# Retrieval hints per intent: extra query terms and preferred section titles.
HINTS: dict[str, tuple[set[str], tuple[str, ...]]] = {
    "summary": (set(), ("abstract", "introduction", "conclusion")),
    "contribution": (
        {"contribution", "propose", "novel", "present", "introduce"},
        ("abstract", "introduction", "contribution"),
    ),
    "datasets": (
        {"dataset", "benchmark", "train", "validation", "test", "split", "samples", "scenes"},
        ("dataset", "experiment", "setup", "data"),
    ),
    "architecture": (
        {"architecture", "backbone", "encoder", "decoder", "network", "layer", "module", "head"},
        ("method", "approach", "architecture", "network", "model"),
    ),
    "hyperparameters": (
        {"learning", "rate", "batch", "optimizer", "epochs", "weight", "decay", "momentum"},
        ("implementation", "setting", "training", "experiment"),
    ),
    "training": (
        {"train", "training", "gpu", "iterations", "implementation", "loss", "pytorch"},
        ("implementation", "training", "setting", "experiment"),
    ),
    "evaluation": (
        {"metric", "evaluate", "evaluation", "results", "performance", "outperforms", "accuracy"},
        ("result", "experiment", "evaluation", "comparison"),
    ),
    "limitations": (
        {"limitation", "fail", "future", "drawback", "challenge", "however"},
        ("conclusion", "discussion", "limitation", "future"),
    ),
    "definition": (set(), ()),
    "general": (set(), ()),
}


@lru_cache(maxsize=1)
def _model():
    texts = [text for examples in EXAMPLES.values() for text in examples]
    labels = [label for label, examples in EXAMPLES.items() for _ in examples]
    features = FeatureUnion(
        [
            ("words", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
            ("chars", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True)),
        ]
    )
    model = make_pipeline(features, LogisticRegression(C=8, max_iter=3000))
    model.fit(texts, labels)
    return model


def classify(question: str) -> tuple[str, float]:
    model = _model()
    probabilities = model.predict_proba([question])[0]
    best = probabilities.argmax()
    label, confidence = str(model.classes_[best]), float(probabilities[best])
    return (label if confidence >= 0.25 else "general"), round(confidence, 3)
