"""The tool that compares the speed of two versions."""

from __future__ import annotations

import runpy
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "scripts" / "measure-speed.py"


def test_it_times_a_corpus(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    corpus = tmp_path / "corpus.txt"
    corpus.write_text("$val + 1\nsub { 1 }\n1 / $val\n")
    main = runpy.run_path(str(SCRIPT))["main"]

    main([str(corpus), "--rounds", "1"])
    shown = capsys.readouterr().out
    assert "ms for 3 expressions" in shown
    assert "ms for 44 runs" in shown  # 22 values for each of the two that compile

    main([str(corpus), "--rounds", "1", "--profile", "3"])
    assert "function calls" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main([str(corpus), "--rounds", "0"])
