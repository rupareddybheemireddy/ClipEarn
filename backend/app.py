
from __future__ import annotations

import logging
import os
import re
import shutil
import sqlite3
import subprocess
import uuid

from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from werkzeug.utils import secure_filename


BACKEND_DIR = Path(__file__).resolve().parent

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm"}
ALLOWED_COUNTS = {1, 3, 5, 10}
ALLOWED_RATIOS = {"9:16", "16:9", "1:1", "4:5"}
ALLOWED_OUTPUTS = {"mp4", "mov"}

ALLOWED_STYLES = {
    "viral-shorts",
    "podcast",
    "motivational",
    "educational",
    "cinematic",
    "storytelling",
}

ALLOWED_LANGUAGES = {
    "auto", "english", "telugu", "hindi", "tamil"
}

WHISPER_LANGUAGES = {
    "english": "en",
    "telugu": "te",
    "hindi": "hi",
    "tamil": "ta",
}

ALLOWED_VIDEO_HOSTS = {
    "youtube.com", "youtu.be", "vimeo.com", "twitch.tv"
}

HOOK_WORDS = {
    "amazing", "because", "best", "discovered",
    "first", "important", "imagine", "never",
    "secret", "surprising", "today", "why",
    "truth", "mistake", "remember", "actually",
    "powerful", "interesting", "incredible",
}

STOP_WORDS = {
    "about", "after", "again", "also", "and", "are",
    "been", "being", "but", "can", "could", "did",
    "does", "for", "from", "had", "has", "have",
    "her", "here", "him", "his", "how", "into",
    "its", "just", "like", "more", "most", "not",
    "our", "out", "over", "said", "she", "some",
    "than", "that", "the", "their", "them", "then",
    "there", "these", "they", "this", "those",
    "through", "time", "very", "was", "were",
    "what", "when", "where", "which", "who",
    "will", "with", "you", "your",
}

logger = logging.getLogger("clipearn")


class ClipEarnError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


# ---------------------------------------------------------
# VALIDATION
# ---------------------------------------------------------

def as_bool(value):
    if isinstance(value, bool):
        return value

    if isinstance(value, str):
        return value.strip().lower() not in {
            "", "0", "false", "off", "no"
        }

    return bool(value)


def validate_options(data):
    try:
        count = int(data.get("count", 3))
    except (TypeError, ValueError):
        raise ClipEarnError(
            "Choose 1, 3, 5 or 10 clips."
        ) from None

    if count not in ALLOWED_COUNTS:
        raise ClipEarnError(
            "Choose 1, 3, 5 or 10 clips."
        )

    ratio = str(data.get("aspect_ratio", "9:16"))

    output_format = str(
        data.get("output_format", "mp4")
    ).lower().lstrip(".")

    style = str(
        data.get("style", "viral-shorts")
    ).lower()

    language = str(
        data.get("language", "auto")
    ).lower()

    fit_mode = str(
        data.get("fit_mode", "blur")
    ).lower()

    if ratio not in ALLOWED_RATIOS:
        raise ClipEarnError(
            "Choose a supported aspect ratio."
        )

    if output_format not in ALLOWED_OUTPUTS:
        raise ClipEarnError(
            "Choose MP4 or MOV."
        )

    if style not in ALLOWED_STYLES:
        raise ClipEarnError(
            "Choose a supported editing style."
        )

    if language not in ALLOWED_LANGUAGES:
        raise ClipEarnError(
            "Choose Auto, English, Telugu, Hindi or Tamil."
        )

    if fit_mode not in {"blur", "crop"}:
        fit_mode = "blur"

    return {
        "count": count,
        "aspect_ratio": ratio,
        "output_format": output_format,
        "style": style,
        "language": language,
        "subtitles": as_bool(
            data.get("subtitles", True)
        ),
        "keep_original_audio": as_bool(
            data.get("keep_original_audio", True)
        ),
        "fit_mode": fit_mode,
    }


def validate_video_url(value):
    if not isinstance(value, str):
        raise ClipEarnError(
            "Enter a public video URL."
        )

    url = value.strip()
    parsed = urlparse(url)
    hostname = (
        parsed.hostname or ""
    ).lower().rstrip(".")

    try:
        port = parsed.port
    except ValueError:
        raise ClipEarnError(
            "Enter a valid video URL."
        ) from None

    if (
        parsed.scheme not in {"http", "https"}
        or not hostname
        or parsed.username
        or parsed.password
        or port not in {None, 80, 443}
        or not any(
            hostname == host
            or hostname.endswith("." + host)
            for host in ALLOWED_VIDEO_HOSTS
        )
    ):
        raise ClipEarnError(
            "Use a public YouTube, Vimeo or Twitch video URL."
        )

    return url


# ---------------------------------------------------------
# AI CLIP SELECTION
# ---------------------------------------------------------

def score_moment(text, duration):
    words = re.findall(
        r"[\w']+",
        text.lower()
    )

    if not words:
        return 0.0

    hooks = sum(
        word in HOOK_WORDS
        for word in words
    )

    questions = text.count("?")
    emphasis = text.count("!") + text.count("…")

    words_per_second = (
        len(words) / max(duration, 1.0)
    )

    speech_score = max(
        0.0,
        1.0 - abs(words_per_second - 2.4) / 3.5,
    )

    score = (
        48
        + min(hooks * 5, 20)
        + min(questions * 4 + emphasis * 2, 12)
        + speech_score * 20
    )

    return round(
        min(100.0, max(0.0, score)),
        1
    )


def select_moments(segments, count):
    cleaned = []

    for segment in segments:
        text = re.sub(
            r"\s+",
            " ",
            str(segment.get("text", ""))
        ).strip()

        try:
            start = max(
                0.0,
                float(segment["start"])
            )
            end = float(segment["end"])
        except (KeyError, TypeError, ValueError):
            continue

        if text and end > start:
            cleaned.append({
                "start": start,
                "end": end,
                "text": text,
            })

    cleaned.sort(
        key=lambda item: item["start"]
    )

    if not cleaned:
        raise ClipEarnError(
            "No speech was detected. "
            "Try a video with clear spoken audio."
        )

    candidates = []

    for start_index in range(len(cleaned)):
        start = cleaned[start_index]["start"]
        parts = []
        end = start

        for index in range(
            start_index,
            len(cleaned)
        ):
            segment = cleaned[index]

            if (
                index > start_index
                and segment["start"] - end > 3.5
            ):
                break

            parts.append(segment["text"])
            end = segment["end"]

            duration = end - start

            if (
                duration >= 20
                and re.search(
                    r'[.!?]["\')\]]?$',
                    segment["text"]
                )
            ):
                break

            if duration >= 42:
                break

        duration = end - start
        text = " ".join(parts).strip()

        if (
            duration >= 5
            and len(text.split()) >= 8
        ):
            candidates.append({
                "start": start,
                "end": end,
                "duration": duration,
                "transcript": text,
                "score": score_moment(
                    text,
                    duration
                ),
            })

    if not candidates:
        first = cleaned[0]
        last = cleaned[-1]

        duration = last["end"] - first["start"]

        if duration < 2:
            raise ClipEarnError(
                "The video is too short."
            )

        text = " ".join(
            item["text"]
            for item in cleaned
        )

        candidates.append({
            "start": first["start"],
            "end": last["end"],
            "duration": duration,
            "transcript": text,
            "score": score_moment(
                text,
                duration
            ),
        })

    ranked = sorted(
        candidates,
        key=lambda item: item["score"],
        reverse=True,
    )

    chosen = []

    for candidate in ranked:
        overlaps = any(
            candidate["start"] < item["end"] + 2
            and candidate["end"] > item["start"] - 2
            for item in chosen
        )

        if not overlaps:
            chosen.append(candidate)

        if len(chosen) >= count:
            break

    return sorted(
        chosen,
        key=lambda item: item["start"]
    )


def make_title(transcript):
    sentence = re.split(
        r"(?<=[.!?])\s+",
        transcript.strip(),
        maxsplit=1
    )[0]

    title = re.sub(
        r"\s+",
        " ",
        sentence
    ).strip(" .!?")

    if len(title) > 78:
        title = (
            title[:75].rsplit(" ", 1)[0]
            + "..."
        )

    return title or "A standout moment"


def make_hashtags(transcript):
    words = re.findall(
        r"[a-zA-Z0-9]+",
        transcript.lower()
    )

    frequency = {}

    for word in words:
        if (
            len(word) > 3
            and word not in STOP_WORDS
            and not word.isdigit()
        ):
            frequency[word] = (
                frequency.get(word, 0) + 1
            )

    ranked = sorted(
        frequency,
        key=lambda word: (
            -frequency[word],
            word
        ),
    )[:5]

    return [
        "#" + word
        for word in ranked
    ]


# ---------------------------------------------------------
# DATABASE
# ---------------------------------------------------------

def initialize_database(database_path):
    with sqlite3.connect(database_path) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS clips (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                url TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                transcript TEXT NOT NULL,
                start REAL NOT NULL,
                end REAL NOT NULL,
                duration REAL NOT NULL,
                score REAL NOT NULL,
                rank INTEGER NOT NULL,
                hashtags TEXT NOT NULL,
                format TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        existing = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(clips)"
            ).fetchall()
        }

        for name, definition in [
            (
                "style",
                "TEXT NOT NULL DEFAULT 'viral-shorts'"
            ),
            (
                "aspect_ratio",
                "TEXT NOT NULL DEFAULT '9:16'"
            ),
            (
                "source_name",
                "TEXT NOT NULL DEFAULT ''"
            ),
        ]:
            if name not in existing:
                connection.execute(
                    f"ALTER TABLE clips ADD COLUMN "
                    f"{name} {definition}"
                )


# ---------------------------------------------------------
# DESKTOP STORAGE AND EXISTING DATA MIGRATION
# ---------------------------------------------------------

def prepare_storage(root):
    """
    Prepare persistent ClipEarn storage.

    Development:
        backend/uploads
        backend/outputs
        backend/clipearn_history.sqlite3

    Desktop:
        Electron user-data directory

    Existing database and generated clips are copied
    into desktop storage when necessary.
    """

    root = Path(root)

    root.mkdir(
        parents=True,
        exist_ok=True
    )

    uploads_dir = root / "uploads"
    outputs_dir = root / "outputs"

    uploads_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    outputs_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    try:
        same_location = (
            root.resolve()
            == BACKEND_DIR.resolve()
        )
    except OSError:
        same_location = False

    if same_location:
        return uploads_dir, outputs_dir

    old_database = (
        BACKEND_DIR / "clipearn_history.sqlite3"
    )

    new_database = (
        root / "clipearn_history.sqlite3"
    )

    if (
        old_database.is_file()
        and not new_database.exists()
    ):
        try:
            shutil.copy2(
                old_database,
                new_database
            )

            logger.info(
                "Migrated existing ClipEarn database."
            )

        except OSError:
            logger.exception(
                "Could not migrate the existing database."
            )

    old_outputs = BACKEND_DIR / "outputs"

    if old_outputs.is_dir():
        try:
            for old_file in old_outputs.iterdir():
                if not old_file.is_file():
                    continue

                new_file = (
                    outputs_dir / old_file.name
                )

                if not new_file.exists():
                    shutil.copy2(
                        old_file,
                        new_file
                    )

            logger.info(
                "Checked existing ClipEarn output files."
            )

        except OSError:
            logger.exception(
                "Could not migrate existing output files."
            )

    return uploads_dir, outputs_dir


# ---------------------------------------------------------
# WHISPER TRANSCRIPTION
# ---------------------------------------------------------

def get_whisper_model(model_name):
    from faster_whisper import WhisperModel

    if not hasattr(
        get_whisper_model,
        "models"
    ):
        get_whisper_model.models = {}

    if model_name not in get_whisper_model.models:
        logger.info(
            "Loading Whisper model: %s",
            model_name
        )

        try:
            get_whisper_model.models[model_name] = (
                WhisperModel(
                    model_name,
                    device="cpu",
                    compute_type="int8",
                    cpu_threads=max(
                        2,
                        (os.cpu_count() or 4) - 1
                    ),
                    num_workers=1,
                )
            )

        except Exception as error:
            raise ClipEarnError(
                "Could not load Whisper. "
                "Check internet and disk space.",
                503,
            ) from error

    return get_whisper_model.models[model_name]


def transcribe_video(source_path, language):
    try:
        model_name = os.environ.get(
            "CLIPEARN_WHISPER_MODEL",
            "tiny"
        )

        model = get_whisper_model(
            model_name
        )

        whisper_language = (
            WHISPER_LANGUAGES.get(language)
        )

        logger.info(
            "Starting transcription using %s",
            model_name
        )

        segments, _info = model.transcribe(
            str(source_path),
            language=whisper_language,
            beam_size=1,
            best_of=1,
            temperature=0,
            vad_filter=True,
            word_timestamps=False,
            condition_on_previous_text=False,
        )

        results = [
            {
                "start": float(segment.start),
                "end": float(segment.end),
                "text": segment.text.strip(),
            }
            for segment in segments
        ]

        logger.info(
            "Transcription completed. Found %s segments.",
            len(results),
        )

        return results

    except ClipEarnError:
        raise

    except Exception as error:
        logger.exception(
            "Transcription failed"
        )

        raise ClipEarnError(
            "Could not transcribe this video. "
            "Check its audio track."
        ) from error


# ---------------------------------------------------------
# FFMPEG
# ---------------------------------------------------------

def get_ffmpeg_path():
    try:
        from imageio_ffmpeg import get_ffmpeg_exe

        path = get_ffmpeg_exe()

        if not Path(path).is_file():
            raise FileNotFoundError(path)

        return path

    except Exception as error:
        raise ClipEarnError(
            "FFmpeg is missing. Install imageio-ffmpeg.",
            503,
        ) from error


def inspect_media_streams(source_path, ffmpeg):
    """
    Inspect a media file and report whether it contains
    both video and audio streams.

    FFmpeg writes input metadata to stderr. Its
    'At least one output file must be specified' message
    is expected when using -i without an output.
    """

    command = [
        ffmpeg,
        "-hide_banner",
        "-i",
        str(source_path),
    ]

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=30,
            errors="replace",
        )

        output = (
            (result.stderr or "")
            + "\n"
            + (result.stdout or "")
        )

        has_video = bool(
            re.search(
                r"\bVideo\s*:",
                output,
                flags=re.IGNORECASE,
            )
        )

        has_audio = bool(
            re.search(
                r"\bAudio\s*:",
                output,
                flags=re.IGNORECASE,
            )
        )

        return {
            "video": has_video,
            "audio": has_audio,
            "output": output,
        }

    except subprocess.TimeoutExpired as error:
        logger.exception(
            "Media inspection timed out"
        )

        raise ClipEarnError(
            "Reading the video took too long."
        ) from error

    except OSError as error:
        logger.exception(
            "Could not execute FFmpeg"
        )

        raise ClipEarnError(
            "Could not start FFmpeg. "
            "Check the FFmpeg installation.",
            503,
        ) from error


def get_video_dimensions(source_path, ffmpeg):
    """
    Read the actual video resolution.

    The resolution is searched only after the video
    stream marker so audio metadata is not mistaken
    for video dimensions.
    """

    media = inspect_media_streams(
        source_path,
        ffmpeg
    )

    output = media["output"]

    if not media["video"]:
        logger.error(
            "No video stream found in %s",
            source_path
        )

        raise ClipEarnError(
            "The selected source file contains no video stream. "
            "Please try downloading or uploading the video again."
        )

    video_match = re.search(
        r"\bVideo\s*:",
        output,
        flags=re.IGNORECASE,
    )

    if video_match:
        video_section = output[
            video_match.end():
        ]

        resolution_match = re.search(
            r"(?<!\d)(\d{2,5})\s*[x×]\s*(\d{2,5})(?!\d)",
            video_section,
            flags=re.IGNORECASE,
        )

        if resolution_match:
            width = int(
                resolution_match.group(1)
            )

            height = int(
                resolution_match.group(2)
            )

            if (
                16 <= width <= 16384
                and 16 <= height <= 16384
            ):
                logger.info(
                    "Detected video resolution: %sx%s",
                    width,
                    height,
                )

                return width, height

    logger.error(
        "Could not detect video resolution. "
        "FFmpeg output:\n%s",
        output[-5000:],
    )

    raise ClipEarnError(
        "Could not read the video's resolution. "
        "Make sure the video file is valid and try again."
    )


def video_filter(
    aspect_ratio,
    style,
    source_width,
    source_height,
    fit_mode="blur",
):
    ratios = {
        "9:16": (9, 16),
        "16:9": (16, 9),
        "1:1": (1, 1),
        "4:5": (4, 5),
    }

    ratio_w, ratio_h = ratios[
        aspect_ratio
    ]

    scale_factor = min(
        1.0,
        1920 / max(
            source_width,
            source_height
        ),
    )

    source_width = max(
        2,
        int(source_width * scale_factor)
    )

    source_height = max(
        2,
        int(source_height * scale_factor)
    )

    source_width -= source_width % 2
    source_height -= source_height % 2

    target_width = min(
        1080,
        source_width
    )

    target_height = int(
        target_width * ratio_h / ratio_w
    )

    if target_height > 1920:
        target_height = 1920

        target_width = int(
            target_height * ratio_w / ratio_h
        )

    target_width -= target_width % 2
    target_height -= target_height % 2

    target_width = max(
        2,
        target_width
    )

    target_height = max(
        2,
        target_height
    )

    style_filters = {
        "viral-shorts": (
            "eq=contrast=1.07:saturation=1.12"
        ),
        "podcast": (
            "eq=contrast=1.04:saturation=1.05"
        ),
        "motivational": (
            "eq=contrast=1.10:saturation=1.14"
        ),
        "educational": (
            "eq=contrast=1.05:saturation=1.04"
        ),
        "cinematic": (
            "eq=contrast=1.10:saturation=0.92"
        ),
        "storytelling": (
            "eq=contrast=1.06:saturation=1.08"
        ),
    }

    enhancement = style_filters.get(
        style,
        style_filters["viral-shorts"]
    )

    if fit_mode == "blur":
        graph = (
            "[0:v]split=2[foreground][background];"

            f"[background]scale={target_width}:{target_height}:"
            "force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={target_width}:{target_height},"
            "boxblur=24:12,"
            "eq=brightness=-0.12:saturation=0.85[bg];"

            f"[foreground]scale={target_width}:{target_height}:"
            "force_original_aspect_ratio=decrease:flags=lanczos[fg];"

            "[bg][fg]overlay=(W-w)/2:(H-h)/2,"
            "setsar=1,"
            f"{enhancement}[styled]"
        )

    else:
        graph = (
            "[0:v]"
            f"scale={target_width}:{target_height}:"
            "force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={target_width}:{target_height},"
            "setsar=1,"
            f"{enhancement}[styled]"
        )

    return graph, (
        target_width,
        target_height
    )


def escape_filter_path(path):
    path = str(path).replace(
        "\\",
        "/"
    )

    path = path.replace(
        ":",
        r"\:"
    )

    path = path.replace(
        "'",
        r"\'"
    )

    path = path.replace(
        ",",
        r"\,"
    )

    path = path.replace(
        "[",
        r"\["
    )

    path = path.replace(
        "]",
        r"\]"
    )

    return path


def build_export_filter(
    aspect_ratio,
    style,
    source_width,
    source_height,
    fit_mode,
    subtitle_path=None,
):
    graph, dimensions = video_filter(
        aspect_ratio,
        style,
        source_width,
        source_height,
        fit_mode,
    )

    if subtitle_path:
        escaped_path = escape_filter_path(
            subtitle_path.resolve()
        )

        graph += (
            f";[styled]subtitles=filename='{escaped_path}'"
            ":charenc=UTF-8[vout]"
        )

    else:
        graph += (
            ";[styled]null[vout]"
        )

    return graph, dimensions


# ---------------------------------------------------------
# SUBTITLES
# ---------------------------------------------------------

def ass_time(seconds):
    seconds = max(
        0.0,
        float(seconds)
    )

    hours = int(
        seconds // 3600
    )

    minutes = int(
        (seconds % 3600) // 60
    )

    whole_seconds = int(
        seconds % 60
    )

    centiseconds = int(
        (seconds - int(seconds)) * 100
    )

    return (
        f"{hours}:{minutes:02d}:{whole_seconds:02d}."
        f"{centiseconds:02d}"
    )


def ass_escape(text):
    return (
        str(text)
        .replace("\\", r"\\")
        .replace("{", r"\{")
        .replace("}", r"\}")
        .replace("\n", " ")
    )


def create_ass_subtitles(
    segments,
    clip_start,
    clip_end,
    style,
    path,
    width,
    height,
):
    settings = {
        "viral-shorts": (
            max(30, int(height * .030)),
            "&H00FFFFFF", -1, 5
        ),
        "podcast": (
            max(26, int(height * .025)),
            "&H00FFFFFF", -1, 4
        ),
        "motivational": (
            max(32, int(height * .032)),
            "&H0000D7FF", -1, 5
        ),
        "educational": (
            max(25, int(height * .024)),
            "&H00FFFFFF", 0, 3
        ),
        "cinematic": (
            max(24, int(height * .023)),
            "&H00FFFFFF", 0, 3
        ),
        "storytelling": (
            max(28, int(height * .028)),
            "&H00FFFFFF", -1, 4
        ),
    }

    font_size, primary, bold, outline = (
        settings[style]
    )

    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 2",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, "
        "SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        (
            f"Style: Default,Arial,{font_size},{primary},"
            "&H000000FF,&H00000000,&H80000000,"
            f"{bold},0,0,0,100,100,0,0,1,"
            f"{outline},2,2,"
            f"{int(width * .06)},{int(width * .06)},"
            f"{int(height * .10)},1"
        ),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, "
        "MarginR, MarginV, Effect, Text",
    ]

    for segment in segments:
        start = max(
            float(segment["start"]),
            clip_start
        )

        end = min(
            float(segment["end"]),
            clip_end
        )

        if end <= start:
            continue

        words = re.findall(
            r"\S+",
            segment["text"]
        )

        if not words:
            continue

        chunk_size = (
            4
            if style in {
                "viral-shorts",
                "motivational",
                "storytelling",
            }
            else 6
        )

        total = len(words)

        for index in range(
            0,
            total,
            chunk_size
        ):
            chunk = words[
                index:index + chunk_size
            ]

            chunk_start = (
                start
                + (end - start) * index / total
            )

            chunk_end = (
                start
                + (end - start)
                * min(index + chunk_size, total)
                / total
            )

            if chunk_end <= chunk_start:
                continue

            caption = ass_escape(
                " ".join(chunk)
            )

            lines.append(
                "Dialogue: 0,"
                f"{ass_time(chunk_start - clip_start)},"
                f"{ass_time(chunk_end - clip_start)},"
                f"Default,,0,0,0,,{caption}"
            )

    path.write_text(
        "\n".join(lines),
        encoding="utf-8-sig",
    )


# ---------------------------------------------------------
# VIDEO DOWNLOAD
# ---------------------------------------------------------

def download_video(url, source_id, uploads_dir):
    """
    Download a video using yt-dlp.

    Important:
    yt-dlp can create separate audio and video files
    before merging them.

    This function checks the resulting files and selects
    the merged file containing BOTH audio and video.

    It will never accidentally select an audio-only
    fragment such as .f251-21.webm.
    """

    try:
        import yt_dlp

    except ImportError as error:
        raise ClipEarnError(
            "Install yt-dlp in your backend environment.",
            503,
        ) from error

    ffmpeg_path = get_ffmpeg_path()

    options = {
        "format": "bestvideo*+bestaudio/best",
        "outtmpl": str(
            uploads_dir / (
                source_id + ".%(ext)s"
            )
        ),
        "merge_output_format": "mp4",
        "ffmpeg_location": ffmpeg_path,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "max_filesize": 2 * 1024 * 1024 * 1024,
        "socket_timeout": 30,
        "retries": 2,
        "fragment_retries": 2,
        "concurrent_fragment_downloads": 4,
        "js_runtimes": {
            "node": {}
        },
        "remote_components": [
            "ejs:github"
        ],
    }

    try:
        logger.info(
            "Starting video download: %s",
            url
        )

        logger.info(
            "Using FFmpeg: %s",
            ffmpeg_path
        )

        with yt_dlp.YoutubeDL(options) as downloader:
            info = downloader.extract_info(
                url,
                download=True,
            )

    except Exception as error:
        logger.exception(
            "Video download failed"
        )

        raise ClipEarnError(
            "Could not download the video. "
            "Check that it is public and supported. "
            "See the backend terminal for details."
        ) from error

    # Find all supported files created for this download.
    candidates = [
        path
        for path in uploads_dir.glob(
            source_id + ".*"
        )
        if (
            path.is_file()
            and path.suffix.lower()
            in ALLOWED_VIDEO_EXTENSIONS
        )
    ]

    if not candidates:
        raise ClipEarnError(
            "The video service did not provide a supported video file."
        )

    # Prefer the expected merged MP4 first.
    # Then try the normal base filename.
    # Fragment files such as .f251-21.webm are tried last.
    def candidate_priority(path):
        name = path.name.lower()

        if name == f"{source_id}.mp4":
            return 0

        if name in {
            f"{source_id}.webm",
            f"{source_id}.mkv",
            f"{source_id}.mov",
        }:
            return 1

        if ".f" in path.stem.lower():
            return 3

        return 2

    candidates.sort(
        key=candidate_priority
    )

    selected_file = None

    for candidate in candidates:
        logger.info(
            "Checking downloaded file: %s",
            candidate.name
        )

        media = inspect_media_streams(
            candidate,
            ffmpeg_path
        )

        if (
            media["video"]
            and media["audio"]
        ):
            selected_file = candidate

            logger.info(
                "Selected merged video: %s",
                candidate.name
            )

            break

        logger.warning(
            "Skipping incomplete download: %s "
            "(video=%s, audio=%s)",
            candidate.name,
            media["video"],
            media["audio"],
        )

    if selected_file is None:
        raise ClipEarnError(
            "The download did not produce a complete video "
            "with both video and audio streams. "
            "Please try the link again."
        )

    title = str(
        info.get("title") or "Video"
    )

    return selected_file, title


# ---------------------------------------------------------
# FFMPEG EXECUTION
# ---------------------------------------------------------

def run_ffmpeg(command, timeout=900):
    try:
        subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )

    except subprocess.TimeoutExpired as error:
        logger.exception(
            "FFmpeg export timed out"
        )

        raise ClipEarnError(
            "Export took too long. "
            "Try fewer clips or a shorter video.",
            408,
        ) from error

    except subprocess.CalledProcessError as error:
        logger.error(
            "FFmpeg error: %s",
            (
                error.stderr[-6000:]
                if error.stderr
                else "Unknown error"
            ),
        )

        raise ClipEarnError(
            "Video export failed. "
            "Check the backend terminal."
        ) from error


# ---------------------------------------------------------
# CLIP GENERATION
# ---------------------------------------------------------

def generate_clips(
    source_path,
    source_name,
    source_url,
    options,
    outputs_dir,
    database_path,
):
    logger.info(
        "Starting transcription"
    )

    segments = transcribe_video(
        source_path,
        options["language"],
    )

    moments = select_moments(
        segments,
        options["count"],
    )

    ffmpeg = get_ffmpeg_path()

    source_width, source_height = (
        get_video_dimensions(
            source_path,
            ffmpeg,
        )
    )

    logger.info(
        "Original video resolution: %sx%s",
        source_width,
        source_height,
    )

    results = []

    created_at = datetime.now(
        timezone.utc
    ).isoformat()

    preset = os.environ.get(
        "CLIPEARN_FFMPEG_PRESET",
        "veryfast"
    )

    crf = os.environ.get(
        "CLIPEARN_FFMPEG_CRF",
        "19"
    )

    for rank, moment in enumerate(
        moments,
        start=1
    ):
        clip_id = uuid.uuid4().hex

        extension = options["output_format"]

        filename = (
            f"{clip_id}.{extension}"
        )

        output_path = (
            outputs_dir / filename
        )

        subtitle_path = (
            outputs_dir / f"{clip_id}.ass"
        )

        try:
            if options["subtitles"]:
                create_ass_subtitles(
                    segments,
                    moment["start"],
                    moment["end"],
                    options["style"],
                    subtitle_path,
                    1080,
                    1920,
                )

            filter_graph, dimensions = (
                build_export_filter(
                    options["aspect_ratio"],
                    options["style"],
                    source_width,
                    source_height,
                    options["fit_mode"],
                    (
                        subtitle_path
                        if options["subtitles"]
                        else None
                    ),
                )
            )

            output_width, output_height = (
                dimensions
            )

            logger.info(
                "Exporting clip %s/%s at %sx%s",
                rank,
                len(moments),
                output_width,
                output_height,
            )

            command = [
                ffmpeg,
                "-hide_banner",
                "-loglevel", "error",
                "-y",

                "-ss",
                f"{moment['start']:.3f}",

                "-i",
                str(source_path),

                "-t",
                f"{moment['duration']:.3f}",

                "-filter_complex",
                filter_graph,

                "-map",
                "[vout]",

                "-c:v",
                "libx264",

                "-preset",
                preset,

                "-crf",
                str(crf),

                "-pix_fmt",
                "yuv420p",

                "-threads",
                str(
                    max(
                        2,
                        (os.cpu_count() or 4) - 1
                    )
                ),
            ]

            if options["keep_original_audio"]:
                command.extend([
                    "-map", "0:a:0?",
                    "-c:a", "aac",
                    "-b:a", "192k",
                    "-ar", "48000",
                    "-ac", "2",
                ])

            else:
                command.extend([
                    "-an"
                ])

            command.extend([
                "-movflags",
                "+faststart",

                "-max_muxing_queue_size",
                "1024",

                "-f",
                extension,

                str(output_path),
            ])

            run_ffmpeg(command)

            if (
                not output_path.is_file()
                or output_path.stat().st_size == 0
            ):
                raise ClipEarnError(
                    "FFmpeg did not create a valid clip."
                )

        except Exception:
            output_path.unlink(
                missing_ok=True
            )

            raise

        finally:
            subtitle_path.unlink(
                missing_ok=True
            )

        title = make_title(
            moment["transcript"]
        )

        hashtags = make_hashtags(
            moment["transcript"]
        )

        relative_url = (
            f"/outputs/{filename}"
        )

        result = {
            "id": clip_id,
            "url": relative_url,
            "title": title,
            "description": moment["transcript"],
            "transcript": moment["transcript"],
            "start": round(
                moment["start"],
                2
            ),
            "end": round(
                moment["end"],
                2
            ),
            "duration": round(
                moment["duration"],
                2
            ),
            "score": moment["score"],
            "quality_score": moment["score"],
            "rank": rank,
            "hashtags": hashtags,
            "format": extension.upper(),
            "source_name": Path(
                source_name
            ).name,
            "style": options["style"],
            "aspect_ratio": options["aspect_ratio"],
            "createdAt": created_at,
        }

        with sqlite3.connect(
            database_path
        ) as connection:
            connection.execute(
                """
                INSERT INTO clips (
                    id, filename, url, title, description, transcript,
                    start, end, duration, score, rank, hashtags, format,
                    created_at, style, aspect_ratio, source_name
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clip_id,
                    filename,
                    relative_url,
                    title,
                    moment["transcript"],
                    moment["transcript"],
                    moment["start"],
                    moment["end"],
                    moment["duration"],
                    moment["score"],
                    rank,
                    " ".join(hashtags),
                    extension.upper(),
                    created_at,
                    options["style"],
                    options["aspect_ratio"],
                    Path(source_name).name,
                ),
            )

        results.append(result)

    logger.info(
        "Successfully generated %s clips",
        len(results)
    )

    return results


# ---------------------------------------------------------
# FLASK APPLICATION
# ---------------------------------------------------------

def create_app(storage_dir=None):
    app = Flask(__name__)

    # Electron provides CLIPEARN_DATA_DIR.
    # Normal development continues using backend folder.
    configured_storage = (
        storage_dir
        or os.environ.get("CLIPEARN_DATA_DIR")
    )

    root = (
        Path(configured_storage)
        if configured_storage
        else BACKEND_DIR
    )

    root.mkdir(
        parents=True,
        exist_ok=True
    )

    uploads_dir, outputs_dir = (
        prepare_storage(root)
    )

    database_path = (
        root / "clipearn_history.sqlite3"
    )

    app.config["MAX_CONTENT_LENGTH"] = (
        2 * 1024 * 1024 * 1024
    )

    # The "null" origin is needed for Electron's
    # local file:// renderer.
    CORS(
        app,
        resources={
            r"/api/*": {
                "origins": [
                    "http://localhost:5173",
                    "http://127.0.0.1:5173",
                    "null",
                ]
            }
        },
    )

    initialize_database(
        database_path
    )

    @app.get("/api/health")
    def health():
        return jsonify({
            "status": "ok",
            "service": "ClipEarn local backend",
        })

    @app.post("/api/clip")
    def clip_upload():
        video_file = request.files.get(
            "video"
        )

        if (
            video_file is None
            or not video_file.filename
        ):
            raise ClipEarnError(
                "Choose a video file first."
            )

        suffix = Path(
            secure_filename(
                video_file.filename
            )
        ).suffix.lower()

        if suffix not in ALLOWED_VIDEO_EXTENSIONS:
            raise ClipEarnError(
                "Upload an MP4, MOV, MKV or WEBM video."
            )

        options = validate_options(
            request.form
        )

        source_path = (
            uploads_dir
            / (uuid.uuid4().hex + suffix)
        )

        video_file.save(
            source_path
        )

        try:
            clips = generate_clips(
                source_path,
                video_file.filename,
                "Uploaded video",
                options,
                outputs_dir,
                database_path,
            )

            return jsonify({
                "clips": clips
            })

        finally:
            source_path.unlink(
                missing_ok=True
            )

    @app.post("/api/clip-url")
    def clip_url():
        data = (
            request.get_json(silent=True)
            or {}
        )

        options = validate_options(
            data
        )

        url = validate_video_url(
            data.get("url")
        )

        source_id = uuid.uuid4().hex

        try:
            source_path, title = download_video(
                url,
                source_id,
                uploads_dir,
            )

            clips = generate_clips(
                source_path,
                title,
                url,
                options,
                outputs_dir,
                database_path,
            )

            return jsonify({
                "clips": clips
            })

        finally:
            # Remove every download fragment belonging
            # to this source, including audio/video fragments.
            for path in uploads_dir.glob(
                source_id + ".*"
            ):
                path.unlink(
                    missing_ok=True
                )

    @app.get("/api/clips")
    def list_clips():
        with sqlite3.connect(
            database_path
        ) as connection:
            connection.row_factory = (
                sqlite3.Row
            )

            rows = connection.execute(
                """
                SELECT id, url, title, description, transcript,
                       start, end, duration, score, rank, hashtags,
                       format, created_at AS createdAt, style,
                       aspect_ratio, source_name
                FROM clips
                ORDER BY created_at DESC
                """
            ).fetchall()

        clips = []

        for row in rows:
            clip = dict(row)

            clip["hashtags"] = (
                clip["hashtags"].split()
                if clip["hashtags"]
                else []
            )

            clips.append(clip)

        return jsonify({
            "clips": clips
        })

    @app.delete("/api/clips/<clip_id>")
    def delete_clip(clip_id):
        with sqlite3.connect(
            database_path
        ) as connection:
            row = connection.execute(
                "SELECT filename FROM clips WHERE id = ?",
                (clip_id,),
            ).fetchone()

            if row is None:
                raise ClipEarnError(
                    "Clip not found.",
                    404
                )

            connection.execute(
                "DELETE FROM clips WHERE id = ?",
                (clip_id,),
            )

        (
            outputs_dir / Path(row[0]).name
        ).unlink(
            missing_ok=True
        )

        return jsonify({
            "deleted": True,
            "id": clip_id,
        })

    @app.get("/outputs/<path:filename>")
    def output_file(filename):
        return send_from_directory(
            outputs_dir,
            filename,
            conditional=True,
        )

    @app.errorhandler(ClipEarnError)
    def handle_clip_error(error):
        return jsonify({
            "error": str(error)
        }), error.status_code

    @app.errorhandler(413)
    def handle_too_large(_error):
        return jsonify({
            "error": (
                "Video uploads must be smaller than 2 GB."
            )
        }), 413

    @app.errorhandler(Exception)
    def handle_unexpected_error(error):
        logger.exception(
            "Unexpected ClipEarn backend error"
        )

        return jsonify({
            "error": (
                "Clip generation failed unexpectedly. "
                "Check the backend terminal for details."
            )
        }), 500

    return app


# ---------------------------------------------------------
# APPLICATION START
# ---------------------------------------------------------

app = create_app()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format=(
            "%(asctime)s %(levelname)s "
            "%(name)s: %(message)s"
        ),
    )

    port = int(
        os.environ.get(
            "CLIPEARN_PORT",
            "5000"
        )
    )

    app.run(
        host="127.0.0.1",
        port=port,
        debug=False,
        use_reloader=False,
    )
