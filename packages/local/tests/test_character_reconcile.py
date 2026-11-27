"""キャラクター認識のバッチ分割と Battlelog 整合補正のユニットテスト"""

import numpy as np
import pytest

from main import SF6ChapterProcessor
from src.battlelog_matcher import CharacterNormalizer
from src.character.recognizer import CharacterRecognizer


class _FakeRecognizer:
    """recognize_from_frame だけを差し替えるテスト用スタブ"""

    def __init__(self, result: dict[str, str]) -> None:
        self.result = result
        self.calls = 0

    def recognize_from_frame(self, _frame: np.ndarray) -> tuple[dict[str, str], dict[str, str]]:
        self.calls += 1
        return self.result, dict(self.result)


def _processor(recognizer: _FakeRecognizer) -> SF6ChapterProcessor:
    processor = SF6ChapterProcessor.__new__(SF6ChapterProcessor)
    processor.recognizer = recognizer
    processor.character_normalizer = CharacterNormalizer("config/character_aliases.json")
    return processor


def _match(match_id: str, p1: str, p2: str, frame_path: str = "frame.png") -> dict:
    return {
        "id": match_id,
        "player1": {"character": p1, "side": "left"},
        "player2": {"character": p2, "side": "right"},
        "savedFramePath": frame_path,
    }


def _chapter(start: int, p1: str, p2: str, matched: bool = True) -> dict:
    return {
        "startTime": start,
        "title": f"{p1} VS {p2}",
        "matchId": f"vid_{start}",
        "matched": matched,
        "player1_character": p1.lower(),
        "player2_character": p2.lower(),
    }


class TestRecognizeFromFramesBatching:
    """1リクエストあたりのフレーム数を制限して分割送信する"""

    def test_splits_into_batch_size_chunks(self):
        recognizer = CharacterRecognizer.__new__(CharacterRecognizer)
        recognizer.batch_size = 4
        sizes: list[int] = []

        def fake_chunk(frames):
            sizes.append(len(frames))
            return [({}, {}) for _ in frames]

        recognizer._recognize_batch_chunk = fake_chunk  # type: ignore[method-assign]
        results = recognizer.recognize_from_frames([object()] * 10)  # type: ignore[arg-type]

        assert sizes == [4, 4, 2]
        assert len(results) == 10

    def test_single_chunk_when_within_batch_size(self):
        recognizer = CharacterRecognizer.__new__(CharacterRecognizer)
        recognizer.batch_size = 4
        sizes: list[int] = []

        def fake_chunk(frames):
            sizes.append(len(frames))
            return [({}, {}) for _ in frames]

        recognizer._recognize_batch_chunk = fake_chunk  # type: ignore[method-assign]
        recognizer.recognize_from_frames([object()] * 3)  # type: ignore[arg-type]

        assert sizes == [3]

    def test_empty_frames(self):
        recognizer = CharacterRecognizer.__new__(CharacterRecognizer)
        recognizer.batch_size = 4
        assert recognizer.recognize_from_frames([]) == []


class TestReconcileCharacterMismatch:
    """Battlelog と食い違う章をフレーム単独再認識で補正する"""

    @pytest.fixture(autouse=True)
    def _stub_imread(self, monkeypatch):
        monkeypatch.setattr("cv2.imread", lambda _path: np.zeros((4, 4, 3), dtype=np.uint8))

    def test_fixes_title_and_match_when_rerecognition_matches_battlelog(self):
        recognizer = _FakeRecognizer({"1p": "C.VIPER", "2p": "JP"})
        processor = _processor(recognizer)
        matches = [_match("vid_1344", "JP", "RYU")]
        chapters = [_chapter(1344, "C.VIPER", "JP")]

        processor._reconcile_character_mismatch(chapters, matches)

        assert recognizer.calls == 1
        assert matches[0]["player1"]["character"] == "C.VIPER"
        assert matches[0]["player2"]["character"] == "JP"
        assert chapters[0]["title"] == "C.VIPER VS JP"

    def test_keeps_values_when_rerecognition_still_differs(self):
        recognizer = _FakeRecognizer({"1p": "LUKE", "2p": "JP"})
        processor = _processor(recognizer)
        matches = [_match("vid_585", "LUKE", "JP")]
        chapters = [_chapter(585, "KEN", "JP")]

        processor._reconcile_character_mismatch(chapters, matches)

        assert recognizer.calls == 1
        assert matches[0]["player1"]["character"] == "LUKE"
        assert chapters[0]["title"] == "KEN VS JP"

    def test_skips_when_characters_already_agree(self):
        recognizer = _FakeRecognizer({"1p": "JP", "2p": "LUKE"})
        processor = _processor(recognizer)
        matches = [_match("vid_966", "JP", "LUKE")]
        chapters = [_chapter(966, "JP", "LUKE")]

        processor._reconcile_character_mismatch(chapters, matches)

        assert recognizer.calls == 0

    def test_skips_unmatched_chapter(self):
        recognizer = _FakeRecognizer({"1p": "JP", "2p": "RYU"})
        processor = _processor(recognizer)
        matches = [_match("vid_1601", "JP", "RYU")]
        chapters = [_chapter(1601, "JP", "RYU", matched=False)]

        processor._reconcile_character_mismatch(chapters, matches)

        assert recognizer.calls == 0
