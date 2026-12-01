import numpy as np
from scipy.sparse import csr_matrix

from devinah.nlp.glossary import abbreviations
from devinah.nlp.intent import classify
from devinah.nlp.text import split_sentences, tokenize
from devinah.nlp.textrank import key_sentences
from devinah.nlp.topics import fit_topics
from devinah.retrieval.search import parse_query
from devinah.workflows.reproducibility import audit, checklist, to_number


def test_query_parsing_extracts_author_years_and_terms():
    query = parse_query(
        "show papers on lidar calibration by Geiger since 2012", ["Geiger, Andreas"]
    )
    assert query.terms == ["lidar", "calibration"]
    assert query.author == "Geiger"
    assert (query.year_from, query.year_to) == (2012, None)

    ranged = parse_query("radar fusion 2019-2021", [])
    assert (ranged.year_from, ranged.year_to) == (2019, 2021)
    # "by attention" is not an author in the library, so it stays a search term.
    unknown = parse_query("fusion by attention before 2020", ["Geiger, Andreas"])
    assert unknown.author is None and "attention" in unknown.terms and unknown.year_to == 2019


def test_tokenize_and_sentence_split_respect_scientific_text():
    assert tokenize("The LiDAR-camera fusion (Fig. 3) uses 64 beams") == [
        "lidar-camera",
        "fusion",
        "beams",
    ]
    sentences = split_sentences("We follow Qi et al. in Fig. 2. The rate is 0.5 here. Done.")
    assert sentences == ["We follow Qi et al. in Fig. 2.", "The rate is 0.5 here.", "Done."]


def test_schwartz_hearst_abbreviations():
    text = (
        "We use a Bird's Eye View (BEV) map and a Long Short-Term Memory (LSTM) model. "
        "Results are shown in (Fig. 3) and (2019)."
    )
    assert abbreviations(text) == [("BEV", "Bird's Eye View"), ("LSTM", "Long Short-Term Memory")]


def test_intent_classifier_routes_questions():
    assert classify("Which datasets were used for evaluation?")[0] == "datasets"
    assert classify("what learning rate and batch size did they use")[0] == "hyperparameters"
    assert classify("what are the weaknesses of this method")[0] == "limitations"
    assert classify("summarize the paper")[0] == "summary"


def test_textrank_returns_distinct_sentences_in_document_order():
    items = [
        {
            "text": f"Lidar detection with pillars is fast and accurate in scene {i}.",
            "page": i,
            "section": "Results",
        }
        for i in range(1, 6)
    ] + [
        {
            "text": "Pillar encoders make lidar detection fast for autonomous driving cars.",
            "page": 9,
            "section": "Abstract",
        },
        {
            "text": "Bananas are yellow fruit that grow in warm tropical climates worldwide.",
            "page": 10,
            "section": "Appendix",
        },
    ]
    chosen = key_sentences(items, count=3)
    assert 1 <= len(chosen) <= 3
    assert [item["page"] for item in chosen] == sorted(item["page"] for item in chosen)
    # Near-duplicates are not repeated.
    assert sum("in scene" in item["text"] for item in chosen) == 1
    assert all("Bananas" not in item["text"] for item in chosen)


def test_topics_separate_two_vocabularies():
    rows = np.array(
        [[3, 2, 0, 0], [2, 3, 0, 0], [3, 3, 0, 1], [0, 0, 3, 2], [0, 1, 2, 3], [0, 0, 3, 3]],
        dtype=float,
    )
    topics, assignments = fit_topics(
        csr_matrix(rows), np.array(["lidar", "pillar", "lstm", "pedestrian"])
    )
    assert len(topics) >= 2
    first, second = assignments[0][0], assignments[3][0]
    assert first != second
    assert all(assignment[0] == first for assignment in assignments[:3])


def test_numbers_in_pdf_notation():
    assert to_number("2 ∗10−4") == 2e-4
    assert to_number("1e-3") == 1e-3
    assert to_number("10−4") == 1e-4
    assert to_number("0.01") == 0.01


def _document(chunks):
    return {
        "title": "Test Network",
        "chunks": [
            {"page": page, "section": "4 Experiments", "text": text} for page, text in chunks
        ],
        "captions": [],
    }


def test_audit_labels_verified_contradictory_ambiguous_and_missing():
    result = audit(
        _document(
            [
                (
                    5,
                    "We train on the KITTI dataset with the Adam optimizer and a batch size of 16.",
                ),
                (5, "The initial learning rate is 0.001."),
                (7, "For the final model the learning rate was set to 0.0005."),
                (7, "Data augmentation follows the standard settings of prior work."),
            ]
        )
    )
    fields = {field["key"]: field for field in result["fields"]}
    assert fields["batch_size"]["status"] == "verified" and fields["batch_size"]["value"] == "16"
    assert fields["optimizer"]["value"] == "Adam"
    assert fields["datasets"]["values"] == ["KITTI"]
    assert fields["learning_rate"]["status"] == "contradictory"
    assert "p. 5" in fields["learning_rate"]["note"] and "p. 7" in fields["learning_rate"]["note"]
    assert fields["augmentation"]["status"] == "ambiguous"
    assert fields["weight_decay"]["status"] == "not_found"
    assert fields["batch_size"]["evidence"][0]["page"] == 5

    items = {item["label"]: item for item in checklist(result)}
    assert items["Batch size"]["source"] == "reported" and items["Batch size"]["page"] == 5
    assert items["Weight decay"]["source"] == "suggested"
    assert "assumption" in items["Weight decay"]["note"]
    assert items["Obtain dataset: KITTI"]["value"] == "KITTI"


def test_values_listed_together_are_ambiguous_not_contradictory():
    result = audit(_document([(3, "The learning rate is 0.002 for KITTI and 0.001 for nuScenes.")]))
    field = next(f for f in result["fields"] if f["key"] == "learning_rate")
    assert field["status"] == "ambiguous"
