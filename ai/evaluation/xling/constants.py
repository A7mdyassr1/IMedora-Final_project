"""Frozen constants for the IMedora cross-lingual retrieval evaluation (Stage 1).

Nothing here is configurable through settings or the environment on purpose: the corpus that every
evaluation run is measured against is fixed by its SHA-256, and changing it is a spec change, not a flag.
"""
import re
from pathlib import Path

HARNESS_STAGE = 1

# ai/evaluation/xling/constants.py -> parents[2] is the `ai` package directory.
AI_PACKAGE_DIR = Path(__file__).resolve().parents[2]

# ---------------------------------------------------------------------------------------------------------------
# Frozen corpus. The SHA-256 is of the raw bytes of chunks.json exactly as stored (no newline/encoding changes).
# ---------------------------------------------------------------------------------------------------------------
CORPUS_RELATIVE_PATH = "ai/data/processed/chunks.json"
CORPUS_PATH = AI_PACKAGE_DIR / "data" / "processed" / "chunks.json"
CORPUS_SHA256 = "e03f461a9d40b7fef750755f4fec9b9adb2e03d18b570278a47d39d688db6ad9"
CORPUS_CHUNK_COUNT = 4372
CORPUS_DOCUMENT_COUNT = 8

# ---------------------------------------------------------------------------------------------------------------
# Versioned schemas. Bump the suffix on any incompatible change; loaders accept exactly one version.
# ---------------------------------------------------------------------------------------------------------------
DATASET_SCHEMA_VERSION = "imedora.xling.dataset/1"
RUN_MANIFEST_SCHEMA_VERSION = "imedora.xling.run/1"
RETRIEVAL_RESULT_SCHEMA_VERSION = "imedora.xling.retrieval_result/1"
PLANNER_OUTPUT_SCHEMA_VERSION = "imedora.xling.planner_output/1"
# Stage 2
POOL_SCHEMA_VERSION = "imedora.xling.pool/3"            # /2: gold-page provenance; /3: planner snapshot binding
JUDGE_PACKET_SCHEMA_VERSION = "imedora.xling.judge_packet/1"
JUDGMENT_SET_SCHEMA_VERSION = "imedora.xling.judgment_set/1"
LABEL_SET_SCHEMA_VERSION = "imedora.xling.label_set/2"   # /2: primary agreement measure + pilot status
PLANNER_SNAPSHOT_SCHEMA_VERSION = "imedora.xling.planner_snapshot/1"
PLANNER_FIXTURE_SCHEMA_VERSION = "imedora.xling.planner_fixture/1"
PLANNER_RATING_SCHEMA_VERSION = "imedora.xling.planner_rating/1"

# ---------------------------------------------------------------------------------------------------------------
# Agreement policy (approved): quadratic weighted kappa is the PRIMARY pilot agreement measure, threshold 0.60.
# Linear weighted kappa is reported as a secondary diagnostic only. This is a pilot diagnostic threshold, not a
# final acceptance gate.
# ---------------------------------------------------------------------------------------------------------------
PILOT_KAPPA_THRESHOLD = 0.60

# ---------------------------------------------------------------------------------------------------------------
# Default external artifact workspace (repository root, outside the ai/ package and the Docker COPY).
# Never created automatically. Ignoring it in git requires a separate repository-level change (see README).
# ---------------------------------------------------------------------------------------------------------------
DEFAULT_ARTIFACT_DIR = AI_PACKAGE_DIR.parent / "evaluation-artifacts"

# ---------------------------------------------------------------------------------------------------------------
# Pooling, judging and metric definitions (spec sections 1.3-1.4). These define HOW things are measured;
# they are not acceptance thresholds. Final-gate thresholds are still a pending human decision.
# ---------------------------------------------------------------------------------------------------------------
POOL_DEPTH = 10                 # top-10 of every run is pooled
GRADES = (0, 1, 2, 3)           # 0 not relevant, 1 related/partial, 2 relevant, 3 fully answers
RELEVANCE_THRESHOLD = 2         # grade >= 2 counts as relevant for Recall / MRR / Hit
ADJUDICATION_GAP = 2            # two primary grades differing by >= 2 go to a third judge
BOOTSTRAP_RESAMPLES = 10_000
BOOTSTRAP_CONFIDENCE = 0.95
DEFAULT_SEED = 20261119         # default only; every result records the seed actually used

# Arabic dialects: MSA, Egyptian and Gulf are primary (required for final-gate topics); others are diagnostic only.
PRIMARY_DIALECTS = frozenset({"msa", "egyptian", "gulf"})

# ---------------------------------------------------------------------------------------------------------------
# Formats
# ---------------------------------------------------------------------------------------------------------------
SHA256_PATTERN = r"^[0-9a-f]{64}$"
COMMIT_SHA_PATTERN = r"^[0-9a-f]{40}$"  # immutable Hugging Face commit; branch names and tags are refused
ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$"
SHA256_RE = re.compile(SHA256_PATTERN)
COMMIT_SHA_RE = re.compile(COMMIT_SHA_PATTERN)

# ---------------------------------------------------------------------------------------------------------------
# Synthetic data markers. Synthetic data is for tests only and can never feed a gate.
# ---------------------------------------------------------------------------------------------------------------
SYNTHETIC_ID_PREFIX = "SYN-"
SYNTHETIC_DATASET_ID_PREFIX = "synthetic-"
SYNTHETIC_NOTICE_MARKER = "SYNTHETIC"

# ---------------------------------------------------------------------------------------------------------------
# Reviewer requirements (spec section 2, gate G2). Not weakened: AR and MIX queries each need at least two
# native-Arabic reviewers with a biomedical role, none of whom authored the query.
# ---------------------------------------------------------------------------------------------------------------
MIN_NATIVE_ARABIC_APPROVERS = 2
MIN_EN_APPROVERS = 1
