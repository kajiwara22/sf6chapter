#!/usr/bin/env python3
"""
SF6 Chapter - メイン処理スクリプト
Pub/Subから新着動画を受信し、チャプター生成・アップロードを実行
"""

import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

# アプリケーションルートのconfigディレクトリのパスを取得
# ローカル実行: packages/local/main.py → packages/local/config
# Docker実行: /app/main.py → /app/config
app_root = Path(__file__).parent
sys.path.insert(0, str(app_root))

from src.battlelog_matcher import BattlelogMatcher, CharacterNormalizer
from src.character import UNKNOWN_CHARACTER, CharacterRecognizer, default_health_path, load_character_health
from src.detection import (
    CounterAnalyzer,
    GaugeAnalyzer,
    MatchDetection,
    ResultScreenDetector,
    TemplateMatcher,
    find_missing_match_starts,
    get_available_profiles,
    load_detection_params,
)
from src.detection.gauge import build_round_stats_rows
from src.firestore import FirestoreClient
from src.sf6_battlelog import BattlelogCacheManager, BattlelogCollector, BattlelogSiteClient
from src.storage import R2Uploader
from src.utils.logger import setup_logger
from src.video import VideoDownloader
from src.youtube import YouTubeChapterUpdater

# ロガー初期化
logger = setup_logger()

# ADR-073: 検出漏れ試合を復元するときのフレーム取得オフセット候補（秒）
# キャラクター名はラウンド開始演出中に画面下部へ大きく出る。バナー検出時刻が演出の
# どの位置に当たるかは安定しないため、複数候補からコントラストが最大のものを選ぶ
RECOVERED_FRAME_OFFSETS_SEC = (0.0, 0.4, 0.8)

# ADR-073: 復元処理の繰り返し上限（1 区間に複数試合が隠れるケースに備える）
MAX_RECOVERY_PASSES = 3


def _expected_round_counts(
    sorted_chapters: list[dict[str, Any]], round_banner_times: list[float]
) -> list[int | None]:
    """チャプター区間ごとの ROUND バナー数を返す（ADR-067）

    区間は各チャプターの開始から次のチャプターの開始まで。ROUND バナーはチャプター
    開始時刻の僅か手前（int 丸め前）に検出されることがあるため、開始側に 1 秒の
    許容を持たせる。バナーが1つも無い区間やバナー時刻が未計測の場合は None
    （ラウンド数の情報なし）とする。
    """
    if not round_banner_times:
        return [None] * len(sorted_chapters)

    boundary_tolerance_sec = 1.0
    counts: list[int | None] = []
    for index, chapter in enumerate(sorted_chapters):
        start = float(chapter.get("startTime", 0)) - boundary_tolerance_sec
        end = (
            float(sorted_chapters[index + 1].get("startTime", 0)) - boundary_tolerance_sec
            if index + 1 < len(sorted_chapters)
            else float("inf")
        )
        count = sum(1 for t in round_banner_times if start <= t < end)
        counts.append(count if count > 0 else None)
    return counts


def _merge_single_round_chapters(
    chapters: list[dict[str, Any]], round_banner_times: list[float]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """ROUND バナーが 1 つしか無いチャプターを隣接チャプターに統合する（ADR-069）

    SF6 は 2 本先取なので 1 試合は必ず 2 ラウンド以上。区間内の ROUND バナーが 1 つ
    しか無いチャプターは、試合中のラウンド開始画面を試合開始と誤検出した過分割である。
    直前または直後のチャプターと同じカード（タイトル一致）のときだけ統合し、
    カードが違う場合は認識の誤りと区別できないため統合しない。

    Returns:
        (統合後に残すチャプター, 統合で削除したチャプター)。バナー時刻が未計測の
        場合やチャプターが 1 件の場合は、入力をそのまま返す。
    """
    if not round_banner_times or len(chapters) < 2:
        return list(chapters), []

    current = sorted(chapters, key=lambda chapter: chapter.get("startTime", 0))
    removed: list[dict[str, Any]] = []
    while len(current) >= 2:
        counts = _expected_round_counts(current, round_banner_times)
        merged = False
        for index, count in enumerate(counts):
            if count != 1:
                continue
            title = current[index].get("title")
            if index > 0 and current[index - 1].get("title") == title:
                removed.append(current.pop(index))
                merged = True
                break
            if index + 1 < len(current) and current[index + 1].get("title") == title:
                removed.append(current.pop(index + 1))
                merged = True
                break
        if not merged:
            break
    return current, removed


class SF6ChapterProcessor:
    """SF6チャプター処理のメインクラス"""

    def __init__(self, detection_profile: str = "production", use_firestore: bool = True):
        """
        初期化

        Args:
            detection_profile: 検出パラメータのプロファイル名 (production/test/legacy)
            use_firestore: Firestore による処理状態の参照・更新を行うか。
                動画IDを直接指定した単発処理（--no-firestore）では False にする
        """
        # アプリケーションルートディレクトリ（ローカル: packages/local/, Docker: /app/）
        self.app_root = Path(__file__).parent

        # 検出パラメータを設定ファイルから読み込み
        self.detection_params = load_detection_params(profile=detection_profile)
        self.detection_params.log_params()  # パラメータをログに出力

        # 設定（環境変数で上書き可能）
        self.download_dir = os.environ.get("DOWNLOAD_DIR", "./download")

        # 中間ファイル保存ディレクトリ
        self.intermediate_dir = Path(os.environ.get("INTERMEDIATE_DIR", "./intermediate"))
        self.intermediate_dir.mkdir(parents=True, exist_ok=True)

        # R2アップロードを有効にするかどうか（環境変数で制御）
        self.enable_r2 = os.environ.get("ENABLE_R2", "false").lower() in ("true", "1", "yes")

        # モジュール初期化
        # use_firestore=False の場合は Firestore に接続しない（認証・ネットワーク不要で再実行できる）
        self.use_firestore = use_firestore
        self.firestore = FirestoreClient() if use_firestore else None
        self.downloader = VideoDownloader(download_dir=self.download_dir)

        self.matcher = TemplateMatcher(
            template_path=self.detection_params.template_path,
            threshold=self.detection_params.threshold,
            min_interval_sec=self.detection_params.min_interval_sec,
            reject_templates=self.detection_params.reject_templates,
            reject_threshold=self.detection_params.reject_threshold,
            search_region=self.detection_params.search_region,
            post_check_frames=self.detection_params.post_check_frames,
            post_check_reject_limit=self.detection_params.post_check_reject_limit,
            frame_interval=self.detection_params.frame_interval,
            recognize_frame_offset=self.detection_params.recognize_frame_offset,
            recognize_frame_offset_alt=self.detection_params.recognize_frame_offset_alt,
            recognize_frame_offset_threshold=self.detection_params.recognize_frame_offset_threshold,
            result_detector=None,  # Will be set after result_detector initialization
        )
        self.recognizer = CharacterRecognizer(aliases_path=str(self.app_root / "config" / "character_aliases.json"))
        self.youtube_updater = YouTubeChapterUpdater()

        # R2Uploaderはenable_r2がTrueの場合のみ初期化
        self.r2_uploader = R2Uploader() if self.enable_r2 else None

        # Battlelog 設定
        self.sf6_player_id = os.environ.get("SF6_PLAYER_ID")
        self.battlelog_cache_db = os.environ.get("BATTLELOG_CACHE_DB", "./battlelog_cache.db")

        # キャラクター正規化とマッチング（Battlelog マッピング用）
        aliases_path = self.app_root / "config" / "character_aliases.json"
        self.character_normalizer = CharacterNormalizer(
            aliases_file=str(aliases_path) if aliases_path.exists() else None
        )
        self.battlelog_matcher = BattlelogMatcher(normalizer=self.character_normalizer)

        self.gauge_analyzer: GaugeAnalyzer | None = None
        self.gauge_result: dict[str, Any] | None = None
        self.counter_analyzer: CounterAnalyzer | None = None
        self.counter_result: dict[str, Any] | None = None

        # RESULT画面検出器の初期化
        self.result_detector = _initialize_result_screen_detector(self.app_root, self.detection_params)
        if self.result_detector:
            # TemplateMatcher に result_detector を設定（動画走査内で RESULT検出を統合）
            self.matcher.result_detector = self.result_detector

    def _recover_missing_matches(
        self,
        video_path: str,
        detections: list[MatchDetection],
        round_banner_times: list[float],
        result_times: list[float],
        ko_times: list[float] | None = None,
    ) -> list[MatchDetection]:
        """検出漏れした試合を RESULT 画面と ROUND バナーから復元する（ADR-073）

        Round 1 テンプレートのマッチングスコアが閾値に僅かに届かないと試合が検出されない。
        そのままだと round_splitter がラウンド数を MAX_ROUNDS で切り捨ててしまい、
        ゲージ・ラウンド統計・チャプターごと失われる。RESULT 画面（試合終了）が検出
        できている場合に限り、その直後の ROUND バナーを次試合の開始とみなして
        フレームを取り直し、検出結果を補う。
        """
        if not round_banner_times or not result_times or not detections:
            return detections

        video_end = self.matcher.video_duration(video_path)
        if video_end is None:
            return detections

        ordered = sorted(detections, key=lambda detection: detection.timestamp)
        known = {round(detection.timestamp, 2) for detection in ordered}
        recovered: list[MatchDetection] = []

        for _ in range(MAX_RECOVERY_PASSES):
            starts = sorted([detection.timestamp for detection in [*ordered, *recovered]])
            boundaries = [*starts[1:], video_end]
            added = False
            for start, end in zip(starts, boundaries, strict=True):
                for missing in find_missing_match_starts(
                    start, end, round_banner_times, result_times, ko_times=ko_times
                ):
                    if round(missing, 2) in known:
                        continue
                    detection = self.matcher.build_detection_at(
                        video_path,
                        missing,
                        crop_region=self.detection_params.crop_region,
                        offsets_sec=RECOVERED_FRAME_OFFSETS_SEC,
                    )
                    if detection is None:
                        logger.warning("[ADR-073] 未検出試合のフレーム取得に失敗: %.2fs", missing)
                        continue
                    known.add(round(missing, 2))
                    recovered.append(detection)
                    added = True
                    logger.info(
                        "[ADR-073] 検出漏れの試合を復元: %.2fs（RESULT 画面と ROUND バナーから）",
                        missing,
                    )
            if not added:
                break

        if not recovered:
            return ordered
        return sorted([*ordered, *recovered], key=lambda detection: detection.timestamp)

    def _detect_and_recognize(
        self, video_id: str, video_path: str, message_data: dict[str, Any], video_intermediate_dir: Path
    ) -> tuple[list[MatchDetection], list[dict[str, Any]], list[dict[str, Any]]]:
        """
        動画から対戦を検出し、キャラクター認識を実行

        Returns:
            (detections, matches, chapters) のタプル
        """
        # 2. テンプレートマッチングで対戦シーンを検出
        logger.info("[2/6] Detecting match scenes...")

        # ADR-048: ゲージ計測器（同一デコードループに相乗りする）
        gauge_analyzer = None
        if self.detection_params.gauge_analysis and self.detection_params.gauge_analysis.enabled:
            gauge_analyzer = GaugeAnalyzer(self.detection_params.gauge_analysis, self.app_root)
        self.matcher.set_gauge_analyzer(gauge_analyzer)
        self.gauge_analyzer = gauge_analyzer
        self.gauge_result = None

        # ADR-049: カウンター計測器（同じデコードループに相乗りする）
        counter_analyzer = None
        if self.detection_params.counter_analysis and self.detection_params.counter_analysis.enabled:
            counter_analyzer = CounterAnalyzer(self.detection_params.counter_analysis, self.app_root)
        self.matcher.set_counter_analyzer(counter_analyzer)
        self.counter_analyzer = counter_analyzer
        self.counter_result = None

        detections = self.matcher.detect_matches(
            video_path=video_path,
            crop_region=self.detection_params.crop_region,
        )

        # ADR-073: Round 1 テンプレートのスコアが閾値に僅かに届かず検出漏れした試合を、
        # RESULT 画面（試合終了）と ROUND バナーの位置から復元する。
        # ラウンド分割より前に補うことで、ゲージ・カウンター・チャプターが揃う
        if gauge_analyzer is not None and detections:
            detections = self._recover_missing_matches(
                video_path,
                detections,
                gauge_analyzer.banner_times,
                self.matcher.result_timestamps,
                ko_times=gauge_analyzer.ko_times,
            )

        logger.info("Found %d matches", len(detections))
        self._save_detection_summary(video_id, video_intermediate_dir, detections)

        if not detections:
            logger.info("No matches found, skipping video")
            return detections, [], []

        # 3. Gemini APIでキャラクター認識（ADR-042: バッチ送信で1リクエストにまとめる）
        logger.info("[3/6] Recognizing characters (batch mode)...")
        matches: list[dict[str, Any]] = []
        chapters: list[dict[str, Any]] = []

        # フレームを先に全件保存
        frame_paths: list[Path] = []
        for i, detection in enumerate(detections, 1):
            frame_path = video_intermediate_dir / f"frame_{i:03d}_{int(detection.timestamp)}s.png"
            self.matcher.save_detection_frame(detection, str(frame_path))
            frame_paths.append(frame_path)

        # バッチ認識
        recognition_results = self.recognizer.recognize_from_frames([d.frame for d in detections])

        for i, (detection, frame_path, (normalized, raw)) in enumerate(
            zip(detections, frame_paths, recognition_results, strict=True), 1
        ):
            try:
                match_id = f"{video_id}_{int(detection.timestamp)}"

                match_data = {
                    "id": match_id,
                    "videoId": video_id,
                    "videoTitle": message_data.get("title", ""),
                    "videoPublishedAt": message_data.get("publishedAt", ""),
                    "startTime": int(detection.timestamp),
                    "player1": {
                        "character": normalized.get("1p", "Unknown"),
                        "characterRaw": raw.get("1p", ""),
                        "side": "left",
                        "result": None,
                    },
                    "player2": {
                        "character": normalized.get("2p", "Unknown"),
                        "characterRaw": raw.get("2p", ""),
                        "side": "right",
                        "result": None,
                    },
                    "detectedAt": datetime.utcnow().isoformat() + "Z",
                    "confidence": detection.confidence,
                    "templateMatchScore": detection.confidence,
                    "frameTimestamp": detection.frame_number,
                    "savedFramePath": str(frame_path),
                }
                matches.append(match_data)

                chapter = {
                    "startTime": int(detection.timestamp),
                    "title": f"{normalized.get('1p')} VS {normalized.get('2p')}",
                    "matchId": match_id,
                    "winner_side": detection.winner_side,
                }
                chapters.append(chapter)
                logger.info("  %s at %.1fs", chapter["title"], detection.timestamp)

            except Exception:
                logger.exception("Error processing recognition result for match %d", i)
                continue

        # ADR-069: ROUND バナーが 1 つしか無いチャプター（試合中のラウンド開始画面を
        # 試合開始と誤検出した過分割）を、同じカードの隣接チャプターに統合する。
        # ゲージ計測の前に補正することで、ラウンド分割も正しい試合範囲で行われる
        if gauge_analyzer is not None and chapters:
            merged_chapters, merged_removed = _merge_single_round_chapters(chapters, gauge_analyzer.banner_times)
            if merged_removed:
                removed_ids = {chapter.get("matchId") for chapter in merged_removed}
                logger.info(
                    "[ADR-069] 過分割されたチャプターを統合: %s",
                    ", ".join(f"{chapter.get('matchId')}({chapter.get('title')})" for chapter in merged_removed),
                )
                chapters = merged_chapters
                matches = [match for match in matches if match.get("id") not in removed_ids]
                detections = [
                    detection for detection in detections if f"{video_id}_{int(detection.timestamp)}" not in removed_ids
                ]

        # ADR-048: 検出済みの試合範囲でゲージ計測結果をラウンド単位に構築する
        if gauge_analyzer is not None and matches:
            self.gauge_result = gauge_analyzer.build(
                [(match["id"], float(match["startTime"])) for match in matches],
                characters={
                    match["id"]: {
                        side: (match.get(side) or {}).get("character") or ""
                        for side in ("player1", "player2")
                    }
                    for match in matches
                },
            )

        # ADR-049: カウンター計測結果をラウンド単位に構築する。
        # ラウンド境界は ADR-048 が検出した ROUND バナー時刻をそのまま使う
        if counter_analyzer is not None and matches:
            round_banner_times = gauge_analyzer.banner_times if gauge_analyzer is not None else []
            self.counter_result = counter_analyzer.build(
                [(match["id"], float(match["startTime"])) for match in matches],
                round_banner_times=round_banner_times,
            )

        return detections, matches, chapters

    def _reconcile_character_mismatch(
        self,
        chapters_with_result: list[dict[str, Any]],
        matches: list[dict[str, Any]],
    ) -> None:
        """Battlelog とキャラ認識が食い違う章を、フレーム単独再認識で補正する

        Gemini に複数フレームをまとめて送ると、フレーム間の対応を取り違えて
        1 枚ずつ別の試合の結果が返ることがある。その場合、以降の章のキャラが
        1 つずつずれて Battlelog とのマッチングも連鎖的に崩れる。
        Battlelog とマッチした章は正解が分かるので、食い違ったフレームだけを
        単独で再認識し、Battlelog のキャラと一致した場合のみ採用する。
        """
        import cv2

        by_id = {match.get("id"): match for match in matches}
        fixed = 0
        for chapter in chapters_with_result:
            if not chapter.get("matched"):
                continue
            expected = {
                self.character_normalizer.normalize(chapter.get("player1_character") or ""),
                self.character_normalizer.normalize(chapter.get("player2_character") or ""),
            }
            expected.discard("")
            if len(expected) != 2:
                continue

            match = by_id.get(chapter.get("matchId"))
            if not match:
                continue

            current = {
                self.character_normalizer.normalize((match.get("player1") or {}).get("character") or ""),
                self.character_normalizer.normalize((match.get("player2") or {}).get("character") or ""),
            }
            if current == expected:
                continue

            logger.warning(
                "[キャラ整合] %ss: 認識=%s / Battlelog=%s が不一致。フレームを再認識します",
                chapter.get("startTime"),
                " VS ".join(sorted(current)),
                " VS ".join(sorted(expected)),
            )

            frame_path = match.get("savedFramePath")
            frame = cv2.imread(frame_path) if frame_path else None
            if frame is None:
                logger.warning("  フレーム画像を読み込めないため再認識をスキップ: %s", frame_path)
                continue

            try:
                normalized, _raw = self.recognizer.recognize_from_frame(frame)
            except Exception:
                logger.exception("  再認識に失敗しました: %ss", chapter.get("startTime"))
                continue

            p1_char = self.character_normalizer.normalize(normalized.get("1p") or "")
            p2_char = self.character_normalizer.normalize(normalized.get("2p") or "")
            if {p1_char, p2_char} != expected:
                logger.warning(
                    "  再認識でも Battlelog と一致しません（%s VS %s）。認識値を保持します",
                    p1_char,
                    p2_char,
                )
                continue

            logger.info("  ✓ 再認識で一致: %ss: %s VS %s", chapter.get("startTime"), p1_char, p2_char)
            match["player1"]["character"] = p1_char
            match["player2"]["character"] = p2_char
            chapter["title"] = f"{p1_char} VS {p2_char}"
            fixed += 1

        if fixed:
            logger.info("[キャラ整合] %d 件のチャプターを再認識で修正しました", fixed)

    def _apply_match_results(self, matches: list[dict[str, Any]], chapters_with_result: list[dict[str, Any]]) -> None:
        """
        マッチデータに結果情報を反映（Battlelog + RESULT検出）
        """
        chapter_map = {ch.get("matchId"): ch for ch in chapters_with_result}
        for match in matches:
            match_id = match.get("id")
            if match_id not in chapter_map:
                continue

            chapter = chapter_map[match_id]

            # 1. Battlelog マッピング結果から result を取得
            if chapter.get("player1_result"):
                match["player1"]["result"] = chapter.get("player1_result")
            if chapter.get("player2_result"):
                match["player2"]["result"] = chapter.get("player2_result")

            # 2. RESULT 検出結果から result を推定
            if match["player1"]["result"] is None:
                winner_side = chapter.get("winner_side")
                if winner_side:
                    if winner_side == "player1":
                        match["player1"]["result"] = "win"
                        match["player2"]["result"] = "loss"
                    elif winner_side == "player2":
                        match["player1"]["result"] = "loss"
                        match["player2"]["result"] = "win"
                    logger.info(
                        "Set result from RESULT detection for matchId=%s: winner_side=%s",
                        match_id,
                        winner_side,
                    )

    def _save_to_storage(
        self,
        video_id: str,
        message_data: dict[str, Any],
        chapters_with_result: list[dict[str, Any]],
        matches: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """
        データを R2 またはローカルストレージに保存

        Returns:
            生成された video_data
        """
        video_data = {
            "videoId": video_id,
            "title": message_data.get("title", ""),
            "channelId": message_data.get("channelId", ""),
            "channelTitle": message_data.get("channelTitle", ""),
            "publishedAt": message_data.get("publishedAt", ""),
            "processedAt": datetime.utcnow().isoformat() + "Z",
            "chapters": chapters_with_result,
            "detectionStats": {
                "totalFrames": 0,
                "matchedFrames": len(chapters_with_result),
            },
        }

        if self.enable_r2 and self.r2_uploader:
            logger.info("[5/6] Uploading JSON data to R2...")
            self.r2_uploader.upload_json(video_data, f"videos/{video_id}.json")

            # Battlelog メタデータを matches に追加
            chapter_map = {ch.get("matchId"): ch for ch in chapters_with_result}
            for match in matches:
                match_id = match.get("id")
                if match_id in chapter_map:
                    chapter = chapter_map[match_id]
                    match["battlelogMatched"] = chapter.get("matched", False)
                    match["battlelogConfidence"] = chapter.get("confidence", "low")
                    match["battlelogReplayId"] = chapter.get("replay_id")
                    match["battlelogTimeDiff"] = chapter.get("time_difference_seconds")

            # アップロード
            for match in matches:
                self.r2_uploader.upload_json(match, f"matches/{match['id']}.json")

            logger.info("[6/6] Updating Parquet files...")
            self.r2_uploader.update_parquet_table([video_data], "videos.parquet", video_id=video_id)
            self.r2_uploader.update_parquet_table(matches, "matches.parquet", video_id=video_id)
        else:
            logger.info("[5/6] R2 upload disabled (ENABLE_R2=false)")
            logger.info("[6/6] Skipping Parquet update")

            import json

            output_dir = Path("./output")
            output_dir.mkdir(exist_ok=True)

            video_json_path = output_dir / f"{video_id}_video.json"
            with open(video_json_path, "w", encoding="utf-8") as f:
                json.dump(video_data, f, ensure_ascii=False, indent=2)
            logger.info("   Saved video data: %s", video_json_path)

            matches_json_path = output_dir / f"{video_id}_matches.json"
            with open(matches_json_path, "w", encoding="utf-8") as f:
                json.dump(matches, f, ensure_ascii=False, indent=2)
            logger.info("   Saved matches data: %s", matches_json_path)

        return video_data

    def _save_gauge_data(
        self,
        video_id: str,
        matches: list[dict[str, Any]],
        chapters_with_result: list[dict[str, Any]],
        video_intermediate_dir: Path,
    ) -> None:
        """ゲージ計測結果を中間ファイル・R2・round_stats.parquet に保存する（ADR-048）

        - 中間ファイル: gauges/gauges.json, gauges/gauges_samples.csv, gauges/roi/*.png
        - R2: gauges/{match_id}.json（Web詳細表示用）と round_stats.parquet（集計用）
        - Battlelog の round_results とラウンド数を突合する（ADR-048 決定4）
        """
        import json

        if not self.gauge_analyzer or not self.gauge_result:
            logger.info("[Gauge] No gauge data to save")
            return

        # ラウンド数の検証（Battlelog round_results との突合）
        chapter_map = {chapter.get("matchId"): chapter for chapter in chapters_with_result}
        for match_id, match_gauges in (self.gauge_result.get("matches") or {}).items():
            chapter = chapter_map.get(match_id) or {}
            expected = chapter.get("round_count")
            detected = len(match_gauges.get("rounds", []))
            match_gauges["detectedRoundCount"] = detected
            match_gauges["battlelogRoundCount"] = expected
            match_gauges["roundCountMatch"] = None if expected is None else detected == expected
            # ADR-051: 試合の勝敗をゲージ詳細 JSON にも保持（未マッチ時は None）
            match_gauges["player1Result"] = chapter.get("player1_result")
            match_gauges["player2Result"] = chapter.get("player2_result")
            if expected is not None and detected != expected:
                logger.warning(
                    "[Gauge] round count mismatch for %s: detected=%d battlelog=%d",
                    match_id,
                    detected,
                    expected,
                )

        # 中間ファイル（目視検証用、ADR-048 決定7）
        gauge_dir = video_intermediate_dir / "gauges"
        gauge_dir.mkdir(parents=True, exist_ok=True)
        json_path = gauge_dir / "gauges.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(self.gauge_result, f, ensure_ascii=False, indent=2)
        logger.info("✅ Saved gauge analysis: %s", json_path)
        self.gauge_analyzer.write_samples_csv(gauge_dir / "gauges_samples.csv")
        self.gauge_analyzer.save_snapshots(gauge_dir / "roi")

        # 集計用の行（round_stats.parquet）。カウンター計測結果（ADR-049）とラウンド勝敗（ADR-051）も同じ行にマージする
        counter_result = getattr(self, "counter_result", None)
        round_results_by_match = {
            chapter["matchId"]: {
                "player1": chapter.get("player1_round_results") or [],
                "player2": chapter.get("player2_round_results") or [],
            }
            for chapter in chapters_with_result
            if chapter.get("matchId")
            and (chapter.get("player1_round_results") is not None or chapter.get("player2_round_results") is not None)
        }
        stats_rows = build_round_stats_rows(
            self.gauge_result,
            matches,
            counter_result=counter_result,
            round_results_by_match=round_results_by_match,
        )

        # ADR-050: 体力の実数値計算に使う最大体力表の確認（未知キャラは警告）
        health_table = load_character_health(str(default_health_path(app_root)))
        health_table.warn_unknown(
            {(match.get(side) or {}).get("character") for match in matches for side in ("player1", "player2")}
        )
        stats_preview_path = gauge_dir / "round_stats_preview.json"
        with open(stats_preview_path, "w", encoding="utf-8") as f:
            json.dump(stats_rows, f, ensure_ascii=False, indent=2)

        if self.enable_r2 and self.r2_uploader:
            for match_id, match_gauges in (self.gauge_result.get("matches") or {}).items():
                self.r2_uploader.upload_json({"videoId": video_id, **match_gauges}, f"gauges/{match_id}.json")

            # ADR-050: Web 側で実 HP を計算するため、最大体力表を R2 にも配置する（単一ソース）
            health_path = default_health_path(app_root)
            if health_path.exists():
                try:
                    with open(health_path, encoding="utf-8") as f:
                        self.r2_uploader.upload_json(json.load(f), "config/character_health.json")
                except Exception:
                    logger.exception("[Health] 最大体力表のアップロードに失敗しました: %s", health_path)

            # ラウンド統計が無い試合はラウンドが検出できていないため、その videoId の既存行だけ削除する
            if stats_rows:
                self.r2_uploader.update_parquet_table(stats_rows, "round_stats.parquet", video_id=video_id)
        else:
            logger.info("[Gauge] R2 upload disabled (ENABLE_R2=false): %s", stats_preview_path)

        logger.info("[Gauge] Saved %d round stat rows", len(stats_rows))

    def _save_counter_data(self, video_id: str, video_intermediate_dir: Path) -> None:
        """カウンター計測結果を中間ファイルに保存する（ADR-049 決定11）

        - intermediate/{video_id}/counters/counters.json（ラウンド別回数と ON 区間）
        - intermediate/{video_id}/counters/counters_samples.csv（スコア時系列）
        - intermediate/{video_id}/counters/banners/*.png（バナー切り出し画像）

        回数のみを round_stats.parquet に保存する（決定8）ため、R2 への個別 JSON は行わない。
        """
        if not self.counter_analyzer or not self.counter_result:
            logger.info("[Counter] No counter data to save")
            return

        counter_dir = video_intermediate_dir / "counters"
        self.counter_analyzer.write_events_json(counter_dir / "counters.json", self.counter_result)
        self.counter_analyzer.write_samples_csv(counter_dir / "counters_samples.csv")
        self.counter_analyzer.save_snapshots(counter_dir / "banners")

        total = {side: {"counter": 0, "punish": 0} for side in ("player1", "player2")}
        for match_data in (self.counter_result.get("matches") or {}).values():
            for round_data in match_data.get("rounds", []):
                for side in ("player1", "player2"):
                    payload = round_data.get(side) or {}
                    total[side]["counter"] += int(payload.get("counterCount") or 0)
                    total[side]["punish"] += int(payload.get("punishCounterCount") or 0)
        logger.info(
            "[Counter] videoId=%s totals: player1 counter=%d punish=%d / player2 counter=%d punish=%d",
            video_id,
            total["player1"]["counter"],
            total["player1"]["punish"],
            total["player2"]["counter"],
            total["player2"]["punish"],
        )

    def process_video(self, message_data: dict[str, Any], *, skip_download_if_exists: bool = False) -> None:
        """
        動画処理のメインフロー

        検出と同時にゲージ（ADR-048）・カウンター（ADR-049）を同じデコードループで
        計測するため、動画の走査は 1 回だけ行われる。

        Args:
            message_data: Pub/Subメッセージデータ（videoId / title / publishedAt）
            skip_download_if_exists: 既にダウンロード済みのファイルがあれば再利用する
        """
        video_id = message_data.get("videoId")
        if not video_id:
            logger.error("videoId not found in message")
            return

        logger.info("=" * 60)
        logger.info("Processing video: %s", video_id)
        logger.info("Title: %s", message_data.get("title", "N/A"))
        logger.info("=" * 60)

        # 0. Firestoreで処理済みかチェック
        if self.firestore and self.firestore.is_completed(video_id):
            logger.info("Video already completed, skipping")
            logger.info("=" * 60)
            return

        if self.firestore:
            self.firestore.update_status(video_id, FirestoreClient.STATUS_PROCESSING)
        video_intermediate_dir = self.intermediate_dir / video_id
        video_intermediate_dir.mkdir(parents=True, exist_ok=True)

        try:
            # 1. 動画ダウンロード
            logger.info("[1/6] Downloading video...")
            video_path = self.downloader.download(video_id, skip_if_exists=skip_download_if_exists)
            logger.info("Downloaded: %s", video_path)

            # 2-3. 検出・認識
            detections, matches, chapters = self._detect_and_recognize(
                video_id, video_path, message_data, video_intermediate_dir
            )
            if not matches:
                logger.info("No matches found, skipping video")
                return

            # 4. Battlelog マッピング
            chapters_with_result = self._run_battlelog_matching(video_id, chapters, message_data.get("publishedAt", ""))

            # 4.05 キャラ整合チェック（バッチ認識のフレーム取り違え対策）
            self._reconcile_character_mismatch(chapters_with_result, matches)

            # 4.1 YouTube チャプター更新
            # Battlelog のキャラクター名を反映した後に行う（ADR-067）。
            # 認識誤りや救済候補の採用でタイトルが Battlelog に揃うため
            logger.info("[4/6] Updating YouTube chapters...")
            self.youtube_updater.update_video_description(video_id, chapters_with_result)

            # マッチ結果を反映
            self._apply_match_results(matches, chapters_with_result)

            # 4.6. Battlelog Parquet 更新（キャッシュ更新後に自動実行）
            if self.sf6_player_id:
                _update_battlelog_parquet(
                    battlelog_cache_db=self.battlelog_cache_db,
                    r2_uploader=self.r2_uploader,
                )

            # 5-6. ストレージ保存
            video_data = self._save_to_storage(video_id, message_data, chapters_with_result, matches)

            # ADR-048: ゲージ計測結果の保存（中間ファイル・R2・round_stats.parquet）
            self._save_gauge_data(video_id, matches, chapters_with_result, video_intermediate_dir)

            # ADR-049: カウンター計測結果の中間ファイル保存（回数は round_stats に含まれる）
            self._save_counter_data(video_id, video_intermediate_dir)

            # ADR-055: データマニフェストを更新（全 Parquet のアップロード完了後）
            if self.enable_r2 and self.r2_uploader:
                try:
                    self.r2_uploader.publish_manifest()
                except Exception:
                    logger.exception("データマニフェストの更新に失敗しました（処理は継続します）")

            # 最終結果を保存
            self._save_final_results(video_id, video_intermediate_dir, video_data, matches, chapters_with_result)
            # 検出直後に保存した detection_summary.json を RESULT 検出情報付きで更新する
            self._save_detection_summary(video_id, video_intermediate_dir, detections, chapters_with_result)

            if self.firestore:
                self.firestore.update_status(video_id, FirestoreClient.STATUS_COMPLETED)

            logger.info("")
            logger.info("✅ Successfully processed video: %s", video_id)
            logger.info("   - Detected %d matches", len(matches))
            logger.info("   - Created %d chapters", len(chapters))
            logger.info("   - Intermediate files saved to: %s", video_intermediate_dir)
            if self.enable_r2:
                logger.info("   - Uploaded to R2")
            else:
                logger.info("   - Saved locally to ./output/")

        except Exception as e:
            if self.firestore:
                self.firestore.update_status(video_id, FirestoreClient.STATUS_FAILED, error_message=str(e))
            logger.error("")
            logger.exception("❌ Error processing video %s", video_id)

    def run_once(self) -> None:
        """Firestoreのqueued動画を取得して処理（1回実行）"""
        logger.info("Querying queued videos from Firestore...")
        queued_videos = self.firestore.get_queued_videos()

        if not queued_videos:
            logger.info("No queued videos found in Firestore")
            return

        logger.info("Found %d queued video(s) to process", len(queued_videos))
        for video in queued_videos:
            self.process_video(video)

    def run_forever(self) -> None:
        """Firestoreをポーリングして常駐処理"""
        import time

        poll_interval_sec = int(os.environ.get("POLL_INTERVAL_SEC", "300"))
        logger.info("Starting Firestore polling mode (interval: %ds)...", poll_interval_sec)

        while True:
            try:
                self.run_once()
            except Exception:
                logger.exception("Error during polling cycle")
            logger.info("Sleeping %ds before next poll...", poll_interval_sec)
            time.sleep(poll_interval_sec)

    def _save_detection_summary(
        self,
        video_id: str,
        output_dir: Path,
        detections: list[MatchDetection],
        chapters: list[dict[str, Any]] | None = None,
    ) -> None:
        """
        検出結果のサマリーを保存

        Args:
            video_id: YouTube動画ID
            output_dir: 出力ディレクトリ
            detections: 検出結果リスト
            chapters: チャプター情報（RESULT検出情報を含む）
        """
        import json

        # 検出情報を構築
        detection_list = []
        for i, det in enumerate(detections, 1):
            det_entry = {
                "index": i,
                "timestamp": det.timestamp,
                "frameNumber": det.frame_number,
                "confidence": det.confidence,
            }

            # 対応するチャプターのRESULT検出情報を追加
            if chapters:
                for chapter in chapters:
                    if abs(chapter.get("startTime", 0) - det.timestamp) < 1.0:  # 1秒以内なら対応
                        if "result_detection" in chapter:
                            det_entry["result_detection"] = chapter["result_detection"]
                        break

            detection_list.append(det_entry)

        summary = {
            "videoId": video_id,
            "detectedAt": datetime.utcnow().isoformat() + "Z",
            "totalDetections": len(detections),
            "detections": detection_list,
        }

        summary_path = output_dir / "detection_summary.json"
        with open(summary_path, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

        logger.info("   Saved detection summary: %s", summary_path)

    def _save_final_results(
        self,
        video_id: str,
        output_dir: Path,
        video_data: dict[str, Any],
        matches: list[dict[str, Any]],
        chapters: list[dict[str, Any]],
    ) -> None:
        """
        最終結果を中間ファイルとして保存

        Args:
            video_id: YouTube動画ID
            output_dir: 出力ディレクトリ
            video_data: 動画メタデータ
            matches: 対戦データリスト
            chapters: チャプターリスト
        """
        import json

        # 動画データ
        video_path = output_dir / "video_data.json"
        with open(video_path, "w", encoding="utf-8") as f:
            json.dump(video_data, f, ensure_ascii=False, indent=2)

        # 対戦データ
        matches_path = output_dir / "matches.json"
        with open(matches_path, "w", encoding="utf-8") as f:
            json.dump(matches, f, ensure_ascii=False, indent=2)

        # チャプターデータ
        chapters_path = output_dir / "chapters.json"
        with open(chapters_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "videoId": video_id,
                    "chapters": chapters,
                },
                f,
                ensure_ascii=False,
                indent=2,
            )

        logger.info("   Saved final results:")
        logger.info("     - %s", video_path)
        logger.info("     - %s", matches_path)
        logger.info("     - %s", chapters_path)

    async def _fetch_battlelog_replays(self, player_id: str, build_id: str, auth_cookie: str):
        """
        Battlelog からリプレイリストを取得（キャッシング付き）
        """
        cache_manager = BattlelogCacheManager(db_path=self.battlelog_cache_db)
        collector = BattlelogCollector(build_id=build_id, auth_cookie=auth_cookie, cache=cache_manager)
        replays = await collector.get_replay_list_incremental(player_id=player_id)
        logger.info(f"  Fetched {len(replays)} replays from Battlelog (cached + new)")
        return replays

    def _round_banner_times(self) -> list[float]:
        """計測済みの ROUND バナー時刻（ADR-067 のラウンド数照合に使う）"""
        if self.gauge_analyzer is None:
            return []
        return self.gauge_analyzer.banner_times

    def _match_chapters_with_battlelog_replays(
        self,
        chapters: list[dict[str, Any]],
        replays: list[dict[str, Any]],
        video_published_at: str,
        round_banner_times: list[float] | None = None,
    ) -> list[dict[str, Any]]:
        """
        チャプターをBattlelogリプレイと照合

        round_banner_times を渡すと、チャプター区間ごとの ROUND バナー数を
        動画側のラウンド数としてマッチングに使う（ADR-067）。
        """
        sorted_chapters = sorted(chapters, key=lambda c: c.get("startTime", 0))
        sorted_replays = sorted(replays, key=lambda r: r.get("uploaded_at", 0))
        used_replay_ids = set()
        expected_round_counts = _expected_round_counts(sorted_chapters, round_banner_times or [])

        enriched_chapters = []
        for index, chapter in enumerate(sorted_chapters):
            result = self.battlelog_matcher.match_chapter_with_battlelog(
                chapter,
                sorted_replays,
                video_published_at,
                used_replay_ids,
                tolerance_seconds=600,
                expected_round_count=expected_round_counts[index],
            )
            if result.get("matched") and result.get("replay_id"):
                used_replay_ids.add(result["replay_id"])
            enriched_chapter = {**chapter, **result}
            # Battlelog と一致したチャプターは、キャラクター名を Battlelog の表記に揃える（ADR-067）。
            # 救済候補（キャラ不一致）を採用した場合や認識誤りがあっても、
            # チャプタータイトルとバトルログのデータが食い違わないようにする
            if result.get("matched") and result.get("player1_character") and result.get("player2_character"):
                p1_display = self.character_normalizer.normalize(result["player1_character"])
                p2_display = self.character_normalizer.normalize(result["player2_character"])
                new_title = f"{p1_display} VS {p2_display}"
                if new_title != enriched_chapter.get("title"):
                    logger.info(
                        "  チャプタータイトルを Battlelog に合わせて修正: %ss: %s → %s",
                        chapter.get("startTime"),
                        enriched_chapter.get("title"),
                        new_title,
                    )
                    enriched_chapter["title"] = new_title
            enriched_chapters.append(enriched_chapter)

        matched_count = sum(1 for c in enriched_chapters if c.get("matched"))
        logger.info(
            f"  Matched {matched_count}/{len(enriched_chapters)} chapters "
            f"({matched_count * 100 // len(enriched_chapters) if enriched_chapters else 0}%)"
        )
        return enriched_chapters

    def _rerecognize_unmatched_chapters(
        self,
        chapters_with_result: list[dict[str, Any]],
        replays: list[dict[str, Any]],
        video_published_at: str,
        video_id: str,
    ) -> list[dict[str, Any]]:
        """
        Battlelog未マッチチャプターに対して画像前処理+再認識を実施（ADR-033）
        タイトル変更があった場合はBattlelogマッチング全体を再実行する（ADR-041）

        トリガー条件（すべて満たす）:
        1. matched == False
        2. キャラクター名が有効（UNKNOWN_CHARACTER でない）
        3. 対応するフレーム画像が中間ファイルに存在する

        Args:
            chapters_with_result: Battlelogマッチング済みチャプターリスト
            replays: Battlelogリプレイリスト（再マッチング用）
            video_published_at: 動画公開日時（ISO 8601）
            video_id: YouTube動画ID

        Returns:
            再認識結果を反映したチャプターリスト
        """
        video_intermediate_dir = self.intermediate_dir / video_id
        rerecognition_method = "negative"

        # index -> new_title: タイトルが変更されたチャプターを追跡
        updated_titles: dict[int, str] = {}

        rerecognized_count = 0

        for i, chapter in enumerate(chapters_with_result):
            # トリガー条件1: matched == False
            if chapter.get("matched", False):
                continue

            title = chapter.get("title", "")
            start_time = chapter.get("startTime", 0)

            # トリガー条件2: 有効なキャラクター名が含まれている
            if UNKNOWN_CHARACTER in title:
                continue

            # トリガー条件3: フレーム画像が存在する
            # フレーム画像のパスを検索（frame_{index}_{timestamp}s.png 形式）
            frame_path = self._find_frame_image(video_intermediate_dir, start_time)
            if not frame_path:
                logger.debug("  再認識スキップ %ds: フレーム画像なし", start_time)
                continue

            # フレーム画像を読み込み
            import cv2  # main.pyではcv2を通常使わないためローカルインポート

            frame = cv2.imread(str(frame_path))
            if frame is None:
                logger.warning("  再認識スキップ %ds: フレーム画像読み込み失敗: %s", start_time, frame_path)
                continue

            # 前処理適用+Gemini API再認識
            try:
                normalized, _raw = self.recognizer.recognize_with_preprocessing(frame, method=rerecognition_method)
            except Exception:
                logger.exception("  再認識失敗 %ds", start_time)
                continue

            rerecognized_count += 1
            new_title = f"{normalized.get('1p')} VS {normalized.get('2p')}"

            # 認識結果が元と同じなら改善なし
            if new_title == title:
                logger.info("  再認識 %ds: 結果同一 (%s) → スキップ", start_time, title)
                continue

            logger.info("  再認識 %ds: %s → %s", start_time, title, new_title)
            updated_titles[i] = new_title

        if rerecognized_count > 0:
            logger.info("  再認識実施: %d件", rerecognized_count)

        # タイトル変更なし → そのまま返す
        if not updated_titles:
            return chapters_with_result

        # タイトル変更あり → 全チャプターで再マッチング（ADR-041）
        # 初回マッチングで誤認識チャプターの「穴」を埋めるように割り当てられた
        # replay_idが残ったまま再マッチすると誤割り当てが継続するため、
        # used_replay_ids をリセットして最初から照合し直す。
        logger.info("  %d件のタイトル変更 → Battlelogマッチング全体を再実行", len(updated_titles))

        # 再認識済みタイトルを反映したチャプターリストを構築（Battlelog結果フィールドをリセット）
        base_chapters = []
        for i, chapter in enumerate(chapters_with_result):
            base: dict[str, Any] = {
                "startTime": chapter["startTime"],
                "title": updated_titles.get(i, chapter["title"]),
                "matchId": chapter.get("matchId"),
                "winner_side": chapter.get("winner_side"),
            }
            if i in updated_titles:
                base["rerecognized"] = True
                base["original_title"] = chapter["title"]
                base["rerecognition_method"] = rerecognition_method
            base_chapters.append(base)

        return self._match_chapters_with_battlelog_replays(
            base_chapters, replays, video_published_at, self._round_banner_times()
        )

    def _find_frame_image(self, video_intermediate_dir: Path, start_time: int) -> Path | None:
        """
        中間ファイルからフレーム画像を検索

        Args:
            video_intermediate_dir: 動画の中間ファイルディレクトリ
            start_time: チャプターの開始時刻（秒）

        Returns:
            フレーム画像のパス、存在しない場合はNone
        """
        # frame_{index:03d}_{timestamp}s.png のパターンで検索
        for frame_file in video_intermediate_dir.glob(f"frame_*_{start_time}s.png"):
            return frame_file
        return None

    def _run_battlelog_matching(
        self, video_id: str, chapters: list[dict[str, Any]], video_published_at: str
    ) -> list[dict[str, Any]]:
        """
        Battlelog マッピング実行（オプショナル）

        Args:
            video_id: YouTube動画ID
            chapters: チャプターリスト
            video_published_at: 動画公開日時（ISO 8601）

        Returns:
            Battlelog データを含むチャプターリスト（マッピング失敗時は元のリスト）
        """
        if not self.sf6_player_id:
            logger.info("[4.5/6] SF6_PLAYER_ID not set, skipping Battlelog matching")
            return chapters

        auth_cookie = os.environ.get("BUCKLER_ID_COOKIE")
        if not auth_cookie:
            logger.warning("[4.5/6] BUCKLER_ID_COOKIE not set, skipping Battlelog matching")
            return chapters

        try:
            logger.info("[4.5/6] Running Battlelog matching...")
            import asyncio

            async def get_build_id():
                site_client = BattlelogSiteClient()
                return await site_client.get_build_id()

            build_id = asyncio.run(get_build_id())
            logger.info(f"  buildId: {build_id[:20]}...")

            replays = asyncio.run(self._fetch_battlelog_replays(self.sf6_player_id, build_id, auth_cookie))
            chapters_with_result = self._match_chapters_with_battlelog_replays(
                chapters, replays, video_published_at, self._round_banner_times()
            )

            # ADR-033: 未マッチチャプターに対して画像前処理+再認識を実施
            unmatched_count = sum(1 for c in chapters_with_result if not c.get("matched", False))
            if unmatched_count > 0:
                logger.info("[4.5.1/6] Running rerecognition for %d unmatched chapters...", unmatched_count)
                chapters_with_result = self._rerecognize_unmatched_chapters(
                    chapters_with_result,
                    replays,
                    video_published_at,
                    video_id,
                )

            return chapters_with_result

        except Exception as e:
            logger.error(f"Battlelog マッピング失敗: {e}")
            logger.warning("  Proceeding without Battlelog data")
            return chapters


# ====================
# Battlelog Parquet パイプライン
# ====================


def _update_battlelog_parquet(
    battlelog_cache_db: str,
    r2_uploader: "R2Uploader | None",
    output_dir: Path = Path("./output"),
) -> None:
    """
    Battlelog キャッシュを Parquet に変換し、R2 にアップロードする

    キャッシュ更新後に呼び出すことで、Web UI のマッチアップチャートを最新化する。
    失敗してもメインフローをブロックしない。

    Args:
        battlelog_cache_db: SQLite キャッシュ DB のパス
        r2_uploader: R2Uploader インスタンス（None の場合はローカル保存のみ）
        output_dir: Parquet ファイルの出力先ディレクトリ
    """
    try:
        from scripts.convert_battlelog_to_parquet import (
            convert_battlelog_to_parquet,
            get_battlelog_replays_schema,
        )

        parquet_path = output_dir / "battlelog_replays.parquet"
        logger.info("Battlelog Parquet 更新: %s → %s", battlelog_cache_db, parquet_path)

        count = convert_battlelog_to_parquet(
            db_path=battlelog_cache_db,
            output_path=str(parquet_path),
        )

        if count == 0:
            logger.warning("Battlelog Parquet: 変換対象のレコードがありません")
            return

        logger.info("Battlelog Parquet: %d 件を変換しました", count)

        if r2_uploader:
            import pyarrow.parquet as pq

            table = pq.read_table(str(parquet_path))
            r2_uploader.upload_parquet(
                table.to_pylist(),
                "battlelog_replays.parquet",
                schema=get_battlelog_replays_schema(),
            )
            logger.info("Battlelog Parquet: R2 にアップロードしました (%d rows)", count)
            # ADR-055: battlelog_replays.parquet の変更を manifest に反映する
            r2_uploader.publish_manifest()
        else:
            logger.info("Battlelog Parquet: ローカルに保存しました: %s", parquet_path)

    except Exception:
        logger.exception("Battlelog Parquet 更新に失敗しました（メインフローは継続します）")


# ====================
# 中間ファイル管理ヘルパー関数
# ====================


def _initialize_result_screen_detector(app_root: Path, detection_params) -> "ResultScreenDetector | None":
    """
    RESULT画面検出器を初期化（共通ロジック）

    Args:
        app_root: アプリケーションルートディレクトリ
        detection_params: 検出パラメータオブジェクト

    Returns:
        ResultScreenDetector インスタンス、または初期化失敗時は None
    """
    if not detection_params.result_detection.enabled:
        logger.info("⚠️ Result detection disabled in config")
        return None

    # テンプレートパスを相対パスから絶対パスに変換
    result_template_paths = [app_root / Path(p) for p in detection_params.result_detection.result_template_paths]
    win_template_paths = [app_root / Path(p) for p in detection_params.result_detection.win_template_paths]

    # 最初の有効なテンプレートペアを使用
    result_template_path = None
    win_template_path = None
    for rtp, wtp in zip(result_template_paths, win_template_paths, strict=False):
        if rtp.exists() and wtp.exists():
            result_template_path = rtp
            win_template_path = wtp
            break

    if not (result_template_path and win_template_path):
        logger.warning("⚠️ Result screen templates not found, skipping ResultScreenDetector initialization")
        return None

    try:
        detector = ResultScreenDetector(
            result_template_paths=[str(result_template_path)],
            win_template_paths=[str(win_template_path)],
            result_threshold=detection_params.result_detection.result_threshold,
            win_threshold=detection_params.result_detection.win_threshold,
            result_screen_search_region=detection_params.result_detection.result_screen_search_region,
            win_text_search_region=detection_params.result_detection.win_text_search_region,
        )
        logger.info("✅ ResultScreenDetector initialized with config parameters")
        return detector
    except Exception as e:
        logger.warning(f"⚠️ Failed to initialize ResultScreenDetector: {e}")
        return None


def get_intermediate_dir(video_id: str) -> Path:
    """
    動画IDの中間ファイルディレクトリを取得

    Args:
        video_id: YouTube動画ID

    Returns:
        中間ファイルディレクトリのPath
    """
    base_dir = Path(os.environ.get("INTERMEDIATE_DIR", "./intermediate"))
    video_dir = base_dir / video_id
    video_dir.mkdir(parents=True, exist_ok=True)
    return video_dir


def save_detection_results(
    video_id: str, detections: list[MatchDetection], video_path: str, chapters: list[dict[str, Any]] | None = None
) -> Path:
    """
    検出結果を中間ファイルに保存

    Args:
        video_id: YouTube動画ID
        detections: 検出結果リスト
        video_path: 処理した動画ファイルのパス
        chapters: チャプター情報（RESULT検出情報を含む）

    Returns:
        保存先ディレクトリのPath
    """
    import json

    output_dir = get_intermediate_dir(video_id)

    # 検出サマリーを保存
    detection_list = []
    for i, det in enumerate(detections, 1):
        det_entry = {
            "index": i,
            "timestamp": det.timestamp,
            "frameNumber": det.frame_number,
            "confidence": det.confidence,
        }

        # 対応するチャプターのRESULT検出情報を追加
        if chapters:
            for chapter in chapters:
                if abs(chapter.get("startTime", 0) - det.timestamp) < 1.0:  # 1秒以内なら対応
                    if "result_detection" in chapter:
                        det_entry["result_detection"] = chapter["result_detection"]
                    break

        detection_list.append(det_entry)

    summary = {
        "videoId": video_id,
        "videoPath": video_path,
        "detectedAt": datetime.utcnow().isoformat() + "Z",
        "totalDetections": len(detections),
        "detections": detection_list,
    }

    summary_path = output_dir / "detection_summary.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    logger.info("✅ Saved detection summary: %s", summary_path)

    # 検出フレーム画像を保存
    # TemplateMatcher.save_detection_frame は静的メソッドなので、パラメータ不要
    for i, detection in enumerate(detections, 1):
        frame_path = output_dir / f"frame_{i:03d}_{int(detection.timestamp)}s.png"
        TemplateMatcher.save_detection_frame(detection, str(frame_path))

    logger.info("✅ Saved %d detection frames to: %s", len(detections), output_dir)

    return output_dir


def load_detection_results(video_id: str) -> tuple[list[MatchDetection], str] | None:
    """
    中間ファイルから検出結果を読み込み

    Args:
        video_id: YouTube動画ID

    Returns:
        (検出結果リスト, 動画パス) のタプル、ファイルが存在しない場合はNone
    """
    import json

    import cv2

    output_dir = get_intermediate_dir(video_id)
    summary_path = output_dir / "detection_summary.json"

    if not summary_path.exists():
        return None

    with open(summary_path, encoding="utf-8") as f:
        summary = json.load(f)

    detections = []
    for det_info in summary["detections"]:
        # フレーム画像を読み込み
        frame_path = output_dir / f"frame_{det_info['index']:03d}_{int(det_info['timestamp'])}s.png"
        if not frame_path.exists():
            logger.warning("Frame image not found: %s", frame_path)
            continue

        frame = cv2.imread(str(frame_path))
        if frame is None:
            logger.warning("Failed to load frame: %s", frame_path)
            continue

        detection = MatchDetection(
            frame=frame,
            timestamp=det_info["timestamp"],
            frame_number=det_info["frameNumber"],
            confidence=det_info["confidence"],
        )
        detections.append(detection)

    video_path = summary.get("videoPath", "")
    logger.info("✅ Loaded %d detections from: %s", len(detections), output_dir)

    return detections, video_path


def update_chapters_titles_from_rerecognition(
    video_id: str, chapters_with_result: list[dict[str, Any]]
) -> None:
    """
    再認識でタイトルが変更されたチャプターを chapters.json に反映する

    chapters_with_result に "rerecognized": True のエントリがある場合のみ
    chapters.json の対応エントリのタイトルを上書きする。

    Args:
        video_id: YouTube動画ID
        chapters_with_result: Battlelogマッチング済みチャプターリスト
    """
    import json

    rerecognized = {ch["startTime"]: ch["title"] for ch in chapters_with_result if ch.get("rerecognized")}
    if not rerecognized:
        return

    output_dir = get_intermediate_dir(video_id)
    chapters_path = output_dir / "chapters.json"
    if not chapters_path.exists():
        return

    with open(chapters_path, encoding="utf-8") as f:
        chapters_data = json.load(f)

    updated = False
    for chapter in chapters_data["chapters"]:
        start_time = chapter.get("startTime")
        if start_time in rerecognized:
            old_title = chapter["title"]
            new_title = rerecognized[start_time]
            chapter["title"] = new_title
            # normalized/raw も新しいタイトルに合わせて更新
            parts = new_title.split(" VS ")
            if len(parts) == 2:
                chapter["normalized"] = {"1p": parts[0], "2p": parts[1]}
                chapter["raw"] = {"1p": parts[0], "2p": parts[1]}
            logger.info("  chapters.json 更新 %ds: %s → %s", start_time, old_title, new_title)
            updated = True

    if updated:
        with open(chapters_path, "w", encoding="utf-8") as f:
            json.dump(chapters_data, f, ensure_ascii=False, indent=2)
        logger.info("✅ Updated chapters.json with rerecognition results: %s", chapters_path)


def save_recognition_results(
    video_id: str, detections: list[MatchDetection], results: list[tuple[dict[str, str], dict[str, str]]]
) -> None:
    """
    認識結果を中間ファイルに保存

    Args:
        video_id: YouTube動画ID
        detections: 検出結果リスト
        results: 認識結果リスト
    """
    import json

    output_dir = get_intermediate_dir(video_id)

    chapters = []
    for i, (detection, (normalized, raw)) in enumerate(zip(detections, results, strict=False), 1):
        chapter = {
            "index": i,
            "startTime": int(detection.timestamp),
            "title": f"{normalized.get('1p')} VS {normalized.get('2p')}",
            "normalized": normalized,
            "raw": raw,
            "confidence": detection.confidence,
            "winner_side": detection.winner_side,
        }
        chapters.append(chapter)

    # totalMatchesは削除（配列長から算出可能、手動修正時の整合性維持のため）
    chapters_data = {
        "videoId": video_id,
        "recognizedAt": datetime.utcnow().isoformat() + "Z",
        "chapters": chapters,
    }

    chapters_path = output_dir / "chapters.json"
    with open(chapters_path, "w", encoding="utf-8") as f:
        json.dump(chapters_data, f, ensure_ascii=False, indent=2)

    logger.info("✅ Saved recognition results: %s", chapters_path)


def load_recognition_results(video_id: str) -> list[dict[str, Any]] | None:
    """
    中間ファイルから認識結果を読み込み

    Args:
        video_id: YouTube動画ID

    Returns:
        チャプターリスト、ファイルが存在しない場合はNone
    """
    import json

    output_dir = get_intermediate_dir(video_id)
    chapters_path = output_dir / "chapters.json"

    if not chapters_path.exists():
        return None

    with open(chapters_path, encoding="utf-8") as f:
        data = json.load(f)

    logger.info("✅ Loaded recognition results from: %s", chapters_path)
    return data["chapters"]


def test_download(video_id: str) -> str:
    """動画ダウンロードのテスト（既存ファイルがあれば再利用）"""
    logger.info("[TEST] Downloading video: %s", video_id)
    downloader = VideoDownloader(download_dir="./download", cookie_path="./cookie/cookie.txt")
    video_path = downloader.download(video_id, skip_if_exists=True)
    logger.info("✅ Downloaded: %s", video_path)
    return video_path


def test_detection(
    video_id: str, video_path: str, save_intermediate: bool = True, detection_profile: str = "test"
) -> list[MatchDetection]:
    """
    対戦シーン検出のテスト

    Args:
        video_id: YouTube動画ID
        video_path: 動画ファイルのパス
        save_intermediate: 中間ファイルに保存するか
        detection_profile: 検出パラメータのプロファイル名 (production/test/legacy)

    Returns:
        検出結果リスト
    """
    logger.info("[TEST] Detecting matches in: %s", video_path)

    # 検出パラメータを設定ファイルから読み込み
    params = load_detection_params(profile=detection_profile)
    params.log_params()  # パラメータをログに出力

    # アプリケーションルートディレクトリ
    app_root = Path(__file__).parent

    # RESULT画面検出器の初期化
    result_detector = _initialize_result_screen_detector(app_root, params)

    matcher = TemplateMatcher(
        template_path=params.template_path,
        threshold=params.threshold,
        min_interval_sec=params.min_interval_sec,
        reject_templates=params.reject_templates,
        reject_threshold=params.reject_threshold,
        search_region=params.search_region,
        post_check_frames=params.post_check_frames,
        post_check_reject_limit=params.post_check_reject_limit,
        frame_interval=params.frame_interval,
        recognize_frame_offset=params.recognize_frame_offset,
        recognize_frame_offset_alt=params.recognize_frame_offset_alt,
        recognize_frame_offset_threshold=params.recognize_frame_offset_threshold,
        result_detector=result_detector,
    )

    detections = matcher.detect_matches(video_path=video_path, crop_region=params.crop_region)
    logger.info("✅ Found %d matches", len(detections))
    for i, det in enumerate(detections, 1):
        logger.info("   %d. %.1fs (confidence: %.3f)", i, det.timestamp, det.confidence)

    # 中間ファイルに保存
    if save_intermediate and video_id:
        save_detection_results(video_id, detections, video_path)

    return detections


def test_recognition(
    video_id: str,
    detections: list[MatchDetection] | None = None,
    from_intermediate: bool = False,
    save_intermediate: bool = True,
) -> list[tuple[dict[str, str], dict[str, str]]]:
    """
    キャラクター認識のテスト

    Args:
        video_id: YouTube動画ID
        detections: 検出結果リスト（from_intermediate=Falseの場合は必須）
        from_intermediate: 中間ファイルから検出結果を読み込むか
        save_intermediate: 中間ファイルに保存するか

    Returns:
        認識結果リスト
    """
    # 中間ファイルから読み込み
    if from_intermediate:
        loaded = load_detection_results(video_id)
        if not loaded:
            raise FileNotFoundError(f"Detection results not found for video: {video_id}")
        detections, _ = loaded
        logger.info("✅ Loaded detections from intermediate files")

    if not detections:
        raise ValueError("detections is required when from_intermediate=False")

    logger.info("[TEST] Recognizing characters from %d frames (batch mode)", len(detections))
    app_root = Path(__file__).parent
    recognizer = CharacterRecognizer(aliases_path=str(app_root / "config" / "character_aliases.json"))

    # ADR-042: バッチ送信で1リクエストにまとめる
    results = recognizer.recognize_from_frames([d.frame for d in detections])
    for i, (normalized, raw) in enumerate(results, 1):
        logger.info("   %d/%d: ✅ %s VS %s", i, len(detections), normalized.get("1p"), normalized.get("2p"))
        logger.info("      (raw: %s vs %s)", raw.get("1p"), raw.get("2p"))

    # 中間ファイルに保存
    if save_intermediate and video_id:
        save_recognition_results(video_id, detections, results)

    return results


def test_chapters(
    video_id: str,
    detections: list[MatchDetection] | None = None,
    results: list[tuple[dict[str, str], dict[str, str]]] | None = None,
    from_intermediate: bool = False,
) -> list[dict[str, Any]]:
    """
    YouTubeチャプター更新のテスト

    Args:
        video_id: YouTube動画ID
        detections: 検出結果リスト（from_intermediate=Falseの場合は必須）
        results: 認識結果リスト（from_intermediate=Falseの場合は必須）
        from_intermediate: 中間ファイルから認識結果を読み込むか

    Returns:
        生成されたチャプターリスト
    """
    logger.info("[TEST] Updating YouTube chapters for video: %s", video_id)

    if from_intermediate:
        # 中間ファイルから読み込み
        chapters_data = load_recognition_results(video_id)
        if not chapters_data:
            raise FileNotFoundError(f"Recognition results not found for video: {video_id}")
        chapters = [
            {
                "startTime": ch["startTime"],
                "title": ch["title"],
                "matchId": ch.get("matchId") or f"{video_id}_{int(ch['startTime'])}",  # matchId がなければ生成
                "winner_side": ch.get("winner_side"),  # winner_side も取得
            }
            for ch in chapters_data
        ]
    else:
        # 検出・認識結果から生成
        if not detections or not results:
            raise ValueError("detections and results are required when from_intermediate=False")

        import json

        output_dir = get_intermediate_dir(video_id)

        chapters = []
        matches = []
        for detection, (normalized, raw) in zip(detections, results, strict=False):
            match_id = f"{video_id}_{int(detection.timestamp)}"

            chapter = {
                "startTime": int(detection.timestamp),
                "title": f"{normalized.get('1p')} VS {normalized.get('2p')}",
                "matchId": match_id,
                "winner_side": detection.winner_side,
            }
            chapters.append(chapter)

            # matches.jsonに保存するためのマッチデータも構築
            match_data = {
                "id": match_id,
                "videoId": video_id,
                "videoTitle": "",  # テストモードではタイトル未定
                "videoPublishedAt": "",  # テストモードでは公開日時未定
                "startTime": int(detection.timestamp),
                "player1": {
                    "character": normalized.get("1p", "Unknown"),
                    "characterRaw": raw.get("1p", ""),
                    "side": "left",
                },
                "player2": {
                    "character": normalized.get("2p", "Unknown"),
                    "characterRaw": raw.get("2p", ""),
                    "side": "right",
                },
                "detectedAt": datetime.utcnow().isoformat() + "Z",
                "confidence": detection.confidence,
                "templateMatchScore": detection.confidence,
                "frameTimestamp": detection.frame_number,
                "savedFramePath": "",
            }
            matches.append(match_data)

        # 中間ファイルに保存（chapters.json、matches.json、video_data.json）
        # chapters.json（詳細フォーマット）を save_recognition_results で保存
        save_recognition_results(video_id, detections, results)

        # matches.json と video_data.json も保存
        matches_path = output_dir / "matches.json"
        with open(matches_path, "w", encoding="utf-8") as f:
            json.dump(matches, f, ensure_ascii=False, indent=2)

        video_data = {
            "videoId": video_id,
            "title": "",
            "channelId": "",
            "channelTitle": "",
            "publishedAt": "",
            "processedAt": datetime.utcnow().isoformat() + "Z",
            "chapters": chapters,
            "detectionStats": {
                "totalFrames": 0,
                "matchedFrames": len(chapters),
            },
        }
        video_data_path = output_dir / "video_data.json"
        with open(video_data_path, "w", encoding="utf-8") as f:
            json.dump(video_data, f, ensure_ascii=False, indent=2)

        logger.info("   Saved intermediate files:")
        logger.info("     - %s", matches_path)
        logger.info("     - %s", video_data_path)

    logger.info("Generated chapters:")
    for ch in chapters:
        logger.info("   %ds - %s", ch["startTime"], ch["title"])

    # 実際に更新
    updater = YouTubeChapterUpdater()
    updater.update_video_description(video_id, chapters)
    logger.info("✅ Updated YouTube description")

    return chapters


def test_r2_upload(
    video_id: str,
    detections: list[MatchDetection] | None = None,
    results: list[tuple[dict[str, str], dict[str, str]]] | None = None,
    from_intermediate: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """
    R2アップロードとParquet更新のテスト

    Args:
        video_id: YouTube動画ID
        detections: 検出結果リスト（from_intermediate=Falseの場合は必須）
        results: 認識結果リスト（from_intermediate=Falseの場合は必須）
        from_intermediate: 中間ファイルから認識結果を読み込むか

    Returns:
        (video_data, matches) のタプル
    """
    logger.info("[TEST] Testing R2 upload and Parquet update for video: %s", video_id)

    # YouTube APIから動画情報を取得
    logger.info("Fetching video info from YouTube API...")
    youtube_updater = YouTubeChapterUpdater()
    video_info = youtube_updater.get_video_info(video_id)
    logger.info("Got video info: %s", video_info["title"])

    # ENABLE_R2環境変数をチェック
    enable_r2 = os.environ.get("ENABLE_R2", "false").lower() in ("true", "1", "yes")

    # テストモードでは R2 アップロードは実行しないが、result フィールド設定処理は実行する
    if enable_r2:
        # R2Uploaderを初期化
        r2_uploader = R2Uploader()
    else:
        logger.info("ℹ️  R2 upload is disabled (ENABLE_R2=false)")
        logger.info("   Parquet data will NOT be uploaded to R2, but result fields will be processed")
        r2_uploader = None

    if from_intermediate:
        # 中間ファイルのmatches.jsonから読み込み（player1/player2のキャラクター情報を含む）
        import json

        output_dir = get_intermediate_dir(video_id)
        matches_path = output_dir / "matches.json"
        chapters_path = output_dir / "chapters.json"

        if not matches_path.exists():
            raise FileNotFoundError(f"matches.json not found for video: {video_id}")
        if not chapters_path.exists():
            raise FileNotFoundError(f"chapters.json not found for video: {video_id}")

        with open(matches_path, encoding="utf-8") as f:
            matches = json.load(f)

        with open(chapters_path, encoding="utf-8") as f:
            chapters_data = json.load(f)
        chapters_raw = chapters_data["chapters"]

        # chapters に matchId と winner_side を確保
        chapters = [
            {
                "startTime": ch["startTime"],
                "title": ch["title"],
                "matchId": ch.get("matchId") or f"{video_id}_{int(ch['startTime'])}",
                "winner_side": ch.get("winner_side"),
            }
            for ch in chapters_raw
        ]

        # chapters.json の title から matches の character を上書き（ADR-029）
        # chapters.json を手動修正した場合、matches.json にもキャラクター名を反映する
        chapter_by_match_id = {ch.get("matchId") or f"{video_id}_{int(ch['startTime'])}": ch for ch in chapters}
        for match in matches:
            match_id = match.get("id")
            if match_id in chapter_by_match_id:
                chapter = chapter_by_match_id[match_id]
                title = chapter.get("title", "")
                # "A VS B" 形式をパース
                parts = title.split(" VS ")
                if len(parts) == 2:
                    ch_p1 = parts[0].strip()
                    ch_p2 = parts[1].strip()
                    if ch_p1 and ch_p2:
                        old_p1 = match.get("player1", {}).get("character", "")
                        old_p2 = match.get("player2", {}).get("character", "")
                        if ch_p1 != old_p1 or ch_p2 != old_p2:
                            logger.info(
                                "Overriding character from chapters.json for matchId=%s: %s VS %s → %s VS %s",
                                match_id,
                                old_p1,
                                old_p2,
                                ch_p1,
                                ch_p2,
                            )
                            match["player1"]["character"] = ch_p1
                            match["player2"]["character"] = ch_p2

        # 中間ファイルから読み込んだmatchesのvideoTitleとvideoPublishedAtを最新情報で更新
        # result フィールドが存在しない場合は初期化
        for match in matches:
            match["videoTitle"] = video_info["title"]
            match["videoPublishedAt"] = video_info["publishedAt"]
            # result フィールドが存在しなければ初期化
            if "player1" in match and "result" not in match["player1"]:
                match["player1"]["result"] = None
            if "player2" in match and "result" not in match["player2"]:
                match["player2"]["result"] = None

        logger.info("✅ Using saved matches from intermediate files (%d records)", len(matches))

    else:
        # detectionsとresultsから生成
        if not detections or not results:
            raise ValueError("detections and results are required when from_intermediate=False")

        logger.info("Generating data from detections and results")

        # チャプターデータを生成
        chapters = []
        for detection, (normalized, _) in zip(detections, results, strict=False):
            chapter = {
                "startTime": int(detection.timestamp),
                "title": f"{normalized.get('1p')} VS {normalized.get('2p')}",
                "matchId": f"{video_id}_{int(detection.timestamp)}",
                "winner_side": detection.winner_side,  # RESULT検出結果を含める
            }
            chapters.append(chapter)

        # 対戦データを生成
        matches = []
        for detection, (normalized, raw) in zip(detections, results, strict=False):
            match_id = f"{video_id}_{int(detection.timestamp)}"
            match_data = {
                "id": match_id,
                "videoId": video_id,
                "videoTitle": video_info["title"],
                "videoPublishedAt": video_info["publishedAt"],
                "startTime": int(detection.timestamp),
                "player1": {
                    "character": normalized.get("1p", "Unknown"),
                    "characterRaw": raw.get("1p", ""),
                    "result": None,  # Battlelog/RESULT検出後に設定
                    "side": "left",
                },
                "player2": {
                    "character": normalized.get("2p", "Unknown"),
                    "characterRaw": raw.get("2p", ""),
                    "result": None,  # Battlelog/RESULT検出後に設定
                    "side": "right",
                },
                "detectedAt": datetime.utcnow().isoformat() + "Z",
                "confidence": detection.confidence,
                "templateMatchScore": detection.confidence,
                "frameTimestamp": detection.frame_number,
            }
            matches.append(match_data)

        # 中間ファイルに保存（まだ保存されていない場合）
        save_recognition_results(video_id, detections, results)

    # 4.5. Battlelog マッピング実行（ADR-033の再認識ループを含む）
    sf6_player_id = os.environ.get("SF6_PLAYER_ID")
    battlelog_cache_db = os.environ.get("BATTLELOG_CACHE_DB", "./battlelog_cache.db")

    _processor = SF6ChapterProcessor()
    chapters_with_result = _processor._run_battlelog_matching(video_id, chapters, video_info["publishedAt"])

    # 再認識でタイトルが変更されたチャプターを chapters.json に反映
    update_chapters_titles_from_rerecognition(video_id, chapters_with_result)

    # 対戦データに Battlelog 情報を統合
    _processor._apply_match_results(matches, chapters_with_result)

    chapter_map = {ch.get("matchId"): ch for ch in chapters_with_result}
    for match in matches:
        match_id = match.get("id")
        if match_id in chapter_map:
            chapter = chapter_map[match_id]
            match["battlelogMatched"] = chapter.get("matched", False)
            match["battlelogConfidence"] = chapter.get("confidence", "low")
            match["battlelogReplayId"] = chapter.get("replay_id")
            match["battlelogTimeDiff"] = chapter.get("time_difference_seconds")

    # 動画メタデータを生成
    video_data = {
        "videoId": video_id,
        "title": video_info["title"],
        "channelId": video_info["channelId"],
        "channelTitle": video_info["channelTitle"],
        "publishedAt": video_info["publishedAt"],
        "processedAt": datetime.utcnow().isoformat() + "Z",
        "chapters": chapters_with_result,
        "detectionStats": {
            "totalFrames": 0,
            "matchedFrames": len(chapters_with_result),  # 最終的なチャプター数（手動修正後も正確）
        },
    }

    # R2 アップロード処理（有効な場合のみ）
    if r2_uploader:
        # 5. JSONデータをR2にアップロード
        logger.info("[5/6] Uploading JSON data to R2...")
        r2_uploader.upload_json(video_data, f"videos/{video_id}.json")

        for match in matches:
            r2_uploader.upload_json(match, f"matches/{match['id']}.json")

        # 6. Parquetファイルを更新（videoId単位で置換）
        logger.info("[6/6] Updating Parquet files...")
        r2_uploader.update_parquet_table([video_data], "videos.parquet", video_id=video_id)
        r2_uploader.update_parquet_table(matches, "matches.parquet", video_id=video_id)

        # ADR-055: データマニフェストを更新
        r2_uploader.publish_manifest()

        logger.info("✅ R2 upload and Parquet update completed")
        logger.info("   - Uploaded %d matches", len(matches))
        logger.info("   - Updated Parquet tables")
    else:
        logger.info("[5/6] Skipping R2 upload (disabled)")
        logger.info("[6/6] Skipping Parquet update (disabled)")
        logger.info("✅ Result fields have been processed locally")

    # Battlelog Parquet 更新（キャッシュ更新後に自動実行）
    if sf6_player_id:
        _update_battlelog_parquet(
            battlelog_cache_db=battlelog_cache_db,
            r2_uploader=r2_uploader,
        )

    return video_data, matches


def run_video_by_id(processor: SF6ChapterProcessor, video_id: str, cookie_path: str | None = None) -> None:
    """指定した動画IDのみを本線フローで処理する（1回走査）

    Pub/Sub / Firestore のキューを使わずに、検出・認識・ゲージ計測・カウンター計測・
    YouTubeチャプター更新・R2アップロードを一度に実行する。検出とゲージ（ADR-048）・
    カウンター（ADR-049）は同じデコードループで計測されるため、動画の走査は 1 回で済む。

    Args:
        processor: SF6ChapterProcessor インスタンス
        video_id: YouTube動画ID
        cookie_path: yt-dlp に渡す cookie ファイル（存在する場合のみ使用）
    """
    info = processor.youtube_updater.get_video_info(video_id)
    logger.info("=" * 60)
    logger.info("Processing single video: %s", video_id)
    logger.info("Title: %s", info["title"])
    logger.info("=" * 60)

    if cookie_path:
        cookie = Path(cookie_path)
        if cookie.exists():
            processor.downloader.cookie_path = str(cookie)
            logger.info("Using cookie file: %s", cookie)
        else:
            logger.warning("Cookie file not found, continuing without it: %s", cookie)

    processor.process_video(
        {
            "videoId": video_id,
            "title": info["title"],
            "publishedAt": info["publishedAt"],
        },
        skip_download_if_exists=True,
    )


def main():
    """エントリーポイント"""
    import argparse

    parser = argparse.ArgumentParser(description="SF6 Chapter Processor")

    # メインモード
    parser.add_argument(
        "--mode",
        choices=["once", "daemon", "test"],
        default="once",
        help="Execution mode: 'once' for single pull, 'daemon' for continuous streaming, 'test' for testing individual steps",
    )

    # テストオプション
    parser.add_argument(
        "--test-step",
        choices=["download", "detect", "recognize", "chapters", "r2", "all"],
        help="Test specific processing step (requires --mode test)",
    )
    parser.add_argument(
        "--video-id",
        help="YouTube video ID。テストモードでは対象ステップ、通常モードでは本線フローの単発処理に使う",
    )
    parser.add_argument(
        "--video-path",
        help="Path to downloaded video file (skip download step)",
    )
    parser.add_argument(
        "--from-intermediate",
        action="store_true",
        help="Load detection/recognition results from intermediate files instead of running from scratch",
    )
    parser.add_argument(
        "--no-r2",
        action="store_true",
        help="Skip R2 upload when using --test-step chapters (by default, chapters step includes R2 upload)",
    )
    # 利用可能なプロファイルをJSONファイルから動的に取得
    available_profiles = get_available_profiles()
    parser.add_argument(
        "--detection-profile",
        choices=available_profiles,
        default="production",
        help=f"Detection parameters profile ({'/'.join(available_profiles)})",
    )
    parser.add_argument(
        "--no-firestore",
        action="store_true",
        help="Firestore を使わずに実行する（--video-id 指定時の単発処理用。再実行・検証向け）",
    )
    parser.add_argument(
        "--cookie-path",
        default="./cookie/cookie.txt",
        help="yt-dlp に渡す cookie ファイル（--video-id 指定時に使用。存在しない場合は無視）",
    )

    args = parser.parse_args()

    # テストモード
    if args.mode == "test":
        if not args.test_step:
            parser.error("--test-step is required when --mode test")

        # --video-pathからvideo_idを抽出（ファイル名形式: YYYYMMDD[VIDEO_ID].ext）
        if not args.video_id and args.video_path:
            m = re.search(r"\[([^\]]+)\]", Path(args.video_path).name)
            if m:
                args.video_id = m.group(1)
            else:
                parser.error(
                    "--video-path のファイル名からvideo_idを抽出できませんでした。"
                    " ファイル名が 'YYYYMMDD[VIDEO_ID].ext' 形式か確認するか、"
                    " --video-id を明示的に指定してください。"
                )

        if not args.video_id and not args.video_path:
            parser.error("--video-id または --video-path のいずれかが必要です")

        video_path = args.video_path
        detections = None
        results = None

        # ステップ実行
        if args.test_step in ["download", "all"]:
            video_path = test_download(args.video_id)

        if args.test_step in ["detect", "all"]:
            if not video_path:
                # video_pathが指定されていない場合、video_idから自動取得（既存ファイル優先）
                video_path = test_download(args.video_id)
            detections = test_detection(args.video_id, video_path, detection_profile=args.detection_profile)

        if args.test_step in ["recognize", "all"]:
            # --from-intermediateが指定されている場合は中間ファイルから読み込み
            if args.from_intermediate:
                results = test_recognition(args.video_id, from_intermediate=True)
            else:
                # 検出結果がない場合は、detectステップから実行
                if not detections:
                    if not video_path:
                        video_path = test_download(args.video_id)
                    detections = test_detection(args.video_id, video_path, detection_profile=args.detection_profile)
                results = test_recognition(args.video_id, detections=detections)

        if args.test_step in ["chapters", "all"]:
            # --from-intermediateが指定されている場合は中間ファイルから読み込み
            if args.from_intermediate:
                test_chapters(args.video_id, from_intermediate=True)
            else:
                # 検出・認識結果がない場合は、前ステップから実行
                if not detections or not results:
                    if not video_path:
                        video_path = test_download(args.video_id)
                    detections = test_detection(args.video_id, video_path, detection_profile=args.detection_profile)
                    results = test_recognition(args.video_id, detections=detections)
                test_chapters(args.video_id, detections, results)

            # chaptersステップではデフォルトでR2アップロードも実行（--no-r2で無効化）
            if args.test_step == "chapters" and not args.no_r2:
                if args.from_intermediate:
                    test_r2_upload(args.video_id, from_intermediate=True)
                else:
                    test_r2_upload(args.video_id, detections, results)

        if args.test_step in ["r2", "all"]:
            # --from-intermediateが指定されている場合は中間ファイルから読み込み
            if args.from_intermediate:
                test_r2_upload(args.video_id, from_intermediate=True)
            else:
                # 検出・認識結果がない場合は、前ステップから実行
                if not detections or not results:
                    if not video_path:
                        video_path = test_download(args.video_id)
                    detections = test_detection(args.video_id, video_path, detection_profile=args.detection_profile)
                    results = test_recognition(args.video_id, detections=detections)
                test_r2_upload(args.video_id, detections, results)

        return

    # 通常モード
    # --no-firestore は動画IDを直接指定した単発処理でのみ使える
    # （キュー処理 run_once / run_forever は Firestore が必須）
    if args.no_firestore and not args.video_id:
        parser.error("--no-firestore は --video-id と併用してください（キュー処理では Firestore が必須です）")

    processor = SF6ChapterProcessor(
        detection_profile=args.detection_profile,
        use_firestore=not args.no_firestore,
    )

    # --video-id 指定時は本線フローでその動画だけを処理して終了する（1回走査）
    if args.video_id:
        run_video_by_id(processor, args.video_id, cookie_path=args.cookie_path)
        return

    if args.mode == "once":
        processor.run_once()
    else:
        processor.run_forever()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("Unhandled exception occurred")
        sys.exit(1)
