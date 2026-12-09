"""Abonnements aux notifications web dans SQLite (WPN-03)."""

from pathlib import Path

import pytest

from fluzh.adapters.storage.push_sqlite import SqlitePushStore
from fluzh.adapters.storage.sqlite import SCHEMA_VERSION, SqliteHistoryStore
from fluzh.ports.push import PushSubscription


def sub(endpoint: str, email: str = "a@example.org", key: str = "k") -> PushSubscription:
    return PushSubscription(endpoint, key, "s", email)


@pytest.mark.spec("WPN-03")
def test_ajout_remplacement_suppression(tmp_path: Path) -> None:
    store = SqlitePushStore(tmp_path / "f.sqlite")
    store.add(sub("e1"))
    store.add(sub("e2", "b@example.org"))
    store.add(sub("e1", key="k2"))  # le navigateur a renouvelé ses clés
    assert sorted((s.endpoint, s.p256dh) for s in store.all()) == [("e1", "k2"), ("e2", "k")]
    assert not store.remove("e2", "a@example.org")  # pas le sien
    assert store.remove("e2", "b@example.org")
    assert store.remove("e1")
    assert not store.remove("e1")
    assert store.all() == []
    store.close()


def test_meme_base_que_l_historique_sans_changer_le_schema(tmp_path: Path) -> None:
    path = tmp_path / "fluzh.sqlite"
    history = SqliteHistoryStore(path)
    push = SqlitePushStore(path)
    push.add(sub("e1"))
    assert history.schema_version == SCHEMA_VERSION  # retour arrière possible
    history.close()
    push.close()
    assert [s.endpoint for s in SqlitePushStore(path).all()] == ["e1"]
