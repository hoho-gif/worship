import csv
import io
import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import urlopen


SPREADSHEET_URL = (
    "https://docs.google.com/spreadsheets/d/"
    "15zrUpKyzcz8PgqX7eBPxm0WnL_udhQ-Qy5A2PXBQ9v0/edit?usp=sharing"
)
SPREADSHEET_GID = "1220907546"
START_ROW = 2
DATE_COLUMN_INDEX = 0
PSALM_COLUMN_INDEX = 20

BASE_FOLDER = Path(__file__).resolve().parent
SOURCE_FOLDER = BASE_FOLDER / "psalm_en_jpg"
MAPPING_FILE = SOURCE_FOLDER / "psalm_jp_to_en.xlsx"
DESTINATION_FOLDER = BASE_FOLDER / "song1"


def load_public_sheet_rows(url, selected_gid, first_row):
    parsed_url = urlparse(url)
    match = re.search(r"/spreadsheets/d/([^/]+)", parsed_url.path)
    if not match:
        raise ValueError("Googleスプレッドシートの共有URLを設定してください。")
    if first_row < 1:
        raise ValueError("START_ROWには1以上の行番号を指定してください。")

    gid = selected_gid or "0"
    csv_url = (
        f"https://docs.google.com/spreadsheets/d/{match.group(1)}"
        f"/export?format=csv&gid={gid}"
    )
    with urlopen(csv_url, timeout=30) as response:
        csv_text = response.read().decode("utf-8-sig")

    return list(csv.reader(io.StringIO(csv_text)))[first_row - 1:]


def format_date_value(value):
    date_text = str(value).strip()
    for date_format in (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%Y.%m.%d",
        "%m-%d-%y",
        "%m/%d/%Y",
        "%m/%d/%y",
    ):
        try:
            return datetime.strptime(date_text, date_format).strftime("%Y-%m-%d")
        except ValueError:
            continue

    raise ValueError(f"日付を認識できません: {date_text}")


def normalize_psalm_number(value):
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip().upper()
    return re.sub(r"\d+", lambda match: str(int(match.group())), text)


def extract_psalm_number(value):
    text = str(value).strip()
    text = re.sub(r"^(?:詩編|詩篇|PSALM)\s*", "", text, flags=re.IGNORECASE)
    text = text.split("(", 1)[0].strip()
    if not re.fullmatch(r"\d+[A-Za-z]?", text):
        return ""
    return normalize_psalm_number(text)


def load_psalm_mapping(path):
    try:
        from openpyxl import load_workbook
    except ImportError as error:
        raise RuntimeError(
            "対応表の読み込みにはopenpyxlが必要です。"
            " `python -m pip install openpyxl` を実行してください。"
        ) from error

    if not path.is_file():
        raise FileNotFoundError(f"詩編の対応表が見つかりません: {path}")

    with tempfile.TemporaryDirectory(prefix="psalm-map-") as temp_folder:
        local_copy = Path(temp_folder) / path.name
        shutil.copy2(path, local_copy)
        workbook = load_workbook(local_copy, data_only=True, read_only=True)
        try:
            worksheet = workbook.active
            mapping = {}
            for japanese_number, english_number, *_ in worksheet.iter_rows(
                min_row=2,
                values_only=True,
            ):
                if japanese_number is None or english_number in (None, "", 0, "0"):
                    continue
                mapping[normalize_psalm_number(japanese_number)] = (
                    normalize_psalm_number(english_number)
                )
            return mapping
        finally:
            workbook.close()


def main():
    try:
        rows = load_public_sheet_rows(
            SPREADSHEET_URL,
            SPREADSHEET_GID,
            START_ROW,
        )
    except (HTTPError, URLError, TimeoutError, UnicodeDecodeError, csv.Error, ValueError) as error:
        print(f"公開スプレッドシートを読み込めません: {error}", file=sys.stderr)
        print("URLと「リンクを知っている全員が閲覧可」の共有設定を確認してください。")
        return 1

    try:
        psalm_mapping = load_psalm_mapping(MAPPING_FILE)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"詩編の対応表を読み込めません: {error}", file=sys.stderr)
        return 1

    DESTINATION_FOLDER.mkdir(parents=True, exist_ok=True)
    copied_count = 0
    skipped_count = 0

    for row_number, row in enumerate(rows, start=START_ROW):
        date_value = row[DATE_COLUMN_INDEX] if len(row) > DATE_COLUMN_INDEX else ""
        psalm_value = row[PSALM_COLUMN_INDEX] if len(row) > PSALM_COLUMN_INDEX else ""
        if not date_value or not psalm_value:
            continue

        try:
            date_string = format_date_value(date_value)
        except ValueError as error:
            print(f"{error}（スプレッドシートの{row_number}行目）", file=sys.stderr)
            skipped_count += 1
            continue

        japanese_number = extract_psalm_number(psalm_value)
        if not japanese_number:
            print(
                f"詩編番号を読み取れません: {psalm_value} "
                f"（スプレッドシートの{row_number}行目）",
                file=sys.stderr,
            )
            skipped_count += 1
            continue

        english_number = psalm_mapping.get(japanese_number)
        if not english_number:
            print(
                f"対応表に英語番号がありません: {japanese_number} "
                f"（スプレッドシートの{row_number}行目）",
                file=sys.stderr,
            )
            skipped_count += 1
            continue

        if "," in english_number:
            print(
                f"対応する英語番号が複数あるためスキップします: "
                f"{japanese_number} -> {english_number} "
                f"（スプレッドシートの{row_number}行目）",
                file=sys.stderr,
            )
            skipped_count += 1
            continue

        source_file = SOURCE_FOLDER / f"psalm_{english_number}_en.jpg"
        if not source_file.is_file():
            print(
                f"英語詩編画像が見つかりません: {source_file.name} "
                f"（元番号: {japanese_number}）",
                file=sys.stderr,
            )
            skipped_count += 1
            continue

        destination_file = DESTINATION_FOLDER / f"{date_string}_en.jpg"
        try:
            shutil.copy2(source_file, destination_file)
        except OSError as error:
            print(f"画像をコピーできません: {source_file}: {error}", file=sys.stderr)
            skipped_count += 1
            continue

        copied_count += 1
        print(f"コピー完了: {source_file.name} -> {destination_file.name}")

    print()
    print(f"処理完了: {copied_count}件をコピー、{skipped_count}件をスキップしました。")
    return 0 if skipped_count == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())