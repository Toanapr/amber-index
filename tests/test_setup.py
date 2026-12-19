from pathlib import Path

import pytest

from main import main
from src.config import load_settings


@pytest.fixture(autouse=True)
def clean_workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in ("API_KEY", "VECTOR_STORE_ID", "ARTICLE_DIR"):
        monkeypatch.delenv(name, raising=False)


def test_offline_check_is_repeatable_and_leaves_no_files():
    assert main(["--check"]) == 0
    assert main(["--check"]) == 0
    assert list(Path("data/articles").iterdir()) == []


def test_environment_overrides_dotenv_without_exposing_key(monkeypatch, capsys):
    Path(".env").write_text("API_KEY=from-file\nARTICLE_DIR=out\nVECTOR_STORE_ID=test-store\n")
    monkeypatch.setenv("API_KEY", "from-environment")
    settings = load_settings()
    assert settings.api_key == "from-environment"
    assert settings.vector_store_id == "test-store"
    assert main(["--check"]) == 0
    assert Path("out").is_dir()

    output = capsys.readouterr()
    assert settings.api_key not in repr(settings) + output.out + output.err


def test_key_from_dotenv_keeps_literal_special_characters():
    Path(".env").write_text("API_KEY='literal-${HOME}'\n")
    assert load_settings().api_key == "literal-${HOME}"


@pytest.mark.parametrize("key", [None, "", "   "])
def test_normal_start_requires_a_nonblank_key(key, monkeypatch, capsys):
    if key is not None:
        monkeypatch.setenv("API_KEY", key)
    with pytest.raises(SystemExit) as error:
        main([])
    assert error.value.code == 2
    assert "API_KEY" in capsys.readouterr().err


def test_output_path_is_a_file(monkeypatch, capsys):
    path = Path("existing-file")
    path.write_text("keep me")
    monkeypatch.setenv("ARTICLE_DIR", str(path))
    assert main(["--check"]) == 1
    assert "Setup failed" in capsys.readouterr().err
    assert path.read_text() == "keep me"
