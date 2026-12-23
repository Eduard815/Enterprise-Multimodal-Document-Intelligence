"""docker-compose.yml passes settings to the containers one by one, so a setting that is not listed
there is silently ignored in Docker. Every setting must be passed or be listed here with a reason."""

import re
from pathlib import Path

from packages.core.config import REPO_ROOT, Settings

COMPOSE = (Path(REPO_ROOT) / "docker-compose.yml").read_text(encoding="utf-8")
ENV_BLOCK = COMPOSE[COMPOSE.index("x-app-env:") : COMPOSE.index("services:")]
PASSED = dict(re.findall(r"^  ([A-Z_]+): (.*)$", ENV_BLOCK, re.MULTILINE))

NOT_IN_COMPOSE = {
    "APP_NAME": "label only",
    "DB_ECHO": "debugging",
    "DEV_LOGIN_ENABLED": "the local stack is a demo; forced off outside local/test",
    "OBJECT_STORAGE_SECURE": "MinIO inside the compose network has no TLS",
    "PUBLIC_BASE_URL": "only used by local-disk storage links",
    "QDRANT_API_KEY": "Qdrant inside the compose network has no key",
    "INDEX_ALIAS": "changed by scripts/rebuild_index.py, not by configuration",
    "INDEX_VERSION": "changed by scripts/rebuild_index.py, not by configuration",
    "ONNX_CUDA": "the image ships the CPU build of onnxruntime",
    "PIPELINE_VERSION": "belongs to the code version",
    "OTEL_SERVICE_NAME": "set by each process",
}
DELIBERATELY_DIFFERENT = {"LLM_PROVIDER"}  # the stack answers with Qwen; the code default is extractive


def test_every_setting_reaches_the_containers_or_is_excluded_on_purpose():
    names = {n.upper() for n in Settings.model_fields}
    assert names - set(PASSED) == set(NOT_IN_COMPOSE)
    assert set(PASSED) <= names  # no typo: an unknown name would be ignored too


def test_compose_defaults_match_the_code_defaults():
    for name, value in PASSED.items():
        m = re.fullmatch(r"\$\{([A-Z_]+):-(.*)\}", value)
        if not m or m.group(1) != name or name in DELIBERATELY_DIFFERENT | {"JWT_SECRET"}:
            continue  # fixed by the stack (hosts, credentials) or read from another variable
        field = name.lower()
        default = Settings.model_fields[field].default
        got = getattr(Settings(_env_file=None, **{field: m.group(2)}), field)
        assert (got or None) == (default or None), name
