"""Changing the embedding model must not silently mix incompatible vectors."""

from __future__ import annotations

import pytest

from packages.embeddings.providers import HashEmbedder
from packages.indexing.reindex import rebuild_index
from packages.runtime.container import Container
from tests.conftest import make_container, make_settings, simple_pdf, upload

pytestmark = pytest.mark.integration


class OtherModel(HashEmbedder):
    @property
    def model_version(self) -> str:
        return "other-model:384"


def test_index_built_with_other_model_is_refused_until_rebuilt(tmp_path):
    c = make_container(tmp_path)
    from packages.evaluation.seed import seed_users
    from tests.conftest import USERS

    admin = seed_users(c, USERS)["admin@acme.test"]
    upload(c, admin, simple_pdf([[("p", "FIDO2 security keys are required for every account.")]]), "a.pdf")
    switched = Container(make_settings(tmp_path), embedder=OtherModel())
    with pytest.raises(RuntimeError, match="was built with hash"):
        switched.init_infra()
    report = rebuild_index(switched, "v2")
    assert report.activated and report.points > 0
    switched.init_infra()  # now consistent
    assert switched.index_manager.active_collection() == "chunks__v2"
