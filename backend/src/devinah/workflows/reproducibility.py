"""Reproducibility audit: find what you need to re-run a paper, and say how sure we are.

Extraction is rule-based (regular expressions plus spaCy PhraseMatcher gazetteers), so it
runs without a language model and every value points to the sentence it came from.

Status labels:
  verified       the paper states it (and every statement agrees)
  ambiguous      only vague wording ("standard settings", "following [12]"), or several
                 values given together (e.g. per dataset) so it is unclear which applies
  contradictory  different values for the same setting in different places
  not_found      nothing in the extracted text
"""

import re
import uuid
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from devinah.nlp.text import split_sentences

NUMBER = (
    r"(?:10\s*\^?\s*[-−–]\s*\d+"
    r"|\d+(?:\.\d+)?\s*(?:[×x\*·∗⋅]\s*10\s*\^?\s*[-−–]?\s*\d+|[eE]\s*[-−–]?\s*\d+)?)"
)
_SKIP_SECTIONS = re.compile(r"related work|background|literature|prior work|survey of", re.I)
_VAGUE = re.compile(
    r"\b(?:follow(?:ing|s|ed)?|same as|as in|similar to|default|standard|official "
    r"(?:settings?|implementation|code)|tuned|grid search|empirically|varied|unless otherwise|"
    r"chosen|selected)\b",
    re.I,
)
_USE_VERBS = re.compile(
    r"\b(?:train|evaluat|experiment|conduct|test|use|benchmark|validat|report|perform)\w*|"
    r"\bresults? on\b",
    re.I,
)
_SCHEDULE_WORDS = re.compile(r"decay|drop|reduc|divid|multipl|warm|schedul|every|after|halv", re.I)
# "0.002 for KITTI and 0.001 for nuScenes": further values for the same setting.
_MORE_VALUES = re.compile(
    rf"(?:\band\b|\bor\b|,)\s+(?P<v>{NUMBER})(?=\s*(?:for|on|in|when|with|,|;|\.|respectively|$))",
    re.I,
)
_LISTABLE = {"learning_rate", "batch_size", "weight_decay"}


@dataclass(frozen=True)
class Field:
    key: str
    category: str
    label: str
    kind: str  # "value": one comparable setting; "list": several items; "text": a description
    cue: str
    default: str


FIELDS = [
    Field(
        "datasets",
        "Datasets",
        "Datasets",
        "list",
        r"data\s?sets?|benchmarks?",
        "Use the dataset named by the task; record the version and download date.",
    ),
    Field(
        "data_splits",
        "Datasets",
        "Train / validation / test split",
        "text",
        r"\b(?:split|training set|validation set|test set|val set|train set|subset)\b",
        "Use the dataset's official train/val/test split and report it.",
    ),
    Field(
        "architecture",
        "Model architecture",
        "Overall architecture",
        "text",
        r"\b(?:consists? of|composed of|comprises|architecture|we design|network)\b",
        "Reconstruct from the method section and figures; note every guess.",
    ),
    Field(
        "backbone",
        "Model architecture",
        "Backbone / encoder",
        "list",
        r"backbone|encoder|feature extractor|pre-?trained|built (?:up)?on",
        "Use the backbone of the closest public baseline; mark it as assumed.",
    ),
    Field(
        "parameters",
        "Model architecture",
        "Model size",
        "list",
        r"param(?:eter)?s\b",
        "Count parameters of your reimplementation and compare.",
    ),
    Field(
        "input",
        "Preprocessing",
        "Input representation / resolution",
        "list",
        r"voxel size|grid size|pillar size|resolution|image size|input size|range|resized?|crop",
        "Use the dataset's native resolution and the baseline's voxel/grid settings.",
    ),
    Field(
        "augmentation",
        "Preprocessing",
        "Data augmentation",
        "list",
        r"augment|flip|rotation|scaling|jitter|mix-?up|cut-?out|mosaic|gt[- ]?sampl",
        "None assumed. Add only augmentations the paper mentions.",
    ),
    Field(
        "preprocessing",
        "Preprocessing",
        "Normalization / filtering",
        "text",
        r"normali[sz]|standardi[sz]|downsampl|voxeli[sz]|filter(?:ed|ing)?\b|"
        r"remov(?:e|ed|ing) (?:points|outliers|ground)|undistort|synchroni[sz]|preprocess",
        "Images: per-channel mean/std normalization. Point clouds: crop to the eval range.",
    ),
    Field(
        "optimizer",
        "Hyperparameters",
        "Optimizer",
        "value",
        r"optimi[sz]|\bSGD\b|\bAdam|gradient descent|momentum|RMS[Pp]rop|Ada[Gg]rad|Adadelta|"
        r"\bLAMB\b|\bLARS\b",
        "AdamW (β1 = 0.9, β2 = 0.999).",
    ),
    Field(
        "learning_rate",
        "Hyperparameters",
        "Learning rate",
        "value",
        r"learning[\s-]+rates?|\blr\b",
        "1e-3 for Adam/AdamW, 1e-2 for SGD; tune on validation.",
    ),
    Field(
        "lr_schedule",
        "Hyperparameters",
        "Learning-rate schedule",
        "list",
        r"cosine|one-?cycle|step|decay|warm-?up|schedul|annealing|poly",
        "Cosine decay with a short linear warm-up.",
    ),
    Field(
        "batch_size",
        "Hyperparameters",
        "Batch size",
        "value",
        r"batch|mini-?batch",
        "Largest that fits in GPU memory; scale the learning rate linearly.",
    ),
    Field(
        "weight_decay",
        "Hyperparameters",
        "Weight decay",
        "value",
        r"weight[\s-]+decay|l2 regulari[sz]",
        "1e-2 for AdamW, 1e-4 for SGD.",
    ),
    Field(
        "epochs",
        "Training configuration",
        "Training length",
        "value",
        r"epochs?|iterations|iters\b|steps",
        "Train until the validation metric plateaus; record the count.",
    ),
    Field(
        "hardware",
        "Training configuration",
        "Hardware",
        "list",
        r"GPU|NVIDIA|TPU|V100|A100|H100|RTX|GTX|Titan|Jetson",
        "Record GPU model, count, and memory.",
    ),
    Field(
        "framework",
        "Training configuration",
        "Framework / codebase",
        "list",
        r"PyTorch|TensorFlow|JAX|Caffe|MXNet|Paddle|Keras|MMDetection|mmdet|OpenPCDet|Detectron|ROS|MATLAB",
        "Record framework, CUDA, and library versions.",
    ),
    Field(
        "seed",
        "Training configuration",
        "Random seed / repeated runs",
        "value",
        r"\bseeds?\b|\bruns\b|\btrials\b",
        "Fix seeds (e.g. 0, 1, 2); report mean ± std over 3 runs.",
    ),
    Field(
        "code",
        "Training configuration",
        "Code release",
        "list",
        r"github|gitlab|code|open-?source",
        "Search for an official repository; otherwise reimplement.",
    ),
    Field(
        "metrics",
        "Evaluation protocol",
        "Metrics",
        "list",
        r"metric|evaluat|AP|IoU|NDS|ADE|FDE|RMSE|MOTA|accuracy|precision|recall|F1|error",
        "Use the benchmark's official evaluation toolkit and metrics.",
    ),
    Field(
        "protocol",
        "Evaluation protocol",
        "Evaluation split / thresholds",
        "list",
        r"val(?:idation)? set|test set|test split|val split|server|IoU threshold|difficult|"
        r"moderate|leaderboard",
        "Evaluate on the official validation split with the benchmark's thresholds.",
    ),
    Field(
        "baselines",
        "Evaluation protocol",
        "Baselines compared",
        "list",
        r"compar\w+ (?:with|against|to)|baselines?|state-of-the-art|outperform",
        "Compare with the strongest public baseline on the same split.",
    ),
]
FIELD_BY_KEY = {field.key: field for field in FIELDS}

DATASETS_NOCASE = [
    "KITTI",
    "KITTI-360",
    "SemanticKITTI",
    "nuScenes",
    "nuImages",
    "nuPlan",
    "Waymo Open Dataset",
    "Waymo Open Motion Dataset",
    "Waymo",
    "Argoverse",
    "Argoverse 2",
    "Lyft Level 5",
    "ApolloScape",
    "Cityscapes",
    "MS COCO",
    "COCO",
    "ImageNet",
    "PASCAL VOC",
    "ScanNet",
    "SUN RGB-D",
    "ModelNet40",
    "ShapeNet",
    "S3DIS",
    "DAIR-V2X",
    "V2X-Sim",
    "OPV2V",
    "V2XSet",
    "V2X-Real",
    "V2X-Radar",
    "CARLA",
    "NGSIM",
    "highD",
    "INTERACTION",
    "Oxford RobotCar",
    "Boreas",
    "RadarScenes",
    "View-of-Delft",
    "K-Radar",
    "TruckScenes",
    "Occ3D",
    "A2D2",
    "PandaSet",
    "Astyx",
    "CRUW",
    "Stanford Drone Dataset",
    "TrajNet",
    "BDD100K",
    "Mapillary",
    "DSEC",
    "MVSEC",
    "UrbanNav",
    "EuRoC",
    "NCLT",
    "MulRan",
    "CityPersons",
    "Caltech Pedestrian",
    "Seeing Through Fog",
    "RADIATE",
    "SemanticPOSS",
    "Toronto-3D",
    "DeepAccident",
    "Newer College",
    "Ford Campus",
    "Udacity",
    "ONCE",
]
DATASETS_CASE = ["ETH", "UCY", "SDD", "NBA", "H3D", "VoD", "TUM", "CADC", "MOT17", "MOT16", "DENSE"]
METRICS_CASE = [
    "mAP",
    "AP",
    "AP3D",
    "APBEV",
    "AP_BEV",
    "AP50",
    "AP70",
    "AOS",
    "NDS",
    "mATE",
    "mASE",
    "mAOE",
    "mAVE",
    "mAAE",
    "IoU",
    "mIoU",
    "AMOTA",
    "AMOTP",
    "MOTA",
    "MOTP",
    "HOTA",
    "IDF1",
    "ADE",
    "FDE",
    "minADE",
    "minFDE",
    "RMSE",
    "MAE",
    "ATE",
    "RPE",
    "F1",
    "FPS",
    "mAPH",
]
METRICS_NOCASE = [
    "average precision",
    "mean average precision",
    "miss rate",
    "precision",
    "recall",
    "accuracy",
    "latency",
    "inference time",
    "runtime",
    "root mean square error",
    "absolute trajectory error",
    "relative pose error",
    "intersection over union",
    "translation error",
    "rotation error",
]
_NOT_BASELINES = set(
    DATASETS_CASE
    + DATASETS_NOCASE
    + METRICS_CASE
    + "BEV LiDAR LIDAR RGB RGB-D GPU CPU CNN CNNs 3D 2D SOTA V2X V2V V2I IMU GPS GNSS ROI RoI "
    "FOV MLP MLPs FPN NMS SLAM INS EKF UKF ROS API URL DNN DNNs RNN LSTM GRU ReLU IEEE CVPR "
    "ICCV ECCV NeurIPS ICRA IROS TABLE Table Fig AI ML AV AVs ADAS HD SAE MACs FLOPs GFLOPs "
    "TFLOPs".split()
)

_PATTERNS: dict[str, list[re.Pattern]] = {
    "learning_rate": [
        re.compile(
            rf"(?:learning[\s-]+rates?|\blr\b)(?:\s*\([^)]*\))?(?P<f>[^.;\d]{{0,40}}?)(?P<v>{NUMBER})",
            re.I,
        )
    ],
    "batch_size": [
        re.compile(r"batch[\s-]+sizes?(?:\s*\([^)]*\))?[^.;\d]{0,25}?(?P<v>\d{1,5})\b", re.I),
        re.compile(r"(?:mini-?batch(?:es)?|batches)\s+of\s+(?:size\s+)?(?P<v>\d{1,5})\b", re.I),
    ],
    "weight_decay": [
        re.compile(
            rf"(?:weight[\s-]+decay|l2 regulari[sz]ation)(?:\s*\([^)]*\))?"
            rf"[^.;\d]{{0,25}}?(?P<v>{NUMBER})",
            re.I,
        )
    ],
    "epochs": [
        re.compile(r"(?P<v>\d{1,4}\s+(?:training\s+)?epochs?)\b", re.I),
        re.compile(
            r"(?P<v>\d+(?:\.\d+)?\s?[kKM]?\s+(?:training\s+)?(?:iterations|iters|steps))\b", re.I
        ),
    ],
    "optimizer": [
        re.compile(
            r"\b(?P<v>AdamW|Adam\s?W|Adam|SGD|stochastic gradient descent|RMS[Pp]rop|Ada[Gg]rad|"
            r"Adadelta|LAMB|LARS)\b"
        )
    ],
    "seed": [
        re.compile(r"\bseeds?\b[^.;\d]{0,20}(?P<v>\d+)\b", re.I),
        re.compile(r"(?P<v>\d+)\s+(?:independent\s+|random\s+)?(?:runs|trials)\b", re.I),
    ],
    "lr_schedule": [
        re.compile(
            r"(?P<v>cosine(?:\s+annealing|\s+decay|\s+schedule)?|one-?cycle|step(?:\s+decay|\s+schedule)|"
            r"exponential(?:ly)?\s+decay\w*|poly(?:nomial)?\s+(?:decay|schedule)|"
            r"linear(?:ly)?\s+(?:warm-?up|decay\w*)|warm-?up(?:\s+(?:for|of)\s+\d+\s*\w+)?|"
            r"(?:decay(?:ed|s)?|reduced?|divided|multiplied|dropped)"
            r"(?:\s+the\s+learning\s+rate)?\s+by\s+(?:a\s+factor\s+of\s+)?"
            r"[\d.]+(?:\s+(?:at|every|after)\s+[^.;,]{1,30})?)",
            re.I,
        )
    ],
    "hardware": [
        re.compile(
            r"(?P<v>(?:\d+\s*(?:×|x)?\s*)?(?:NVIDIA\s+)?(?:Tesla\s+|GeForce\s+|Quadro\s+)?"
            r"(?:RTX\s?|GTX\s?)?(?:V100|A100|H100|H800|A800|P100|K80|T4|A6000|A5000|A40|L40S?|"
            r"3090(?:\s?[Tt][Ii])?|4090|2080(?:\s?[Tt][Ii])?|1080(?:\s?[Tt][Ii])?|"
            r"Titan\s?(?:Xp|X|V|RTX)|TPU\s?v?\d?|"
            r"Jetson\s+[A-Z][\w]*(?:\s+[A-Z][\w]*)?)(?:\s*GPUs?)?)"
        )
    ],
    "framework": [
        re.compile(
            r"\b(?P<v>PyTorch|TensorFlow|JAX|Caffe2?|MXNet|PaddlePaddle|Keras|MMDetection3D|"
            r"MMDetection|mmdet3d|OpenPCDet|Detectron2|ROS\s?2?|MATLAB)\b"
        )
    ],
    "code": [re.compile(r"(?P<v>(?:https?://)?(?:www\.)?(?:github|gitlab)\.com/[\w\-./]+)", re.I)],
    "parameters": [
        re.compile(
            r"(?P<v>\d+(?:\.\d+)?\s?(?:M|million|B|billion|K))\s+(?:trainable\s+|learnable\s+)?(?:parameters|params)\b"
        )
    ],
    "input": [
        re.compile(
            r"(?P<k>voxel size|grid size|pillar size|resolution|image size|input size|"
            r"point cloud range|detection range|resized? to|cropped to)[^.;\d\[(-]{0,15}"
            r"(?P<v>[\[(]?-?[\d.]+\s*(?:m|cm|px|pixels)?\s*(?:[×x,]\s*-?[\d.]+\s*(?:m|cm|px|pixels)?\s*){1,5}[\])]?)",
            re.I,
        )
    ],
    "augmentation": [
        re.compile(
            r"(?P<v>random(?:ly)?\s+(?:horizontal\s+|vertical\s+)?(?:flip\w*|rotat\w*|scal\w*|crop\w*|"
            r"translat\w*|jitter\w*|drop\w*)|horizontal flip\w*|color jitter\w*|mix-?up|cut-?out|"
            r"cutmix|mosaic|gt[- ]?(?:sampling|aug\w*|paste)|ground[- ]truth (?:sampling|database)|"
            r"copy-?paste|global (?:rotation|scaling|translation)\w*)",
            re.I,
        )
    ],
    "protocol": [
        re.compile(
            r"(?P<v>(?:official\s+)?(?:val(?:idation)?|test(?:ing)?)\s+(?:split|set|server|benchmark)"
            r"(?:\s+of\s+[A-Z][\w\-]+)?)",
            re.I,
        ),
        re.compile(
            r"(?P<v>IoU thresholds?\s+(?:of\s+)?[\d.]+(?:\s*(?:,|and|/|for)\s*[\d.]+)*)", re.I
        ),
        re.compile(r"(?P<v>(?:easy|moderate|hard)\s+(?:difficulty|level|setting)s?)", re.I),
    ],
}


def to_number(text: str) -> float | None:
    cleaned = re.sub(r"\s+", "", text.replace("−", "-").replace("–", "-")).replace("^", "")
    if match := re.fullmatch(r"10-(\d+)", cleaned):
        return 10 ** -int(match.group(1))
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(?:[×x\*·∗⋅]10(-?\d+)|[eE](-?\d+))?", cleaned)
    if not match:
        return None
    base = float(match.group(1))
    exponent = match.group(2) or match.group(3)
    return base * 10 ** int(exponent) if exponent else base


def _format_number(value: float) -> str:
    return f"{value:g}"


def _normalize(key: str, raw: str) -> str | None:
    raw = " ".join(raw.split())
    if key in {"learning_rate", "weight_decay"}:
        number = to_number(raw)
        return _format_number(number) if number is not None and 0 < number < 10 else None
    if key == "batch_size":
        return raw if raw.isdigit() and 0 < int(raw) <= 8192 else None
    if key == "epochs":
        number, unit = re.match(r"([\d.]+\s?[kKM]?)\s+(?:training\s+)?(\w+)", raw).groups()
        unit = "epochs" if unit.lower().startswith("epoch") else "iterations"
        return f"{number.replace(' ', '')} {unit}"
    if key == "optimizer":
        lowered = raw.casefold().replace(" ", "")
        mapping = {
            "stochasticgradientdescent": "SGD",
            "sgd": "SGD",
            "adamw": "AdamW",
            "adam": "Adam",
        }
        return mapping.get(lowered, raw)
    if key == "code":
        return raw.rstrip(".,)")
    if key in {"hardware", "framework", "augmentation", "lr_schedule", "protocol", "input"}:
        return raw.strip(" ,")
    return raw


@lru_cache(maxsize=1)
def _matchers():
    import spacy
    from spacy.matcher import PhraseMatcher

    nlp = spacy.blank("en")
    nocase = PhraseMatcher(nlp.vocab, attr="LOWER")
    case = PhraseMatcher(nlp.vocab, attr="ORTH")
    nocase.add("dataset", [nlp.make_doc(name) for name in DATASETS_NOCASE])
    case.add("dataset", [nlp.make_doc(name) for name in DATASETS_CASE])
    case.add("metric", [nlp.make_doc(name) for name in METRICS_CASE])
    nocase.add("metric", [nlp.make_doc(name) for name in METRICS_NOCASE])
    return nlp, nocase, case


def _gazetteer(sentence: str) -> dict[str, list[str]]:
    nlp, nocase, case = _matchers()
    document = nlp.make_doc(sentence)
    found: dict[str, list[str]] = {"dataset": [], "metric": []}
    spans = []
    for matcher in (nocase, case):
        for match_id, start, end in matcher(document):
            spans.append((nlp.vocab.strings[match_id], start, end))
    # Prefer the longest match: "Waymo Open Dataset" over "Waymo".
    spans.sort(key=lambda item: (item[1], -(item[2] - item[1])))
    last_end = -1
    for label, start, end in spans:
        if start < last_end:
            continue
        text = document[start:end].text
        canonical = next(
            (
                name
                for name in DATASETS_NOCASE + METRICS_NOCASE
                if name.casefold() == text.casefold()
            ),
            text,
        )
        found[label].append(canonical)
        last_end = end
    return found


def _sentences(document: dict) -> list[dict]:
    items = []
    for chunk in document["chunks"]:
        if _SKIP_SECTIONS.search(chunk["section"] or ""):
            continue
        for sentence in split_sentences(chunk["text"]):
            if 4 <= len(sentence.split()) <= 90:
                items.append({"text": sentence, "page": chunk["page"], "section": chunk["section"]})
    for caption in document.get("captions", []):
        items.append({"text": caption["text"], "page": caption["page"], "section": "Caption"})
    return items


def _mentions(document: dict) -> dict[str, list[dict]]:
    mentions: dict[str, list[dict]] = {field.key: [] for field in FIELDS}
    # The paper's own method name is not a baseline.
    own_names = {
        part.casefold()
        for word in document["title"].split()
        for part in [word.strip(":,"), *word.strip(":,").split("-")]
    }
    cues = {
        field.key: re.compile(field.cue, re.I if field.key != "metrics" else 0) for field in FIELDS
    }
    for item in _sentences(document):
        sentence = item["text"]
        snippet = sentence[:320]

        def add(
            key: str,
            value: str | None,
            explicit: bool,
            sentence_id: int,
            item: dict = item,
            snippet: str = snippet,
        ) -> None:
            mentions[key].append(
                {
                    "value": value,
                    "explicit": explicit,
                    "page": item["page"],
                    "section": item["section"],
                    "text": snippet,
                    "sentence": sentence_id,
                }
            )

        sentence_id = id(item)
        gazetteer = (
            _gazetteer(sentence) if re.search(r"[A-Z]{2}|data|metric|precision", sentence) else {}
        )
        for name in dict.fromkeys(gazetteer.get("dataset", [])):
            add("datasets", name, bool(_USE_VERBS.search(sentence)), sentence_id)
        if cues["metrics"].search(sentence) or re.search(r"evaluat|metric", sentence, re.I):
            for name in dict.fromkeys(gazetteer.get("metric", [])):
                explicit = bool(
                    re.search(r"evaluat|metric|report|measure|achiev|result", sentence, re.I)
                )
                add("metrics", name, explicit, sentence_id)

        for key, patterns in _PATTERNS.items():
            if not cues[key].search(sentence):
                continue
            for pattern in patterns:
                for match in pattern.finditer(sentence):
                    if key == "learning_rate":
                        before = sentence[max(0, match.start() - 20) : match.start()]
                        # "decay the learning rate by 0.8" describes the schedule.
                        if _SCHEDULE_WORDS.search(match.group("f") or "") or _SCHEDULE_WORDS.search(
                            before
                        ):
                            continue
                    if key == "epochs":
                        before = sentence[max(0, match.start() - 12) : match.start()].casefold()
                        if re.search(r"(every|after|at|first|last|each|per|for the)\s*$", before):
                            continue
                    if key == "optimizer" and match.group("v").startswith("Adam"):
                        if not re.search(
                            r"optimi|learning rate|β|beta|momentum|train", sentence, re.I
                        ):
                            continue
                    value = _normalize(key, match.group("v"))
                    if value:
                        add(key, value, True, sentence_id)
                    if key in _LISTABLE:
                        tail = sentence[match.end() : match.end() + 80]
                        for more in _MORE_VALUES.finditer(tail):
                            if extra := _normalize(key, more.group("v")):
                                add(key, extra, True, sentence_id)
            field = FIELD_BY_KEY[key]
            if (
                not any(m["sentence"] == sentence_id for m in mentions[key])
                and field.kind == "value"
            ):
                if _VAGUE.search(sentence):
                    add(key, None, False, sentence_id)

        if cues["backbone"].search(sentence):
            for name in re.findall(
                r"\b(ResNet-?\d{2,3}|ResNeXt-?\d+\w*|VGG-?\d+|EfficientNet-?B\d|Swin-?[TSBL]\b|"
                r"Swin Transformer|ViT-?[SBLH](?:/\d+)?|DLA-?\d+|PointNet\+\+|PointNet|VoxelNet|"
                r"SECOND|DGCNN|U-?Net|DarkNet-?\d+|CSPDarknet\d*|MobileNet-?V?\d?|HRNet\w*|"
                r"ConvNeXt\w*|VoVNet-?\d*|PointPillars|CenterPoint|BERT|LSTM|GRU)\b",
                sentence,
            ):
                if name.casefold() not in own_names:
                    add("backbone", name, True, sentence_id)
        if (
            cues["code"].search(sentence)
            and not mentions["code"]
            and re.search(
                r"code (?:is|will be|has been|are) (?:made )?(?:publicly )?"
                r"(?:available|released)|open-?source",
                sentence,
                re.I,
            )
            and not re.search(r"github|gitlab", sentence, re.I)
        ):
            add("code", None, False, sentence_id)
        if (
            re.search(r"augment", sentence, re.I)
            and not any(m["sentence"] == sentence_id for m in mentions["augmentation"])
            and _VAGUE.search(sentence)
        ):
            add("augmentation", None, False, sentence_id)
        if cues["preprocessing"].search(sentence) and len(sentence.split()) <= 45:
            add("preprocessing", sentence[:200], True, sentence_id)
        if cues["data_splits"].search(sentence) and re.search(
            r"\d[\d,]*\s+(?:training|train|validation|val|test|testing)?\s*(?:samples|images|frames|"
            r"scenes|sequences|scans|sweeps|clips|logs|scenarios)|official|split into",
            sentence,
            re.I,
        ):
            add("data_splits", sentence[:200], True, sentence_id)
        if (
            cues["architecture"].search(sentence)
            and re.search(
                r"method|approach|architecture|network|model|framework|overview|proposed",
                item["section"] or "",
                re.I,
            )
            and 10 <= len(sentence.split()) <= 50
        ):
            add("architecture", sentence[:240], True, sentence_id)
        if cues["baselines"].search(sentence):
            for name in re.findall(
                r"\b([A-Z][A-Za-z0-9]*(?:[-+][A-Za-z0-9]+)*(?:\+\+)?)\b", sentence
            ):
                if (
                    name not in _NOT_BASELINES
                    and name.casefold() not in own_names
                    and not name.casefold().endswith("-only")
                    and len(name) >= 3
                    and (sum(c.isupper() for c in name) >= 2 or any(c.isdigit() for c in name[1:]))
                    and not name.isdigit()
                ):
                    add("baselines", name, True, sentence_id)
    return mentions


def _status(field: Field, found: list[dict]) -> tuple[str, str | None, list[str], str]:
    explicit = [m for m in found if m["explicit"] and m["value"]]
    vague = [m for m in found if not m["explicit"]]
    if not explicit:
        if vague:
            return "ambiguous", None, [], "Mentioned only in vague terms; no concrete value stated."
        return "not_found", None, [], ""
    counts = Counter(m["value"] for m in explicit)
    values = [value for value, _ in counts.most_common()]
    if field.kind != "value":
        limit = 2 if field.kind == "text" else 10
        return "verified", "; ".join(values[:limit]), values[:limit], ""
    if len(values) == 1:
        return "verified", values[0], values, ""
    by_sentence: dict[int, set[str]] = {}
    for mention in explicit:
        by_sentence.setdefault(mention["sentence"], set()).add(mention["value"])
    # A sentence stating exactly one value is a direct claim; sentences listing several
    # values are usually comparisons ("Adam vs SGD") or per-dataset settings.
    solo_values = list(
        dict.fromkeys(next(iter(group)) for group in by_sentence.values() if len(group) == 1)
    )
    if len(solo_values) == 1:
        others = [v for v in values if v != solo_values[0]]
        note = f"Also mentioned alongside other values: {', '.join(others)}." if others else ""
        return "verified", solo_values[0], [solo_values[0]], note
    if not solo_values:
        note = "Several values are stated together (for example per dataset or training stage)."
        return "ambiguous", ", ".join(values), values, note
    places = []
    for value in solo_values[:4]:
        pages = sorted({m["page"] for m in explicit if m["value"] == value})
        places.append(f"{value} (p. {', '.join(map(str, pages))})")
    note = "Different values appear in different places: " + "; ".join(places) + "."
    return "contradictory", solo_values[0], solo_values, note


def audit(document: dict) -> dict:
    mentions = _mentions(document)
    survey = bool(re.search(r"\b(survey|review|overview)\b", document["title"], re.I))
    fields = []
    for field in FIELDS:
        found = mentions[field.key]
        status, value, values, note = _status(field, found)
        if field.key in {"metrics", "datasets", "baselines"} and status == "verified":
            # Ignore one-off mentions when the paper repeats the main ones.
            counts = Counter(m["value"] for m in found if m["explicit"] and m["value"])
            if counts and counts.most_common(1)[0][1] >= 3:
                values = [v for v, c in counts.most_common() if c >= 2][:10] or values
                value = "; ".join(values)
        evidence_pool = [m for m in found if m["value"] in values] if values else found
        evidence = []
        seen = set()
        for mention in evidence_pool:
            if mention["text"] in seen:
                continue
            seen.add(mention["text"])
            evidence.append({k: mention[k] for k in ("page", "section", "text")})
            if len(evidence) == 3:
                break
        fields.append(
            {
                "key": field.key,
                "category": field.category,
                "label": field.label,
                "status": status,
                "value": value,
                "values": values,
                "evidence": evidence,
                "note": note,
                "default": field.default,
                "reviewed_by": "rules",
            }
        )
    counts = Counter(field["status"] for field in fields)
    return {
        "survey": survey,
        "fields": fields,
        "counts": {
            status: counts.get(status, 0)
            for status in ("verified", "ambiguous", "contradictory", "not_found")
        },
    }


def checklist(audit_result: dict) -> list[dict]:
    """An editable reproduction plan: reported settings first, assumptions clearly marked."""
    items = []

    def item(category, label, value, source, status, page=None, note=""):
        items.append(
            {
                "id": uuid.uuid4().hex[:10],
                "category": category,
                "label": label,
                "value": value or "",
                "source": source,
                "status": status,
                "page": page,
                "done": False,
                "note": note,
            }
        )

    for field in audit_result["fields"]:
        page = field["evidence"][0]["page"] if field["evidence"] else None
        if field["key"] == "datasets" and field["status"] == "verified":
            for name in field["values"][:6]:
                item(
                    field["category"], f"Obtain dataset: {name}", name, "reported", "verified", page
                )
            continue
        if field["status"] in {"verified", "contradictory"} and field["value"]:
            note = field["note"]
            item(
                field["category"],
                field["label"],
                field["value"],
                "reported",
                field["status"],
                page,
                note,
            )
        elif field["status"] == "ambiguous" and field["value"]:
            item(
                field["category"],
                field["label"],
                field["value"],
                "reported",
                "ambiguous",
                page,
                field["note"] or "Confirm which value applies to the main experiments.",
            )
        else:
            note = (
                "Not reported by the authors; this is an assumption."
                if field["status"] == "not_found"
                else "The paper is vague here; this is an assumption."
            )
            item(
                field["category"],
                field["label"],
                field["default"],
                "suggested",
                field["status"],
                page,
                note,
            )
    return items
