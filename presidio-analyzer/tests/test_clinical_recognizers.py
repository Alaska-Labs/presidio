"""Tests for conf/clinical_recognizers.yaml, the registry for clinical documents.

Every value below is synthetic.
"""

import time
from pathlib import Path

import pytest

import presidio_analyzer
from presidio_analyzer import AnalyzerEngine
from presidio_analyzer.recognizer_registry import RecognizerRegistryProvider

CONF_DIR = Path(presidio_analyzer.__file__).parent / "conf"
CLINICAL_CONF = CONF_DIR / "clinical_recognizers.yaml"
DEFAULT_CONF = CONF_DIR / "default_recognizers.yaml"

ADDED_ENTITIES = {
    "RECORD_NUMBER",
    "CLINICIAN_LABELED",
    "CLINICIAN_CREDENTIAL",
    "CLINICIAN_INITIAL",
    "US_ADDRESS",
    "PHONE_LABELED",
    "PHONE_VANITY",
    "CLIA",
    "ORG_SUFFIX",
}


def _load_registry(conf_file, nlp_engine=None):
    provider = RecognizerRegistryProvider(conf_file=conf_file, nlp_engine=nlp_engine)
    return provider.create_recognizer_registry()


def _is_added(recognizer):
    return set(recognizer.supported_entities) <= ADDED_ENTITIES


def _signature(recognizer):
    """Everything about a loaded recognizer that its YAML entry can set."""
    return (
        recognizer.name,
        tuple(recognizer.supported_entities),
        recognizer.supported_language,
        tuple(recognizer.context or ()),
        tuple(sorted(recognizer.score_thresholds.items())),
        tuple((p.name, p.regex, p.score) for p in getattr(recognizer, "patterns", ())),
        tuple(getattr(recognizer, "deny_list", ()) or ()),
        getattr(recognizer, "global_regex_flags", None),
    )


@pytest.fixture(scope="module")
def analyzer(spacy_nlp_engine):
    registry = _load_registry(CLINICAL_CONF, nlp_engine=spacy_nlp_engine)
    return AnalyzerEngine(registry=registry, nlp_engine=spacy_nlp_engine)


@pytest.fixture(scope="module")
def added_recognizers():
    recognizers = [r for r in _load_registry(CLINICAL_CONF).recognizers if _is_added(r)]
    assert {e for r in recognizers for e in r.supported_entities} == ADDED_ENTITIES
    return recognizers


def test_stock_recognizers_are_the_ones_default_conf_loads():
    """The clinical registry keeps every stock English recognizer, unchanged."""
    default = {_signature(r) for r in _load_registry(DEFAULT_CONF).recognizers}
    clinical = {
        _signature(r)
        for r in _load_registry(CLINICAL_CONF).recognizers
        if not _is_added(r)
    }

    assert clinical == default


@pytest.mark.parametrize(
    "entity, text, expected",
    [
        # Record number: after a label, the label itself is not tagged.
        ("RECORD_NUMBER", "MRN: 00123456.", [("00123456", 0.6)]),
        ("RECORD_NUMBER", "mrn 00123456", [("00123456", 0.6)]),
        ("RECORD_NUMBER", "MRN123456", [("123456", 0.6)]),
        ("RECORD_NUMBER", "Chart No. 1234567", [("1234567", 0.6)]),
        ("RECORD_NUMBER", "Account Number:\n12345678", [("12345678", 0.6)]),
        ("RECORD_NUMBER", "Patient ID: AB12345", [("AB12345", 0.6)]),
        ("RECORD_NUMBER", "Acct# 123456789012", [("123456789012", 0.6)]),
        ("RECORD_NUMBER", "MRN: 12345678901", [("12345678901", 0.6)]),
        # Clinician after a role or signature label.
        ("CLINICIAN_LABELED", "Signed by: Dr. Ann Lee, MD", [("Dr. Ann Lee, MD", 0.6)]),
        ("CLINICIAN_LABELED", "Ordering Provider:\nLee, Ann", [("Lee, Ann", 0.6)]),
        (
            "CLINICIAN_LABELED",
            "ELECTRONICALLY SIGNED BY Rell Ashgrove PA-C",
            [("Rell Ashgrove PA-C", 0.6)],
        ),
        ("CLINICIAN_LABELED", "Physician: Ann Lee", [("Ann Lee", 0.6)]),
        ("CLINICIAN_LABELED", "Copy to: LEE, A", [("LEE", 0.6)]),
        # Name before a credential: the credential is never the name.
        ("CLINICIAN_CREDENTIAL", "Seen by Ann Lee MD today", [("Lee", 0.5)]),
        ("CLINICIAN_CREDENTIAL", "Lee, PA-C", [("Lee", 0.5)]),
        ("CLINICIAN_CREDENTIAL", "Ann Lee, MD, PhD", [("Lee", 0.5)]),
        ("CLINICIAN_CREDENTIAL", "O'Brien M.D.", [("O'Brien", 0.5)]),
        # Surname before an initial.
        ("CLINICIAN_INITIAL", "Copy to LEE, A", [("LEE", 0.3)]),
        ("CLINICIAN_INITIAL", "Ashgrove,R signed", [("Ashgrove", 0.3)]),
        # US address: street, street with unit, city-state-ZIP, state-ZIP, suite.
        (
            "US_ADDRESS",
            "Lives at 1234 E Oak Dr, Suite 5 now",
            [("1234 E Oak Dr, Suite 5", 0.5)],
        ),
        ("US_ADDRESS", "88 SOUTHERN AVE", [("88 SOUTHERN AVE", 0.5)]),
        ("US_ADDRESS", "123 Oak Drive", [("123 Oak Drive", 0.5)]),
        ("US_ADDRESS", "450 Market #12", [("450 Market #12", 0.4)]),
        ("US_ADDRESS", "450 Market # 3/ 04/2024", [("450 Market # 3/ 04/2024", 0.4)]),
        ("US_ADDRESS", "Fairview, IL 60000", [("Fairview, IL 60000", 0.6)]),
        ("US_ADDRESS", "Glen Haven IL 60000-1234", [("Glen Haven IL 60000-1234", 0.6)]),
        ("US_ADDRESS", "lives in the city, IL 60000-1234", [("IL 60000-1234", 0.5)]),
        ("US_ADDRESS", "Suite 200", [("Suite 200", 0.3)]),
        ("US_ADDRESS", "Ste. B-12", [("Ste. B-12", 0.3)]),
        # Phone numbers: after a label, or in vanity form.
        ("PHONE_LABELED", "Phone: (555) 123-4567", [("(555) 123-4567", 0.6)]),
        ("PHONE_LABELED", "FAX 555.123.4567", [("555.123.4567", 0.6)]),
        ("PHONE_LABELED", "Tel +1 555 123 4567", [("+1 555 123 4567", 0.6)]),
        ("PHONE_VANITY", "Call 555-AID-LINE today", [("555-AID-LINE", 0.4)]),
        ("PHONE_VANITY", "555.GO.CARE", [("555.GO.CARE", 0.4)]),
        # CLIA laboratory number.
        ("CLIA", "CLIA: 05D1234567", [("05D1234567", 0.5)]),
        # Laboratory or practice name.
        ("ORG_SUFFIX", "Results from Acme Diagnostics.", [("Acme Diagnostics", 0.3)]),
        ("ORG_SUFFIX", "Contoso ORTHOPAEDICS", [("Contoso ORTHOPAEDICS", 0.3)]),
    ],
)
def test_when_text_has_entity_then_exact_span_and_score(
    analyzer, entity, text, expected
):
    results = analyzer.analyze(text, language="en", entities=[entity])

    assert sorted((r.start, r.end, r.score) for r in results) == [
        (text.index(value), text.index(value) + len(value), pytest.approx(score))
        for value, score in expected
    ]


@pytest.mark.parametrize(
    "entity, text",
    [
        # Clinical codes and other numbers without a record label.
        ("RECORD_NUMBER", "RxNorm 1234567"),
        ("RECORD_NUMBER", "NDC 1234567890"),
        ("RECORD_NUMBER", "accountant 123456"),
        ("RECORD_NUMBER", "MRN: 1234"),
        ("RECORD_NUMBER", "MRN reviewed today"),
        ("RECORD_NUMBER", "Reviewed chart\n99213 office visit"),
        # A heading, and lower-case words after a label.
        ("CLINICIAN_LABELED", "PHYSICIAN NOTES Reviewed"),
        ("CLINICIAN_LABELED", "signed by: the patient"),
        # Credential-like words in ordinary clinical text.
        ("CLINICIAN_CREDENTIAL", "TO DO list"),
        ("CLINICIAN_CREDENTIAL", "RT HIP pain"),
        ("CLINICIAN_CREDENTIAL", "seen by lee md"),
        # A full first name, or a two-letter word, before the comma.
        ("CLINICIAN_INITIAL", "Lee, Ann"),
        ("CLINICIAN_INITIAL", "Jo, A"),
        # Doses, scan counts and modality numbers.
        ("US_ADDRESS", "300 mg tablet starting"),
        ("US_ADDRESS", "3 CT scans"),
        ("US_ADDRESS", "CT 12345"),
        ("US_ADDRESS", "20 Unit 1 time daily"),
        ("US_ADDRESS", "123 oak dr"),
        # A number without a label, and a label inside a word.
        ("PHONE_LABELED", "Call 555-123-4567"),
        ("PHONE_LABELED", "Graph 555 123 4567"),
        # Doses and lower-case text with the vanity shape.
        ("PHONE_VANITY", "100-MG-DAILY"),
        ("PHONE_VANITY", "2-TAB-DAILY"),
        ("PHONE_VANITY", "100 MG DAILY"),
        ("PHONE_VANITY", "555-aid-line"),
        # A lower-case letter, and a longer digit run.
        ("CLIA", "05d1234567"),
        ("CLIA", "105D1234567"),
        # The suffix word in lower case, or with no name before it.
        ("ORG_SUFFIX", "recent labs"),
        ("ORG_SUFFIX", "Diagnostics"),
    ],
)
def test_when_text_has_lookalike_then_not_detected(analyzer, entity, text):
    assert analyzer.analyze(text, language="en", entities=[entity]) == []


@pytest.mark.parametrize(
    "text",
    [
        "A-" * 50_000,
        "A-" * 50_000 + " MD",
        "A-" * 50_000 + ", J",
        "1 " + "A-" * 50_000,
        "Signed by: " + "A-" * 50_000,
        "Signed by: Ann" + "\t" * 100_000 + ",",
        "MRN number" + " " * 100_000,
        "123 " + "Oak " * 25_000,
        "Aa " * 33_000 + "IL 60000",
    ],
    ids=[
        "hyphenated-run",
        "hyphenated-run-credential",
        "hyphenated-run-initial",
        "number-hyphenated-run",
        "label-hyphenated-run",
        "label-name-tabs-comma",
        "label-spaces",
        "number-words",
        "words-state-zip",
    ],
)
def test_when_text_is_long_adversarial_run_then_analysis_is_fast(
    added_recognizers, text
):
    """No added pattern backtracks quadratically on 100,000 characters."""
    slow = {}
    for recognizer in added_recognizers:
        start = time.perf_counter()
        recognizer.analyze(text, recognizer.supported_entities)
        elapsed = time.perf_counter() - start
        if elapsed >= 5.0:
            slow[recognizer.name] = elapsed

    assert slow == {}
