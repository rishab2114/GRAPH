from gffs.e05.corpus_text import abstract_text, query_filter, report, slim
from gffs.literature_v2 import DEFAULT_CONFIG
import json
from pathlib import Path


def test_abstract_reconstruction_orders_by_position_and_handles_repeats():
    assert abstract_text({"money": [0, 3], "laundering": [1], "and": [2]}) == "money laundering and money"
    assert abstract_text(None) == "" and abstract_text({}) == ""


def test_slim_keeps_short_id_and_text():
    w = {"id": "https://openalex.org/W1", "publication_year": 2015, "title": None,
         "abstract_inverted_index": {"a": [1], "b": [0]}}
    assert slim(w) == {"id": "W1", "year": 2015, "title": "", "abstract": "b a"}


def test_filter_is_the_v2_corpus_filter():
    # the text corpus must be the same works as the v2 tag corpus, so concept methods compare like with like
    state = Path("data/openalex/v2/corpus_state.json")
    if state.exists():
        assert json.loads(state.read_text())["filter"] == query_filter()


def test_report_flags_post_cutoff_and_duplicates():
    rows = [{"id": "W1", "year": 2015, "abstract": "x"}, {"id": "W1", "year": 2015, "abstract": ""},
            {"id": "W2", "year": 2017, "abstract": "y"}]
    r = report(rows)
    assert r["duplicate_ids"] == 1 and r["dated_after_cutoff_or_undated"] == 1 and r["with_abstract"] == 2
