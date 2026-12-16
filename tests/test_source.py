from __future__ import annotations

from pathlib import Path

import pytest

from devlens.ingest.source import InvalidSourceError, LocalSource, RemoteSource, parse_source


@pytest.mark.parametrize(
    ("text", "url"),
    [
        ("https://github.com/JoaoAlves20/DevLens", "https://github.com/JoaoAlves20/DevLens"),
        ("https://github.com/JoaoAlves20/DevLens/", "https://github.com/JoaoAlves20/DevLens"),
        ("https://GitHub.com/a/b.git", "https://github.com/a/b.git"),
        ("https://gitlab.com/group/sub/project", "https://gitlab.com/group/sub/project"),
        ("  JoaoAlves20/DevLens  ", "https://github.com/JoaoAlves20/DevLens"),
        ("octocat/Hello-World.git", "https://github.com/octocat/Hello-World"),
    ],
)
def test_remote_sources(text: str, url: str, tmp_path: Path) -> None:
    assert parse_source(text, cwd=tmp_path) == RemoteSource(url)


def test_existing_folder_wins_over_owner_repo(tmp_path: Path) -> None:
    (tmp_path / "owner" / "repo").mkdir(parents=True)

    source = parse_source("owner/repo", cwd=tmp_path)

    assert source == LocalSource((tmp_path / "owner" / "repo").resolve())


def test_absolute_local_path(tmp_path: Path) -> None:
    assert parse_source(str(tmp_path)) == LocalSource(tmp_path.resolve())


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "local path"),
        ("http://github.com/a/b", "Only https://"),
        ("ssh://git@github.com/a/b.git", "Only https://"),
        ("file:///etc", "Only https://"),
        ("ext::sh -c touch% /tmp/pwned", "not an existing folder"),
        ("git@github.com:a/b.git", "SSH addresses"),
        ("https://user:token@github.com/a/b", "Remove the user name"),
        ("https://github.com/a/b?x=1", "query"),
        ("https://github.com", "does not point to a repository"),
        ("https://bad host/a/b", "valid host"),
        ("not a repo", "not an existing folder"),
    ],
)
def test_rejected_sources(text: str, message: str, tmp_path: Path) -> None:
    with pytest.raises(InvalidSourceError, match=message):
        parse_source(text, cwd=tmp_path)


def test_file_instead_of_folder(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")

    with pytest.raises(InvalidSourceError, match="is a file"):
        parse_source("a.txt", cwd=tmp_path)
